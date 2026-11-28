"""Import of DiFluid Microbalance (<= 1.0.0b9, 0.7.0) data into a station.

DiFluid kept brews, the learned stop model, beans, recipes and the brew
options for the features that are Coffee Assistant's now. The station flow
offers "Import data from DiFluid"; this module does the work.

Flow of an import
-----------------
1. ``async_build_plan`` (read only, also run by the flow as a dry run): reads
   the four stores of the DiFluid entry through read-only stores (the file is
   never rewritten, not even to migrate it: ``Store.async_load`` saves a file
   again when its version differs), runs the stores' own minor migrations
   (``BrewStore``/``StopStore`` of this package: the code b9 ran at load) and
   the idempotent option normalisers b9's entry migration ran (drop
   ``tare_window``, ``migrate_bean_profiles``, ``migrate_bean_ratios``, then
   ``absorb_bean_options``: store first, then options). The minor version of
   the DiFluid entry is not used: since DiFluid 1.0.0b10 it no longer says in
   which layout the options are.
2. The flow creates the station with the normalised options and
   ``data = {CONF_IMPORT_FROM: <difluid entry id>}``. Nothing is written
   before that, so a failure in step 1 aborts the flow with nothing created.
3. On the station's first setup ``async_run_import`` writes the four stores
   under the station's keys and, **last**, DiFluid's marker. A failure before
   the marker removes what was written (the keys are the new station's own)
   and fails the setup (retried on a reload); DiFluid's data and options stay
   untouched until the marker exists. Afterwards the DiFluid entry is reloaded
   so it cleans up. A setup that finds the marker of its own entry does
   nothing, so a reload or a restart never repeats it.
4. Last of all the station's own "import done" record (``IMPORT_DONE_KEY``).
   A station that has it never looks at DiFluid again: the setup runs without
   the source, so removing the DiFluid entry afterwards (which deletes the
   marker) or a DiFluid that is not there does not stop the station. Until it
   exists an import that cannot find its source (DiFluid removed before the
   first setup) fails the setup: there is data to take over that is gone.

Never overwrites: a station keeps its own data, the import only ever fills a
new station; the flow asks for a confirmation when stations with data exist.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .autostop import StopStore
from .beans import (
    absorb_bean_options,
    migrate_bean_profiles,
    migrate_bean_ratios,
    parse_bean_states,
)
from .brews import BrewStore
from .provider_api import DATA_PROVIDERS
from .const import (
    BEANS_STORAGE_KEY,
    BEANS_STORAGE_VERSION,
    CONF_BEANS,
    CONF_DOSE_LOOKBACK,
    CONF_DOSE_MAX,
    CONF_DOSE_MIN,
    CONF_GRIND_MAX,
    CONF_GRIND_MIN,
    CONF_GRIND_STEP,
    CONF_MIN_DURATION,
    CONF_MIN_YIELD,
    CONF_PUMP_POWER,
    CONF_STABILITY_SECONDS,
    CONF_STABILITY_TOLERANCE,
    CONF_STOP_SWITCH,
    CONF_TAIL_SECONDS,
    DIFLUID_DOMAIN,
    DIFLUID_IMPORT_MARKER_KEY,
    DIFLUID_PROVIDER_MINOR_VERSION,
    DIFLUID_IMPORT_MARKER_VERSION,
    DIFLUID_STORE_KEY,
    IMPORT_DONE_KEY,
    IMPORT_DONE_VERSION,
    RECIPES_STORAGE_KEY,
    RECIPES_STORAGE_VERSION,
    STOP_STORAGE_KEY,
    STOP_STORAGE_MINOR_VERSION,
    STOP_STORAGE_VERSION,
    STORAGE_KEY,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

# The options DiFluid's brew features had (kept 1:1). ``tare_window`` (0.7.0b1)
# is not among them: it is dropped, like b9's migration 1.1 -> 1.2 did.
CARRIED_OPTION_KEYS: tuple[str, ...] = (
    CONF_TAIL_SECONDS,
    CONF_MIN_DURATION,
    CONF_MIN_YIELD,
    CONF_DOSE_MIN,
    CONF_DOSE_MAX,
    CONF_STABILITY_TOLERANCE,
    CONF_STABILITY_SECONDS,
    CONF_DOSE_LOOKBACK,
    CONF_STOP_SWITCH,
    CONF_PUMP_POWER,
    CONF_BEANS,
    CONF_GRIND_MIN,
    CONF_GRIND_MAX,
    CONF_GRIND_STEP,
)

# The four stores: kind (DiFluid's key part), the Coffee Assistant key.
STORE_KINDS: tuple[str, ...] = ("brews", "stop_learning", "beans", "recipes")
_TARGET_KEYS = {
    "brews": STORAGE_KEY,
    "stop_learning": STOP_STORAGE_KEY,
    "beans": BEANS_STORAGE_KEY,
    "recipes": RECIPES_STORAGE_KEY,
}


class ImportFailed(Exception):
    """The import cannot be done; the message is for the log."""


class _ReadOnly:
    """Mixin: a store that is only looked at. Loading may run the minor
    migration, but nothing is ever written, and a migration never touches
    the loaded file's data (it works on a copy)."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Any
    ) -> Any:
        return await super()._async_migrate_func(  # type: ignore[misc]
            old_major_version, old_minor_version, deepcopy(old_data)
        )

    async def async_save(self, data: Any) -> None:
        """Never write."""

    def async_delay_save(self, *args: Any, **kwargs: Any) -> None:
        """Never write."""


