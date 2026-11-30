"""The pour-over profile library (1.1.0b2, decision 0062).

The read-only built-in profiles (``pourover_profiles.BUILTIN_PROFILES``)
plus the user's own, in a store of their own (``POUR_PROFILES_STORAGE_KEY``):
the stores of the pump profiles and of the recipes are untouched. Names are
unique across both profile kinds (the profile select lists them together),
ids too.

Never written to the config entry options: this is operating state.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import POUR_PROFILES_STORAGE_KEY, POUR_PROFILES_STORAGE_VERSION
from .pourover_profiles import (
    BUILTIN_PROFILES,
    ERR_BUILTIN,
    ERR_IN_USE,
    ERR_NAME_TAKEN,
    ERR_REVISION,
    ERR_UNKNOWN,
    NAME_MAX,
    PourProfileError,
    copy_fields,
    normalize_name,
    parse_stored,
    revision,
    validate_values,
)
from .profiles import language_of, profile_id_for

if TYPE_CHECKING:
    from .profiles import ProfileLibrary

_LOGGER = logging.getLogger(__name__)

COPY_WORD = {"en": "copy", "de": "Kopie"}


class PourProfileStore:
    """Built-in and own pour-over profiles, loaded and saved."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        pump_library: Callable[[], ProfileLibrary],
    ) -> None:
        self.user: list[dict[str, Any]] = []
        # Recipes that use a profile (names), set by the recipe manager
        # (a profile in use cannot be deleted); none until then.
        self.users_of: Callable[[str], list[str]] = lambda _pid: []
        self._pump_library = pump_library
        self._store: Store[dict[str, Any]] = Store(
            hass, POUR_PROFILES_STORAGE_VERSION, POUR_PROFILES_STORAGE_KEY.format(entry_id)
        )
        self._dirty = False
        self._listeners: list[CALLBACK_TYPE] = []
        # Raw entries skipped on load (not shown, not usable): written back
        # with the next save so a transient problem (e.g. a pump profile
        # taking the name) does not delete them (D114).
        self._skipped: list[Any] = []

    # ---------------------------------------------------------- storage

    async def async_load(self) -> None:
        """Load the own profiles; one that no longer validates, or whose
        id or name is taken, is skipped (with a warning)."""
        data = await self._store.async_load()
        self.user = []
        self._skipped = []
        raw_profiles = data.get("profiles") if isinstance(data, dict) else None
        for raw in raw_profiles if isinstance(raw_profiles, list) else []:
            profile = parse_stored(raw) if isinstance(raw, dict) else None
            problem = None
            if profile is None:
                problem = "it is invalid"
            elif self.get_any_id(profile["id"]) is not None or any(
                p.id == profile["id"] for p in self._pump_library().profiles
            ):
                problem = "its id is taken"
            else:
                try:
                    self.check_name(profile["name"])
                except PourProfileError as err:
                    problem = f"its name is not usable ({err.key})"
            if problem:
                _LOGGER.warning("Pour-over profile %r skipped: %s", raw.get("id") if isinstance(raw, dict) else raw, problem)
                self._skipped.append(raw)
                continue
            self.user.append(profile)

    def _data_to_save(self) -> dict[str, Any]:
        self._dirty = False
        return {"profiles": [*self.user, *self._skipped]}

    @callback
    def _changed(self) -> None:
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)
        for listener in list(self._listeners):
            listener()

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``listener`` when the profiles changed."""
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    async def async_flush(self) -> None:
        """Write a pending delayed save now (unload)."""
        if self._dirty:
            await self._store.async_save(self._data_to_save())

    async def async_remove(self) -> None:
        """Delete the storage file (config entry removed)."""
        await self._store.async_remove()

    # ------------------------------------------------------------ state

    @property
    def all(self) -> list[dict[str, Any]]:
        """Built-in profiles first, then the own ones."""
        return [*BUILTIN_PROFILES, *self.user]

    def get_any_id(self, pid: str) -> dict[str, Any] | None:
        """By id only, among the pour-over profiles."""
        return next((p for p in self.all if p["id"] == pid), None)

    def get(self, ref: str | None) -> dict[str, Any] | None:
        """By id, else by name (case-insensitive); an id wins."""
        if not isinstance(ref, str) or not ref:
            return None
        found = self.get_any_id(ref)
        if found is not None:
            return found
        key = ref.strip().casefold()
        return next((p for p in self.all if p["name"].casefold() == key), None)

    # ------------------------------------------------------- operations

    def check_name(self, name: Any, own_id: str | None = None) -> str:
        """The name as it would be stored, or ``PourProfileError``: empty,
        too long, reserved, or taken by a built-in, another own profile or a
        pump profile."""
        text = normalize_name(name)
        key = text.casefold()
        if any(p["name"].casefold() == key and p["id"] != own_id for p in self.all):
            raise PourProfileError(ERR_NAME_TAKEN, name=text)
        if self._pump_library().label_taken(text, foreign=False) is not None:
            raise PourProfileError(ERR_NAME_TAKEN, name=text)
        return text

    def _new_id(self, name: str) -> str:
        taken = {p["id"] for p in self.all} | {p.id for p in self._pump_library().profiles}
        # Ids of skipped entries stay reserved: they are written back and may
        # become valid again, so a new profile must not take their id.
        taken |= {r["id"] for r in self._skipped if isinstance(r, dict) and isinstance(r.get("id"), str)}
        return profile_id_for(name, taken)

    def _own(self, ref: str) -> dict[str, Any]:
        """The own profile ``ref`` names: ``pour_profile_unknown`` /
        ``pour_profile_builtin`` otherwise."""
        found = self.get(ref)
        if found is None:
            raise PourProfileError(ERR_UNKNOWN, profile=str(ref))
        if found["id"] in {p["id"] for p in BUILTIN_PROFILES}:
            raise PourProfileError(ERR_BUILTIN, name=found["name"])
        return found

    def save(
        self,
        fields: dict[str, Any],
        profile_id: str | None = None,
        expected_revision: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Store a profile: a new one (``profile_id`` None) or over an own
        one (same id and place; ``name`` None or absent keeps its name;
        ``expected_revision``: refused with ``pour_profile_revision_conflict``
        when the stored profile changed since). Returns the profile and
        whether it was created. Nothing is stored on an error."""
        if profile_id is None:
            name = self.check_name(fields.get("name"))
            profile = {"id": self._new_id(name), "name": name, **validate_values(fields)}
            self.user.append(profile)
            self._changed()
            return profile, True
        old = self._own(profile_id)
        if expected_revision is not None and expected_revision != revision(old):
            raise PourProfileError(ERR_REVISION)
        name = old["name"] if fields.get("name") is None else self.check_name(fields["name"], old["id"])
        profile = {"id": old["id"], "name": name, **validate_values(fields)}
        self.user = [profile if p["id"] == old["id"] else p for p in self.user]
        self._changed()
        return profile, False

    def rename(self, ref: str, name: Any) -> dict[str, Any]:
        """Give an own profile another name."""
        old = self._own(ref)
        profile = {**old, "name": self.check_name(name, old["id"])}
        self.user = [profile if p["id"] == old["id"] else p for p in self.user]
        self._changed()
        return profile

    def copy_name(self, name: str, language: str | None) -> str:
        """A free name for a copy: "<name> (copy)", "(copy 2)", ..."""
        word = COPY_WORD[language_of(language)]
        n = 1
        while True:
            suffix = f" ({word})" if n == 1 else f" ({word} {n})"
            candidate = f"{name[: NAME_MAX - len(suffix)].rstrip()}{suffix}"
            try:
                return self.check_name(candidate)
            except PourProfileError:
                n += 1

    def duplicate(self, ref: str, language: str | None = None) -> dict[str, Any]:
        """A copy of any profile (a built-in too: the template to start
        from) under a new name, stored at once."""
        source = self.get(ref)
        if source is None:
            raise PourProfileError(ERR_UNKNOWN, profile=str(ref))
        name = self.copy_name(source["name"], language)
        fields = copy_fields(source)
        profile = {"id": self._new_id(name), **fields, "name": name}
        self.user.append(profile)
        self._changed()
        return profile

    def delete(self, ref: str) -> dict[str, Any]:
        """Delete an own profile: refused for a built-in
        (``pour_profile_builtin``) and while recipes use it
        (``pour_profile_in_use``, ``recipes`` names them)."""
        found = self._own(ref)
        if names := self.users_of(found["id"]):
            raise PourProfileError(ERR_IN_USE, name=found["name"], recipes=", ".join(names))
        self.user = [p for p in self.user if p["id"] != found["id"]]
        self._changed()
        return found

