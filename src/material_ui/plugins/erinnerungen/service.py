"""Verbindet Kalender, Desktop-Benachrichtigungen und Plugin-Einstellungen."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from material_ui.errors import InvalidInput

from .reminders import ReminderNotifier, due_reminders, reminder_horizon

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS: dict[str, Any] = {
    "desktopReminders": True,
    "notifyWhenOpen": False,
    "reminderMinutes": 15,
}


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(str(name))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Europe/Berlin")


def _window_open(windows) -> bool:
    return bool(windows is not None and windows.available and windows.live_count() > 0)


class ReminderService:
    def __init__(self, ctx, calendar) -> None:
        self.ctx = ctx
        self.calendar = calendar
        self.settings_store = ctx.settings
        self.storage = ctx.storage
        self.notifier = ReminderNotifier(self.storage)
        self._worker = None

    # -- Einstellungen ------------------------------------------------------------------

    def settings(self) -> dict[str, Any]:
        return {**DEFAULT_SETTINGS, **self.settings_store.load()}

    def settings_payload(self) -> dict[str, Any]:
        return self.settings()

    def replace_settings(self, incoming: Any) -> dict[str, Any]:
        if not isinstance(incoming, dict):
            raise InvalidInput("Einstellungen erwarten ein Objekt.")
        enabled = incoming.get("desktopReminders", DEFAULT_SETTINGS["desktopReminders"])
        if not isinstance(enabled, bool):
            raise InvalidInput("desktopReminders erwartet true oder false.")
        notify_when_open = incoming.get("notifyWhenOpen", self.settings()["notifyWhenOpen"])
        if not isinstance(notify_when_open, bool):
            raise InvalidInput("notifyWhenOpen erwartet true oder false.")
        minutes = incoming.get("reminderMinutes", DEFAULT_SETTINGS["reminderMinutes"])
        if not isinstance(minutes, int) or isinstance(minutes, bool) or not 1 <= minutes <= 120:
            raise InvalidInput("reminderMinutes erwartet eine ganze Zahl zwischen 1 und 120.")
        self.settings_store.replace({
            "desktopReminders": enabled,
            "notifyWhenOpen": notify_when_open,
            "reminderMinutes": minutes,
        })
        return self.settings_payload()

    # -- Erinnerungen ------------------------------------------------------------------

    def _delivery_state(self, settings: dict[str, Any], *, ui_open: bool) -> str:
        if not settings.get("desktopReminders"):
            return "disabled"
        if ui_open and not settings["notifyWhenOpen"]:
            return "window_open"
        if self.notifier.waiting_to_retry():
            return "retry_wait"
        return "active"

    def _timezone(self) -> ZoneInfo:
        return _zone(self.calendar.timezone() if hasattr(self.calendar, "timezone") else "Europe/Berlin")

    def tick(self, *, ui_open: bool, now: datetime | None = None) -> list[dict[str, Any]]:
        settings = self.settings()
        zone = self._timezone()
        now = now.astimezone(zone) if now is not None else datetime.now(zone)
        today = now.date()
        if self._delivery_state(settings, ui_open=ui_open) != "active":
            # Bereits zugestellte Meldungen auch während einer Versandpause speichern.
            return self.notifier.tick((), today=today)
        window_minutes = settings["reminderMinutes"]
        end = reminder_horizon(now, window_minutes).astimezone(zone).date()
        events = self.calendar.events(today.isoformat(), end.isoformat())
        tasks = self.calendar.tasks()
        items = due_reminders(events, tasks, now=now, window_minutes=window_minutes)
        return self.notifier.tick(items, today=today)

    def status_payload(self) -> dict[str, Any]:
        today = datetime.now(self._timezone()).date()
        state = self._delivery_state(self.settings(), ui_open=_window_open(self.ctx.windows))
        return {"sentToday": self.notifier.sent_on(today), "deliveryState": state}

    def start_worker(self, workers, windows, interval_seconds: int = 30) -> None:
        """Prüft in regelmäßigen Abständen, ob Erinnerungen anstehen."""
        if self._worker is not None:
            return

        def loop():
            wait_seconds = 0
            while not workers.closing.wait(wait_seconds):
                wait_seconds = interval_seconds
                try:
                    sent = self.tick(ui_open=_window_open(windows))
                    if sent:
                        logger.info("Desktop-Erinnerungen versendet: %d", len(sent))
                except Exception:
                    logger.exception("Desktop-Erinnerungen fehlgeschlagen")

        workers.start_worker(loop, ())
        self._worker = loop