class _RawStore(_ReadOnly, Store[Any]):
    """A store read as it is (no migration at all)."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Any
    ) -> Any:
        return deepcopy(old_data)


class _ReadBrewStore(_ReadOnly, BrewStore):
    """The brew store with its minor migration, read only."""


class _ReadStopStore(_ReadOnly, StopStore):
    """The stop learning store with its minor migrations, read only."""


@dataclass
class ImportPlan:
    """What an import writes: options (without the scale source) and the
    stores' data by kind (a kind without a file is missing)."""

    options: dict[str, Any]
    stores: dict[str, Any] = field(default_factory=dict)


def _source_key(kind: str, entry_id: str) -> str:
    return DIFLUID_STORE_KEY.format(kind, entry_id)


async def _read_raw(hass: HomeAssistant, kind: str, entry_id: str) -> Any:
    return await _RawStore(hass, 1, _source_key(kind, entry_id)).async_load()


async def async_marker(hass: HomeAssistant, difluid_entry_id: str) -> dict[str, Any] | None:
    """DiFluid's import marker (None: not imported yet)."""
    data = await _RawStore(
        hass,
        DIFLUID_IMPORT_MARKER_VERSION,
        DIFLUID_IMPORT_MARKER_KEY.format(difluid_entry_id),
    ).async_load()
    if isinstance(data, Mapping) and data.get("imported") is True:
        return dict(data)
    return None


def difluid_device_id(hass: HomeAssistant, entry: ConfigEntry) -> str | None:
    """The registry id of the scale device of a DiFluid entry: the provider
    DiFluid registers is keyed by it (None: the entry has no device)."""
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    address = entry.data.get("address")
    for device in devices:
        if (DIFLUID_DOMAIN, address) in device.identifiers:
            return device.id
    return devices[0].id if devices else None


