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
#include <cstddef>
#include <cstdint>
#include <limits>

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
    this->raw_ = bar;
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
  /// The unfiltered value of the last sample in bar (the controller filters it
  /// itself, like the integration does); NaN while not valid.
  float raw_bar() const { return this->valid_ ? this->raw_ : NAN; }

 protected:
  SensorCal cal_;
  float filtered_{0.0f};
  float raw_{0.0f};
  bool have_filtered_{false};
  bool valid_{false};
  uint32_t good_{0};
  float last_v_{0.0f};
  bool have_last_v_{false};
};

// ---------------------------------------------------------------------------
// Pressure controller (mirror of pressure_model.py of the integration, 1.2.0a3:
// every sensor value is observed, the loop acts on the pressure LEAD s ahead,
// the integral part carries a larger error, a move of the target moves the
// power ahead of the error). Same constants as start values; the time base is
// one step per ADC sample, so the per-step bounds are given per second.
// ---------------------------------------------------------------------------

struct ControlParams {
  // Pressure loop (PRESSURE_*)
  float kp{1.0f};
  float ki{1.5f};                 // 1/s
  float tolerance{0.1f};          // bar
  float ref_min{1.0f};            // bar
  float step_max_per_s{3.5f};     // ln(power) per s (0.35 per 0.1 s in the integration)
  float int_max{0.4f};            // PRESSURE_INT_MAX_FAST (the cap's loop keeps 0.25)
  float lead{1.6f};               // s, PRESSURE_LEAD
  float sp_weight{0.3f};          // PRESSURE_SETPOINT_WEIGHT
  float sp_exp{1.6f};             // PRESSURE_EXP_START: ln power over ln pressure (not learned on the device)
  float filter_tau{0.15f};        // s, PRESSURE_FILTER
  float p_min{1.0f};              // % of the pump entity
  float seed_share{0.2f};
  float seed_min_pressure{1.0f};  // bar
  float max_pressure{9.0f};       // bar, reference of the seed power and the limit of the look-ahead after a marked step (<= 0: linear)
  // Hand-over (PRESSURE_HANDOVER_*): far below the target the loop saturates
  // at the highest power; it acts within this share of the target (or cap) of
  // it, seen ``max(lead, handover_lead)`` s ahead at the rise: a pressure phase
  // passes its own lead (``lead``, 1.6 s), ``handover_lead`` (0.5 s) applies only
  // where the loop has no lead (the cap's loop). The fill guard below is off.
  // A start or a step up of the target with pressure present uses ``step_band`` (see below) instead.
  float handover_band{0.7f};
  float handover_lead{0.5f};      // s
  // Step up with pressure present (pressure_model.PRESSURE_STEP_BAND): after a mark (arm_step) the
  // hand-over band is this one until the loop has taken over, if the filtered pressure is at least
  // seed_min_pressure at the next control step.
  float step_band{0.3f};
  float cap_handover_band{0.7f};  // the cap's loop (pressure_model.DEVICE_CAP)
  float cap_release_band{0.95f};  // CAP_RELEASE_BAND: hysteresis of the cap loop's hand-over
  float cap_rise_noise{0.0f};     // bar/s
  float rise_noise{0.3f};         // bar/s, PRESSURE_RISE_NOISE: a smaller rise is noise
  float fill_fraction{0.25f};
  float fill_min{0.5f};           // bar
  float fill_boost{2.0f};
  float fill_ramp{0.05f};         // ln(power) per s
  float fill_filter{0.6f};        // s
  // Cap loop (CAP_*)
  float cap_int_max{0.25f};
  float cap_headroom{0.12f};
  float cap_kp{1.5f};
  float cap_ki{1.5f};
  float cap_ki_over{3.0f};
  float cap_step_max_per_s{8.0f};  // 0.8 per 0.1 s in the integration
  float cap_lead{1.5f};            // s
  float cap_slope_window{0.4f};    // s
  // The cap of a flow or power phase (1.7.0, pressure_model.CAP_TRACK_FULL / CAP_TRACK): a rising wish
  // lifts the loop's ceiling by the same factor while the pressure, seen ahead, is below
  // cap_track_full of the cap, less from there, not at all from cap_track.
  float cap_track_full{0.5f};
  float cap_track{0.7f};
};

/// Limits of the device number "Max pressure" (bar); the same range as the option of the integration.
constexpr float MAX_PRESSURE_MIN = 1.0f;
constexpr float MAX_PRESSURE_MAX = 16.0f;

/// The value of "Max pressure" to take after a restart: the saved value when it is a number inside the
/// range, else ``initial`` (the YAML ``max_pressure``). ``has_saved`` is false when nothing was saved.
inline float choose_max_pressure(bool has_saved, float saved, float initial) {
  if (has_saved && std::isfinite(saved) && saved >= MAX_PRESSURE_MIN && saved <= MAX_PRESSURE_MAX)
    return saved;
  return initial;
}

/// The value the controller gets for a requested "Max pressure": inside the range, or NaN for a value that
/// is not a number (the caller ignores it).
inline float clamp_max_pressure(float bar) {
  if (!std::isfinite(bar))
    return std::numeric_limits<float>::quiet_NaN();
  return std::min(MAX_PRESSURE_MAX, std::max(MAX_PRESSURE_MIN, bar));
}

/// The pressure ``lead`` s ahead as an approach to ``pmax`` (pressure_model.approach): the slope of the
/// linear form ``pressure + lead * rise`` at the start, ``pmax`` as the limit. No rise, no lead or no room
/// (``pressure`` at or above ``pmax``) give ``pressure``; ``pmax`` <= 0 gives the linear form.
inline float approach(float pressure, float rise, float lead, float pmax) {
  if (!(pmax > 0.0f))
    return pressure + lead * rise;
  const float room = pmax - pressure;
  if (rise <= 0.0f || lead <= 0.0f || room <= 1e-6f)
    return pressure;
  return pmax - room * std::exp(-lead * rise / room);
}

