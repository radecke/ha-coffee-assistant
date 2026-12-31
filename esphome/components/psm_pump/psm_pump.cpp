#include "psm_pump.h"
#include "esphome/core/log.h"
#include "esphome/core/defines.h"
#ifdef USE_API
#include "esphome/components/api/api_server.h"
#endif

#include <algorithm>
#include <cmath>

namespace esphome {
namespace psm_pump {

static const char *const TAG = "psm_pump";
static const uint64_t WATCHDOG_PERIOD_US = 5000;

void IRAM_ATTR PSMStore::gpio_intr(PSMStore *store) {
  const int64_t now = esp_timer_get_time();
  portENTER_CRITICAL_ISR(&store->mux);
  // The decision itself (debounce, divider, accumulator) lives in pump_logic.h.
  const PsmCore::Result r = store->core.on_zero_cross(now);
  if (r == PsmCore::PASS)
    store->out.digital_write(true);
  else if (r == PsmCore::SKIP)
    store->out.digital_write(false);
  // The level is held until the next counted zero crossing (updateControl()).
  portEXIT_CRITICAL_ISR(&store->mux);
}

void PSMStore::timer_cb(void *arg) {
  auto *store = static_cast<PSMStore *>(arg);
  const int64_t now = esp_timer_get_time();
  portENTER_CRITICAL(&store->mux);
  // Backstop: no more zero crossings -> output permanently HIGH (100 %).
  if (store->core.on_watchdog(now))
    store->out.digital_write(true);
  portEXIT_CRITICAL(&store->mux);
}

void PSMPump::apply_level_(float percent) {
  // The pump level, quantised exactly as the original set_level() did.
  const uint32_t v = psm_quantise(percent);
  if (v != this->store_.core.value)
    ESP_LOGD(TAG, "Leistung: %u %%", (unsigned) v);
  this->store_.core.value = v;
}

void PSMPump::set_level(float percent) {
  this->ctrl_.set_wanted_power(percent);
  // Mode power: the wanted power is the pump level, at once as before. In the
  // other modes the controller sets the level on its next step.
  if (this->ctrl_.mode() == PumpMode::POWER)
    this->apply_level_(this->ctrl_.wanted());
}

bool PSMPump::request_mode(PumpMode mode) {
  if (!this->ctrl_.request_mode(mode)) {
    // Name the reason the controller refused for: it checks the sensor first, then the model.
    const bool sensor_ok = this->ctrl_.has_sensor() && this->ctrl_.sensor_valid();
    if (mode == PumpMode::FLOW && sensor_ok && !this->ctrl_.flow_model().usable())
      ESP_LOGW(TAG, "Mode %u refused: no flow model (Flow model a = 0)", (unsigned) mode);
    else
      ESP_LOGW(TAG, "Mode %u refused: no valid pressure sensor", (unsigned) mode);
    return false;
  }
  if (mode == PumpMode::POWER)
    this->apply_level_(this->ctrl_.wanted());
  return true;
}

void PumpModeSelect::control(size_t index) {
  // Options: 0 power, 1 pressure, 2 cap, 3 flow (see __init__.py).
  if (index > 3)
    return;
  if (this->parent_->request_mode(static_cast<PumpMode>(index)))
    this->publish_state(index);
  else
    this->publish_state(this->active_index_);  // refused: show the mode that still holds
}

void PumpNumber::control(float value) {
  if (this->is_cap_)
    this->parent_->set_pressure_cap(value);
  else
    this->parent_->set_target_pressure(value);
  this->publish_state(value);
}

void PumpMaxPressureNumber::control(float value) {
  if (!std::isfinite(value))
    return;
  this->parent_->set_max_pressure(value);
  this->publish_state(value);
  this->pref_.save(&value);
}

void PumpMaxPressureNumber::restore(float initial) {
  this->pref_ = this->make_entity_preference<float>();
  float saved = 0.0f;
  const bool has_saved = this->pref_.load(&saved);
  const float value = choose_max_pressure(has_saved, saved, initial);
  this->parent_->set_max_pressure(value);
  this->publish_state(value);
}

void PSMPump::set_max_pressure(float bar) {
  const float value = clamp_max_pressure(bar);
  if (std::isnan(value))
    return;
  this->params_.max_pressure = value;
  // The controller holds its own copy of the parameters; a change in operation reaches the loops here.
  this->ctrl_.set_max_pressure(this->params_.max_pressure);
}

void PumpFlowNumber::control(float value) {
  if (!std::isfinite(value))
    return;
  if (this->param_ == -2) {
    const float v = std::min(FLOW_TARGET_MAX, std::max(-1.0f, value));
    this->parent_->set_flow_drive(v);
    this->publish_state(v);
    return;
  }
  if (this->param_ == -4) {
    const float v = std::min(100.0f, std::max(0.0f, value));
    this->parent_->set_flow_drive_water(v);
    this->publish_state(v);
    return;
  }
  if (this->param_ == -3) {
    this->parent_->set_cap_free(value >= 0.5f);
    this->publish_state(value >= 0.5f ? 1.0f : 0.0f);
    return;
  }
  if (this->param_ < 0) {
    this->parent_->set_target_flow(value);
    this->publish_state(std::min(FLOW_TARGET_MAX, std::max(0.0f, value)));
    return;
  }
  const FlowParam which = static_cast<FlowParam>(this->param_);
  const float v = clamp_flow_param(which, value);
  this->parent_->set_flow_param(which, v);
  this->publish_state(v);
  this->pref_.save(&v);
}

void PumpFlowNumber::restore() {
  if (this->param_ < 0) {
    // Not saved: the target and a drive start with nothing, the cap with the earlier hand-over.
    this->publish_state(this->param_ == -2 ? -1.0f : 0.0f);
    return;
  }
  const FlowParam which = static_cast<FlowParam>(this->param_);
  this->pref_ = this->make_entity_preference<float>();
  float saved = 0.0f;
  const bool has_saved = this->pref_.load(&saved);
  const float value = choose_flow_param(which, has_saved, saved);
  this->parent_->set_flow_param(which, value);
  this->publish_state(value);
}

void PumpStepButton::press_action() { this->parent_->mark_pressure_step(); }

void PSMPump::publish_pressure_() {
  if (this->pressure_sensor_ != nullptr)
    this->pressure_sensor_->publish_state(this->sensor_.bar());  // NaN while not valid
  if (this->controller_power_sensor_ != nullptr)
    this->controller_power_sensor_->publish_state(this->store_.core.value);
}

void PSMPump::setup() {
  // Startzustand: kein Nulldurchgang bekannt -> Failsafe, Ausgang HIGH.
  this->out_pin_->setup();
  this->out_pin_->digital_write(true);
  this->store_.out = this->out_pin_->to_isr();
  this->store_.core.failsafe = true;

  this->zc_pin_->setup();
  this->zc_pin_->attach_interrupt(&PSMStore::gpio_intr, &this->store_, this->interrupt_type_);

  esp_timer_create_args_t args{};
  args.callback = &PSMStore::timer_cb;
  args.arg = &this->store_;
  args.dispatch_method = ESP_TIMER_TASK;
  args.name = "psm_watchdog";
  if (esp_timer_create(&args, &this->watchdog_) != ESP_OK ||
      esp_timer_start_periodic(this->watchdog_, WATCHDOG_PERIOD_US) != ESP_OK) {
    ESP_LOGE(TAG, "ZC-Watchdog-Timer konnte nicht gestartet werden");
    this->mark_failed();
    return;
  }
  this->last_update_ms_ = millis();

  // The restored "Max pressure" is part of the parameters the controller takes here.
  if (this->max_pressure_number_ != nullptr)
    this->max_pressure_number_->restore(this->params_.max_pressure);
  for (PumpFlowNumber *n : this->flow_param_numbers_)
    n->restore();
  if (this->flow_target_number_ != nullptr)
    this->flow_target_number_->restore();
  if (this->flow_drive_number_ != nullptr)
    this->flow_drive_number_->restore();
  if (this->cap_free_number_ != nullptr)
    this->cap_free_number_->restore();
  if (this->flow_drive_water_number_ != nullptr)
    this->flow_drive_water_number_->restore();
  this->ctrl_.configure(this->params_, this->adc_ != nullptr);
  this->ctrl_.set_wanted_power(this->store_.core.value);
  if (this->adc_ != nullptr) {
    this->last_sample_us_ = micros();
    this->high_freq_.start();  // sample at 50-100 Hz, not at the 60 Hz main loop
    if (this->target_number_ != nullptr)
      this->target_number_->publish_state(0.0f);
    if (this->cap_number_ != nullptr)
      this->cap_number_->publish_state(0.0f);
    if (this->mode_select_ != nullptr)
      this->mode_select_->publish_state((size_t) 0);
  }
}

void PSMPump::control_tick_(uint32_t now_us) {
  const uint32_t elapsed = now_us - this->last_sample_us_;
  if (elapsed < this->sample_period_us_)
    return;
  this->last_sample_us_ = now_us;
  const float dt = elapsed * 1e-6f;
  // A failed read is NaN: implausible, never a pressure.
  this->sensor_.feed(this->adc_->sample(), dt);
  const float level = this->ctrl_.step(dt, this->sensor_.raw_bar(), this->sensor_.bar());
  if (this->ctrl_.mode() != PumpMode::POWER)
    this->apply_level_(level);
  const bool valid = this->sensor_.valid();
  if (valid != this->had_valid_) {
    this->had_valid_ = valid;
    if (valid)
      ESP_LOGI(TAG, "Drucksensor gueltig: %.2f bar", this->sensor_.bar());
    else
      ESP_LOGW(TAG, "Drucksensor ungueltig (Spannung ausserhalb der Kennlinie) - Modi pressure/cap: 100 %%");
  }
}

void PSMPump::loop() {
#ifdef USE_API
  // Failsafe: API connection lost -> power mode: 100 % at once (the controller
  // keeps its last target / cap in the other modes). Independent of HA.
  const bool connected = api::global_api_server != nullptr && api::global_api_server->is_connected();
  if (connected != this->api_connected_) {
    this->api_connected_ = connected;
    this->ctrl_.set_api_connected(connected);
    if (this->ctrl_.mode() == PumpMode::POWER)
      this->apply_level_(this->ctrl_.wanted());
  }
#endif
  if (this->adc_ != nullptr) {
    this->control_tick_(micros());
    const uint32_t now_ms = millis();
    if (now_ms - this->last_publish_ms_ >= this->publish_period_ms_) {
      this->last_publish_ms_ = now_ms;
      this->publish_pressure_();
    }
  }
  const int8_t present = this->store_.core.failsafe ? 0 : 1;
  if (present != this->last_present_) {
    if (present) {
      ESP_LOGI(TAG, "Nulldurchgang erkannt – PSM aktiv (Leistung %u %%)", (unsigned) this->store_.core.value);
    } else {
      ESP_LOGW(TAG, "Kein Nulldurchgang (> %u us) – Failsafe: Ausgang dauerhaft HIGH (100 %%)",
               (unsigned) this->store_.core.timeout_us);
    }
    this->last_present_ = present;
    if (this->zc_present_sensor_ != nullptr)
      this->zc_present_sensor_->publish_state(present);
  }
}

void PSMPump::update() {
  uint32_t zc, dec, pass;
  bool failsafe;
  portENTER_CRITICAL(&this->store_.mux);
  zc = this->store_.core.zc_count;
  dec = this->store_.core.decision_count;
  pass = this->store_.core.pass_count;
  failsafe = this->store_.core.failsafe;
  this->store_.core.zc_count = 0;
  this->store_.core.decision_count = 0;
  this->store_.core.pass_count = 0;
  portEXIT_CRITICAL(&this->store_.mux);

  const uint32_t now = millis();
  const float dt = (now - this->last_update_ms_) / 1000.0f;
  this->last_update_ms_ = now;
  if (dt <= 0)
    return;

  const float freq = zc / dt;
  // Pro durchgelassener Entscheidung bleibt der Ausgang divider Halbwellen HIGH.
  const float halfwaves = (float) pass * this->store_.core.divider / dt;
  float share;
  if (dec > 0) {
    share = 100.0f * pass / dec;
  } else {
    share = failsafe ? 100.0f : NAN;  // Failsafe: Ausgang dauerhaft HIGH
  }

  ESP_LOGV(TAG, "ZC %.1f Hz, Entscheidungen %u, durchgelassen %u, Anteil %.1f %%, Failsafe %s", freq,
           (unsigned) dec, (unsigned) pass, share, YESNO(failsafe));

  if (this->zc_frequency_sensor_ != nullptr)
    this->zc_frequency_sensor_->publish_state(freq);
  if (this->passed_halfwaves_sensor_ != nullptr)
    this->passed_halfwaves_sensor_->publish_state(halfwaves);
  if (this->actual_share_sensor_ != nullptr)
    this->actual_share_sensor_->publish_state(share);
}

void PSMPump::dump_config() {
  ESP_LOGCONFIG(TAG, "PSM Pump:");
  LOG_PIN("  Zero-Cross Pin: ", this->zc_pin_);
  LOG_PIN("  Output Pin: ", this->out_pin_);
  ESP_LOGCONFIG(TAG,
                "  Flanke: %s\n"
                "  Divider: %u\n"
                "  Min. ZC-Abstand: %u us\n"
                "  ZC-Timeout (Failsafe HIGH): %u us\n"
                "  Leistung: %u %%",
                this->interrupt_type_ == gpio::INTERRUPT_RISING_EDGE ? "RISING" : "FALLING",
                (unsigned) this->store_.core.divider, (unsigned) this->store_.core.min_interval_us,
                (unsigned) this->store_.core.timeout_us, (unsigned) this->store_.core.value);
  LOG_UPDATE_INTERVAL(this);
  LOG_SENSOR("  ", "ZC-Frequenz", this->zc_frequency_sensor_);
  LOG_SENSOR("  ", "Halbwellen/s", this->passed_halfwaves_sensor_);
  LOG_SENSOR("  ", "Anteil", this->actual_share_sensor_);
  LOG_BINARY_SENSOR("  ", "Nulldurchgang", this->zc_present_sensor_);
  if (this->adc_ != nullptr) {
    ESP_LOGCONFIG(TAG,
                  "  Drucksensor: Abtastung %u us, Veroeffentlichung %u ms\n"
                  "  Regler: kp %.2f, ki %.2f, Toleranz %.2f bar, max. Druck %.1f bar",
                  (unsigned) this->sample_period_us_, (unsigned) this->publish_period_ms_, this->params_.kp,
                  this->params_.ki, this->params_.tolerance, this->params_.max_pressure);
    LOG_SENSOR("  ", "Druck", this->pressure_sensor_);
    LOG_SENSOR("  ", "Reglerleistung", this->controller_power_sensor_);
  } else {
    ESP_LOGCONFIG(TAG, "  Drucksensor: keiner (nur Modus power)");
  }
}

}  // namespace psm_pump
}  // namespace esphome
