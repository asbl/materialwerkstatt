"""Tests für das private projektlokale Drucker-Plugin (`plugins/drucker/`).

Das Plugin-Verzeichnis des Repos wird per MATERIAL_UI_PLUGIN_PATHS als externer
Suchort eingebunden; die Aktivierung erfolgt wie im echten Betrieb über
daten/plugins.json (projektlokale Plugins sind vorab aktiv, der Umgebungs-Override
macht sie hier zur Quelle „user“, daher die explizite Aktivierung).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from material_ui.app import create_app
from material_ui.config import AppConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
DRUCKER_PLUGIN_DIR = REPO_ROOT / "plugins" / "drucker"
# plugins/ ist privat und fehlt in öffentlichen Klonen und in der CI.
pytestmark = pytest.mark.skipif(not (DRUCKER_PLUGIN_DIR / "plugin.json").is_file(),
                                reason="privates Plugin plugins/drucker fehlt")


def write_qmd(path: Path, text: str = "---\ntitle: Testmaterial\n---\n\n<!-- material-ui -->\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_pdf(path: Path, text: str = "Test") -> Path:
    import pymupdf

    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), text)
        document.save(path)
    return path

AB1 = "unterricht/klasse-07/mathe/ab-1.qmd"
AB2 = "unterricht/klasse-07/mathe/ab-2.qmd"


@pytest.fixture()
def drucker_repo(tmp_path, monkeypatch):
    assert (DRUCKER_PLUGIN_DIR / "plugin.json").is_file(), "Plugin fehlt unter plugins/drucker/"
    monkeypatch.setenv("MATERIAL_UI_PLUGIN_PATHS", str(REPO_ROOT / "plugins"))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "daten").mkdir()
    (repo / "daten" / "plugins.json").write_text(json.dumps({"enabled": {"drucker": True}}), encoding="utf-8")
    write_qmd(repo / AB1, "---\ntitle: AB Bruchteile\nkind: Arbeitsblatt\nsubject: mathe\ngrade: klasse-07\n---\n\n# AB 1\n")
    write_qmd(repo / AB2, "---\ntitle: AB Terme\nkind: Arbeitsblatt\n---\n\n# AB 2\n")
    previous = {name: module for name, module in sys.modules.items() if name.startswith("material_ui_plugins.")}
    yield repo
    for name in [name for name in sys.modules if name.startswith("material_ui_plugins.")]:
        del sys.modules[name]
    sys.modules.update(previous)


def make_app(repo: Path):
    app = create_app(config=AppConfig(repo))
    app.testing = True
    return app


def post_ereignis(client, path, **extra):
    body = {"path": path, "pdf": extra.pop("pdf", ""), "at": extra.pop("at", time.time() * 1000), **extra}
    return client.post("/api/plugins/drucker/ereignis", json=body)


def test_plugin_wird_entdeckt_und_gestartet(drucker_repo):
    app = make_app(drucker_repo)
    try:
        host = app.extensions["material_runtime"].plugins
        assert host.states["drucker"] == "loaded", host.load_errors.get("drucker", "")
        payload = app.test_client().get("/api/plugins").get_json()["plugins"]
        entry = next(item for item in payload if item["id"] == "drucker")
        assert entry["status"] == "loaded"
        assert entry["jsUrl"] and entry["jsUrl"].startswith("/plugins/drucker/")
        assert entry["cssUrls"] == ["/plugins/drucker/assets/drucker.css?v=" + entry["jsUrl"].split("?v=")[1]]
        # Interface @print-history ist registriert
        service = host.service("print-history")
        for methode in ("record", "for_document", "overview", "verlauf", "clear"):
            assert callable(getattr(service, methode))
    finally:
        app.extensions["material_runtime"].close()


def test_ereignis_speichert_und_reichert_an(drucker_repo):
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        pdf = write_pdf(drucker_repo / "build" / "pdf" / "ab-1.pdf")
        at = time.time()
        response = post_ereignis(client, AB1, pdf="build/pdf/ab-1.pdf", at=at * 1000)
        assert response.status_code == 200, response.get_json()
        eintrag = response.get_json()["eintrag"]
        assert eintrag["path"] == AB1
        assert eintrag["title"] == "AB Bruchteile"
        assert eintrag["kind"] == "Arbeitsblatt"
        assert eintrag["grade"] == "klasse-07"
        assert eintrag["subject"] == "mathe"
        assert eintrag["status"] == "gestartet"
        assert eintrag["source"] == "ui-button"
        assert eintrag["seiten"] == 1
        assert eintrag["pdf"] == "build/pdf/ab-1.pdf"
        assert eintrag["pdf_bytes"] == pdf.stat().st_size
        assert abs(eintrag["at"] - at) < 1  # Millisekunden wurden normiert
        assert eintrag["at_iso"].startswith("20")
        assert eintrag["geaendert"] is False
        assert eintrag["copies"] is None and eintrag["printer"] is None
        # Ablage: privat (0600), neueste zuletzt
        verlauf = drucker_repo / ".material-ui" / "plugins" / "drucker" / "verlauf.json"
        assert verlauf.is_file()
        assert (verlauf.stat().st_mode & 0o777) == 0o600
        data = json.loads(verlauf.read_text(encoding="utf-8"))
        assert len(data) == 1 and data[0]["id"] == eintrag["id"]
    finally:
        app.extensions["material_runtime"].close()


def test_ereignis_lehnt_ungueltige_pfade_ab(drucker_repo):
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        for bad in ["", "../geheim.qmd", "/etc/passwd", "foerderempfehlungen/klasse-07/ab.qmd",
                    "nicht-vorhanden.qmd", 42, None]:
            response = post_ereignis(client, bad)
            assert response.status_code == 400, (bad, response.status_code)
            assert "error" in response.get_json()
        # foerderempfehlungen wird weder gespeichert noch abgefragt
        assert client.get("/api/plugins/drucker/dokument?path=foerderempfehlungen/x.qmd").status_code == 400
        assert not (drucker_repo / ".material-ui" / "plugins" / "drucker" / "verlauf.json").exists()
    finally:
        app.extensions["material_runtime"].close()


def test_ereignis_lehnt_ungueltige_metadaten_ab(drucker_repo):
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        assert post_ereignis(client, AB1, copies=0).status_code == 400
        assert post_ereignis(client, AB1, copies=2.5).status_code == 400
        assert post_ereignis(client, AB1, copies="viele").status_code == 400
        assert post_ereignis(client, AB1, printer={"name": "x"}).status_code == 400
        assert client.get("/api/plugins/drucker/uebersicht?tage=abc").status_code == 400
        assert client.get("/api/plugins/drucker/uebersicht?tage=-3").status_code == 400
        assert client.get("/api/plugins/drucker/verlauf?limit=-1").status_code == 400
        assert client.get("/api/plugins/drucker/verlauf?limit=abc").status_code == 400
        # Status wird auf die erlaubten Werte normalisiert
        assert post_ereignis(client, AB1, status="unsinn").get_json()["eintrag"]["status"] == "gestartet"
        eintrag = post_ereignis(client, AB1, status="abgeschlossen", copies=3, printer="Kyo").get_json()["eintrag"]
        assert eintrag["status"] == "abgeschlossen" and eintrag["copies"] == 3 and eintrag["printer"] == "Kyo"
    finally:
        app.extensions["material_runtime"].close()


def test_ereignis_ueberlebt_unsinnige_zeitstempel(drucker_repo):
    """NaN/inf/bool als `at` duerfen weder gespeichert noch spaetere GETs mit 500 brechen."""
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        for bad in [float("nan"), float("inf"), True, "kein-datum", -5, None]:
            response = post_ereignis(client, AB1, at=bad)
            assert response.status_code == 200, bad
            assert isinstance(response.get_json()["eintrag"]["at"], float)
        assert client.get("/api/plugins/drucker/uebersicht?tage=alle").status_code == 200
        assert client.get("/api/plugins/drucker/verlauf").status_code == 200
        assert client.get(f"/api/plugins/drucker/dokument?path={AB1}").status_code == 200
    finally:
        app.extensions["material_runtime"].close()


def test_ungueltiger_pdf_verwirft_nur_die_pdf_infos(drucker_repo):
    """Der Druck ist bereits gestartet; ein kaputter PDF-Pfad darf den Eintrag nicht verwerfen."""
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        eintrag = post_ereignis(client, AB1, pdf="../ausserhalb.pdf").get_json()["eintrag"]
        assert eintrag["path"] == AB1
        assert eintrag["pdf"] == "" and eintrag["seiten"] is None and eintrag["pdf_bytes"] is None
    finally:
        app.extensions["material_runtime"].close()


def test_uebersicht_gruppiert_und_filtert(drucker_repo):
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        now = time.time()
        assert post_ereignis(client, AB1, at=(now - 2 * 86400) * 1000).status_code == 200  # vor 2 Tagen
        assert post_ereignis(client, AB1, at=now * 1000).status_code == 200
        assert post_ereignis(client, AB2, at=(now - 3600) * 1000).status_code == 200

        alle = client.get("/api/plugins/drucker/uebersicht?tage=alle").get_json()["gruppen"]
        assert [g["path"] for g in alle] == [AB1, AB2]  # neueste zuerst
        assert alle[0]["anzahl"] == 2 and len(alle[0]["eintraege"]) == 2
        assert alle[0]["zuletzt"] >= alle[1]["zuletzt"]
        assert alle[0]["title"] == "AB Bruchteile"

        kurz = client.get("/api/plugins/drucker/uebersicht?tage=1").get_json()["gruppen"]
        assert [g["path"] for g in kurz] == [AB1, AB2]
        assert kurz[0]["anzahl"] == 1  # der Eintrag von vor 2 Tagen faellt weg

        flach = client.get("/api/plugins/drucker/verlauf?tage=alle&limit=2").get_json()["eintraege"]
        assert len(flach) == 2 and flach[0]["at"] >= flach[1]["at"]

        dok = client.get(f"/api/plugins/drucker/dokument?path={AB1}").get_json()
        assert dok["anzahl"] == 2 and dok["path"] == AB1
        assert dok["zuletzt"]["path"] == AB1 and len(dok["eintraege"]) == 2
        # limit begrenzt die mitgelieferten Eintraege
        dok = client.get(f"/api/plugins/drucker/dokument?path={AB1}&limit=1").get_json()
        assert dok["anzahl"] == 1 and len(dok["eintraege"]) == 1
    finally:
        app.extensions["material_runtime"].close()


def test_uebersicht_deckelt_details_pro_dokument(drucker_repo, monkeypatch):
    app = make_app(drucker_repo)
    try:
        import material_ui_plugins.drucker.verlauf as verlauf_modul
        monkeypatch.setattr(verlauf_modul, "DETAIL_LIMIT", 2)
        client = app.test_client()
        assert post_ereignis(client, AB1, at=(time.time() - 10 * 86400) * 1000).status_code == 200
        for index in range(4):
            assert post_ereignis(client, AB1, at=(time.time() + index) * 1000).status_code == 200
        gruppe = client.get("/api/plugins/drucker/uebersicht?tage=7").get_json()["gruppen"][0]
        assert gruppe["anzahl"] == 4
        assert len(gruppe["eintraege"]) == 2  # gedeckelt, neueste zuerst
        assert gruppe["eintraege"][0]["at"] >= gruppe["eintraege"][1]["at"]
        details = client.get("/api/plugins/drucker/dokument", query_string={"path": AB1, "tage": "7"}).get_json()
        assert details["anzahl"] == len(details["eintraege"]) == gruppe["anzahl"]
        assert details["zuletzt"] == gruppe["eintraege"][0]
        assert client.get(f"/api/plugins/drucker/dokument?path={AB1}").get_json()["anzahl"] == 5
    finally:
        app.extensions["material_runtime"].close()


def test_clear_mit_tage_entfernt_nur_alte_eintraege(drucker_repo):
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        now = time.time()
        assert post_ereignis(client, AB1, at=(now - 40 * 86400) * 1000).status_code == 200  # vor 40 Tagen
        assert post_ereignis(client, AB1, at=now * 1000).status_code == 200
        assert post_ereignis(client, AB2, at=(now - 10 * 86400) * 1000).status_code == 200  # vor 10 Tagen
        # tage=30: alles aelter als 30 Tage raus, Rest bleibt
        assert client.delete("/api/plugins/drucker/verlauf?tage=30").get_json()["geloescht"] == 1
        ue = client.get("/api/plugins/drucker/uebersicht?tage=alle").get_json()["gruppen"]
        assert sorted(g["path"] for g in ue) == [AB1, AB2]
        assert ue[0]["anzahl"] == 1 and ue[1]["anzahl"] == 1
        # ohne tage wird alles geloescht
        assert client.delete("/api/plugins/drucker/verlauf").get_json()["geloescht"] == 2
        assert client.get("/api/plugins/drucker/uebersicht?tage=alle").get_json()["gruppen"] == []
    finally:
        app.extensions["material_runtime"].close()


def test_state_verzeichnis_ist_privat(drucker_repo):
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        assert post_ereignis(client, AB1).status_code == 200
        state_dir = drucker_repo / ".material-ui" / "plugins" / "drucker"
        assert (state_dir.stat().st_mode & 0o777) == 0o700
        verlauf = state_dir / "verlauf.json"
        assert (verlauf.stat().st_mode & 0o777) == 0o600
    finally:
        app.extensions["material_runtime"].close()


def test_geaendert_kennzeichen(drucker_repo):
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        assert post_ereignis(client, AB1, at=time.time() * 1000).status_code == 200
        gruppe = client.get("/api/plugins/drucker/uebersicht").get_json()["gruppen"][0]
        assert gruppe["geaendert"] is False
        # Dokument nach dem Druck anfassen -> Kennzeichen kippt
        spaeter = time.time() + 10
        os.utime(drucker_repo / AB1, (spaeter, spaeter))
        gruppe = client.get("/api/plugins/drucker/uebersicht").get_json()["gruppen"][0]
        assert gruppe["geaendert"] is True
        assert gruppe["eintraege"][0]["geaendert"] is True
    finally:
        app.extensions["material_runtime"].close()


def test_obergrenze_und_clear(drucker_repo, monkeypatch):
    app = make_app(drucker_repo)
    try:
        # Modul ist nach dem App-Start vom Host geladen; Obergrenze vor dem Schreiben patchen.
        import material_ui_plugins.drucker.verlauf as verlauf_modul
        monkeypatch.setattr(verlauf_modul, "MAX_ENTRIES", 3)
        client = app.test_client()
        ids = []
        for index in range(5):
            eintrag = post_ereignis(client, AB1 if index % 2 == 0 else AB2, at=(time.time() + index) * 1000).get_json()["eintrag"]
            ids.append(eintrag["id"])
        verlauf = json.loads((drucker_repo / ".material-ui" / "plugins" / "drucker" / "verlauf.json").read_text(encoding="utf-8"))
        assert len(verlauf) == 3
        assert [e["id"] for e in verlauf] == ids[-3:]  # aelteste abgeschnitten
        assert client.delete("/api/plugins/drucker/verlauf").get_json() == {"ok": True, "geloescht": 3}
        assert client.get("/api/plugins/drucker/uebersicht?tage=alle").get_json()["gruppen"] == []
    finally:
        app.extensions["material_runtime"].close()


def test_nachtrag_patch_am_eintrag(drucker_repo):
    """CUPS-style Nachtrag: printer/copies/status nachtraeglich setzen, Audit-Felder bleiben."""
    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        eintrag = post_ereignis(client, AB1).get_json()["eintrag"]
        eid, at, path = eintrag["id"], eintrag["at"], eintrag["path"]

        response = client.patch(f"/api/plugins/drucker/ereignis/{eid}",
                                json={"printer": "Kyo", "copies": 4, "status": "abgeschlossen"})
        assert response.status_code == 200
        geaendert = response.get_json()["eintrag"]
        assert geaendert["printer"] == "Kyo" and geaendert["copies"] == 4
        assert geaendert["status"] == "abgeschlossen"
        assert geaendert["id"] == eid and geaendert["at"] == at and geaendert["path"] == path

        # Unbekannte ID -> 404; unzulaessige Felder/Werte -> 400; Audit-Felder schuetzbar
        assert client.patch("/api/plugins/drucker/ereignis/unbekannt", json={"status": "abgeschlossen"}).status_code == 404
        assert client.patch(f"/api/plugins/drucker/ereignis/{eid}", json={"path": "../x"}).status_code == 400
        assert client.patch(f"/api/plugins/drucker/ereignis/{eid}", json={"at": 1}).status_code == 400
        assert client.patch(f"/api/plugins/drucker/ereignis/{eid}", json={"copies": 0}).status_code == 400
        assert client.patch(f"/api/plugins/drucker/ereignis/{eid}", json={"status": "kaputt"}).get_json()["eintrag"]["status"] == "gestartet"
        # Persistiert?
        dok = client.get(f"/api/plugins/drucker/dokument?path={AB1}").get_json()
        assert dok["eintraege"][0]["printer"] == "Kyo"
    finally:
        app.extensions["material_runtime"].close()


def test_druckdialog_empfehlung_abbruch_und_bestaetigung():
    if not shutil.which("node"):
        pytest.skip("Node.js ist nicht installiert")
    if run_node(["--version"]).returncode != 0:
        pytest.skip("Node.js ist in dieser Umgebung nicht lauffähig")
    plugin_js = (DRUCKER_PLUGIN_DIR / "assets" / "plugin.js").as_uri()
    script = f"""
