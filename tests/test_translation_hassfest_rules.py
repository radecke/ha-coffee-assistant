"""Translation strings must pass the hassfest string rules.

Source: home-assistant/core, script/hassfest/translations.py,
validate_translation_value (the regexes are copied word for word), and
homeassistant.helpers.config_validation.string_with_no_html. The rules apply to
strings.json and every translations/*.json file, all keys, recursively:
- RE_COMBINED_REFERENCE: "the string should not contain combined translations".
  A link text such as "[flow at 100 %](url)" contains "%]" followed by text.
- RE_URL: "the string should not contain URLs" (use description placeholders).
  hassfest allows URLs only in the description of "preview_features", which
  this integration does not use, so no string here may contain a URL.
- RE_PLACEHOLDER_IN_SINGLE_QUOTES: no placeholder in single quotes.
- no HTML (string_with_no_html), no leading or trailing spaces, and every
  placeholder is a valid identifier (validate_placeholders).
"""

from __future__ import annotations

import json
import re
import string
from pathlib import Path

RE_COMBINED_REFERENCE = re.compile(r"(.+\[%)|(%\].+)")

RE_HTML = re.compile(r"<[a-z].*?>", re.IGNORECASE)  # cv.string_with_no_html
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


def _bad(check):
    assert FILES[0].exists()
    assert len(FILES) >= 3
    bad = []
    for file in FILES:
        data = json.loads(file.read_text(encoding="utf-8"))
        bad += [f"{file.name}:{p}" for p, s in _walk(data) if check(s)]
    return bad


def test_no_combined_reference():
    bad = _bad(RE_COMBINED_REFERENCE.search)
    assert not bad, f"combined translation reference at {bad}"


def test_no_url_in_translations():
    bad = _bad(RE_URL.search)
    assert not bad, f"URL in translation string at {bad}"


def test_no_placeholder_in_single_quotes():
    bad = _bad(RE_PLACEHOLDER_IN_SINGLE_QUOTES.search)
    assert not bad, f"placeholder in single quotes at {bad}"


def test_no_html():
    bad = _bad(RE_HTML.search)
    assert not bad, f"HTML in translation string at {bad}"


def test_no_leading_or_trailing_spaces():
    bad = _bad(lambda s: s != s.strip())
    assert not bad, f"leading or trailing spaces at {bad}"


def _has_invalid_placeholder(value: str) -> bool:
    return any(
        field and not field.isidentifier()
        for _, field, _, _ in string.Formatter().parse(value)
    )


def test_placeholders_are_valid_identifiers():
    bad = _bad(_has_invalid_placeholder)
    assert not bad, f"placeholder is not a valid identifier at {bad}"
