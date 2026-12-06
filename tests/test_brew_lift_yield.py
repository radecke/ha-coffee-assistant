"""Yield of a brew cut at a lift (1.2.0a5): the latest calm level counts, and
a jump upward after the stop is a lift like a drop.

The replay feeds a real recorder stream (a cup swap after an espresso shot:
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
    _calm_end,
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


def test_replay_cup_swap_yield_is_the_calm_level() -> None:
    rows = json.loads(FIXTURE.read_text())
    feeder = replay(rows)
    assert len(feeder.results) == 1, feeder.results
    assert feeder.results[0].yield_g == 46.6
    assert feeder.results[0].profile[-1][1] == 46.6


def test_jump_in_tail_ends_the_brew_at_the_calm_level() -> None:
    """(a) After the timer stop, +400 g ends the tail; the yield is the level
    before the jump."""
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


def test_lift_without_a_calm_section_takes_the_last_sample() -> None:
    """(d) No section of 1 s within 0.5 g after the first drop: the yield is
    the last sample before the cut, as before."""
    out: list[tuple[float, float]] = [(T0 + 0.5, 0.0)]
    weight = 0.0
    for i in range(1, 41):  # still rising 1 g per 0.5 s up to the stop
        weight = float(i)
        out.append((T0 + 0.5 + i * 0.5, weight))
    out.append((T0 + 22.0, -300.0))
    feeder = replay(_rows(out, timer_to=T0 + 20.5))
    assert len(feeder.results) == 1, feeder.results
    assert feeder.results[0].yield_g == 40.0


def test_lift_while_drips_still_fall_stays_within_half_a_gram() -> None:
    """(e) A calm tail, then slow drips (0.1 g per sample), then the lift:
    the yield is within 0.5 g of the last sample before the lift."""
    samples = _shot(20.0, 36.0)
    t, w = T0 + 21.0, 36.0
    for _ in range(12):
        w = round(w + 0.1, 1)
        samples.append((round(t, 3), w))
        t += 0.5
    last = w
    samples.append((t + 0.5, -250.0))
    feeder = replay(_rows(samples, timer_to=T0 + 21.0))
    assert len(feeder.results) == 1, feeder.results
    assert abs(feeder.results[0].yield_g - last) <= 0.5


def test_calm_end_ignores_the_plateau_before_the_first_drop() -> None:
    """Only sections after the first drop count: 0 g held for 10 s is no
    yield; with no later calm section the answer is None."""
    points = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (10.5, 3.0, 0.0), (11.0, 6.0, 0.0)]
    assert _calm_end(points, 11.5) is None
    points += [(11.5, 6.2, 0.0)]
    assert _calm_end(points, 13.0) == 4


def test_calm_end_holds_the_last_sample_until_the_cut() -> None:
    """The weight is not reported while it does not change: the last sample
    stands until the cut."""
    points = [(0.0, 0.0, 0.0), (0.4, 5.0, 0.0), (0.8, 20.0, 0.0), (1.2, 40.0, 0.0)]
    assert _calm_end(points, 1.5) is None
    assert _calm_end(points, 2.2) == 3
