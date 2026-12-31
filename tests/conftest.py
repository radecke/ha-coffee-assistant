"""Fixtures for the Home Assistant tests.

Home Assistant test helpers: ``pytest-homeassistant-custom-component`` up to
HA 2026.10, ``pytest-homeassistant`` from 2026.11. Install only ONE of them per
venv (they register overlapping plugins).
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:  # plain ``python3 tests/<file>.py`` never imports this file
    import pytest_homeassistant_custom_component  # noqa: F401
except ImportError:  # pragma: no cover
    try:
        # Home Assistant 2026.11+: the helpers ship as ``pytest-homeassistant``
        # (same API); the tests import them under the old name.
        import pytest_homeassistant
        import pytest_homeassistant.common
    except ImportError:
        HAS_HA = False
    else:
        sys.modules["pytest_homeassistant_custom_component"] = pytest_homeassistant
        sys.modules["pytest_homeassistant_custom_component.common"] = (
            pytest_homeassistant.common
        )
        HAS_HA = True
else:
    HAS_HA = True


def pytest_configure(config: pytest.Config) -> None:
    """Fail loudly without a test package (the HA tests would only be skipped)."""
    if not HAS_HA:
        raise pytest.UsageError(
            "No Home Assistant test package installed: install "
            "pytest-homeassistant-custom-component (HA <= 2026.10) or "
            "pytest-homeassistant (HA >= 2026.11), matching the HA version."
        )


if HAS_HA:

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(enable_custom_integrations):
        """Load custom_components/ in every HA test."""
        yield

    @pytest.fixture(autouse=True)
    def frontend_loaded(request: pytest.FixtureRequest) -> None:
        """The integration depends on ``panel_custom`` (the sidebar entry); the
        frontend itself needs the built web app, which the test packages do not
        ship. Both count as set up: registering a panel needs nothing else."""
        if "hass" in request.fixturenames:
            components = request.getfixturevalue("hass").config.components
            components.add("frontend")
            components.add("panel_custom")


class Clock:
    """Replaces ``time`` in the station."""

    def __init__(self) -> None:
        self.t = 1_700_000_000.0

    def time(self) -> float:
        return self.t

    def monotonic(self) -> float:
        # The brew clock (station._now) compares both: one test clock
        # means no wall clock step.
        return self.t


class SwitchClock:
    """Replaces ``time`` in the auto-stop (machine switch latency measurement).

    A fake plug advances ``t`` by its latency before it reports ``off``.
    """

    def __init__(self) -> None:
        self.t = 1000.0

    def monotonic(self) -> float:
        return self.t


# The fake scale's provider is registered under this device id (any string
# works for the source; tests that replace the options keep the scale source
# by starting from ``OPTIONS`` in test_integration).
PROVIDER_DEVICE = "fake_scale_device"


if HAS_HA:
    from collections.abc import Generator
    from unittest.mock import patch

    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from homeassistant.core import HomeAssistant

    from custom_components.coffee_assistant import autostop as autostop_mod
    from custom_components.coffee_assistant import station as station_mod
    from custom_components.coffee_assistant.const import (
        CONF_PROVIDER_DEVICE,
        CONF_SCALE_MODE,
        DOMAIN,
        SCALE_MODE_PROVIDER,
        SCALE_SOURCE_KEYS,
    )
    from fakes import FakeProvider, register_provider

    @pytest.fixture(autouse=True)
    def switch_clock() -> Generator[SwitchClock]:
        """Controlled monotonic clock for the switch latency measurement."""
        c = SwitchClock()
        with patch.object(autostop_mod, "time", c):
            yield c

    @pytest.fixture
    def clock() -> Generator[Clock]:
        """Controlled clock for the station (epoch seconds)."""
        c = Clock()
        with patch.object(station_mod, "time", c):
            yield c

    @pytest.fixture(autouse=True)
    def keep_scale_source() -> Generator[None]:
        """Tests written against b9 replace the options wholesale (b9 had no
        scale source in them): the station's scale source is kept, like the
        options flow keeps it."""
        from homeassistant.config_entries import ConfigEntries

        original = ConfigEntries.async_update_entry

        def _update(self, entry, *args, **kwargs):
            options = kwargs.get("options")
            if (
                entry.domain == DOMAIN
                and options is not None
                and CONF_SCALE_MODE not in options
                and CONF_SCALE_MODE in entry.options
            ):
                kwargs["options"] = {
                    **{k: v for k, v in entry.options.items() if k in SCALE_SOURCE_KEYS},
                    **options,
                }
            return original(self, entry, *args, **kwargs)

        with patch.object(ConfigEntries, "async_update_entry", _update):
            yield

    @pytest.fixture
    def provider(hass: HomeAssistant) -> FakeProvider:
        """The fake scale's provider (DiFluid-like, contract 1.0), registered."""
        p = FakeProvider()
        register_provider(hass, PROVIDER_DEVICE, p)
        return p

    @pytest.fixture
    def entry(hass: HomeAssistant, provider: FakeProvider) -> MockConfigEntry:
        """A station on the fake provider."""
        e = MockConfigEntry(
            domain=DOMAIN,
            title="Microbalance",
            options={
                CONF_SCALE_MODE: SCALE_MODE_PROVIDER,
                CONF_PROVIDER_DEVICE: PROVIDER_DEVICE,
            },
        )
        e.add_to_hass(hass)
        return e


def stored_brews(hass_storage: dict, entry_id: str) -> dict:
    """The brew history as stored (index files and state, 1.6.0)."""
    state = hass_storage[f"coffee_assistant.brew_state.{entry_id}"]["data"]
    rows = []
    for month in state["months"]:
        key = f"coffee_assistant.brew_index.{entry_id}.{month}"
        rows += hass_storage[key]["data"]["brews"] if key in hass_storage else []
    return {**state, "brews": rows}
