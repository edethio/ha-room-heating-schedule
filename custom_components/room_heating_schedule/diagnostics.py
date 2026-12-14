"""Diagnostics download for Room Heating Schedule."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import RoomHeatingConfigEntry

TO_REDACT = {"persons", "owners", "notify_entities"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RoomHeatingConfigEntry
) -> dict[str, Any]:
    house = entry.runtime_data
    rooms = {}
    for room in house.rooms.values():
        decision = room.decision
        rooms[room.name] = {
            "config": async_redact_data(room.config, TO_REDACT),
            "decision": {
                "preset": decision.preset.value if decision and decision.preset else None,
                "reason": decision.reason.value if decision else None,
            },
            "plan_source": room.plan_source,
            "lead_minutes": room.lead,
            "learn_mode": room.learn_mode,
            "learning_days": room.model.days_seen,
            "asleep": room.asleep,
            "occupied": room.occupied,
            "frost_active": room.frost_active,
            "mould_risk": room.mould_risk,
            "hold_until": room.hold_until.isoformat() if room.hold_until else None,
            "boost_until": room.boost_until.isoformat() if room.boost_until else None,
        }
    return {
        "house": async_redact_data(house.config, TO_REDACT),
        "state": {
            "heating_mode": house.heating_mode.value,
            "house_state": house.state.value,
            "season_on": house.season_on,
            "outdoor_mean": house.outdoor_mean,
            "dry_run": house.dry_run,
            "heat_source": house.source_status(),
            "lead_factor": house.lead_factor(),
            "forecast_points": len(house.forecast),
            "party_until": house.party_until.isoformat() if house.party_until else None,
        },
        "rooms": rooms,
    }
