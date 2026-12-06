"""Yield of a brew cut at a lift (1.2.0a5): a jump upward after the stop is a
lift like a drop (more than 50 g above the running maximum); while the timer
runs it is not.

The replays feed a real recorder stream (a cup swap after an espresso shot:
the weight went 46.6 g -> 499.6 g -> -340.5 g, the stored yield was 469.6 g)
through the real detector, the way the integration feeds it: one frame per
weight state write with the scale's count, one status per device state."""

from __future__ import annotations

import json
from pathlib import Path

from custom_components.coffee_assistant.brew import (
    BREWING,
    TAIL,
    BrewResult,
    BrewTracker,
)

FIXTURE = Path(__file__).parent / "fixtures" / "recorder_lift_jump_2026-12-06.json"
T0 = 1_700_000_000.0


class Feeder:
    """Feeds a BrewTracker; ticks every 0.25 s between events (coordinator)."""

    def __init__(self) -> None:
        self.tracker = BrewTracker()
        self.t = T0
        self.results: list[BrewResult] = []

    def _take(self, result: BrewResult | None) -> None:
        if result is not None:
            self.results.append(result)

    def advance(self, t: float) -> None:
        while t - self.t > 0.25:
            self.t += 0.25
            self._take(self.tracker.tick(self.t))
        self.t = t

    def sample(self, t: float, weight: float, timer: int | None, flow: float = 0.0):
        self.advance(t)
        self._take(self.tracker.feed_sample(t, weight, flow, timer))
        self._take(self.tracker.tick(t))

    def status(self, t: float, running: bool, reset: bool = False) -> None:
        self.advance(t)
        self._take(self.tracker.feed_timer_state(t, running, reset=reset))


FRAME_SPAN = 0.05  # s: a weight and a count this close came in one frame


def replay(rows: list[dict]) -> Feeder:
    """Recorder rows (any scale; entities told apart by their suffix). The
    recorder keeps one row per entity, a scale frame carries weight and count:
    a weight and a count within FRAME_SPAN are one frame, a row alone is a
    frame with the other value as it was."""
    feeder = Feeder()
    timer, flow, weight = 0, 0.0, None
    rows = sorted(rows, key=lambda r: r["ts"])
    used: set[int] = set()

    def kind(row: dict) -> str:
        return row["entity_id"].rsplit("_", 1)[-1]  # weight, timer, rate, state

    for i, row in enumerate(rows):
        if i in used:
            continue
        t, state = row["ts"], row["state"]
        if kind(row) not in ("weight", "timer", "rate", "state"):
            continue  # switches, last yield: not the scale
        if kind(row) == "rate":
            flow = float(state)
        elif kind(row) == "state":
            feeder.status(t, state == "timing", reset=state == "idle")
        else:
            frame = [row]
            for k in range(i + 1, len(rows)):
                if rows[k]["ts"] - t > FRAME_SPAN:
                    break
                if k not in used and {kind(rows[k]), kind(row)} == {"weight", "timer"}:
                    used.add(k)
                    frame.append(rows[k])
                    t = rows[k]["ts"]
                    break
            for r in frame:
                if kind(r) == "timer":
                    timer = int(float(r["state"]))
                else:
                    weight = float(r["state"])
            if weight is not None:
                feeder.sample(t, weight, timer, flow)
    feeder.advance(feeder.t + 40)  # the tail and the end of the grace
    return feeder


def _rows(samples: list[tuple[float, float]], timer_to: float, scale: str = "scale"):
    """Synthetic recorder rows: weight changes at the given times, the timer
    counting 1 s steps from the first sample until ``timer_to``."""
    rows = [
        {"ts": T0, "entity_id": f"sensor.{scale}_device_state", "state": "timing"}
    ]
    for second in range(1, int(timer_to - T0) + 1):
        rows.append(
            {"ts": T0 + second, "entity_id": f"sensor.{scale}_timer", "state": str(second)}
        )
    for t, w in samples:
        rows.append({"ts": t, "entity_id": f"sensor.{scale}_weight", "state": str(w)})
    rows.append(
        {"ts": timer_to + 0.1, "entity_id": f"sensor.{scale}_device_state", "state": "timer_pause"}
    )
    return rows


