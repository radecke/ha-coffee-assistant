"""Every exception text exists in the right shape, in every language file.

Home Assistant reads ``exceptions.<key>.message``; a bare string there (it
was the case for three keys in 1.0.0b1) makes ``str(error)`` fall back to the
key name or crash the lookup. Also: every translation key the code raises
with exists (a missing key shows the user the raw key)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).parent.parent / "custom_components" / "coffee_assistant"
FILES = ["strings.json", "translations/en.json", "translations/de.json"]
# Callees that take a translation key as their first argument.
KEY_CALLEES = {"_scale_error", "_bean_error", "RecipeError", "LibraryError", "BeanError"}
KEY_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")


def _exceptions(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))["exceptions"]


def _used_keys() -> set[str]:
    """Translation keys of every raise in the integration (static scan:
    ``translation_key="..."`` next to a ``translation_domain``, and the
    helpers that take the key as their first argument)."""
    keys: set[str] = set()
    for path in ROOT.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            kwargs = {k.arg: k.value for k in node.keywords if k.arg}
            if "translation_domain" in kwargs:
                value = kwargs.get("translation_key")
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    keys.add(value.value)
                elif isinstance(value, ast.IfExp):
                    for branch in (value.body, value.orelse):
                        if isinstance(branch, ast.Constant):
                            keys.add(branch.value)
            callee = node.func
            name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", "")
            if name in KEY_CALLEES and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    if KEY_RE.match(first.value):
                        keys.add(first.value)
    return keys


@pytest.mark.parametrize("name", FILES)
def test_every_exception_has_a_message(name: str) -> None:
    broken = [
        key
        for key, value in _exceptions(name).items()
        if not (
            isinstance(value, dict)
            and isinstance(value.get("message"), str)
            and value["message"]
        )
    ]
    assert broken == [], f"{name}: exceptions without a message: {broken}"


@pytest.mark.parametrize("name", FILES)
def test_every_raised_key_exists(name: str) -> None:
    used = _used_keys()
    # The scan must see the keys of this round's fix, or it scans nothing.
    assert {"brew_start_no_weight", "tare_not_supported", "no_brew"} <= used
    missing = sorted(used - set(_exceptions(name)))
    assert missing == [], f"{name}: keys raised in code but not defined: {missing}"


@pytest.mark.parametrize(("name", "word"), [
    ("strings.json", "timer"),
    ("translations/en.json", "timer"),
    ("translations/de.json", "Timer"),
])
def test_no_weight_text_names_the_paused_scale_timer(name: str, word: str) -> None:
    """A scale with a paused timer (DiFluid) sends no weight: the refusal
    says how to get out of it."""
    text = _exceptions(name)["brew_start_no_weight"]["message"]
    assert word in text and ("reset" in text or "zurücksetzen" in text)