/// The limit of the approach for ``target`` (pressure_model.approach_limit): the maximum pressure, at least the
/// target; 0 (linear look-ahead) without a usable maximum.
inline float approach_limit(float pmax, float target) { return pmax > 0.0f ? std::max(pmax, target) : 0.0f; }

/// The rise of the pressure (bar/s): a least-squares slope over the last
/// samples, exactly ``RiseEstimator`` of pressure_model.py: a repeated value
/// is not a new sample, samples older than 3 s and beyond the last 40 are
/// dropped, the window is ``window`` s or 2.5 median sample gaps if longer.
class RiseEstimator {
 public:
  static const int N = 40;  // RISE_MAX_SAMPLES

  void reset() { this->n_ = 0; }

  float update(double t, float pressure, float window_min) {
    if (this->n_ == 0 || pressure != this->p_[this->n_ - 1]) {
      if (this->n_ == N) {
        for (int i = 1; i < N; i++) {
          this->t_[i - 1] = this->t_[i];
          this->p_[i - 1] = this->p_[i];
        }
        this->n_--;
      }
      this->t_[this->n_] = t;
      this->p_[this->n_] = pressure;
      this->n_++;
    }
    // Drop samples older than RISE_KEEP (3 s).
    int first = 0;
    while (first < this->n_ && this->t_[first] < t - 3.0)
      first++;
    if (first > 0) {
      for (int i = first; i < this->n_; i++) {
        this->t_[i - first] = this->t_[i];
        this->p_[i - first] = this->p_[i];
      }
      this->n_ -= first;
    }
    double window = window_min;
    if (this->n_ >= 2) {
      double gaps[N];
      int g = 0;
      for (int i = 1; i < this->n_; i++)
        gaps[g++] = this->t_[i] - this->t_[i - 1];
      for (int i = 1; i < g; i++) {  // insertion sort, g <= 39
        const double v = gaps[i];
        int j = i - 1;
        while (j >= 0 && gaps[j] > v) {
          gaps[j + 1] = gaps[j];
          j--;
        }
        gaps[j + 1] = v;
      }
      window = std::max(window, 2.5 * gaps[g / 2]);
    }
    const double last = this->t_[this->n_ - 1];
    int from = 0;
    while (from < this->n_ && this->t_[from] < last - window - 1e-9)
      from++;
    const int count = this->n_ - from;
    if (count < 3 || last - this->t_[from] < 0.5 * window)
      return 0.0f;
    double mt = 0, mp = 0;
    for (int i = from; i < this->n_; i++) {
      mt += this->t_[i];
      mp += this->p_[i];
    }
    mt /= count;
    mp /= count;
    double var = 0, cov = 0;
    for (int i = from; i < this->n_; i++) {
      var += (this->t_[i] - mt) * (this->t_[i] - mt);
      cov += (this->t_[i] - mt) * (this->p_[i] - mp);
    }
    const double slope = var > 0 ? cov / var : 0.0;
    return slope > 0 ? (float) slope : 0.0f;
  }

 protected:
  double t_[N]{};
  float p_[N]{};
  int n_{0};
};

class PressureLoop {
 public:
  PressureLoop() = default;
  PressureLoop(const ControlParams *prm, float kp, float ki, float ki_over, float step_max_per_s, bool fill_guard,
               float int_max, float filter_tau, float sp_weight = 0.0f, float sp_exp = 0.0f,
               float handover_lead = -1.0f, float handover_band = -1.0f, float release_band = -1.0f,
               float step_band = 0.0f, bool saturate = false)
      : prm_(prm),
        kp_(kp),
        ki_(ki),
        ki_over_(ki_over),
        step_max_per_s_(step_max_per_s),
        fill_guard_(fill_guard),
        int_max_(int_max),
        filter_tau_(filter_tau),
        sp_weight_(sp_weight),
        sp_exp_(sp_exp),
        handover_lead_(handover_lead < 0.0f ? prm->handover_lead : handover_lead),
        handover_band_(handover_band < 0.0f ? prm->handover_band : handover_band),
        step_band_(step_band),
        saturate_(saturate) {
    // Hysteresis (only the cap's loop has one): once the loop has taken over it hands back at this band.
    this->release_band_ = release_band < 0.0f ? this->handover_band_ : release_band;
    this->u_ = std::log(prm->p_min);
    this->power_ = prm->p_min;
  }

  void start(float power) {
    this->power_ = std::min(100.0f, std::max(this->prm_->p_min, power));
    this->u_ = std::log(this->power_);
    this->filtered_valid_ = false;
    this->prev_valid_ = false;
    this->holding_ = false;
    this->in_control_ = false;
    this->stepping_ = false;
    this->saturating_ = false;
    this->armed_ = false;
    this->slow_valid_ = false;
    this->u_dry_ = this->u_ + std::log(this->prm_->fill_boost);
    this->obs_valid_ = false;
    this->rise_.reset();
    this->rise_now_ = 0.0f;
    this->target_prev_valid_ = false;
    this->top_prev_valid_ = false;
  }

  /// Mark a step up (pressure_model.PressureLoop.arm_step); call it after start().
  void arm_step() { this->armed_ = true; }
  void cancel_step() {
    this->armed_ = false;
    this->stepping_ = false;
    this->saturating_ = false;
  }

  /// A new sensor value at time ``t`` (``dt`` s after the previous one): the
  /// low pass, the rise and the fill guard's slow filter take it.
  void observe(double t, float dt, float pressure) {
    dt = this->obs_valid_ ? std::min(1.0f, dt) : 0.0f;
    this->obs_valid_ = true;
    if (!this->filtered_valid_) {
      this->filtered_ = pressure;
      this->filtered_valid_ = true;
    } else {
      this->filtered_ += (pressure - this->filtered_) * (1.0f - std::exp(-dt / this->filter_tau_));
    }
    this->rise_now_ = this->rise_.update(t, pressure, this->prm_->cap_slope_window);
    if (this->fill_guard_ && !this->holding_) {
      if (!this->slow_valid_) {
        this->slow_ = pressure;
        this->slow_valid_ = true;
      } else {
        this->slow_ += (pressure - this->slow_) * (1.0f - std::exp(-dt / this->prm_->fill_filter));
      }
    }
  }

