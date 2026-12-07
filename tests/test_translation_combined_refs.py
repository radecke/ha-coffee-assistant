"""Translation strings must not look like combined translation references.

hassfest rejects any string that matches RE_COMBINED_REFERENCE
("the string should not contain combined translations").
The regex is copied word for word from home-assistant/core,
script/hassfest/translations.py (RE_COMBINED_REFERENCE).
A link text such as "[flow at 100 %](url)" contains "%]" followed by
text and so matches.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

RE_COMBINED_REFERENCE = re.compile(r"(.+\[%)|(%\].+)")

COMPONENT = Path(__file__).parent.parent / "custom_components" / "coffee_assistant"
FILES = [COMPONENT / "strings.json", *sorted((COMPONENT / "translations").glob("*.json"))]


def _walk(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, f"{path}.{key}" if path else key)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, f"{path}[{index}]")
    elif isinstance(node, str):
        yield path, node


def test_no_combined_reference():
    assert FILES[0].exists()
    assert len(FILES) >= 3
    bad = []
    for file in FILES:
        data = json.loads(file.read_text(encoding="utf-8"))
        bad += [
            f"{file.name}:{p}" for p, s in _walk(data) if RE_COMBINED_REFERENCE.search(s)
        ]
    assert not bad, f"combined translation reference at {bad}"
