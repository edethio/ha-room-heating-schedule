"""Base entities for Room Heating Schedule."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .controller import HouseController, RoomController


class HouseEntity(Entity):
    """Entity on the house device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, house: HouseController, key: str) -> None:
        self.house = house
        self._attr_translation_key = key
        self._attr_unique_id = f"{house.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, house.entry.entry_id)},
            name=house.entry.title,
            manufacturer="Room Heating Schedule",
            model="House",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.house.async_add_listener(self.async_write_ha_state))


class RoomEntity(Entity):
    """Entity on a room device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, room: RoomController, key: str) -> None:
        self.room = room
        self._attr_translation_key = key
        self._attr_unique_id = f"{room.room_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, room.room_id)},
            name=room.name,
            manufacturer="Room Heating Schedule",
            model="Room",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.room.async_add_listener(self.async_write_ha_state))
