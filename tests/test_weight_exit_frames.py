"""1.1.3b6: a weight or ratio exit counts at the second fresh scale frame.

Flow exits keep their 1 s hold. A weight target is at least 1 g. No Home
Assistant needed.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import pf  # noqa: E402


def _profile(*phases) -> dict:
    return {"label": "T", "type": "pro", "phases": list(phases)}


def _soup(value=2, kind="volumetric") -> pf.Profile:
    return pf.parse_profile(_profile(
        {"name": "Saturate", "duration": 30, "pump": 100,
         "targets": [{"type": kind, "operator": "gte", "value": value}]},
        {"name": "Pause", "duration": 5, "pump": {"target": "pause"}},
    ))


def _scale(step: float):
    """Soup 2 of 2026-12-04, stretched to ``step`` s between frames: empty
    until 7.15 s, then 2.3, 3.2, 3.8, 5.0, 6.5 g."""
    t = 0.0
    frames = {}
    k = 0
    while t < 7.15 - 1e-9:
        frames[round(t, 3)] = 0.0
        t += step
        k += 1
    start = t
    for j, g in enumerate((2.3, 3.2, 3.8, 5.0, 6.5, 7.5, 8.0)):
        frames[round(start + j * step, 3)] = g
    return frames


@pytest.mark.parametrize("step", [0.25, 0.3, 0.4])
def test_repro_ends_at_second_frame_not_after_one_second(step) -> None:
    run = pf.ProfileRun(_soup())
    frames = _scale(step)
    over = [t for t, g in frames.items() if g >= 2]
    for t, g in frames.items():
        run.update(t, g, 0.0)
        # Clock ticks between the frames repeat the last frame.
        run.update(round(t + step / 2, 3), g, 0.0, fresh=False)
        if run.index == 1:
            break
    assert run.index == 1
    assert run.phases[-1][3] == "volumetric"
    assert run.phases[-1][0] == pytest.approx(over[1], abs=0.01)
    assert run.phases[-1][0] - over[0] == pytest.approx(step, abs=0.01)


def test_repro_c639abe_values() -> None:
    """Frames every 0.3 s as in the brew: the change is at the 3.2 g frame."""
    run = pf.ProfileRun(_soup())
    t = 0.0
    while t < 7.15:
        run.update(round(t, 2), 0.0, 0.0)
        t += 0.3
    for t, g in ((7.49, 2.3), (7.81, 3.2), (8.07, 3.8)):
        run.update(t, g, 0.0)
        if g == 2.3:
            assert run.index == 0
    assert run.phases[-1][:2] == [7.81, 1]


def test_outlier_frame_followed_by_a_miss_does_not_end_the_phase() -> None:
    run = pf.ProfileRun(_soup())
    for i in range(40):
        run.update(i * 0.25, 2.5 if i % 2 == 0 else 0.4, 0.0)
    assert run.index == 0
    # Two in a row end it.
    run.update(10.0, 2.5, 0.0)
    run.update(10.25, 2.6, 0.0)
    assert run.index == 1


def test_clock_ticks_without_a_fresh_frame_do_not_count() -> None:
    run = pf.ProfileRun(_soup())
    run.update(1.0, 2.5, 0.0)
    for k in range(1, 20):
        run.update(1.0 + 0.1 * k, 2.5, 0.0, fresh=False)
    assert run.index == 0
    run.update(3.5, 2.6, 0.0)
    assert run.index == 1


def test_a_miss_on_a_clock_tick_does_not_reset() -> None:
    run = pf.ProfileRun(_soup())
    run.update(1.0, 2.5, 0.0)
    run.update(1.1, 1.0, 0.0, fresh=False)  # a tick is no frame
    run.update(1.2, 2.6, 0.0)
    assert run.index == 1


def test_ratio_exit_in_the_middle_counts_like_weight() -> None:
    run = pf.ProfileRun(_soup(0.125, "ratio"), dose=16.0)  # 2 g
    run.update(1.0, 2.5, 0.0)
    assert run.index == 0
    run.update(1.4, 3.0, 0.0)
    assert run.index == 1
    assert run.phases[-1][3] == "ratio"


def test_the_frame_that_ended_a_phase_does_not_count_for_the_next() -> None:
    prof = pf.parse_profile(_profile(
        {"name": "A", "duration": 30, "pump": 100,
         "targets": [{"type": "volumetric", "value": 2}]},
        {"name": "B", "duration": 30, "pump": 100,
         "targets": [{"type": "volumetric", "value": 3}]},
        {"name": "C", "duration": 5, "pump": 100},
    ))
    run = pf.ProfileRun(prof)
    run.update(1.0, 4.0, 0.0)
    run.update(1.3, 4.1, 0.0)  # A ends here
    assert run.index == 1
    run.update(1.6, 4.2, 0.0)  # the first frame of B
    assert run.index == 1
    run.update(1.9, 4.3, 0.0)
    assert run.index == 2


def test_ratio_exit_uses_the_frame_count_not_the_hold() -> None:
    """Two fresh frames 0.1 s apart end a ratio phase (a hold would need 1 s);
    a repeated frame does not count."""
    run = pf.ProfileRun(_soup(0.125, "ratio"), dose=16.0)  # 2 g
    run.update(1.0, 2.5, 0.0)
    run.update(1.05, 2.5, 0.0, fresh=False)
    assert run.index == 0
    run.update(1.1, 2.6, 0.0)
    assert run.index == 1 and run.phases[-1][3] == "ratio"
    assert run.phases[-1][0] < 1.0 + pf.TARGET_HOLD


def test_flow_exit_does_not_use_the_frame_count() -> None:
    """Two fresh frames that meet a flow target do not end the phase."""
    prof = pf.parse_profile(_profile(
        {"name": "A", "duration": 60, "pump": 100,
         "targets": [{"type": "flow", "operator": "gte", "value": 2}]},
        {"name": "B", "duration": 5, "pump": 100},
    ))
    run = pf.ProfileRun(prof)
    for t in (0.0, 0.3, 0.6, 0.9, 1.2):
        run.update(t, 3.0, 0.0)  # the first drops
    assert run.drop_t is not None
    run.update(1.5, 3.0, 3.0)
    run.update(1.8, 3.0, 3.0)
    assert run.index == 0, "two fresh frames are not enough for a flow exit"


def test_a_flow_exit_does_not_use_up_the_frame() -> None:
    """The frame that ends a flow phase still counts as the first frame of the
    next phase's weight exit (only a weight or ratio exit uses its frame)."""
    prof = pf.parse_profile(_profile(
        {"name": "A", "duration": 60, "pump": 100,
         "targets": [{"type": "flow", "operator": "gte", "value": 2}]},
        {"name": "B", "duration": 30, "pump": 100,
         "targets": [{"type": "volumetric", "value": 2}]},
        {"name": "C", "duration": 5, "pump": 100},
    ))
    run = pf.ProfileRun(prof)
    t = 0.0
    while run.index <= 0 and t < 10:
        run.update(round(t, 3), 3.0, 3.0 if t > 1.5 else 0.0)
        t += 0.3
    assert run.index == 1 and run.phases[-1][3] == "flow"
    run.update(round(t, 3), 3.0, 3.0)  # the second frame of B: A's frame was the first
    assert run.index == 2 and run.phases[-1][3] == "volumetric"


