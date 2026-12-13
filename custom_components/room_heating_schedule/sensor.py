"""Sensors for Room Heating Schedule."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import RoomHeatingConfigEntry
from .controller import HouseController, RoomController
from .entity import HouseEntity, RoomEntity
from .logic import HouseState, Preset, Reason
from .plan import format_blocks


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    house = entry.runtime_data
    async_add_entities(
        [HouseStateSensor(house), OutdoorMeanSensor(house), HeatDemandSensor(house)]
    )
    for room in house.rooms.values():
        async_add_entities(
            [
                RoomPresetSensor(room),
                RoomReasonSensor(room),
                RoomAutoResumeSensor(room),
                RoomNextChangeSensor(room),
                RoomPreheatSensor(room),
            ],
            config_subentry_id=room.room_id,
        )


class HouseStateSensor(HouseEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [s.value for s in HouseState]

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "house_state")

    @property
    def native_value(self) -> str:
        return self.house.state.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "alarm_state": self.house.alarm_state,
            "anyone_home": self.house.anyone_home,
        }


class OutdoorMeanSensor(HouseEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "outdoor_mean")

    @property
    def native_value(self) -> float | None:
        return self.house.outdoor_mean


class RoomPresetSensor(RoomEntity, SensorEntity):
    """The preset the brain wants. Unknown while the room is left alone."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [p.value for p in Preset]

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "desired_preset")

    @property
    def native_value(self) -> str | None:
        decision = self.room.decision
        if decision is None or decision.preset is None:
            return None
        return decision.preset.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        decision = self.room.decision
        target = None
        if decision is not None and decision.preset not in (None, Preset.OFF):
            target = self.room.presets[decision.preset]
        return {
            "climate_entity": self.room.climate,
            "thermostat_preset": target,
            "dry_run": self.room.house.dry_run,
        }


class RoomReasonSensor(RoomEntity, SensorEntity):
    """Why the room is where it is, for the dashboard."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [r.value for r in Reason]

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "reason")

    @property
    def native_value(self) -> str | None:
        decision = self.room.decision
        return decision.reason.value if decision else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Everything the dashboard card needs about the room."""
        room = self.room
        now_local = dt_util.now()
        day = now_local.weekday()
        climate = self.hass.states.get(room.climate)
        decision = room.decision
        return {
            "room_heating": True,
            "room_type": room.room_type,
            "climate_entity": room.climate,
            "preset": decision.preset.value if decision and decision.preset else None,
            "occupied": room.occupied,
            "window_open": room.window_open or room.window_drop_until is not None,
            "asleep": room.asleep,
            "humidity": room.humidity,
            "ventilate": room.ventilate,
            "current_temperature": (
                climate.attributes.get("current_temperature") if climate else None
            ),
            "target_temperature": climate.attributes.get("temperature") if climate else None,
            "plan_source": room.plan_source,
            "plan_today": [list(b) for b in room.active_week()[day]],
            "plan_week": [format_blocks(d) for d in room.active_week()],
            "fixed_week": [format_blocks(d) for d in room.fixed_week],
            "learned_today": [list(b) for b in room.model.blocks(day)],
            "learned_week": [format_blocks(d) for d in room.learned_week()],
            "learning_mode": room.learn_mode if room.can_learn else None,
            "learning_days": room.model.days_seen,
            "preheat_minutes": room.lead,
            "start_boost_minutes": room.start_boost_minutes,
            "next_change": (
                room.plan.next_change.isoformat()
                if room.plan and room.plan.next_change
                else None
            ),
            "auto_resumes": (
                (room.boost_until or room.hold_until).isoformat()
                if (room.boost_until or room.hold_until)
                else None
            ),
            "suggested_temperatures": room.suggested_temperatures(),
            "dry_run": room.house.dry_run,
        }


class RoomAutoResumeSensor(RoomEntity, SensorEntity):
    """When a manual change or boost ends and the room returns to automatic."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "auto_resumes")

    @property
    def native_value(self) -> datetime | None:
        return self.room.boost_until or self.room.hold_until


class RoomNextChangeSensor(RoomEntity, SensorEntity):
    """Next switch of the room's plan (including pre-heating)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "next_change")

    @property
    def native_value(self) -> datetime | None:
        plan = self.room.plan
        return plan.next_change if plan else None


class RoomPreheatSensor(RoomEntity, SensorEntity):
    """Learned warm-up time from eco to comfort."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 0

    def __init__(self, room: RoomController) -> None:
        super().__init__(room, "preheat_time")

    @property
    def native_value(self) -> float:
        return round(self.room.preheat_minutes, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"preheat_enabled": self.room.preheat_enabled}


class HeatDemandSensor(HouseEntity, SensorEntity):
    """How many rooms want heat right now (for the boiler, e.g. via eBUS)."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:fire"

    def __init__(self, house: HouseController) -> None:
        super().__init__(house, "heat_demand")

    @property
    def native_value(self) -> int:
        return len(self.house.heat_demand)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "rooms": self.house.heat_demand,
            "vacation_until": (
                self.house.vacation_until.isoformat() if self.house.vacation_until else None
            ),
        }