def _shot(rise_end: float = 20.0, level: float = 36.0) -> list[tuple[float, float]]:
    """A shot: weight from 0 g, rising to ``level`` at ``rise_end`` s."""
    out: list[tuple[float, float]] = [(T0 + 0.5, 0.0)]
    t = T0 + 1.0
    while t < T0 + rise_end:
        out.append((round(t, 3), round(level * (t - T0) / rise_end, 1)))
        t += 0.5
    out.append((T0 + rise_end, level))
    return out


def _recorded_rows() -> list[dict]:
    """The fixture rows without the lone 51.7 g sample at 10:13:11.0: it is a
    +5 g blip that falls back (a drop of more than 5 g, a lift by the old
    rule too), not the cup swap this test is about. The file stays as
    recorded."""
    return [r for r in json.loads(FIXTURE.read_text()) if r["local"] != "10:13:11.025"]


def _stop_ts(rows: list[dict]) -> float:
    """Stop of the scale timer / the Brew switch: 10:13:09.6, so the capture
    tail (3 s) reaches the jump at 10:13:12.56, and the stop lies before it."""
    return next(r["ts"] for r in rows if r["local"] == "10:13:09.513") + 0.1


def _rows_stopped_before_jump() -> list[dict]:
    """The repro with the scale timer stopping at 10:13:09.6: the timer rows
    after count 33 and the later device states are dropped, a pause status is
    added."""
    rows = _recorded_rows()
    stop = _stop_ts(rows)
    kept = [
        r
        for r in rows
        if not (
            r["ts"] > stop
            and (r["entity_id"].endswith("_timer") or r["entity_id"].endswith("_state"))
        )
    ]
    kept.append(
        {"ts": stop, "entity_id": "sensor.kuche_kaffeewaage_device_state", "state": "timer_pause"}
    )
    return kept


def test_replay_repro_timer_stopped_before_the_jump() -> None:
    """The cup swap after the stop of the scale timer: 46.6 g, not the jump
    value (base: 286.5)."""
    feeder = replay(_rows_stopped_before_jump())
    assert len(feeder.results) == 1, feeder.results
    assert feeder.results[0].yield_g == 46.6
    assert feeder.results[0].profile[-1][1] == 46.6


def test_replay_repro_brew_switch_stopped_before_the_jump() -> None:
    """The real brew was a Brew switch brew: start_manual at the switch-on
    row, the scale timer ignored, stop_now before the jump (base: 286.5)."""
    rows = sorted(_recorded_rows(), key=lambda r: r["ts"])
    on = next(
        r["ts"]
        for r in rows
        if r["entity_id"].endswith("_brew") and r["state"] == "on"
    )
    stop = _stop_ts(rows)
    feeder = Feeder()
    feeder.t = on
    started = False
    stopped = False
    for r in rows:
        if not r["entity_id"].endswith("_weight"):
            continue
        t = r["ts"]
        if t >= on and not started:
            feeder.advance(on)
            feeder._take(feeder.tracker.start_manual(on))
            started = True
        if started and not stopped and t > stop:
            feeder.advance(stop)
            feeder._take(feeder.tracker.stop_now(stop))
            stopped = True
        feeder.sample(t, float(r["state"]), None)
    feeder.advance(feeder.t + 40)
    assert len(feeder.results) == 1, feeder.results
    assert feeder.results[0].yield_g == 46.6


def _finished_brew_then(idle: list[tuple[int, float]], resume_weights) -> Feeder:
    """A brew (2 g per sample to 40 g), timer paused, tail over; ``idle``
    changes (offset s, weight; the weight then stays) come with the timer
    frozen at 20; then the timer
    counts on (21...) with ``resume_weights`` and pauses again."""
    feeder = Feeder()
    feeder.status(T0, True)
    weight = 0.0
    for i in range(1, 21):
        weight += 2.0
        feeder.sample(T0 + i, weight, i)
    feeder.status(T0 + 20.5, False)
    # The scale keeps sending (timer frozen at 20): the stop stays observed.
    held = dict(idle)
    for dt in range(21, 40):
        weight = held.get(dt, weight)
        feeder.sample(T0 + dt, weight, 20)
    t = T0 + 40
    feeder.status(t, True)
    for k, w in enumerate(resume_weights):
        feeder.sample(t + 1 + k, w, 21 + k)
    feeder.status(t + 1 + len(resume_weights), False)
    feeder.advance(t + 30)
    return feeder