@pytest.mark.parametrize("step", [0.25, 0.4])
def test_flow_exit_keeps_its_one_second_hold(step) -> None:
    prof = pf.parse_profile(_profile(
        {"name": "A", "duration": 60, "pump": 100,
         "targets": [{"type": "flow", "operator": "gte", "value": 2}]},
        {"name": "B", "duration": 5, "pump": 100},
    ))
    run = pf.ProfileRun(prof)
    t = 0.0
    while t < 3.0:  # the first drops (1.5 g for 1 s) come with a low flow
        run.update(round(t, 3), 3.0, 0.0)
        t += step
    assert run.drop_t is not None and run.index == 0
    t0 = round(t, 3)  # the flow target is met for the first time
    while run.index == 0 and t < t0 + 3.0:
        run.update(round(t, 3), 3.0, 3.0)
        t += step
    assert run.index == 1 and run.phases[-1][3] == "flow"
    ended = run.phases[-1][0]
    assert ended >= t0 + pf.TARGET_HOLD - 1e-6  # not at the second frame
    assert ended < t0 + pf.TARGET_HOLD + step + 1e-6
    assert ended - t0 > step + 1e-6
    assert pf.TARGET_HOLD == 1.0


def test_duration_exit_leaves_the_frame_for_the_next_phase() -> None:
    """Only a weight or ratio exit uses the frame that ended its phase: after a
    duration exit the frame counts for the next phase's weight exit."""
    prof = pf.parse_profile(_profile(
        {"name": "A", "duration": 2, "pump": 100},
        {"name": "B", "duration": 30, "pump": 100,
         "targets": [{"type": "volumetric", "value": 2}]},
        {"name": "C", "duration": 5, "pump": 100},
    ))
    run = pf.ProfileRun(prof)
    run.update(0.0, 0.0, 0.0)
    run.update(1.5, 0.5, 0.0)
    run.update(2.0, 2.0, 0.0)  # A ends by duration; this frame counts for B
    assert run.index == 1 and run.phases[-1][3] == "duration"
    run.update(2.3, 2.3, 0.0)  # the second frame at or above 2 g
    assert run.index == 2 and run.phases[-1][:2] == [2.3, 2]
    assert run.phases[-1][3] == "volumetric"


