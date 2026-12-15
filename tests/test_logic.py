"""Unit tests for the pure decision logic."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta

import pytest

from custom_components.room_heating_schedule.logic import (
    Decision,
    HeatingMode,
    HouseState,
    Preset,
    Reason,
    RoomInputs,
    decide,
    heating_season,
    hold_until,
    house_state,
    in_time_window,
    next_occurrence,
    parse_time,
    rolling_mean,
)

BASE = RoomInputs(
    enabled=True,
    window_open=False,
    heating_mode=HeatingMode.AUTO,
    heating_season=True,
    house_state=HouseState.HOME,
    boost_active=False,
    hold_active=False,
    in_sleep_window=False,
    comfort_time=True,
    has_occupancy=False,
    occupied=False,
)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, Decision(Preset.COMFORT, Reason.COMFORT_TIME)),
        ({"comfort_time": False}, Decision(Preset.HOME, Reason.ECO_TIME)),
        (
            {"comfort_time": False, "has_occupancy": True, "occupied": True},
            Decision(Preset.ACTIVITY, Reason.ACTIVITY),
        ),
        ({"has_occupancy": True}, Decision(Preset.ECO, Reason.ROOM_EMPTY)),
        (
            {"has_occupancy": True, "occupied": True},
            Decision(Preset.COMFORT, Reason.COMFORT_TIME),
        ),
        ({"in_sleep_window": True}, Decision(Preset.SLEEP, Reason.BEDTIME)),
        ({"house_state": HouseState.NIGHT}, Decision(Preset.SLEEP, Reason.HOUSE_NIGHT)),
        ({"house_state": HouseState.AWAY}, Decision(Preset.AWAY, Reason.HOUSE_AWAY)),
        ({"hold_active": True}, Decision(None, Reason.MANUAL)),
        ({"boost_active": True}, Decision(Preset.BOOST, Reason.BOOST)),
        ({"heating_mode": HeatingMode.VACATION}, Decision(Preset.AWAY, Reason.VACATION)),
        ({"heating_season": False}, Decision(Preset.OFF, Reason.SUMMER)),
        ({"heating_mode": HeatingMode.OFF}, Decision(Preset.OFF, Reason.HEATING_OFF)),
        ({"window_open": True}, Decision(None, Reason.WINDOW_OPEN)),
        ({"enabled": False}, Decision(None, Reason.DISABLED)),
    ],
)
def test_decide_single_input(changes: dict, expected: Decision) -> None:
    assert decide(replace(BASE, **changes)) == expected


def test_priority_order() -> None:
    """Each rule beats every rule below it."""
    everything = replace(
        BASE,
        window_open=True,
        heating_mode=HeatingMode.VACATION,
        heating_season=False,
        house_state=HouseState.AWAY,
        boost_active=True,
        hold_active=True,
        in_sleep_window=True,
        has_occupancy=True,
    )
    assert decide(everything).reason is Reason.WINDOW_OPEN
    assert decide(replace(everything, window_open=False)).reason is Reason.SUMMER
    step = replace(everything, window_open=False, heating_season=True)
    assert decide(step).reason is Reason.VACATION
    step = replace(step, heating_mode=HeatingMode.AUTO)
    assert decide(step).reason is Reason.BOOST
    step = replace(step, boost_active=False)
    assert decide(step).reason is Reason.MANUAL
    step = replace(step, hold_active=False)
    assert decide(step).reason is Reason.HOUSE_AWAY
    step = replace(step, house_state=HouseState.HOME)
    assert decide(step).reason is Reason.BEDTIME


def test_house_state() -> None:
    away = ["armed_away", "away"]
    night = ["armed_night", "night"]
    assert house_state("night", away, night, True) is HouseState.NIGHT
    assert house_state("Away", away, night, True) is HouseState.AWAY
    assert house_state("disarmed", away, night, True) is HouseState.HOME
    assert house_state("home", away, night, False) is HouseState.AWAY
    assert house_state(None, away, night, True) is HouseState.HOME


def test_heating_season_hysteresis() -> None:
    assert heating_season(15.9, True, 16, 2) is True
    assert heating_season(16.0, True, 16, 2) is False
    assert heating_season(15.0, False, 16, 2) is False
    assert heating_season(13.9, False, 16, 2) is True
    assert heating_season(None, False, 16, 2) is False


def test_time_window_wraps_midnight() -> None:
    assert in_time_window(time(23, 0), time(22, 0), time(6, 30))
    assert in_time_window(time(5, 0), time(22, 0), time(6, 30))
    assert not in_time_window(time(12, 0), time(22, 0), time(6, 30))
    assert in_time_window(time(14, 0), time(13, 0), time(15, 0))
    assert not in_time_window(time(14, 0), None, time(15, 0))


def test_hold_until() -> None:
    now = datetime(2026, 12, 10, 16, 0, tzinfo=UTC)
    max_hold = timedelta(hours=4)
    assert hold_until(now, max_hold, []) == now + max_hold
    soon = now + timedelta(hours=2)
    assert hold_until(now, max_hold, [soon, None]) == soon
    late = now + timedelta(hours=6)
    assert hold_until(now, max_hold, [late]) == now + max_hold


def test_helpers() -> None:
    assert parse_time("22:00:00") == time(22, 0)
    assert parse_time("6:30") == time(6, 30)
    assert parse_time("") is None
    now = datetime(2026, 12, 10, 23, 0)
    assert next_occurrence(now, time(22, 0)) == datetime(2026, 12, 11, 22, 0)
    assert next_occurrence(now, time(23, 30)) == datetime(2026, 12, 10, 23, 30)
    assert rolling_mean([(0, 10.0), (100, 20.0)], 150, 100) == 20.0
    assert rolling_mean([], 150, 100) is None
