"""A pause ends only by time (1.4.2b1).

A pause phase (``pump: {"target": "pause"}``) needs a ``duration`` and has no
other exit. Validation refuses violations; load and import drop the other
exits; the stop-exit helpers never add one. No Home Assistant needed.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from throttle_sim import pf  # noqa: E402

PAUSE = {"target": "pause"}


def _profile(*phases, label="Test", **extra) -> dict:
    return {"label": label, "type": "pro", "x_format": 2, "phases": list(phases), **extra}


def _flow(**kw) -> dict:
    return {"name": "Flow", "duration": 20, "pump": {"target": "flow", "flow": 2.0}, **kw}


def _pause(**kw) -> dict:
    return {"name": "Bloom", "duration": 10, "pump": PAUSE, **kw}


def _refused(data, code, path, **kw) -> pf.ProfileError:
    with pytest.raises(pf.ProfileError) as err:
        pf.parse_profile(data, **kw)
    assert err.value.code == code and err.value.path == path, (err.value.code, err.value.path)
    return err.value


@pytest.mark.parametrize("pressure", [False, True])
@pytest.mark.parametrize(
    "target",
    [
        {"type": "volumetric", "operator": "gte", "value": 5},
        {"type": "ratio", "operator": "gte", "value": 1},
        {"type": "flow", "operator": "gte", "value": 1},
    ],
)
def test_pause_with_another_exit_is_refused(target, pressure) -> None:
    data = _profile(_pause(targets=[target]), _flow())
    _refused(data, pf.CODE_PAUSE_TIME_ONLY, "phases[0].targets", pressure=pressure)
    profile, errors = pf.validate_profile(data, pressure=pressure)
    assert profile is None and [(e.code, e.path) for e in errors] == [
        (pf.CODE_PAUSE_TIME_ONLY, "phases[0].targets")
    ]


def test_pause_with_a_pressure_exit_is_refused_with_and_without_sensor() -> None:
    data = _profile(
        _pause(targets=[{"type": "pressure", "operator": "gte", "value": 5}]), _flow()
    )
    # With a pressure sensor: the pause rule. Without: refused as well
    # (no sensor), and never accepted.
    _refused(data, pf.CODE_PAUSE_TIME_ONLY, "phases[0].targets", pressure=True)
    with pytest.raises(pf.ProfileError):
        pf.parse_profile(data, pressure=False)


@pytest.mark.parametrize("pressure", [False, True])
def test_pause_without_a_time_is_refused(pressure) -> None:
    data = _profile({"name": "Bloom", "pump": PAUSE}, _flow())
    _refused(data, pf.CODE_PAUSE_NO_TIME, "phases[0].duration", pressure=pressure)
    # also when it has a weight exit instead (no silent completion)
    data = _profile(
        {"name": "Bloom", "pump": PAUSE, "targets": [{"type": "volumetric", "value": 5}]},
        _flow(),
    )
    err = _refused(data, pf.CODE_PAUSE_NO_TIME, "phases[0].duration", pressure=pressure)
    assert "a pause needs a time" in str(err)
    _, errors = pf.validate_profile(data, pressure=pressure)
    assert {e.code for e in errors} == {pf.CODE_PAUSE_NO_TIME, pf.CODE_PAUSE_TIME_ONLY}


def test_pause_with_only_a_time_is_valid() -> None:
    for pressure in (False, True):
        profile = pf.parse_profile(_profile(_pause(), _flow()), pressure=pressure)
        assert profile.phases[0].pause and profile.phases[0].time_exit
        assert profile.phases[0].targets == ()
    # an empty targets list is no exit
    assert pf.parse_profile(_profile(_pause(targets=[]), _flow())).phases[0].pause


def test_a_pause_in_the_legacy_format_needs_a_time_as_well() -> None:
    legacy = {"label": "Old", "phases": [{"duration": 4, "pump": 0}, _flow()]}
    assert pf.parse_profile(legacy).phases[0].pause
    legacy["phases"][0] = {"pump": 0, "targets": [{"type": "volumetric", "value": 5}]}
    _refused(legacy, pf.CODE_PAUSE_NO_TIME, "phases[0].duration", drop_pause_exits=True)


def test_load_and_import_drop_the_other_exits_and_their_params() -> None:
    data = _profile(
        _pause(
            targets=[
                {"type": "volumetric", "operator": "gte", "value": 5},
                {"type": "ratio", "operator": "gte", "value": 1},
            ]
        ),
        _flow(targets=[{"type": "volumetric", "operator": "gte", "value": 36}]),
        x_params=[
            {"key": "p_time", "phase": 0, "field": "duration"},
            {"key": "p_wa", "phase": 0, "field": "targets[0].value"},
            {"key": "p_ra", "phase": 0, "field": "targets[1].value"},
            {"key": "p_fw", "phase": 1, "field": "targets[0].value"},
        ],
    )
    # the import (``drop_pause_exits``), also when the profile is a JSON text
    for source in (data, json.dumps(data)):
        profile = pf.parse_profile(source, drop_pause_exits=True)
        assert profile.phases[0].pause and profile.phases[0].duration == 10
        assert profile.phases[0].targets == ()
        assert "targets" not in profile.raw["phases"][0]
        assert sorted(profile.x_params) == ["p_fw", "p_time"]
        assert len(profile.phases[1].targets) == 1
    # the caller's definition is not changed
    assert len(data["phases"][0]["targets"]) == 2
    # the library load: kept (not skipped), stored again without the exits
    lib = pf.ProfileLibrary()
    assert lib.load({"active": "Test", "user": [data]}) == 0
    assert lib.user[0].phases[0].targets == ()
    assert lib.pause_cleaned is True
    stored = json.dumps(lib.to_store())
    again = pf.ProfileLibrary()
    assert again.load(json.loads(stored)) == 0 and again.pause_cleaned is False


def test_load_skips_a_pause_without_a_time() -> None:
    bad = _profile({"name": "Bloom", "pump": PAUSE}, _flow(), label="Bad")
    lib = pf.ProfileLibrary()
    assert lib.load({"user": [bad]}) == 1


def test_import_refuses_a_pause_without_a_time() -> None:
    data = _profile({"name": "Bloom", "pump": PAUSE}, _flow())
    _refused(data, pf.CODE_PAUSE_NO_TIME, "phases[0].duration",
             strict_top=True, strict_min=True, drop_pause_exits=True)


def test_with_stop_exit_leaves_a_pause_as_last_phase() -> None:
    data = _profile(_flow(), _pause())
    out = pf.with_stop_exit(data, 2.0)
    assert out["phases"] == data["phases"] and "x_params" not in out
    # control: a flow phase last still gets its ratio exit
    last = pf.with_stop_exit(_profile(_pause(), _flow()), 2.0)["phases"][-1]
    assert last["targets"][-1]["type"] == "ratio"


def test_lift_top_ratio_leaves_a_pause_as_last_phase() -> None:
    data = _profile(
        _flow(), _pause(), targets=[{"type": "ratio", "operator": "gte", "value": 2.0}]
    )
    out, outcome = pf.lift_top_ratio(data)
    assert outcome == pf.TOP_RATIO_PAUSE and out is data
    assert "targets" not in out["phases"][-1]
    # control: with a flow phase last the ratio is lifted
    ok, outcome = pf.lift_top_ratio(
        _profile(_pause(), _flow(), targets=[{"type": "ratio", "operator": "gte", "value": 2.0}])
    )
    assert outcome == pf.TOP_RATIO_LIFTED and ok["phases"][-1]["targets"]


def test_builtin_profiles_still_parse() -> None:
    lib = pf.ProfileLibrary()
    assert lib.labels
    pauses = 0
    for label in lib.labels:
        profile = lib.get(label)
        assert profile is not None
        for phase in profile.phases:
            if phase.pause:
                pauses += 1
                assert phase.time_exit and phase.targets == ()
    assert pauses  # the blooming profile has one
    bloom = pf.builtin(pf.PROFILE_BLOOMING)
    assert next(p for p in bloom.phases if p.pause).duration == 30


def _gaggi_last_pause() -> dict:
    return _profile(
        _flow(), _pause(), label="Gaggi",
        targets=[{"type": "ratio", "operator": "gte", "value": 2.0}],
    )


def test_import_with_a_top_ratio_and_a_pause_last_has_its_own_message() -> None:
    err = _refused(
        _gaggi_last_pause(), pf.CODE_PAUSE_TIME_ONLY, "targets",
        strict_top=True, strict_min=True, drop_pause_exits=True,
    )
    assert "the last phase is a pause" in str(err)
    assert "already has" not in str(err)


def test_stored_top_ratio_with_a_pause_last_is_warned_about(caplog) -> None:
    import logging

    lib = pf.ProfileLibrary()
    with caplog.at_level(logging.WARNING):
        assert lib.load({"user": [_gaggi_last_pause()]}) == 0
    texts = [r.getMessage() for r in caplog.records if "Pump profile Gaggi" in r.getMessage()]
    assert len(texts) == 1
    assert "the last phase is a pause" in texts[0]
    assert "Add a phase after the pause" in texts[0]
    assert "Add a 'Ratio >=' exit to its last phase" not in texts[0]


def test_stored_pause_without_a_time_is_skipped_with_a_warning(caplog) -> None:
    import logging

    bad = _profile({"name": "Bloom", "pump": PAUSE}, _flow(), label="Oops")
    lib = pf.ProfileLibrary()
    with caplog.at_level(logging.WARNING):
        assert lib.load({"user": [bad]}) == 1
    assert any(
        "Oops" in r.getMessage() and "a pause needs a time" in r.getMessage()
        for r in caplog.records
    )