import assert from 'node:assert/strict';
const listeners = {{}};
globalThis.document = {{ addEventListener: (name, fn) => {{ listeners[name] = fn; }} }};
globalThis.window = {{ confirm: () => true }};
const calls = [];
const status = [];
let handler = null;
const ctx = {{
  api: async (url, options) => {{
    calls.push({{ url, options }});
    if (url.endsWith('/drucker')) return {{ printers: ['Kopierer'], default: 'Kopierer' }};
    if (url.endsWith('/groups')) return {{ groups: [{{ id: 'c', klasse: '5c', anzahl: 25, fach: 'MA' }}] }};
    if (url.endsWith('/direkt')) return {{ ok: true, printer: 'Kopierer', copies: 3 }};
    return {{ gruppen: [] }};
  }},
  views: {{ register: () => {{}} }},
  ui: {{ setStatus: (text) => status.push(text) }},
  documents: {{ open: () => {{}} }},
  print: {{ registerHandler: (h) => {{ handler = h; }} }},
}};
const {{ register, suggestedGroup }} = await import({json.dumps(plugin_js)});
await register(ctx);
""" + """
const path = 'unterricht/mathematik/klasse-05/thema/ab_test.qmd';
const groups = [{ klasse: '5c', fach: 'MA' }, { klasse: '5a', fach: 'Mathematik' }];
assert.equal(suggestedGroup(path, groups, []), null);
const defaults = [{ grade: '05', year: '2026/2027', group: '05 C' }];
assert.equal(suggestedGroup(path, groups, defaults, new Date(2026, 11, 14)), groups[0]);
assert.equal(suggestedGroup(path, groups, defaults, new Date(2026, 11, 14), ['05A']), groups[1]);
assert.equal(suggestedGroup(path, groups, defaults, new Date(2026, 11, 14), ['05A', '05C']), null);
assert.equal(suggestedGroup(path, groups, defaults, new Date(2026, 5, 14)), null);
const printer = { replaceChildren(option) { this.value = option.value; } };
const copies = { value: 1, get valueAsNumber() { return Number(this.value); } };
const group = { parentElement: {}, replaceChildren() {} };
const modus = {};
const form = { elements: Object.assign([printer, copies, modus, group], { printer, copies, modus, group }) };
const controls = { form };
const dialog = {
  querySelector(selector) { return controls[selector] ??= {}; },
  showModal() { this.open = true; },
  close() { this.open = false; this.onclose(); },
  remove() {}, setAttribute() {},
};
globalThis.Option = class { constructor(value) { this.value = value; } };
document.createElement = () => dialog;
document.body = { append() {} };
const job = { path: 'a/b.qmd', pdf: 'build/x.pdf' };
const ready = () => new Promise(resolve => setImmediate(resolve));
const empfehlung = { modus: 'long-edge', seiten: 3 };
const classPrint = handler.print({ ...job, path, empfehlung });
await ready();
assert.equal(copies.valueAsNumber, 25);
assert.equal(controls['[data-paper]'].textContent, 'Papierbedarf: 50 Blatt');
modus.value = 'one-sided';
modus.onchange();
assert.equal(controls['[data-paper]'].textContent, 'Papierbedarf: 75 Blatt');
controls['[data-cancel]'].onclick();
await classPrint;
const mini = handler.print({ ...job, path: path.replace('ab_test', 'ab_mini_test'), empfehlung });
await ready();
assert.equal(copies.valueAsNumber, 13);
controls['[data-cancel]'].onclick();
await mini;
const manual = handler.print({ ...job, path, empfehlung });
copies.value = 3;
copies.oninput();
await ready();
assert.equal(copies.valueAsNumber, 3);
controls['[data-browser]'].onclick();
assert.equal(await manual, false);
for (const mode of ['one-sided', 'short-edge', 'long-edge']) {
  const pending = handler.print({ ...job, empfehlung: { modus: mode } });
  await Promise.resolve();
  assert.equal(modus.value, mode);
  assert.ok(dialog.open);
  controls['[data-cancel]'].onclick();
  assert.deepEqual(await pending, { cancelled: true });
}
assert.ok(!calls.some(call => call.url.endsWith('/direkt')));
const pending = handler.print({ ...job, empfehlung: { modus: 'long-edge' } });
await ready();
modus.value = 'short-edge';
await form.onsubmit({ preventDefault() {} });
const result = await pending;
assert.deepEqual(result, { printer: 'Kopierer', copies: 3, source: 'cups' });
const sent = calls.filter(call => call.url.endsWith('/direkt'));
assert.equal(sent.length, 1);
assert.deepEqual(JSON.parse(sent[0].options.body), { ...job, printer: 'Kopierer', copies: 3, modus: 'short-edge' });
listeners['material:print-started']({ detail: { ...job, ...result } });
await new Promise((resolve) => setTimeout(resolve, 20));
const verlauf = calls.find((call) => call.url.endsWith('/ereignis'));
assert.ok(verlauf, 'Druckverlauf wurde gespeichert');
const body = JSON.parse(verlauf.options.body);
assert.equal(body.source, 'cups');
assert.equal(body.copies, 3);
assert.equal(body.printer, 'Kopierer');
"""
    result = run_node(["--input-type=module", "-e", script])
    assert result.returncode == 0, result.stderr


def test_deaktivierter_drucker_erhaelt_keinen_auftrag(drucker_repo, monkeypatch):
    app = make_app(drucker_repo)
    try:
        import material_ui_plugins.drucker.cups as cups

        def run(args):
            assert args == ["lpstat", "-h", "localhost", "-p", "Canon"]
            return "printer Canon disabled since Fri Dec 11 16:05:19 2026 -\n"

        monkeypatch.setattr(cups, "_default_printer", lambda: "Canon")
        monkeypatch.setattr(cups, "_run", run)
        monkeypatch.setattr(cups.shutil, "which", lambda name: name)
        write_pdf(drucker_repo / "build" / "pdf" / "ab-1.pdf")
        response = app.test_client().post("/api/plugins/drucker/direkt", json={
            "pdf": "build/pdf/ab-1.pdf", "modus": "long-edge",
        })
        assert response.status_code == 503
        assert "Canon ist deaktiviert" in response.get_json()["error"]["message"]
    finally:
        app.extensions["material_runtime"].close()


def test_direktdruck_route_setzt_cups_sides(drucker_repo, monkeypatch):
    """Der Handler übergibt die Empfehlung; die Route setzt CUPS ``sides``."""
    app = make_app(drucker_repo)
    try:
        import material_ui_plugins.drucker.cups as cups
        auftraege = []

        def submit(pdf, sides, **kwargs):
            auftraege.append((pdf, sides, kwargs))
            return {"printer": "P", "sides": sides, "copies": kwargs.get("copies", 1), "job": "42"}

        monkeypatch.setattr(cups, "submit", submit)
        write_pdf(drucker_repo / "build" / "pdf" / "ab-1.pdf")
        client = app.test_client()
        response = client.post("/api/plugins/drucker/direkt", json={
            "path": AB1, "pdf": "build/pdf/ab-1.pdf", "modus": "short-edge", "copies": 2, "printer": "P",
        })
        assert response.status_code == 200, response.get_json()
        assert response.get_json()["sides"] == "two-sided-short-edge"
        assert auftraege[0][1] == "two-sided-short-edge" and auftraege[0][2]["copies"] == 2
        assert auftraege[0][2]["printer"] == "P"
        # Ungültige Eingaben werden abgelehnt; CUPS-Fehler führen auf den Browserdialog zurück.
        assert client.post("/api/plugins/drucker/direkt", json={"pdf": "build/pdf/ab-1.pdf", "modus": "x"}).status_code == 400
        assert client.post("/api/plugins/drucker/direkt", json={"pdf": "../x.pdf", "modus": "long-edge"}).status_code == 400
        monkeypatch.setattr(cups, "submit", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("kein Drucker")))
        assert client.post("/api/plugins/drucker/direkt", json={
            "pdf": "build/pdf/ab-1.pdf", "modus": "long-edge",
        }).status_code == 503
    finally:
        app.extensions["material_runtime"].close()


def test_service_schnittstelle_ueber_host(drucker_repo):
    app = make_app(drucker_repo)
    try:
        service = app.extensions["material_runtime"].plugins.service("print-history")
        eintrag = service.record(AB1, pdf="", at=time.time() - 60, source="test")
        assert eintrag["path"] == AB1
        assert service.for_document(AB1)["anzahl"] == 1
        assert service.overview()[0]["path"] == AB1
        assert len(service.verlauf(limit=10)) == 1
        assert service.clear() == 1
        assert service.overview() == []
    finally:
        app.extensions["material_runtime"].close()


def run_node(args: list[str]) -> subprocess.CompletedProcess:
    """Node ausführen; bei Loader-Fehlern (z. B. hochgezogene fremde libstdc++) ohne LD_LIBRARY_PATH erneut."""
    result = subprocess.run(["node", *args], capture_output=True, text=True, timeout=30)
    if result.returncode != 0 and os.environ.get("LD_LIBRARY_PATH") and "not found" in result.stderr:
        env = {key: value for key, value in os.environ.items() if key != "LD_LIBRARY_PATH"}
        result = subprocess.run(["node", *args], capture_output=True, text=True, timeout=30, env=env)
    return result


def test_frontend_registriert_ansicht_und_ereignisweiterleitung():
    if not shutil.which("node"):
        pytest.skip("Node.js ist nicht installiert")
    probe = run_node(["--version"])
    if probe.returncode != 0:
        pytest.skip("Node.js ist in dieser Umgebung nicht lauffähig")
    plugin_js = (DRUCKER_PLUGIN_DIR / "assets" / "plugin.js").as_uri()
    script = f"""