async def async_has_data(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """A DiFluid entry has data to take over: brew options or a store file."""
    if any(key in entry.options for key in CARRIED_OPTION_KEYS):
        return True
    for kind in STORE_KINDS:
        if await _read_raw(hass, kind, entry.entry_id) is not None:
            return True
    return False


def difluid_provides_scale(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """The DiFluid entry's scale provider is registered right now (DiFluid
    1.0.0b10 or newer, loaded). Only then the station can use the scale and
    take the data over. The entry's minor version is no proof: it stays 6
    after a downgrade to 1.0.0b9, and the entry may not be loaded."""
    device_id = difluid_device_id(hass, entry)
    return device_id is not None and device_id in hass.data.get(DATA_PROVIDERS, {})


def difluid_migrated(entry: ConfigEntry) -> bool:
    """The entry was migrated by a DiFluid with the scale-provider interface
    (minor version 6 or higher); used only to tell a DiFluid that is not
    loaded from one that is too old."""
    return entry.minor_version >= DIFLUID_PROVIDER_MINOR_VERSION


async def _async_importable(
    hass: HomeAssistant, kind: str
) -> list[ConfigEntry]:
    """DiFluid entries with data to import, no marker and a device, of one
    kind: ``provider`` (provides the scale now), ``not_loaded`` (migrated by a
    DiFluid with the interface, but no provider registered) or ``outdated``
    (not migrated: DiFluid 1.0.0b9 or older)."""
    found: list[ConfigEntry] = []
    for entry in hass.config_entries.async_entries(DIFLUID_DOMAIN):
        if difluid_device_id(hass, entry) is None:
            continue
        try:
            if difluid_provides_scale(hass, entry):
                entry_kind = "provider"
            elif difluid_migrated(entry):
                entry_kind = "not_loaded"
            else:
                entry_kind = "outdated"
            if entry_kind != kind:
                continue
            if await async_marker(hass, entry.entry_id) is not None:
                continue
            if await async_has_data(hass, entry):
                found.append(entry)
        except Exception:  # noqa: BLE001 - an unreadable entry is not offered
            _LOGGER.debug("DiFluid entry %s not offered", entry.entry_id, exc_info=True)
    return found


async def async_candidates(hass: HomeAssistant) -> list[ConfigEntry]:
    """DiFluid entries that can be imported: data, a device, no marker, and a
    DiFluid whose scale provider is registered (``difluid_provides_scale``)."""
    return await _async_importable(hass, "provider")


async def async_outdated_candidates(hass: HomeAssistant) -> list[ConfigEntry]:
    """DiFluid entries with data to import whose DiFluid is too old to
    provide the scale: not offered, the flow says to update DiFluid first."""
    return await _async_importable(hass, "outdated")


async def async_unloaded_candidates(hass: HomeAssistant) -> list[ConfigEntry]:
    """DiFluid entries with data to import whose DiFluid has the interface
    but is not loaded (disabled, failed, still starting): not offered, the
    flow says to get DiFluid running first."""
    return await _async_importable(hass, "not_loaded")


async def async_station_has_data(hass: HomeAssistant, station: ConfigEntry) -> bool:
    """A station already holds data (one of its store files exists)."""
    for kind, template in _TARGET_KEYS.items():
        key = template.format(station.entry_id)
        if await _RawStore(hass, 1, key).async_load() is not None:
            return True
    return False


async def async_build_plan(hass: HomeAssistant, source: ConfigEntry) -> ImportPlan:
    """Read and normalise a DiFluid entry's data. Read only; raises
    ``ImportFailed`` when a file cannot be read or understood."""
    entry_id = source.entry_id
    try:
        options = {
            k: deepcopy(v) for k, v in source.options.items() if k in CARRIED_OPTION_KEYS
        }
        # b9's entry migration, step by step (all idempotent).
        options = migrate_bean_profiles(options)
        options = migrate_bean_ratios(options)

        plan = ImportPlan(options=options)
        brews = await _ReadBrewStore(
            hass,
            STORAGE_VERSION,
            _source_key("brews", entry_id),
            minor_version=STORAGE_MINOR_VERSION,
        ).async_load()
        if brews is not None:
            plan.stores["brews"] = deepcopy(brews)
        stop = await _ReadStopStore(
            hass,
            STOP_STORAGE_VERSION,
            _source_key("stop_learning", entry_id),
            minor_version=STOP_STORAGE_MINOR_VERSION,
        ).async_load()
        if stop is not None:
            plan.stores["stop_learning"] = deepcopy(stop)
        recipes = await _read_raw(hass, "recipes", entry_id)
        if recipes is not None:
            plan.stores["recipes"] = deepcopy(recipes)

        # Runtime values of the beans: into the bean store first, then the
        # options keep the definitions (b9 1.4 -> 1.5).
        beans = await _read_raw(hass, "beans", entry_id)
        data = dict(beans or {})
        states, absorbed = absorb_bean_options(
            options, parse_bean_states(data.get("beans"))
        )
        if absorbed is not None:
            data["beans"] = states
            plan.stores["beans"] = data
            plan.options = absorbed
        elif beans is not None:
            plan.stores["beans"] = deepcopy(beans)
        return plan
    except ImportFailed:
        raise
    except Exception as err:
        raise ImportFailed(f"DiFluid data of {entry_id} unreadable: {err!r}") from err


def _target_store(hass: HomeAssistant, kind: str, station_id: str) -> Store[Any]:
    key = _TARGET_KEYS[kind].format(station_id)
    if kind == "brews":
        return BrewStore(
            hass, STORAGE_VERSION, key, minor_version=STORAGE_MINOR_VERSION
        )
    if kind == "stop_learning":
        return StopStore(
            hass, STOP_STORAGE_VERSION, key, minor_version=STOP_STORAGE_MINOR_VERSION
        )
    version = BEANS_STORAGE_VERSION if kind == "beans" else RECIPES_STORAGE_VERSION
    return Store(hass, version, key)


def _done_store(hass: HomeAssistant, station_id: str) -> Store[Any]:
    return Store(hass, IMPORT_DONE_VERSION, IMPORT_DONE_KEY.format(station_id))


async def async_import_done(hass: HomeAssistant, station: ConfigEntry) -> bool:
    """The station's import is complete (its own record exists)."""
    data = await _RawStore(
        hass, IMPORT_DONE_VERSION, IMPORT_DONE_KEY.format(station.entry_id)
    ).async_load()
    return isinstance(data, Mapping) and data.get("done") is True


async def async_remove_import_done(hass: HomeAssistant, station_id: str) -> None:
    """Delete the record (the station entry is removed)."""
    await _done_store(hass, station_id).async_remove()


async def _mark_done(
    hass: HomeAssistant, station: ConfigEntry, difluid_entry_id: str
) -> None:
    await _done_store(hass, station.entry_id).async_save(
        {
            "done": True,
            "from": difluid_entry_id,
            "done_at": dt_util.utcnow().isoformat(),
        }
    )


async def async_run_import(
    hass: HomeAssistant, station: ConfigEntry, difluid_entry_id: str
) -> bool:
    """Write the import for a station's first setup (see the module doc);
    True when it was done now, False when it was done before.

    Raises ``ImportFailed`` (data) or ``OSError`` (disk) after removing what
    was written; the marker is written last, the station's own record after
    it."""
    if await async_import_done(hass, station):
        return False  # complete: nothing to look up, DiFluid may be gone
    marker = await async_marker(hass, difluid_entry_id)
    if marker is not None:
        if marker.get("station_entry_id") == station.entry_id:
            # Marker written, the record not (stopped in between): finish it.
            await _mark_done(hass, station, difluid_entry_id)
            return False
        raise ImportFailed(
            f"DiFluid entry {difluid_entry_id} was imported by station "
            f"{marker.get('station_entry_id')}"
        )
    source = hass.config_entries.async_get_entry(difluid_entry_id)
    if source is None or source.domain != DIFLUID_DOMAIN:
        raise ImportFailed(f"DiFluid entry {difluid_entry_id} does not exist")
    plan = await async_build_plan(hass, source)

    written: list[Store[Any]] = []
    try:
        for kind in STORE_KINDS:
            if kind not in plan.stores:
                continue
            store = _target_store(hass, kind, station.entry_id)
            written.append(store)
            await store.async_save(plan.stores[kind])
        marker_store: Store[Any] = Store(
            hass,
            DIFLUID_IMPORT_MARKER_VERSION,
            DIFLUID_IMPORT_MARKER_KEY.format(difluid_entry_id),
        )
        await marker_store.async_save(
            {
                "imported": True,
                "station_entry_id": station.entry_id,
                "imported_at": dt_util.utcnow().isoformat(),
            }
        )
    except BaseException:
        # Before (or while) the marker was written: take the station's own
        # files back; DiFluid's data was never touched.
        for store in written:
            try:
                await store.async_remove()
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Could not remove %s again", store.key, exc_info=True)
        raise
    await _mark_done(hass, station, difluid_entry_id)
    _LOGGER.info(
        "Imported the data of DiFluid entry %s into station %s",
        difluid_entry_id,
        station.entry_id,
    )
    return True


async def async_reload_difluid(hass: HomeAssistant, difluid_entry_id: str) -> None:
    """Reload the DiFluid entry so it sees the marker and cleans up. Never
    raises: the import is done, a failed reload only delays the cleanup to
    the next start."""
    try:
        entry = hass.config_entries.async_get_entry(difluid_entry_id)
        if entry is not None and entry.disabled_by is None:
            await hass.config_entries.async_reload(difluid_entry_id)
    except Exception:  # noqa: BLE001
        _LOGGER.warning(
            "DiFluid entry %s could not be reloaded; it cleans up its old "
            "data at its next start",
            difluid_entry_id,
            exc_info=True,
        )
