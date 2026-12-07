"""Translation strings must pass three hassfest string rules.

The regexes are copied word for word from home-assistant/core,
script/hassfest/translations.py (validate_translation_value):
- RE_COMBINED_REFERENCE: "the string should not contain combined translations".
  A link text such as "[flow at 100 %](url)" contains "%]" followed by text.
- RE_URL: "the string should not contain URLs" (use description placeholders).
  hassfest allows URLs only in the description of "preview_features", which
  this integration does not use, so no string here may contain a URL.
- RE_PLACEHOLDER_IN_SINGLE_QUOTES: no placeholder in single quotes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

RE_COMBINED_REFERENCE = re.compile(r"(.+\[%)|(%\].+)")

RE_PLACEHOLDER_IN_SINGLE_QUOTES = re.compile(r"'{\w+}'")
RE_URL = re.compile(
    r"(((ftp|ftps|scp|http|https|mqtt|mqtts|socket|socks5):\/\/|www\.)"
    r"[a-z0-9]+([\-\.]{1}[a-z0-9]+)*\.[a-z]{2,5}(:[0-9]{1,5})?(\/.*)?)",
    re.IGNORECASE,
)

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


def _bad(regex):
    assert FILES[0].exists()
    assert len(FILES) >= 3
    bad = []
    for file in FILES:
        data = json.loads(file.read_text(encoding="utf-8"))
        bad += [f"{file.name}:{p}" for p, s in _walk(data) if regex.search(s)]
    return bad


def test_no_combined_reference():
    bad = _bad(RE_COMBINED_REFERENCE)
    assert not bad, f"combined translation reference at {bad}"


def test_no_url_in_translations():
    bad = _bad(RE_URL)
    assert not bad, f"URL in translation string at {bad}"


def test_no_placeholder_in_single_quotes():
    bad = _bad(RE_PLACEHOLDER_IN_SINGLE_QUOTES)
    assert not bad, f"placeholder in single quotes at {bad}"