  /// One control step of ``dt`` s on what ``observe`` holds: the loop's power
  /// (%) for ``target``, at most ``hi``. ``lead``: act on the pressure as it
  /// will be that many s ahead at its rise.
  float step(float dt, float target, float hi = 100.0f, float lo = -1.0f, float lead = 0.0f) {
    const ControlParams &c = *this->prm_;
    if (!this->filtered_valid_)
      return this->power_;
    if (lo < 0.0f)
      lo = c.p_min;
    const float top = std::max(lo, std::min(100.0f, hi));
    if (dt <= 0.0f)
      dt = 0.01f;
    dt = std::min(dt, 0.25f);  // a stalled loop must not turn into one huge step
    // The pressure as it will be ``lead`` s ahead (never below the filtered
    // one: a falling pressure is not anticipated).
    const float rise = std::max(0.0f, this->rise_now_ - c.rise_noise);
    const float ref = std::max(target, c.ref_min);
    if (this->handover_band_ > 0.0f) {
      if (this->armed_) {
        this->armed_ = false;
        this->stepping_ = this->step_band_ > 0.0f && this->filtered_ >= c.seed_min_pressure;
        this->saturating_ = this->saturate_ && this->stepping_;
        this->step_target_ = target;
      } else if (this->stepping_ && std::fabs(target - this->step_target_) > 1e-6f) {
        this->stepping_ = false;  // the target moved on before the hand-over
      }
      // An active marked step ends when the target moves on or the pressure first reaches it.
      if (this->saturating_ &&
          (std::fabs(target - this->step_target_) > 1e-6f || this->filtered_ >= target - c.tolerance))
        this->saturating_ = false;
    }
    // While a marked step is active the look-ahead approaches the machine's maximum pressure.
    const float pmax = this->saturating_ ? approach_limit(c.max_pressure, target) : 0.0f;
    const float ahead = approach(this->filtered_, rise, lead, pmax);
    if (this->handover_band_ > 0.0f) {
      const float reach = approach(this->filtered_, rise, std::max(lead, this->handover_lead_), pmax);
      float band = this->in_control_ ? this->release_band_ : this->handover_band_;
      if (this->stepping_ && this->step_band_ > 0.0f)
        band = this->step_band_;
      if (target - reach > band * ref) {
        this->in_control_ = false;
        // Far below the target: saturate at the highest power allowed. No
        // integral part, no kick; the state follows the output, so the loop
        // takes over from it without a step.
        this->measured_prev_ = ahead / ref;
        this->prev_valid_ = true;
        this->target_prev_ = target;
        this->target_prev_valid_ = true;
        this->limited_ = top < 100.0f - 1e-6f;
        this->u_ = std::log(top);
        this->power_ = top;
        this->top_prev_valid_ = false;
        return top;
      }
    }
    // A rising ``hi`` lifts the power while the pressure is well below the target (the cap's loop).
    if (this->track_ && this->top_prev_valid_ && top > this->top_prev_) {
      const float share =
          std::min(1.0f, std::max(0.0f, (c.cap_track - ahead / target) / (c.cap_track - c.cap_track_full)));
      this->u_ += share * std::log(top / this->top_prev_);
    }
    this->top_prev_ = top;
    this->top_prev_valid_ = true;
    this->in_control_ = this->handover_band_ > 0.0f;
    this->stepping_ = false;
    float err_bar = target - ahead;
    if (std::fabs(err_bar) <= c.tolerance)
      err_bar = 0.0f;
    const float err = err_bar / ref;
    const float measured = ahead / ref;
    const float kick = this->prev_valid_ ? -this->kp_ * (measured - this->measured_prev_) : 0.0f;
    this->measured_prev_ = measured;
    this->prev_valid_ = true;
    const float ki = err < 0 ? this->ki_over_ : this->ki_;
    float du = kick + ki * std::min(this->int_max_, std::max(-this->int_max_, err)) * dt;
    const float step_max = this->step_max_per_s_ * dt;
    du = std::min(step_max, std::max(-step_max, du));
    if (this->sp_weight_ > 0.0f && this->target_prev_valid_) {
      if (target >= c.ref_min * 0.5f && this->target_prev_ >= c.ref_min * 0.5f)
        // Ahead of the error, not limited by the step bound of the error terms.
        du += this->sp_weight_ * this->sp_exp_ * std::log(target / this->target_prev_);
    }
    this->target_prev_ = target;
    this->target_prev_valid_ = true;
    this->u_ += du;
    if (this->fill_guard_ && !this->holding_) {
      if (this->slow_valid_ && this->slow_ >= std::max(c.fill_min, c.fill_fraction * target)) {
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

  /// ``observe`` then ``step`` (the cap's loop passes its own lead pressure).
  float update(double t, float dt, float target, float pressure, float hi = 100.0f, float lead = 0.0f) {
    this->observe(t, dt, pressure);
    return this->step(dt, target, hi, -1.0f, lead);
  }

  /// A rising ``hi`` lifts the power well below the target (CapLoop::set_free).
  void set_track(bool track) { this->track_ = track; }

  float power() const { return this->power_; }
  bool stepping() const { return this->stepping_; }
  bool saturating() const { return this->saturating_; }
  bool holding() const { return this->holding_; }
  bool limited() const { return this->limited_; }
  float filtered() const { return this->filtered_; }
  float rise() const { return this->rise_now_; }

 protected:
  const ControlParams *prm_{nullptr};
  float kp_{1.0f}, ki_{1.5f}, ki_over_{1.5f}, step_max_per_s_{3.5f};
  bool fill_guard_{true};
  float int_max_{0.25f};
  float filter_tau_{0.15f};
  float sp_weight_{0.0f}, sp_exp_{0.0f};
  float handover_lead_{0.5f};
  float handover_band_{0.7f};
  float release_band_{0.7f};
  float step_band_{0.0f};
  bool track_{false};
  float top_prev_{0.0f};
  bool top_prev_valid_{false};
  bool saturate_{false};    // the loop may use the saturating look-ahead (the cap's loop does it in CapLoop)
  bool saturating_{false};  // a marked step is active: the look-ahead approaches max_pressure
  bool stepping_{false};  // a step up with pressure present waits for the hand-over
  bool armed_{false};     // arm_step() was called, the next control step takes it
  float step_target_{0.0f};
  bool holding_{false};
  bool in_control_{false};  // the loop has taken over (hand-over hysteresis)
  float slow_{0.0f};
  bool slow_valid_{false};
  float u_dry_{0.0f};
  float u_{0.0f};
  float filtered_{0.0f};
  bool filtered_valid_{false};
  bool obs_valid_{false};
  RiseEstimator rise_;
  float rise_now_{0.0f};
  float measured_prev_{0.0f};
  bool prev_valid_{false};
  float target_prev_{0.0f};
  bool target_prev_valid_{false};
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
                               this->prm_->cap_step_max_per_s, false, this->prm_->cap_int_max,
                               this->prm_->filter_tau, 0.0f, 0.0f, 0.0f,  // the lead is in its input
                               this->prm_->cap_handover_band, this->prm_->cap_release_band, this->prm_->step_band);
    this->step_pending_ = false;
    this->has_ceiling_ = false;
    this->ceiling_ = 100.0f;
    this->rise_.reset();
    this->mark_ = false;
    this->saturating_ = false;
    this->pf_valid_ = false;
  }

  /// The cap of a flow or power phase (pressure_model.CapLoop ``free``): a rising wish lifts the
  /// ceiling while the pressure is well below the cap. Off for a pressure phase with a flow limit.
  void set_free(bool free) {
    this->free_ = free;
  }

  /// Mark a step up (a pressure phase with a flow limit, see PressureLoop::arm_step). Only a mark
  /// gives the cap's loop the step band; a plain cap never has it.
  void arm_step() {
    this->mark_ = true;
    if (!this->has_ceiling_)
      this->step_pending_ = true;
    else
      this->loop_.arm_step();
  }

  /// A marked step is active: the cap's look-ahead approaches max_pressure (pressure_model.CapLoop.saturating).
  bool saturating() const { return this->saturating_; }

  /// The power (%) to command: ``wanted`` limited by the cap; ``pressure`` is the raw value.
  float update(double t, float dt, float cap, float pressure, float wanted) {
    const ControlParams &c = *this->prm_;
    if (!this->has_ceiling_) {
      // Starts at the wanted power (plus headroom): far below the cap the loop
      // saturates there (PressureLoop hand-over).
      this->loop_.start(std::min(100.0f, wanted * (1.0f + c.cap_headroom)));
      this->ceiling_ = this->loop_.power();
      this->has_ceiling_ = true;
      if (this->step_pending_) {
        this->step_pending_ = false;
        this->loop_.arm_step();
      }
    }
    const float top = std::min(100.0f, std::max(c.p_min, wanted * (1.0f + c.cap_headroom)));
    // The pressure through the loop's low pass (the active step ends when it first reaches the cap).
    if (!this->pf_valid_) {
      this->pf_ = pressure;
      this->pf_valid_ = true;
    } else {
      this->pf_ += (pressure - this->pf_) * (1.0f - std::exp(-std::min(1.0f, dt) / c.filter_tau));
    }
    if (this->mark_) {
      this->mark_ = false;
      this->saturating_ = this->pf_ >= c.seed_min_pressure;
      this->sat_target_ = cap;
    }
    if (this->saturating_ && (std::fabs(cap - this->sat_target_) > 1e-6f || this->pf_ >= cap - c.tolerance))
      this->saturating_ = false;
    this->loop_.set_track(this->free_);
    const float rise = std::max(0.0f, this->rise_.update(t, pressure, c.cap_slope_window) - c.cap_rise_noise);
    const float lead = approach(pressure, rise, c.cap_lead, this->saturating_ ? approach_limit(c.max_pressure, cap) : 0.0f);
    this->ceiling_ = this->loop_.update(t, dt, cap, lead, top);
    return std::min(wanted, this->ceiling_);
  }

  bool limiting(float wanted) const { return this->has_ceiling_ && this->ceiling_ < wanted; }
  float ceiling() const { return this->ceiling_; }

 protected:
  bool free_{false};
  const ControlParams *prm_{nullptr};
  PressureLoop loop_;
  bool has_ceiling_{false};
  bool step_pending_{false};
  float ceiling_{100.0f};
  RiseEstimator rise_;
  bool mark_{false};        // arm_step() was called, the next update takes it
  bool saturating_{false};  // a marked step is active
  float sat_target_{0.0f};
  float pf_{0.0f};
  bool pf_valid_{false};
};

// ---------------------------------------------------------------------------
// Modes and failsafe
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Flow feed-forward (mode flow): target flow + line pressure -> pump power
// ---------------------------------------------------------------------------

/// The model parameters Home Assistant writes to the device: ``FlowParams.device_values()`` of
/// flow_model.py (decisions.md D8). The trim is folded into the three levels by Home Assistant
/// (level_vlo = s_vlo * trim, level_lo = s_lo * trim, level_hi = s_hi * trim); only they change
/// during a shot. LEVEL_VLO (the level below 2 bar, third learning band) was added last, so the
/// order of the first seven is the one of the earlier 1.5.0b1 build.
enum class FlowParam : uint8_t { A = 0, B, GAMMA, F_MODEL, F_PUMP, LEVEL_LO, LEVEL_HI, LEVEL_VLO, COUNT };
constexpr size_t FLOW_PARAM_COUNT = (size_t) FlowParam::COUNT;

struct FlowParamSpec {
  float min;
  float max;
  float initial;  // before Home Assistant wrote anything (and when a saved value is not usable)
};
/// Range and initial value per parameter; the order is FlowParam. a: g/s at 0 bar, b: g/s per bar,
/// gamma: exponent of the power curve, f_model/f_pump: model minimum and pump minimum (physical %),
/// level_lo/level_hi/level_vlo: the pump factor at 5 bar, at 7.25 bar and below 2 bar times the trim.
/// a = 0 means "no model": mode flow is refused.
constexpr FlowParamSpec FLOW_PARAM_SPEC[FLOW_PARAM_COUNT] = {
    {0.0f, 30.0f, 0.0f},   // A
    {-3.0f, 3.0f, 0.0f},   // B
    {0.3f, 3.0f, 1.0f},    // GAMMA
    {0.0f, 100.0f, 0.0f},  // F_MODEL
    {0.0f, 100.0f, 0.0f},  // F_PUMP
    {0.2f, 2.5f, 1.0f},    // LEVEL_LO
    {0.2f, 2.5f, 1.0f},    // LEVEL_HI
    {0.2f, 2.5f, 1.0f},    // LEVEL_VLO
};
constexpr float FLOW_TARGET_MAX = 20.0f;  // g/s, the most the number "Target flow" takes

/// A parameter value inside its range, NaN for a value that is not a number (the caller ignores it).
inline float clamp_flow_param(FlowParam which, float value) {
  if (!std::isfinite(value))
    return std::numeric_limits<float>::quiet_NaN();
  const FlowParamSpec &sp = FLOW_PARAM_SPEC[(size_t) which];
  return std::min(sp.max, std::max(sp.min, value));
}

/// The value of a parameter number after a restart: the saved value when it is a number inside the
/// range, else the initial value.
inline float choose_flow_param(FlowParam which, bool has_saved, float saved) {
  const FlowParamSpec &sp = FLOW_PARAM_SPEC[(size_t) which];
  if (has_saved && std::isfinite(saved) && saved >= sp.min && saved <= sp.max)
    return saved;
  return sp.initial;
}

/// Centres (bar) of the three learned pump factors: constant below the lowest centre, linear
/// between neighbouring centres, constant above the high one (flow_model.BAND_VLO_CENTRE /
/// BAND_LO_CENTRE / BAND_HI_CENTRE).
constexpr float FLOW_BAND_VLO_BAR = 2.0f;
constexpr float FLOW_BAND_LO_BAR = 5.0f;
constexpr float FLOW_BAND_HI_BAR = 7.25f;
/// At or below this share of ``a`` the flow at full power is taken as stalled: 100 %
/// (flow_model.STALL_SHARE).
constexpr float FLOW_STALL_SHARE = 0.1f;

/// Q(u, P) = s(P) * (a + b P) * g(u) inverted: the physical power (%) that gives ``target`` g/s at
/// line pressure ``pressure``. A mirror of ``FlowParams.power_for`` (flow_model.py, without the
/// compliance term, decisions.md D2) with ``s(P)`` linear between the three levels (``scale()``); the
/// reference test (flow_reference.txt) compares both.
class FlowFeedForward {
 public:
  FlowFeedForward() { this->reset(); }
  void reset() {
    for (size_t i = 0; i < FLOW_PARAM_COUNT; i++)
      this->p_[i] = FLOW_PARAM_SPEC[i].initial;
  }
  void set(FlowParam which, float value) {
    const float v = clamp_flow_param(which, value);
    if (!std::isnan(v))
      this->p_[(size_t) which] = v;
  }
  float get(FlowParam which) const { return this->p_[(size_t) which]; }
  /// The model is complete enough to compute a power (a > 0).
  bool usable() const { return this->p_[(size_t) FlowParam::A] > 0.0f; }

