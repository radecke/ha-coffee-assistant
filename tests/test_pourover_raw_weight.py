"""Pour-over graph = the scale's weight, result = what stood (1.1.0b5, D500,
D520). The curve is the weight minus the level of the start, up to the stop,
never cut. The result and what is measured from the water (end weight of a
pour, start of the next, end of the pouring, "no water") follow ``stand``: the
most water that was held for ``STAND_HOLD`` s (or that a pour in progress had
reached when a drop or the stop ended it). Lifting the dripper, a tare without
more water, a knock, a reload and a resume leave it as it is. Real recorder
sequence of 2026-12-01, the reviewer's scenarios W2-1 to W2-9, DiFluid-like
sources (frames and flow) and basic mode (a source that writes only on a
change)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from test_basic_mode import put  # noqa: E402
from test_pourover_brew import Pour, _events, _setup_station  # noqa: E402
from test_pourover_flow import ONE, Stream  # noqa: E402
from test_pourover_pause_resume import _basic  # noqa: E402

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.coffee_assistant import pourover as pv  # noqa: E402
from custom_components.coffee_assistant.pourover_profiles import (  # noqa: E402
    BUILTIN_PROFILES,
    run_config,
)
from fakes import TIMER  # noqa: E402
from scale_sim import DeviceState, Scale  # noqa: E402

CD = pv.COUNTDOWN_SECONDS
KINDS = ["difluid", "basic"]


class Change(Stream):
    """Basic mode: the source writes only on a change (no frame while the
    weight holds, the clock goes on by ticks)."""

    _last: float | None = None

    def frame(self, flow=0.0):
        value = round(self.w, 1)
        if value != self._last:
            self._last = value
            self.session.feed(self.t, value, None)
        self.t = round(self.t + 0.1, 3)
        if round(self.t * 10) % 3 == 0:
            self.session.tick(self.t)


def _source(kind: str, recipe=ONE) -> Stream:
    if kind == "difluid":
        s = Stream(recipe, flow=True)
        s.session.frames_expected = True
    else:
        s = Change(recipe, flow=False)
        s.session.frames_expected = False
    return s


def _poured(s: Stream, grams: float = 45.0) -> float:
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(grams, 7.5)
    s.hold(5)
    return s.state()["water"]


def _profile(s: Stream) -> list[list[float]]:
    return s.session.profile_points() or []


def _end(s: Stream) -> dict:
    s.session.timer(s.t, False)
    return s.session.take_ended()


def _elapsed(s: Stream) -> float:
    return s.t - s.session._run.t0  # noqa: SLF001


def _press(s: Stream, level: float) -> None:
    """The key press of 2026-12-01: +18.7 / +59.4 / +6.9 g for 0.2 s each."""
    for d in (18.7, 59.4, 6.9):
        s.hold(0.2, level + d)
    s.w = level


# ------------------------------------------------ the recorder, 2026-12-01


@pytest.mark.parametrize("kind", KINDS)
def test_the_recorder_sequence_of_2026_12_01_is_a_dip_that_comes_back(kind) -> None:
    """45.8 g stands, the dripper is lifted (-67.8 g for about 2 s, 7.4 g on
    the way back) and put back (46.4 g, then 45.8-46.0 g): the curve goes
    down and up again, no jump above the 45.8 g, no second pour."""
    s = _source(kind)
    before = _poured(s, 45.8)
    level = s.w
    s.w = level - 113.6  # -67.8 g of water
    s.hold(2.1)
    s.hold(0.3, level - 38.4)  # 7.4 g
    s.hold(0.3, level + 0.6)  # 46.4 g
    s.hold(7.0, level)
    assert s.state()["water"] == pytest.approx(before, abs=0.2)
    points = _profile(s)
    assert max(p[1] for p in points) < before + 1.0
    assert min(p[1] for p in points) == pytest.approx(-67.8, abs=0.3)
    s.session.finish(s.t)
    ended = s.session.take_ended()
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert max(p[1] for p in ended["profile"]) < before + 1.0
    assert ended["pours"][0]["end_weight"] == pytest.approx(before, abs=0.3)
    assert [p["actual_start"] is None for p in ended["pours"]][1:] == [True, True]
    assert "discard" not in ended


@pytest.mark.parametrize("kind", KINDS)
def test_the_second_pour_after_the_recorder_dip_starts_where_it_began(kind) -> None:
    """The trace goes on: pour 2 follows at 31 s; the dip did not move its
    start or the end of pour 1."""
    s = _source(kind)
    _poured(s, 45.8)
    level = s.w
    s.hold(30.5 - _elapsed(s), level - 113.6)
    s.hold(1.2, level)
    s.hold(30.0 + 1.0 - _elapsed(s))
    s.pour(45, 7.5)
    s.hold(5)
    st = s.state()
    assert st["steps"][0]["end_weight"] == pytest.approx(45.8, abs=0.3)
    assert st["steps"][1]["actual_start"] == pytest.approx(_elapsed(s) - 5 - 6.0, abs=0.3)
    assert _end(s)["water"] == pytest.approx(45.8 + 45, abs=0.5)


# ------------------------------------------- W2-1 / W2-2: the dripper off


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("off", [3.0, 12.0, 40.0])
@pytest.mark.parametrize("gap", [0.0, 0.5])
def test_the_dripper_off_then_the_stop_key_with_its_knock_keeps_the_result(kind, off, gap) -> None:
    """W2-1: the result is what stood, however long the dripper was off and
    whatever the key press of the stop does; the curve goes on to the stop."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(off, level - 200)
    _press(s, level - 200)
    s.hold(gap)
    elapsed = _elapsed(s)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert "discard" not in ended
    assert ended["duration"] == pytest.approx(elapsed, abs=0.2)
    assert ended["profile"][-1][0] == pytest.approx(elapsed, abs=0.6)  # never cut
    assert ended["profile"][-1][1] < 0
    assert ended["pours"][0]["end_weight"] == pytest.approx(before, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(("first", "second"), [(12, 12), (12, 3), (3, 3), (3, 12)])
def test_the_dripper_off_then_the_server_off_keeps_the_result(kind, first, second) -> None:
    """W2-2: a second long drop after the first does not change it."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(first, level - 200)
    s.hold(second, level - 500)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert "discard" not in ended
    assert min(p[1] for p in ended["profile"]) < -400


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("shape", [(18.7, 59.4, 6.9), (20.0, 15.0, 0.1), (87.0, 3.0, 0.0), (10.0, 0.0, 0.0)])
@pytest.mark.parametrize("off", [0.0, 3.0])
def test_a_knock_at_the_stop_adds_no_water(kind, shape, off) -> None:
    """W2-8: the stop key pushes the scale (0.2 s up, back) as the timer
    stops; with the dripper on or off, the result is what stood."""
    s = _source(kind)
    before = _poured(s, 100.0)
    if off:
        s.hold(off, s.w - 200)
    base = s.w
    for d in shape:
        s.hold(0.2, base + d)
    s.w = base
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert "discard" not in ended


# ------------------------------------------------------- W2-3: a touch


@pytest.mark.parametrize("kind", KINDS)
def test_a_touch_that_does_not_stand_leaves_the_result_and_the_duration(kind) -> None:
    """W2-3: a gentle press that is let go of within a second (a spoon on
    the dripper), the stop much later: the run lasts to the stop and the
    result is the water that stood."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    for d in (2.0, 4.0, 6.0, 8.0, 8.0, 8.0, 8.0, 8.0):  # 0.8 s up
        s.hold(0.1, level + d)
    s.w = level
    s.hold(30.0)
    elapsed = _elapsed(s)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert ended["duration"] == pytest.approx(elapsed, abs=0.2)
    assert "discard" not in ended


@pytest.mark.parametrize("kind", KINDS)
def test_a_touch_that_is_held_for_a_second_and_a_half_stands(kind) -> None:
    """W2-3, the other side (D520): a weight that is held counts as
    standing whatever put it there; the run still lasts to the stop."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(1.5, level + 8.0)
    s.w = level
    s.hold(30.0)
    elapsed = _elapsed(s)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before + 8.0, abs=0.2)
    assert ended["duration"] == pytest.approx(elapsed, abs=0.2)


# ----------------------------------------------- W2-4 / W2-7: resume, reload


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("off", [3.0, 12.0])
def test_a_resume_after_a_stop_with_the_dripper_off_keeps_the_result(kind, off) -> None:
    """W2-4: stopped with the dripper off, the timer counts on, stopped again:
    still the water that stood; nothing discarded, the same run."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(off, level - 200)
    first = _end(s)
    assert first["water"] == pytest.approx(before, abs=0.2)
    s.hold(1.0)
    s.session.timer(s.t, True)
    s.hold(2.0)
    second = _end(s)
    assert second["water"] == pytest.approx(before, abs=0.2)
    assert second["updated"] is True and "discard" not in second
    assert min(p[1] for p in second["profile"]) < -90


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("off", [3.0, 12.0])
def test_a_reload_with_the_dripper_off_keeps_the_result(kind, off) -> None:
    """W2-7: the run is handed to the next instance while the dripper is off."""
    import copy
    import json

    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(off, level - 200)
    data = json.loads(json.dumps(s.session.export(s.t)))
    assert data["stand"] == pytest.approx(before, abs=0.2)
    other = pv.PourSession()
    other.frames_expected = s.session.frames_expected
    other.configure(copy.deepcopy(s.session.config))
    assert other.restore(data, s.t + 2.0)
    other.connection(s.t + 2.0, True)
    other.feed(s.t + 2.1, level - 200, 0.0)
    other.feed(s.t + 2.2, level - 200, 0.0)
    other._timer_on = True  # noqa: SLF001
    other.timer(s.t + 2.3, False)
    ended = other.take_ended()
    assert ended is not None and "discard" not in ended
    assert ended["water"] == pytest.approx(before, abs=0.2)


def test_an_old_export_gives_the_stand_from_its_peak_or_its_water() -> None:
    s = _source("basic")
    before = _poured(s, 100.0)
    exported = s.session.export(s.t)
    assert "peak" not in exported and exported["stand"] == pytest.approx(before, abs=0.2)

    def restored(**changes):
        data = dict(exported)
        data.pop("stand")
        data.update(changes)
        other = pv.PourSession()
        other.frames_expected = False
        assert other.restore(data, s.t + 1)
        return other._run.stand  # noqa: SLF001

    assert restored(peak=77.0) == pytest.approx(77.0)  # a 1.1.0b5 pre-release
    assert restored() == pytest.approx(before, abs=0.2)  # only the water
    assert restored(water=-12.0) == 0.0  # never below the start


# ---------------------------------------------- W2-5: pour changes, W2-6


def _to_second_pour_wait(s: Stream) -> float:
    """45 g in the first pour, 20 s of rest; returns the water."""
    before = _poured(s, 45.0)
    s.hold(30.0 - 5.0 - 18.0 - 1.0 - 2.0)  # a little before the change
    return before


@pytest.mark.parametrize("kind", KINDS)
def test_end_weight_over_the_pour_changes_with_the_dripper_off(kind) -> None:
    """W2-5: the dripper is off while the pours change: the end weights and
    the starts that wait are those of the water that stood."""
    s = _source(kind)
    before = _poured(s, 45.0)
    level = s.w
    s.hold(12.0, level - 200)
    s.hold(75.0 - _elapsed(s), level - 200)  # over both changes (30 s, 60 s)
    st = s.state()
    assert st["pour"] == 3
    assert [x["end_weight"] for x in st["steps"][:2]] == [pytest.approx(before, abs=0.2)] * 2
    assert [x["actual_start"] for x in st["steps"][1:]] == [None, None]
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert ended["pours"][2]["end_weight"] == pytest.approx(before, abs=0.2)
    assert "discard" not in ended


SHOCKS = {
    "decay": [10, 6, 3],
    "decay2": [20, 16, 12, 8, 4],
    "fixture": [18.7, 18.7, 59.4, 59.4, 6.9, 6.9],
    "one frame": [40],
}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("name", list(SHOCKS))
def test_a_shock_that_does_not_stand_starts_no_pour_and_moves_no_end(kind, name) -> None:
    """W2-6: a knock that dies away in small steps while pour 2 waits (and
    just before the change) does not set ``actual_start``, nor the end weight."""
    for at in (33.0, 29.8):
        s = _source(kind)
        before = _poured(s, 45.0)
        level = s.w
        s.hold(at - _elapsed(s))
        for d in SHOCKS[name]:
            s.hold(0.1, level + d)
        s.w = level
        s.hold(3.0)
        st = s.state()
        assert st["steps"][1]["actual_start"] is None, (name, at)
        s.hold(60.5 - _elapsed(s))
        st = s.state()
        assert st["steps"][0]["end_weight"] == pytest.approx(before, abs=0.2)
        assert st["steps"][1]["end_weight"] == pytest.approx(before, abs=0.2)
        assert _end(s)["water"] == pytest.approx(before, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_real_pour_starts_where_the_rise_began(kind) -> None:
    s = _source(kind)
    _poured(s, 45.0)
    s.hold(30.0 - _elapsed(s))
    s.pour(45, 7.5)
    s.hold(3.0)
    st = s.state()
    assert st["steps"][1]["actual_start"] == pytest.approx(30.0, abs=0.2)
    assert st["steps"][0]["end_weight"] == pytest.approx(45.0, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_rise_that_stands_starts_the_pour_at_its_beginning(kind) -> None:
    """A weight that is held for a second is a new stand, a start, however it
    came: the start is where the rise began (like D58)."""
    s = _source(kind)
    _poured(s, 45.0)
    level = s.w
    s.hold(35.0 - _elapsed(s))
    s.hold(2.0, level + 6.0)
    st = s.state()
    assert st["steps"][1]["actual_start"] == pytest.approx(35.0, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_pour_in_big_steps_ending_with_a_lift_keeps_all_its_water(kind) -> None:
    """W2-9: 8 g steps every 0.4 s up to 56 g, the dripper lifted 0.9 s after
    the last step (no second of rest to stand): 56 g."""
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    base = s.w
    for d in (8, 16, 24, 32, 40, 48, 56):
        s.hold(0.4, base + d)
    s.hold(0.5)
    s.hold(3.0, base - 200)
    ended = _end(s)
    assert ended["water"] == pytest.approx(56.0, abs=0.2)
    assert "discard" not in ended
    assert ended["pours"][0]["actual_start"] is not None


@pytest.mark.parametrize("kind", KINDS)
def test_a_pour_that_ends_with_the_stop_keeps_its_last_water(kind) -> None:
    """The pour goes on until the stop (no rest to stand): its last weight
    counts, a pour that is only 0.5 s old does not (nothing says it is no knock)."""
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(100, 7.5)
    assert _end(s)["water"] == pytest.approx(100.0, abs=1.0)
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(100, 7.5)
    s.hold(0.4, s.w - 40.0)  # a drop ends the pour: what it had reached counts
    assert _end(s)["water"] == pytest.approx(100.0, abs=1.0)
    s = _source(kind)
    before = _poured(s, 100.0)
    s.pour(4, 8.0)  # half a second of pouring, then the stop
    assert _end(s)["water"] == pytest.approx(before, abs=0.2)


# ------------------------------------------------------------ tares


@pytest.mark.parametrize("kind", KINDS)
def test_a_tare_without_more_water_leaves_the_result(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    s.hold(20.0, 0.0)
    assert s.state()["water"] == pytest.approx(-15.0, abs=0.2)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert min(p[1] for p in ended["profile"]) == pytest.approx(-15.0, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_tare_in_the_middle_of_the_pour_with_more_water_is_the_water_before_it(kind) -> None:
    """The price of D520: the curve falls at the tare and goes on from there;
    the result is the weight before it as long as nothing stands above it."""
    s = _source(kind)
    before = _poured(s, 100.0)
    s.hold(1.0, 0.0)
    s.pour(30, 7.5)
    s.hold(3.0)
    assert s.state()["water"] == pytest.approx(30.0 - 15.0, abs=0.5)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    assert min(p[1] for p in ended["profile"]) == pytest.approx(-15.0, abs=0.5)
    # ... and a pour that goes on above it counts again.
    s = _source(kind)
    before = _poured(s, 100.0)
    s.hold(1.0, 0.0)
    s.pour(150, 7.5)
    s.hold(3.0)
    assert _end(s)["water"] == pytest.approx(150.0 - 15.0, abs=0.5)


# -------------------------------------------- after the stop, backstops


@pytest.mark.parametrize("kind", KINDS)
def test_a_lift_after_the_stop_does_not_change_the_result(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.2)
    s.hold(3.0, s.w - 300.0)
    assert s.session.state(s.t)["phase"] != "running"


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("seconds", [2.0, 12.0])
def test_the_dripper_off_before_the_stop_leaves_the_result_and_the_candidate(kind, seconds) -> None:
    """D512: 100 g, dripper off for 2 / 12 s, stop: the result stays up and the
    run can be continued; only a further lift clears them."""
    s = _source(kind)
    _poured(s, 100.0)
    s.w -= 300.0
    s.hold(seconds)
    s.session.timer(s.t, False)
    s.hold(0.3)
    assert s.state()["phase"] == "done"
    assert s.session._resume is not None  # noqa: SLF001
    s.hold(0.3, s.w - 50.0)  # a further lift
    assert s.session._resume is None  # noqa: SLF001
    assert s.state()["phase"] != "done"


@pytest.mark.parametrize("kind", KINDS)
def test_a_knock_alone_is_no_water_and_is_discarded(kind) -> None:
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 5.0)
    level = s.w
    s.hold(0.4, level + 20.0)
    s.hold(2.0, level)
    ended = _end(s)
    assert ended["water"] == 0.0 and ended["discard"] == pv.DISCARD_LOW


def test_a_bump_without_water_does_not_switch_the_no_water_backstop_off() -> None:
    """Nobody poured: a 20 g bump of 0.4 s (a key press) is no water, the
    run still ends at ``NO_WATER_TIMEOUT``."""
    s = _source("basic")
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 5.0)
    level = s.w
    s.hold(0.4, level + 20.0)
    s.hold(pv.NO_WATER_TIMEOUT + 5.0, level)
    assert s.state()["phase"] != "running"


def test_water_that_stood_keeps_the_backstop_off_even_after_a_tare_and_a_reload() -> None:
    s = _source("basic")
    _poured(s)
    s.w = 0.0
    s.hold(20.0)
    exported = s.session.export(s.t)
    assert exported["stand"] == pytest.approx(45.0, abs=0.3)
    other = pv.PourSession()
    other.frames_expected = False
    assert other.restore(exported, s.t + 1)
    other.feed(s.t + 2, s.w, None)
    other.tick(s.t + pv.NO_WATER_TIMEOUT)
    assert other.state(s.t + pv.NO_WATER_TIMEOUT)["phase"] == "running"


def test_a_weight_that_stands_by_the_clock_needs_no_frame() -> None:
    """Basic mode: a weight written once stands after a second of the clock."""
    s = _source("basic")
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(30, 7.5)
    s.hold(0.5)
    assert s.session.export(s.t)["stand"] == 0.0
    s.hold(1.0)
    assert s.session.export(s.t)["stand"] == pytest.approx(30.0, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_the_pouring_ends_on_the_stand_not_on_a_knock(kind) -> None:
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(30.0 - _elapsed(s))
    s.pour(45, 7.5)
    s.hold(60.0 - _elapsed(s))
    s.pour(100, 9.5)
    s.hold(2.0)
    target = s.state()["target"]
    assert s.state()["water"] < target - pv.POUR_END_TOLERANCE
    level = s.w
    s.hold(0.4, level + 60.0)  # a knock up to over the target
    s.hold(2.0, level)
    assert s.state()["pour_end"] is False
    s.pour(35, 9.5)  # the real rest of the water
    s.hold(2.0)
    assert s.state()["pour_end"] is True



# ------------------------------------- what stands, frame by frame (D520)


def _timeline(kind: str = "basic"):
    """A run at water 0 (no pour yet) and the next absolute time to feed at:
    the frames below are fed by hand (no tick between), so only the stand
    itself decides."""
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    return s.session, s.w, s.t


def _stand(session: pv.PourSession, t: float) -> float:
    return session.export(t)["stand"]


@pytest.mark.parametrize("t_off", [0.0, 0.07, 0.3])
def test_a_weight_stands_after_exactly_a_second_not_before(t_off) -> None:
    session, level, t = _timeline()
    t += t_off
    session.feed(t, level + 30.0, None)
    session.feed(t + 0.9, level + 30.1, None)
    assert _stand(session, t + 0.9) == 0.0
    session.feed(t + 1.0, level + 30.0, None)
    assert _stand(session, t + 1.0) == pytest.approx(30.0)


def test_a_weight_that_stood_is_the_stand_when_it_changes_without_a_tick_between() -> None:
    session, level, t = _timeline()
    session.feed(t, level + 30.0, None)
    session.feed(t + 1.1, level + 60.0, None)
    assert _stand(session, t + 1.1) == pytest.approx(30.0)
    session.feed(t + 1.2, level + 10.0, None)  # the 60 g was 0.1 s old
    assert _stand(session, t + 1.2) == pytest.approx(30.0)


def test_a_weight_that_wanders_out_of_its_band_starts_a_new_hold() -> None:
    """30.0, 30.4, then 29.6: the band (0.5 g) is exceeded, the hold begins
    again at 29.6 and stands a second later, not at 1 s after the first."""
    session, level, t = _timeline()
    session.feed(t, level + 30.0, None)
    session.feed(t + 0.3, level + 30.4, None)
    session.feed(t + 0.4, level + 29.6, None)
    assert _stand(session, t + 1.2) == 0.0
    assert _stand(session, t + 1.4) == pytest.approx(29.6)


@pytest.mark.parametrize("kind", KINDS)
def test_a_weight_with_noise_inside_the_band_stands(kind) -> None:
    """0.4 g of noise on a standing weight is still one hold: a knock of 0.5 s
    after it is no water."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    for i in range(40):
        s.hold(0.1, level + (0.2 if i % 2 else -0.2))
    s.hold(0.5, level + 20.0)
    s.w = level
    ended = _end(s)
    assert ended["water"] == pytest.approx(before, abs=0.4)


@pytest.mark.parametrize("kind", KINDS)
def test_a_small_pour_that_goes_on_to_the_stop_counts_while_it_is_under_5_g(kind) -> None:
    """4 g at 2 g/s are never held and the stop comes at once: the pour that
    was going on for two seconds counts (the ticks between must not end it)."""
    s = _source(kind)
    before = _poured(s, 100.0)
    s.pour(4.0, 2.0)
    ended = _end(s)
    assert ended["water"] == pytest.approx(before + 4.0, abs=0.3)


@pytest.mark.parametrize("kind", KINDS)
def test_a_pour_of_exactly_one_second_counts_at_the_stop_and_less_does_not(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    s.pour(8.0, 8.0)  # 1.0 s of water up to the stop
    assert _end(s)["water"] == pytest.approx(before + 8.0, abs=0.2)
    s = _source(kind)
    before = _poured(s, 100.0)
    s.pour(7.2, 8.0)  # 0.9 s
    assert _end(s)["water"] == pytest.approx(before, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_weight_that_creeps_inside_the_band_is_the_same_stand_and_beyond_it_a_pour(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    s.hold(0.4, s.w + 0.4)  # inside the band of the stand: the same hold
    assert _end(s)["water"] == pytest.approx(before + 0.4, abs=0.05)
    s = _source(kind)
    before = _poured(s, 100.0)
    s.hold(0.4, s.w + 0.8)  # beyond it, not held for a second: nothing
    assert _end(s)["water"] == pytest.approx(before, abs=0.05)


@pytest.mark.parametrize("kind", KINDS)
def test_a_knock_after_the_dripper_was_put_back_is_not_counted_with_the_old_pour(kind) -> None:
    """The pour that was going on when the dripper was lifted is over; a
    knock at the stop after it came back is a new, short excursion."""
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(100, 7.5)
    level = s.w
    s.hold(3.0, level - 200)  # lifted while the pour was going on: it counts
    s.hold(3.0, level)
    s.hold(0.2, level + 30.0)
    s.w = level
    ended = _end(s)
    assert ended["water"] == pytest.approx(100.0, abs=1.0)


@pytest.mark.parametrize("kind", KINDS)
def test_a_knock_at_the_start_of_a_pour_does_not_take_the_pour_away(kind) -> None:
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    base = s.w
    s.pour(3.0, 7.5)
    s.hold(0.2, s.w + 80.0)  # the key of the scale, as the pour begins
    s.w = base + 3.0
    s.pour(20.0, 7.5)
    s.hold(1.5, s.w)
    s.hold(3.0, base - 200)
    assert _end(s)["water"] == pytest.approx(23.0, abs=0.3)


@pytest.mark.parametrize("kind", KINDS)
def test_a_knock_in_the_last_second_of_a_young_pour_keeps_it_from_counting(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    s.pour(4.0, 8.0)
    s.hold(0.2, s.w + 30.0)
    s.w -= 30.0
    s.pour(4.0, 8.0)  # the stop comes with the knock in the last second
    assert _end(s)["water"] == pytest.approx(before, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_pour_that_ends_with_noise_on_its_last_weight_counts(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    for _ in range(12):
        s.w += 0.7
        s.frame(7.0)
    s.w -= 0.3  # a frame under the top, still no sinking
    s.frame(7.0)
    assert _end(s)["water"] == pytest.approx(before + 8.1, abs=0.3)


@pytest.mark.parametrize("kind", KINDS)
def test_the_start_of_a_pour_is_a_gain_of_one_gram_that_stands(kind) -> None:
    s = _source(kind)
    _poured(s, 45.0)
    level = s.w
    s.hold(35.0 - _elapsed(s))
    s.hold(2.0, level + 1.0)
    assert s.state()["steps"][1]["actual_start"] == pytest.approx(35.0, abs=0.2)
    s = _source(kind)
    _poured(s, 45.0)
    level = s.w
    s.hold(35.0 - _elapsed(s))
    s.hold(2.0, level + 0.9)
    assert s.state()["steps"][1]["actual_start"] is None


@pytest.mark.parametrize("kind", KINDS)
def test_a_knock_that_went_back_does_not_date_the_pour_that_follows(kind) -> None:
    s = _source(kind)
    _poured(s, 45.0)
    level = s.w
    s.hold(33.0 - _elapsed(s))
    s.hold(0.3, level + 6.0)
    s.hold(7.0 - 0.3, level)
    s.hold(2.0, level + 6.0)  # a weight that stays: this is the start
    assert s.state()["steps"][1]["actual_start"] == pytest.approx(40.0, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_rise_that_stood_and_went_back_is_a_start_at_its_beginning(kind) -> None:
    s = _source(kind)
    _poured(s, 45.0)
    level = s.w
    s.hold(35.0 - _elapsed(s))
    s.hold(1.5, level + 8.0)
    s.hold(0.1, level)
    assert s.state()["steps"][1]["actual_start"] == pytest.approx(35.0, abs=0.2)


# ------------------------------------------- edges of the stand and the start


def test_a_weight_stands_after_a_second_when_the_clock_is_far_along() -> None:
    """The same second at a time where the float difference is 0.9999999999999."""
    session, level, t = _timeline()
    t, later = 1023.003, round(1023.003 + 1.0, 3)  # later - t = 0.99999999999989
    assert later - t < 1.0
    session.feed(t, level + 30.0, None)
    session.feed(later, level + 30.0, None)
    assert _stand(session, later) == pytest.approx(30.0)


@pytest.mark.parametrize("kind", KINDS)
def test_a_weight_inside_the_band_of_the_stand_is_no_pour_for_the_knock_after_it(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(0.8, level + 0.3)  # inside the band of the stand, not a stand of its own
    s.hold(0.2, level + 60.0)
    s.w = level
    assert _end(s)["water"] == pytest.approx(before, abs=0.4)


@pytest.mark.parametrize("kind", KINDS)
def test_a_weight_that_came_back_within_the_band_after_a_lift_is_no_pour(kind) -> None:
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(3.0, level - 200)
    s.hold(0.4, level + 0.4)
    assert _end(s)["water"] == pytest.approx(before, abs=0.05)


@pytest.mark.parametrize("kind", KINDS)
def test_a_young_pour_with_a_knock_more_than_a_second_before_the_stop_counts(kind) -> None:
    """The knock is out of the last second: the pour goes on to the stop."""
    s = _source(kind)
    before = _poured(s, 100.0)
    s.pour(2.0, 8.0)
    s.hold(0.2, s.w + 30.0)
    s.w -= 30.0
    s.pour(9.6, 8.0)  # 1.2 s
    assert _end(s)["water"] == pytest.approx(before + 11.6, abs=0.8)


def test_a_small_gain_of_exactly_one_gram_at_the_countdown_end_is_the_start() -> None:
    s = _source("basic")
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(0.5)
    s.hold(0.5, s.w + 1.0)
    s.hold(CD - 1.0 + 0.3)  # the stop comes 0.3 s after the start of the run
    ended = _end(s)
    assert ended["pours"][0]["actual_start"] == pytest.approx(0.0, abs=0.01)


def test_a_small_gain_at_the_countdown_end_of_a_source_that_writes_on_change_starts_at_zero() -> None:
    s = _source("basic")
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(0.4)
    s.pour(2.0, 4.0)
    s.hold(CD + 2.0)
    assert s.state()["steps"][0]["actual_start"] == pytest.approx(0.0, abs=0.01)


@pytest.mark.parametrize("kind", KINDS)
def test_a_rise_that_dips_under_the_start_and_stands_over_it_starts_where_it_last_rose(kind) -> None:
    """+0.8 g for 0.3 s (under 1 g over the stand), then +1.3 g until the
    weight leaves: the stand is 1 g over, the rise is dated to its last start."""
    s = _source(kind)
    _poured(s, 45.0)
    level = s.w
    s.hold(35.0 - _elapsed(s))
    s.hold(0.3, level + 0.8)
    s.hold(0.7, level + 1.3)
    s.hold(0.1, level - 200)
    assert s.state()["steps"][1]["actual_start"] == pytest.approx(35.3, abs=0.15)


@pytest.mark.parametrize("kind", KINDS)
def test_a_pour_that_goes_on_over_a_pour_change_starts_the_next_at_the_change(kind) -> None:
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(500, 7.5)  # one long pour over the changes at 30 s and 60 s
    st = s.state()
    assert st["steps"][0]["actual_start"] == pytest.approx(0.0, abs=0.2)
    assert st["steps"][1]["actual_start"] == pytest.approx(30.0, abs=0.3)
    assert st["steps"][2]["actual_start"] == pytest.approx(60.0, abs=0.3)


def test_the_end_weights_of_a_stop_after_a_change_are_the_stand_even_without_a_tick() -> None:
    session, level, t = _timeline()
    run_t0 = session._run.t0  # noqa: SLF001
    t = run_t0 + 28.5
    session.feed(t, level + 45.0, None)
    session.finish(t + 1.6)  # past the change at 30 s, the weight stood at t + 1.0
    ended = session.take_ended()
    assert ended["pours"][0]["end_weight"] == pytest.approx(45.0)
    assert ended["water"] == pytest.approx(45.0)


def test_a_start_that_is_due_at_the_stop_is_set_there() -> None:
    session, level, t = _timeline()
    run_t0 = session._run.t0  # noqa: SLF001
    t = run_t0 + 33.0
    session.feed(t, level + 45.0, None)
    session.feed(t + 0.05, level + 45.0, None)
    assert session.state(t + 0.05)["steps"][1]["actual_start"] is None
    session.finish(t + 1.2)
    assert session.take_ended()["pours"][1]["actual_start"] == pytest.approx(33.0, abs=0.01)


def test_a_lost_link_sets_no_start_by_the_clock() -> None:
    session, level, t = _timeline()
    t = session._run.t0 + 33.0  # noqa: SLF001
    session.feed(t, level + 45.0, None)
    session.feed(t + 0.01, level + 45.0, None)
    session.connection(t + 0.2, False)
    session.tick(t + 3.0)
    assert session.state(t + 3.0)["steps"][1]["actual_start"] is None


def test_a_weight_a_little_under_the_level_at_the_countdown_end_is_no_negative_stand() -> None:
    s = _source("basic")
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(CD - 1.0)
    s.hold(1.5, s.w - 2.0)  # a drop that is no tare (under 3 g), at the end of the countdown
    s.hold(8.0)
    ended = _end(s)
    assert ended["water"] == 0.0 and ended["discard"] == pv.DISCARD_LOW


def test_a_run_with_exactly_the_minimum_water_stood_is_not_ended_by_the_backstop() -> None:
    s = _source("basic")
    s.weigh(15.0)
    s.session.timer(s.t, True)
    s.hold(CD + 1.0)
    s.pour(pv.MIN_WATER, 2.5)
    s.hold(pv.NO_WATER_TIMEOUT + 5.0)
    assert s.state()["phase"] == "running"


@pytest.mark.parametrize("kind", KINDS)
def test_a_resume_forgets_the_hold_before_the_stop(kind) -> None:
    """The stop came inside a knock (the weight not yet held); the pause
    does not make it a stand when the run goes on."""
    s = _source(kind)
    before = _poured(s, 100.0)
    level = s.w
    s.hold(0.2, level + 30.0)
    first = _end(s)
    assert first["water"] == pytest.approx(before, abs=0.2)
    s.hold(3.0)
    s.session.timer(s.t, True)
    s.hold(0.1, level)
    s.hold(2.0)
    second = _end(s)
    assert second["water"] == pytest.approx(before, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_resume_forgets_the_pour_that_was_going_on_at_the_stop(kind) -> None:
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(100, 7.5)
    level = s.w
    first = _end(s)  # the pour was going on: it counts
    assert first["water"] == pytest.approx(100.0, abs=1.0)
    s.hold(2.0)
    s.session.timer(s.t, True)
    s.hold(0.2, level + 30.0)  # the first weight after the resume is a knock
    s.w = level
    s.hold(0.3)
    assert _end(s)["water"] == pytest.approx(100.0, abs=1.0)


@pytest.mark.parametrize("kind", KINDS)
def test_a_resume_forgets_a_rise_that_was_on_at_the_stop(kind) -> None:
    s = _source(kind)
    _poured(s, 45.0)
    level = s.w
    s.hold(35.0 - _elapsed(s))
    s.hold(0.4, level + 6.0)
    _end(s)  # the stop comes with the weight still up
    s.hold(3.0)
    s.session.timer(s.t, True)
    s.hold(0.3)
    assert s.state()["steps"][1]["actual_start"] is None


# ------------------------------------------------------------ the station


async def _stored_profile_is_the_scale(brew, before: float) -> None:
    profile = brew["profile"]
    assert max(p[1] for p in profile) < before + 1.0
    assert min(p[1] for p in profile) == pytest.approx(-67.8, abs=0.5)
    assert brew["yield"] == pytest.approx(before, abs=0.4)
    assert brew["pours"][0]["end_weight"] == pytest.approx(before, abs=0.4)


async def test_station_difluid_the_stored_profile_follows_the_lifted_dripper(
    hass: HomeAssistant, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    events = _events(hass)
    scale = Scale(station, clock)
    pour = Pour(scale, clock, station)
    pour.weigh()
    pour.pour(45.8, 7.5)
    pour.hold(5.0)
    level = pour.w
    pour.hold(2.1, level - 113.6)
    pour.hold(0.5, level)
    pour.hold(4.0)
    scale.status(DeviceState.TIMER_PAUSE)
    await hass.async_block_till_done()
    assert len(events) == 1
    await _stored_profile_is_the_scale(station.brews.brews[0], 45.8)


async def test_station_basic_mode_the_stored_profile_follows_the_lifted_dripper(
    hass: HomeAssistant, clock
) -> None:
    station, bench = await _basic(hass, clock)
    events = _events(hass)
    await put(hass, TIMER, "on")
    await bench.hold(CD + 1.0, 15.0)
    for i in range(1, round(45.8 / 1.5) + 1):
        await bench.frame(15.0 + 1.5 * i)
        station._async_pour_tick(None)  # noqa: SLF001
    level = bench_level = 15.0 + 1.5 * round(45.8 / 1.5)
    await bench.hold(5.0, level)
    await bench.hold(2.2, level - (bench_level + 52.0))
    await bench.hold(0.4, level)
    await bench.hold(4.0, level)
    await put(hass, TIMER, "off")
    assert len(events) == 1
    brew = station.brews.brews[0]
    water = level - 15.0
    assert max(p[1] for p in brew["profile"]) < water + 1.0
    assert min(p[1] for p in brew["profile"]) < -30.0
    assert brew["yield"] == pytest.approx(water, abs=0.5)


# ------------------------------------- the pour change closes a pour like the stop


def _until(s: Stream, t0: float, elapsed: float) -> None:
    """Frames until ``elapsed`` s after the run began (``t0``: the stream's
    time at the timer start, the countdown comes first)."""
    while s.t - t0 - CD < elapsed - 1e-9:
        s.frame(0.0)


@pytest.mark.parametrize("kind", KINDS)
def test_a_pour_that_ends_half_a_second_before_the_change_is_its_end_weight(kind) -> None:
    """D531: the change at 30 s reads the weight by the clock and counts the
    pour that has just ended (it has had no second to stand). The next pour
    starts where it really began, not at the change."""
    s = _source(kind)
    s.weigh()
    t0 = s.t
    s.session.timer(s.t, True)
    s.hold(CD)
    _until(s, t0, 29.5 - 45 / 7.5)
    s.pour(45, 7.5)  # ends at 29.5 s
    _until(s, t0, 40.0)
    s.pour(45, 7.5)
    s.hold(5)
    ended = _end(s)
    assert ended["pours"][0]["end_weight"] == pytest.approx(45.0)
    assert ended["pours"][1]["actual_start"] == pytest.approx(40.1, abs=0.2)


@pytest.mark.parametrize("kind", KINDS)
def test_a_pour_that_goes_over_the_change_keeps_its_water_up_to_the_change(kind) -> None:
    """The weight at the change is the end weight of the pour before when the
    water has been above the stand for a second and has not sunk."""
    s = _source(kind)
    s.weigh()
    t0 = s.t
    s.session.timer(s.t, True)
    s.hold(CD)
    _until(s, t0, 28.0 - 10 / 7.5)
    s.pour(10, 7.5)  # 10 g until 28 s, goes on
    s.hold(0.0)
    s.pour(15, 7.5)  # until 30 s: 25 g at the change
    s.pour(5, 7.5)
    s.hold(5)
    ended = _end(s)
    assert 24.0 <= ended["pours"][0]["end_weight"] <= 26.0


_FIXTURE = Path(__file__).parent / "fixtures" / "pourover_watertest_2026-11-29.json"


def _tare_free(frames):
    out, offset, prev = [], 0.0, None
    for t, w in frames:
        if t in (102.568, 134.934):
            offset += prev - w
        out.append([t, w + (offset if t >= 102.568 else 0.0)])
        prev = w
    return out


def _replay(frames, kind, timer_at=62.14) -> dict:
    cfg = run_config(BUILTIN_PROFILES[0], 15.0, recipe="One and Done", dose_source="setting")
    s = pv.PourSession(pv.PlateauDetector(pv.BrewConfig(dose_max=25.0)))
    s.frames_expected = kind == "difluid"
    s.configure(json.loads(json.dumps(cfg)))
    events = [(0.0, 68.0)] + [tuple(f) for f in frames if f[0] >= 54.78]
    base, nxt, done = 1000.0, 1000.0, False
    for t, w in events:
        while nxt < base + t:
            s.tick(nxt)
            nxt += 0.25
        if not done and t >= timer_at:
            s.timer(base + timer_at, True)
            done = True
        s.feed(base + t, w, None)
    s.finish(base + events[-1][0])
    return s.take_ended()


@pytest.mark.parametrize("kind", KINDS)
def test_the_water_test_without_tares_keeps_the_end_weights_of_1_1_0b4(kind) -> None:
    """Recorded 2026-11-29, the two tares taken out, the timer at 62.14 s: the
    changes read the weight that is going on, [74.8, 136.9] as in b4."""
    frames = _tare_free(json.loads(_FIXTURE.read_text())["frames"])
    ended = _replay(frames, kind)
    assert [p["end_weight"] for p in ended["pours"]][:2] == pytest.approx([74.8, 136.9], abs=0.15)


@pytest.mark.parametrize("kind", KINDS)
def test_the_pouring_has_ended_stays_true_when_the_dripper_is_taken_off(kind) -> None:
    """The end of the pouring is judged on the stand: lifting the dripper
    after the last pour does not take it back."""
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(45, 7.5)
    s.hold(30.0 - _elapsed(s))
    s.pour(45, 7.5)
    s.hold(60.0 - _elapsed(s))
    s.pour(135, 9.5)
    s.hold(3.0)
    assert s.state()["pour_end"] is True
    s.hold(3.0, s.w - 250.0)  # the dripper is taken off
    assert s.state()["water"] < 0
    assert s.state()["pour_end"] is True


@pytest.mark.parametrize("kind", KINDS)
def test_a_lost_link_in_the_middle_of_a_pour_keeps_the_water_that_was_poured(kind) -> None:
    """The link goes while the last pour is on and does not come back: the
    window of recent weights is gone with the link, the run ends with the
    last weight it saw."""
    s = _source(kind)
    s.weigh()
    s.session.timer(s.t, True)
    s.hold(CD)
    s.pour(90, 7.5)
    s.hold(3)
    s.pour(79.8, 7.5)
    s.session.connection(s.t, False)
    s.t += pv.PARK_SECONDS + 1
    s.session.tick(s.t)
    ended = s.session.take_ended()
    assert ended["end_reason"] == "lost"
    assert ended["water"] == pytest.approx(169.8, abs=0.5)


def test_the_change_counts_a_weight_that_stood_by_the_clock_inside_the_band_of_the_stand() -> None:
    """D531: the change takes up what stood meanwhile (``_catch_up``): the stand
    is 20.0 (a tick saw it), the weight crept to 20.4 inside the band and has
    stood since; no frame moved it out of the band and no tick came between."""
    session, level, _ = _timeline()
    r = session._run.t0  # noqa: SLF001
    session.feed(r + 20.0, level + 20.0, None)
    session.feed(r + 21.2, level + 20.0, None)
    session.tick(r + 21.3)
    session.feed(r + 21.4, level + 20.4, None)
    session.feed(r + 25.0, level + 20.4, None)
    session.feed(r + 30.1, level + 20.4, None)  # the change at 30 s
    session.finish(r + 31.0)
    assert session.take_ended()["pours"][0]["end_weight"] == pytest.approx(20.4)


def test_the_change_forgets_the_rise_of_a_knock_before_it_counts_the_pour() -> None:
    """D531: the knock (0.7 s) went back, the weight at 0.3 g has stood for
    0.95 s at the change. The clock takes it up first and with it the end of
    the rise of the knock: the pour before ends with a stand of 0, not 0.3."""
    session, level, _ = _timeline()
    r = session._run.t0  # noqa: SLF001
    for i in range(7):
        session.feed(r + 28.35 + 0.1 * i, level + 25.0, None)
    session.feed(r + 29.05, level + 0.3, None)
    session.feed(r + 29.5, level + 0.3, None)
    session.feed(r + 30.0, level + 0.3, None)  # the change at 30 s
    session.finish(r + 30.01)
    assert session.take_ended()["pours"][0]["end_weight"] == pytest.approx(0.0)
