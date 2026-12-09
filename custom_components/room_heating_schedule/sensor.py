"""Sensors for Room Heating Schedule."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomHeatingConfigEntry
from .controller import HouseController, RoomController
from .entity import HouseEntity, RoomEntity
from .logic import HouseState, Preset, Reason


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    house = entry.runtime_data
    async_add_entities([HouseStateSensor(house), OutdoorMeanSensor(house)])
    for room in house.rooms.values():
        async_add_entities(
            [
                RoomPresetSensor(room),
                RoomReasonSensor(room),
                RoomAutoResumeSensor(room),
            ],
            config_subentry_id=room.room_id,
        )


class HouseStateSensor(HouseEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [s.value for s in HouseState]

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "house_state")

    @property
    def native_value(self) -> str:
        return self.house.state.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "alarm_state": self.house.alarm_state,
            "anyone_home": self.house.anyone_home,
        }


class OutdoorMeanSensor(HouseEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "outdoor_mean")

    @property
    def native_value(self) -> float | None:
        return self.house.outdoor_mean


class RoomPresetSensor(RoomEntity, SensorEntity):
    """The preset the brain wants. Unknown while the room is left alone."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [p.value for p in Preset]

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "desired_preset")

    @property
    def native_value(self) -> str | None:
        decision = self.room.decision
        if decision is None or decision.preset is None:
            return None
        return decision.preset.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        decision = self.room.decision
        target = None
        if decision is not None and decision.preset not in (None, Preset.OFF):
            target = self.room.presets[decision.preset]
        return {
            "climate_entity": self.room.climate,
            "thermostat_preset": target,
            "dry_run": self.room.house.dry_run,
        }


class RoomReasonSensor(RoomEntity, SensorEntity):
    """Why the room is where it is, for the dashboard."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [r.value for r in Reason]

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "reason")

    @property
    def native_value(self) -> str | None:
        decision = self.room.decision
        return decision.reason.value if decision else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "occupied": self.room.occupied,
            "window_open": self.room.window_open,
        }


class RoomAutoResumeSensor(RoomEntity, SensorEntity):
    """When a manual change or boost ends and the room returns to automatic."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "auto_resumes")

    @property
    def native_value(self) -> datetime | None:
        return self.room.boost_until or self.room.hold_until