  /// Weight of the high level at ``pressure`` (band_weight).
  static float band_weight(float pressure) {
    if (pressure <= FLOW_BAND_LO_BAR)
      return 0.0f;
    if (pressure >= FLOW_BAND_HI_BAR)
      return 1.0f;
    return (pressure - FLOW_BAND_LO_BAR) / (FLOW_BAND_HI_BAR - FLOW_BAND_LO_BAR);
  }

  /// Weight of the lowest level at ``pressure`` (band_weight_vlo): 1 up to the lowest centre, 0 from the
  /// middle one on.
  static float band_weight_vlo(float pressure) {
    if (pressure <= FLOW_BAND_VLO_BAR)
      return 1.0f;
    if (pressure >= FLOW_BAND_LO_BAR)
      return 0.0f;
    return (FLOW_BAND_LO_BAR - pressure) / (FLOW_BAND_LO_BAR - FLOW_BAND_VLO_BAR);
  }

  /// s(P) including the trim: linear between the band centres, constant outside (FlowParams.factor * trim).
  float scale(float pressure) const {
    const float vlo = this->p_[(size_t) FlowParam::LEVEL_VLO];
    const float lo = this->p_[(size_t) FlowParam::LEVEL_LO];
    const float hi = this->p_[(size_t) FlowParam::LEVEL_HI];
    const float w_vlo = band_weight_vlo(pressure);
    const float w_hi = band_weight(pressure);
    return lo * (1.0f - w_vlo - w_hi) + vlo * w_vlo + hi * w_hi;
  }

