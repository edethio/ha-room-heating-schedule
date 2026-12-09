"""Room Heating Schedule: one preset per room from presence, alarm, time and weather."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import PLATFORMS
from .controller import HouseController

type RoomHeatingConfigEntry = ConfigEntry[HouseController]


async def async_setup_entry(hass: HomeAssistant, entry: RoomHeatingConfigEntry) -> bool:
    """Set up the house and its rooms."""
    house = HouseController(hass, entry)
    await house.async_load()
    house.async_setup_rooms()
    entry.runtime_data = house

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    house.async_start()
    entry.async_on_unload(house.async_stop)
    # Adding, changing or removing a room, or changing the house settings,
    # reloads the whole entry so every controller starts from clean config.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RoomHeatingConfigEntry) -> bool:
    """Unload the entry and flush pending state to disk."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_flush()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: RoomHeatingConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
