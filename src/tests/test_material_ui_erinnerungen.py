"""Erinnerungen-Plugin: Desktop-Erinnerungen bei geschlossener UI ueber @calendar >= 0.3.0."""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from subprocess import CompletedProcess
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from material_ui.app import create_app
from material_ui.config import AppConfig


@pytest.fixture()
def repo(tmp_path):
    previous_modules = {name: module for name, module in sys.modules.items()
                        if name.startswith("material_ui_plugins.")}
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "unterricht").mkdir()
    (repo / "unterricht" / "a.qmd").write_text("---\ntitle: A\n---\nText\n", encoding="utf-8")
    yield repo
    sys.modules.update(previous_modules)


@pytest.fixture()
def app(repo):
    application = create_app(config=AppConfig(repo))
    application.testing = True
    application.test_client().get("/api/plugins")  # Plugins laden
    yield application
    application.extensions["material_runtime"].close()
    for module in [name for name in sys.modules if name.startswith("material_ui_plugins.")]:
        del sys.modules[module]


def _contexts(application):
    return application.extensions["material_runtime"].plugins.contexts


def _kalender_service(application):
    return _contexts(application)["kalender"].own_service


def _reminder_service(application):
    return _contexts(application)["erinnerungen"].own_service


def test_plugin_loads_and_depends_on_calendar(app):
    plugins = app.test_client().get("/api/plugins").get_json()["plugins"]
    by_id = {entry["id"]: entry for entry in plugins}
    assert by_id["erinnerungen"]["status"] == "loaded"
    assert by_id["kalender"]["status"] == "loaded" and by_id["kalender"]["version"] == "0.3.0"
    depends = by_id["erinnerungen"]["dependsOn"]
    assert any(entry.get("target") == "@calendar" and entry.get("constraint") == ">=0.3.0" for entry in depends)


def test_settings_routes_defaults_and_validation(app):
    client = app.test_client()
    masked = client.get("/api/plugins/erinnerungen/settings").get_json()
    assert masked == {"desktopReminders": True, "notifyWhenOpen": False, "reminderMinutes": 15}
    settings = {"desktopReminders": False, "notifyWhenOpen": True, "reminderMinutes": 30}
    ok = client.post("/api/plugins/erinnerungen/settings", json=settings)
    assert ok.status_code == 200
    assert ok.get_json() == settings
    assert client.post("/api/plugins/erinnerungen/settings", json={
        "desktopReminders": False, "reminderMinutes": 30,
    }).get_json() == settings
    for bad in ({"desktopReminders": "an"}, {"notifyWhenOpen": 1},
                {"reminderMinutes": 0}, {"reminderMinutes": 121},
                {"reminderMinutes": 15.5}, {"reminderMinutes": True}, "keine-angabe"):
        assert client.post("/api/plugins/erinnerungen/settings", json=bad).status_code == 400


