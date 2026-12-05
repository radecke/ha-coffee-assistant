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
