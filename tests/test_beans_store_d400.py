"""D400 (HACS review hacs/default#15214): the bean definitions live in the
integration's own bean store, not in the config entry options.

Takeover once from the options (format of v1.0.1 and of 1.1.0b3, options not
changed), the store decides afterwards, the services and the options flow write
only the store (no ``async_update_entry``), the services stay open to every
user, reload and restart keep the beans, and no code writes the options.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.exceptions import Unauthorized
from test_bean_states import _EntryWrites, _flush, _restart
from test_integration import OPTIONS, _options_step, _setup, _state

from custom_components.coffee_assistant.const import BEANS_STORAGE_KEY

BEAN = "select.microbalance_bean"
B1, B2, B3 = "01KAXK3G2B3V7C8N9P0Q1R2S3T", "01KAXK5M7D8E9F0G1H2J3K4L5M", "01KAXK7Q9R0S1T2U3V4W5X6Y7Z"

# Options as v1.0.1 wrote them (``bean_definition`` of v1.0.1: id, name, the
# mirrored ``ratio``, ``ratio_written``, note, shot_time, profile; the ratios
# per profile were in the bean store, not here).
OPTIONS_1_0_1 = [
    {"id": B1, "name": "Pacandé", "ratio": 2.7, "ratio_written": 2.7, "note": None,
     "profile": "allonge"},
    {"id": B2, "name": "Kenia", "ratio": 2.2, "ratio_written": 2.2, "note": "fruity",
     "shot_time": 28.0},
]
STATES_1_0_1 = {
    B1: {"ratios": {"standard": 2.7, "allonge": 5.0}, "profile": "allonge", "base": 2.7},
    B2: {"ratios": {"standard": 2.2}, "base": 2.2},
}
# 1.1.0b3: id, name, note, shot_time; what older versions left stays.
OPTIONS_1_1_0B3 = [
    {"id": B1, "name": "Pacandé", "note": None, "ratio": 2.7, "profile": "allonge"},
    {"id": B3, "name": "Guji", "note": "x", "shot_time": 31.0},
]


def _seed(hass_storage: dict[str, Any], entry, data: dict[str, Any]) -> None:
    key = BEANS_STORAGE_KEY.format(entry.entry_id)
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": data}


def _file(hass_storage: dict[str, Any], entry) -> dict[str, Any]:
    return hass_storage[BEANS_STORAGE_KEY.format(entry.entry_id)]["data"]


async def _start(hass: HomeAssistant, entry, beans=None) -> _EntryWrites:
    options = dict(OPTIONS)
    if beans is not None:
        options["beans"] = deepcopy(beans)
    hass.config_entries.async_update_entry(entry, options=options, minor_version=4)
    writes = _EntryWrites(hass, entry)
    await _setup(hass, entry)
    return writes


async def _call(hass, service: str, data: dict[str, Any], context=None):
    return await hass.services.async_call(
        "coffee_assistant", service, data, blocking=True, return_response=True,
        context=context,
    )


# --------------------------------------------------------------- takeover


@pytest.mark.parametrize(
    ("options", "states", "names"),
    [
        (OPTIONS_1_0_1, STATES_1_0_1, ["Pacandé", "Kenia"]),
        (OPTIONS_1_1_0B3, {}, ["Pacandé", "Guji"]),
    ],
    ids=["v1.0.1", "1.1.0b3"],
)
async def test_the_beans_are_taken_over_once_and_the_options_stay(
    hass: HomeAssistant, hass_storage, entry, clock, options, states, names
) -> None:
    if states:
        _seed(hass_storage, entry, {"beans": states})
    writes = await _start(hass, entry, options)
    autostop = entry.runtime_data.autostop
    assert [b["name"] for b in autostop.beans] == names
    assert hass.states.get(BEAN).attributes["options"] == names
    # Nothing was written to the config entry; the options keep the old stock.
    assert writes.calls == []
    assert entry.options["beans"] == options
    # The store has them now, with every old value (D348) and the old states.
    assert autostop.bean_definitions == options
    await _flush(hass, entry)
    assert _file(hass_storage, entry) == {"beans": states, "definitions": options}


async def test_a_fresh_install_without_beans_has_none_and_writes_nothing(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    writes = await _start(hass, entry)
    assert entry.runtime_data.autostop.beans == [] and writes.calls == []
    await _flush(hass, entry)
    assert BEANS_STORAGE_KEY.format(entry.entry_id) not in hass_storage


async def test_the_store_wins_after_the_takeover(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    """D402: the options are not read again; a bean in them that the store does
    not have does not come back, a deleted one stays deleted."""
    await _start(hass, entry, OPTIONS_1_0_1)
    await _call(hass, "delete_bean", {"name": "Kenia"})
    await _restart(hass, entry)
    # Someone puts beans into the options (a restored backup, an older
    # version): the store decides.
    hass.config_entries.async_update_entry(
        entry,
        options={**entry.options, "beans": [*OPTIONS_1_0_1, *OPTIONS_1_1_0B3[1:]]},
    )
    await _setup(hass, entry)
    assert [b["name"] for b in entry.runtime_data.autostop.beans] == ["Pacandé"]
    assert hass.states.get(BEAN).attributes["options"] == ["Pacandé"]
    # An options change while running does not bring them back either.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "idle_timeout": 300}
    )
    await hass.async_block_till_done()
    assert [b["name"] for b in entry.runtime_data.autostop.beans] == ["Pacandé"]


@pytest.mark.parametrize("definitions", [[], [{"id": B3, "name": "Guji"}]], ids=["empty", "one"])
async def test_a_definitions_key_decides_even_when_it_is_empty(
    hass: HomeAssistant, hass_storage, entry, clock, definitions
) -> None:
    """D401: the key is there (also ``[]``): the store decides, the beans of
    the options are not taken over."""
    _seed(hass_storage, entry, {"beans": {}, "definitions": definitions})
    await _start(hass, entry, OPTIONS_1_0_1)
    assert entry.runtime_data.autostop.bean_definitions == definitions
    assert [b["name"] for b in entry.runtime_data.autostop.beans] == [
        d["name"] for d in definitions
    ]


async def test_all_beans_deleted_and_a_restart_leave_no_beans(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    await _start(hass, entry, OPTIONS_1_0_1)
    for name in ("Pacandé", "Kenia"):
        await _call(hass, "delete_bean", {"name": name})
    await _restart(hass, entry)
    assert _file(hass_storage, entry)["definitions"] == []
    await _setup(hass, entry)
    assert entry.runtime_data.autostop.beans == []
    assert hass.states.get(BEAN).attributes["options"] == ["none"]
    assert entry.options["beans"] == OPTIONS_1_0_1  # the old stock, never read again


async def test_the_states_of_beans_the_store_does_not_define_are_dropped_at_the_start(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    ghost = "01KAXK0000000000000000GHOST"
    _seed(hass_storage, entry, {
        "beans": {B3: {"shot_time": 30.0, "shot_time_base": 0.0}, ghost: {"shot_time": 20.0}},
        "definitions": [{"id": B3, "name": "Guji"}],
    })
    await _start(hass, entry)
    assert ghost not in entry.runtime_data.autostop.bean_states
    await _flush(hass, entry)
    assert set(_file(hass_storage, entry)["beans"]) == {B3}


async def test_old_values_stay_in_the_store_through_edits(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    """D348: edited in the options flow, a bean keeps its ratio/profile values."""
    await _start(hass, entry, OPTIONS_1_0_1)
    result = await _options_step(hass, entry, "edit_bean")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"id": B1}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Pacandé 2", "note": "new"}
    )
    assert result["type"] == "create_entry"
    await _flush(hass, entry)
    first = _file(hass_storage, entry)["definitions"][0]
    assert first == {**OPTIONS_1_0_1[0], "name": "Pacandé 2", "note": "new"}
    assert _file(hass_storage, entry)["beans"] == {}  # states of kept beans only


# ------------------------------------------------- no write to the options


class _Spy:
    """Every ``async_update_entry`` on the entry with its options, and the
    options at the time."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        self.calls: list[dict[str, Any]] = []
        self.before = deepcopy(dict(entry.options))
        orig = hass.config_entries.async_update_entry

        def _count(e, **kwargs):
            if e is entry:
                self.calls.append(kwargs)
            return orig(e, **kwargs)

        hass.config_entries.async_update_entry = _count  # type: ignore[method-assign]

    def option_writes(self, entry) -> list[dict[str, Any]]:
        """Calls that changed the options."""
        return [c for c in self.calls if "options" in c and dict(c["options"]) != self.before]


