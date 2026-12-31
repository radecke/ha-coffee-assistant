#pragma once

// psm_pump – Pulse Skip Modulation fuer eine Vibrationspumpe hinter einem
// RobotDyn-AC-Dimmer (Z-C-Eingang, PSM-Ausgang auf das Triac-Gate).
//
// Fachlich nach banoz/PSM.Library (von GaggiMate genutzt):
//  * Bei jedem (gezaehlten) Nulldurchgang: a += value; a >= range -> a -= range,
//    durchlassen; sonst ueberspringen; a > range -> a = 0, durchlassen.
//  * Der Ausgang wird HIGH bzw. LOW gesetzt und bis zum naechsten gezaehlten
//    Nulldurchgang gehalten (Triac bleibt die ganze Halbwelle bzw. bei
//    divider 2 die ganze Periode gezuendet).
//  * range = 100, Wert 0..100 (wie GaggiMate: PSM(sense, ssr, 100, FALLING, 1, 4)).
//
// Sicherheit:
//  * Ohne Nulldurchgang laenger als zero_cross_timeout (Default 30 ms) wird der
//    Ausgang dauerhaft HIGH gesetzt (= 100 %, Maschine laeuft wie ohne Modul).
//    Geprueft von einem esp_timer alle 5 ms, unabhaengig von der ESPHome-loop.

#include "esphome/core/component.h"
#include "esphome/core/hal.h"
#include "esphome/components/sensor/sensor.h"
#include "esphome/components/binary_sensor/binary_sensor.h"
#include "esphome/components/button/button.h"
#include "esphome/components/number/number.h"
#include "esphome/components/select/select.h"
#include "esphome/components/voltage_sampler/voltage_sampler.h"

#include "pump_logic.h"

#include <vector>

#include <esp_timer.h>
#include <freertos/FreeRTOS.h>

namespace esphome {
namespace psm_pump {

struct PSMStore {
  ISRInternalGPIOPin out;
  PsmCore core;  // decision state, see pump_logic.h
  portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;

  static void gpio_intr(PSMStore *store);
  static void timer_cb(void *arg);
};

class PSMPump;

class PumpModeSelect : public select::Select, public Parented<PSMPump> {
 protected:
  void control(size_t index) override;
};

class PumpNumber : public number::Number, public Parented<PSMPump> {
 public:
  void set_is_cap(bool is_cap) { this->is_cap_ = is_cap; }

 protected:
  void control(float value) override;
  bool is_cap_{false};
};

/// Number "Max pressure": the maximum machine pressure the loops use (bar). Initial value: the YAML
/// `max_pressure`; the last value is restored after a restart.
class PumpMaxPressureNumber : public number::Number, public Parented<PSMPump> {
 public:
  /// Restore the saved value (or take `initial`), publish it and hand it to the controller.
  void restore(float initial);

 protected:
  void control(float value) override;
  ESPPreferenceObject pref_;
};

/// The numbers of mode flow (1.5.0): "Target flow" (g/s) and the model parameters Home Assistant writes
/// (flow_model.py). The parameters are restored after a restart; the target is not (the pump starts in
/// mode power, so a saved target never runs).
class PumpFlowNumber : public number::Number, public Parented<PSMPump> {
 public:
  /// ``param`` -1: the target flow, -2: the flow drive, -3: cap free, -4: the flow drive's water
  /// (1.7.0); else a FlowParam.
  void set_param(int param) { this->param_ = param; }
  /// Restore the saved value (or take the initial one), publish it and hand it to the controller.
  void restore();

 protected:
  void control(float value) override;
  int param_{-1};
  ESPPreferenceObject pref_;
};

class PumpStepButton : public button::Button, public Parented<PSMPump> {
 protected:
  void press_action() override;
};

class PSMPump : public PollingComponent {
 public:
  void set_zero_cross_pin(InternalGPIOPin *pin) { this->zc_pin_ = pin; }
  void set_output_pin(InternalGPIOPin *pin) { this->out_pin_ = pin; }
  void set_interrupt_type(gpio::InterruptType type) { this->interrupt_type_ = type; }
  void set_divider(uint8_t divider) { this->store_.core.divider = divider < 1 ? 1 : divider; }
  void set_min_zc_interval_us(uint32_t us) { this->store_.core.min_interval_us = us; }
  void set_zc_timeout_us(uint32_t us) { this->store_.core.timeout_us = us; }

  void set_zc_frequency_sensor(sensor::Sensor *s) { this->zc_frequency_sensor_ = s; }
  void set_passed_halfwaves_sensor(sensor::Sensor *s) { this->passed_halfwaves_sensor_ = s; }
  void set_actual_share_sensor(sensor::Sensor *s) { this->actual_share_sensor_ = s; }
  void set_zc_present_sensor(binary_sensor::BinarySensor *s) { this->zc_present_sensor_ = s; }