def test_due_reminders_selects_window_events_and_today_tasks():
    from material_ui_plugins.erinnerungen.reminders import due_reminders

    zone = ZoneInfo("Europe/Berlin")
    now = datetime(2026, 11, 21, 9, 0, tzinfo=zone)
    events = [
        {"key": "a", "title": "Mathe", "start": "2026-11-21T09:10:00+01:00", "startDate": "2026-11-21", "kind": "event"},
        {"key": "b", "title": "Zu spaet", "start": "2026-11-21T12:00:00+01:00", "startDate": "2026-11-21"},
        {"key": "c", "title": "Anderer Tag", "start": "2026-11-20T09:10:00+01:00", "startDate": "2026-11-20"},
        {"key": "d", "title": "Ferien", "start": "2026-11-21T09:05:00+01:00", "startDate": "2026-11-21", "holiday": True},
        {"key": "e", "title": "Ausfall", "start": "2026-11-21T09:05:00+01:00", "startDate": "2026-11-21", "cancelled": True},
        {"key": "f", "title": "Todo als Termin", "start": "2026-11-21T09:05:00+01:00", "startDate": "2026-11-21", "kind": "todo"},
        {"key": "g", "title": "Kein Zeitstempel", "start": "", "startDate": "2026-11-21"},
    ]
    tasks = [
        {"id": "1", "title": "Heft kontrollieren", "startDate": "2026-11-21"},
        {"id": "2", "title": "Morgen faellig", "startDate": "2026-11-22"},
        {"id": "3", "title": "Heute eingeplant", "plannedDate": "2026-11-21"},
        {"id": "4", "title": "Popup bearbeiten", "startDate": "2026-11-25", "plannedDate": "2026-11-21",
         "lesson": {"title": "3. Stunde MA", "start": "2026-11-21T10:00:00+01:00"}},
    ]
    items = due_reminders(events, tasks, now=now, window_minutes=15, today=now.date())
    assert items[0]["key"].startswith("event:")
    keys = {item["key"] for item in items}
    assert "event:a@2026-11-21T09:10:00+01:00" in keys
    assert not keys & {"event:b@2026-11-21T12:00:00+01:00", "event:c@2026-11-20T09:10:00+01:00"}
    assert all(not key.startswith(("event:d", "event:e", "event:f", "event:g")) for key in keys)
    bodies = {item["key"]: item["body"] for item in items}
    assert bodies["event:a@2026-11-21T09:10:00+01:00"] == "09:10 Uhr"
    # Fällige und eingeplante TODOs kommen zusammen als eine Meldung, nicht einzeln.
    summaries = [item for item in items if item["key"].startswith("tasks:2026-11-21:")]
    assert len(summaries) == 1
    assert summaries[0]["title"] == "3 Aufgaben heute"
    assert summaries[0]["body"] == (
        "1 fällig, 2 eingeplant · Heft kontrollieren, Heute eingeplant, Popup bearbeiten"
    )


def test_due_tasks_bundle_into_one_notification(repo):
    from material_ui.plugins.storage import PluginStorage
    from material_ui_plugins.erinnerungen.reminders import ReminderNotifier, due_reminders

    zone = ZoneInfo("Europe/Berlin")
    now = datetime(2026, 11, 21, 9, 0, tzinfo=zone)
    today = now.date()
    tasks = [{"id": str(i), "title": f"Aufgabe {i}", "startDate": today.isoformat()} for i in range(24)]
    items = due_reminders([], tasks, now=now, today=today)
    assert len(items) == 1
    assert items[0]["title"] == "24 Aufgaben heute"
    assert items[0]["body"].startswith("24 fällig · ")
    assert items[0]["body"].endswith(" … +19 weitere")

    storage = PluginStorage(repo / ".material-ui" / "plugins" / "erinnerungen")
    sent = []
    notifier = ReminderNotifier(storage, notify=lambda title, body: sent.append((title, body)) or True)
    assert len(notifier.tick(items, today=today)) == 1
    assert notifier.tick(items, today=today) == []
    assert sent == [("24 Aufgaben heute", items[0]["body"])]

    # Eine spaeter hinzugekommene Aufgabe loest eine weitere Sammelmeldung aus.
    changed = due_reminders([], tasks + [
        {"id": "24", "title": "Aufgabe 24", "startDate": today.isoformat()},
    ], now=now, today=today)
    assert len(changed) == 1 and changed[0]["key"] != items[0]["key"]
    assert len(notifier.tick(changed, today=today)) == 1
    assert len(sent) == 2


def test_default_notify_uses_app_name_icon_and_argument_separator(monkeypatch):
    from material_ui_plugins.erinnerungen import reminders

    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return CompletedProcess(args, 0, stdout=b"42\n")

    monkeypatch.setattr(reminders.shutil, "which", lambda name: "/usr/bin/notify-send")
    monkeypatch.setattr(reminders.subprocess, "run", run)
    assert reminders.default_notify("Elternabend", "18:00 Uhr · Aula") is True
    args, kwargs = calls[0]
    assert args[0] == "/usr/bin/notify-send"
    assert "--print-id" in args
    assert "--app-name=Material-UI" in args
    assert "--icon=appointment-soon" in args
    assert args[-3:] == ["--", "Elternabend", "18:00 Uhr · Aula"]
    assert kwargs["timeout"] == 5 and kwargs["check"] is True
    assert kwargs["stdout"] == reminders.subprocess.PIPE

    for stdout in (b"", b"0\n", b"unbekannt\n"):
        monkeypatch.setattr(
            reminders.subprocess, "run",
            lambda args, **kwargs: CompletedProcess(args, 0, stdout=stdout),
        )
        assert reminders.default_notify("x", "y") is False

    def fail(args, **kwargs):
        raise reminders.subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(reminders.subprocess, "run", fail)
    assert reminders.default_notify("x", "y") is False
    monkeypatch.setattr(reminders.shutil, "which", lambda name: None)
    assert reminders.default_notify("x", "y") is False


