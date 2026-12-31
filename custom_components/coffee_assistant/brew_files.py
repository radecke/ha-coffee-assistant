"""The files of the brew history (decision D1): a small state file, one index
file per month, the profile versions, and one curve file per brew.

Curves are split off so that a new brew or a rating rewrites one month of
rows, never all curves. The 1.2 store of earlier versions is only read.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
import hashlib
import logging
from pathlib import Path
import re
import shutil
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import STORAGE_DIR, Store
from homeassistant.util import json as json_util
from homeassistant.util.file import WriteError

from .const import (
    BREW_CURVES_KEY,
    BREW_INDEX_KEY,
    BREW_PROFILES_KEY,
    BREW_STATE_KEY,
    BREW_STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

# A brew id is part of a file name.
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MONTH = re.compile(r"^\d{4}-\d{2}")
UNKNOWN_MONTH = "0000-00"
CURVE_KEYS = ("profile", "pressure")


def month_of(brew: dict[str, Any]) -> str:
    """The index file a brew belongs to."""
    start = brew.get("start")
    match = _MONTH.match(start) if isinstance(start, str) else None
    return match.group(0) if match else UNKNOWN_MONTH


def split_curves(brew: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(row, curves) of a brew; the row keeps the point counts."""
    row = {k: v for k, v in brew.items() if k not in CURVE_KEYS}
    curves: dict[str, Any] = {}
    if "profile" in brew:
        profile = brew["profile"]
        curves["profile"] = profile
        row["points"] = len(profile) if isinstance(profile, list) else 0
    if "pressure" in brew:
        pressure = brew["pressure"]
        curves["pressure"] = pressure
        row["pressure_points"] = len(pressure) if isinstance(pressure, list) else 0
    throttle = row.get("throttle")
    if isinstance(throttle, dict) and "power_measured" in throttle:
        curves["power_measured"] = throttle["power_measured"]
        row["throttle"] = {k: v for k, v in throttle.items() if k != "power_measured"}
    return row, curves


def merge_curves(row: dict[str, Any], curves: dict[str, Any] | None) -> dict[str, Any]:
    """The whole brew: the row with its curves back (no curves: an empty
    profile and ``curves_missing``). A new dict."""
    brew = {k: v for k, v in row.items() if k not in ("points", "pressure_points")}
    if curves is None:
        brew["profile"] = []
        brew["curves_missing"] = True
        return brew
    brew["profile"] = curves.get("profile") or []
    if "pressure" in curves:
        brew["pressure"] = curves["pressure"]
    if "power_measured" in curves and isinstance(brew.get("throttle"), dict):
        brew["throttle"] = {**brew["throttle"], "power_measured": curves["power_measured"]}
    return brew


class CheckedStore(Store[dict[str, Any]]):
    """A store that says whether its data is on disk. ``Store`` only logs a
    failed write and tells nobody when a delayed one is still running."""

    # The last write failed.
    failed = False
    # Called after each write that reached the disk.
    written: Callable[[], None] | None = None

    def __init__(self, hass: HomeAssistant, version: int, key: str) -> None:
        # Atomic: a crash leaves the old file or the new one, never half.
        super().__init__(hass, version, key, atomic_writes=True)
        self._asked = 0
        self._written = 0

    @property
    def unsaved(self) -> bool:
        """Something asked to be saved is not on disk (scheduled, being
        written or failed). ``async_save`` waits for a running write."""
        return self._written != self._asked

    def async_delay_save(self, data_func, delay: float = 0) -> None:
        self._asked += 1
        super().async_delay_save(data_func, delay)

    async def async_save(self, data: dict[str, Any]) -> None:
        self._asked += 1
        await super().async_save(data)

    async def _async_write_data(self, data: dict) -> None:
        # Taken before the data is built: a later request is not in it.
        asked = self._asked
        try:
            await super()._async_write_data(data)
        except OSError as err:
            # Making the folder fails outside what Store catches and logs.
            self.failed = True
            raise WriteError(err) from err
        except Exception:
            self.failed = True
            raise
        self.failed = False
        self._written = asked
        if self.written is not None:
            self.written()


