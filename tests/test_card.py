"""Runs the brew card's node-based tests.

Without node they are skipped locally, but fail in CI (env CI set) or with
COFFEE_ASSISTANT_REQUIRE_NODE=1: a CI image without node must not pass silently.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

NODE = shutil.which("node")
HERE = Path(__file__).resolve().parent
COMPONENT = HERE.parent / "custom_components/coffee_assistant"
CARD = COMPONENT / "www/coffee-assistant-card.js"
NODE_REQUIRED = bool(os.environ.get("CI")) or os.environ.get("COFFEE_ASSISTANT_REQUIRE_NODE") == "1"


@pytest.fixture
def _need_node() -> None:
    """Skip (or, where node is required, fail) a node-based test."""
    if NODE is not None:
        return
    if NODE_REQUIRED:
        pytest.fail("node is required (CI or COFFEE_ASSISTANT_REQUIRE_NODE=1) but not installed")
    pytest.skip(
        "node not installed: brew card tests not run "
        "(set CI or COFFEE_ASSISTANT_REQUIRE_NODE=1 to fail instead)"
    )


def test_card_version_matches_manifest() -> None:
    """The card logs and caches by its version: it is the integration's."""
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    match = re.search(r'^const CARD_VERSION = "([^"]+)";', CARD.read_text(encoding="utf-8"), re.M)
    assert match, "CARD_VERSION not found in the card"
    assert match.group(1) == manifest["version"]


@pytest.mark.usefixtures("_need_node")
def test_card_syntax() -> None:
    subprocess.run([NODE, "--check", str(CARD)], check=True)


