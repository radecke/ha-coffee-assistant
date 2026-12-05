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

#include <esp_timer.h>
#include <freertos/FreeRTOS.h>

namespace esphome {
namespace psm_pump {

static const uint32_t PSM_RANGE = 100;

struct PSMStore {
  ISRInternalGPIOPin out;
  volatile uint32_t value{PSM_RANGE};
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
  portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;

  static void gpio_intr(PSMStore *store);
  static void timer_cb(void *arg);
};

class PSMPump : public PollingComponent {
 public:
  void set_zero_cross_pin(InternalGPIOPin *pin) { this->zc_pin_ = pin; }
  void set_output_pin(InternalGPIOPin *pin) { this->out_pin_ = pin; }
  void set_interrupt_type(gpio::InterruptType type) { this->interrupt_type_ = type; }
  void set_divider(uint8_t divider) { this->store_.divider = divider < 1 ? 1 : divider; }
  void set_min_zc_interval_us(uint32_t us) { this->store_.min_interval_us = us; }
  void set_zc_timeout_us(uint32_t us) { this->store_.timeout_us = us; }

  void set_zc_frequency_sensor(sensor::Sensor *s) { this->zc_frequency_sensor_ = s; }
  void set_passed_halfwaves_sensor(sensor::Sensor *s) { this->passed_halfwaves_sensor_ = s; }
  void set_actual_share_sensor(sensor::Sensor *s) { this->actual_share_sensor_ = s; }
  void set_zc_present_sensor(binary_sensor::BinarySensor *s) { this->zc_present_sensor_ = s; }

  /// Leistung in Prozent (0..100), wird auf ganze Prozent gerundet.
  void set_level(float percent);
  float get_level() const { return this->store_.value; }
  bool is_failsafe() const { return this->store_.failsafe; }

  void setup() override;
  void loop() override;
  void update() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::HARDWARE; }

 protected:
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
};

}  // namespace psm_pump
}  // namespace esphome
