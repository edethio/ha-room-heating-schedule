"""Notifications for Room Heating Schedule.

Each problem has a key (e.g. ``window_open:<room>``). A message goes out once
when the problem starts; when it ends the persistent notification is removed
and the next occurrence is reported again.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_NOTIFY_EVENTS,
    CONF_NOTIFY_PERSISTENT,
    CONF_NOTIFY_TARGETS,
    DOMAIN,
    NOTIFY_EVENTS,
)

_LOGGER = logging.getLogger(__name__)

_TEXT = {
    "en": {
        "window_open": ("Window open", "{room}: the window has been open for {minutes} minutes."),
        "not_warming": ("Room not getting warm", "{room} is at {current} °C instead of {target} °C after three hours."),
        "offline": ("Thermostat offline", "{room}: {entity} has not responded for 30 minutes."),
        "battery": ("Battery low", "{room}: {entity} is at {value} %."),
        "source_fault": ("Heating fault", "The heat source reports a fault ({state})."),
        "frost": ("Frost protection", "{room} is at {current} °C. Frost protection is heating."),
    },
    "de": {
        "window_open": ("Fenster offen", "{room}: Das Fenster ist seit {minutes} Minuten offen."),
        "not_warming": ("Raum wird nicht warm", "{room} hat nach drei Stunden {current} °C statt {target} °C."),
        "offline": ("Thermostat nicht erreichbar", "{room}: {entity} meldet sich seit 30 Minuten nicht."),
        "battery": ("Batterie schwach", "{room}: {entity} hat noch {value} %."),
        "source_fault": ("Störung der Heizung", "Der Wärmeerzeuger meldet eine Störung ({state})."),
        "frost": ("Frostschutz", "{room} hat {current} °C. Der Frostschutz heizt."),
    },
}


class Notifier:
    """Send each problem once and clear it again."""

    def __init__(self, hass: HomeAssistant, config: dict[str, Any]) -> None:
        self.hass = hass
        self.targets: list[str] = list(config.get(CONF_NOTIFY_TARGETS) or [])
        events = config.get(CONF_NOTIFY_EVENTS)
        self.events: set[str] = set(NOTIFY_EVENTS if events is None else events)
        self.persistent: bool = bool(config.get(CONF_NOTIFY_PERSISTENT, True))
        self.active: set[str] = set()

    @property
    def enabled(self) -> bool:
        return bool(self.events) and (self.persistent or bool(self.targets))

    @callback
    def update(self, key: str, event: str, active: bool, **fields: Any) -> None:
        if event not in self.events:
            active = False
        if active and key not in self.active:
            self.active.add(key)
            self._send(key, event, fields)
        elif not active and key in self.active:
            self.active.discard(key)
            if self.persistent:
                persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_{key}")

    def _send(self, key: str, event: str, fields: dict[str, Any]) -> None:
        lang = "de" if (self.hass.config.language or "").startswith("de") else "en"
        title, template = _TEXT[lang][event]
        try:
            message = template.format(**fields)
        except (KeyError, IndexError):
            message = template
        if self.persistent:
            persistent_notification.async_create(
                self.hass, message, title=title, notification_id=f"{DOMAIN}_{key}"
            )
        for target in self.targets:
            self.hass.async_create_task(self._async_notify(target, title, message))

    async def _async_notify(self, target: str, title: str, message: str) -> None:
        try:
            if target.startswith("notify.") and self.hass.states.get(target) is not None:
                await self.hass.services.async_call(
                    "notify",
                    "send_message",
                    {"entity_id": target, "title": title, "message": message},
                    blocking=True,
                )
            else:
                # Legacy notify service, e.g. "notify.mobile_app_pixel".
                service = target.split(".", 1)[-1]
                await self.hass.services.async_call(
                    "notify", service, {"title": title, "message": message}, blocking=True
                )
        except HomeAssistantError as err:
            _LOGGER.warning("Notification to %s failed: %s", target, err)