async def test_services_never_call_async_update_entry(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    await _start(hass, entry)
    spy = _Spy(hass, entry)
    added = await _call(hass, "add_bean", {"name": "Kenya", "note": "x", "shot_time": 30})
    await _call(hass, "add_bean", {"name": "Guji", "activate": False, "ratio": 2.0})
    await _call(hass, "delete_bean", {"bean_id": added["bean_id"]})
    await _call(hass, "delete_bean", {"active": True})
    assert spy.calls == [] and "beans" not in entry.options
    assert [b["name"] for b in entry.runtime_data.autostop.beans] == []


async def test_the_options_flow_beans_change_only_the_store(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    await _start(hass, entry)
    spy = _Spy(hass, entry)
    ids = []
    for step, bean in (("add_bean", {"name": "Ethiopia", "note": "washed"}),
                       ("add_bean", {"name": "Kenya"})):
        result = await _options_step(hass, entry, step)
        result = await hass.config_entries.options.async_configure(result["flow_id"], bean)
        assert result["type"] == "create_entry"
    ids = [b["id"] for b in entry.runtime_data.autostop.beans]
    result = await _options_step(hass, entry, "edit_bean")
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"id": ids[0]})
    await hass.config_entries.options.async_configure(result["flow_id"], {"name": "Ethiopia 2"})
    result = await _options_step(hass, entry, "delete_bean")
    await hass.config_entries.options.async_configure(result["flow_id"], {"id": ids[1]})
    await hass.async_block_till_done()
    assert [b["name"] for b in entry.runtime_data.autostop.beans] == ["Ethiopia 2"]
    # Counting the calls that change the options: none. (HA's own options-flow
    # manager still calls ``async_update_entry`` once per saved flow with the
    # unchanged options; that is a no-op and no write of ours.)
    assert spy.option_writes(entry) == []
    assert all(dict(c["options"]) == spy.before for c in spy.calls)
    assert "beans" not in entry.options


