"""Heating mode select for Room Heating Schedule."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomHeatingConfigEntry
from .const import LEARN_MODES
from .controller import HouseController, RoomController
from .entity import HouseEntity, RoomEntity
from .logic import HeatingMode


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    house = entry.runtime_data
    async_add_entities([HeatingModeSelect(house)])
    for room in house.rooms.values():
        if room.can_learn:
            async_add_entities([LearningSelect(room)], config_subentry_id=room.room_id)


class HeatingModeSelect(HouseEntity, SelectEntity):
    """Auto, Vacation or Off for the whole house."""

    _attr_options = [m.value for m in HeatingMode]

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "heating_mode")

    @property
    def current_option(self) -> str:
        return self.house.heating_mode.value

    async def async_select_option(self, option: str) -> None:
        self.house.set_heating_mode(HeatingMode(option))


class LearningSelect(RoomEntity, SelectEntity):
    """Learning from the presence sensor: off, suggest only, or automatic."""

    _attr_options = list(LEARN_MODES)
    _attr_icon = "mdi:school-outline"

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "learning")

    @property
    def current_option(self) -> str:
        return self.room.learn_mode

    async def async_select_option(self, option: str) -> None:
        self.room.set_learn_mode(option)