@pytest.mark.usefixtures("_need_node")
def test_card_subscribe_retry() -> None:
    """Review 5: a failed subscribe/load is retried with backoff; a failed
    brew switch recovers (audit C1); a reconnect loads once (audit C5)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_retry_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "7 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_pressure() -> None:
    """Pressure line, fixed axis, tile, hover, live card, clipping, sensor loss, no data."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pressure_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "20 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_pressure_editor() -> None:
    """Pressure phases, limits and exits in the profile editor and the preview, with and without a sensor."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pressure_editor_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "13 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_flow_and_ready() -> None:
    """Flow from weight (monotone weight + trailing slope) and the ready view."""
    out = subprocess.run(
        [NODE, str(HERE / "card_flow_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "13 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_expand_when_active() -> None:
    """expand_when_active: active states, edit mode, mid-animation flips, clean-up."""
    out = subprocess.run(
        [NODE, str(HERE / "card_expand_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "16 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_measured_pump_power() -> None:
    """1.3.1: the pump line is the power the pump device reports where the
    brew has it (live, stored view, replay); the replay draws the power line."""
    out = subprocess.run(
        [NODE, str(HERE / "card_measured_power_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "7 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_replay_pump() -> None:
    """1.3.2: the pump line ends where the flow line ends (never ahead, never
    back), has an end dot in the pump colour, the replay's line end moves with
    the clock (no stop about every second), and Start brew is hidden during
    an espresso and a pour-over replay and back after it. Every stage: scale
    only, command trace, measured trace."""
    assert "6 scenarios OK" in _browser_test("card_replay_pump_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_phase_marks() -> None:
    """1.4.4: a dashed line at every phase boundary and the phase's name above
    the plot (stored brew, replay, every hardware stage, observe, narrow
    cards); one phase or no profile: nothing; the pour-over chart marks its
    pours the same way (their numbers); no mark of the other
    method stays after a switch; colours are theme tokens."""
    assert "30 scenarios OK" in _browser_test("card_phase_marks_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_phase_strip() -> None:
    """1.7.0b6: a chart with phase marks keeps a strip for the names above the
    plot: no curve runs through a name (flow, weight, pressure at the axis
    maximum; espresso and pour-over; live from the start; every frame of a visit
    from a brew without marks and of a swipe back); a chart without marks is as
    before."""
    assert "42 scenarios OK" in _browser_test("card_phase_strip_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_phase_live() -> None:
    """1.4.4: the live stream's profile_phases / profile_phase_count: the first
    phase of a profile of two or more phases stands from the start, a change
    shows with its line (never ahead of the curve), nothing runs after the stop;
    one phase, scale only: nothing; observe, snapshot, aborts, method switch."""
    assert "18 scenarios OK" in _browser_test("card_phase_live_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_live_grid() -> None:
    """1.4.0b2: the live chart's grid over a sweep (stage, yield 20-60 g, peak flow
    1.5-6 g/s, 6-12 bar) at every moment: no range shrinks, n never returns to one it
    left, a change only when the grid in force no longer reaches the need and not faster
    than one glide, labels on the flow lines, curves inside the ranges."""
    out = subprocess.run([NODE, str(HERE / "card_live_grid_test.mjs")], check=True, capture_output=True, text=True, timeout=120)
    assert "240 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_live_follow() -> None:
    """1.4.0b2: the live espresso line's end follows the brew clock minus a lag
    measured from the arrivals (the pour-over chart's rule, one code path): no
    stop about every 1.5 s with the backend's push (0.25 s) against the
    scale's points (0.3 s), also jittered; never back, never past the newest
    point, never more than REVEAL_MAX_LAG behind. Every stage, Chromium and WebKit."""
    assert "64 scenarios OK" in _browser_test("card_live_follow_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_pump_throttle() -> None:
    """0.6.0: pump power band, target time marker, grind finer, shot time;
    0.7.0: pump profile power and name, a profile skipped when not prepared
    (and the old "no_tare" of stored brews); legend fits a narrow card (C4);
    0.7.0b3: legend swatch follows the line style, pump power on hover, no
    band without a pump power entity; 0.7.0b6: the pump profile in the info
    line, live points replaced from replace_from."""
    out = subprocess.run(
        [NODE, str(HERE / "card_throttle_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "20 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_profile_preview() -> None:
    """0.7.0b3: profile preview tile feature (graph of the selected profile,
    target shot time buttons for the adaptive throttle profile)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_profile_preview_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "33 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_profile_params() -> None:
    """1.0.2b2: the profile's adjustable values as rows in the recipe tile
    (each field kind, read-only without a recipe, debounced - / + through
    recipe/set_param, a value from outside wins, limits, "modified")."""
    out = subprocess.run(
        [NODE, str(HERE / "card_profile_params_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "19 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_bean_select() -> None:
    """0.8.0b1, decision 0095: the bean button of the recipe tile (the same
    scale's bean found by device and translation key or set explicitly, HA's
    select-options feature kept for a foreign entity, unavailable, nothing
    without a bean entity)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_bean_select_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "14 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_profile_select() -> None:
    """1.2.0a7, decision 0095: the brew profile button of the tile's own
    profile select (label, name, icon, unavailable, nothing for other
    entities) and the coffee bean icon of the bean button."""
    out = subprocess.run(
        [NODE, str(HERE / "card_profile_select_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "6 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_swipe() -> None:
    """0.7.0b7: swipe between brews (direction, thresholds incl. end speed,
    readout, the buttons' locks also as the finger went down, end of the
    list, no click after a swipe, reduced motion, touch/pen only, second
    finger, wiring)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_swipe_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "10 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_recipe_select() -> None:
    """0.9.0: recipe select tile feature (the same scale's recipe select,
    startup sequence, "modified" badge, ⋮ menu, "save as new recipe"
    dialog, rename, delete with confirmation, marked controls in the
    profile preview and the bean select, the brew card's recipe chip;
    1.2.0a6: the recipe button and the picker: grouping, sorting, short
    name, search, filters, recently used, reset on opening, the choice,
    time formats, grind tap first, texts, tokens)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_recipe_select_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "36 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_profile_editor() -> None:
    """1.0.0: profile editor card (load, built-ins read-only, edit, errors
    at their fields, reorder with the recipe switches, save with revision
    and conflict, duplicate, delete with confirmation and refusal, tapping
    a phase in the preview, 390 px layout, German, theme tokens)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_profile_editor_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "49 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_grind() -> None:
    """1.0.0b5: grind setting row in the recipe feature (stepper, edges,
    unset start, outside the range, debounced taps without jumping back,
    "modified" mark, dialog row) and the brew card's plain-text grind."""
    out = subprocess.run(
        [NODE, str(HERE / "card_grind_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "17 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_dose() -> None:
    """1.0.0b8: the dose row under the grind setting in the same feature
    (stepper 0.5 g, unset start, outside the range, "modified", dialog
    row, flush before actions) and the brew card not marking a set dose."""
    out = subprocess.run(
        [NODE, str(HERE / "card_dose_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "10 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_station() -> None:
    """T7: the basic-mode hint from live_ready (same words as the strings,
    en/de), the station's Brew switch control (found by device or entry,
    state, tap, busy, failure, unavailable; 1.2.0a3: the tap shows its result
    at once and goes back on a failure) and the card's element names."""
    out = subprocess.run(
        [NODE, str(HERE / "card_station_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "8 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_head_layout() -> None:
    """Brew card header: buttons in the title row, when/detail below over the
    full width, shot metrics outside the part that an ellipsis cuts."""
    out = subprocess.run(
        [NODE, str(HERE / "card_head_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "8 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_pourover() -> None:
    """1.1.0b2: the pour-over profile in the recipe tile (it follows the
    profile select's method, with or without a recipe; pour-over mark in the
    recipe bar, no built-in recipes, "save as new" with ratio and
    temperature as they run, the water course in the pump preview's parts
    instead of the pump profile preview, - / + for ratio and temperature
    through recipe/set_param, a value from outside wins, "modified", a
    profile switch inside the tap window, the one hint line as the tile's
    last element for both methods (1.1.1b1), kept while another profile loads (1.1.1b2), German)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pourover_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "20 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_pour_profile_editor() -> None:
    """1.1.0b2: pour-over profiles in the profile editor card (four groups,
    the old pour-over editor card as a note, "New" asks the kind, the form
    with the share in percent and the locked last pour, the preview, every
    check at its field, exact payloads, built-ins read-only and copyable,
    delete locked while recipes use the profile, the server's errors at the
    field, unsaved changes between the kinds, German, theme tokens)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pour_profile_editor_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "15 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_pour_live() -> None:
    """1.1.0 (T3c): the brew card's pour-over views in the espresso frame
    (ready; guidance with poured / target / next pour / time, the target
    ramps and pace bands in the chart; since 1.1.0b3 the countdown phase, a
    run without water, and no pace / action panels and no target time chip;
    the stored brew with its chart; the title by kind of coffee; "Done"; the
    espresso view comes back on idle; clocks run on between messages; German;
    theme tokens; 1.1.0b4: the hint "timer or Brew switch", the countdown after
    a switch start, no armed / dose_hint)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pour_live_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "42 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_pour_replay() -> None:
    """1.1.3: the replay of a stored pour-over brew plays in the pour-over live
    view (own state, pour by the plan's time, the pouring end, Replay badge,
    no "Done"); the server's pour-over view or a real brew ends it; a brew
    without pours or curve and the espresso replay stay as they were."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pour_replay_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "12 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_pour_motion() -> None:
    """1.1.3b3: the pour-over chart moves as smoothly as the espresso chart,
    live and in the replay of a stored brew: the now line and markers with the
    clock every frame (also in the countdown), the curve's end following the
    clock without a standstill, the label equal to the "Poured" card, growing
    axes and the axis origin gliding, nothing back behind a shown place, no
    frame loop without movement, reduced motion at once."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pour_motion_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert "25 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_step_hold() -> None:
    """1.1.3b5: holding a - / + repeats its step until the finger lets go
    (timing, speed-up, ends on lift / cancel / move / hide / limit / leaving
    the page, a redraw does not end it, tap = one step, keyboard click)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_step_hold_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "10 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_profile_select_marker() -> None:
    """1.1.4b2: without a translation key, the card finds the profile select by
    its ``profile_revision`` attribute, and no foreign select."""
    out = subprocess.run(
        [NODE, str(HERE / "card_profile_select_marker_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "3 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_live_delta() -> None:
    """1.2.0a3 (T3.9, run decision D33): the live path reads the delta format
    - ``power_points`` / ``power_reset``, ``flow_phases`` / ``pressure_phases``
    on the message level, ``open_point`` as the provisional last point, what a
    compact stream leaves out (absent: unchanged), a late subscriber's snapshot
    - and the incremental display of the live curve is displayProfile's."""
    out = subprocess.run(
        [NODE, str(HERE / "card_live_delta_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "9 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_onboarding_without_pump_entities() -> None:
    """1.2.0a4 (onboarding, ADR 0073): a station without a machine switch has no
    pump entities; the card runs without them (preview hidden without a
    placeholder, no hint about the Target shot time setting, no console error)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_onboarding_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "3 scenarios OK" in out.stdout


def _browser_test(name: str) -> str:
    out = subprocess.run(
        [NODE, str(HERE / name)],
        check=True,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if "SKIP" in out.stdout:
        pytest.skip(out.stdout.strip().splitlines()[-1])
    return out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_dom() -> None:
    """1.2.0a3 (T3): the persistent charts and live tiles in a browser: the
    pour-over chart draws what its markup function draws (pixel for pixel), a
    chart updated many times is the one made at once (pour-over and espresso,
    figure tiles), the live line's shown end is a clip, a stored brew's picked
    point, and no frames or clocks while the card is out of sight."""
    assert "6 scenarios OK" in _browser_test("card_dom_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_recipe_picker_dom() -> None:
    """1.2.0a6: the recipe picker in a browser: a modal dialog of 620 px on a
    tablet and full screen on a phone, Escape / close button / backdrop close
    it, the search field has the focus only with a fine pointer, touch
    targets of 44 px, filters and choice, colours from the theme tokens."""
    assert "40 scenarios OK" in _browser_test("card_recipe_picker_dom_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_dialog_shadow() -> None:
    """1.2.0a8: shadow and scrim of the picker, the card dialogs and the menu
    dialog are black (HA's --shadow-color / --mdc-dialog-scrim-color) in a
    light and a dark theme and with neither token set, never the text or
    background colour of the theme."""
    assert "11 scenarios OK" in _browser_test("card_dialog_shadow_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_perf() -> None:
    """1.2.0a3 (T3): a 40 s espresso with pressure and a 3 min pour-over
    replayed with the CPU throttled x4 cost at least 5 times less script per
    frame than at the start of the run, the chart's SVG is made once, and no
    console errors."""
    assert "2 scenarios OK" in _browser_test("card_perf_test.mjs")


def test_live_legacy_traces_off() -> None:
    """With the card on the delta format the transition switch is off: the
    live push does not carry the whole power trace and the phase records in
    ``throttle`` any more (D33)."""
    text = (COMPONENT / "const.py").read_text(encoding="utf-8")
    assert re.search(r"^LIVE_LEGACY_TRACES: Final = False$", text, re.M)


@pytest.mark.usefixtures("_need_node")
def test_card_pour_markup() -> None:
    """1.2.0a3: the pour-over chart's markup function draws what it drew before
    the chart became persistent (hashes of 400 charts from commit 65946e4)."""
    out = subprocess.run(
        [NODE, str(HERE / "card_pour_markup_test.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "1 scenarios OK" in out.stdout


@pytest.mark.usefixtures("_need_node")
def test_card_rating() -> None:
    """The rating popover (card size unchanged, every field, a starting brew),
    brews in pages, and the brew view and delete dialog of the analysis panel."""
    assert "52 scenarios OK" in _browser_test("card_rating_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_choice_buttons() -> None:
    """Decision 0095: the bean and brew profile buttons, the graph in the
    profile button (same size, never twice, never none on a tile)."""
    assert "18 scenarios OK" in _browser_test("card_choice_button_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_recipe_menu() -> None:
    """1.7.0b5: the recipe button is as wide as the two buttons below, ⋮ lies
    in its top right corner as a second target, no chevrons."""
    assert "6 scenarios OK" in _browser_test("card_recipe_menu_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_choice_dialogs() -> None:
    """Decision 0095: the brew profile and bean picker dialogs, the bean
    management, layouts and interruptions."""
    assert "30 scenarios OK" in _browser_test("card_choice_dialog_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_choice_fixes() -> None:
    """Decision 0095: the bean row menu, a delete confirmation that lists what
    is deleted, the focus after an action, names with "$", "Add" without a
    list, an unavailable select and the profile button's label."""
    assert "14 scenarios OK" in _browser_test("card_choice_fix_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_scroll_lock() -> None:
    """1.7.0b3: the page behind an open dialog of the tile does not scroll or
    move and is free again after it; the bean notice is in view and a redraw
    does not scroll a dialog."""
    assert "17 scenarios OK" in _browser_test("card_scroll_lock_test.mjs")


@pytest.mark.usefixtures("_need_node")
def test_card_editor_pick() -> None:
    """1.7.0b8: the profile editor's chooser is the tile's profile dialog; a
    choice only opens the profile in the editor, and the dialog stays while the
    editor redraws."""
    assert "10 scenarios OK" in _browser_test("card_editor_pick_test.mjs")