async def test_the_options_flow_does_not_touch_the_beans_in_the_options(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    """The flow's own options (detection) are still written; the old stock of
    beans in the options stays as it is."""
    await _start(hass, entry, OPTIONS_1_0_1)
    result = await _options_step(hass, entry, "add_bean")
    await hass.config_entries.options.async_configure(result["flow_id"], {"name": "New"})
    await hass.async_block_till_done()
    assert entry.options["beans"] == OPTIONS_1_0_1
    assert [b["name"] for b in entry.runtime_data.autostop.beans] == ["Pacandé", "Kenia", "New"]


async def test_the_bean_steps_are_not_offered_and_abort_at_their_start_when_not_loaded(
    hass: HomeAssistant, entry
) -> None:
    """R5-6: not loaded, the menu has no bean entries and a bean step (called
    all the same) aborts when it begins, not after the form was filled."""
    hass.config_entries.async_update_entry(entry, options=dict(OPTIONS))
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["menu_options"] == ["scale", "detection", "grind", "pressure"]
    flow = hass.config_entries.options._progress[result["flow_id"]]  # noqa: SLF001
    for step in (flow.async_step_add_bean, flow.async_step_edit_bean,
                 flow.async_step_edit_bean_details, flow.async_step_delete_bean):
        result = await step()
        assert result["type"] == "abort" and result["reason"] == "not_loaded", step


async def test_the_bean_menu_is_offered_when_loaded(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    await _start(hass, entry, OPTIONS_1_0_1)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["menu_options"] == [
        "scale", "detection", "grind", "pressure", "add_bean", "edit_bean", "delete_bean",
    ]


# ----------------------------------------------------------- every user


async def test_a_non_admin_user_can_call_the_bean_services(
    hass: HomeAssistant, hass_storage, entry, clock, hass_read_only_user
) -> None:
    await _start(hass, entry)
    assert not hass_read_only_user.is_admin
    context = Context(user_id=hass_read_only_user.id)
    # The context counts: a service registered for admins refuses this user.
    async def _noop(call: ServiceCall) -> None:
        return None

    from homeassistant.helpers.service import async_register_admin_service

    async_register_admin_service(hass, "coffee_assistant_test", "admin", _noop)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "coffee_assistant_test", "admin", {}, blocking=True, context=context
        )
    # The bean services answer as for anyone.
    added = await _call(hass, "add_bean", {"name": "Kenya"}, context)
    assert added["name"] == "Kenya"
    await _call(hass, "delete_bean", {"bean_id": added["bean_id"]}, context)
    assert entry.runtime_data.autostop.beans == []


# ------------------------------------------------ reload, restart, delete


async def test_reload_and_restart_keep_the_beans(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    await _start(hass, entry, OPTIONS_1_0_1)
    await _call(hass, "add_bean", {"name": "Kenya", "note": "n", "shot_time": 29})
    await _call(hass, "delete_bean", {"name": "Pacandé"})
    expected = ["Kenia", "Kenya"]
    # Reload (unload flushes the store).
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(BEAN).attributes["options"] == expected
    assert _state(hass, BEAN) == "Kenya"
    # Restart: the pending save is written by the unload; the options still
    # hold the old stock with the deleted bean.
    await _restart(hass, entry)
    await _setup(hass, entry)
    assert hass.states.get(BEAN).attributes["options"] == expected
    assert [b["id"] for b in entry.options["beans"]] == [B1, B2]
    assert entry.runtime_data.autostop.beans[1]["shot_time"] == 29.0


async def test_deleting_the_active_bean_activates_the_newest(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    await _start(hass, entry)
    await _call(hass, "add_bean", {"name": "A"})
    await _call(hass, "add_bean", {"name": "B", "activate": False})
    await _call(hass, "add_bean", {"name": "C", "activate": False})
    assert _state(hass, BEAN) == "A"
    await _call(hass, "delete_bean", {"active": True})
    assert _state(hass, BEAN) == "C"  # the newest remaining
    await _call(hass, "delete_bean", {"name": "C"})
    await _call(hass, "delete_bean", {"name": "B"})
    assert _state(hass, BEAN) == "none"
    assert hass.states.get(BEAN).attributes["options"] == ["none"]


async def test_diagnostics_show_the_beans_of_the_store(
    hass: HomeAssistant, hass_storage, entry, clock
) -> None:
    from custom_components.coffee_assistant.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    await _start(hass, entry)
    await _call(hass, "add_bean", {"name": "Kenya", "note": "x"})
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert [(b["name"], b["note"]) for b in diag["beans"]] == [("Kenya", "x")]
    assert "beans" not in diag["entry"]["options"]
    assert "beans_legacy_options" not in diag["entry"]


# --------------------------------------------------------------- static


def test_no_code_writes_the_config_entry() -> None:
    """D400: not one ``async_update_entry`` in the integration (the review's
    point), and no migration or definition code needs one."""
    root = Path(__file__).resolve().parent.parent / "custom_components" / "coffee_assistant"
    hits = [
        f"{p.name}:{n}"
        for p in sorted(root.glob("*.py"))
        for n, line in enumerate(p.read_text().splitlines(), 1)
        if "async_update_entry" in line and not line.lstrip().startswith("#")
    ]
    assert hits == []