  /// Flow at full power without the level (g/s): a + b P (FlowParams.q_full).
  float q_full(float pressure) const {
    return this->p_[(size_t) FlowParam::A] + this->p_[(size_t) FlowParam::B] * std::max(0.0f, pressure);
  }

  /// The physical power (%, unquantised) for ``target`` g/s at ``pressure`` bar, in [F_pump, 100].
  float power(float target, float pressure) const {
    const float a = this->p_[(size_t) FlowParam::A];
    const float qf = this->q_full(pressure);
    if (qf <= FLOW_STALL_SHARE * a)
      return 100.0f;  // no flow reserve: stall / OPV range, or no model
    const float f_pump = this->p_[(size_t) FlowParam::F_PUMP];
    const float q = std::isnan(target) ? 0.0f : target;
    const float sc = this->scale(pressure) * qf;
    if (q <= 0.0f || sc <= 0.0f)
      return f_pump;
    const float share = q / sc;
    if (share >= 1.0f)
      return 100.0f;
    const float f_model = this->p_[(size_t) FlowParam::F_MODEL];
    const float u = f_model + (100.0f - f_model) * std::pow(share, 1.0f / this->p_[(size_t) FlowParam::GAMMA]);
    return std::min(100.0f, std::max(f_pump, u));
  }

