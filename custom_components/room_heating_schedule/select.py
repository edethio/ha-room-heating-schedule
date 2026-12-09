"""Heating mode select for Room Heating Schedule."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomHeatingConfigEntry
from .controller import HouseController
from .entity import HouseEntity
from .logic import HeatingMode


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([HeatingModeSelect(entry.runtime_data)])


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
