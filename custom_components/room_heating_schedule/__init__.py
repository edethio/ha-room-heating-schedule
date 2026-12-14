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
    CONF_SHOW_PANEL,
    DAY_KEYS,
    DEFAULT_TEMP_HOLD,
    DOMAIN,
    PANEL_URL,
    PLATFORMS,
    SERVICE_SET_SCHEDULE,
    SERVICE_SET_TEMPERATURE,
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


SET_TEMPERATURE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("temperature"): vol.All(vol.Coerce(float), vol.Range(min=0, max=35)),
        vol.Optional("duration", default=DEFAULT_TEMP_HOLD): vol.All(
            vol.Coerce(float), vol.Range(min=5, max=24 * 60)
        ),
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard card and register the services."""
    await _async_register_card(hass)

    async def set_schedule(call: ServiceCall) -> None:
        await _async_set_schedule(hass, call.data)

    async def set_temperature(call: ServiceCall) -> None:
        house, room_id = _room_of(hass, call.data["entity_id"])
        await house.rooms[room_id].async_set_temperature(
            call.data["temperature"], call.data["duration"]
        )

    hass.services.async_register(
        DOMAIN, SERVICE_SET_SCHEDULE, set_schedule, schema=SET_SCHEDULE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_TEMPERATURE, set_temperature, schema=SET_TEMPERATURE_SCHEMA
    )
    return True


def _room_of(hass: HomeAssistant, entity_id: str) -> tuple[HouseController, str]:
    """House and room id for any entity of a room."""
    reg_entry = er.async_get(hass).async_get(entity_id)
    if reg_entry is None or reg_entry.config_entry_id is None:
        raise ServiceValidationError(f"{entity_id} is not a room heating entity")
    entry = hass.config_entries.async_get_entry(reg_entry.config_entry_id)
    if (
        entry is None
        or entry.domain != DOMAIN
        or not reg_entry.config_subentry_id
        or not hasattr(entry, "runtime_data")
        or reg_entry.config_subentry_id not in entry.runtime_data.rooms
    ):
        raise ServiceValidationError(f"{entity_id} does not belong to a room")
    return entry.runtime_data, reg_entry.config_subentry_id


async def _async_register_panel(hass: HomeAssistant, show: bool) -> None:
    """Sidebar panel with all rooms and the graphical week editor."""
    if getattr(hass, "http", None) is None:
        return
    try:
        from homeassistant.components import frontend
    except ImportError:  # pragma: no cover
        return
    if not show:
        frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
        return
    if PANEL_URL in hass.data.get("frontend_panels", {}):
        return
    version = await hass.async_add_executor_job(_manifest_version)
    frontend.async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title="Heizung" if (hass.config.language or "").startswith("de") else "Heating",
        sidebar_icon="mdi:radiator",
        frontend_url_path=PANEL_URL,
        config={
            "_panel_custom": {
                "name": "room-heating-panel",
                "module_url": f"{CARD_URL}?v={version}",
                "embed_iframe": False,
                "trust_external": False,
            }
        },
        require_admin=False,
    )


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
    house, room_id = _room_of(hass, data["entity_id"])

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
        house.update_room(room_id, changes)


def _clean(text: str | None) -> str:
    """Validate and normalise a plan text ("06:00-08:00, 18:00-22:00")."""
    from .plan import NO_COMFORT, format_blocks

    if text is not None and text.strip() == NO_COMFORT:
        return NO_COMFORT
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
    try:
        await _async_register_panel(hass, bool(house.config.get(CONF_SHOW_PANEL, True)))
    except Exception:
        _LOGGER.debug("Could not register the heating panel", exc_info=True)
    # Adding, changing or removing a room, or changing the house settings,
    # reloads the whole entry so every controller starts from clean config.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RoomHeatingConfigEntry) -> bool:
    """Unload the entry and flush pending state to disk."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and getattr(hass, "http", None) is not None:
        from homeassistant.components import frontend

        frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    if unloaded:
        await entry.runtime_data.async_flush()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: RoomHeatingConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
