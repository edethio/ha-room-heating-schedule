"""Binary sensors for Room Heating Schedule."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomHeatingConfigEntry
from .controller import HouseController, RoomController
from .entity import HouseEntity, RoomEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    house = entry.runtime_data
    async_add_entities([HeatingSeasonBinarySensor(house)])
    for room in house.rooms.values():
        entities: list[BinarySensorEntity] = [ManualHoldBinarySensor(room)]
        if room.occupancy_sensors:
            entities.append(OccupiedBinarySensor(room))
        if room.can_detect_sleep or room.sleep_entity:
            entities.append(AsleepBinarySensor(room))
        if room.humidity_sensor:
            entities.append(VentilateBinarySensor(room))
        async_add_entities(entities, config_subentry_id=room.room_id)


class HeatingSeasonBinarySensor(HouseEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "heating_season")

    @property
    def is_on(self) -> bool:
        return self.house.season_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"outdoor_mean_24h": self.house.outdoor_mean}


class ManualHoldBinarySensor(RoomEntity, BinarySensorEntity):
    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "manual_hold")

    @property
    def is_on(self) -> bool:
        return self.room.hold_until is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        until = self.room.hold_until
        return {"until": until.isoformat() if until else None}


class OccupiedBinarySensor(RoomEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "occupied")

    @property
    def is_on(self) -> bool:
        return bool(self.room.occupied)


class AsleepBinarySensor(RoomEntity, BinarySensorEntity):
    """Somebody sleeps in the room (detected, no fixed times)."""

    _attr_icon = "mdi:bed"

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "asleep")

    @property
    def is_on(self) -> bool:
        return self.room.asleep

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        return {
            "detection_enabled": self.room.sleep_enabled,
            "sleep_entity": self.room.sleep_entity,
            "learned_bedtime": {d: self.room.learned_bedtime(i) for i, d in enumerate(days)},
            "learned_wakeup": {d: self.room.learned_wakeup(i) for i, d in enumerate(days)},
        }


class VentilateBinarySensor(RoomEntity, BinarySensorEntity):
    """Humidity above the limit: time to air the room (mould protection)."""

    _attr_device_class = BinarySensorDeviceClass.MOISTURE

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "ventilate")

    @property
    def is_on(self) -> bool:
        return self.room.ventilate

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"humidity": self.room.humidity}