import assert from 'node:assert/strict';
const listeners = {{}};
globalThis.document = {{ addEventListener: (name, fn) => {{ listeners[name] = fn; }} }};
globalThis.window = {{ confirm: () => true }};
const {{ register }} = await import({json.dumps(plugin_js)});
let view = null;
const calls = [];
const ctx = {{
  api: async (url, options) => {{ calls.push({{ url, options }}); return {{ gruppen: [] }}; }},
  views: {{ register: (v) => {{ view = v; }} }},
  ui: {{}},
  documents: {{ open: () => {{}} }},
}};
await register(ctx);
assert.ok(view, 'Ansicht wurde registriert');
assert.equal(view.id, 'drucker');
assert.equal(view.title, 'Drucker');
assert.equal(view.icon, 'print');
assert.equal(typeof view.mount, 'function');
assert.equal(typeof view.onRefresh, 'function');
assert.ok(listeners['material:print-started'], 'print-started wird abgehört');
listeners['material:print-started']({{ detail: {{ path: 'a/b.qmd', pdf: 'build/x.pdf', at: 1700000000000 }} }});
await new Promise((resolve) => setTimeout(resolve, 20));
assert.equal(calls.length, 1);
assert.equal(calls[0].url, '/api/plugins/drucker/ereignis');
assert.equal(calls[0].options.method, 'POST');
const body = JSON.parse(calls[0].options.body);
assert.equal(body.path, 'a/b.qmd');
assert.equal(body.pdf, 'build/x.pdf');
assert.equal(body.at, 1700000000000);
assert.equal(body.source, 'ui-button');
// Ereignis ohne Pfad wird ignoriert
listeners['material:print-started']({{ detail: {{}} }});
await new Promise((resolve) => setTimeout(resolve, 20));
assert.equal(calls.length, 1);
"""
    result = run_node(["--input-type=module", "-e", script])
    assert result.returncode == 0, result.stderr


def test_warteschlange_route_liefert_cups_struktur(drucker_repo, monkeypatch):
    """Die Route gibt Warteschlange und Abgeschlossenes zurück (CUPS selbst wird ersetzt)."""
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/" + name)
    import importlib

    app = create_app(config=AppConfig(drucker_repo))
    cups = importlib.import_module("material_ui_plugins.drucker.cups")
    monkeypatch.setattr(cups, "_printers", lambda: ["P"])
    monkeypatch.setattr(cups, "_printer_reasons", lambda printer: ["media-empty-error"])
    monkeypatch.setattr(cups, "_jobs", lambda printer, which, limit: [
        {"id": 1 if which == "completed" else 2, "printer": printer, "name": "Doc, mit Komma",
         "status": "x", "aktiv": which != "completed", "copies": 1, "seiten": 0, "at": 1}])
    data = app.test_client().get("/api/plugins/drucker/warteschlange").get_json()
    assert data["verfuegbar"] is True
    assert [j["id"] for j in data["warteschlange"]] == [2]
    assert [j["id"] for j in data["abgeschlossen"]] == [1]
    assert data["papierprobleme"] == [{"drucker": "P", "gruende": ["media-empty-error"]}]
    assert data["statistik"]["auftraege"] >= 0 and "gesamt" in data["statistik"]
    assert data["schaetzung"]["seiten_rest"] >= 0


def test_cups_schaetzung_restzeit_und_statistik(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("cups_mod", DRUCKER_PLUGIN_DIR / "cups.py")
    cups = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cups)
    now = time.time()
    fertig = [{"id": 1, "status": "gedruckt", "seiten": 40, "copies": 10, "gestartet": now - 4000,
               "ende": now - 3600, "name": "x", "at": now - 3600}]
    offen = [{"id": 2, "status": "wartet", "seiten": 0, "copies": 5, "gestartet": None, "ende": None,
              "name": "Bekannt – Material UI", "at": now, "aktiv": True}]
    speed, _ = cups._speed(fertig, offen, now)
    assert speed == pytest.approx(10.0)
    assert cups._pages_per_copy(offen[0], {"bekannt": 3}, fertig) == (3, "PDF")
    assert cups._pages_per_copy(offen[0], {}, fertig)[0] == 4
    stats = cups._stats(fertig + offen, now)
    assert stats["gesamt"] == 40 and stats["tage7"] == 40


def test_warteschlange_unterscheidet_cups_fehler_und_leere_liste(drucker_repo, monkeypatch):
    import importlib

    app = make_app(drucker_repo)
    try:
        cups = importlib.import_module("material_ui_plugins.drucker.cups")
        monkeypatch.setattr(cups.shutil, "which", lambda name: "/usr/bin/" + name)

        def fake_cups(args, *, check, **kwargs):
            assert check
            if args[-1] == "-r":
                return subprocess.CompletedProcess(args, 0, stdout="scheduler is running\n")
            if args[-1] == "-p":
                return subprocess.CompletedProcess(args, 0, stdout="printer P is idle\n")
            raise subprocess.CalledProcessError(1, args, stderr="Connection refused")

        monkeypatch.setattr(cups.subprocess, "run", fake_cups)
        client = app.test_client()
        data = client.get("/api/plugins/drucker/warteschlange").get_json()
        assert data["verfuegbar"] is False
        assert "nicht erreichbar" in data["hinweis"]

        monkeypatch.setattr(cups, "_jobs", lambda *_: [])
        monkeypatch.setattr(cups, "_printer_reasons", lambda _: ["media-jam-error"])
        data = client.get("/api/plugins/drucker/warteschlange").get_json()
        assert data["verfuegbar"] is True and data["warteschlange"] == []
        assert data["papierprobleme"] == [{"drucker": "P", "gruende": ["media-jam-error"]}]

        monkeypatch.setattr(cups, "_run", lambda _: "scheduler is not running\n")
        assert client.get("/api/plugins/drucker/warteschlange").get_json()["verfuegbar"] is False
    finally:
        app.extensions["material_runtime"].close()


def test_browser_drucker_ansicht_laesst_sich_wegklicken(drucker_repo):
    """Breites Fenster: Klick ausserhalb des Index klappt die Drucker-Ansicht ein.

    Kernansichten (Ordner) bleiben dagegen stehen, und die Schublade auf schmalen
    Fenstern schliesst weiterhin ueber den Klick daneben (eigener Test in
    test_material_ui_chrome.py).
    """
    from test_material_ui import LiveServer, free_port, sync_playwright
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    from playwright.sync_api import expect

    app = create_app(config=AppConfig(drucker_repo))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script(
                'localStorage.setItem("material-ui:auto-render", "false");'
                'localStorage.setItem("material-ui:active-view", "drucker");'
            )
            page.goto(f"{url}/?path={AB1}", wait_until="networkidle")
            # Gespeicherte Plugin-Ansicht wird nicht wiederhergestellt …
            expect(page.locator(".drucker-view")).to_be_hidden()
            # … erst der Klick auf den Tab zeigt sie.
            page.locator("#viewButton-drucker").click()
            expect(page.locator(".drucker-view")).to_be_visible()
            collapsed = lambda: page.evaluate(
                "document.getElementById('workspace').classList.contains('index-collapsed')")
            assert collapsed() is False

            # Klick in den Editor (ausserhalb des Index) klickt die Drucker-Ansicht weg:
            # Index klappt ein, aktive Ansicht fällt auf die Kernansicht zurück.
            page.locator(".editor-pane").click(position={"x": 300, "y": 400})
            assert collapsed() is True
            expect(page.locator(".index-rail")).to_be_visible()
            expect(page.locator(".drucker-view")).to_be_hidden()
            expect(page.locator("#viewButton-drucker")).to_have_attribute("aria-pressed", "false")

            # Ein Klick auf die Rail klappt den Index wieder auf.
            page.locator("#viewButton-drucker").click()
            assert collapsed() is False
            expect(page.locator(".drucker-view")).to_be_visible()

            # Die Drucker-Ansicht wird nicht wiederhergestellt: nach Neuladen erscheint
            # sie nicht von selbst (gespeicherter Wert „drucker“ wird ignoriert),
            # sondern erst nach Klick auf den Tab.
            page.reload(wait_until="networkidle")
            expect(page.locator(".drucker-view")).to_be_hidden()
            expect(page.locator("#viewButton-drucker")).to_have_attribute("aria-pressed", "false")
            page.locator("#viewButton-drucker").click()
            expect(page.locator(".drucker-view")).to_be_visible()

            # Kernansicht (Ordner) bleibt stehen, wenn man in den Editor klickt.
            page.locator("#folderViewButton").click()
            expect(page.locator("#folderNavigation")).to_be_visible()
            expect(page.locator(".drucker-view")).to_have_css("display", "none")
            page.locator(".editor-pane").click(position={"x": 300, "y": 400})
            assert collapsed() is False

            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def test_browser_drucker_trennt_warteschlange_und_druckverlauf(drucker_repo):
    from test_material_ui import LiveServer, free_port, sync_playwright
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    from playwright.sync_api import expect

    app = make_app(drucker_repo)
    try:
        client = app.test_client()
        write_pdf(drucker_repo / "build" / "pdf" / "ab-1.pdf")
        assert post_ereignis(client, AB1, pdf="build/pdf/ab-1.pdf").status_code == 200
        assert post_ereignis(client, AB2, at=(time.time() - 10 * 86400) * 1000).status_code == 200
        cups = {
            "verfuegbar": True,
            "warteschlange": [{
                "id": 2, "name": "Bruchteile im Druck", "status": "druckt", "aktiv": True, "printer": "Kopierer",
                "seiten": 4, "seiten_gesamt": 20, "seiten_quelle": "PDF", "restzeit": 240,
            }],
            "abgeschlossen": [{"id": 1, "name": "Terme abgeschlossen", "status": "gedruckt"}],
            "statistik": {"heute": 15, "tage7": 25, "tage30": 35, "gesamt": 45, "auftraege": 3},
            "schaetzung": {"seiten_rest": 16, "sekunden": 240, "pro_seite": 15, "basis": "Test"},
            "papierprobleme": [
                {"drucker": "Kopierer", "gruende": ["media-jam-error"]},
                {"drucker": "Etage 2", "gruende": ["media-empty-error"]},
            ],
        }

        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.route("**/api/plugins/drucker/warteschlange", lambda route: route.fulfill(json=cups))
            page.goto(url, wait_until="networkidle")
            page.locator("#workspaceNavigation").click()
            page.get_by_role("button", name="Drucker", exact=True).click()

            drucker = page.locator(".drucker-view")
            warteschlange = drucker.locator("#dr-warteschlange")
            verlauf = drucker.locator("#dr-druckverlauf")
            expect(warteschlange.get_by_text("1 offener Auftrag")).to_be_visible()
            expect(warteschlange.get_by_text("16 Seiten übrig · nach Behebung ca. 4 Min.")).to_be_visible()
            expect(warteschlange.get_by_text("Kopierer: Papierstau beheben")).to_be_visible()
            expect(warteschlange.get_by_text("Etage 2: Papier nachlegen")).to_be_visible()
            expect(warteschlange.get_by_text("4 von 20 Seiten")).to_be_visible()
            expect(warteschlange.get_by_text("Zuletzt aktualisiert um", exact=False)).to_be_visible()
            expect(warteschlange.get_by_text("Terme abgeschlossen")).to_be_hidden()
            warteschlange.get_by_text("Abgeschlossene Aufträge (CUPS)", exact=True).click()
            expect(warteschlange.get_by_text("Terme abgeschlossen")).to_be_visible()
            warteschlange.get_by_text("Gedruckte Seiten", exact=True).click()
            expect(warteschlange.locator("[data-dr-statistik]")).to_contain_text("45")
            expect(verlauf).to_be_hidden()

            verlauf_button = drucker.get_by_role("button", name="Druckverlauf")
            verlauf_button.focus()
            verlauf_button.press("Enter")
            expect(warteschlange).to_be_hidden()
            expect(verlauf_button).to_have_attribute("aria-pressed", "true")
            expect(verlauf.get_by_role("button", name="AB Bruchteile")).to_be_visible()
            expect(verlauf.get_by_role("button", name="AB Terme")).to_have_count(0)
            verlauf.get_by_label("Zeitraum").select_option("30")
            expect(verlauf.get_by_role("button", name="AB Terme")).to_be_visible()
            suche = verlauf.get_by_role("searchbox", name="Titel suchen")
            suche.fill("BRUCH")
            expect(verlauf.get_by_role("button", name="AB Terme")).to_have_count(0)
            pdf_link = verlauf.get_by_role("link", name="PDF zu „AB Bruchteile“ öffnen")
            expect(pdf_link).to_be_visible()
            assert pdf_link.bounding_box()["height"] >= 32
            suche.fill("kein Treffer")
            expect(verlauf.get_by_text("Keine Dokumente für die gewählten Filter.")).to_be_visible()
            suche.clear()
            auftraege = verlauf.locator(".dr-gruppe").filter(has_text="AB Bruchteile")
            expect(auftraege.locator(".dr-eintraege")).to_be_hidden()
            details = auftraege.locator("summary")
            details.click()
            expect(auftraege.locator(".dr-eintraege")).to_contain_text("gestartet")
            expect(details).to_be_focused()
            index_content = page.locator("#indexContent")
            page.set_viewport_size({"width": 390, "height": 610})
            scroll_position = index_content.evaluate("(el) => { el.scrollTop = 100; return el.scrollTop; }")
            assert scroll_position > 0
            assert post_ereignis(client, AB1, at=(time.time() - 86400) * 1000).status_code == 200
            page.locator("#reloadIndex").evaluate("(button) => button.click()")
            expect(details).to_have_text("2 Druckaufträge")
            expect(details).to_be_focused()
            expect(auftraege.locator(".dr-eintraege")).to_be_visible()
            assert index_content.evaluate("(el) => el.scrollTop") == scroll_position
            expect(verlauf.get_by_role("button", name="Verlauf löschen")).to_be_hidden()
            verlauf.get_by_text("Verlauf verwalten", exact=True).click()
            expect(verlauf.get_by_role("button", name="Verlauf löschen")).to_be_visible()
            assert drucker.evaluate("(section) => section.scrollWidth <= section.clientWidth")
            drucker.get_by_role("button", name="Warteschlange").click()
            cups.update(verfuegbar=False, hinweis="Druckdienst oder Drucker nicht erreichbar.")
            aktualisieren = page.locator("#reloadIndex")
            aktualisieren.focus()
            aktualisieren.press("Enter")
            expect(warteschlange.get_by_text("Angezeigt wird der letzte erfolgreiche Stand.", exact=False)).to_be_visible()
            expect(aktualisieren).to_be_enabled()
            expect(aktualisieren).to_be_focused()
            expect(warteschlange.get_by_text("1 offener Auftrag")).to_be_visible()
            browser.close()
    finally:
        app.extensions["material_runtime"].close()
