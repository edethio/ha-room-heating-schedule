"""Switches for Room Heating Schedule."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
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
    async_add_entities([DryRunSwitch(house), PartySwitch(house)])
    for room in house.rooms.values():
        entities: list[SwitchEntity] = [RoomAutomaticSwitch(room), GuestsSwitch(room)]
        if room.can_detect_sleep:
            entities.append(SleepDetectionSwitch(room))
        if room.child_locks:
            entities.append(ChildLockSwitch(room))
        async_add_entities(entities, config_subentry_id=room.room_id)


class DryRunSwitch(HouseEntity, SwitchEntity):
    """While on, the brain only calculates and never touches a thermostat."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "dry_run")

    @property
    def is_on(self) -> bool:
        return self.house.dry_run

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.house.set_dry_run(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.house.set_dry_run(False)


class RoomAutomaticSwitch(RoomEntity, SwitchEntity):
    """Turn the automation off for one room."""

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "automatic")

    @property
    def is_on(self) -> bool:
        return self.room.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.room.set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.room.set_enabled(False)


class SleepDetectionSwitch(RoomEntity, SwitchEntity):
    """Detect sleep from presence and activity instead of fixed bedtimes."""

    _attr_icon = "mdi:sleep"

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "sleep_detection")

    @property
    def is_on(self) -> bool:
        return self.room.sleep_enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.room.set_sleep_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.room.set_sleep_enabled(False)


class PartySwitch(HouseEntity, SwitchEntity):
    """Party: living rooms stay comfortable until 02:00."""

    _attr_icon = "mdi:party-popper"

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "party")

    @property
    def is_on(self) -> bool:
        return self.house.party_active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        until = self.house.party_until
        return {"until": until.isoformat() if until else None}

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.house.set_party(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.house.set_party(False)


class GuestsSwitch(RoomEntity, SwitchEntity):
    """Guests in the room: comfort all day, ignores schedule and owner."""

    _attr_icon = "mdi:account-multiple"

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "guests")
        self._attr_entity_registry_enabled_default = room.room_type == "guest"

    @property
    def is_on(self) -> bool:
        return self.room.guests

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.room.set_guests(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.room.set_guests(False)


class ChildLockSwitch(RoomEntity, SwitchEntity):
    """All linked child locks of the room's thermostats at once."""

    _attr_icon = "mdi:lock"

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "child_lock")

    @property
    def is_on(self) -> bool | None:
        return self.room.child_lock_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.room.async_set_child_lock(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.room.async_set_child_lock(False)
