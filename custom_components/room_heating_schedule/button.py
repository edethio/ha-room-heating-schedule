"""Buttons for Room Heating Schedule."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    async_add_entities([AllBackToAutoButton(house)])
    for room in house.rooms.values():
        entities: list[ButtonEntity] = [BackToAutoButton(room), BoostButton(room)]
        if room.can_learn:
            entities.append(AdoptLearnedButton(room))
        async_add_entities(entities, config_subentry_id=room.room_id)


class AllBackToAutoButton(HouseEntity, ButtonEntity):
    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "all_back_to_auto")

    async def async_press(self) -> None:
        self.house.all_back_to_auto()


class BackToAutoButton(RoomEntity, ButtonEntity):
    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "back_to_auto")

    async def async_press(self) -> None:
        self.room.back_to_auto()


class BoostButton(RoomEntity, ButtonEntity):
    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "boost")

    async def async_press(self) -> None:
        self.room.start_boost()


class AdoptLearnedButton(RoomEntity, ButtonEntity):
    """Copy the learned plan into the room's fixed schedule."""

    _attr_icon = "mdi:content-save-cog-outline"

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "adopt_learned")

    async def async_press(self) -> None:
        self.room.adopt_learned()
