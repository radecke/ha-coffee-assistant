// C interface to the pump controller of components/psm_pump/pump_logic.h: the simulation
// (fluss_anschub_sim.py) runs the device path through the firmware's own code. Built by the
// simulation itself; HAS_DRIVE is defined when the header has the drive (1.7.0).
#include "../../esphome/components/psm_pump/pump_logic.h"

using namespace esphome::psm_pump;

namespace {
struct Device {
  ControlParams prm;
  PumpController ctrl;
  float filtered{0.0f};
  bool has{false};
};
}  // namespace

extern "C" {
void *dev_new(float max_pressure) {
  Device *d = new Device();
  d->prm.max_pressure = max_pressure;
  d->ctrl.configure(d->prm, true);
  d->ctrl.set_api_connected(true);
  return d;
}
void dev_free(void *p) { delete static_cast<Device *>(p); }
void dev_wanted(void *p, float v) { static_cast<Device *>(p)->ctrl.set_wanted_power(v); }
void dev_cap(void *p, float v) { static_cast<Device *>(p)->ctrl.set_cap(v); }
void dev_target(void *p, float v) { static_cast<Device *>(p)->ctrl.set_target(v); }
int dev_mode(void *p, int m) { return static_cast<Device *>(p)->ctrl.request_mode(static_cast<PumpMode>(m)) ? 1 : 0; }
void dev_step_mark(void *p) { static_cast<Device *>(p)->ctrl.arm_step(); }
void dev_target_flow(void *p, float v) { static_cast<Device *>(p)->ctrl.set_target_flow(v); }
void dev_flow_param(void *p, int i, float v) {
  static_cast<Device *>(p)->ctrl.set_flow_param(static_cast<FlowParam>(i), v);
}
#ifdef HAS_DRIVE_WATER
void dev_drive_water(void *p, float v) { static_cast<Device *>(p)->ctrl.set_flow_drive_water(v); }
#endif
#ifdef HAS_DRIVE
void dev_drive(void *p, float v) { static_cast<Device *>(p)->ctrl.set_flow_drive(v); }
void dev_cap_free(void *p, int v) { static_cast<Device *>(p)->ctrl.set_cap_free(v != 0); }
int dev_drive_active(void *p) { return static_cast<Device *>(p)->ctrl.drive().active() ? 1 : 0; }
int dev_drive_reason(void *p) { return static_cast<int>(static_cast<Device *>(p)->ctrl.drive().reason()); }
#endif
float dev_step(void *p, float dt, float raw) {
  Device *d = static_cast<Device *>(p);
  // the low pass of the reading (psm_pump's PressureSensor, filter 0.15 s)
  if (!d->has) {
    d->filtered = raw;
    d->has = true;
  } else {
    d->filtered += (raw - d->filtered) * (1.0f - std::exp(-dt / 0.15f));
  }
  return d->ctrl.step(dt, raw, d->filtered);
}
}
