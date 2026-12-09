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