def test_reminder_notifier_dedups_per_day(repo):
    from material_ui_plugins.erinnerungen.reminders import ReminderNotifier
    from material_ui.plugins.storage import PluginStorage

    storage = PluginStorage(repo / ".material-ui" / "plugins" / "erinnerungen")
    sent = []

    def notify(title, body):
        sent.append((title, body))
        return True

    notifier = ReminderNotifier(storage, notify=notify)
    items = [{"key": "k1", "title": "A", "body": "b", "start": ""}]
    assert len(notifier.tick(items, today=date(2026, 11, 21))) == 1
    assert notifier.tick(items, today=date(2026, 11, 21)) == []  # gleicher Tag: Dedup
    assert len(notifier.tick(items, today=date(2026, 11, 22))) == 1  # neuer Tag: erneut
    assert sent == [("A", "b"), ("A", "b")]
    assert notifier.sent_on(date(2026, 11, 21)) == ["k1"]
    data = storage.read_json(storage.path("reminders.json"))
    assert data == {"2026-11-21": ["k1"], "2026-11-22": ["k1"]}
    # Keys koennen Termintitel enthalten -> Datei liegt schreibgeschuetzt (0600).
    assert oct(storage.path("reminders.json").stat().st_mode & 0o777) == "0o600"


def test_reminder_notifier_retries_failed_delivery_after_pause(repo, monkeypatch):
    from material_ui_plugins.erinnerungen import reminders
    from material_ui.plugins.storage import PluginStorage

    storage = PluginStorage(repo / ".material-ui" / "plugins" / "erinnerungen")
    clock = 100.0
    monkeypatch.setattr(reminders, "monotonic", lambda: clock)
    results = iter([True, False, True, True])
    notifier = reminders.ReminderNotifier(storage, notify=lambda *_: next(results))
    today = date(2026, 11, 21)
    delivered, retry, later = {"key": "delivered"}, {"key": "retry"}, {"key": "later"}
    items = [delivered, retry, later]

    assert notifier.tick(items, today=today) == [delivered]
    assert notifier.sent_on(today) == ["delivered"]
    clock += 30
    assert notifier.waiting_to_retry()
    assert notifier.tick(items, today=today) == []
    clock += 30
    assert not notifier.waiting_to_retry()
    assert notifier.tick(items, today=today) == [retry, later]
    assert notifier.sent_on(today) == ["delivered", "later", "retry"]
    assert notifier.tick(items, today=today) == []


def test_reminder_notifier_retries_storage_without_sending_again(repo, monkeypatch):
    from unittest.mock import Mock

    from material_ui_plugins.erinnerungen.reminders import ReminderNotifier
    from material_ui.plugins.storage import PluginStorage

    storage = PluginStorage(repo / ".material-ui" / "plugins" / "erinnerungen")
    notify = Mock(return_value=True)
    notifier = ReminderNotifier(storage, notify=notify)
    item = {"key": "key", "title": "Termin", "start": "2026-11-22T00:05:00+01:00"}
    today = date(2026, 11, 21)

    with monkeypatch.context() as patch:
        patch.setattr(storage, "write_json", Mock(side_effect=OSError("Schreibfehler")))
        assert notifier.tick([item], today=today) == [item]
        assert notifier.sent_on(today) == ["key"]
        assert notifier.tick([item], today=today) == []
        assert not storage.shared_path("reminders.json").exists()

    tomorrow = today + timedelta(days=1)
    assert notifier.tick([], today=tomorrow) == []
    assert storage.read_json(storage.shared_path("reminders.json")) == {today.isoformat(): ["key"]}
    assert ReminderNotifier(storage, notify=notify).tick([item], today=tomorrow) == []
    notify.assert_called_once_with("Termin", "")