  /// The model flow (g/s) at physical ``power`` % and ``pressure`` bar (FlowParams.flow).
  float flow(float power, float pressure) const {
    const float f_model = this->p_[(size_t) FlowParam::F_MODEL];
    const float span = 100.0f - f_model;
    float g;
    if (span <= 0.0f)
      g = power >= 100.0f ? 1.0f : 0.0f;
    else
      g = std::pow(std::min(1.0f, std::max(0.0f, (power - f_model) / span)), this->p_[(size_t) FlowParam::GAMMA]);
    return this->scale(pressure) * this->q_full(pressure) * g;
  }

  /// The level the pump gets for ``power()``: the output is whole percent, so with a pump minimum
  /// above 0 it never goes below that minimum rounded up (HA: PowerGrid.floor_value). Without
  /// this, 12.3 % would be 12 %, and 0.3 % would be 0 % (pump off).
  float level(float target, float pressure) const {
    const float u = this->power(target, pressure);
    const float f_pump = this->p_[(size_t) FlowParam::F_PUMP];
    if (f_pump > 0.0f)
      return std::max(u, std::min(100.0f, std::ceil(f_pump - 1e-4f)));
    return u;
  }

 protected:
  float p_[FLOW_PARAM_COUNT];
};

// ---------------------------------------------------------------------------
// The drive of a flow phase (mirror of FlowDrive in flow_model.py, decision 0094)
// ---------------------------------------------------------------------------

// s of the missing flow the drive adds when Home Assistant wrote no water (flow_model.DRIVE_TAU_CAUTIOUS)
constexpr float DRIVE_TAU_CAUTIOUS = 1.0f;
constexpr float DRIVE_COMPLIANCE = 0.5f;         // mL/bar the pressure rise keeps in the line
constexpr float DRIVE_PRESSURE_MIN_FLOW = 0.3f;  // g/s: the pressure rule needs a flow ...
constexpr float DRIVE_PRESSURE_MIN = 0.2f;       // bar: ... and a pressure at the start
constexpr float DRIVE_LEAD = 0.3f;               // s
constexpr double DRIVE_SLOPE_WINDOW = 0.6;       // s
constexpr double DRIVE_SLOPE_SPAN = 0.25;        // s
constexpr float DRIVE_CAP_SHARE = 0.55f;         // of a pressure cap
constexpr float DRIVE_MAX = 2.0f;                // s: backstop
constexpr float DRIVE_PENDING_MAX = 2.0f;        // s: an armed drive waits this long for mode flow

enum class DriveReason : uint8_t { NONE = 0, FILLED, PRESSURE, BACKSTOP, CAP };

/// One drive: ``update`` with the time since the last call, the line pressure and the pump level
/// in effect during that time; true: the pump stays at 100 %.
class FlowDrive {
 public:
  /// ``water``: the model water (g) it adds beyond the target flow (NaN: the cautious tau).
  void start(float target, float start_flow, float water = std::numeric_limits<float>::quiet_NaN()) {
    this->target_ = target;
    this->start_flow_ = std::max(0.0f, start_flow);
    this->need_ = std::isnan(water) ? (double) DRIVE_TAU_CAUTIOUS * (target - this->start_flow_) : (double) water;
    this->has_start_ = false;
    this->elapsed_ = 0.0;
    this->water_ = 0.0;
    this->count_ = 0;
    this->head_ = 0;
    this->reason_ = DriveReason::NONE;
    this->active_ = true;
  }
  void cancel() { this->active_ = false; }
  bool active() const { return this->active_; }
  DriveReason reason() const { return this->reason_; }

  bool update(float dt, float pressure, float power, const FlowFeedForward &ff, float cap = 0.0f) {
    if (!this->active_)
      return false;
    dt = std::max(0.0f, dt);
    if (!this->has_start_) {
      this->start_pressure_ = pressure;
      this->has_start_ = true;
    }
    this->elapsed_ += dt;
    this->water_ += (double) ff.flow(power, pressure) * dt;
    this->push_(this->elapsed_, pressure);
    const float start = this->start_pressure_;
    const double excess = this->water_ - (double) this->target_ * this->elapsed_ -
                          DRIVE_COMPLIANCE * std::max(0.0f, pressure - start);
    const float ahead = pressure + DRIVE_LEAD * this->rise_();
    if (cap > 0.0f && ahead >= DRIVE_CAP_SHARE * cap)
      this->reason_ = DriveReason::CAP;
    else if (this->start_flow_ > DRIVE_PRESSURE_MIN_FLOW && start > DRIVE_PRESSURE_MIN &&
             ahead >= start * this->target_ / this->start_flow_)
      this->reason_ = DriveReason::PRESSURE;
    else if (excess >= this->need_)
      this->reason_ = DriveReason::FILLED;
    else if (this->elapsed_ >= DRIVE_MAX - 1e-6)
      this->reason_ = DriveReason::BACKSTOP;
    this->active_ = this->reason_ == DriveReason::NONE;
    return this->active_;
  }

 protected:
  static const int N = 128;  // > DRIVE_SLOPE_WINDOW at 100 Hz

  void push_(double t, float p) {
    if (this->count_ == N) {
      this->head_ = (this->head_ + 1) % N;
      this->count_--;
    }
    const int i = (this->head_ + this->count_) % N;
    this->t_[i] = t;
    this->p_[i] = p;
    this->count_++;
    while (this->count_ > 0 && this->t_[this->head_] < t - DRIVE_SLOPE_WINDOW - 1e-9) {
      this->head_ = (this->head_ + 1) % N;
      this->count_--;
    }
  }

