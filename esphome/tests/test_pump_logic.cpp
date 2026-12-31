// Native tests of components/psm_pump/pump_logic.h (no ESPHome, no ESP-IDF).
//
//   esphome/tests/run_tests.sh
//
// 1. Power mode bit-identical to the original decision code (the ISR, the
//    watchdog and set_level() of the component as imported from the host,
//    commit 7c33317, included verbatim from tests/reference/*.inc).
// 2. The plant model (a port of Machine in tests/sim/pressure_sim.py) against
//    the Python trace in plant_reference.txt.
// 3. The pressure controller against that plant.
// 4. Failsafe cases.
// 5. Open ADC pin and other implausible readings.

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <fstream>
#include <random>
#include <sstream>
#include <string>
#include <vector>

// ---- mocks for the reference code (ESP-IDF / ESPHome names) -----------------
#define IRAM_ATTR
#define ESP_LOGD(...)
struct ISRInternalGPIOPin {
  std::vector<int> *log{nullptr};
  void digital_write(bool v) {
    if (log != nullptr)
      log->push_back(v ? 1 : 0);
  }
};
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL_ISR(x) \
  do {                            \
  } while (0)
#define portEXIT_CRITICAL_ISR(x) \
  do {                           \
  } while (0)
#define portENTER_CRITICAL(x) \
  do {                        \
  } while (0)
#define portEXIT_CRITICAL(x) \
  do {                       \
  } while (0)
static int64_t g_now_us = 0;
static int64_t esp_timer_get_time() { return g_now_us; }

#include "../components/psm_pump/pump_logic.h"

namespace ref {  // the original code, verbatim
static const uint32_t PSM_RANGE = 100;
#include "reference/old_psm_store.inc"
#include "reference/old_psm_isr.inc"
struct RefPump {
  struct {
    uint32_t value{100};
  } store_;
  void set_level(float percent);
};
#define PSMPump RefPump
#include "reference/old_set_level.inc"
#undef PSMPump
}  // namespace ref

using namespace esphome::psm_pump;

