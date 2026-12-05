#pragma once

// pump_logic.h - everything the psm_pump component decides, without any
// ESPHome or ESP-IDF dependency (plain C++17), so a host compiler can test it
// (esphome/tests/run_tests.sh).
//
//  * PsmCore            the zero-cross decision (accumulator, divider, debounce,
//                       watchdog). Moved here unchanged from psm_pump.cpp.
//  * PressureSensor     ADC voltage -> bar with a plausibility check and a low
//                       pass. An implausible voltage (open pin, short, cable
//                       break) gives "not valid" and NaN, never a pressure.
//  * PressureLoop,      the pressure controller: a PI controller in the logarithm
//    CapLoop            of the pump power. The same method, the same constants
//                       and the same maths as the Coffee Assistant integration
//                       (custom_components/coffee_assistant/pressure_model.py);
//                       only the time base differs (every ADC sample, dt in s).
//  * PumpController     modes power / pressure / cap and the failsafe rules.

#include <algorithm>
#include <cmath>
#include <cstdint>

#if defined(__GNUC__)
#define PSM_INLINE inline __attribute__((always_inline))
#else
#define PSM_INLINE inline
#endif

namespace esphome {
namespace psm_pump {

static const uint32_t PSM_RANGE = 100;

// ---------------------------------------------------------------------------
// Zero-cross decision (power mode). ISR-safe: integers only, always inlined.
// ---------------------------------------------------------------------------

struct PsmCore {
  volatile uint32_t value{PSM_RANGE};  // wanted share, 0..100 (whole percent)
  uint32_t acc{0};
  uint8_t divider{1};
  uint8_t div_cnt{0};
  uint32_t min_interval_us{0};
  uint32_t timeout_us{30000};
  volatile int64_t last_zc_us{0};
  volatile uint32_t zc_count{0};
  volatile uint32_t decision_count{0};
  volatile uint32_t pass_count{0};
  volatile bool failsafe{true};

  enum Result : uint8_t { REJECTED, COUNTED, SKIP, PASS };

  /// One zero crossing at ``now`` (us). REJECTED: debounced, nothing changed.
  /// COUNTED: a crossing that the divider swallowed, the output stays.
  /// SKIP / PASS: a decision; the caller sets the output LOW / HIGH.
  PSM_INLINE Result on_zero_cross(int64_t now) {
    // Debounce like banoz/PSM.Library interruptMinTimeDiff (GaggiMate: 4 ms)
    if (this->min_interval_us > 0 && (now - this->last_zc_us) < (int64_t) this->min_interval_us)
      return REJECTED;
    this->last_zc_us = now;
    this->zc_count++;
    // Divider like PSM.Library: only every divider-th crossing decides.
    if (++this->div_cnt >= this->divider) {
      this->div_cnt = 0;
      // Accumulator like banoz/PSM calculateSkip()
      bool pass;
      this->acc += this->value;
      if (this->acc >= PSM_RANGE) {
        this->acc -= PSM_RANGE;
        pass = true;
      } else {
        pass = false;
      }
      if (this->acc > PSM_RANGE) {
        this->acc = 0;
        pass = true;
      }
      this->decision_count++;
      if (pass)
        this->pass_count++;
      this->failsafe = false;
      return pass ? PASS : SKIP;
    }
    return COUNTED;
  }

