"""Vacation return date for Room Heating Schedule."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import RoomHeatingConfigEntry
from .controller import HouseController
from .entity import HouseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([VacationUntil(entry.runtime_data)])


class VacationUntil(HouseEntity, DateTimeEntity):
    """When the family comes back. Vacation ends a few hours earlier."""

    _attr_icon = "mdi:airplane-landing"

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "vacation_until")

    @property
    def native_value(self) -> datetime | None:
        return self.house.vacation_until

    async def async_set_value(self, value: datetime) -> None:
        self.house.set_vacation_until(dt_util.as_utc(value))
