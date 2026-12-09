"""Shared fixtures."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall

CLIMATE = "climate.thimo"
PRESETS = ["comfort", "eco", "sleep", "away", "boost", "none"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Load integrations from custom_components."""


class FakeClimate:
    """A minimal stand-in for a Better Thermostat entity."""

    def __init__(self, hass: HomeAssistant, entity_id: str = CLIMATE) -> None:
        self.hass = hass
        self.entity_id = entity_id
        self.calls: list[tuple[str, str]] = []
        self.set("heat", "eco", 18.0)
        hass.services.async_register("climate", "set_preset_mode", self._preset)
        hass.services.async_register("climate", "set_hvac_mode", self._hvac)

    def set(self, hvac: str, preset: str, temp: float, context: Any = None) -> None:
        self.hass.states.async_set(
            self.entity_id,
            hvac,
            {
                "preset_mode": preset,
                "preset_modes": PRESETS,
                "temperature": temp,
                "current_temperature": 19.5,
            },
            context=context,
        )

    @property
    def state(self):
        return self.hass.states.get(self.entity_id)

    async def _preset(self, call: ServiceCall) -> None:
        preset = call.data["preset_mode"]
        self.calls.append(("preset", preset))
        temps = {"comfort": 21.0, "eco": 18.0, "sleep": 17.0, "away": 15.0, "boost": 24.0}
        self.set(self.state.state, preset, temps.get(preset, 20.0), call.context)

    async def _hvac(self, call: ServiceCall) -> None:
        mode = call.data["hvac_mode"]
        self.calls.append(("hvac", mode))
        st = self.state
        self.set(mode, st.attributes["preset_mode"], st.attributes["temperature"], call.context)


@pytest.fixture
def fake_climate(hass: HomeAssistant) -> FakeClimate:
    return FakeClimate(hass)
