"""A simulated scale for the station tests: drives the fake provider like a
DiFluid-like scale would (frames at 10 Hz, quantized to 0.1 g and 0.1 g/s as
the DiFluid protocol delivers them, timer states mapped like DiFluid's
provider maps device states)."""

from __future__ import annotations

from collections.abc import Callable
from enum import IntEnum

from fakes import FakeProvider

# Provider commands as the tests compare them (``provider.written``).
CMD_TIMER_STOP = "stop_timer"
CMD_GET_STATUS = "get_status"


class DeviceState(IntEnum):
    """Device states of the simulated scale (DiFluid's status values)."""

    POWER_DOWN = 0
    LOW_BATTERY_SHUTDOWN = 3
    IDLE = 5
    TIMING = 10
    TIMER_PAUSE = 11
    AUTO_STOP_TIMING_TRIGGER = 14
    TIMER_READY = 15


# State -> timer running (states not listed say nothing about the timer).
_RUNNING = {DeviceState.TIMING}
_STOPPED = {
    DeviceState.POWER_DOWN,
    DeviceState.LOW_BATTERY_SHUTDOWN,
    DeviceState.IDLE,
    DeviceState.TIMER_PAUSE,
    DeviceState.AUTO_STOP_TIMING_TRIGGER,
    DeviceState.TIMER_READY,
}
_RESET = {DeviceState.IDLE, DeviceState.TIMER_READY}


def quantize(value: float) -> float:
    """The scale reports weight and flow in steps of 0.1."""
    return int(round(value * 10)) / 10


class Scale:
    """Drives the station like the real scale (10 Hz frames)."""

    def __init__(self, station, clock) -> None:
        self.station = station
        self.clock = clock
        self.timer_start: float | None = None
        self.frozen: int | None = None
        self.next_tick = clock.t
        self.shot_start = clock.t
        self.calls: list = []
        self.calls_at_cut = 0
        self.written_at_cut: list[str] = []
        self.client: FakeProvider = station.source.provider
        self.connect()

    @property
    def hub(self):
        return self.client.hub

    def connect(self) -> None:
        self.client = self.station.source.provider
        self.client.written.clear()
        self.client.on_status = None
        self.hub.emit_connection(True)

    def disconnect(self) -> None:
        self.hub.emit_connection(False)

    def timer(self) -> int:
        if self.frozen is not None:
            return self.frozen
        if self.timer_start is None:
            return 0
        return int(self.clock.t - self.timer_start)

    def emit(self, weight: float | None, flow: float, timer: int) -> None:
        """One frame (``weight`` None: not convertible to grams)."""
        self.hub.emit_sample(
            None if weight is None else quantize(weight),
            quantize(flow),
            int(timer),
            self.clock.monotonic(),
            self.clock.time(),
        )

    def run(
        self,
        seconds: float,
        weight: Callable[[float], float] | float,
        flow: Callable[[float], float] | float = 0.0,
        tick: bool = True,
    ) -> None:
        start = self.clock.t
        for i in range(round(seconds * 10)):
            r = self.clock.t - start
            w = weight(r) if callable(weight) else weight
            f = flow(r) if callable(flow) else flow
            self.emit(w, f, self.timer())
            self.clock.t = round(self.clock.t + 0.1, 3)
            if tick:
                self._tick()

    def _tick(self) -> None:
        """The station's 0.25 s brew tick (async_track_time_interval)."""
        while self.clock.t >= self.next_tick:
            self.next_tick = round(self.next_tick + 0.25, 3)
            if self.station._cancel_brew_tick:  # noqa: SLF001
                self.station._async_brew_tick(None)  # noqa: SLF001

    def gap(self, seconds: float) -> None:
        """Link down: no frames, the tick still runs."""
        for _ in range(round(seconds / 0.25)):
            self.clock.t = round(self.clock.t + 0.25, 3)
            self._tick()

    def status(self, state: int) -> None:
        state = DeviceState(state)
        if state in _RUNNING:
            self.hub.emit_timer_state(True, False)
        elif state in _STOPPED:
            self.hub.emit_timer_state(False, state in _RESET)

    def weigh_dose(self, dose: float = 18.0) -> None:
        self.run(2, 0.0)
        self.run(5, dose)
        self.run(2, -150.0)
        self.run(2, 0.0)
        self.run(2, 118.0)
        self.run(2, 0.0)

    def shot(self, cut: float = 36.0) -> None:
        self.status(DeviceState.TIMING)
        self.timer_start = self.clock.t
        self.frozen = None
        self.run(
            26,
            lambda r: min(cut, max(0.0, round((r - 5) * 1.8, 1))),
            lambda r: 1.8 if 5 < r < 25 else 0.0,
        )
        self.frozen = self.timer()
        self.run(5, cut + 0.4)
        self.status(DeviceState.TIMER_PAUSE)
        self.timer_start = None
        self.frozen = None
        self.run(1, cut + 0.4)
