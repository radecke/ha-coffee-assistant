"""Sensors of the coffee station: last brew, learned stop model, pump throttle."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfMass, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .autostop import AutoStop
from .brews import BrewHistory
from .entity import (
    StationBrewEntity,
    StationNextDoseEntity,
    StationStopEntity,
    StationThrottleEntity,
)
from .station import CoffeeConfigEntry
from .throttle import ThrottleControl

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class StationBrewSensorEntityDescription(SensorEntityDescription):
    """Brew sensor description reading from the brew history."""

    value_fn: Callable[[BrewHistory], float | int | None]


def _last(key: str) -> Callable[[BrewHistory], float | int | None]:
    def _value(history: BrewHistory) -> float | int | None:
        brew = history.last
        return brew.get(key) if brew else None

    return _value


BREW_SENSORS: tuple[StationBrewSensorEntityDescription, ...] = (
    StationBrewSensorEntityDescription(
        key="last_dose",
        translation_key="last_dose",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_last("dose"),
    ),
    StationBrewSensorEntityDescription(
        key="last_yield",
        translation_key="last_yield",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_last("yield"),
    ),
    StationBrewSensorEntityDescription(
        key="brew_ratio",
        translation_key="brew_ratio",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=_last("ratio"),
    ),
    StationBrewSensorEntityDescription(
        key="brew_duration",
        translation_key="brew_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_last("duration"),
    ),
    StationBrewSensorEntityDescription(
        key="brew_count",
        translation_key="brew_count",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda h: h.brew_count,
    ),
    StationBrewSensorEntityDescription(
        key="coffee_total",
        translation_key="coffee_total",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        value_fn=lambda h: round(h.coffee_total, 1),
    ),
)


@dataclass(frozen=True, kw_only=True)
class StationStopSensorEntityDescription(SensorEntityDescription):
    """Adaptive stop sensor description reading from the stop model."""

    value_fn: Callable[[AutoStop], float | int | None]


def _last_deviation(stop: AutoStop) -> float | None:
    return stop.last.get("deviation") if stop.last else None


STOP_SENSORS: tuple[StationStopSensorEntityDescription, ...] = (
    StationStopSensorEntityDescription(
        key="stop_latency",
        translation_key="stop_latency",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: round(s.model.tau, 3),
    ),
    StationStopSensorEntityDescription(
        key="stop_switch_latency",
        translation_key="stop_switch_latency",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        entity_category=EntityCategory.DIAGNOSTIC,
        # Last cut: turn_off call -> switch reported off; unknown when that
        # cut's latency could not be measured.
        value_fn=lambda s: s.last_switch_latency,
    ),
    StationStopSensorEntityDescription(
        key="stop_drip",
        translation_key="stop_drip",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: round(s.model.c, 3),
    ),
    StationStopSensorEntityDescription(
        key="stop_samples",
        translation_key="stop_samples",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.model.count,
    ),
    StationStopSensorEntityDescription(
        key="stop_deviation",
        translation_key="stop_deviation",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_last_deviation,
    ),
)


@dataclass(frozen=True, kw_only=True)
class StationThrottleSensorEntityDescription(SensorEntityDescription):
    """Pump throttle sensor description."""

    value_fn: Callable[[ThrottleControl], float | int | None]


THROTTLE_SENSORS: tuple[StationThrottleSensorEntityDescription, ...] = (
    StationThrottleSensorEntityDescription(
        key="predicted_shot_time",
        translation_key="predicted_shot_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_display_precision=1,
        # Updated at most once a second while a brew is checked.
        value_fn=lambda th: th.last_prediction,
    ),
    StationThrottleSensorEntityDescription(
        key="last_pump_power",
        translation_key="last_pump_power",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda th: th.last_power,
    ),
    StationThrottleSensorEntityDescription(
        key="throttle_power_exponent",
        translation_key="throttle_power_exponent",
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda th: round(th.model.gamma, 3),
    ),
    StationThrottleSensorEntityDescription(
        key="throttle_samples",
        translation_key="throttle_samples",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda th: th.model.count,
    ),
)


NEXT_DOSE_SENSOR = SensorEntityDescription(
    key="next_dose",
    translation_key="next_dose",
    device_class=SensorDeviceClass.WEIGHT,
    native_unit_of_measurement=UnitOfMass.GRAMS,
    suggested_display_precision=1,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CoffeeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    station = entry.runtime_data
    async_add_entities(
        StationBrewSensor(station, desc) for desc in BREW_SENSORS
    )
    async_add_entities(StationStopSensor(station, desc) for desc in STOP_SENSORS)
    if station.has_pump_entities:
        async_add_entities(
            StationThrottleSensor(station, desc) for desc in THROTTLE_SENSORS
        )
    async_add_entities([StationNextDoseSensor(station, NEXT_DOSE_SENSOR)])


class StationBrewSensor(StationBrewEntity, SensorEntity):
    """A brew result sensor (last brew, totals)."""

    entity_description: StationBrewSensorEntityDescription

    @property
    def native_value(self) -> float | int | None:
        """Return the value from the brew history."""
        return self.entity_description.value_fn(self.station.brews)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Brew count only: id and start of the newest brew (small)."""
        if self.entity_description.key != "brew_count":
            return None
        brew = self.station.brews.last
        if brew is None:
            return None
        return {"last_brew_id": brew["id"], "last_brew_start": brew.get("start")}