def test_test_notification_route_reports_delivery_without_recording_reminder(app, monkeypatch):
    from material_ui_plugins import erinnerungen

    client = app.test_client()
    url = "/api/plugins/erinnerungen/test"
    monkeypatch.setattr(erinnerungen, "default_notify", lambda *_: False)
    assert client.post(url).status_code == 503
    monkeypatch.setattr(erinnerungen, "default_notify", lambda *_: True)
    assert client.post(url).get_json() == {"ok": True}
    assert client.get("/api/plugins/erinnerungen/status").get_json() == {
        "sentToday": [], "deliveryState": "active",
    }


def test_delivery_status_reports_window_setting_and_pause(app, monkeypatch):
    client = app.test_client()
    service = _reminder_service(app)
    url = "/api/plugins/erinnerungen/status"
    monkeypatch.setattr(service.ctx.windows, "live_count", lambda: 1)
    assert client.get(url).get_json()["deliveryState"] == "window_open"

    client.post("/api/plugins/erinnerungen/settings", json={"notifyWhenOpen": True})
    assert client.get(url).get_json()["deliveryState"] == "active"
    monkeypatch.setattr(service.notifier, "waiting_to_retry", lambda: True)
    assert client.get(url).get_json()["deliveryState"] == "retry_wait"
    client.post("/api/plugins/erinnerungen/settings", json={"desktopReminders": False})
    assert client.get(url).get_json()["deliveryState"] == "disabled"


def test_tick_finds_next_days_appointment_and_sends_only_once(app, monkeypatch):
    from unittest.mock import Mock

    service = _reminder_service(app)
    notify = Mock(return_value=True)
    monkeypatch.setattr(service.notifier, "_notify", notify)
    now = datetime(2026, 11, 21, 23, 55, tzinfo=ZoneInfo("Europe/Berlin"))
    created = app.test_client().post("/api/plugins/kalender/events", json={
        "title": "Mitternachtstermin", "date": "2026-11-22", "time": "00:05", "endTime": "00:30",
    })
    assert created.status_code == 201

    service.replace_settings({"notifyWhenOpen": True})
    assert [item["title"] for item in service.tick(ui_open=True, now=now)] == ["Mitternachtstermin"]
    assert service.tick(ui_open=True, now=now + timedelta(minutes=6)) == []
    notify.assert_called_once_with("Mitternachtstermin", "00:05 Uhr")


def test_calendar_interface_reads_events_tasks_and_timezone(app):
    runtime = app.extensions["material_runtime"]
    interface = runtime.plugins.service("calendar")
    kalender = _kalender_service(app)
    day = "2026-11-21"
    kalender.storage.write_json(kalender.storage.shared_path('local-events.json'), [
        {"key": "local:e1", "kind": "event", "title": "Elternabend", "start": "2026-11-21T18:00:00+01:00",
         "end": "2026-11-21T19:30:00+01:00", "startDate": day, "endDate": day, "allDay": False,
         "calendar": "Lokale Termine", "account": "", "location": "", "description": "", "url": "",
         "unitPath": "", "recurring": False, "status": ""},
        {"key": "local:t1", "kind": "todo", "title": "Hefte", "start": "", "end": "", "startDate": day,
         "endDate": "", "allDay": True, "calendar": "Lokale Termine", "account": "", "location": "",
         "description": "", "url": "", "unitPath": "", "recurring": False, "status": ""},
    ])
    events = interface.events(day, day)
    assert {event["title"] for event in events} == {"Elternabend", "Hefte"}
    assert [task["title"] for task in interface.tasks()] == ["Hefte"]
    assert interface.timezone() == "Europe/Berlin"


