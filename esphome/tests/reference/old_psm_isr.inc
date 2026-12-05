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