def test_interrupted_idle_jump_ends_the_continuation() -> None:
    """A sample more than 50 g above the maximum while idle (the cup was
    swapped): a count on afterwards is a new brew, not a continuation (base:
    continued)."""
    feeder = _finished_brew_then([(30, 100.0)], [100.0 + i for i in range(1, 6)])
    assert [r.updated for r in feeder.results] == [False, False], feeder.results


def test_interrupted_idle_slow_pours_continue_the_brew() -> None:
    """The F2 case: after the pause pours of 16 g per sample (5 and 8 pours,
    80 g and 128 g) go on, then the timer counts on: the brew is continued.
    The running maximum includes the idle samples."""
    for pours in (5, 8):
        idle = [(30 + k, 40.0 + 16.0 * (k + 1)) for k in range(pours)]
        top = 40.0 + 16.0 * pours
        feeder = _finished_brew_then(idle, [top + i for i in range(1, 6)])
        assert [r.updated for r in feeder.results] == [False, True], (pours, feeder.results)


def _gap_brew(after_w: float) -> Feeder:
    """A brew to 40 g, BLE silence of 10 s (the timer stopped in it), back
    with a frozen timer and another weight."""
    feeder = Feeder()
    feeder.status(T0, True)
    weight = 0.0
    for i in range(1, 21):
        weight += 2.0
        feeder.sample(T0 + i, weight, i)
    t = T0 + 30
    for k in range(8):
        feeder.sample(t + 0.5 * k, after_w, 24)
    feeder.advance(t + 60)
    return feeder


def test_gap_jump_is_a_lift_and_a_rise_below_it_is_not() -> None:
    """After a gap with a frozen timer, 40 -> 100 g is a lift (yield 40, base:
    100); 40 -> 80 g is no lift (80 on both)."""
    jump = _gap_brew(100.0)
    assert len(jump.results) == 1 and jump.results[0].yield_g == 40.0, jump.results
    rise = _gap_brew(80.0)
    assert len(rise.results) == 1 and rise.results[0].yield_g == 80.0, rise.results

def test_jump_in_tail_ends_the_brew_at_the_level_before_it() -> None:
    """(a) After the timer stop, +400 g ends the tail; the yield is the last
    sample before the jump."""
    samples = _shot(20.0, 36.0) + [(T0 + 21.0, 36.1), (T0 + 22.0, 36.1)]
    samples += [(T0 + 22.5, 436.0), (T0 + 23.0, 436.0)]
    feeder = replay(_rows(samples, timer_to=T0 + 21.0))
    assert len(feeder.results) == 1, feeder.results
    assert feeder.results[0].yield_g == 36.1


def test_jump_while_the_timer_runs_does_not_end_the_brew() -> None:
    """Product decision: only after the stop. The jump is part of the brew."""
    feeder = Feeder()
    feeder.status(T0, True)
    for i in range(1, 8):
        feeder.sample(T0 + i, 10.0 * i, i)
    feeder.sample(T0 + 8, 300.0, 8)
    assert feeder.tracker.state == BREWING
    assert not feeder.results


def test_second_scale_other_values_and_names() -> None:
    """(f) Another device: other entity names, a slow 0.1 g resolution scale
    at 1 sample per second, a shot of 18 g, a cup swap to 250 g."""
    samples = [(T0 + 0.5, 0.0)] + [
        (T0 + s, round(0.9 * s, 1)) for s in range(1, 21)
    ]  # 18.0 g at 20 s
    samples += [(T0 + 21.5, 18.2), (T0 + 22.5, 250.0), (T0 + 23.5, 252.0)]
    feeder = replay(_rows(samples, timer_to=T0 + 21.0, scale="acaia_pearl"))
    assert len(feeder.results) == 1, feeder.results
    assert feeder.results[0].yield_g == 18.2