static int g_fail = 0;
static int g_checks = 0;
#define CHECK(cond, ...)                          \
  do {                                            \
    g_checks++;                                   \
    if (!(cond)) {                                \
      g_fail++;                                   \
      std::printf("FAIL %s:%d  %s  ", __FILE__, __LINE__, #cond); \
      std::printf(__VA_ARGS__);                   \
      std::printf("\n");                          \
    }                                             \
  } while (0)

// Portable random numbers from the raw mt19937 output (specified by the standard).
// std::uniform_real_distribution / std::normal_distribution are implementation-defined.
static double uniform01(std::mt19937 &rng) { return rng() / 4294967296.0; }  // [0, 1)
static double normal01(std::mt19937 &rng) {                                   // Box-Muller
  const double u1 = (rng() + 1.0) / 4294967297.0;                             // (0, 1)
  const double u2 = uniform01(rng);
  return std::sqrt(-2.0 * std::log(u1)) * std::cos(2 * M_PI * u2);
}

// ============================================================================
// 1. Power mode bit-identical
// ============================================================================

static void test_power_mode_bit_identical() {
  long steps_total = 0;
  for (int divider = 1; divider <= 2; divider++) {
    for (uint32_t min_interval : {0u, 4000u}) {
      std::mt19937 rng(1234 + divider * 10 + min_interval);
      ref::PSMStore rs;
      PsmCore nc;
      std::vector<int> ref_log;
      rs.out.log = &ref_log;
      rs.divider = divider;
      nc.divider = divider;
      rs.min_interval_us = min_interval;
      nc.min_interval_us = min_interval;
      rs.timeout_us = 30000;
      nc.timeout_us = 30000;
      int new_out = -1;
      int64_t t = 1000;
      uint32_t value = 100;
      rs.value = value;
      nc.value = value;
      const int N = 10000;  // real zero crossings per configuration
      int next_wd = 0;
      for (int k = 0; k < N; k++) {
        // The level changes now and then (all values, the edges included).
        if (k % 37 == 0) {
          const uint32_t pick = rng() % 7;
          value = pick == 0 ? 0 : pick == 1 ? 100 : rng() % 101;
          rs.value = value;
          nc.value = value;
        }
        // 100 Hz crossings (10 ms) with jitter; a gap of 100 ms (failsafe) at 3000;
        // bounce pulses 1-3 ms after a crossing now and then.
        int64_t period = 10000 + (int64_t) (rng() % 401) - 200;
        if (k == 3000)
          period = 100000;
        const int64_t zc = t + period;
        // Watchdog ticks every 5 ms in between (as the esp_timer does).
        for (int64_t w = t + 5000; w < zc; w += 5000) {
          g_now_us = w;
          ref::PSMStore::timer_cb(&rs);
          if (nc.on_watchdog(w))
            new_out = 1;
        }
        t = zc;
        std::vector<int64_t> events{zc};
        if (rng() % 9 == 0)
          events.push_back(zc + 1000 + (int64_t) (rng() % 2000));
        for (int64_t ev : events) {
          g_now_us = ev;
          const size_t before = ref_log.size();
          ref::PSMStore::gpio_intr(&rs);
          const PsmCore::Result r = nc.on_zero_cross(ev);
          if (r == PsmCore::PASS)
            new_out = 1;
          else if (r == PsmCore::SKIP)
            new_out = 0;
          // The reference wrote the output iff a decision was made.
          const bool ref_decided = ref_log.size() > before;
          CHECK(ref_decided == (r == PsmCore::PASS || r == PsmCore::SKIP), "decision k=%d", k);
          steps_total++;
        }
        // State and output identical after every event batch.
        const int ref_out = ref_log.empty() ? -1 : ref_log.back();
        CHECK(ref_out == new_out, "output k=%d ref=%d new=%d", k, ref_out, new_out);
        CHECK(rs.acc == nc.acc, "acc k=%d", k);
        CHECK(rs.div_cnt == nc.div_cnt, "div_cnt k=%d", k);
        CHECK(rs.zc_count == nc.zc_count, "zc_count k=%d", k);
        CHECK(rs.decision_count == nc.decision_count, "decision_count k=%d", k);
        CHECK(rs.pass_count == nc.pass_count, "pass_count k=%d", k);
        CHECK(rs.failsafe == nc.failsafe, "failsafe k=%d", k);
        CHECK(rs.last_zc_us == nc.last_zc_us, "last_zc k=%d", k);
        (void) next_wd;
      }
      // Whole output sequence identical, not only the last value.
      CHECK(ref_log.size() > 0, "no output");
    }
  }
  // The whole write sequence (run 1 only): replay once more and compare lists.
  {
    std::mt19937 rng(99);
    ref::PSMStore rs;
    PsmCore nc;
    std::vector<int> ref_log, new_log;
    rs.out.log = &ref_log;
    rs.divider = nc.divider = 2;
    rs.min_interval_us = nc.min_interval_us = 4000;
    int64_t t = 0;
    for (int k = 0; k < 10000; k++) {
      if (k % 11 == 0) {
        rs.value = nc.value = rng() % 101;
      }
      t += 10000 + (int64_t) (rng() % 301) - 150;
      g_now_us = t;
      ref::PSMStore::gpio_intr(&rs);
      const PsmCore::Result r = nc.on_zero_cross(t);
      if (r == PsmCore::PASS)
        new_log.push_back(1);
      else if (r == PsmCore::SKIP)
        new_log.push_back(0);
    }
    CHECK(ref_log == new_log, "write sequences differ (%zu vs %zu)", ref_log.size(), new_log.size());
  }
  // set_level(): quantisation identical to the original.
  {
    std::mt19937 rng(7);
    std::vector<float> xs{NAN, -5.0f, 0.0f, 0.49f, 0.5f, 0.51f, 1.5f, 2.5f, 99.5f, 100.0f, 150.0f, INFINITY, -INFINITY};
    for (int i = 0; i < 20000; i++)
      xs.push_back((float) ((int) (rng() % 30000) - 5000) / 100.0f);
    ref::RefPump rp;
    for (float x : xs) {
      rp.set_level(x);
      CHECK(rp.store_.value == psm_quantise(x), "quantise(%f)", x);
    }
  }
  std::printf("power mode: 4 configurations x 10000 zero crossings, %ld events compared\n", steps_total);
}

// ============================================================================
// 2./3. Plant model (port of Machine in tests/sim/pressure_sim.py)
// ============================================================================

struct Plant {
  // The Python defaults.
  double r, dead;
  double q0 = 8.0, p0 = 15.0, c = 0.57, pump_lag = 0.185;  // calibrated (pressure_sim.py CALIBRATED)
  double sensor_avg = 0.2;  // the reading: mean of the pressure now, 0.1 s and 0.2 s ago
  std::vector<double> ph;
  double noise = 0.05, ripple = 0.25;
  bool has_fill;
  double fill;
  bool has_seal = false;  // the puck that seals gradually (pressure_sim.SEAL)
  double seal_r0 = 0.013, seal_vs = 78.5, seal_k = 1.85;
  double erosion = 0.0;
  double p = 0.0, drive = 0.0, t = 0.0, u = 0.0, volume = 0.0, q = 0.0;
  std::deque<std::pair<double, double>> pending;
  std::mt19937 rng;
  static constexpr double PUMP_MIN = 10.0;

  Plant(double resistance, double dead_time, int seed, bool has_fill_, double fill_)
      : r(resistance), dead(dead_time), has_fill(has_fill_), fill(fill_), rng(seed) {}

  void command(double at, double percent) { pending.emplace_back(at + dead, percent); }

  void advance(double to, double dt = 0.005) {
    while (t < to - 1e-12) {
      t += dt;
      while (!pending.empty() && pending.front().first <= t) {
        u = pending.front().second;
        pending.pop_front();
      }
      const double goal = u <= PUMP_MIN ? 0.0 : (u - PUMP_MIN) / (100.0 - PUMP_MIN);
      drive += (goal - drive) * dt / pump_lag;
      const double q_in = q0 * drive * std::max(0.0, 1.0 - p / p0);
      double rr = r * std::max(0.2, 1.0 - erosion * t);
      if (has_seal) {
        rr = std::min(rr, seal_r0 / std::pow(std::max(1e-3, 1.0 - std::min(volume / seal_vs, 0.999)), seal_k));
      } else if (has_fill && volume < fill) {
        rr = 0.25;
      } else if (has_fill) {
        rr = 0.25 + (rr - 0.25) * std::min(1.0, (volume - fill) / 1.0 + 0.02);
      }
      q = std::max(0.0, p) / rr;
      volume += q * dt;
      p = std::max(0.0, p + (q_in - q) * dt / c);
      ph.push_back(p);
    }
  }

  double p_ago(double seconds) const {
    const long k = (long) ph.size() - 1 - std::lround(seconds / 0.005);
    return k >= 0 && k < (long) ph.size() ? ph[k] : (ph.empty() ? 0.0 : ph[0]);
  }

  double sensor() {
    // Portable noise: the sequence of std::mt19937 is fixed by the standard, the
    // std::*_distribution algorithms are not (libstdc++ and libc++ differ).
    const double g = noise * normal01(rng);
    const double phase = 2 * M_PI * uniform01(rng);
    const double mean = sensor_avg > 0.0 && !this->ph.empty() ? (p + p_ago(0.5 * sensor_avg) + p_ago(sensor_avg)) / 3.0 : p;
    return mean + g + ripple * std::sin(phase);
  }
};

static void test_plant_matches_python() {
  std::ifstream f("plant_reference.txt");
  CHECK(f.good(), "plant_reference.txt not found (run from esphome/tests)");
  struct Sc {
    double r, dead;
    bool has_fill;
    double fill;
    std::vector<std::pair<double, double>> cmds;
    bool seal = false;
  };
  std::vector<std::pair<std::string, Sc>> scs{
      {"S1", {6.0, 0.2, true, 15.0, {{0.0, 40.0}, {1.0, 80.0}, {3.0, 30.0}, {5.0, 100.0}}}},
      {"S2", {9.0, 0.0, false, 0.0, {{0.0, 25.0}, {2.0, 60.0}}}},
      {"S3", {3.5, 0.1, true, 5.0, {{0.0, 100.0}, {1.5, 10.0}, {2.5, 70.0}}}},
      {"S4", {6.0, 0.3, false, 0.0, {{0.0, 100.0}, {4.0, 40.0}, {7.0, 100.0}}, true}},
  };
  std::string line;
  size_t rows = 0;
  double worst = 0.0;
  for (auto &s : scs) {
    Plant m(s.second.r, s.second.dead, 1, s.second.has_fill, s.second.fill);
    m.has_seal = s.second.seal;
    for (auto &c : s.second.cmds)
      m.command(c.first, c.second);
    // Only the rows of this scenario are consumed, in order.
    std::streampos pos = f.tellg();
    while (std::getline(f, line)) {
      std::istringstream is(line);
      std::string name;
      double t, p, v;
      is >> name >> t >> p >> v;
      if (name != s.first) {
        f.seekg(pos);
        break;
      }
      pos = f.tellg();
      m.advance(t);
      worst = std::max(worst, std::max(std::fabs(m.p - p), std::fabs(m.volume - v)));
      rows++;
    }
  }
  CHECK(rows == 500, "rows %zu", rows);
  CHECK(worst < 1e-6, "plant deviates from the Python model by %g", worst);
  std::printf("plant: %zu reference rows, worst deviation %.2e\n", rows, worst);
}

// A device run: the plant, the ADC voltage, the sensor conditioner and the
// controller at one sample per 10 ms, the level applied in whole percent.
struct Rig {
  Plant plant;
  PressureSensor sensor;
  PumpController ctl;
  SensorCal cal;
  double now = 0.0;
  double step_t = 0.010;
  double full_scale = 12.0;
  uint32_t level = 0;  // applied, whole percent
  std::vector<std::pair<double, double>> trace;  // t, true pressure

  Rig(double r, double dead, int seed, bool has_fill, double fill, bool with_sensor = true, double scale = 12.0)
      : plant(r, dead, seed, has_fill, fill) {
    full_scale = scale;
    cal.full_scale = (float) full_scale;
    sensor.configure(cal);
    ControlParams prm;
    ctl.configure(prm, with_sensor);
    ctl.set_wanted_power(0.0f);
    level = 0;
    plant.command(0.0, 0.0);
  }

  float volts(double bar) const {
    return (float) (cal.v_min + bar / full_scale * (cal.v_max - cal.v_min));
  }

  // One 10 ms step. ``adc_override``: NaN = use the plant.
  void tick(float adc_override = NAN, bool use_override = false) {
    plant.advance(now + step_t);
    now += step_t;
    const float adc = use_override ? adc_override : volts(plant.sensor());
    sensor.feed(adc, (float) step_t);
    const float lv = ctl.step((float) step_t, sensor.raw_bar(), sensor.bar());
    if (ctl.mode() != PumpMode::POWER)
      level = psm_quantise(lv);
    else
      level = psm_quantise(ctl.wanted());
    plant.command(now, level);
    trace.emplace_back(now, plant.p);
  }
  void run(double seconds) {
    const double end = now + seconds;
    while (now < end - 1e-9)
      tick();
  }
};

struct Metrics {
  double overshoot, steady_err, swing, settle;
};

static Metrics measure(const std::vector<std::pair<double, double>> &tr, double t0, double target, double total) {
  Metrics m{0, 0, 0, -1};
  double maxp = 0;
  for (auto &x : tr)
    if (x.first >= t0)
      maxp = std::max(maxp, x.second);
  m.overshoot = std::max(0.0, maxp - target);
  double lo = 1e9, hi = -1e9, sum = 0;
  int n = 0;
  for (auto &x : tr)
    if (x.first >= t0 + total - 3.0) {
      lo = std::min(lo, x.second);
      hi = std::max(hi, x.second);
      sum += x.second;
      n++;
    }
  m.swing = hi - lo;
  m.steady_err = std::fabs(sum / n - target);
  // Settling: the last time the pressure is outside +-0.3 bar.
  double last_out = t0;
  for (auto &x : tr)
    if (x.first >= t0 && std::fabs(x.second - target) > 0.3)
      last_out = x.first;
  m.settle = last_out - t0;
  return m;
}

// Per-family statistics over the seeds (family = puck x dead time x target/cap).
static const int N_SEEDS = 20;
static bool g_dump = false;  // PSM_DUMP_BASELINE=1: print the BASE_* tables (see gen_baseline_130.sh)
struct Fam {
  double sum_over = 0, max_over = -1e9, sum_swing = 0, max_swing = 0, max_err = 0, max_settle = 0;
  int n = 0;
  void add(double over, double swing, double err, double settle) {
    sum_over += over;
    max_over = std::max(max_over, over);
    sum_swing += swing;
    max_swing = std::max(max_swing, swing);
    max_err = std::max(max_err, err);
    max_settle = std::max(max_settle, settle);
    n++;
  }
  double mean_over() const { return sum_over / n; }
  double mean_swing() const { return sum_swing / n; }
};
struct WetBase {
  double over_mean, over_max, swing_mean, swing_max, err_max, settle_max;
};
struct CapBase {
  double over_mean, over_max, swing_mean, swing_max;
};
// Wet sweep of the 1.3.0 controller (134167f) under the same portable noise, seeds 1..20, per family.
// Generated once; do not edit by hand. Regenerate with esphome/tests/gen_baseline_130.sh (it builds this
// test against the 1.3.0 components and prints these lines), e.g. after a change of the plant or the noise.
// BASE_WET[puck: fine/medium/coarse][target: 6/9 bar][dead: 0/0.1/0.3 s]
//   = {overshoot mean, overshoot worst, swing mean, swing worst, steady error worst, settle worst}
static const WetBase BASE_WET[3][2][3] = {
    {
        {{2.205, 2.242, 1.620, 1.655, 0.314, 30.000}, {2.314, 2.362, 1.848, 1.884, 0.380, 30.000}, {2.583, 2.626, 2.501, 2.538, 0.423, 30.000}},
        {{1.728, 1.761, 0.253, 0.277, 0.143, 26.980}, {1.795, 1.819, 0.308, 0.332, 0.162, 27.330}, {1.949, 1.978, 0.495, 0.520, 0.196, 27.920}},
    },
    {
        {{1.962, 1.999, 0.668, 0.703, 0.378, 30.000}, {2.078, 2.129, 0.785, 0.809, 0.470, 30.000}, {2.358, 2.412, 1.216, 1.237, 0.726, 30.000}},
        {{1.128, 1.161, 0.042, 0.070, 0.077, 22.380}, {1.178, 1.202, 0.047, 0.067, 0.072, 22.390}, {1.302, 1.329, 0.072, 0.104, 0.054, 22.460}},
    },
    {
        {{1.390, 1.426, 0.113, 0.144, 0.133, 25.940}, {1.504, 1.560, 0.207, 0.255, 0.166, 25.920}, {1.770, 1.839, 0.556, 0.600, 0.284, 28.530}},
        {{0.199, 0.238, 0.017, 0.033, 0.030, 18.610}, {0.203, 0.232, 0.016, 0.034, 0.033, 18.690}, {0.223, 0.252, 0.015, 0.040, 0.038, 18.870}},
    },
};
// BASE_CAP[puck][dead: 0/0.3 s] = {overshoot mean, overshoot worst, swing mean, swing worst}; cap 9 bar, seal puck
static const CapBase BASE_CAP[3][2] = {
    {{0.742, 0.777, 0.023, 0.056}, {0.922, 0.977, 0.033, 0.065}},
    {{0.275, 0.310, 0.026, 0.053}, {0.386, 0.429, 0.027, 0.048}},
    {{-0.051, -0.033, 0.032, 0.064}, {-0.048, -0.033, 0.036, 0.075}},
};

static int dead_index(double d) { return d < 0.05 ? 0 : (d < 0.2 ? 1 : 2); }

static void test_pressure_loop_closed() {
  const double pucks[3] = {9.0, 6.0, 3.5};
  const char *pname[3] = {"fine", "medium", "coarse"};
  const double targets[3] = {3.0, 6.0, 9.0};
  const double deads[3] = {0.0, 0.1, 0.3};
  // Wet puck and dry puck (15 mL fill): the pump starts at 100 % and the loop takes
  // over near the target (hand-over, same constants as the integration). A dry puck
  // under a 3 bar target only settles late, so its steady error and settling are
  // asserted for targets from 6 bar on.
  double worst_over = 0, worst_swing = 0, worst_err = 0, worst_settle = 0;
  double dry_over = 0, dry_over9 = 0, dry_swing = 0;
  double over_by_target[3] = {0, 0, 0};  // wet and dry, targets 3 / 6 / 9 bar
  int rows = 0;
  Fam wet[3][3][3];  // puck, target (3/6/9 bar), dead time (0/0.1/0.3): the wet rows only
  std::printf("pressure loop, step from rest (device sample 100 Hz; shot 15 s)\n");
  std::printf("  puck    target dead  fill  overshoot  steady-err  swing  settle\n");
  for (int pi = 0; pi < 3; pi++) {
    for (double target : targets) {
      for (double dead : deads) {
        for (int fillmode = 0; fillmode < 2; fillmode++) {
          double over = 0, swing = 0, err = 0, settle = 0;
          for (int seed = 1; seed <= N_SEEDS; seed++) {
            Rig rig(pucks[pi], dead, seed, fillmode == 1, 15.0);
            rig.plant.has_seal = fillmode == 0;  // wet: the puck seals gradually (fitted); dry: sharp, after 15 mL
            rig.run(0.3);  // pump off, the sensor proves itself at 0 bar
            CHECK(rig.sensor.valid(), "sensor not valid at rest");
            CHECK(rig.ctl.request_mode(PumpMode::PRESSURE), "mode refused");
            rig.ctl.set_target((float) target);
            const double t0 = rig.now;
            const double shot = fillmode == 0 ? 30.0 : 15.0;  // the gradual seal needs about 10 s
            rig.run(shot);
            const Metrics m = measure(rig.trace, t0, target, shot);
            if (fillmode == 0)
              wet[pi][(int) (target / 3.0 + 0.5) - 1][dead_index(dead)].add(m.overshoot, m.swing, m.steady_err, m.settle);
            over = std::max(over, m.overshoot);
            swing = std::max(swing, m.swing);
            err = std::max(err, m.steady_err);
            settle = std::max(settle, m.settle);
          }
          std::printf("  %-7s %4.1f  %4.1f  %-4s %8.2f  %9.2f  %6.2f  %5.1f\n", pname[pi], target, dead,
                      fillmode ? "15mL" : "wet", over, err, swing, settle);
          over_by_target[(int) (target / 3.0 + 0.5) - 1] = std::max(over_by_target[(int) (target / 3.0 + 0.5) - 1], over);
          if (fillmode == 0) {
            worst_over = std::max(worst_over, over);
            worst_swing = std::max(worst_swing, swing);
            worst_err = std::max(worst_err, err);
            worst_settle = std::max(worst_settle, settle);
          } else {
            dry_over = std::max(dry_over, over);
            if (target >= 9.0)
              dry_over9 = std::max(dry_over9, over);
            dry_swing = std::max(dry_swing, swing);
            if (target >= 6.0) {
              worst_err = std::max(worst_err, err);
              worst_settle = std::max(worst_settle, settle);
            }
          }
          rows++;
        }
      }
    }
  }
  std::printf("  %d rows, worst wet: overshoot %.2f bar, swing %.2f bar; steady error %.2f bar, settle %.1f s (wet, dry >= 6 bar)\n",
              rows, worst_over, worst_swing, worst_err, worst_settle);
  std::printf("  worst dry: overshoot %.2f bar (9 bar: %.2f), swing %.2f bar\n", dry_over, dry_over9, dry_swing);
  // The plant is the one fitted to the machine (gradual seal of the puck, 30 s shots); the dry rows
  // use a puck that holds back sharply after 15 mL (a stress case, information only). The noise is
  // portable (uniform01/normal01), so every seed is the same realisation on every platform and for
  // every controller version. The bounds, per family (puck x dead time x target), over seeds 1..20:
  //  * 6 and 9 bar: 1.3.0 reaches these. Relative to 1.3.0 on the same noise (BASE_WET below):
  //    mean <= 1.3.0 mean + 0.05 bar and worst <= 1.3.0 worst + 0.3 bar (overshoot, swing);
  //    steady error worst <= 1.3.0 worst + 0.3 bar, settle worst <= 1.3.0 worst + 1 s.
  //  * 3 bar: 1.3.0 never reaches 3 bar on a wet puck in the model. These bounds freeze the 1.3.1
  //    behaviour. They are not quality targets. (The target must be reached: steady error <= 0.3.)
  std::printf("  wet families, %d seeds each: mean/worst overshoot, mean/worst swing, worst error, worst settle\n", N_SEEDS);
  for (int pi = 0; pi < 3; pi++) {
    for (int ti = 0; ti < 3; ti++) {
      for (int di = 0; di < 3; di++) {
        const Fam &f = wet[pi][ti][di];
        std::printf("  %-7s %3.0f bar dead %.1f: over %5.2f/%5.2f  swing %5.2f/%5.2f  err %4.2f  settle %4.1f\n", pname[pi],
                    targets[ti], deads[di], f.mean_over(), f.max_over, f.mean_swing(), f.max_swing, f.max_err, f.max_settle);
        if (g_dump) {
          if (ti > 0)
            std::printf("BASE_WET[%d][%d][%d] = {%.3f, %.3f, %.3f, %.3f, %.3f, %.3f};\n", pi, ti - 1, di, f.mean_over(),
                        f.max_over, f.mean_swing(), f.max_swing, f.max_err, f.max_settle);
          continue;
        }
        if (ti == 0) {
          CHECK(f.max_over <= 3.5 && f.mean_over() <= 2.2, "%s 3 bar dead %.1f: overshoot worst %.2f mean %.2f", pname[pi],
                deads[di], f.max_over, f.mean_over());
          CHECK(f.max_swing <= 0.8 && f.mean_swing() <= 0.35, "%s 3 bar dead %.1f: swing worst %.2f mean %.2f", pname[pi],
                deads[di], f.max_swing, f.mean_swing());
          CHECK(f.max_settle <= 30.02, "%s 3 bar dead %.1f: settle %.1f", pname[pi], deads[di], f.max_settle);
          CHECK(f.max_err <= 0.3, "%s 3 bar dead %.1f: target not reached, steady error %.2f", pname[pi], deads[di], f.max_err);
        } else {
          const WetBase &b = BASE_WET[pi][ti - 1][di];
          CHECK(f.mean_over() <= b.over_mean + 0.05 && f.max_over <= b.over_max + 0.3,
                "%s %.0f bar dead %.1f: overshoot mean %.2f (1.3.0 %.2f) worst %.2f (1.3.0 %.2f)", pname[pi], targets[ti],
                deads[di], f.mean_over(), b.over_mean, f.max_over, b.over_max);
          CHECK(f.mean_swing() <= b.swing_mean + 0.05 && f.max_swing <= b.swing_max + 0.3,
                "%s %.0f bar dead %.1f: swing mean %.2f (1.3.0 %.2f) worst %.2f (1.3.0 %.2f)", pname[pi], targets[ti],
                deads[di], f.mean_swing(), b.swing_mean, f.max_swing, b.swing_max);
          CHECK(f.max_err <= b.err_max + 0.3, "%s %.0f bar dead %.1f: steady error %.2f (1.3.0 %.2f)", pname[pi], targets[ti],
                deads[di], f.max_err, b.err_max);
          CHECK(f.max_settle <= b.settle_max + 1.0, "%s %.0f bar dead %.1f: settle %.1f s (1.3.0 %.1f)", pname[pi],
                targets[ti], deads[di], f.max_settle, b.settle_max);
        }
      }
    }
  }
  std::printf("  dry rows are information only: overshoot %.2f bar (9 bar: %.2f), swing %.2f bar\n", dry_over, dry_over9,
              dry_swing);
  CHECK(worst_settle <= 30.02, "settle %.1f s", worst_settle);  // both end with the shot
  CHECK(worst_err <= 0.3, "steady error %.2f", worst_err);
}

static void test_cap_closed() {
  // Wanted power 100 %, cap 9 bar; and wanted 40 %, cap 9 (the cap must not limit).
  // Gradual seal (the fitted puck) and a puck that holds back sharply after 15 mL (stress).
  std::printf("cap loop (device sample 100 Hz; shot 15 s)\n");
  const double pucks[3] = {9.0, 6.0, 3.5};
  const char *pname[3] = {"fine", "medium", "coarse"};
  double worst_over = 0, worst_swing = 0, stress_over = 0;
  Fam seal[3][2];  // puck, dead time (0 / 0.3): the gradual-seal puck
  for (int sharp = 0; sharp < 2; sharp++) {
    for (int pi = 0; pi < 3; pi++) {
      for (double dead : {0.0, 0.3}) {
        for (int seed = 1; seed <= N_SEEDS; seed++) {
          Rig rig(pucks[pi], dead, seed, sharp == 1, 15.0);
          rig.plant.has_seal = sharp == 0;
          rig.run(0.3);
          CHECK(rig.ctl.request_mode(PumpMode::CAP), "cap refused");
          rig.ctl.set_cap(9.0f);
          rig.ctl.set_wanted_power(100.0f);
          const double t0 = rig.now;
          const double shot = sharp == 0 ? 30.0 : 15.0;
          rig.run(shot);
          double maxp = 0;
          for (auto &x : rig.trace)
            if (x.first >= t0)
              maxp = std::max(maxp, x.second);
          const Metrics m = measure(rig.trace, t0, 9.0, shot);
          if (sharp == 0) {
            seal[pi][dead > 0.0 ? 1 : 0].add(maxp - 9.0, m.swing, 0.0, 0.0);
            worst_over = std::max(worst_over, maxp - 9.0);
            worst_swing = std::max(worst_swing, m.swing);
          } else {
            stress_over = std::max(stress_over, maxp - 9.0);
          }
          if (seed == 1)
            std::printf("  %-7s %-5s dead %.1f: max %.2f bar, last-3s swing %.2f bar\n", pname[pi],
                        sharp ? "sharp" : "seal", dead, maxp, m.swing);
        }
      }
    }
  }
  std::printf("  worst cap overshoot: seal %.2f bar, sharp dry puck (stress) %.2f bar\n", worst_over, stress_over);
  CHECK(worst_over <= 0.5, "cap exceeded by %.2f bar", worst_over);
  CHECK(worst_swing <= 0.8, "cap swing %.2f", worst_swing);
  // Per family against 1.3.0 on the same noise (BASE_CAP): mean + 0.05 bar, worst + 0.3 bar.
  for (int pi = 0; pi < 3; pi++) {
    for (int di = 0; di < 2; di++) {
      const Fam &f = seal[pi][di];
      std::printf("  cap seal %-7s dead %.1f, %d seeds: over %5.2f/%5.2f  swing %5.2f/%5.2f\n", pname[pi], di ? 0.3 : 0.0,
                  N_SEEDS, f.mean_over(), f.max_over, f.mean_swing(), f.max_swing);
      if (g_dump) {
        std::printf("BASE_CAP[%d][%d] = {%.3f, %.3f, %.3f, %.3f};\n", pi, di, f.mean_over(), f.max_over, f.mean_swing(),
                    f.max_swing);
        continue;
      }
      const CapBase &b = BASE_CAP[pi][di];
      CHECK(f.mean_over() <= b.over_mean + 0.05 && f.max_over <= b.over_max + 0.3,
            "cap %s dead %.1f: overshoot mean %.2f (1.3.0 %.2f) worst %.2f (1.3.0 %.2f)", pname[pi], di ? 0.3 : 0.0,
            f.mean_over(), b.over_mean, f.max_over, b.over_max);
      // A swing mean below 0.12 bar is noise-level against the 0.8 bar cap bound (hence the floor on the mean).
      CHECK(f.mean_swing() <= std::max(b.swing_mean + 0.05, 0.12) && f.max_swing <= b.swing_max + 0.3,
            "cap %s dead %.1f: swing mean %.2f (1.3.0 %.2f) worst %.2f (1.3.0 %.2f)", pname[pi], di ? 0.3 : 0.0,
            f.mean_swing(), b.swing_mean, f.max_swing, b.swing_max);
    }
  }
  // The cap does not limit a power below it: the level equals the wanted power.
  {
    Rig rig(6.0, 0.0, 1, false, 0.0);
    rig.run(0.3);
    CHECK(rig.ctl.request_mode(PumpMode::CAP), "cap refused");
    rig.ctl.set_cap(15.0f);
    rig.ctl.set_wanted_power(30.0f);
    rig.run(8.0);
    CHECK(rig.level == 30, "cap above the reachable pressure limited the power: level %u", rig.level);
    double p = rig.plant.p;
    CHECK(p < 15.0, "p %.2f", p);
  }
  // Cap 0 = off: level = wanted.
  {
    Rig rig(6.0, 0.0, 1, false, 0.0);
    rig.run(0.3);
    CHECK(rig.ctl.request_mode(PumpMode::CAP), "cap refused");
    rig.ctl.set_cap(0.0f);
    rig.ctl.set_wanted_power(100.0f);
    rig.run(1.0);
    CHECK(rig.level == 100, "cap 0 limited the power: %u", rig.level);
  }
}

// The C++ controller against the Python controller (pressure_model.py), step by
// step on the same raw sensor values and targets (controller_reference.txt, made
// by gen_controller_reference.py with the Python controller in closed loop on the
// Python plant with sensor noise and pump ripple).
static double g_ctl_worst = 0.0;

static void test_controller_matches_python() {
  std::ifstream f("controller_reference.txt");
  CHECK(f.good(), "controller_reference.txt not found (run from esphome/tests)");
  ControlParams prm, scen;  // scen: the parameters of the scenario (its own maximum pressure)
  PressureLoop pl;
  CapLoop cl;
  cl.configure(&scen);
  std::string line, cur;
  size_t rows = 0, scenarios = 0;
  double worst = 0.0, worst_rel = 0.0;
  std::string worst_at;
  bool is_cap = false;
  while (std::getline(f, line)) {
    if (line.empty())
      continue;
    std::istringstream is(line);
    if (line[0] == '#') {
      std::string hash, name, kind;
      is >> hash >> name >> kind;
      cur = name;
      is_cap = kind == "cap";
      scenarios++;
      double seed = 0.0, pmax = 9.0;
      if (!is_cap)
        is >> hash >> seed;  // "seed <value>"
      is >> hash >> pmax;    // "pmax <value>"
      scen = prm;
      scen.max_pressure = (float) pmax;
      if (is_cap) {
        cl.reset();
      } else {
        // Per-second bounds as the device has them: 3.5 ln/s (0.035 per 10 ms step).
        pl = PressureLoop(&scen, scen.kp, scen.ki, scen.ki, scen.step_max_per_s, false, scen.int_max, scen.filter_tau,
                          scen.sp_weight, scen.sp_exp, -1.0f, -1.0f, -1.0f, scen.step_band, true);
        pl.start((float) seed);
      }
      continue;
    }
    std::string name;
    double t, raw, target, wanted, out;
    int mark = 0;
    is >> name >> t >> raw >> target >> wanted >> out >> mark;
    float mine;
    if (mark) {  // the step mark of the integration, before the step
      if (is_cap)
        cl.arm_step();
      else
        pl.arm_step();
    }
    if (is_cap)
      mine = cl.update(t, 0.01f, (float) target, (float) raw, (float) wanted);
    else
      mine = pl.update(t, 0.01f, (float) target, (float) raw, 100.0f, scen.lead);
    const double d = std::fabs(mine - out);
    if (d > worst) {
      worst = d;
      worst_at = name + " t=" + std::to_string(t);
    }
    worst_rel = std::max(worst_rel, d / std::max(1.0, std::fabs(out)));
    rows++;
  }
  g_ctl_worst = worst;
  std::printf("controller vs Python: %zu scenarios, %zu steps, worst deviation %.2e %% of power (%s), relative %.2e\n",
              scenarios, rows, worst, worst_at.c_str(), worst_rel);
  CHECK(rows > 4000 && scenarios == 19, "rows %zu scenarios %zu", rows, scenarios);
  CHECK(worst < 0.01, "controller deviates from the Python model by %g %% of power", worst);
}

// The 1.2.0a3 additions of the controller, each on its own.
static void test_controller_additions() {
  // Each term on its own: the hand-over (loop far below the target saturates) is
  // off here, the loop acts at every pressure. The hand-over has its own tests.
  ControlParams prm;
  prm.handover_band = 0.0f;
  auto make = [&](float sp_weight, float int_max) {
    return PressureLoop(&prm, prm.kp, prm.ki, prm.ki, prm.step_max_per_s, false, int_max, prm.filter_tau, sp_weight,
                        prm.sp_exp);
  };
  // Setpoint weighting: a step of the target 3 -> 9 bar moves ln(power) ahead by
  // weight x exponent x ln(9/3) = 0.3 x 1.6 x 1.0986 = 0.527 in the one step.
  {
    PressureLoop a = make(prm.sp_weight, prm.int_max), b = make(0.0f, prm.int_max);
    a.start(40.0f);
    b.start(40.0f);
    double t = 0;
    float pa = 0, pb = 0;
    for (int i = 0; i < 100; i++) {  // 1 s steady at the target: nothing moves
      t += 0.01;
      pa = a.update(t, 0.01f, 3.0f, 3.0f);
      pb = b.update(t, 0.01f, 3.0f, 3.0f);
    }
    CHECK(std::fabs(pa - pb) < 1e-3f, "weighting acts without a target move: %.3f vs %.3f", pa, pb);
    t += 0.01;
    const float na = a.update(t, 0.01f, 9.0f, 3.0f), nb = b.update(t, 0.01f, 9.0f, 3.0f);
    const float ratio = (na / pa) / (nb / pb);
    CHECK(std::fabs(std::log(ratio) - 0.3 * 1.6 * std::log(3.0)) < 1e-3, "weighting step ln ratio %.4f", std::log(ratio));
    // The first target (no previous) and a target below 0.5 bar give no weighting step.
    PressureLoop c = make(prm.sp_weight, prm.int_max);
    c.start(40.0f);
    const float p0 = c.update(0.01, 0.01f, 9.0f, 9.0f);
    CHECK(std::fabs(p0 - 40.0f) < 0.2f, "first step moved the power: %.2f", p0);
  }
  // Lead: on a rising pressure the loop acts on the pressure ahead and gives less power.
  {
    PressureLoop a = make(0.0f, prm.int_max), b = make(0.0f, prm.int_max);
    a.start(40.0f);
    b.start(40.0f);
    float pa = 0, pb = 0;
    for (int i = 1; i <= 100; i++) {
      const double t = i * 0.01;
      const float p = 2.0f + 5.0f * (float) t;  // 5 bar/s
      pa = a.update(t, 0.01f, 9.0f, p, 100.0f, prm.lead);
      pb = b.update(t, 0.01f, 9.0f, p, 100.0f, 0.0f);
    }
    CHECK(pa < pb, "lead did not lower the power on a rising pressure: %.2f vs %.2f", pa, pb);
    CHECK(std::fabs(a.rise() - 5.0f) < 0.1f, "rise %.3f", a.rise());
  }
  // Integral bound: at a large error (relative 0.8) the integral term is capped at 0.4 (vs 0.25).
  {
    PressureLoop a = make(0.0f, 0.4f), b = make(0.0f, 0.25f);
    a.start(10.0f);
    b.start(10.0f);
    float pa = 0, pb = 0;
    for (int i = 1; i <= 50; i++) {
      pa = a.update(i * 0.01, 0.01f, 9.0f, 1.8f);
      pb = b.update(i * 0.01, 0.01f, 9.0f, 1.8f);
    }
    // ln ratio after 0.5 s: ki x (0.4 - 0.25) x 0.5 s = 0.1125 (the step bound is not reached)
    CHECK(std::fabs(std::log(pa / pb) - 1.5 * 0.15 * 0.5) < 5e-3, "integral bound ln ratio %.4f", std::log(pa / pb));
  }
  // The filter takes every sample: a step of the reading reaches 63 % after the 0.15 s time constant.
  {
    PressureLoop a = make(0.0f, prm.int_max);
    a.start(40.0f);
    a.update(0.0, 0.01f, 9.0f, 0.0f);
    float f0 = a.filtered();
    for (int i = 1; i <= 15; i++)
      a.update(i * 0.01, 0.01f, 9.0f, 6.0f);
    CHECK(std::fabs(f0) < 1e-6f, "start value");
    CHECK(std::fabs(a.filtered() - 6.0f * (1.0f - std::exp(-1.0f))) < 0.05f, "filter at one time constant: %.3f", a.filtered());
  }
}

static void test_rise_estimator() {
  RiseEstimator r;
  float s = 0;
  for (int i = 0; i < 100; i++)
    s = r.update(i * 0.01, 2.0f + 5.0f * (float) (i * 0.01), 0.4f);
  CHECK(std::fabs(s - 5.0f) < 0.05f, "slope %.3f", s);
  RiseEstimator f;
  for (int i = 0; i < 100; i++)
    s = f.update(i * 0.01, 6.0f - 3.0f * (float) (i * 0.01), 0.4f);
  CHECK(s == 0.0f, "falling slope must be 0, got %.3f", s);
}

// ============================================================================
// 4. Failsafe
// ============================================================================

// D58: mode pressure entered from power at a low pressure starts from the pump
// power that was set (the learned start of Home Assistant); not otherwise.
static float first_level(float wanted, bool via_cap, float pressure, float band = 0.0f) {
  PumpController c;
  ControlParams prm;
  prm.handover_band = band;  // 0: the seed on its own (the loop acts at every pressure)
  c.configure(prm, true);
  c.set_wanted_power(wanted);
  c.step(0.01f, pressure);  // the sensor is valid
  if (via_cap)
    c.request_mode(PumpMode::CAP);
  c.request_mode(PumpMode::PRESSURE);
  c.set_target(6.0f);
  return c.step(0.01f, pressure);
}

static void test_seed_from_power() {
  // The seed on its own (hand-over off): with it on, a start far below the target is at 100 %
  // (test_full_power_start).
  const float formula = first_level(0.0f, false, 0.3f);  // 20 % x 6 / 9 bar, wanted not in range
  CHECK(std::fabs(formula - 13.3f) < 2.0f, "seed formula %.2f", formula);
  const float taken = first_level(30.0f, false, 0.3f);
  CHECK(std::fabs(taken - 30.0f) < 2.0f, "seed from the pump power: %.2f", taken);
  CHECK(std::fabs(first_level(100.0f, false, 0.3f) - formula) < 0.01f, "100 %% is no start value");
  CHECK(std::fabs(first_level(30.0f, true, 0.3f) - formula) < 0.01f, "from cap the power is no seed");
  // Above 1 bar the linear guess from the power so far stays as it was.
  const float guess = first_level(30.0f, false, 2.0f);  // 30 x 6 / 2 bar = 90 %
  CHECK(std::fabs(guess - 90.0f) < 5.0f, "linear guess above 1 bar: %.2f", guess);
}

// Start behaviour: far below the cap or target the pump runs at the wanted power
// (cap) or 100 % (pressure) from the first step; the loop takes over near it.
static void test_full_power_start() {
  // The pressure rises at `rate` bar/s from 0 on; the controller sees every 10 ms sample.
  auto run_ramp = [](PumpMode mode, float goal, float wanted, float rate, float far_below, float *first_level,
                     float *level_near) {
    PumpController c;
    ControlParams prm;
    c.configure(prm, true);
    c.set_wanted_power(wanted);
    c.step(0.01f, 0.0f);
    CHECK(c.request_mode(mode), "mode refused");
    if (mode == PumpMode::CAP)
      c.set_cap(goal);
    else
      c.set_target(goal);
    float min_far = 1000.0f;
    *first_level = -1.0f;
    for (int i = 1; i <= 400; i++) {
      const float p = rate * (float) i * 0.01f;
      const float lv = c.step(0.01f, p);
      if (i == 1)
        *first_level = lv;
      if (p < far_below)
        min_far = std::min(min_far, lv);
      if (p >= goal * 1.1f) {
        *level_near = lv;
        break;
      }
    }
    return min_far;
  };
  for (float goal : {3.0f, 6.0f, 9.0f}) {
    {
      float first = 0, near_level = 100.0f;
      // Cap: wanted 100 % and wanted 60 %. The pressure (and its 0.5 s lead) is below the
      // hand-over band (half the cap): the command is the wanted power.
      for (float wanted : {100.0f, 60.0f}) {
        const float rate = 1.0f * goal;  // reaches the cap after 1 s
        const float far_below = 0.5f * goal - 0.5f * rate - 0.05f;
        const float min_far = run_ramp(PumpMode::CAP, goal, wanted, rate, std::max(far_below, 0.05f), &first, &near_level);
        CHECK(first >= 0.95f * wanted, "cap %.0f bar: first level %.2f of wanted %.0f", goal, first, wanted);
        CHECK(min_far >= 0.95f * wanted, "cap %.0f bar: level %.2f of wanted %.0f far below the cap", goal, min_far,
              wanted);
        CHECK(near_level < wanted - 1.0f, "cap %.0f bar: the loop did not take over (level %.2f)", goal, near_level);
      }
      // Pressure phase: 100 % while the pressure is below the band.
      const float rate = 1.0f * goal;
      const float far_below = 0.5f * goal - 0.5f * rate - 0.05f;
      const float min_far =
          run_ramp(PumpMode::PRESSURE, goal, 100.0f, rate, std::max(far_below, 0.05f), &first, &near_level);
      CHECK(first >= 99.9f, "pressure %.0f bar: first level %.2f", goal, first);
      CHECK(min_far >= 95.0f, "pressure %.0f bar: level %.2f far below the target", goal, min_far);
      CHECK(near_level < 95.0f, "pressure %.0f bar: the loop did not take over (level %.2f)", goal, near_level);
    }
  }
  // A start from a power Home Assistant set (the seed) does not hold the pump back far below the target.
  CHECK(first_level(30.0f, false, 0.3f, 0.5f) >= 99.9f, "seed holds the pump back far below the target");
  CHECK(first_level(0.0f, false, 0.3f, 0.5f) >= 99.9f, "share seed holds the pump back");
  CHECK(first_level(30.0f, false, 2.0f, 0.5f) >= 99.9f, "linear guess holds the pump back far below the target");
  // No wind-up: 10 s far below the target (a dry puck filling) leave nothing in the loop; the
  // first step in the band starts from the saturated power and falls, no overshoot of the state.
  {
    PumpController c;
    c.configure(ControlParams(), true);
    c.set_wanted_power(100.0f);
    c.step(0.01f, 0.0f);
    CHECK(c.request_mode(PumpMode::PRESSURE), "mode refused");
    c.set_target(9.0f);
    float lv = 0;
    for (int i = 0; i < 1000; i++)
      lv = c.step(0.01f, 0.2f);
    CHECK(lv >= 99.9f, "level %.2f during the fill", lv);
    // The puck holds: the pressure jumps to the target at once. A wound-up integral would stay at 100 %.
    float after = 100.0f;
    for (int i = 0; i < 50; i++)
      after = c.step(0.01f, 9.0f);
    CHECK(after < 100.0f, "level %.2f at the target after the fill: no brake", after);
  }
  // Pressure reading lost: 100 % (as before), and the start after it is at full power again.
  {
    PumpController c;
    c.configure(ControlParams(), true);
    c.set_wanted_power(50.0f);
    c.step(0.01f, 0.0f);
    c.request_mode(PumpMode::CAP);
    c.set_cap(3.0f);
    c.step(0.01f, 0.5f);
    CHECK(std::fabs(c.step(0.01f, NAN) - 100.0f) < 1e-3f, "lost sensor not 100 %%");
    CHECK(std::fabs(c.step(0.01f, 0.5f) - 50.0f) < 0.1f, "restart not at the wanted power");
  }
}

// The sensor range is an option (full_scale), not a property of the controller: the same shot on
// a 10 bar sensor (0.5-4.5 V = 0-10 bar, on order), the 12 bar example and a 20 bar sensor behaves
// the same in bar. (A 5 bar sensor, 0.5-4.5 V = 0-5 bar as the machine has now, is not run here:
// the plant's noise is in bar, so on that scale it is 2-4 times larger in volts and the plausibility
// check of the sensor rejects it; the mapping 2.5 V = half of the range holds for it too.)
static void test_sensor_ranges() {
  const double scales[3] = {10.0, 12.0, 20.0};
  for (int mode = 0; mode < 2; mode++) {  // 0: pressure phase 3 bar, 1: cap 3 bar at 100 %
    double peak[3] = {0, 0, 0}, last[3] = {0, 0, 0};
    for (int i = 0; i < 3; i++) {
      Rig rig(6.0, 0.3, 1, false, 0.0, true, scales[i]);
      rig.plant.has_seal = true;
      rig.run(0.3);
      CHECK(rig.sensor.valid(), "sensor not valid at rest (%.0f bar scale)", scales[i]);
      // 0.5-4.5 V is 0 to full scale: 2.5 V is half of it, whatever the range.
      for (int k = 0; k < 40; k++)
        rig.sensor.feed(2.5f, 0.01f);
      CHECK(std::fabs(rig.sensor.raw_bar() - 0.5f * (float) scales[i]) < 1e-3f, "2.5 V is %.3f bar on a %.0f bar scale",
            rig.sensor.raw_bar(), scales[i]);
      Rig shot(6.0, 0.3, 1, false, 0.0, true, scales[i]);
      shot.plant.has_seal = true;
      shot.run(0.3);
      if (mode == 0) {
        CHECK(shot.ctl.request_mode(PumpMode::PRESSURE), "mode refused");
        shot.ctl.set_target(3.0f);
      } else {
        CHECK(shot.ctl.request_mode(PumpMode::CAP), "cap refused");
        shot.ctl.set_cap(3.0f);
        shot.ctl.set_wanted_power(100.0f);
      }
      const double t0 = shot.now;
      shot.run(25.0);
      for (auto &x : shot.trace)
        if (x.first >= t0)
          peak[i] = std::max(peak[i], x.second);
      last[i] = shot.trace.back().second;
    }
    std::printf("  sensor range %s: peak %.2f / %.2f / %.2f bar, end %.2f / %.2f / %.2f bar (10 / 12 / 20 bar sensor)\n",
                mode == 0 ? "pressure 3 bar" : "cap 3 bar", peak[0], peak[1], peak[2], last[0], last[1], last[2]);
    for (int i = 0; i < 2; i++) {
      CHECK(std::fabs(peak[i] - peak[2]) < 0.15, "peak differs by sensor range: %.2f vs %.2f", peak[i], peak[2]);
      CHECK(std::fabs(last[i] - last[2]) < 0.15, "end differs by sensor range: %.2f vs %.2f", last[i], last[2]);
    }
  }
}

static void test_failsafe() {
  // (a) No sensor: pressure and cap locked, power stays.
  {
    PumpController c;
    c.configure(ControlParams(), false);
    c.set_wanted_power(42.0f);
    CHECK(!c.request_mode(PumpMode::PRESSURE), "pressure accepted without sensor");
    CHECK(!c.request_mode(PumpMode::CAP), "cap accepted without sensor");
    CHECK(c.mode() == PumpMode::POWER, "mode");
    CHECK(c.request_mode(PumpMode::POWER), "power refused");
    for (int i = 0; i < 100; i++) {
      c.set_target(9.0f);
      CHECK(c.step(0.01f, 5.0f) == 42.0f, "no-sensor level");  // a value must not matter
    }
  }
  // (b) Power mode: API lost -> 100 % at once, no sensor needed.
  {
    PumpController c;
    c.configure(ControlParams(), false);
    c.set_api_connected(true);
    c.set_wanted_power(35.0f);
    CHECK(c.step(0.01f, NAN) == 35.0f, "power level");
    c.set_api_connected(false);
    CHECK(c.step(0.01f, NAN) == 100.0f, "API lost in power mode must give 100 %%");
    c.set_api_connected(true);
    CHECK(c.step(0.01f, NAN) == 100.0f, "after reconnect stays at 100 until HA sets a value");
    c.set_wanted_power(20.0f);
    CHECK(c.step(0.01f, NAN) == 20.0f, "HA sets a value again");
  }
  // (b2) Boot: not connected yet is not a loss; the first connect changes nothing.
  {
    PumpController c;
    c.configure(ControlParams(), false);
    c.set_wanted_power(55.0f);
    c.set_api_connected(false);
    CHECK(c.step(0.01f, NAN) == 55.0f, "boot without API must not force 100");
  }
  // (c) Pressure mode: API lost -> holds the last target (the loop goes on).
  {
    Rig rig(6.0, 0.0, 1, false, 0.0);
    rig.run(0.3);
    rig.ctl.set_api_connected(true);
    CHECK(rig.ctl.request_mode(PumpMode::PRESSURE), "refused");
    rig.ctl.set_target(6.0f);
    rig.run(8.0);
    rig.ctl.set_api_connected(false);
    rig.run(8.0);
    CHECK(rig.ctl.mode() == PumpMode::PRESSURE, "mode changed on API loss");
    CHECK(rig.ctl.target() == 6.0f, "target changed on API loss");
    CHECK(std::fabs(rig.plant.p - 6.0) < 0.5, "pressure after API loss %.2f", rig.plant.p);
    CHECK(rig.level < 100, "level jumped to %u on API loss in pressure mode", rig.level);
  }
  // (d) Cap mode: API lost -> holds the last cap and power.
  {
    Rig rig(6.0, 0.0, 1, false, 0.0);
    rig.run(0.3);
    rig.ctl.set_api_connected(true);
    CHECK(rig.ctl.request_mode(PumpMode::CAP), "refused");
    rig.ctl.set_cap(4.0f);
    rig.ctl.set_wanted_power(100.0f);
    rig.run(8.0);
    rig.ctl.set_api_connected(false);
    rig.run(8.0);
    CHECK(rig.ctl.cap() == 4.0f, "cap changed on API loss");
    CHECK(rig.plant.p < 4.6, "cap exceeded after API loss: %.2f", rig.plant.p);
    CHECK(rig.level < 100, "level jumped to %u on API loss in cap mode", rig.level);
  }
  // (e) Invalid sensor in pressure / cap: always 100 %; refused while invalid;
  //     restart from the seed (not from 100 %) when it recovers.
  {
    Rig rig(6.0, 0.0, 1, false, 0.0);
    rig.run(0.3);
    CHECK(rig.ctl.request_mode(PumpMode::PRESSURE), "refused");
    rig.ctl.set_target(6.0f);
    rig.run(6.0);
    CHECK(rig.level < 100, "level %u", rig.level);
    for (int i = 0; i < 50; i++)
      rig.tick(0.0f, true);  // 0 V: cable break / open pin to ground
    CHECK(!rig.sensor.valid(), "0 V valid");
    CHECK(std::isnan(rig.sensor.bar()), "0 V gave a pressure");
    CHECK(rig.level == 100, "invalid sensor in pressure mode: level %u", rig.level);
    CHECK(!rig.ctl.request_mode(PumpMode::CAP), "cap accepted with an invalid sensor");
    CHECK(rig.ctl.request_mode(PumpMode::POWER), "power refused");
    CHECK(rig.ctl.request_mode(PumpMode::POWER) && !rig.ctl.request_mode(PumpMode::PRESSURE), "pressure accepted while invalid");
  }
  {
    Rig rig(6.0, 0.0, 1, false, 0.0);
    rig.run(0.3);
    CHECK(rig.ctl.request_mode(PumpMode::CAP), "refused");
    rig.ctl.set_cap(5.0f);
    rig.ctl.set_wanted_power(80.0f);
    rig.run(4.0);
    for (int i = 0; i < 50; i++)
      rig.tick(5.0f, true);  // 5 V at the pin: short to supply
    CHECK(rig.level == 100, "invalid sensor in cap mode: level %u", rig.level);
    rig.run(0.05);  // the plant is back; the sensor needs valid_after plausible samples
    // After recovery the cap loop restarts and bites again.
    rig.run(8.0);
    CHECK(rig.sensor.valid(), "sensor did not recover");
    CHECK(rig.plant.p < 5.6, "cap not held after recovery: %.2f", rig.plant.p);
  }
  // (f) Power mode ignores an invalid sensor.
  {
    Rig rig(6.0, 0.0, 1, false, 0.0);
    rig.run(0.3);
    rig.ctl.set_wanted_power(37.0f);
    for (int i = 0; i < 50; i++)
      rig.tick(0.0f, true);
    CHECK(rig.level == 37, "power mode followed the sensor: %u", rig.level);
  }
  // (g) NaN power counts as 100 %.
  {
    PumpController c;
    c.configure(ControlParams(), false);
    c.set_wanted_power(NAN);
    CHECK(c.step(0.01f, NAN) == 100.0f, "NaN power");
  }
}

// ============================================================================
// 5. Open ADC pin
// ============================================================================

static void test_open_pin() {
  const float volts_list[] = {0.0f, 0.05f, 0.2f, 3.3f, 3.6f, 5.0f, NAN};
  for (float v : volts_list) {
    PressureSensor s;
    SensorCal cal;
    cal.full_scale = 12.0f;
    cal.voltage_factor = 1.5f;  // a divider: the pin sees at most 3.0 V of the 4.5 V
    s.configure(cal);
    for (int i = 0; i < 1000; i++)
      s.feed(v, 0.01f);
    // 0.2 V * 1.5 = 0.3 V is the lower edge of the tolerance (0.5 - 0.2): plausible only
    // from there on; it must not give a pressure above 0.
    if (v == 0.2f) {
      CHECK(!s.valid() || s.bar() <= 0.01f, "0.2 V gave %.2f bar", s.bar());
    } else {
      CHECK(!s.valid(), "pin at %.2f V counted as valid", v);
      CHECK(std::isnan(s.bar()), "pin at %.2f V gave %.2f bar", v, s.bar());
    }
  }
  // A floating pin: random readings over the whole ADC range, or a slow noisy
  // drift. The range test alone would pass most of them; the jump test must not.
  {
    std::mt19937 rng(5);
    PressureSensor s;
    SensorCal cal;
    cal.voltage_factor = 1.5f;
    s.configure(cal);
    long valid = 0;
    const long N = 200000;
    for (long i = 0; i < N; i++) {
      s.feed((float) (3.1 * uniform01(rng)), 0.01f);
      if (s.valid())
        valid++;
    }
    std::printf("open pin, uniform random over 0-3.1 V: valid in %ld of %ld samples\n", valid, N);
    CHECK(valid * 1000 < N, "random pin counted valid in %ld of %ld samples", valid, N);
    // With the controller: pressure/cap never get selected and the level in
    // those modes would be 100 % anyway.
    PumpController c;
    c.configure(ControlParams(), true);
    long accepted = 0;
    PressureSensor s2;
    s2.configure(cal);
    for (long i = 0; i < N; i++) {
      s2.feed((float) (3.1 * uniform01(rng)), 0.01f);
      c.step(0.01f, s2.bar());
      if (c.request_mode(PumpMode::PRESSURE))
        accepted++;
      c.request_mode(PumpMode::POWER);
    }
    std::printf("open pin: pressure mode accepted in %ld of %ld tries\n", accepted, N);
    CHECK(accepted * 1000 < N, "pressure mode accepted %ld times on a random pin", accepted);
  }
  // A real sensor with the pump's noise and ripple is valid (no false alarm).
  {
    Plant pl(6.0, 0.0, 3, false, 0.0);
    PressureSensor s;
    SensorCal cal;
    cal.full_scale = 12.0f;
    s.configure(cal);
    long invalid_after_start = 0;
    pl.command(0.0, 100.0);
    for (int i = 0; i < 3000; i++) {
      pl.advance((i + 1) * 0.01);
      const double bar = pl.sensor();
      s.feed((float) (cal.v_min + bar / 12.0 * (cal.v_max - cal.v_min)), 0.01f);
      if (i > 30 && !s.valid())
        invalid_after_start++;
    }
    CHECK(invalid_after_start == 0, "a real sensor dropped out %ld times", invalid_after_start);
  }
  // Sensor curve.
  {
    PressureSensor s;
    SensorCal cal;
    cal.full_scale = 12.0f;
    cal.filter_tau = 0.0f;
    s.configure(cal);
    for (int i = 0; i < 30; i++)
      s.feed(2.5f, 0.01f);
    CHECK(s.valid() && std::fabs(s.bar() - 6.0f) < 1e-4f, "mid curve: %.4f", s.bar());
    for (int i = 0; i < 30; i++)
      s.feed(4.5f, 0.01f);
    CHECK(std::fabs(s.bar() - 12.0f) < 1e-3f, "full scale: %.4f", s.bar());
  }
}

// 1.4.0b4, step up with pressure present: only the mark (PumpController::arm_step, the button
// "Pressure step") arms it. After the mark, at a pressure of 1 bar or more, the pump runs at 100 %
// until the pressure (1.6 s ahead) is within 0.3 x the target; without the mark, or below 1 bar, the
// band is 0.7; a target ramp is no step; a change of the target cancels a waiting step; a mode
// change or a returning sensor drops the mark; the cap's loop has the band only on the mark.
static void test_step_up_with_pressure() {
  auto make = [](PumpController &c, float start_pressure, float first_target, float pmax = 0.0f) {
    ControlParams prm;
    prm.max_pressure = pmax;  // 0: the linear look-ahead (1.4.0b4 behavior); the saturating form has its own tests
    c.configure(prm, true);
    c.set_wanted_power(0.0f);
    c.step(0.01f, start_pressure);
    CHECK(c.request_mode(PumpMode::PRESSURE), "mode refused");
    c.set_target(first_target);
  };
  auto hold = [](PumpController &c, float pressure, int steps) {
    float lv = 0.0f;
    for (int i = 0; i < steps; i++)
      lv = c.step(0.01f, pressure);
    return lv;
  };
  // 3 bar held at 3.7 bar, then the target steps to 9 bar and the mark follows.
  {
    PumpController c, u;  // marked / unmarked
    make(c, 3.7f, 3.0f);
    make(u, 3.7f, 3.0f);
    hold(c, 3.7f, 300);
    hold(u, 3.7f, 300);
    c.set_target(9.0f);
    u.set_target(9.0f);
    c.arm_step();
    float lv = c.step(0.01f, 3.7f);
    const float lu = u.step(0.01f, 3.7f);
    CHECK(lv > 99.99f, "marked step at 3.7 bar not at 100 %%: %.2f", lv);
    CHECK(lu < 99.0f, "unmarked step ran at full power: %.2f", lu);
    lv = hold(c, 3.7f, 50);
    CHECK(lv > 99.99f, "marked step lost full power at a steady pressure: %.2f", lv);
    CHECK(c.step_waiting(), "the marked step is not waiting for the hand-over");
    // The pressure rises 1.5 bar/s, below the rise noise: the loop sees no lead and takes over at
    // 9 - 0.3 x 9 = 6.3 bar, without a jump in power.
    float prev = 100.0f, worst_drop = 0.0f, p = 3.7f;
    bool in_band = false;
    for (int i = 0; i < 500; i++) {
      p += 0.015f;
      lv = c.step(0.01f, p);
      if (!in_band && lv < 99.99f) {
        in_band = true;
        CHECK(p > 6.0f && p < 6.7f, "hand-over at %.2f bar", p);
      }
      if (in_band)
        worst_drop = std::max(worst_drop, prev - lv);
      prev = lv;
    }
    CHECK(in_band, "the loop never took over");
    CHECK(worst_drop < 6.0f, "step in power at the hand-over: %.2f points", worst_drop);
  }
  // The default setting (max pressure 9 bar, the saturating look-ahead): the same step, the hand-over is pinned.
  // (The first block runs with 0, as in 1.4.0b4; the seed there divides by max(0, 1) and is not under test.)
  {
    PumpController c;
    make(c, 3.7f, 3.0f, 9.0f);
    hold(c, 3.7f, 300);
    c.set_target(9.0f);
    c.arm_step();
    float lv = c.step(0.01f, 3.7f);
    CHECK(lv > 99.99f, "default maximum: marked step not at full power: %.2f", lv);
    float p = 3.7f, handover = 0.0f;
    for (int i = 0; i < 500 && handover == 0.0f; i++) {
      p += 0.015f;
      lv = c.step(0.01f, p);
      if (lv < 99.99f)
        handover = p;
    }
    CHECK(handover > 7.2f && handover < 7.4f, "default maximum: hand-over at %.2f bar (7.30 expected)", handover);
  }
  // Pin the band: a constant pressure, the target 9 bar, no rise (reach = the pressure): the gap
  // 9 - p is above 0.3 x 9 = 2.7 bar at 6.2 bar (full power) and below it at 6.4 bar (the loop acts).
  for (int k = 0; k < 2; k++) {
    const float pressure = k == 0 ? 6.2f : 6.4f;
    PumpController c;
    make(c, pressure, 9.0f);
    hold(c, pressure, 300);
    c.set_target(8.9f);  // a small move first: the loop is in control
    hold(c, pressure, 50);
    c.set_target(9.0f);
    c.arm_step();
    const float lv = c.step(0.01f, pressure);
    if (k == 0)
      CHECK(lv > 99.99f, "6.2 bar: not at full power in band 0.3: %.2f", lv);
    else
      CHECK(lv < 99.99f, "6.4 bar: full power although within band 0.3: %.2f", lv);
  }
  // Mark below 1 bar lapses: the output is the unmarked one's.
  {
    PumpController c, u;
    make(c, 0.95f, 2.0f);
    make(u, 0.95f, 2.0f);
    hold(c, 0.95f, 300);
    hold(u, 0.95f, 300);
    c.set_target(2.6f);
    u.set_target(2.6f);
    c.arm_step();
    CHECK(c.step(0.01f, 0.95f) == u.step(0.01f, 0.95f), "a mark below 1 bar changed the output");
    for (int i = 0; i < 100; i++)
      CHECK(c.step(0.01f, 1.2f) == u.step(0.01f, 1.2f), "a lapsed mark acted later");
  }
  // A ramp of the target without a mark: never a step.
  {
    PumpController c;
    make(c, 3.7f, 3.0f);
    hold(c, 3.7f, 300);
    float target = 3.0f, lv = 100.0f;
    // 3 -> 12.25 bar in 0.25 steps (37 steps). At a steady 3.7 bar the old band 0.7 saturates only above
    // 12.33 bar (the pressure below 0.3 x target); every step must be controlled.
    for (int i = 0; i < 37; i++) {
      target += 0.25f;
      c.set_target(target);
      lv = c.step(0.01f, 3.7f);
      CHECK(lv < 99.0f, "ramp step %d ran at full power: %.2f", i, lv);
    }
  }
  // A new target before the hand-over cancels the waiting step.
  {
    PumpController c, u;
    make(c, 3.7f, 3.0f);
    make(u, 3.7f, 3.0f);
    hold(c, 3.7f, 300);
    hold(u, 3.7f, 300);
    c.set_target(9.0f);
    u.set_target(9.0f);
    c.arm_step();
    CHECK(c.step(0.01f, 3.7f) > 99.99f, "marked step not at full power");
    u.step(0.01f, 3.7f);
    c.set_target(8.0f);
    u.set_target(8.0f);
    CHECK(c.step_waiting(), "the step is not waiting");
    c.step(0.01f, 3.7f);
    u.step(0.01f, 3.7f);
    CHECK(!c.step_waiting(), "a changed target did not cancel the waiting step");
  }
  // A mark is dropped by a mode change and by a returning sensor; mode power ignores it.
  {
    // The same step with the mark kept (k = 0) and with a mode change after the mark (k = 1):
    // the dropped mark leaves the loop at its seed, far below 100 %.
    float kept = 0.0f, dropped = 0.0f;
    for (int k = 0; k < 2; k++) {
      PumpController c;
      make(c, 3.7f, 3.0f);
      hold(c, 3.7f, 300);
      c.set_target(9.0f);
      c.arm_step();
      if (k == 1) {
        CHECK(c.request_mode(PumpMode::POWER), "power refused");
        CHECK(c.request_mode(PumpMode::PRESSURE), "pressure refused");
        c.set_target(9.0f);
      }
      (k == 0 ? kept : dropped) = c.step(0.01f, 3.7f);
    }
    CHECK(kept > 99.99f, "the kept mark gave %.2f", kept);
    CHECK(dropped < 60.0f, "a mode change did not drop the mark: %.2f", dropped);
    PumpController u;
    make(u, 3.7f, 9.0f);
    hold(u, 3.7f, 300);
    u.arm_step();
    u.step(0.01f, NAN);  // the sensor drops out ...
    u.step(0.01f, 3.7f); // ... and comes back: the loop restarts, the mark is gone
    float last = 0;
    for (int i = 0; i < 5; i++)
      last = u.step(0.01f, 3.7f);
    PumpController w;
    make(w, 3.7f, 9.0f);
    hold(w, 3.7f, 300);
    w.step(0.01f, NAN);
    w.step(0.01f, 3.7f);
    float lastw = 0;
    for (int i = 0; i < 5; i++)
      lastw = w.step(0.01f, 3.7f);
    CHECK(last == lastw, "a returning sensor kept the mark: %.2f vs %.2f", last, lastw);
  }
  // The mark in the order the integration sends: mode, target, mark (flow -> pressure phase).
  {
    PumpController c, u;
    for (PumpController *p : {&c, &u}) {
      ControlParams prm;
      p->configure(prm, true);
      p->set_wanted_power(0.0f);
      p->step(0.01f, 3.7f);
    }
    CHECK(c.request_mode(PumpMode::PRESSURE) && u.request_mode(PumpMode::PRESSURE), "mode refused");
    c.set_target(9.0f);
    u.set_target(9.0f);
    c.arm_step();
    const float lv = c.step(0.01f, 3.7f), lu = u.step(0.01f, 3.7f);
    CHECK(lv > 99.99f, "mode, target, mark: no full power (%.2f)", lv);
    (void) lu;
  }
  // The cap's loop (a pressure phase with a flow limit): the mark gives it band 0.3, a plain cap has none.
  {
    PumpController c, u;
    for (PumpController *p : {&c, &u}) {
      ControlParams prm;
      p->configure(prm, true);
      p->set_wanted_power(80.0f);
      p->step(0.01f, 3.7f);
      CHECK(p->request_mode(PumpMode::CAP), "cap refused");
      p->set_cap(3.0f);
    }
    hold(c, 3.7f, 300);
    hold(u, 3.7f, 300);
    c.set_cap(9.0f);
    u.set_cap(9.0f);
    c.arm_step();
    const float lv = c.step(0.01f, 3.7f), lu = u.step(0.01f, 3.7f);
    CHECK(lv > lu, "the mark did not lift the cap's power: %.2f vs %.2f", lv, lu);
  }
}

// 1.4.0b5, saturating look-ahead after a marked step (pressure_model.approach): the look-ahead is an approach to
// ``max_pressure`` while a marked step is active; the same outputs as the Python model (the reference above).
static void test_saturating_lookahead() {
  // approach(): the form and its edge cases.
  CHECK(std::fabs(approach(4.0f, 3.0f, 1e-4f, 9.0f) - (4.0f + 3e-4f)) < 1e-4f, "same initial slope");
  CHECK(std::fabs(approach(4.0f, 3.0f, 1.6f, 9.0f) - (9.0f - 5.0f * std::exp(-1.6f * 3.0f / 5.0f))) < 1e-5f, "form");
  CHECK(approach(5.0f, 0.0f, 1.6f, 9.0f) == 5.0f, "no rise");
  CHECK(approach(5.0f, 2.0f, 0.0f, 9.0f) == 5.0f, "no lead");
  CHECK(approach(9.0f, 2.0f, 1.6f, 9.0f) == 9.0f, "at the maximum");
  CHECK(approach(9.5f, 2.0f, 1.6f, 9.0f) == 9.5f, "above the maximum");
  CHECK(approach(5.0f, 2.0f, 1.6f, 0.0f) == 5.0f + 1.6f * 2.0f, "no maximum: the line");
  CHECK(approach(5.0f, 2.0f, 1.6f, -3.0f) == 5.0f + 1.6f * 2.0f, "negative maximum: the line");
  CHECK(approach_limit(9.0f, 6.0f) == 9.0f && approach_limit(8.0f, 9.0f) == 9.0f && approach_limit(0.0f, 9.0f) == 0.0f,
        "limit");

  // The pressure of the brew 2026-12-16 07:22 (raw/ha-snapshots/2026-12-16-bezug-0722-druckregelung-1-4-0b4.md) after
  // the mark, linear between the recorded points (t s from the mark, bar).
  static const float T[] = {0.0f, 0.14f, 0.25f, 0.49f, 0.61f, 0.71f, 0.81f, 1.10f, 1.60f, 2.10f, 3.10f, 4.10f, 6.10f};
  static const float P[] = {2.80f, 2.79f, 2.90f, 3.70f, 4.19f, 4.65f, 5.28f, 5.89f, 6.94f, 7.40f, 8.01f, 8.03f, 8.00f};
  auto brew = [](float t) {
    for (int i = 0; i + 1 < 13; i++)
      if (t <= T[i + 1])
        return P[i] + (P[i + 1] - P[i]) * (t - T[i]) / (T[i + 1] - T[i]);
    return P[12];
  };
  auto run = [&](float pmax, bool mark, float *lowest, float *at_end, bool *saturating_after) {
    ControlParams prm;
    prm.max_pressure = pmax;
    PumpController c;
    c.configure(prm, true);
    c.set_wanted_power(0.0f);
    c.step(0.01f, 2.8f);
    CHECK(c.request_mode(PumpMode::PRESSURE), "mode refused");
    c.set_target(3.0f);
    for (int i = 0; i < 300; i++)
      c.step(0.01f, 2.8f);
    c.set_target(9.0f);
    if (mark)
      c.arm_step();
    *lowest = 100.0f;
    *saturating_after = false;
    float lv = 100.0f;
    for (int i = 0; i < 500; i++) {
      const float p = brew(i * 0.01f);
      lv = c.step(0.01f, p);
      if (p < 8.0f)
        *lowest = std::min(*lowest, lv);
      if (i == 5)
        CHECK(c.step_saturating() == mark, "active step at the start: %d", (int) c.step_saturating());
    }
    *saturating_after = c.step_saturating();
    *at_end = lv;
    return lv;
  };
  float lo_new, end_new, lo_lin, end_lin, lo_plain, end_plain;
  bool sat_new, sat_lin, sat_plain;
  run(9.0f, true, &lo_new, &end_new, &sat_new);
  run(0.0f, true, &lo_lin, &end_lin, &sat_lin);
  run(9.0f, false, &lo_plain, &end_plain, &sat_plain);
  // The symptom: the linear look-ahead cuts the power to about half; the approach does not.
  CHECK(lo_lin < 60.0f, "the linear form did not cut the power: %.1f", lo_lin);
  CHECK(lo_new >= 80.0f, "the saturating form cut the power: %.1f", lo_new);
  CHECK(end_new > 99.99f, "the power is not 100 %% after the approach: %.1f", end_new);
  // The step ends at the first reach of the target within the tolerance; the pressure here stays at 8 bar.
  CHECK(sat_new && sat_lin, "the step of a pressure that never reaches the target stays active: %d %d", (int) sat_new, (int) sat_lin);
  // Without a mark: the 1.4.0b4 outputs (the saturating form is for a marked step only).
  CHECK(!sat_plain, "an unmarked step saturates");

  // Without a mark the outputs are the linear ones, to the last digit, for any maximum.
  for (float pmax : {0.0f, 7.0f, 9.0f, 16.0f}) {
    ControlParams prm_a, prm_b;
    prm_a.max_pressure = pmax;
    prm_b.max_pressure = 0.0f;
    PumpController a, b;
    a.configure(prm_a, true);
    b.configure(prm_b, true);
    for (PumpController *c : {&a, &b}) {
      c->set_wanted_power(0.0f);
      c->step(0.01f, 2.8f);
      c->request_mode(PumpMode::PRESSURE);
      c->set_target(3.0f);
    }
    for (int i = 0; i < 300; i++) {
      a.step(0.01f, 2.8f);
      b.step(0.01f, 2.8f);
    }
    a.set_target(9.0f);
    b.set_target(9.0f);
    for (int i = 0; i < 500; i++) {
      const float p = brew(i * 0.01f);
      CHECK(a.step(0.01f, p) == b.step(0.01f, p), "an unmarked step differs with max pressure %.1f", pmax);
    }
  }

  // (The flag says a marked step is active; without a usable maximum the form stays linear.)
  // The step ends when the pressure first reaches the target (within the tolerance) and does not come back.
  {
    ControlParams prm;
    PumpController c;
    c.configure(prm, true);
    c.set_wanted_power(0.0f);
    c.step(0.01f, 2.8f);
    c.request_mode(PumpMode::PRESSURE);
    c.set_target(3.0f);
    for (int i = 0; i < 300; i++)
      c.step(0.01f, 2.8f);
    c.set_target(9.0f);
    c.arm_step();
    bool ended = false, back = false;
    float p = 2.8f;
    for (int i = 0; i < 1200; i++) {
      p = i < 600 ? std::min(9.2f, 2.8f + 0.02f * i) : std::max(6.0f, 9.2f - 0.02f * (i - 700));  // up, hold, dip
      if (i > 700)
        p = std::min(9.2f, 6.0f + 0.02f * (i - 700) * 1.0f);
      c.step(0.01f, p);
      if (!c.step_saturating())
        ended = true;
      else if (ended)
        back = true;
    }
    CHECK(ended && !back, "the active step did not end at the first reach (ended %d, back %d)", (int) ended, (int) back);
  }
  // A new target ends it; a marked step down ends it at once.
  {
    ControlParams prm;
    PumpController c;
    c.configure(prm, true);
    c.set_wanted_power(0.0f);
    c.step(0.01f, 3.7f);
    c.request_mode(PumpMode::PRESSURE);
    c.set_target(3.0f);
    for (int i = 0; i < 300; i++)
      c.step(0.01f, 3.7f);
    c.set_target(9.0f);
    c.arm_step();
    c.step(0.01f, 3.7f);
    CHECK(c.step_saturating(), "marked step not saturating");
    c.set_target(9.5f);
    c.step(0.01f, 3.7f);
    CHECK(!c.step_saturating(), "a new target did not end the step");
    c.set_target(4.0f);
    c.arm_step();
    for (int i = 0; i < 5; i++)
      c.step(0.01f, 8.8f);
    CHECK(!c.step_saturating(), "a marked step down is saturating");
  }
  // A new mark during an active step starts a new one with the new target.
  {
    ControlParams prm;
    PumpController c;
    c.configure(prm, true);
    c.set_wanted_power(0.0f);
    c.step(0.01f, 2.0f);
    c.request_mode(PumpMode::PRESSURE);
    c.set_target(3.0f);
    for (int i = 0; i < 300; i++)
      c.step(0.01f, 2.0f);
    c.set_target(6.0f);
    c.arm_step();
    c.step(0.01f, 2.1f);
    CHECK(c.step_saturating(), "first mark");
    c.set_target(9.0f);
    c.arm_step();
    c.step(0.01f, 2.5f);
    CHECK(c.step_saturating(), "second mark during the active step ended it");
  }
  // R4: a change of the cap ends the active step of the cap's loop (a mark on the old cap does not carry over).
  {
    ControlParams prm;
    PumpController c;
    c.configure(prm, true);
    c.set_wanted_power(80.0f);
    c.step(0.01f, 3.7f);
    CHECK(c.request_mode(PumpMode::CAP), "cap refused");
    c.set_cap(3.0f);
    for (int i = 0; i < 300; i++)
      c.step(0.01f, 3.7f);
    c.set_cap(9.0f);
    c.arm_step();
    c.step(0.01f, 3.7f);
    CHECK(c.step_saturating(), "marked cap step not saturating");
    c.step(0.01f, 3.7f);
    CHECK(c.step_saturating(), "the cap step ended without a cause");
    c.set_cap(8.0f);  // far above the pressure: only the change of the cap can end it
    c.step(0.01f, 3.7f);
    CHECK(!c.step_saturating(), "a changed cap did not end the active step");
  }
  // The cap's loop: the mark makes it saturate, a plain cap never does; the mark in mode power does nothing.
  for (int marked = 0; marked < 2; marked++) {
    ControlParams prm;
    PumpController c;
    c.configure(prm, true);
    c.set_wanted_power(80.0f);
    c.step(0.01f, 3.7f);
    CHECK(c.request_mode(PumpMode::CAP), "cap refused");
    c.set_cap(3.0f);
    for (int i = 0; i < 300; i++)
      c.step(0.01f, 3.7f);
    c.set_cap(9.0f);
    if (marked)
      c.arm_step();
    c.step(0.01f, 3.7f);
    CHECK(c.step_saturating() == (marked == 1), "cap loop saturating %d with mark %d", (int) c.step_saturating(), marked);
  }
  {
    ControlParams prm;
    PumpController c;
    c.configure(prm, true);
    c.set_wanted_power(60.0f);
    c.arm_step();
    c.step(0.01f, 3.7f);
    CHECK(!c.step_saturating(), "the mark in mode power saturates");
  }
  // The maximum pressure at run time (the device number): a controller configured with 0 that gets 9 bar before
  // the mark gives the outputs of one configured with 9; NaN is ignored.
  {
    ControlParams a_prm, b_prm;
    a_prm.max_pressure = 0.0f;
    b_prm.max_pressure = 9.0f;
    PumpController a, b;
    a.configure(a_prm, true);
    b.configure(b_prm, true);
    for (PumpController *c : {&a, &b}) {
      c->set_wanted_power(0.0f);
      c->step(0.01f, 2.8f);
      c->request_mode(PumpMode::PRESSURE);
      c->set_target(3.0f);
    }
    for (int i = 0; i < 300; i++) {
      a.step(0.01f, 2.8f);
      b.step(0.01f, 2.8f);
    }
    a.set_max_pressure(NAN);
    CHECK(a.max_pressure() == 0.0f, "NaN changed the maximum pressure");
    a.set_max_pressure(9.0f);
    a.set_target(9.0f);
    b.set_target(9.0f);
    a.arm_step();
    b.arm_step();
    for (int i = 0; i < 500; i++) {
      const float p = brew(i * 0.01f);
      CHECK(a.step(0.01f, p) == b.step(0.01f, p), "run-time maximum pressure differs at step %d", i);
    }
  }
  // The device number "Max pressure" is also the reference of the seed power: a value set at run time
  // gives the first level of a controller configured with it (seed = share x 100 x target / maximum).
  for (float pmax : {7.0f, 12.0f}) {
    float lv[2];
    for (int k = 0; k < 2; k++) {
      ControlParams prm;
      prm.handover_band = 0.0f;
      prm.max_pressure = k == 0 ? 9.0f : pmax;
      PumpController c;
      c.configure(prm, true);
      if (k == 0)
        c.set_max_pressure(pmax);  // configured with 9, the number then gives pmax
      c.set_wanted_power(0.0f);
      c.step(0.01f, 0.3f);
      c.request_mode(PumpMode::PRESSURE);
      c.set_target(6.0f);
      lv[k] = c.step(0.01f, 0.3f);
    }
    CHECK(lv[0] == lv[1], "seed with the maximum %.0f set at run time: %.3f, configured: %.3f", pmax, lv[0], lv[1]);
  }
  {
    ControlParams prm9, prm12;
    prm9.handover_band = prm12.handover_band = 0.0f;
    prm12.max_pressure = 12.0f;
    PumpController a, b;
    a.configure(prm9, true);
    b.configure(prm12, true);
    for (PumpController *c : {&a, &b}) {
      c->set_wanted_power(0.0f);
      c->step(0.01f, 0.3f);
      c->request_mode(PumpMode::PRESSURE);
      c->set_target(6.0f);
    }
    CHECK(a.step(0.01f, 0.3f) > b.step(0.01f, 0.3f), "a higher maximum gives a lower seed");
  }
  // Other machines: any maximum (1-16 bar) and target; a target above the maximum is its own limit.
  for (float pmax : {7.0f, 12.0f, 16.0f}) {
    for (float target : {5.0f, 9.0f, 14.0f}) {
      ControlParams prm;
      prm.max_pressure = pmax;
      PumpController c;
      c.configure(prm, true);
      c.set_wanted_power(0.0f);
      c.step(0.01f, 3.0f);
      c.request_mode(PumpMode::PRESSURE);
      c.set_target(2.5f);
      for (int i = 0; i < 300; i++)
        c.step(0.01f, 3.0f);
      c.set_target(target);
      c.arm_step();
      float lv = 0.0f;
      for (int i = 0; i < 50; i++)
        lv = c.step(0.01f, 3.0f + 0.05f * i);
      CHECK(std::isfinite(lv) && lv >= 1.0f && lv <= 100.0f, "pmax %.0f target %.0f: level %.2f", pmax, target, lv);
      CHECK(c.step_saturating() == (3.0f < target - 0.1f), "pmax %.0f target %.0f: saturating %d", pmax, target, (int) c.step_saturating());
    }
  }
}

// 1.4.0b5, the device number "Max pressure": the start value after a restart and the range (pump_logic.h).
// Preference load/save and the order restore -> configure are ESPHome API, checked in the Python tests (source check).
static void test_max_pressure_number_logic() {
  // A saved value in range wins over the YAML value; the range ends are inside.
  CHECK(choose_max_pressure(true, 7.5f, 9.0f) == 7.5f, "saved value not used");
  CHECK(choose_max_pressure(true, 1.0f, 9.0f) == 1.0f && choose_max_pressure(true, 16.0f, 9.0f) == 16.0f, "range ends");
  // Nothing saved, or a saved value that is not usable: the YAML value.
  CHECK(choose_max_pressure(false, 7.5f, 9.0f) == 9.0f, "no saved value: not the YAML value");
  CHECK(choose_max_pressure(false, 0.0f, 12.0f) == 12.0f, "unset preference read as a value");
  CHECK(choose_max_pressure(true, NAN, 9.0f) == 9.0f, "NaN saved");
  CHECK(choose_max_pressure(true, INFINITY, 9.0f) == 9.0f && choose_max_pressure(true, -INFINITY, 9.0f) == 9.0f, "inf saved");
  CHECK(choose_max_pressure(true, 0.9f, 9.0f) == 9.0f && choose_max_pressure(true, 16.5f, 9.0f) == 9.0f, "out of range saved");
  CHECK(choose_max_pressure(true, -3.0f, 6.0f) == 6.0f, "negative saved");
  // The value for the controller: inside the range, NaN stays NaN.
  CHECK(clamp_max_pressure(9.0f) == 9.0f && clamp_max_pressure(0.2f) == 1.0f && clamp_max_pressure(40.0f) == 16.0f, "clamp");
  CHECK(std::isnan(clamp_max_pressure(NAN)) && std::isnan(clamp_max_pressure(INFINITY)), "clamp of a non-number");
  // After a restart: the restored value reaches the look-ahead limit and the seed of a controller (three machines).
  for (float saved : {6.0f, 9.0f, 12.0f}) {
    float lv[2];
    for (int k = 0; k < 2; k++) {
      ControlParams prm;
      prm.handover_band = 0.0f;
      prm.max_pressure = k == 0 ? 9.0f : saved;  // k 0: the YAML value 9, then the number restores `saved`
      PumpController c;
      if (k == 0)
        prm.max_pressure = choose_max_pressure(true, saved, 9.0f);
      c.configure(prm, true);
      c.set_wanted_power(0.0f);
      c.step(0.01f, 0.0f);
      c.request_mode(PumpMode::PRESSURE);
      c.set_target(3.0f);
      lv[k] = c.step(0.01f, 0.0f);
      CHECK(c.max_pressure() == saved, "the controller holds %.1f, not the restored %.1f", c.max_pressure(), saved);
    }
    CHECK(lv[0] == lv[1], "restored value %.1f: seed %.3f vs %.3f", saved, lv[0], lv[1]);
  }
  // Different maxima give different seeds (the value is used, not dropped).
  {
    float lv[2];
    int k = 0;
    for (float saved : {6.0f, 12.0f}) {
      ControlParams prm;
      prm.handover_band = 0.0f;
      prm.max_pressure = choose_max_pressure(true, saved, 9.0f);
      PumpController c;
      c.configure(prm, true);
      c.set_wanted_power(0.0f);
      c.step(0.01f, 0.0f);
      c.request_mode(PumpMode::PRESSURE);
      c.set_target(3.0f);
      lv[k++] = c.step(0.01f, 0.0f);
    }
    CHECK(lv[0] > lv[1] + 1.0f, "the seed does not follow the maximum: %.2f vs %.2f", lv[0], lv[1]);
  }
}

// ============================================================================
// 6. Mode flow (1.5.0): target flow + pressure -> power (feed-forward)
// ============================================================================

// The plant of the tests above is affine: q_in = q0 (1 - P / p0) drive, drive linear in the power
// above its minimum 10 %. The model that describes it exactly: a = q0, b = -q0 / p0, gamma 1,
// F_model = F_pump = 10.
static void model_of_plant(PumpController &c, const Plant &pl, float trim = 1.0f) {  // trim: all three levels
  c.set_flow_param(FlowParam::A, (float) pl.q0);
  c.set_flow_param(FlowParam::B, (float) (-pl.q0 / pl.p0));
  c.set_flow_param(FlowParam::GAMMA, 1.0f);
  c.set_flow_param(FlowParam::F_MODEL, 10.0f);
  c.set_flow_param(FlowParam::F_PUMP, 10.0f);
  c.set_flow_param(FlowParam::LEVEL_VLO, trim);
  c.set_flow_param(FlowParam::LEVEL_LO, trim);
  c.set_flow_param(FlowParam::LEVEL_HI, trim);
}

static void test_flow_mode() {
  // (a) The inverse: forward model of the power gives the target back (several machines), clamps.
  {
    struct M {
      float a, b, gamma, fm, fp, lo, hi, vlo;
    };
    const M machines[] = {{8.0f, -0.53f, 1.0f, 10.0f, 10.0f, 1.0f, 1.0f, 1.0f},
                          {10.0f, -0.65f, 1.4f, 4.0f, 12.0f, 0.945f, 1.155f, 0.85f},
                          {6.0f, -0.39f, 0.7f, 0.0f, 0.0f, 1.08f, 0.72f, 1.3f}};
    for (const M &m : machines) {
      FlowFeedForward ff;
      ff.set(FlowParam::A, m.a);
      ff.set(FlowParam::B, m.b);
      ff.set(FlowParam::GAMMA, m.gamma);
      ff.set(FlowParam::F_MODEL, m.fm);
      ff.set(FlowParam::F_PUMP, m.fp);
      ff.set(FlowParam::LEVEL_LO, m.lo);
      ff.set(FlowParam::LEVEL_HI, m.hi);
      ff.set(FlowParam::LEVEL_VLO, m.vlo);
      for (float p : {0.0f, 1.0f, 2.0f, 3.5f, 4.0f, 5.0f, 6.0f, 7.25f, 8.0f}) {
        const float qfull = ff.scale(p) * ff.q_full(p);
        for (float frac : {0.2f, 0.5f, 0.8f}) {
          const float target = frac * qfull;
          const float u = ff.power(target, p);
          // forward: g(u) = (profile_percent(u, F_model) / 100) ** gamma
          const float prof = std::max(0.0f, (u - m.fm) / (100.0f - m.fm) * 100.0f);
          const float q = qfull * std::pow(prof / 100.0f, m.gamma);
          if (u > m.fp + 1e-3f)
            CHECK(std::fabs(q - target) < 1e-3f * std::max(1.0f, target), "round trip: P %.1f frac %.1f: %.4f vs %.4f", p, frac, q, target);
          CHECK(u >= m.fp - 1e-4f && u <= 100.0f, "power %.2f outside [%.1f, 100]", u, m.fp);
        }
      }
      // A target above the flow at full power: 100 %. Target 0: the pump minimum.
      CHECK(ff.power(100.0f, 3.0f) == 100.0f, "target above the reserve");
      CHECK(ff.power(0.0f, 3.0f) == m.fp, "target 0 gives the pump minimum: %.2f", ff.power(0.0f, 3.0f));
      CHECK(ff.power(NAN, 3.0f) == ff.power(0.0f, 3.0f), "a NaN target counts as 0");
    }
    // Stall / OPV range: no flow reserve -> 100 %.
    FlowFeedForward ff;
    ff.set(FlowParam::A, 8.0f);
    ff.set(FlowParam::B, -0.52f);  // k = 0.065: Q_full <= 0.1 a above 13.85 bar
    CHECK(ff.power(1.0f, 14.0f) == 100.0f && ff.power(1.0f, 20.0f) == 100.0f, "no reserve near stall");
    CHECK(ff.power(1.0f, 13.0f) < 100.0f, "reserve just below the stall share");
    CHECK(ff.power(1.0f, 2.0f) < 100.0f, "reserve at 2 bar");
    // The levels: linear between the three band centres, constant below the lowest and above the highest.
    CHECK(FLOW_PARAM_COUNT == 8 && (size_t) FlowParam::LEVEL_VLO == 7, "parameter count %zu", FLOW_PARAM_COUNT);
    CHECK(FLOW_BAND_VLO_BAR == 2.0f && FLOW_BAND_LO_BAR == 5.0f && FLOW_BAND_HI_BAR == 7.25f, "band centres");
    ff.set(FlowParam::LEVEL_VLO, 0.6f);
    ff.set(FlowParam::LEVEL_LO, 0.8f);
    ff.set(FlowParam::LEVEL_HI, 1.2f);
    CHECK(ff.scale(0.0f) == 0.6f && ff.scale(0.5f) == 0.6f && ff.scale(FLOW_BAND_VLO_BAR) == 0.6f, "constant below the lowest centre");
    CHECK(ff.scale(FLOW_BAND_LO_BAR) == 0.8f, "at the middle centre: %.6f", ff.scale(FLOW_BAND_LO_BAR));
    CHECK(ff.scale(9.0f) == 1.2f && ff.scale(FLOW_BAND_HI_BAR) == 1.2f && ff.scale(30.0f) == 1.2f, "above the high centre");
    CHECK(std::fabs(ff.scale(3.5f) - 0.7f) < 1e-5f, "middle of vlo..lo: %.6f", ff.scale(3.5f));
    CHECK(std::fabs(ff.scale(0.5f * (FLOW_BAND_LO_BAR + FLOW_BAND_HI_BAR)) - 1.0f) < 1e-5f, "middle of lo..hi");
    CHECK(std::fabs(ff.scale(2.5f) - (0.6f + (0.8f - 0.6f) / 3.0f * 0.5f)) < 1e-5f, "2.5 bar: %.6f", ff.scale(2.5f));
    {  // continuous and monotonic between the centres (0.6 < 0.8 < 1.2)
      float last = ff.scale(0.0f);
      for (float p = 0.0f; p <= 9.0f; p += 0.05f) {
        const float s = ff.scale(p);
        CHECK(s >= last - 1e-6f && s - last < 0.02f, "scale jumps or falls at %.2f bar: %.5f after %.5f", p, s, last);
        last = s;
      }
    }
    // A value that is not a number is ignored; ranges are clamped (the new level too).
    ff.set(FlowParam::LEVEL_VLO, NAN);
    CHECK(ff.get(FlowParam::LEVEL_VLO) == 0.6f, "NaN written to the very low level");
    ff.set(FlowParam::LEVEL_VLO, 50.0f);
    CHECK(ff.get(FlowParam::LEVEL_VLO) == FLOW_PARAM_SPEC[(size_t) FlowParam::LEVEL_VLO].max, "clamp max very low");
    ff.set(FlowParam::LEVEL_VLO, 0.0f);
    CHECK(ff.get(FlowParam::LEVEL_VLO) == FLOW_PARAM_SPEC[(size_t) FlowParam::LEVEL_VLO].min, "clamp min very low");
    ff.set(FlowParam::LEVEL_VLO, 0.6f);
    // A value that is not a number is ignored; ranges are clamped.
    ff.set(FlowParam::LEVEL_HI, NAN);
    CHECK(ff.get(FlowParam::LEVEL_HI) == 1.2f, "NaN written");
    ff.set(FlowParam::LEVEL_HI, 50.0f);
    CHECK(ff.get(FlowParam::LEVEL_HI) == FLOW_PARAM_SPEC[(size_t) FlowParam::LEVEL_HI].max, "clamp");
    FlowFeedForward none;
    CHECK(!none.usable() && none.power(2.0f, 3.0f) == 100.0f, "without a model: 100 %%");
  }
  // (b) Mode flow is refused without a valid sensor and without a model; other modes unchanged.
  {
    PumpController c;
    c.configure(ControlParams(), false);
    CHECK(!c.request_mode(PumpMode::FLOW), "flow accepted without a sensor");
    PumpController d;
    d.configure(ControlParams(), true);
    d.step(0.01f, 3.0f);
    CHECK(!d.request_mode(PumpMode::FLOW) && d.mode() == PumpMode::POWER, "flow accepted without a model");
    d.set_flow_param(FlowParam::A, 8.0f);
    CHECK(d.request_mode(PumpMode::FLOW) && d.mode() == PumpMode::FLOW, "flow refused with sensor and model");
    CHECK(d.request_mode(PumpMode::POWER), "back to power");
  }
  // (c) Failsafes. Invalid pressure: 100 %; model gone: 100 %; API lost: target and model held.
  {
    PumpController c;
    c.configure(ControlParams(), true);
    c.set_api_connected(true);
    c.step(0.01f, 3.0f);
    c.set_flow_param(FlowParam::A, 8.0f);
    c.set_flow_param(FlowParam::B, -0.5f);
    c.set_flow_param(FlowParam::F_MODEL, 10.0f);
    c.set_flow_param(FlowParam::F_PUMP, 10.0f);
    c.set_target_flow(2.0f);
    CHECK(c.request_mode(PumpMode::FLOW), "refused");
    const float lv = c.step(0.01f, 3.0f);
    CHECK(lv > 10.0f && lv < 90.0f, "feed-forward level %.2f", lv);
    CHECK(c.step(0.01f, NAN) == 100.0f, "invalid pressure: not 100 %%");
    CHECK(c.mode() == PumpMode::FLOW, "an invalid pressure changed the mode");
    CHECK(c.step(0.01f, 3.0f) == lv, "after the sensor is back: %.2f vs %.2f", c.step(0.01f, 3.0f), lv);
    c.set_api_connected(false);
    CHECK(c.mode() == PumpMode::FLOW && c.target_flow() == 2.0f, "API loss changed mode or target");
    CHECK(c.step(0.01f, 3.0f) == lv, "API lost: level not held: %.2f vs %.2f", c.step(0.01f, 3.0f), lv);
    CHECK(c.flow_model().get(FlowParam::A) == 8.0f && c.flow_model().get(FlowParam::B) == -0.5f, "model changed on API loss");
    c.set_api_connected(true);
    CHECK(c.step(0.01f, 3.0f) == lv, "reconnect changed the level");
    c.set_flow_param(FlowParam::A, 0.0f);  // the model written as "none": 100 %
    CHECK(c.step(0.01f, 3.0f) == 100.0f, "unusable model: not 100 %%");
  }
  // (d) No zero crossing in mode flow: the watchdog puts the output on (the PSM core knows no modes).
  {
    std::vector<int> log;
    PsmCore core;
    core.divider = 1;
    core.timeout_us = 30000;
    ISRInternalGPIOPin out;
    out.log = &log;
    core.value = 40;  // a flow level
    int64_t t = 0;
    for (int i = 0; i < 20; i++) {
      t += 10000;
      const PsmCore::Result r = core.on_zero_cross(t);
      if (r == PsmCore::PASS)
        out.digital_write(true);
      else if (r == PsmCore::SKIP)
        out.digital_write(false);
    }
    CHECK(!core.failsafe, "failsafe with zero crossings");
    CHECK(!core.on_watchdog(t + 20000), "watchdog fired early");
    log.clear();
    CHECK(core.on_watchdog(t + 31000) && core.failsafe, "watchdog did not fire after 30 ms");
    out.digital_write(true);
    CHECK(!log.empty() && log.back() == 1, "output not on");
  }
  // (e) Closed loop: the plant of the pressure tests, described exactly by the model. The flow
  //     settles on the target at several pressures (three target flows, two resistances).
  for (double r : {1.5, 3.0}) {
    for (float target : {1.0f, 2.0f, 3.0f}) {
      Rig rig(r, 0.0, 3, false, 0.0);
      rig.plant.noise = 0.0;
      rig.plant.ripple = 0.0;
      rig.plant.sensor_avg = 0.0;
      model_of_plant(rig.ctl, rig.plant);
      rig.run(0.3);
      CHECK(rig.ctl.request_mode(PumpMode::FLOW), "refused");
      rig.ctl.set_target_flow(target);
      rig.run(10.0);
      const double flow = rig.plant.q;
      CHECK(std::fabs(flow - target) < 0.04 * target + 0.05, "R %.1f target %.1f g/s: settled at %.3f", r, target, flow);
    }
  }
  // (f) A cap in mode flow: min(feed-forward, cap loop). Far below the cap: the feed-forward;
  //     the target above what the cap allows: the pressure stays at the cap.
  {
    Rig rig(3.0, 0.0, 5, false, 0.0);
    model_of_plant(rig.ctl, rig.plant);
    rig.run(0.3);
    rig.ctl.set_cap(9.0f);  // 2 g/s is 6 bar: the cap is not reached
    CHECK(rig.ctl.request_mode(PumpMode::FLOW), "refused");
    rig.ctl.set_target_flow(2.0f);
    rig.run(10.0);
    CHECK(std::fabs(rig.plant.q - 2.0) < 0.15, "cap far above: flow %.3f", rig.plant.q);
    const float ff_level = (float) rig.level;
    Rig capped(3.0, 0.0, 5, false, 0.0);
    model_of_plant(capped.ctl, capped.plant);
    capped.run(0.3);
    capped.ctl.set_cap(3.0f);  // 3 bar: flow 1 g/s at most; the target 2 g/s wants 6 bar
    CHECK(capped.ctl.request_mode(PumpMode::FLOW), "refused");
    capped.ctl.set_target_flow(2.0f);
    // The whole run counts, from the first tick: the same bound as the cap tests of mode cap (0.5 bar).
    double max_p = 0.0, max_late = 0.0;
    for (int i = 0; i < 1500; i++) {
      capped.tick();
      max_p = std::max(max_p, capped.plant.p);
      if (capped.now > 4.0)
        max_late = std::max(max_late, capped.plant.p);
    }
    std::printf("flow cap 3 bar: peak %.3f bar over the whole run, %.3f bar after 4 s\n", max_p, max_late);
    CHECK(max_p <= 3.0 + 0.2, "cap violated in mode flow: %.2f bar", max_p);
    CHECK(max_late <= 3.0 + 0.1, "cap violated in mode flow after 4 s: %.2f bar", max_late);
    CHECK((float) capped.level < ff_level - 5.0f, "the cap did not lower the power: %u vs %.0f", capped.level, ff_level);
    // The level is never above the feed-forward alone.
    FlowFeedForward ff = capped.ctl.flow_model();
    CHECK((float) capped.level <= std::ceil(ff.power(2.0f, (float) capped.plant.p)) + 1.0f, "level above the feed-forward");
    // The cap off (0): the feed-forward alone again.
    capped.ctl.set_cap(0.0f);
    capped.run(8.0);
    CHECK(std::fabs(capped.plant.q - 2.0) < 0.15, "cap off: flow %.3f", capped.plant.q);
  }
  // (g) The target moves: the power follows at the next control step, no wait.
  {
    Rig rig(2.0, 0.0, 7, false, 0.0);
    rig.plant.noise = 0.0;
    rig.plant.ripple = 0.0;
    rig.plant.sensor_avg = 0.0;
    model_of_plant(rig.ctl, rig.plant);
    rig.run(0.3);
    CHECK(rig.ctl.request_mode(PumpMode::FLOW), "refused");
    rig.ctl.set_target_flow(2.0f);
    rig.run(6.0);
    const uint32_t before = rig.level;
    rig.ctl.set_target_flow(4.0f);
    rig.tick();
    CHECK(rig.level > before + 5, "the level did not move at once: %u -> %u", before, rig.level);
  }
  // (h) Restart: the parameters come back from the saved values, the target does not, the mode is power.
  {
    for (size_t i = 0; i < FLOW_PARAM_COUNT; i++) {
      const FlowParam w = static_cast<FlowParam>(i);
      const FlowParamSpec &sp = FLOW_PARAM_SPEC[i];
      const float mid = 0.5f * (sp.min + sp.max);
      CHECK(choose_flow_param(w, true, mid) == mid, "saved value %zu not used", i);
      CHECK(choose_flow_param(w, true, sp.min) == sp.min && choose_flow_param(w, true, sp.max) == sp.max, "range ends %zu", i);
      CHECK(choose_flow_param(w, false, mid) == sp.initial, "nothing saved %zu", i);
      CHECK(choose_flow_param(w, true, NAN) == sp.initial && choose_flow_param(w, true, INFINITY) == sp.initial, "NaN saved %zu", i);
      CHECK(choose_flow_param(w, true, sp.max + 1.0f) == sp.initial && choose_flow_param(w, true, sp.min - 1.0f) == sp.initial, "out of range saved %zu", i);
      CHECK(std::isnan(clamp_flow_param(w, NAN)) && clamp_flow_param(w, sp.max + 5.0f) == sp.max, "clamp %zu", i);
    }
    PumpController before;
    before.configure(ControlParams(), true);
    before.step(0.01f, 3.0f);
    before.set_flow_param(FlowParam::A, 9.5f);
    before.set_flow_param(FlowParam::GAMMA, 1.3f);
    before.set_flow_param(FlowParam::LEVEL_VLO, 0.77f);
    before.set_target_flow(2.5f);
    CHECK(before.request_mode(PumpMode::FLOW), "refused");
    // "Reboot": a fresh controller; the numbers restore the saved parameters, the target stays 0.
    // The order of PSMPump::setup(): the numbers restore their values first, then configure().
    PumpController after;
    for (size_t i = 0; i < FLOW_PARAM_COUNT; i++) {
      const FlowParam w = static_cast<FlowParam>(i);
      after.set_flow_param(w, choose_flow_param(w, true, before.flow_model().get(w)));
    }
    after.configure(ControlParams(), true);
    CHECK(after.mode() == PumpMode::POWER && after.target_flow() == 0.0f, "mode or target survived the restart");
    CHECK(after.flow_model().get(FlowParam::A) == 9.5f && after.flow_model().get(FlowParam::GAMMA) == 1.3f, "parameters lost");
    CHECK(after.flow_model().get(FlowParam::LEVEL_VLO) == 0.77f, "very low level lost");
    CHECK(choose_flow_param(FlowParam::LEVEL_VLO, false, 0.0f) == 1.0f, "very low level initial");
    after.step(0.01f, 3.0f);
    CHECK(after.request_mode(PumpMode::FLOW), "flow refused after the restart with the restored model");
  }
  // (i) Modes power, pressure and cap are untouched by the new mode (same level for the same input).
  {
    PumpController c;
    c.configure(ControlParams(), true);
    c.set_flow_param(FlowParam::A, 8.0f);
    c.set_wanted_power(33.0f);
    CHECK(c.step(0.01f, 4.0f) == 33.0f, "power mode");
    c.set_target_flow(3.0f);
    CHECK(c.step(0.01f, 4.0f) == 33.0f, "the flow target changed the power mode");
    CHECK(PumpMode::FLOW != PumpMode::CAP && (uint8_t) PumpMode::FLOW == 3, "mode index");
  }
  // (j) A pump minimum with a decimal: the whole-percent output never goes below it (rounded up, as
  //     HA's PowerGrid.floor_value). 0 < F < 0.5 must not switch the pump off.
  {
    struct C {
      float fp, want;
    };
    const C cases[] = {{12.3f, 13.0f}, {12.0f, 12.0f}, {12.5f, 13.0f}, {0.3f, 1.0f}, {0.1f, 1.0f}, {99.9f, 100.0f}, {0.0f, 0.0f}};
    for (const C &c : cases) {
      PumpController ctl;
      ctl.set_flow_param(FlowParam::A, 8.0f);
      ctl.set_flow_param(FlowParam::F_PUMP, c.fp);
      ctl.configure(ControlParams(), true);
      ctl.step(0.01f, 3.0f);
      CHECK(ctl.request_mode(PumpMode::FLOW), "refused");
      for (float target : {0.0f, 0.01f}) {  // 0: the pump minimum; tiny: the model power is below it
        ctl.set_target_flow(target);
        const float lv = ctl.step(0.01f, 3.0f);
        CHECK(psm_quantise(lv) == (uint32_t) c.want, "F %.1f target %g: level %.2f -> %u, want %.0f", c.fp, target, lv,
              (unsigned) psm_quantise(lv), c.want);
      }
    }
    // The model power itself (the reference of the Python mirror) stays unrounded.
    FlowFeedForward ff;
    ff.set(FlowParam::A, 8.0f);
    ff.set(FlowParam::F_PUMP, 12.3f);
    CHECK(std::fabs(ff.power(0.0f, 3.0f) - 12.3f) < 1e-4f && ff.level(0.0f, 3.0f) == 13.0f, "power / level");
  }
  std::printf("flow mode: inverse, failsafes, closed loop, cap, restart checked\n");
}

// The feed-forward against the Python model (flow_model.FlowParams.power_for) on a grid:
// flow_reference.txt (gen_flow_reference.py). Same power within float precision, same whole percent
// after psm_quantise (rows whose Python value lies within 0.01 of a .5 boundary are not compared there).
static void test_flow_matches_python() {
  std::ifstream f("flow_reference.txt");
  CHECK(f.good(), "flow_reference.txt not found (run from esphome/tests)");
  std::string line;
  size_t rows = 0, qrows = 0, stalled = 0, floor_rows = 0, mid_rows = 0;
  double worst = 0.0;
  while (std::getline(f, line)) {
    std::istringstream is(line);
    double target, p, a, b, vlo, lo, hi, gamma, fm, fp, power;
    int q;
    is >> target >> p >> a >> b >> vlo >> lo >> hi >> gamma >> fm >> fp >> power >> q;
    FlowFeedForward ff;
    ff.set(FlowParam::A, (float) a);
    ff.set(FlowParam::B, (float) b);
    ff.set(FlowParam::LEVEL_LO, (float) lo);
    ff.set(FlowParam::LEVEL_HI, (float) hi);
    ff.set(FlowParam::LEVEL_VLO, (float) vlo);
    ff.set(FlowParam::GAMMA, (float) gamma);
    ff.set(FlowParam::F_MODEL, (float) fm);
    ff.set(FlowParam::F_PUMP, (float) fp);
    const float got = ff.power((float) target, (float) p);
    const double err = std::fabs(got - power);
    worst = std::max(worst, err);
    CHECK(err < 0.01, "row %zu: target %g P %g: C++ %.5f vs Python %.5f", rows, target, p, got, power);
    const double frac = power - std::floor(power);
    if (std::fabs(frac - 0.5) > 0.01 && std::fabs(frac) > 0.01 && std::fabs(frac - 1.0) > 0.01) {
      CHECK((int) psm_quantise(got) == q, "row %zu: quantised %u vs %d (power %.5f)", rows, (unsigned) psm_quantise(got), q, power);
      qrows++;
    }
    if (power >= 100.0)
      stalled++;
    else if (power <= std::max(fp, 0.0) + 1e-9)
      floor_rows++;
    else
      mid_rows++;
    rows++;
  }
  CHECK(rows == 17496, "rows %zu", rows);
  CHECK(stalled > 500 && floor_rows > 500 && mid_rows > 2000, "grid does not cover the cases: 100 %% %zu, floor %zu, middle %zu", stalled, floor_rows, mid_rows);
  std::printf("flow: %zu reference rows (%zu at 100 %%, %zu at the pump minimum, %zu between), %zu whole-percent rows compared, worst deviation %.2e %%\n",
              rows, stalled, floor_rows, mid_rows, qrows, worst);
}

// ---------------------------------------------------------------------------
// The drive of a flow phase and the free cap (1.7.0, decision 0094)
// ---------------------------------------------------------------------------

// drive_reference.txt (gen_drive_reference.py): the same inputs, the same answers as the Python code.
static void test_drive_matches_python() {
  std::ifstream f("drive_reference.txt");
  CHECK(f.good(), "drive_reference.txt not found (run from esphome/tests)");
  std::string line;
  FlowFeedForward ff;
  FlowDrive drive;
  ControlParams prm;
  CapLoop cap_loop;
  float cap = 0.0f;
  size_t cases = 0, steps = 0, cap_steps = 0, reasons[5] = {0, 0, 0, 0, 0};
  double worst = 0.0;
  while (std::getline(f, line)) {
    std::istringstream is(line);
    char kind;
    is >> kind;
    if (kind == 'D') {
      double a, b, vlo, lo, hi, gamma, fm, fp, target, start, c, water;
      is >> a >> b >> vlo >> lo >> hi >> gamma >> fm >> fp >> target >> start >> c >> water;
      ff.set(FlowParam::A, (float) a);
      ff.set(FlowParam::B, (float) b);
      ff.set(FlowParam::LEVEL_VLO, (float) vlo);
      ff.set(FlowParam::LEVEL_LO, (float) lo);
      ff.set(FlowParam::LEVEL_HI, (float) hi);
      ff.set(FlowParam::GAMMA, (float) gamma);
      ff.set(FlowParam::F_MODEL, (float) fm);
      ff.set(FlowParam::F_PUMP, (float) fp);
      drive.start((float) target, (float) start,
                  water < 0.0 ? std::numeric_limits<float>::quiet_NaN() : (float) water);
      cap = (float) c;
      cases++;
    } else if (kind == 'd') {
      double dt, p, u;
      int alive, reason;
      is >> dt >> p >> u >> alive >> reason;
      const bool got = drive.update((float) dt, (float) p, (float) u, ff, cap);
      CHECK(got == (alive != 0) && (int) drive.reason() == reason, "drive case %zu step %zu: C++ %d/%d vs Python %d/%d",
            cases, steps, (int) got, (int) drive.reason(), alive, reason);
      if (!got)
        reasons[reason]++;
      steps++;
    } else if (kind == 'C') {
      double c;
      is >> c;
      cap = (float) c;
      prm = ControlParams();
      cap_loop.configure(&prm);
      cap_loop.set_free(true);
    } else {
      double t, dt, p, wanted, out;
      is >> t >> dt >> p >> wanted >> out;
      const float got = cap_loop.update(t, (float) dt, cap, (float) p, (float) wanted);
      worst = std::max(worst, std::fabs(got - out));
      CHECK(std::fabs(got - out) < 0.01, "free cap %g bar, t %g: C++ %.3f vs Python %.3f", (double) cap, t, got, out);
      cap_steps++;
    }
  }
  CHECK(cases == 60 && cap_steps > 1000, "cases %zu, cap steps %zu", cases, cap_steps);
  CHECK(reasons[1] > 0 && reasons[2] > 0 && reasons[3] > 0 && reasons[4] > 0, "not every end reason is covered");
  std::printf("drive: %zu cases, %zu steps (filled %zu, pressure %zu, backstop %zu, cap %zu); free cap: %zu steps, worst %.2e %%\n",
              cases, steps, reasons[1], reasons[2], reasons[3], reasons[4], cap_steps, worst);
}

// A controller in mode flow with the model written and the sensor valid, at ``bar`` bar.
static void drive_controller(PumpController &c, ControlParams &prm, float bar, float target = 4.0f) {
  prm = ControlParams();
  c.configure(prm, true);
  c.set_flow_param(FlowParam::A, 6.3f);
  c.set_flow_param(FlowParam::B, -0.41f);
  c.set_flow_param(FlowParam::F_MODEL, 10.0f);
  c.set_flow_param(FlowParam::F_PUMP, 10.0f);
  c.set_api_connected(true);
  for (int i = 0; i < 50; i++)
    c.step(0.01f, bar);
  c.set_target_flow(target);
}

static float run_for(PumpController &c, float seconds, float bar) {
  float level = 0.0f;
  for (int i = 0; i < (int) std::lround(seconds * 100.0f); i++)
    level = c.step(0.01f, bar);
  return level;
}

static void test_drive_controller() {
  ControlParams prm;
  const float bar = 0.9f;
  float model;
  {  // no drive armed: the model power, as before
    PumpController c;
    drive_controller(c, prm, bar);
    CHECK(c.request_mode(PumpMode::FLOW), "flow mode");
    model = run_for(c, 0.1f, bar);
    CHECK(model > 40.0f && model < 90.0f, "model power %.1f", model);
  }
  {  // armed: 100 % from the first step, ends on its own, then the model power
    PumpController c;
    drive_controller(c, prm, bar);
    c.set_flow_drive(0.8f);
    c.request_mode(PumpMode::FLOW);
    CHECK(run_for(c, 0.2f, bar) == 100.0f && c.drive().active(), "drive runs");
    CHECK(std::fabs(run_for(c, 2.5f, bar) - model) < 0.5f && !c.drive().active(), "drive ended");
  }
  {  // the backstop: a pressure that never moves, no water counted (no flow at all)
    PumpController c;
    drive_controller(c, prm, bar, 12.0f);
    c.set_flow_drive(0.0f);
    c.request_mode(PumpMode::FLOW);
    run_for(c, DRIVE_MAX - 0.1f, bar);
    CHECK(c.drive().active(), "still driving");
    run_for(c, 0.2f, bar);
    CHECK(!c.drive().active() && c.drive().reason() == DriveReason::BACKSTOP, "backstop");
  }
  struct End {
    const char *what;
    void (*act)(PumpController &);
  };
  const End ends[] = {
      {"a new target (phase change)", [](PumpController &c) { c.set_target_flow(2.0f); }},
      {"mode power (brew stop)", [](PumpController &c) { c.request_mode(PumpMode::POWER); }},
      {"mode cap", [](PumpController &c) { c.request_mode(PumpMode::CAP); }},
      {"lost connection", [](PumpController &c) { c.set_api_connected(false); }},
      {"cancel", [](PumpController &c) { c.set_flow_drive(-1.0f); }},
      {"sensor lost", [](PumpController &c) { c.step(0.01f, NAN); }},
  };
  for (const End &e : ends) {
    PumpController c;
    drive_controller(c, prm, bar);
    c.set_flow_drive(0.8f);
    c.request_mode(PumpMode::FLOW);
    run_for(c, 0.2f, bar);
    CHECK(c.drive().active(), "%s: drive runs before", e.what);
    e.act(c);
    CHECK(!c.drive().active(), "%s ends the drive", e.what);
    CHECK(run_for(c, 0.1f, bar) != 100.0f || c.mode() == PumpMode::CAP || c.mode() == PumpMode::POWER,
          "%s: the pump does not stay at 100 %%", e.what);
  }
  {  // lost sensor: 100 % (the failsafe) while it is gone, the model power when it is back, no drive
    PumpController c;
    drive_controller(c, prm, bar);
    c.set_flow_drive(0.8f);
    c.request_mode(PumpMode::FLOW);
    run_for(c, 0.2f, bar);
    CHECK(run_for(c, 0.5f, NAN) == 100.0f, "failsafe");
    CHECK(std::fabs(run_for(c, 0.1f, bar) - model) < 0.5f, "back without a drive");
  }
  {  // an armed drive that never reaches mode flow is dropped
    PumpController c;
    drive_controller(c, prm, bar);
    c.set_flow_drive(0.8f);
    run_for(c, DRIVE_PENDING_MAX + 0.1f, bar);
    c.request_mode(PumpMode::FLOW);
    CHECK(std::fabs(run_for(c, 0.1f, bar) - model) < 0.5f, "the stale drive did not start");
  }
  {  // the cap ends the drive and is never exceeded by it: pressure near the cap
    PumpController c;
    drive_controller(c, prm, 1.9f);
    c.set_cap(2.0f);
    c.set_flow_drive(0.8f);
    c.request_mode(PumpMode::FLOW);
    const float level = run_for(c, 0.1f, 1.9f);
    CHECK(!c.drive().active() && level < 100.0f, "cap: level %.1f", level);
  }
  {  // the tick in which the cap's loop ends the drive is never above the model power (as in the integration)
    PumpController c, m;
    drive_controller(c, prm, 0.6f);
    c.set_cap(2.0f);
    c.set_flow_drive_water(20.0f);
    c.set_flow_drive(0.8f);
    c.request_mode(PumpMode::FLOW);
    run_for(c, 0.05f, 0.6f);
    CHECK(c.drive().active(), "drive runs under the cap");
    ControlParams prm_m;
    drive_controller(m, prm_m, 0.6f);
    m.request_mode(PumpMode::FLOW);
    float level = 100.0f, p = 0.6f, ff = 0.0f;
    for (int i = 0; i < 100 && c.drive().active(); i++) {
      p += 0.005f;
      level = c.step(0.01f, p);
      ff = m.step(0.01f, p);
    }
    CHECK(!c.drive().active() && c.drive().reason() == DriveReason::NONE, "ended by the cap's loop");
    CHECK(level <= ff + 1.0f, "cap tick %.1f above the model power %.1f", level, ff);
  }
  {  // a pressure phase that starts during a drive takes the model power as its seed, not 100 %
    float level[2];
    for (int driving = 0; driving < 2; driving++) {
      PumpController c;
      ControlParams prm_s;
      drive_controller(c, prm_s, 1.5f);
      if (driving)
        c.set_flow_drive(0.8f);
      c.request_mode(PumpMode::FLOW);
      run_for(c, 0.1f, 1.5f);
      CHECK(c.drive().active() == (driving == 1), "drive %d", driving);
      c.set_target(3.0f);
      c.request_mode(PumpMode::PRESSURE);
      level[driving] = run_for(c, 0.01f, 2.6f);
    }
    CHECK(std::fabs(level[0] - level[1]) < 0.5f && level[1] < 99.0f, "seed %.1f, after a drive %.1f", level[0], level[1]);
  }
  {  // the water Home Assistant writes sets the length of the drive
    double lasted[2];
    const float water[2] = {0.5f, 6.0f};
    for (int k = 0; k < 2; k++) {
      PumpController c;
      drive_controller(c, prm, bar);
      c.set_flow_drive_water(water[k]);
      c.set_flow_drive(0.8f);
      c.request_mode(PumpMode::FLOW);
      int i = 0;
      do {
        c.step(0.01f, bar);
        i++;
      } while (c.drive().active() && i < 1000);
      lasted[k] = i * 0.01;
    }
    CHECK(lasted[0] < 0.5 * lasted[1], "water 0.5 g: %.2f s, 6 g: %.2f s", lasted[0], lasted[1]);
  }
  // Two capped phases at full power: Home Assistant writes "Cap free" again (or anything else
  // unchanged) at the second one; the loop that holds the pressure at the cap goes on.
  for (float second : {2.0f, 3.0f}) {
    PumpController c, undisturbed;
    ControlParams prm_u;
    drive_controller(c, prm, 1.0f);
    drive_controller(undisturbed, prm_u, 1.0f);
    float level = 0.0f, expected = 0.0f;
    for (PumpController *x : {&c, &undisturbed}) {
      x->set_cap(second);
      x->set_cap_free(true);
      x->set_wanted_power(100.0f);
      x->request_mode(PumpMode::CAP);
      run_for(*x, 3.0f, second + 0.4f);
    }
    c.set_cap_free(true);
    c.set_cap(second);
    level = run_for(c, 0.05f, second);
    expected = run_for(undisturbed, 0.05f, second);
    CHECK(level == expected && level < 60.0f, "second phase at %g bar: %.1f, undisturbed %.1f", (double) second,
          level, expected);
  }
  {  // a second capped phase with a rising wish, after the first one's pressure rose: the power follows
    PumpController c;
    drive_controller(c, prm, 0.2f);
    c.set_cap(2.0f);
    c.set_cap_free(true);
    c.set_wanted_power(20.0f);
    c.request_mode(PumpMode::CAP);
    for (int i = 0; i < 200; i++)
      c.step(0.01f, std::min(0.8f, 0.2f + 0.005f * i));
    run_for(c, 1.0f, 0.8f);
    c.set_cap_free(true);  // the second phase
    float level = 0.0f;
    for (int i = 0; i < 200; i++) {
      c.set_wanted_power(20.0f + 60.0f * i / 199.0f);
      level = c.step(0.01f, 0.8f);
    }
    CHECK(std::fabs(level - 80.0f) < 0.5f, "second phase follows its rising wish: %.1f", level);
  }
  {  // no memory of an earlier rise: after it, a standing pressure still lets the power follow the wish
    PumpController c;
    drive_controller(c, prm, 0.2f);
    c.set_cap(2.0f);
    c.set_cap_free(true);
    c.set_wanted_power(20.0f);
    c.request_mode(PumpMode::CAP);
    float level = 0.0f;
    for (int i = 0; i < 200; i++)
      level = c.step(0.01f, std::min(0.9f, 0.2f + 0.007f * i));
    const float before = run_for(c, 1.0f, 0.9f);
    CHECK(before <= 20.0f, "%.1f", before);
    for (int i = 0; i < 200; i++) {
      c.set_wanted_power(20.0f + 60.0f * i / 199.0f);
      level = c.step(0.01f, 0.9f);
    }
    CHECK(level >= std::min(80.0f, 3.5f * before), "the ceiling rises with the wish after a rise: %.1f from %.1f",
          level, before);
  }
  // Mode cap: with "Cap free" the power follows a rising wish at 1 bar under a 2 bar cap, without it
  // (a pressure phase with a flow limit) the earlier hand-over holds it down.
  for (int free = 0; free < 2; free++) {
    PumpController c;
    drive_controller(c, prm, 1.0f);
    c.set_cap(2.0f);
    c.set_cap_free(free != 0);
    c.set_wanted_power(11.0f);
    c.request_mode(PumpMode::CAP);
    float level = 0.0f;
    for (int i = 0; i < 200; i++) {
      c.set_wanted_power(11.0f + 57.0f * i / 199.0f);
      level = c.step(0.01f, 1.0f);
    }
    if (free)
      CHECK(std::fabs(level - 68.0f) < 0.5f, "free cap follows the wish: %.1f", level);
    else
      CHECK(level < 30.0f, "hand-over band 0.7 holds it down: %.1f", level);
    CHECK(run_for(c, 1.5f, 2.6f) < 40.0f, "the cap still limits above its value");
  }
  std::printf("drive: controller ends (phase, stop, connection, sensor, cap, backstop, stale) and free cap checked\n");
}

int main() {
  if (std::getenv("PSM_DUMP_BASELINE")) {  // only to regenerate BASE_*; the checks are void then
    g_dump = true;
    test_pressure_loop_closed();
    test_cap_closed();
    return 0;
  }
  test_power_mode_bit_identical();
  test_plant_matches_python();
  test_controller_matches_python();
  test_controller_additions();
  test_rise_estimator();
  test_pressure_loop_closed();
  test_cap_closed();
  test_failsafe();
  test_seed_from_power();
  test_full_power_start();
  test_step_up_with_pressure();
  test_saturating_lookahead();
  test_max_pressure_number_logic();
  test_sensor_ranges();
  test_open_pin();
  test_flow_mode();
  test_flow_matches_python();
  test_drive_matches_python();
  test_drive_controller();
  std::printf("\n%d checks, %d failed\n", g_checks, g_fail);
  std::printf(g_fail == 0 ? "ALL PASSED\n" : "FAILED\n");
  return g_fail == 0 ? 0 : 1;
}