  // --- pressure controller (only with a pressure_sensor block) -------------
  void set_pressure_adc(voltage_sampler::VoltageSampler *adc) { this->adc_ = adc; }
  void set_sensor_calibration(float v_min, float v_max, float full_scale, float tolerance_v, float voltage_factor,
                              uint32_t valid_after, float filter_tau, float max_jump_fraction) {
    SensorCal cal;
    cal.v_min = v_min;
    cal.v_max = v_max;
    cal.full_scale = full_scale;
    cal.tolerance_v = tolerance_v;
    cal.voltage_factor = voltage_factor;
    cal.valid_after = valid_after;
    cal.filter_tau = filter_tau;
    cal.max_jump_fraction = max_jump_fraction;
    this->sensor_.configure(cal);
    this->params_.filter_tau = filter_tau;  // the controller filters the raw value with the same constant
  }
  void set_pressure_gains(float kp, float ki, float tolerance, float max_pressure, float fill_fraction,
                          float fill_boost, float lead, float int_max, float sp_weight, float sp_exp) {
    this->params_.lead = lead;
    this->params_.int_max = int_max;
    this->params_.sp_weight = sp_weight;
    this->params_.sp_exp = sp_exp;
    this->params_.kp = kp;
    this->params_.ki = ki;
    this->params_.tolerance = tolerance;
    this->params_.max_pressure = max_pressure;
    this->params_.fill_fraction = fill_fraction;
    this->params_.fill_boost = fill_boost;
  }
  void set_cap_gains(float kp, float ki, float ki_over, float lead) {
    this->params_.cap_kp = kp;
    this->params_.cap_ki = ki;
    this->params_.cap_ki_over = ki_over;
    this->params_.cap_lead = lead;
  }
  void set_sample_period_us(uint32_t us) { this->sample_period_us_ = us; }
  void set_publish_period_ms(uint32_t ms) { this->publish_period_ms_ = ms; }
  void set_mode_select(PumpModeSelect *s) { this->mode_select_ = s; }
  void set_target_number(PumpNumber *n) { this->target_number_ = n; }
  void set_cap_number(PumpNumber *n) { this->cap_number_ = n; }
  void set_step_button(PumpStepButton *b) { this->step_button_ = b; }
  void set_max_pressure_number(PumpMaxPressureNumber *n) { this->max_pressure_number_ = n; }
  /// The numbers of mode flow: the target (param -1) and one per FlowParam, in FlowParam order.
  void set_flow_target_number(PumpFlowNumber *n) { this->flow_target_number_ = n; }
  void add_flow_param_number(PumpFlowNumber *n) { this->flow_param_numbers_.push_back(n); }
  void set_flow_drive_number(PumpFlowNumber *n) { this->flow_drive_number_ = n; }
  void set_flow_drive_water_number(PumpFlowNumber *n) { this->flow_drive_water_number_ = n; }
  void set_cap_free_number(PumpFlowNumber *n) { this->cap_free_number_ = n; }
  void set_pressure_sensor(sensor::Sensor *s) { this->pressure_sensor_ = s; }
  void set_controller_power_sensor(sensor::Sensor *s) { this->controller_power_sensor_ = s; }

  /// Pump mode requested by the select. False: refused (no valid sensor).
  bool request_mode(PumpMode mode);
  void set_target_pressure(float bar) { this->ctrl_.set_target(bar); }
  void set_pressure_cap(float bar) { this->ctrl_.set_cap(bar); }
  /// Number "Max pressure": the maximum machine pressure of the loops (bar, 1..16).
  void set_max_pressure(float bar);
  /// Button "Pressure step": the target (or cap) just written steps up; see PumpController::arm_step.
  void mark_pressure_step() { this->ctrl_.arm_step(); }
  /// Numbers "Target flow" and the flow model parameters (mode flow).
  void set_target_flow(float gps) { this->ctrl_.set_target_flow(gps); }
  void set_flow_drive(float start_flow) { this->ctrl_.set_flow_drive(start_flow); }
  void set_flow_drive_water(float grams) { this->ctrl_.set_flow_drive_water(grams); }
  void set_cap_free(bool free) { this->ctrl_.set_cap_free(free); }
  void set_flow_param(FlowParam which, float value) { this->ctrl_.set_flow_param(which, value); }

  /// Wanted power in percent (0..100), rounded to whole percent. In mode
  /// power it is the pump level; in mode cap the start and top value.
  void set_level(float percent);
  float get_level() const { return this->store_.core.value; }
  bool is_failsafe() const { return this->store_.core.failsafe; }

  void setup() override;
  void loop() override;
  void update() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::HARDWARE; }

 protected:
  void apply_level_(float percent);
  void control_tick_(uint32_t now_us);
  void publish_pressure_();

  InternalGPIOPin *zc_pin_{nullptr};
  InternalGPIOPin *out_pin_{nullptr};
  gpio::InterruptType interrupt_type_{gpio::INTERRUPT_FALLING_EDGE};
  PSMStore store_;
  esp_timer_handle_t watchdog_{nullptr};
  uint32_t last_update_ms_{0};
  int8_t last_present_{-1};

  sensor::Sensor *zc_frequency_sensor_{nullptr};
  sensor::Sensor *passed_halfwaves_sensor_{nullptr};
  sensor::Sensor *actual_share_sensor_{nullptr};
  binary_sensor::BinarySensor *zc_present_sensor_{nullptr};

  // pressure controller
  voltage_sampler::VoltageSampler *adc_{nullptr};
  PressureSensor sensor_;
  ControlParams params_;
  PumpController ctrl_;
  uint32_t sample_period_us_{10000};
  uint32_t publish_period_ms_{100};
  uint32_t last_sample_us_{0};
  uint32_t last_publish_ms_{0};
  bool api_connected_{false};
  bool had_valid_{false};
  PumpModeSelect *mode_select_{nullptr};
  PumpNumber *target_number_{nullptr};
  PumpNumber *cap_number_{nullptr};
  PumpStepButton *step_button_{nullptr};
  PumpMaxPressureNumber *max_pressure_number_{nullptr};
  PumpFlowNumber *flow_target_number_{nullptr};
  PumpFlowNumber *flow_drive_number_{nullptr};
  PumpFlowNumber *flow_drive_water_number_{nullptr};
  PumpFlowNumber *cap_free_number_{nullptr};
  std::vector<PumpFlowNumber *> flow_param_numbers_;
  sensor::Sensor *pressure_sensor_{nullptr};
  sensor::Sensor *controller_power_sensor_{nullptr};
  HighFrequencyLoopRequester high_freq_;
};

}  // namespace psm_pump
}  // namespace esphome
