"""The device's flow feed-forward is a mirror of ``flow_model.FlowParams.power_for``: the committed
reference file is what the Python model makes (the native test compares the C++ code with it), and
the device numbers are exactly ``FlowParams.device_values()``."""

from __future__ import annotations

import importlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
ESPHOME_TESTS = ROOT / "esphome" / "tests"


def test_flow_reference_is_what_the_python_model_makes() -> None:
    sys.path.insert(0, str(ESPHOME_TESTS))
    try:
        gen = importlib.import_module("gen_flow_reference")
    finally:
        sys.path.remove(str(ESPHOME_TESTS))
    assert gen.trace() == (ESPHOME_TESTS / "flow_reference.txt").read_text()


def test_the_device_keys_map_to_the_numbers_of_the_component() -> None:
    from custom_components.coffee_assistant import const
    from custom_components.coffee_assistant.flow_model import FlowParams

    values = FlowParams(a=8.0).device_values()
    assert set(values) == set(const.PRESSURE_DEVICE_FLOW_KEYS)
    object_ids = {oid for oid, *_ in const.PRESSURE_DEVICE_FLOW_PARAMS}
    assert set(const.PRESSURE_DEVICE_FLOW_KEYS.values()) == object_ids
    assert set(const.PRESSURE_DEVICE_FLOW_LEVELS) <= object_ids
