"""Config flow, options flow and room subentry flow."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.room_heating_schedule.const import (
    CONF_CLIMATE,
    CONF_PLAN_WEEKDAYS,
    CONF_PRESETS,
    CONF_ROOM_TYPE,
    DEFAULT_PRESETS,
    DOMAIN,
    SUBENTRY_ROOM,
)

from .conftest import CLIMATE


def _details(**sections: dict) -> dict:
    """A details form result with every section present, like the frontend sends."""
    base = {
        "plan": {},
        "plan_days": {},
        "presence": {},
        "surfaces": {},
        "protection": {},
        "climate_extras": {},
        "advanced": {},
        CONF_PRESETS: dict(DEFAULT_PRESETS),
    }
    base.update(sections)
    return base


async def test_full_flow(hass: HomeAssistant) -> None:
    hass.states.async_set(CLIMATE, "heat")
    hass.states.async_set("climate.thara", "heat")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "Heizung", "source": {"heat_source": "gas"}, "notifications": {}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.data["heat_source"] == "gas"
    assert "source" not in entry.data

    # Only one house.
    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert again["type"] is FlowResultType.ABORT

    # Add a room: basics, then the details pre-filled for the room type.
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ROOM), context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "Bad", CONF_ROOM_TYPE: "bathroom", CONF_CLIMATE: CLIMATE},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "details"
    assert result["description_placeholders"]["comfort"] == "22.5"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "plan": {
                CONF_PLAN_WEEKDAYS: "05:45-07:30, 20:00-22:00",
                "plan_weekend": "07:30-10:00",
                "preheat": True,
                "start_boost_minutes": 20,
            },
            "plan_days": {"fri": "05:45-07:30"},
            "presence": {"comfort_needs_presence": False, "sleep_detection": False},
            "surfaces": {"floor_climates": ["climate.bad_fussboden"]},
            "protection": {"frost_temp": 8},
            "climate_extras": {},
            "advanced": {},
            CONF_PRESETS: dict(DEFAULT_PRESETS),
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.bad_status") is not None
    subentry_id = next(iter(entry.subentries))
    data = entry.subentries[subentry_id].data
    assert data[CONF_ROOM_TYPE] == "bathroom"
    assert data["start_boost_minutes"] == 20
    assert data["plan_days"] == {"fri": "05:45-07:30"}
    assert data["floor_climates"] == ["climate.bad_fussboden"]
    assert data["frost_temp"] == 8
    assert data["heating_type"] == "radiator"

    # Duplicate thermostat is refused on the first page.
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ROOM), context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Thara", CONF_ROOM_TYPE: "kids", CONF_CLIMATE: CLIMATE}
    )
    assert result["errors"] == {CONF_CLIMATE: "climate_in_use"}

    # A broken schedule is refused on the second page.
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "Thara", CONF_ROOM_TYPE: "kids", CONF_CLIMATE: "climate.thara"},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _details(plan={CONF_PLAN_WEEKDAYS: "morgens"})
    )
    assert result["errors"] == {"base": "invalid_plan"}

    # Change the room.
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ROOM),
        context={"source": config_entries.SOURCE_RECONFIGURE, "subentry_id": subentry_id},
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "Badezimmer", CONF_ROOM_TYPE: "bathroom", CONF_CLIMATE: CLIMATE},
    )
    assert result["step_id"] == "details"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _details(plan={CONF_PLAN_WEEKDAYS: "06:00-07:00"})
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.subentries[subentry_id].title == "Badezimmer"
    assert entry.subentries[subentry_id].data[CONF_PLAN_WEEKDAYS] == "06:00-07:00"

    # Options flow for the house.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "away_delay": 20,
            "source": {"heat_source": "wood", "source_buffer_min": 50},
            "notifications": {"notify_events": ["frost"]},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["away_delay"] == 20
    assert entry.options["heat_source"] == "wood"
    assert entry.options["notify_events"] == ["frost"]
