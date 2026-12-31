"""The ESPHome pump component (esphome/components/psm_pump) and its contract with the integration.

* Device mode contract (ADR 0072, decisions D31/D32): the component's five entities carry
  fixed names; ESPHome derives the object ID from the name, so the names are the contract.
  The list lives once in the component schema (``PRESSURE_DEVICE_ENTITIES`` in
  ``esphome/components/psm_pump/__init__.py``); this test compares it with the
  integration's constant ``const.PRESSURE_DEVICE_OBJECT_IDS`` (same IDs, same order).
* The native plant model of the controller test is a port of ``tests/sim/pressure_sim.py``;
  the committed Python trace must still be what the Python model produces.
* The native controller is compared step by step with the integration's controller
  (``pressure_model.py``): the committed trace must still be what the Python controller makes.
* The native controller tests (``esphome/tests/run_tests.sh``, g++) pass.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMPONENT_INIT = ROOT / "esphome" / "components" / "psm_pump" / "__init__.py"
ESPHOME_TESTS = ROOT / "esphome" / "tests"


def snake_case(value: str) -> str:
    """ESPHome 2026.11.2 ``esphome/helpers.py`` ``snake_case`` (same as ``str_snake_case`` in helpers.cpp)."""
    return value.replace(" ", "_").lower()


_DISALLOWED_CHARS = re.compile(r"[^a-zA-Z0-9-_]")


def sanitize(value: str) -> str:
    """ESPHome 2026.11.2 ``esphome/helpers.py`` ``sanitize`` (same as ``str_sanitize`` in helpers.cpp)."""
    return _DISALLOWED_CHARS.sub("_", value)


def _component_entities() -> tuple[tuple[str, str], ...]:
    tree = ast.parse(COMPONENT_INIT.read_text())
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "PRESSURE_DEVICE_ENTITIES" for t in node.targets)
        ):
            return tuple(ast.literal_eval(node.value))
    raise AssertionError("PRESSURE_DEVICE_ENTITIES not found in the component schema")


def test_component_ids_follow_from_the_fixed_names() -> None:
    entities = _component_entities()
    assert len(entities) == 5
    for object_id, name in entities:
        assert sanitize(snake_case(name)) == object_id, (object_id, name)
    assert [i for i, _ in entities] == [
        "pump_mode",
        "target_pressure",
        "pressure_cap",
        "pressure",
        "controller_power",
    ]


def test_component_ids_equal_the_integration_constant() -> None:
    const = importlib.import_module("custom_components.coffee_assistant.const")
    ids = getattr(const, "PRESSURE_DEVICE_OBJECT_IDS", None)
    if ids is None:
        pytest.skip("const.PRESSURE_DEVICE_OBJECT_IDS does not exist on this branch yet (T1 adds it)")
    assert tuple(ids) == tuple(i for i, _ in _component_entities())


def test_plant_reference_is_what_the_python_model_makes() -> None:
    sys.path.insert(0, str(ESPHOME_TESTS))
    try:
        gen = importlib.import_module("gen_plant_reference")
    finally:
        sys.path.remove(str(ESPHOME_TESTS))
    assert gen.trace() == (ESPHOME_TESTS / "plant_reference.txt").read_text()


def test_component_converts_times_without_truncating() -> None:
    """``TimePeriodMilliseconds.total_seconds`` is whole seconds (150 ms gives 0): use milliseconds / 1000."""
    assert "total_seconds" not in COMPONENT_INIT.read_text()


def test_controller_reference_is_what_the_python_controller_makes() -> None:
    sys.path.insert(0, str(ESPHOME_TESTS))
    try:
        gen = importlib.import_module("gen_controller_reference")
    finally:
        sys.path.remove(str(ESPHOME_TESTS))
    assert gen.trace() == (ESPHOME_TESTS / "controller_reference.txt").read_text()


def test_native_controller_tests_pass() -> None:
    if shutil.which("g++") is None:
        pytest.skip("g++ not available")
    done = subprocess.run(
        ["sh", str(ESPHOME_TESTS / "run_tests.sh")], capture_output=True, text=True, check=False, timeout=300
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    assert "ALL PASSED" in done.stdout


def test_the_optional_step_button_follows_from_its_fixed_name() -> None:
    """1.4.0b4: the sixth entity (button ``Pressure step``, optional for the integration)."""
    tree = ast.parse(COMPONENT_INIT.read_text())
    entity = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "PRESSURE_STEP_ENTITY" for t in node.targets)
    )
    const = importlib.import_module("custom_components.coffee_assistant.const")
    assert sanitize(snake_case(entity[1])) == entity[0]
    assert (const.PRESSURE_DEVICE_STEP_OBJECT_ID, const.PRESSURE_DEVICE_STEP_NAME) == tuple(entity)


def test_the_optional_max_pressure_number_follows_from_its_fixed_name() -> None:
    """1.4.0b5: the seventh entity (number ``Max pressure``, optional for the integration)."""
    tree = ast.parse(COMPONENT_INIT.read_text())
    entity = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "MAX_PRESSURE_ENTITY" for t in node.targets)
    )
    const = importlib.import_module("custom_components.coffee_assistant.const")
    assert sanitize(snake_case(entity[1])) == entity[0]
    assert (const.PRESSURE_DEVICE_MAX_OBJECT_ID, const.PRESSURE_DEVICE_MAX_NAME) == tuple(entity)


def _component_assignment(name: str) -> Any:
    tree = ast.parse(COMPONENT_INIT.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the component schema")


def test_the_flow_numbers_equal_the_integration_constants() -> None:
    """1.5.0: ``Target flow`` and the eight model parameters (object id, name, min, max, step; the
    unit is only in the component) and the mode options."""
    const = importlib.import_module("custom_components.coffee_assistant.const")
    target = _component_assignment("FLOW_TARGET_ENTITY")
    params = _component_assignment("FLOW_PARAM_ENTITIES")
    without_unit = lambda row: (row[0], row[1], *row[3:])  # noqa: E731
    assert without_unit(target) == tuple(const.PRESSURE_DEVICE_FLOW_TARGET)
    assert tuple(without_unit(row) for row in params) == tuple(const.PRESSURE_DEVICE_FLOW_PARAMS)
    assert len(params) == 8
    for row in (target, *params):
        assert sanitize(snake_case(row[1])) == row[0], row
    assert const.PRESSURE_DEVICE_FLOW_PLATFORM == "number"
    assert _component_assignment("PUMP_MODE_OPTIONS") == ["power", "pressure", "cap", "flow"]


def test_the_flow_ranges_equal_the_native_parameter_spec() -> None:
    """The min/max rows of ``FLOW_PARAM_SPEC`` (order of ``FlowParam``) are those of the numbers."""
    logic = (ROOT / "esphome" / "components" / "psm_pump" / "pump_logic.h").read_text()
    block = logic[logic.index("FLOW_PARAM_SPEC[FLOW_PARAM_COUNT]"):]
    block = block[:block.index("};")]
    rows = re.findall(r"\{\s*(-?[\d.]+)f,\s*(-?[\d.]+)f,\s*-?[\d.]+f\s*\},\s*//\s*(\w+)", block)
    assert [name for _, _, name in rows] == ["A", "B", "GAMMA", "F_MODEL", "F_PUMP", "LEVEL_LO", "LEVEL_HI", "LEVEL_VLO"]
    params = _component_assignment("FLOW_PARAM_ENTITIES")
    assert [(float(lo), float(hi)) for lo, hi, _ in rows] == [(row[3], row[4]) for row in params]


def _component_value(name: str) -> Any:
    tree = ast.parse(COMPONENT_INIT.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the component schema")


def test_the_drive_and_cap_free_numbers_match_the_integration() -> None:
    """1.7.0 (decision 0094): the three optional numbers, with the same names and ranges."""
    const = importlib.import_module("custom_components.coffee_assistant.const")
    for ours, theirs in (("FLOW_DRIVE_ENTITY", const.PRESSURE_DEVICE_DRIVE),
                         ("FLOW_DRIVE_WATER_ENTITY", const.PRESSURE_DEVICE_DRIVE_WATER),
                         ("CAP_FREE_ENTITY", const.PRESSURE_DEVICE_CAP_FREE)):
        oid, name, _unit, low, high, step = _component_value(ours)
        assert (oid, name, low, high, step) == theirs
        assert sanitize(snake_case(name)) == oid


def test_drive_reference_is_what_the_python_code_makes() -> None:
    sys.path.insert(0, str(ESPHOME_TESTS))
    gen = importlib.import_module("gen_drive_reference")
    assert gen.trace() == (ESPHOME_TESTS / "drive_reference.txt").read_text()