  /// Watchdog tick at ``now`` (us). True: the caller must drive the output
  /// HIGH (100 %); the failsafe flag is set here.
  PSM_INLINE bool on_watchdog(int64_t now) {
    if (!this->failsafe && (now - this->last_zc_us) > (int64_t) this->timeout_us) {
      this->failsafe = true;
      return true;
    }
    return false;
  }
};

/// Pump level in percent -> whole percent, as the original set_level() did:
/// NaN counts as 100, the value is clamped to 0..100 and rounded.
inline uint32_t psm_quantise(float percent) {
  if (std::isnan(percent))
    percent = PSM_RANGE;
  if (percent < 0)
    percent = 0;
  if (percent > PSM_RANGE)
    percent = PSM_RANGE;
  return (uint32_t) lroundf(percent);
}

// ---------------------------------------------------------------------------
// Pressure sensor: voltage -> bar, plausibility, low pass.
// ---------------------------------------------------------------------------

struct SensorCal {
  float v_min{0.5f};          // sensor output at 0 bar (V)
  float v_max{4.5f};          // sensor output at full scale (V)
  float full_scale{12.0f};    // bar at v_max
  float tolerance_v{0.2f};    // voltages this far outside [v_min, v_max] are faults
  float voltage_factor{1.0f}; // sensor volts per ADC volt (a resistor divider in front of the ADC)
  uint32_t valid_after{20};   // consecutive plausible samples before the value counts
  // A jump between two consecutive samples above this share of the full scale
  // is not a pressure (it takes a floating pin or a loose contact): hydraulics
  // are slow, the pump's ripple is a few percent of the scale.
  float max_jump_fraction{0.25f};
  float filter_tau{0.15f};    // s, low pass on the reading (pump vibration, ADC noise)
};

class PressureSensor {
 public:
  void configure(const SensorCal &cal) { this->cal_ = cal; }

  /// Feed one ADC voltage (V at the pin; NaN for a failed read) taken ``dt`` s
  /// after the previous one.
  void feed(float adc_volts, float dt) {
    const float v = adc_volts * this->cal_.voltage_factor;
    bool plausible = std::isfinite(v) && v >= this->cal_.v_min - this->cal_.tolerance_v &&
                     v <= this->cal_.v_max + this->cal_.tolerance_v;
    if (plausible && this->have_last_v_) {
      const float jump = std::fabs(v - this->last_v_) / (this->cal_.v_max - this->cal_.v_min);
      if (jump > this->cal_.max_jump_fraction)
        plausible = false;
    }
    this->have_last_v_ = std::isfinite(v);
    this->last_v_ = std::isfinite(v) ? v : 0.0f;
    if (!plausible) {
      // Any implausible sample drops the validity and the filter; the value
      // has to prove itself again for ``valid_after`` samples.
      this->good_ = 0;
      this->valid_ = false;
      this->have_filtered_ = false;
      return;
    }
    float bar = (v - this->cal_.v_min) / (this->cal_.v_max - this->cal_.v_min) * this->cal_.full_scale;
    bar = std::min(this->cal_.full_scale, std::max(0.0f, bar));
    if (!this->have_filtered_) {
      this->filtered_ = bar;
      this->have_filtered_ = true;
    } else if (this->cal_.filter_tau > 0.0f && dt > 0.0f) {
      this->filtered_ += (bar - this->filtered_) * (1.0f - std::exp(-dt / this->cal_.filter_tau));
    } else {
      this->filtered_ = bar;
    }
    if (this->good_ < this->cal_.valid_after)
      this->good_++;
    if (this->good_ >= this->cal_.valid_after)
      this->valid_ = true;
  }

  bool valid() const { return this->valid_; }
  /// Filtered pressure in bar; NaN while not valid.
  float bar() const { return this->valid_ ? this->filtered_ : NAN; }

 protected:
  SensorCal cal_;
  float filtered_{0.0f};
  bool have_filtered_{false};
  bool valid_{false};
  uint32_t good_{0};
  float last_v_{0.0f};
  bool have_last_v_{false};
};

// ---------------------------------------------------------------------------
// Pressure controller (mirror of pressure_model.py, see the comments there).
// ---------------------------------------------------------------------------

struct ControlParams {
  // Pressure loop (PRESSURE_*)
  float kp{1.0f};
  float ki{1.5f};                 // 1/s
  float tolerance{0.1f};          // bar
  float ref_min{1.0f};            // bar
  float step_max_per_s{3.5f};     // ln(power) per s (0.35 per 0.1 s in the integration)
  float int_max{0.25f};
  float p_min{1.0f};              // % of the pump entity
  float seed_share{0.2f};
  float seed_min_pressure{1.0f};  // bar
  float max_pressure{9.0f};       // bar, reference of the seed power
  float fill_fraction{0.25f};
  float fill_min{0.5f};           // bar
  float fill_boost{2.0f};
  float fill_ramp{0.05f};         // ln(power) per s
  float fill_filter{0.6f};        // s
  // Cap loop (CAP_*)
  float cap_headroom{0.12f};
  float cap_kp{1.5f};
  float cap_ki{1.5f};
  float cap_ki_over{3.0f};
  float cap_step_max_per_s{8.0f};  // 0.8 per 0.1 s in the integration
  float cap_lead{0.5f};            // s
  float cap_slope_window{0.4f};    // s
};

/// The rise of the pressure (bar/s): least-squares slope over the last
/// ``cap_slope_window`` s; one sample per control step, so no duplicate check.
class RiseEstimator {
 public:
  static const int N = 64;

