"""Config flow, options flow and room subentry flow."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.room_heating_schedule.const import (
    CONF_BEDTIME,
    CONF_CLIMATE,
    CONF_PRESETS,
    DEFAULT_PRESETS,
    DOMAIN,
    SUBENTRY_ROOM,
)

from .conftest import CLIMATE


async def test_full_flow(hass: HomeAssistant) -> None:
    hass.states.async_set(CLIMATE, "heat")
    hass.states.async_set("climate.thara", "heat")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Heizung"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done()

    # Only one house.
    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert again["type"] is FlowResultType.ABORT

    # Add a room.
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ROOM), context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "Thimo", CONF_CLIMATE: CLIMATE, CONF_PRESETS: dict(DEFAULT_PRESETS)},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.thimo_status") is not None

    # Incomplete sleep window and duplicate thermostat are refused.
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ROOM), context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "name": "Thara",
            CONF_CLIMATE: CLIMATE,
            CONF_BEDTIME: "22:00:00",
            CONF_PRESETS: dict(DEFAULT_PRESETS),
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {
        "base": "sleep_window_incomplete",
        CONF_CLIMATE: "climate_in_use",
    }

    # Change the room.
    subentry_id = next(iter(entry.subentries))
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ROOM),
        context={"source": config_entries.SOURCE_RECONFIGURE, "subentry_id": subentry_id},
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "Thimo Zimmer", CONF_CLIMATE: CLIMATE, CONF_PRESETS: dict(DEFAULT_PRESETS)},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.subentries[subentry_id].title == "Thimo Zimmer"

    # Options flow for the house.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"away_delay": 20}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["away_delay"] == 20