def test_last_phase_stop_exit_is_unchanged() -> None:
    prof = pf.parse_profile(_profile(
        {"name": "A", "duration": 30, "pump": 100,
         "targets": [{"type": "volumetric", "value": 20}]},
    ))
    run = pf.ProfileRun(prof, stop_exits_end_shot=True)
    for i in range(30):
        run.update(i * 0.3, 25.0, 0.0)
    assert run.index == 0  # the auto-stop cuts, not the phase
    run = pf.ProfileRun(prof)  # no stop switch: it ends the phase as before
    run.update(1.0, 25.0, 0.0)
    assert not run.done
    run.update(1.3, 25.0, 0.0)
    assert run.done


# ---------------------------------------------------- minimum of 1 g


def _target(value) -> dict:
    return _profile({"name": "A", "duration": 10, "pump": 100,
                     "targets": [{"type": "volumetric", "value": value}]},
                    {"name": "B", "duration": 5, "pump": 100})


def test_editor_validation_refuses_below_one_gram() -> None:
    profile, errors = pf.validate_profile(_target(0.5))
    assert profile is None
    err = errors[0]
    assert err.code == pf.CODE_RANGE and err.path == "phases[0].targets[0].value"
    assert err.params["min"] == 1.0
    profile, errors = pf.validate_profile(_target(1.0))
    assert errors == [] and profile is not None


def test_import_refuses_below_one_gram() -> None:
    with pytest.raises(pf.ProfileError) as exc:
        pf.parse_profile(_target(0.5), strict_top=True, strict_min=True)
    assert exc.value.code == pf.CODE_RANGE and exc.value.params["min"] == 1.0
    pf.parse_profile(_target(1.0), strict_top=True, strict_min=True)


def test_gaggimate_json_import_text_refuses_below_one_gram() -> None:
    with pytest.raises(pf.ProfileError):
        pf.parse_profile(json.dumps(_target(0)), strict_min=True)


def test_ratio_and_flow_have_no_gram_minimum() -> None:
    data = _profile({"name": "A", "duration": 10, "pump": 100,
                     "targets": [{"type": "flow", "operator": "lte", "value": 0.5},
                                 {"type": "ratio", "value": 0.5}]})
    assert pf.validate_profile(data)[1] == []


def test_stored_profile_below_one_gram_loads_and_runs_with_one_gram() -> None:
    profile = pf.parse_profile(_target(0.5))  # as a stored profile loads
    assert profile.phases[0].targets[0].value == 1.0
    assert profile.raw["phases"][0]["targets"][0]["value"] == 0.5  # store untouched
    library = pf.ProfileLibrary()
    library.load({"user": [_target(0.5)], "active": "T"})
    loaded = library.get("T")
    assert loaded is not None and loaded.phases[0].targets[0].value == 1.0
    run = pf.ProfileRun(loaded)
    run.update(0.0, 0.9, 0.0)
    run.update(0.3, 0.9, 0.0)
    assert run.index == 0  # 0.9 g is below 1 g
    run.update(0.6, 1.1, 0.0)
    run.update(0.9, 1.2, 0.0)
    assert run.index == 1


def _own(value) -> pf.Profile:
    data = _target(5)
    data["x_params"] = [{"key": "p_a_exit1", "phase": 0, "field": "targets[0].value"}]
    return pf.parse_profile(data)


def test_recipe_value_range_has_one_gram_minimum() -> None:
    profile = _own(5)
    param = profile.own_params[0]
    assert pf.own_param_setting_range(profile, param) == (1.0, 500.0)
    assert pf.own_param_range(profile, param) == (1.0, 500.0)
    spec = pf.own_param_spec(profile, param)
    assert spec["min"] == 1.0
    # A stored recipe value of 0.5 g runs as 1 g.
    applied = pf._apply_own(profile, {"p_a_exit1": 0.5})
    assert applied.phases[0].targets[0].value == 1.0