  void reset() {
    this->n_ = 0;
    this->head_ = 0;
  }

  float update(double t, float pressure, float window) {
    this->t_[this->head_] = t;
    this->p_[this->head_] = pressure;
    this->head_ = (this->head_ + 1) % N;
    if (this->n_ < N)
      this->n_++;
    // Samples inside the window, newest first.
    int count = 0;
    double mt = 0, mp = 0;
    for (int i = 0; i < this->n_; i++) {
      const int k = (this->head_ - 1 - i + 2 * N) % N;
      if (this->t_[k] < t - window - 1e-9)
        break;
      mt += this->t_[k];
      mp += this->p_[k];
      count++;
    }
    if (count < 3)
      return 0.0f;
    const int oldest = (this->head_ - count + 2 * N) % N;
    if (t - this->t_[oldest] < 0.5 * window)
      return 0.0f;
    mt /= count;
    mp /= count;
    double var = 0, cov = 0;
    for (int i = 0; i < count; i++) {
      const int k = (this->head_ - 1 - i + 2 * N) % N;
      var += (this->t_[k] - mt) * (this->t_[k] - mt);
      cov += (this->t_[k] - mt) * (this->p_[k] - mp);
    }
    const double slope = var > 0 ? cov / var : 0.0;
    return slope > 0 ? (float) slope : 0.0f;
  }

 protected:
  double t_[N]{};
  float p_[N]{};
  int n_{0};
  int head_{0};
};

class PressureLoop {
 public:
  PressureLoop() = default;
  PressureLoop(const ControlParams *prm, float kp, float ki, float ki_over, float step_max_per_s, bool fill_guard,
               float filter_tau = 0.0f)
      : prm_(prm),
        kp_(kp),
        ki_(ki),
        ki_over_(ki_over),
        step_max_per_s_(step_max_per_s),
        fill_guard_(fill_guard),
        filter_tau_(filter_tau) {
    this->u_ = std::log(prm->p_min);
    this->power_ = prm->p_min;
  }

  void start(float power) {
    this->power_ = std::min(100.0f, std::max(this->prm_->p_min, power));
    this->u_ = std::log(this->power_);
    this->filtered_valid_ = false;
    this->prev_valid_ = false;
    this->holding_ = false;
    this->slow_valid_ = false;
    this->u_dry_ = this->u_ + std::log(this->prm_->fill_boost);
  }

  /// One control step of ``dt`` s; the loop's power (%) for ``target`` and the
  /// measured ``pressure`` (bar), at most ``hi``.
  float update(float dt, float target, float pressure, float hi = 100.0f, float lo = -1.0f) {
    const ControlParams &c = *this->prm_;
    if (lo < 0.0f)
      lo = c.p_min;
    const float top = std::max(lo, std::min(100.0f, hi));
    if (dt <= 0.0f)
      dt = 0.01f;
    dt = std::min(dt, 0.25f);  // a stalled loop must not turn into one huge step
    if (!this->filtered_valid_ || this->filter_tau_ <= 0.0f) {
      this->filtered_ = pressure;
      this->filtered_valid_ = true;
    } else {
      this->filtered_ += (pressure - this->filtered_) * (1.0f - std::exp(-dt / this->filter_tau_));
    }
    float err_bar = target - this->filtered_;
    if (std::fabs(err_bar) <= c.tolerance)
      err_bar = 0.0f;
    const float ref = std::max(target, c.ref_min);
    const float err = err_bar / ref;
    // Proportional part on the filtered measurement, integral part on the
    // error, limited (see pressure_model.py).
    const float measured = this->filtered_ / ref;
    const float kick = this->prev_valid_ ? -this->kp_ * (measured - this->measured_prev_) : 0.0f;
    this->measured_prev_ = measured;
    this->prev_valid_ = true;
    const float ki = err < 0 ? this->ki_over_ : this->ki_;
    float du = kick + ki * std::min(c.int_max, std::max(-c.int_max, err)) * dt;
    const float step_max = this->step_max_per_s_ * dt;
    du = std::min(step_max, std::max(-step_max, du));
    this->u_ += du;
    if (this->fill_guard_ && !this->holding_) {
      if (!this->slow_valid_) {
        this->slow_ = pressure;
        this->slow_valid_ = true;
      } else {
        this->slow_ += (pressure - this->slow_) * (1.0f - std::exp(-dt / c.fill_filter));
      }
      if (this->slow_ >= std::max(c.fill_min, c.fill_fraction * target)) {
        this->holding_ = true;
      } else {
        this->u_dry_ += c.fill_ramp * dt;
        this->u_ = std::min(this->u_, this->u_dry_);
      }
    }
    float power = std::exp(this->u_);
    this->limited_ = power > top * (1.0f + 1e-9f);
    if (power > top) {
      power = top;
      this->u_ = std::log(power);
    } else if (power < lo) {
      power = lo;
      this->u_ = std::log(power);
    }
    this->power_ = power;
    return power;
  }

