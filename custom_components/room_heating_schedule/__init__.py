"""Room Heating Schedule: one preset per room from presence, alarm, time and weather."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import (
    CARD_URL,
    CONF_PLAN_DAYS,
    CONF_PLAN_WEEKDAYS,
    CONF_PLAN_WEEKEND,
    DAY_KEYS,
    DOMAIN,
    PLATFORMS,
    SERVICE_SET_SCHEDULE,
)
from .controller import HouseController
from .plan import parse_blocks

_LOGGER = logging.getLogger(__name__)

type RoomHeatingConfigEntry = ConfigEntry[HouseController]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_PLAN_TEXT = vol.Any(None, cv.string)
SET_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Optional("weekdays"): _PLAN_TEXT,
        vol.Optional("weekend"): _PLAN_TEXT,
        **{vol.Optional(day): _PLAN_TEXT for day in DAY_KEYS},
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard card and register the services."""
    await _async_register_card(hass)

    async def set_schedule(call: ServiceCall) -> None:
        await _async_set_schedule(hass, call.data)

    hass.services.async_register(
        DOMAIN, SERVICE_SET_SCHEDULE, set_schedule, schema=SET_SCHEDULE_SCHEMA
    )
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Make the card available in the dashboard card picker."""
    if getattr(hass, "http", None) is None:
        return  # tests, or no web server
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig
    except ImportError:  # pragma: no cover
        return
    path = Path(__file__).parent / "frontend" / "room-heating-card.js"
    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(path), False)]
        )
    except RuntimeError:
        # Already registered (integration reloaded).
        pass
    version = await hass.async_add_executor_job(_manifest_version)
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")


def _manifest_version() -> str:
    import json

    manifest = Path(__file__).parent / "manifest.json"
    return json.loads(manifest.read_text(encoding="utf-8")).get("version", "0")


async def _async_set_schedule(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Change a room's weekly plan from the card or an automation."""
    entity_id = data["entity_id"]
    reg_entry = er.async_get(hass).async_get(entity_id)
    if reg_entry is None or reg_entry.config_entry_id is None:
        raise ServiceValidationError(f"{entity_id} is not a room heating entity")
    entry = hass.config_entries.async_get_entry(reg_entry.config_entry_id)
    if entry is None or entry.domain != DOMAIN or not reg_entry.config_subentry_id:
        raise ServiceValidationError(f"{entity_id} does not belong to a room")

    changes: dict[str, Any] = {}
    try:
        if "weekdays" in data:
            changes[CONF_PLAN_WEEKDAYS] = _clean(data["weekdays"])
        if "weekend" in data:
            changes[CONF_PLAN_WEEKEND] = _clean(data["weekend"])
        days = {day: _clean(data[day]) for day in DAY_KEYS if day in data}
        if days:
            changes[CONF_PLAN_DAYS] = days
    except ValueError as err:
        raise ServiceValidationError(f"Invalid schedule: {err}") from err
    if changes:
        house: HouseController = entry.runtime_data
        house.update_room(reg_entry.config_subentry_id, changes)


def _clean(text: str | None) -> str:
    """Validate and normalise a plan text ("06:00-08:00, 18:00-22:00")."""
    from .plan import format_blocks

    return format_blocks(parse_blocks(text))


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
