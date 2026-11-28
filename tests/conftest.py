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
