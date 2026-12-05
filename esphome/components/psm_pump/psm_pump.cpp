#include "psm_pump.h"
#include "esphome/core/log.h"

#include <cmath>

namespace esphome {
namespace psm_pump {

static const char *const TAG = "psm_pump";
static const uint64_t WATCHDOG_PERIOD_US = 5000;

void IRAM_ATTR PSMStore::gpio_intr(PSMStore *store) {
  const int64_t now = esp_timer_get_time();
  // Entprellung wie banoz/PSM.Library interruptMinTimeDiff (GaggiMate: 4 ms)
  if (store->min_interval_us > 0 && (now - store->last_zc_us) < (int64_t) store->min_interval_us)
    return;

  portENTER_CRITICAL_ISR(&store->mux);
  store->last_zc_us = now;
  store->zc_count++;

  // Teiler wie PSM.Library: nur jeder divider-te Nulldurchgang entscheidet.
  if (++store->div_cnt >= store->divider) {
    store->div_cnt = 0;

    // Akkumulator wie banoz/PSM calculateSkip()
    bool pass;
    store->acc += store->value;
    if (store->acc >= PSM_RANGE) {
      store->acc -= PSM_RANGE;
      pass = true;
    } else {
      pass = false;
    }
    if (store->acc > PSM_RANGE) {
      store->acc = 0;
      pass = true;
    }

    store->decision_count++;
    if (pass)
      store->pass_count++;
    // Pegel wird bis zur naechsten Entscheidung gehalten (updateControl()).
    store->out.digital_write(pass);
    store->failsafe = false;
  }
  portEXIT_CRITICAL_ISR(&store->mux);
}

void PSMStore::timer_cb(void *arg) {
  auto *store = static_cast<PSMStore *>(arg);
  const int64_t now = esp_timer_get_time();
  portENTER_CRITICAL(&store->mux);
  if (!store->failsafe && (now - store->last_zc_us) > (int64_t) store->timeout_us) {
    // Backstop: keine Nulldurchgaenge mehr -> Ausgang dauerhaft HIGH (100 %).
    store->out.digital_write(true);
    store->failsafe = true;
  }
  portEXIT_CRITICAL(&store->mux);
}

void PSMPump::set_level(float percent) {
  if (std::isnan(percent))
    percent = PSM_RANGE;
  if (percent < 0)
    percent = 0;
  if (percent > PSM_RANGE)
    percent = PSM_RANGE;
  const uint32_t v = (uint32_t) lroundf(percent);
  if (v != this->store_.value)
    ESP_LOGD(TAG, "Leistung: %u %%", (unsigned) v);
  this->store_.value = v;
}

void PSMPump::setup() {
  // Startzustand: kein Nulldurchgang bekannt -> Failsafe, Ausgang HIGH.
  this->out_pin_->setup();
  this->out_pin_->digital_write(true);
  this->store_.out = this->out_pin_->to_isr();
  this->store_.failsafe = true;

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
}

void PSMPump::loop() {
  const int8_t present = this->store_.failsafe ? 0 : 1;
  if (present != this->last_present_) {
    if (present) {
      ESP_LOGI(TAG, "Nulldurchgang erkannt – PSM aktiv (Leistung %u %%)", (unsigned) this->store_.value);
    } else {
      ESP_LOGW(TAG, "Kein Nulldurchgang (> %u us) – Failsafe: Ausgang dauerhaft HIGH (100 %%)",
               (unsigned) this->store_.timeout_us);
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
  zc = this->store_.zc_count;
  dec = this->store_.decision_count;
  pass = this->store_.pass_count;
  failsafe = this->store_.failsafe;
  this->store_.zc_count = 0;
  this->store_.decision_count = 0;
  this->store_.pass_count = 0;
  portEXIT_CRITICAL(&this->store_.mux);

  const uint32_t now = millis();
  const float dt = (now - this->last_update_ms_) / 1000.0f;
  this->last_update_ms_ = now;
  if (dt <= 0)
    return;

  const float freq = zc / dt;
  // Pro durchgelassener Entscheidung bleibt der Ausgang divider Halbwellen HIGH.
  const float halfwaves = (float) pass * this->store_.divider / dt;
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
                (unsigned) this->store_.divider, (unsigned) this->store_.min_interval_us,
                (unsigned) this->store_.timeout_us, (unsigned) this->store_.value);
  LOG_UPDATE_INTERVAL(this);
  LOG_SENSOR("  ", "ZC-Frequenz", this->zc_frequency_sensor_);
  LOG_SENSOR("  ", "Halbwellen/s", this->passed_halfwaves_sensor_);
  LOG_SENSOR("  ", "Anteil", this->actual_share_sensor_);
  LOG_BINARY_SENSOR("  ", "Nulldurchgang", this->zc_present_sensor_);
}

}  // namespace psm_pump
}  // namespace esphome