def test_pour_over_pours_after_a_pause_continue_the_brew() -> None:
    """(b) A pause, then pours of 16 g per sample (the largest seen): no
    lift, the brew goes on after the pause."""
    feeder = Feeder()
    feeder.status(T0, True)
    weight = 0.0
    for i in range(1, 11):  # first pour
        weight += 10.0
        feeder.sample(T0 + i, weight, i)
    feeder.status(T0 + 10.5, False)  # timer paused
    assert feeder.tracker.state == TAIL
    feeder.sample(T0 + 11.0, weight, 10)
    feeder.status(T0 + 11.5, True)
    t = T0 + 12.0
    for i in range(11, 31):  # second pour, 16 g per sample
        weight += 16.0
        feeder.sample(t, weight, i)
        t += 0.5
        assert not feeder.results
    assert feeder.tracker.state == BREWING
    assert weight > 400.0


def test_single_dropout_during_brewing_does_not_change_the_yield() -> None:
    """(c) One sample far below (the dropouts seen: -9, -12, -349 g) with an
    immediate recovery while the timer runs: the yield is as without it."""
    clean = _shot(20.0, 36.0) + [(T0 + 22.0, 36.0)]
    base = replay(_rows(clean, timer_to=T0 + 21.0))
    glitched = list(clean)
    glitched.insert(10, (glitched[10][0] - 0.1, -348.9))
    glitched.insert(20, (glitched[20][0] - 0.1, 9.0))
    glitchy = replay(_rows(glitched, timer_to=T0 + 21.0))
    assert len(base.results) == len(glitchy.results) == 1
    assert glitchy.results[0].yield_g == base.results[0].yield_g == 36.0


def _paused_restored(pours: int, per: float = 16.0) -> tuple[Feeder, float, float]:
    """Brew to 100 g, timer paused, tail over, ``pours`` paused pours, then
    export -> new tracker -> restore; one frame at the stop value follows."""
    f = Feeder()
    f.status(T0, True)
    w = 0.0
    for i in range(1, 11):
        w += 10.0
        f.sample(T0 + i, w, i)
    f.status(T0 + 10.5, False)
    f.sample(T0 + 11, w, 10)
    f.advance(T0 + 16)
    t = T0 + 16
    for _ in range(pours):
        w += per
        f.sample(t, w, 10)
        t += 0.5
    data = f.tracker.export_active(t)
    assert data is not None and data["state"] == "idle"
    new = BrewTracker()
    assert new.restore_active(data)
    f.tracker = new
    f.sample(t, w, 10)  # first frame after the reload, timer at its stop value
    return f, w, t + 0.5


def test_restore_in_a_pause_keeps_the_continuation_after_paused_pours() -> None:
    """The weight poured during the pause before a restart is no jump: the
    timer counting on continues the brew (updated), like without a restart."""
    for pours in (5, 8):
        f, w, t = _paused_restored(pours)
        f.status(t, True)
        timer = 10
        for i in range(20):
            if i % 2 == 0:
                timer += 1
            w += 16.0
            f.sample(t, w, timer)
            t += 0.5
        f.status(t, False)
        f.sample(t + 0.2, w, timer)
        f.advance(t + 40)
        # The first result is the brew itself (at its tail end), the second
        # its continuation: same start, longer, updated.
        assert len(f.results) == 2, (pours, f.results)
        assert f.results[0].updated is False, pours
        assert f.results[1].updated is True, (pours, f.results)
        assert f.results[1].start == f.results[0].start, pours
        assert f.results[1].duration > 25.0, (pours, f.results[1].duration)


def test_genuine_jump_after_a_restore_still_ends_the_continuation() -> None:
    """Only the first idle sample after the restore seeds the running
    maximum; a later jump over 50 g above it is a lift and ends it."""
    f, w, t = _paused_restored(5)
    f.sample(t, w + 120.0, 10)  # cup swapped for a full one
    f.status(t + 0.5, True)
    timer = 10
    t += 1.0
    for i in range(6):
        timer += 1 if i % 2 == 0 else 0
        f.sample(t, w + 120.0, timer)
        t += 0.5
    f.status(t, False)
    f.advance(t + 40)
    assert all(not r.updated for r in f.results), f.results