def test_tick_only_when_ui_closed_and_reads_calendar_via_interface(app, monkeypatch):
    client = app.test_client()
    kalender = _kalender_service(app)
    service = _reminder_service(app)
    sent = []

    def notify(title, body):
        sent.append(title)
        return True

    monkeypatch.setattr(service.notifier, "_notify", notify)
    zone = ZoneInfo("Europe/Berlin")
    now = datetime(2026, 11, 21, 9, 0, tzinfo=zone)
    day = now.date().isoformat()
    kalender.storage.write_json(kalender.storage.shared_path('local-events.json'), [
        {"key": "local:e1", "kind": "event", "title": "Elternabend",
         "start": (now + timedelta(minutes=10)).isoformat(), "end": (now + timedelta(minutes=70)).isoformat(),
         "startDate": day, "endDate": day, "allDay": False, "calendar": "Lokale Termine", "account": "",
         "location": "Aula", "description": "", "url": "", "unitPath": "", "recurring": False, "status": ""},
        {"key": "local:t1", "kind": "todo", "title": "Hefte einsammeln", "start": "", "end": "",
         "startDate": day, "endDate": "", "allDay": True, "calendar": "Lokale Termine", "account": "",
         "location": "", "description": "", "url": "", "unitPath": "", "recurring": False, "status": ""},
    ])
    # UI offen -> keine Erinnerung.
    assert service.tick(ui_open=True, now=now) == [] and sent == []
    # UI geschlossen -> Termin einzeln und TODOs als Sammelmeldung, danach Dedup.
    first = service.tick(ui_open=False, now=now)
    assert {item["title"] for item in first} == {"Elternabend", "1 Aufgabe heute"}
    assert service.tick(ui_open=False, now=now) == []
    assert sorted(sent) == ["1 Aufgabe heute", "Elternabend"]
    assert client.get("/api/plugins/erinnerungen/status").get_json()["sentToday"] == []  # anderer Tag (heute)
    # Deaktiviert -> keine Erinnerung an einem frischen Tag.
    service.replace_settings({"desktopReminders": False, "reminderMinutes": 15})
    assert service.tick(ui_open=False, now=now + timedelta(days=1)) == [] and len(sent) == 2
    # Status-Route meldet die gesendeten Keys des jeweiligen Tages.
    assert client.get("/api/plugins/erinnerungen/status").status_code == 200


def test_manifest_lists_all_js_modules_and_assets_are_served(app):
    import json

    plugin_dir = Path(__file__).resolve().parents[1] / "material_ui" / "plugins" / "erinnerungen"
    data = json.loads((plugin_dir / "plugin.json").read_text(encoding="utf-8"))
    js_files = sorted(path.name for path in (plugin_dir / "assets").glob("*.js"))
    assert {f"assets/{name}" for name in js_files} == {data["jsEntry"], *data.get("modules", [])}
    client = app.test_client()
    for name in js_files:
        response = client.get(f"/plugins/erinnerungen/assets/{name}")
        assert response.status_code == 200, name
    assert client.get("/plugins/erinnerungen/assets/erinnerungen.css").status_code == 200
    entry = (plugin_dir / "assets" / "plugin.js").read_text(encoding="utf-8")
    assert "export function register(ctx)" in entry


def test_worker_ticks_until_closing(app, monkeypatch):
    import threading

    service = _reminder_service(app)
    ticks = []
    monkeypatch.setattr(service, "tick", lambda **kwargs: ticks.append(kwargs) or [])
    monkeypatch.setattr(service, "_worker", None)  # beim App-Start bereits gestarteten Worker abloesen
    closing = threading.Event()
    started = []

    class _Workers:
        def __init__(self):
            self.closing = closing

        def start_worker(self, fn, args):
            started.append(fn)
            thread = threading.Thread(target=fn, args=args, daemon=True)
            thread.start()
            return thread

    class _Windows:
        available = True

        def live_count(self):
            return 0

    service.start_worker(_Workers(), _Windows(), interval_seconds=1)
    assert started, "Worker wurde nicht gestartet"
    import time

    deadline = time.time() + 5
    while len(ticks) < 2 and time.time() < deadline:
        time.sleep(0.05)
    closing.set()
    assert len(ticks) >= 2
    assert all(tick["ui_open"] is False for tick in ticks)
    # Erneuter Start ist ein No-Op (kein doppelter Worker).
    service.start_worker(_Workers(), _Windows())
    assert len(started) == 1