  /// Least-squares slope of the window (bar/s, never below 0).
  float rise_() const {
    const int n = this->count_;
    if (n < 3 || this->t_[(this->head_ + n - 1) % N] - this->t_[this->head_] < DRIVE_SLOPE_SPAN)
      return 0.0f;
    double mt = 0, mp = 0;
    for (int k = 0; k < n; k++) {
      mt += this->t_[(this->head_ + k) % N];
      mp += this->p_[(this->head_ + k) % N];
    }
    mt /= n;
    mp /= n;
    double var = 0, cov = 0;
    for (int k = 0; k < n; k++) {
      const double d = this->t_[(this->head_ + k) % N] - mt;
      var += d * d;
      cov += d * (this->p_[(this->head_ + k) % N] - mp);
    }
    const double slope = var > 1e-12 ? cov / var : 0.0;
    return slope > 0 ? (float) slope : 0.0f;
  }

  bool active_{false};
  bool has_start_{false};
  DriveReason reason_{DriveReason::NONE};
  float target_{0.0f};
  float start_flow_{0.0f};
  double need_{0.0};
  float start_pressure_{0.0f};
  double elapsed_{0.0};
  double water_{0.0};
  double t_[N]{};
  float p_[N]{};
  int count_{0};
  int head_{0};
};

enum class PumpMode : uint8_t { POWER = 0, PRESSURE = 1, CAP = 2, FLOW = 3 };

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
    if (mode == PumpMode::FLOW && !this->flow_.usable())
      return false;  // no model written yet: mode flow would run on nothing
    if (mode != PumpMode::FLOW)
      this->cancel_drive();
    if (mode != this->mode_) {
      const bool from_power = this->mode_ == PumpMode::POWER && mode == PumpMode::PRESSURE;
      this->mode_ = mode;
      this->reset_loops_();
      // The pump power number was the start power Home Assistant chose (its
      // learned value): the pressure loop takes it as its seed (see step()).
      this->seed_from_power_ = from_power;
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
  /// Mode flow: the target flow (g/s) and the model parameters Home Assistant writes. A parameter
  /// that is not a number is ignored; a target that is not a number counts as 0.
  void set_target_flow(float gps) {
    const float target = std::isnan(gps) ? 0.0f : std::min(FLOW_TARGET_MAX, std::max(0.0f, gps));
    if (std::fabs(target - this->target_flow_) > 1e-6f)
      this->stop_drive_();  // a new target: the drive was for the old one (an armed one stays)
    this->target_flow_ = target;
  }
  /// The number ``Flow drive water``: the water (g) of the next drive, written before ``Flow drive``.
  void set_flow_drive_water(float grams) {
    if (std::isfinite(grams) && grams >= 0.0f)
      this->drive_water_ = grams;
  }
  /// The number ``Flow drive``: the cup flow now (g/s) arms one drive for the next step of mode flow
  /// (dropped after DRIVE_PENDING_MAX s without it); a negative value cancels it.
  void set_flow_drive(float start_flow) {
    if (!std::isfinite(start_flow))
      return;
    if (start_flow < 0.0f) {
      this->cancel_drive();
      return;
    }
    this->drive_pending_ = true;
    this->drive_start_flow_ = start_flow;
    this->drive_age_ = 0.0f;
  }
  void cancel_drive() {
    this->drive_pending_ = false;
    this->drive_water_ = std::numeric_limits<float>::quiet_NaN();
    this->stop_drive_();
  }
  /// The number ``Cap free``: the cap of mode cap is that of a flow or power phase (CapLoop::set_free).
  /// Mode flow is always free.
  void set_cap_free(bool free) { this->cap_free_ = free; }
  void set_flow_param(FlowParam which, float value) { this->flow_.set(which, value); }
  void set_cap(float bar) {
    this->cap_ = std::isnan(bar) ? 0.0f : std::max(0.0f, bar);
    if (this->cap_ <= 0.0f)
      this->cap_loop_.reset();
  }

  /// API connection state; the loss is the failsafe edge.
  void set_api_connected(bool connected) {
    if (this->api_known_ && this->api_ok_ && !connected)
      this->cancel_drive();  // nobody to end it from outside: back to the model power
    if (this->api_known_ && this->api_ok_ && !connected && this->mode_ == PumpMode::POWER)
      this->wanted_ = 100.0f;  // power mode: immediately 100 %, no HA needed
    this->api_ok_ = connected;
    this->api_known_ = true;
  }

  // --- the control step -----------------------------------------------------

  /// One step of ``dt`` s with the unfiltered pressure of this sample (NaN:
  /// not valid). Returns the pump level in % (0..100, unrounded).
  /// ``filtered_bar`` (NaN: take the raw value) is the filtered pressure the feed-forward of mode flow reads.
  float step(float dt, float pressure_bar, float filtered_bar = std::numeric_limits<float>::quiet_NaN()) {
    this->time_ += dt;
    if (this->drive_pending_) {
      this->drive_age_ += dt;
      if (this->drive_age_ > DRIVE_PENDING_MAX)
        this->drive_pending_ = false;
    }
    const bool valid = !std::isnan(pressure_bar) && this->has_sensor_;
    if (valid != this->sensor_valid_) {
      this->sensor_valid_ = valid;
      if (!valid)
        this->cancel_drive();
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
    if (this->mode_ == PumpMode::FLOW) {
      // Feed-forward from the target flow and the line pressure (a model gone unusable: 100 %, like a
      // lost sensor). With a cap: the lower of the feed-forward and the cap's loop, as in mode cap.
      if (!this->flow_.usable()) {
        this->level_ = 100.0f;
        return this->level_;
      }
      const float p = std::isnan(filtered_bar) ? pressure_bar : filtered_bar;
      const float ff = this->flow_.level(this->target_flow_, p);
      if (this->drive_pending_ && this->target_flow_ > 0.0f) {
        this->drive_.start(this->target_flow_, this->drive_start_flow_, this->drive_water_);
        this->drive_pending_ = false;
        this->drive_water_ = std::numeric_limits<float>::quiet_NaN();
      }
      this->drive_model_level_ = ff;
      float wanted = ff;
      if (this->drive_.active() && this->drive_.update(dt, p, this->level_, this->flow_, this->cap_))
        wanted = 100.0f;
      if (this->cap_ > 0.0f) {
        this->cap_loop_.set_free(true);
        this->level_ = this->cap_loop_.update(this->time_, dt, this->cap_, pressure_bar, wanted);
        if (this->drive_.active() && this->level_ < 99.5f) {
          this->drive_.cancel();  // the cap limits: nothing left to drive
          this->level_ = std::min(this->level_, ff);
        }
      } else {
        this->level_ = wanted;
      }
      return this->level_;
    }
    if (this->mode_ == PumpMode::PRESSURE) {
      if (!this->started_) {
        float seed;
        if (pressure_bar >= this->prm_.seed_min_pressure) {
          seed = this->level_ * this->target_ / pressure_bar;  // linear guess from the power so far
        } else if (this->seed_from_power_ && this->wanted_ >= this->prm_.p_min && this->wanted_ < 100.0f) {
          seed = this->wanted_;  // entered from power at a low pressure: the power Home Assistant set
        } else {
          seed = this->prm_.seed_share * 100.0f * this->target_ / std::max(this->prm_.max_pressure, 1.0f);
        }
        this->loop_.start(std::max(this->prm_.p_min, std::min(100.0f, seed)));
        this->started_ = true;
        if (this->step_pending_) {
          this->step_pending_ = false;
          this->loop_.arm_step();
        }
      } else if (this->step_pending_) {
        this->step_pending_ = false;
        this->loop_.arm_step();
      }
      this->level_ = this->loop_.update(this->time_, dt, this->target_, pressure_bar, 100.0f, this->prm_.lead);
    } else {  // CAP
      if (this->cap_ > 0.0f) {
        this->cap_loop_.set_free(this->cap_free_);
        this->level_ = this->cap_loop_.update(this->time_, dt, this->cap_, pressure_bar, this->wanted_);
      } else {
        this->level_ = this->wanted_;  // cap off
      }
    }
    return this->level_;
  }

  /// The machine's maximum pressure (bar) at run time (the device number): the seed reference and the limit
  /// of the look-ahead after a marked step. The loops read it from the controller's parameters, so the next
  /// control step uses it. NaN is ignored; 0 or less: no limit, the look-ahead stays linear.
  void set_max_pressure(float bar) {
    if (!std::isnan(bar))
      this->prm_.max_pressure = bar;
  }
  float max_pressure() const { return this->prm_.max_pressure; }

  /// The step mark of the integration (button ``Pressure step``), sent after the target (or cap) and
  /// the mode: the next control step of the pressure loop (mode pressure) or of the cap's loop (mode
  /// cap, with a cap set) uses the step band. In mode power it does nothing. A mode change or a
  /// returning sensor drops an earlier mark (reset_loops_); only the mark arms.
  void arm_step() {
    if (this->mode_ == PumpMode::PRESSURE)
      this->step_pending_ = true;
    else if (this->mode_ == PumpMode::CAP && this->cap_ > 0.0f)
      this->cap_loop_.arm_step();
  }

  /// A marked step waits for the hand-over (for the tests).
  bool step_waiting() const { return this->loop_.stepping(); }

  /// A marked step is active: the look-ahead of the pressure loop (or of the cap's loop) approaches
  /// ``max_pressure`` (for the tests).
  bool step_saturating() const { return this->loop_.saturating() || this->cap_loop_.saturating(); }

  PumpMode mode() const { return this->mode_; }
  float level() const { return this->level_; }
  float wanted() const { return this->wanted_; }
  float target() const { return this->target_; }
  float target_flow() const { return this->target_flow_; }
  const FlowFeedForward &flow_model() const { return this->flow_; }
  const FlowDrive &drive() const { return this->drive_; }
  float cap() const { return this->cap_; }
  bool sensor_valid() const { return this->sensor_valid_; }
  bool has_sensor() const { return this->has_sensor_; }

 protected:
  void reset_loops_() {
    this->loop_ = PressureLoop(&this->prm_, this->prm_.kp, this->prm_.ki, this->prm_.ki, this->prm_.step_max_per_s,
                               false, this->prm_.int_max, this->prm_.filter_tau, this->prm_.sp_weight,
                               this->prm_.sp_exp, -1.0f, -1.0f, -1.0f, this->prm_.step_band, true);
    this->started_ = false;
    this->step_pending_ = false;
    this->seed_from_power_ = false;
    this->cap_loop_.reset();
  }

  ControlParams prm_;
  bool has_sensor_{false};
  PumpMode mode_{PumpMode::POWER};
  float wanted_{100.0f};
  float target_{0.0f};
  float cap_{0.0f};
  float target_flow_{0.0f};
  FlowFeedForward flow_;
  /// End a running drive: the power it leaves behind is the model power, not its 100 % (a pressure
  /// phase takes the level as its seed).
  void stop_drive_() {
    if (this->drive_.active())
      this->level_ = std::min(this->level_, this->drive_model_level_);
    this->drive_.cancel();
  }

  FlowDrive drive_;
  float drive_model_level_{100.0f};
  float drive_water_{std::numeric_limits<float>::quiet_NaN()};
  bool drive_pending_{false};
  float drive_start_flow_{0.0f};
  float drive_age_{0.0f};
  bool cap_free_{false};
  float level_{100.0f};
  bool sensor_valid_{false};
  bool started_{false};
  bool step_pending_{false};  // arm_step() in mode pressure, taken at the next step
  bool seed_from_power_{false};  // mode pressure was entered from power (wanted_ is the seed)
  bool api_ok_{false};
  bool api_known_{false};
  double time_{0.0};
  PressureLoop loop_;
  CapLoop cap_loop_;
};

}  // namespace psm_pump
}  // namespace esphome
