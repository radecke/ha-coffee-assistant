"""Pour-over live curve and band (T3c, D110/D111): additive fields only.

``live_pour`` in the running phase carries ``point`` ([t, water, flow], the
newest of the curve) and, in the snapshot a subscriber gets mid-run,
``profile`` (the curve so far); ``bean`` / ``grind`` / ``grind_step`` come
with every message. A stored pour-over brew keeps each pour's ``flow_min`` /
``flow_max``; a brew stored before has none and still loads."""

from __future__ import annotations

import pytest

from custom_components.coffee_assistant import pourover as pv
from test_pourover_flow import ONE, TWO, Stream, one_and_done


def test_running_state_has_the_newest_point_and_the_profile_grows() -> None:
    s = Stream()
    s.weigh()
    assert "point" not in s.state() and s.session.profile_points() is None
    s.pour(45, 7.5)
    state = s.state()
    assert state["phase"] == "running"
    t, water, flow = state["point"]
    assert water == pytest.approx(45.0, abs=0.6) and flow == pytest.approx(7.5, abs=0.2)
    assert t == pytest.approx(s.t - s.t_pour, abs=0.3)
    points = s.session.profile_points()
    assert points[-1] == state["point"] and len(points) > 10
    assert all(len(p) == 3 for p in points)
    # Sorted by time, one point per 0.5 s step.
    assert [p[0] for p in points] == sorted(p[0] for p in points)
    s.hold(5)
    assert len(s.session.profile_points()) > len(points)


def test_profile_is_thinned_like_a_stored_profile() -> None:
    s = Stream()
    s.weigh()
    s.pour(45, 7.5)
    run = s.session._run  # noqa: SLF001
    for i in range(1, 3000):
        run.add_point([float(i), float(i), 1.0])
    points = s.session.profile_points()
    assert points is not None and len(points) <= pv.PROFILE_MAX_POINTS + 1


def test_no_profile_outside_a_running_run() -> None:
    s = Stream()
    assert s.session.profile_points() is None
    s.weigh()
    assert s.session.profile_points() is None
    one_and_done(s)
    assert s.state()["phase"] == "done"
    assert s.session.profile_points() is None
    assert "point" not in s.state()


def test_stored_result_keeps_each_pours_band() -> None:
    s = Stream()
    one_and_done(s)
    s.session.finish(s.t)
    result = s.session.take_ended()
    pours = result["pours"]
    assert [(p["flow_min"], p["flow_max"]) for p in pours] == [
        (q.get("flow_min"), q.get("flow_max")) for q in ONE["pours"]
    ]
    assert pours[0]["flow_min"] is not None
    # A recipe without a band stores None (not a missing key).
    s2 = Stream(TWO)
    s2.weigh(30.0)
    s2.pour(90, 5.0)
    s2.session.finish(s2.t)
    r2 = s2.session.take_ended()
    assert all("flow_min" in p and "flow_max" in p for p in r2["pours"])


# ------------------------------------------------------------- station

pytest.importorskip("pytest_homeassistant_custom_component")

from test_pourover_brew import Pour, _collect_live, _setup_station  # noqa: E402
from scale_sim import Scale  # noqa: E402


async def test_station_messages_carry_point_bean_and_the_snapshot_the_curve(
    hass, entry, clock
) -> None:
    station = await _setup_station(hass, entry)
    live = _collect_live(hass, entry)
    pour = Pour(Scale(station, clock), clock, station)
    pour.weigh()
    pour.pour(45, 7.5)
    pour.hold(3)
    messages = [m for m in live if m["type"] == "live_pour"]
    ready = [m for m in messages if m["phase"] in ("ready", "dose")]
    running = [m for m in messages if m["phase"] == "running"]
    assert ready and running
    for m in messages:
        assert {"bean", "grind", "grind_step"} <= set(m)
    # The curve goes with the snapshot and, once, with the first running
    # message (the curve since t0); never with the later ones.
    assert "profile" in running[0]
    assert all("profile" not in m for m in messages if m is not running[0])
    assert all("point" not in m for m in ready)
    assert all(len(m["point"]) == 3 for m in running)
    assert [m["point"][0] for m in running] == sorted(m["point"][0] for m in running)
    snap = station.pour_snapshot()
    assert snap["phase"] == "running" and snap["profile"]
    assert snap["profile"][-1][1] == pytest.approx(snap["water"], abs=0.6)
    assert snap["point"] == station.pour.state(clock.t)["point"]
    assert snap["bean"] is None or isinstance(snap["bean"], str)


async def test_a_brew_stored_before_the_band_still_loads(
    hass, hass_storage, entry, clock
) -> None:
    from custom_components.coffee_assistant.const import (
        STORAGE_KEY,
        STORAGE_MINOR_VERSION,
        STORAGE_VERSION,
    )
    from test_integration import _setup

    old = {
        "id": "01OLD", "start": "2026-11-28T08:00:00+00:00", "duration": 135.4,
        "dose": 15.0, "yield": 225.0, "ratio": 15.0, "method": "pourover",
        "recipe": "One and Done", "temperature": 93.0,
        "time_window": {"min": 120.0, "max": 150.0},
        "pours": [
            {"n": 1, "start": 0.0, "target": 45.0, "actual_start": 0.0,
             "end_weight": 46.0, "flow_mean": 7.1},
            {"n": 2, "start": 30.0, "target": 225.0, "actual_start": 31.0,
             "end_weight": 225.0, "flow_mean": 9.0},
        ],
        "profile": [[0, 0, 0], [10, 45, 7.5]],
    }
    hass_storage[STORAGE_KEY.format(entry.entry_id)] = {
        "version": STORAGE_VERSION, "minor_version": STORAGE_MINOR_VERSION,
        "key": STORAGE_KEY.format(entry.entry_id),
        "data": {"brews": [old], "brew_count": 1, "coffee_total": 15.0},
    }
    await _setup(hass, entry)
    brew = entry.runtime_data.brews.brews[0]
    assert brew["method"] == "pourover"
    assert all("flow_min" not in p for p in brew["pours"])
    assert [p["target"] for p in brew["pours"]] == [45.0, 225.0]