class StationStopSensor(StationStopEntity, SensorEntity):
    """Learned stop model and the result of the last cut brew."""

    entity_description: StationStopSensorEntityDescription

    @property
    def native_value(self) -> float | int | None:
        """Return the value from the stop model."""
        return self.entity_description.value_fn(self.station.autostop)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Deviation: the last cut brew (cut, prediction, settled yield);
        switch latency: the nominal latency and how many cuts it is from;
        samples: how many of them are in the learning journal (can be taken
        out by deleting their brew) and how many are older (folded in, or
        learned before the journal existed). Both add up to the count unless
        damaged journal entries were dropped on load."""
        stop = self.station.autostop
        if self.entity_description.key == "stop_samples":
            return {
                "journal_samples": len(stop.journal),
                "journal_base_samples": stop.journal.base.count,
            }
        if self.entity_description.key == "stop_switch_latency":
            return {
                "nominal_switch_latency": round(stop.nominal_switch_latency, 3),
                "measurements": len(stop.latencies.values),
            }
        if self.entity_description.key != "stop_deviation":
            return None
        last = self.station.autostop.last
        deviations = [d["deviation"] for d in stop.throttled_deviations]
        throttled = {
            # Stop deviation of the throttled brews on their own (the stop
            # model is shared): mean and count of the last ones.
            "throttled_deviation_mean": round(sum(deviations) / len(deviations), 2)
            if deviations
            else None,
            "throttled_deviation_count": len(deviations),
        }
        if last is None:
            return throttled
        return {**{k: v for k, v in last.items() if k != "deviation"}, **throttled}


class StationThrottleSensor(StationThrottleEntity, SensorEntity):
    """Pump throttle: prediction, last power, power model."""

    entity_description: StationThrottleSensorEntityDescription

    @property
    def _LIVE_VALUES(self) -> bool:  # noqa: N802
        """The prediction and the last pump power follow every live notify."""
        return self.entity_description.key in ("predicted_shot_time", "last_pump_power")

    @property
    def native_value(self) -> float | int | None:
        """Return the value from the throttle."""
        return self.entity_description.value_fn(self.station.autostop.throttle)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Prediction: mode, why the last brew was not throttled, the
        learned power-law exponent; power: the last brew's record; samples:
        journal sizes like the stop model."""
        throttle = self.station.autostop.throttle
        key = self.entity_description.key
        last = throttle.last or {}
        if key == "predicted_shot_time":
            return {
                "mode": throttle.mode,
                "pump_configured": throttle.pump_entity is not None,
                "stop_switch_configured": self.station.autostop.switch_entity
                is not None,
                "target_shot_time": throttle.effective_target_time(),
                "last_reason": last.get("reason"),
                "prediction_exponent": round(throttle.prediction_exponent, 3),
                "prediction_exponent_samples": len(throttle.exponent.samples),
                "prediction_exponent_throttled_samples": len(
                    throttle.exponent_throttled.samples
                ),
            }
        if key == "last_pump_power":
            return {
                k: last.get(k)
                for k in (
                    "mode",
                    "applied",
                    "triggered",
                    "unreachable",
                    "unreachable_reason",
                    "would_set",
                    "would_need_floor",
                    "grind_finer",
                    "target_time",
                    "predicted_at_trigger",
                    "end_shot_time",
                )
            }
        if key == "throttle_samples":
            return {
                "journal_samples": len(throttle.journal),
                "journal_base_samples": throttle.journal.base.count,
            }
        return None


class StationNextDoseSensor(StationNextDoseEntity, SensorEntity):
    """The dose the next brew gets: the weighed one, else the number *Dose*."""

    @property
    def native_value(self) -> float | None:
        """Return the dose, or None (unknown) without one."""
        return self.station.next_dose_state()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``dose_source``: ``auto`` (weighed), ``set`` (the number *Dose*)
        or None (no dose)."""
        return {"dose_source": self.station.next_dose_state()[1]}