  float power() const { return this->power_; }
  bool holding() const { return this->holding_; }

 protected:
  const ControlParams *prm_{nullptr};
  float kp_{1.0f}, ki_{1.5f}, ki_over_{1.5f}, step_max_per_s_{3.5f};
  bool fill_guard_{true};
  float filter_tau_{0.0f};
  bool holding_{false};
  float slow_{0.0f};
  bool slow_valid_{false};
  float u_dry_{0.0f};
  float u_{0.0f};
  float filtered_{0.0f};
  bool filtered_valid_{false};
  float measured_prev_{0.0f};
  bool prev_valid_{false};
  float power_{1.0f};
  bool limited_{false};
};

/// The loop of a pressure cap: a ceiling for the wanted power.
class CapLoop {
 public:
  void configure(const ControlParams *prm) {
    this->prm_ = prm;
    this->reset();
  }

  void reset() {
    this->loop_ = PressureLoop(this->prm_, this->prm_->cap_kp, this->prm_->cap_ki, this->prm_->cap_ki_over,
                               this->prm_->cap_step_max_per_s, false);
    this->has_ceiling_ = false;
    this->ceiling_ = 100.0f;
    this->rise_.reset();
  }

  /// The power (%) to command: ``wanted`` limited by the cap.
  float update(double t, float dt, float cap, float pressure, float wanted) {
    const ControlParams &c = *this->prm_;
    if (!this->has_ceiling_) {
      float start = wanted * (1.0f + c.cap_headroom);
      if (pressure < std::max(c.fill_min, c.fill_fraction * cap)) {
        // Nothing has built up yet: start at the share a pressure phase of
        // that value starts with, not at the wanted power.
        start = std::min(start, std::max(c.p_min, c.seed_share * 100.0f * cap / std::max(c.max_pressure, 1.0f)));
      }
      this->loop_.start(std::min(100.0f, start));
      this->ceiling_ = this->loop_.power();
      this->has_ceiling_ = true;
    }
    const float top = std::min(100.0f, std::max(c.p_min, wanted * (1.0f + c.cap_headroom)));
    const float lead = pressure + c.cap_lead * this->rise_.update(t, pressure, c.cap_slope_window);
    this->ceiling_ = this->loop_.update(dt, cap, lead, top);
    return std::min(wanted, this->ceiling_);
  }

  bool limiting(float wanted) const { return this->has_ceiling_ && this->ceiling_ < wanted; }

 protected:
  const ControlParams *prm_{nullptr};
  PressureLoop loop_;
  bool has_ceiling_{false};
  float ceiling_{100.0f};
  RiseEstimator rise_;
};

// ---------------------------------------------------------------------------
// Modes and failsafe
// ---------------------------------------------------------------------------

enum class PumpMode : uint8_t { POWER = 0, PRESSURE = 1, CAP = 2 };

class PumpController {
 public:
  void configure(const ControlParams &prm, bool has_sensor) {
    this->prm_ = prm;
    this->has_sensor_ = has_sensor;
    this->cap_loop_.configure(&this->prm_);
    this->reset_loops_();
  }

