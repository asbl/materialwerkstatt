"""Reine Reminder-Logik des Erinnerungen-Plugins.

Berechnung (``due_reminders``) und Benachrichtigung (``ReminderNotifier``) sind
getrennt, damit Tests ohne ``notify-send`` laufen. Bestätigte Zustellungen
werden pro Tag in ``reminders.json`` festgehalten.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import subprocess
import threading
from datetime import UTC, date, datetime, timedelta
from time import monotonic
from typing import Any, Callable

logger = logging.getLogger(__name__)

MAX_BODY = 240
SUMMARY_NAMES = 5
REMINDER_RETENTION_DAYS = 7
DELIVERY_RETRY_SECONDS = 60


def _parse_start(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def reminder_horizon(now: datetime, window_minutes: int) -> datetime:
    return now.astimezone(UTC) + timedelta(minutes=window_minutes)


def _task_summary(today: date, task_items: list[dict[str, Any]], *,
                  due: int, planned: int) -> dict[str, Any]:
    """Eine Sammelmeldung fuer alle TODOs des Tages statt eines Popups pro Aufgabe.

    Der Key haengt vom Inhalt ab: Kommt spaeter eine Aufgabe hinzu oder wird sie
    geaendert, geht eine neue Sammelmeldung raus (Dedup pro Tag bleibt erhalten).
    """
    fingerprint = "\0".join(
        f"{item['key']}\0{item['title']}\0{item['body']}"
        for item in sorted(task_items, key=lambda item: item["key"])
    )
    digest = hashlib.sha1(fingerprint.encode("utf-8")).hexdigest()[:8]
    total = len(task_items)
    counts = []
    if due:
        counts.append(f"{due} fällig")
    if planned:
        counts.append(f"{planned} eingeplant")
    prefix = f"{', '.join(counts)} · " if counts else ""
    names = [item["title"] for item in task_items[:SUMMARY_NAMES]]
    hidden = total - len(names)
    suffix = f" … +{hidden} weitere" if hidden else ""
    body = ", ".join(names)[:max(0, MAX_BODY - len(prefix) - len(suffix))].rstrip(", ")
    return {
        "key": f"tasks:{today.isoformat()}:{digest}",
        "title": f"{total} {'Aufgabe' if total == 1 else 'Aufgaben'} heute",
        "body": prefix + body + suffix,
        "start": "",
    }


def due_reminders(events, tasks, *, now: datetime, window_minutes: int = 15,
                  today: date | None = None) -> list[dict[str, Any]]:
    """Termine einzeln, heute faellige TODOs als eine Sammelmeldung.

    Feiertage, ausgefallene Stunden und TODOs als Termineintraege werden nicht erinnert.
    """
    today = today or now.date()
    window_start = now.astimezone(UTC)
    horizon = reminder_horizon(now, window_minutes)
    items: list[dict[str, Any]] = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        if event.get("kind") == "todo" or event.get("holiday") or event.get("cancelled"):
            continue
        start = _parse_start(event.get("start"))
        if start is None or not window_start <= start.astimezone(UTC) <= horizon:
            continue
        title = str(event.get("title") or "(ohne Titel)")
        body = f"{start.astimezone(now.tzinfo):%H:%M} Uhr"
        if event.get("location"):
            body += f" · {event['location']}"
        calendar = str(event.get("calendar") or "")
        if calendar and calendar != "Lokale Termine":
            body += f" · Kalender: {calendar}"
        items.append({
            "key": f"event:{event.get('key') or event.get('uid') or title}@{start.isoformat()}",
            "title": title,
            "body": body[:MAX_BODY],
            "start": start.isoformat(),
        })
    items.sort(key=lambda item: datetime.fromisoformat(item["start"]).timestamp())
    task_items: list[dict[str, Any]] = []
    due = planned = 0
    for task in tasks or []:
        if not isinstance(task, dict):
            continue
        start_date = str(task.get("startDate") or "")[:10]
        planned_date = str(task.get("plannedDate") or "")[:10]
        if start_date != today.isoformat() and planned_date != today.isoformat():
            continue
        title = str(task.get("title") or "TODO")
        if start_date == today.isoformat():
            body = "Heute fällig"
            due += 1
        else:
            body = "Heute eingeplant" + (f" · fällig am {start_date}" if start_date else "")
            planned += 1
        lesson = task.get("lesson")
        if isinstance(lesson, dict) and lesson.get("title"):
            body += f" · {lesson['title']}"
        task_items.append({
            "key": f"task:{task.get('id') or task.get('key') or title}",
            "title": title,
            "body": body[:MAX_BODY],
            "start": "",
        })
    if task_items:
        items.append(_task_summary(today, task_items, due=due, planned=planned))
    return items


def default_notify(title: str, body: str) -> bool:
    """Meldet, ob der Desktop-Dienst die Benachrichtigung angenommen hat."""
    binary = shutil.which("notify-send")
    if not binary:
        logger.warning("Desktop-Erinnerung konnte nicht gesendet werden: notify-send fehlt")
        return False
    try:
        result = subprocess.run(
            [binary, "--print-id", "--app-name=Material-UI", "--icon=appointment-soon",
             "--", title.replace("\0", "\ufffd"), body.replace("\0", "\ufffd")],
            timeout=5, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError as error:
        logger.warning("notify-send fehlgeschlagen (Exitcode %d)", error.returncode)
        return False
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        logger.warning("notify-send fehlgeschlagen (%s)", type(error).__name__)
        return False
    notification_id = result.stdout.strip()
    if not notification_id.isdigit() or not notification_id.strip(b"0"):
        logger.warning("notify-send hat keine gültige Benachrichtigungs-ID zurückgegeben")
        return False
    return True


def _stored_keys(data: dict, day: str) -> set[str]:
    keys = data.get(day)
    return {str(key) for key in keys} if isinstance(keys, list) else set()


class ReminderNotifier:
    """Dedup pro Tag ueber ``reminders.json``; ``notify`` ist fuer Tests austauschbar."""

    def __init__(self, storage, *, notify: Callable[[str, str], bool] | None = None):
        self.storage = storage
        self._notify = notify or default_notify
        self._lock = threading.Lock()
        self._pending: dict[str, set[str]] = {}
        self._retry_at = 0.0

    def waiting_to_retry(self) -> bool:
        return monotonic() < self._retry_at

    def tick(self, items, *, today: date) -> list[dict[str, Any]]:
        with self._lock:
            return self._tick(items, today=today)

    def _tick(self, items, *, today: date) -> list[dict[str, Any]]:
        day = today.isoformat()
        yesterday = (today - timedelta(days=1)).isoformat()
        path = self.storage.shared_path("reminders.json")
        data = self.storage.read_json(path, default={})
        if not isinstance(data, dict):
            data = {}
        notified = _stored_keys(data, day) | self._pending.get(day, set())
        # Termine kurz nach Mitternacht können bereits am Vortag gemeldet worden sein.
        previous = _stored_keys(data, yesterday) | self._pending.get(yesterday, set())
        if self.waiting_to_retry():
            items = ()
        sent: list[dict[str, Any]] = []
        for item in items or ():
            key = str(item.get("key") or "")
            if not key or key in notified or (item.get("start") and key in previous):
                continue
            if not self._notify(str(item.get("title") or ""), str(item.get("body") or "")):
                self._retry_at = monotonic() + DELIVERY_RETRY_SECONDS
                break
            notified.add(key)
            self._pending.setdefault(day, set()).add(key)
            sent.append(item)
        cutoff = (today - timedelta(days=REMINDER_RETENTION_DAYS)).isoformat()
        pruned = {key: value for key, value in data.items() if isinstance(key, str) and key >= cutoff}
        for sent_day, keys in self._pending.items():
            if sent_day >= cutoff:
                pruned[sent_day] = sorted(_stored_keys(pruned, sent_day) | keys)
        # private=True (0600): Keys koennen als Fallback Termintitel enthalten.
        try:
            if pruned != data:
                self.storage.write_json(path, pruned, private=True)
        except OSError:
            logger.warning("Versandstatus der Desktop-Erinnerungen konnte nicht gespeichert werden")
        else:
            self._pending.clear()
        return sent

    def sent_on(self, today: date) -> list[str]:
        day = today.isoformat()
        with self._lock:
            data = self.storage.read_json(self.storage.shared_path("reminders.json"), default={})
            saved = _stored_keys(data, day) if isinstance(data, dict) else set()
            return sorted(saved | self._pending.get(day, set()))
