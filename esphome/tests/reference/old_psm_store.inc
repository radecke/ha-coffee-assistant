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