  // --- inputs -------------------------------------------------------------

  /// Request a mode. Refused (false, mode unchanged) without a configured and
  /// currently valid sensor for ``pressure`` and ``cap``.
  bool request_mode(PumpMode mode) {
    if (mode != PumpMode::POWER && !(this->has_sensor_ && this->sensor_valid_))
      return false;
    if (mode != this->mode_) {
      this->mode_ = mode;
      this->reset_loops_();
    }
    return true;
  }

  /// The wanted power in %: the power in mode power, the start and top value
  /// in mode cap. NaN counts as 100 %, as before.
  void set_wanted_power(float percent) {
    if (std::isnan(percent))
      percent = 100.0f;
    this->wanted_ = std::min(100.0f, std::max(0.0f, percent));
  }
  void set_target(float bar) { this->target_ = std::isnan(bar) ? 0.0f : std::max(0.0f, bar); }
  void set_cap(float bar) {
    this->cap_ = std::isnan(bar) ? 0.0f : std::max(0.0f, bar);
    if (this->cap_ <= 0.0f)
      this->cap_loop_.reset();
  }

  /// API connection state; the loss is the failsafe edge.
  void set_api_connected(bool connected) {
    if (this->api_known_ && this->api_ok_ && !connected && this->mode_ == PumpMode::POWER)
      this->wanted_ = 100.0f;  // power mode: immediately 100 %, no HA needed
    this->api_ok_ = connected;
    this->api_known_ = true;
  }

  // --- the control step -----------------------------------------------------

  /// One step of ``dt`` s with the filtered pressure (NaN: not valid).
  /// Returns the pump level in % (0..100, unrounded).
  float step(float dt, float pressure_bar) {
    this->time_ += dt;
    const bool valid = !std::isnan(pressure_bar) && this->has_sensor_;
    if (valid != this->sensor_valid_) {
      this->sensor_valid_ = valid;
      this->reset_loops_();  // restart from the seed whenever the sensor comes back
    }
    if (this->mode_ == PumpMode::POWER) {
      this->level_ = this->wanted_;
      return this->level_;
    }
    if (!valid) {
      // Without a valid sensor: always 100 %.
      this->level_ = 100.0f;
      return this->level_;
    }
    if (this->mode_ == PumpMode::PRESSURE) {
      if (!this->started_) {
        float seed;
        if (pressure_bar >= this->prm_.seed_min_pressure) {
          seed = this->level_ * this->target_ / pressure_bar;  // linear guess from the power so far
        } else {
          seed = this->prm_.seed_share * 100.0f * this->target_ / std::max(this->prm_.max_pressure, 1.0f);
        }
        this->loop_.start(std::max(this->prm_.p_min, std::min(100.0f, seed)));
        this->started_ = true;
      }
      this->level_ = this->loop_.update(dt, this->target_, pressure_bar);
    } else {  // CAP
      if (this->cap_ > 0.0f) {
        this->level_ = this->cap_loop_.update(this->time_, dt, this->cap_, pressure_bar, this->wanted_);
      } else {
        this->level_ = this->wanted_;  // cap off
      }
    }
    return this->level_;
  }

  PumpMode mode() const { return this->mode_; }
  float level() const { return this->level_; }
  float wanted() const { return this->wanted_; }
  float target() const { return this->target_; }
  float cap() const { return this->cap_; }
  bool sensor_valid() const { return this->sensor_valid_; }
  bool has_sensor() const { return this->has_sensor_; }

 protected:
  void reset_loops_() {
    this->loop_ = PressureLoop(&this->prm_, this->prm_.kp, this->prm_.ki, this->prm_.ki, this->prm_.step_max_per_s,
                               true);
    this->started_ = false;
    this->cap_loop_.reset();
  }

  ControlParams prm_;
  bool has_sensor_{false};
  PumpMode mode_{PumpMode::POWER};
  float wanted_{100.0f};
  float target_{0.0f};
  float cap_{0.0f};
  float level_{100.0f};
  bool sensor_valid_{false};
  bool started_{false};
  bool api_ok_{false};
  bool api_known_{false};
  double time_{0.0};
  PressureLoop loop_;
  CapLoop cap_loop_;
};

}  // namespace psm_pump
}  // namespace esphome