class BrewFiles:
    """The files of one station."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        on_disk: Callable[[str, str | None], None] = lambda part, key: None,
    ) -> None:
        """``on_disk(part, month)``: the state, profiles or a month was written."""
        self.hass = hass
        self.entry_id = entry_id
        self._on_disk = on_disk
        self.state = CheckedStore(hass, BREW_STORAGE_VERSION, BREW_STATE_KEY.format(entry_id))
        self.profiles = CheckedStore(
            hass, BREW_STORAGE_VERSION, BREW_PROFILES_KEY.format(entry_id)
        )
        self.state.written = lambda: on_disk("state", None)
        self.profiles.written = lambda: on_disk("profiles", None)
        self._months: dict[str, CheckedStore] = {}

    def month(self, month: str) -> CheckedStore:
        """The index store of a month (one instance: it holds a delayed save)."""
        if month not in self._months:
            self._months[month] = CheckedStore(
                self.hass, BREW_STORAGE_VERSION, BREW_INDEX_KEY.format(self.entry_id, month)
            )
            self._months[month].written = lambda: self._on_disk("months", month)
        return self._months[month]

    @property
    def months(self) -> dict[str, CheckedStore]:
        """The index stores in use."""
        return self._months

    def _curves(self, brew_id: str) -> CheckedStore:
        return CheckedStore(
            self.hass, BREW_STORAGE_VERSION, BREW_CURVES_KEY.format(self.entry_id, brew_id)
        )

    async def async_load_curves(self, brew_id: str) -> dict[str, Any] | None:
        """The curves of a brew; None when there are none or unreadable."""
        if not SAFE_ID.match(brew_id):
            return None
        try:
            data = await self._curves(brew_id).async_load()
        except Exception:  # one damaged file never blocks the rest
            _LOGGER.warning("Curves of brew %s cannot be read", brew_id, exc_info=True)
            return None
        return data if isinstance(data, dict) else None

    async def async_save_curves(self, brew_id: str, curves: dict[str, Any]) -> bool:
        """Write the curves of a brew; False if that failed."""
        store = self._curves(brew_id)
        try:
            await store.async_save(curves)
        except Exception:  # the caller keeps the curves
            _LOGGER.debug("Writing the curves of brew %s failed", brew_id, exc_info=True)
            return False
        return not store.failed

    async def async_remove_curves(self, brew_id: str) -> None:
        await self._curves(brew_id).async_remove()

    # ------------------------------------------------------------- disk

    def _dir(self) -> Path:
        return Path(self.hass.config.path(STORAGE_DIR))

    def _curves_dir(self) -> Path:
        return self._dir() / BREW_CURVES_KEY.format(self.entry_id, "")

    async def async_scan(self) -> tuple[set[str], bool]:
        """(months with an index file on disk, whether a file of the history
        was set aside as corrupt)."""
        prefix = BREW_INDEX_KEY.format(self.entry_id, "")
        ours = (prefix, BREW_STATE_KEY.format(self.entry_id))

        def _scan() -> tuple[set[str], bool]:
            months: set[str] = set()
            corrupt = False
            if self._dir().is_dir():
                for path in self._dir().iterdir():
                    if not path.name.startswith(ours):
                        continue
                    if ".corrupt." in path.name:
                        corrupt = True
                    elif path.name.startswith(prefix):
                        if _MONTH.fullmatch(path.name[len(prefix):]):
                            months.add(path.name[len(prefix):])
            return months, corrupt

        return await self.hass.async_add_executor_job(_scan)

    async def async_curve_ids(self) -> set[str]:
        """The brew ids that have a curve file."""

        def _list() -> set[str]:
            folder = self._curves_dir()
            if not folder.is_dir():
                return set()
            return {p.name for p in folder.iterdir() if SAFE_ID.match(p.name)}

        return await self.hass.async_add_executor_job(_list)

    async def async_old_stamp(self, path_key: str) -> list[int] | None:
        """[size, mtime in ns] of the old store's file (None: no file): a
        cheap sign that an earlier version wrote it again."""

        def _stat() -> list[int] | None:
            try:
                found = (self._dir() / path_key).stat()
            except OSError:
                return None
            return [found.st_size, found.st_mtime_ns]

        return await self.hass.async_add_executor_job(_stat)

    async def async_old_digest(self, path_key: str) -> str | None:
        """Hash of the old store's content (None: not readable). A file only
        touched or restored unchanged is no change."""

        def _hash() -> str | None:
            try:
                data = (self._dir() / path_key).read_bytes()
            except OSError:
                return None
            return hashlib.sha1(data, usedforsecurity=False).hexdigest()

        return await self.hass.async_add_executor_job(_hash)

    async def async_read_old(self, path_key: str) -> bool:
        """False when the old store's file exists but cannot be parsed: it
        must not be handed to ``Store``, which would rename it."""

        def _check() -> bool:
            path = self._dir() / path_key
            if not path.is_file():
                return True
            try:
                json_util.load_json(str(path))
            except Exception:  # noqa: BLE001
                return False
            return True

        return await self.hass.async_add_executor_job(_check)

    async def async_remove_all(self, months: Iterable[str], brew_ids: Iterable[str]) -> None:
        """Delete every file of the history."""
        for brew_id in brew_ids:
            await self.async_remove_curves(brew_id)
        for month in months:
            await self.month(month).async_remove()
        await self.profiles.async_remove()
        await self.state.async_remove()
        folder = self._curves_dir()
        await self.hass.async_add_executor_job(shutil.rmtree, folder, True)
