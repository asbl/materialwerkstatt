"""Tests für das Plugin online-material: reine Publish-Logik (publication.py) + online-Block in einheit.yaml."""
import hashlib
import io
import json
import os
import shutil
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from ruamel.yaml import YAML
from werkzeug.exceptions import Conflict

from material_ui.config import AppConfig
from material_ui.errors import InvalidInput
from material_ui.units import UnitService
from material_ui.plugins.online import PublicationPlan, diagnose, publication
from pdf_support import stamp_pdf

TODAY = "2026-12-04"


def unit(path="unterricht/mathematik/klasse-05/arithmetik/multiplikation", klasse="klasse-05", data=None):
    return {"path": path, "klasse": klasse, "fach": "mathematik",
            "data": data or {"titel": "Multiplikation", "thema": "Arithmetik", "einsatz": []}}


def entry(u, materials=None, meta=None):
    return {"unit": u, "materials": materials or {}, "material_meta": meta or {}}


# --- Häkchen-Logik -------------------------------------------------------------

def test_material_done_flags_erbt_einheitenstatus():
    data = {"fertig": True}
    assert publication.material_done_flags(data, {"ab_a.qmd": {"kind": "worksheet"}}) == {"ab_a.qmd": True}
    data = {"fertig": False, "arbeitsblaetter_fertig": {"ab_a.qmd": True}}
    flags = publication.material_done_flags(data, {"ab_a.qmd": {"kind": "worksheet"}, "deck.qmd": {"kind": "presentation"}})
    assert flags["ab_a.qmd"] is True
    assert flags["deck.qmd"] is False  # ohne eigenen Eintrag: False (nur Decks erben den Einheitenstatus)


def test_einsatz_publishable_nur_vergangen_und_gehakt():
    data = {"fertig": True}
    flags = {"ab_a.qmd": True}
    assert publication.einsatz_publishable({"datum": "2026-12-03"}, data, flags, TODAY) is True
    assert publication.einsatz_publishable({"datum": TODAY}, data, flags, TODAY) is False
    assert publication.einsatz_publishable({"datum": "2026-12-05"}, data, flags, TODAY) is False
    # Einsatz mit konkretem Material zählt nur, wenn genau dieses gehakt ist
    assert publication.einsatz_publishable({"datum": "2026-12-03", "material": "ab_a.qmd"}, data, flags, TODAY) is True
    assert publication.einsatz_publishable({"datum": "2026-12-03", "material": "ab_b.qmd"}, data, flags, TODAY) is False
    # Ohne Material zählt das Einheiten-Häkchen
    assert publication.einsatz_publishable({"datum": "2026-12-03"}, {"fertig": False}, flags, TODAY) is False


def test_einsatz_blocked_reason_nennt_den_offenen_punkt():
    data = {"fertig": True}
    flags = {"ab_a.qmd": True}
    # Publish-fähig oder noch in der Zukunft: kein offener Punkt.
    assert publication.einsatz_blocked_reason({"datum": "2026-12-03"}, data, flags, TODAY) is None
    assert publication.einsatz_blocked_reason({"datum": TODAY}, {"fertig": False}, flags, TODAY) is None
    assert publication.einsatz_blocked_reason({"datum": "2026-12-05"}, {"fertig": False}, flags, TODAY) is None
    assert publication.einsatz_blocked_reason({"datum": "2026-13-01"}, {"fertig": False}, flags, TODAY) is None
    # Vergangen, aber ohne Häkchen: Grund nennen.
    assert publication.einsatz_blocked_reason({"datum": "2026-12-03"}, {"fertig": False}, flags, TODAY) == "Einheit nicht abgehakt"
    assert publication.einsatz_blocked_reason({"datum": "2026-12-03", "material": "ab_b.qmd"}, data, flags, TODAY) == "Material nicht abgehakt"


def test_collect_blocked_listet_nur_vergangene_ohne_haken():
    u1 = unit(data={"titel": "A", "thema": "T", "fertig": False,
                    "einsatz": [{"datum": "2026-12-02", "lerngruppe": "5a"}, {"datum": "2026-12-09", "lerngruppe": "5a"}]})
    u2 = unit(path="unterricht/mathematik/klasse-06/x", klasse="klasse-06",
              data={"titel": "B", "thema": "T", "fertig": True, "einsatz": [{"datum": "2026-12-01"}]})
    entries = [entry(u1), entry(u2)]
    offen = publication.collect_blocked(entries, TODAY)
    assert [(c["titel"], c["datum"], c["grund"]) for c in offen] == [("A", "2026-12-02", "Einheit nicht abgehakt")]
    assert offen[0]["lerngruppe"] == "5a" and offen[0]["einheit"] == u1["path"]
    assert publication.collect_blocked(entries, TODAY, klasse="klasse-06") == []


def test_plugin_routen_liegen_unter_dem_api_praefix(tmp_path):
    # Ohne url_prefix registriert der Blueprint die Pfade, die das Plugin selbst setzt —
    # genau hier lag der 404 ("The requested URL was not found on the server.").
    from material_ui.app import create_app
    from material_ui.config import AppConfig

    (tmp_path / "unterricht").mkdir()
    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    try:
        rules = {str(rule) for rule in app.url_map.iter_rules()}
        for path in ("/api/plugins/online-material/preview", "/api/plugins/online-material/build",
                     "/api/plugins/online-material/prepare", "/api/plugins/online-material/publish"):
            assert path in rules
        assert "/preview" not in rules and "/build" not in rules and "/publish" not in rules
        assert app.test_client().get("/api/plugins/online-material/preview").status_code == 200
    finally:
        app.extensions["material_runtime"].close()


def test_collect_candidates_filter_sortierung_klasse():
    u1 = unit(data={"titel": "A", "thema": "T", "fertig": True,
                    "einsatz": [{"datum": "2026-12-02", "lerngruppe": "5a"}, {"datum": "2026-12-04", "lerngruppe": "5a"}]})
    u2 = unit(path="unterricht/mathematik/klasse-06/x", klasse="klasse-06",
              data={"titel": "B", "thema": "T", "fertig": True, "einsatz": [{"datum": "2026-12-01"}]})
    entries = [entry(u1), entry(u2)]
    alle = publication.collect_candidates(entries, TODAY)
    assert [c["datum"] for c in alle] == ["2026-12-01", "2026-12-02"]  # Zukunft fällt weg, sortiert
    nur5 = publication.collect_candidates(entries, TODAY, klasse="klasse-05")
    assert len(nur5) == 1 and nur5[0]["titel"] == "A"


def test_collect_candidates_mehrere_einsaetze_pro_tag_werden_eine_stunde():
    # z. B. eine Einheit mit je einem Einsatz pro Arbeitsblatt am selben Datum
    u = unit(data={"titel": "Einführung", "thema": "Potenzfunktionen", "fertig": True,
                   "einsatz": [{"datum": "2026-12-02", "lerngruppe": "10C", "material": "ab_a.qmd"},
                               {"datum": "2026-12-02", "lerngruppe": "10C", "material": "ab_b.qmd"},
                               {"datum": "2026-12-01", "lerngruppe": "10C", "material": "ab_a.qmd"}]})
    materials = {"ab_a.qmd": {"kind": "worksheet"}, "ab_b.qmd": {"kind": "worksheet"}}
    c = publication.collect_candidates([entry(u, materials=materials)], TODAY)
    assert [x["datum"] for x in c] == ["2026-12-01", "2026-12-02"]   # 02.12. nur einmal
    assert c[1]["einheit"] == u["path"] and c[1]["titel"] == "Einführung"
    assert [[m["name"] for m in day["materials"]] for day in c] == [["ab_a.qmd"], ["ab_a.qmd", "ab_b.qmd"]]


@pytest.mark.parametrize("fertig", [False, True])
def test_spaeteres_blatt_bleibt_mit_loesung_und_uebung_zurueck(fertig):
    data = {"fertig": True, "arbeitsblaetter_fertig": {"a.qmd": True, "b.qmd": fertig}, "einsatz": [
        {"datum": "2026-12-01", "material": "a.qmd"},
        {"datum": "2026-12-02"},
        {"datum": "2026-12-10", "material": "a.qmd", "vorab": True},
        {"datum": "2026-12-10", "material": "b.qmd"},
    ]}
    meta = {"a.qmd": {"online": True, "pdf": "a.pdf"},
            "b.qmd": {"online": True, "pdf": "b.pdf",
                      "loesung": {"name": "b-loesung.qmd", "freigabe": "klasse", "pdf": "antwort.pdf"},
                      "uebungen": [{"id": "b", "titel": "B", "app": "test"}]}}
    candidates = publication.collect_candidates([entry(unit(data=data), {name: {} for name in meta}, meta)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "jetzt",
                                          loesungen_bis={"klasse-05": "2026-12-02"})
    assert [day["datum"] for day in manifest["stunden"]] == ["2026-12-01", "2026-12-02", "2026-12-10"]
    assert [[item["name"] for item in day["material"]] for day in manifest["stunden"]] == [["a.qmd"], [], ["a.qmd"]]
    assert all(not day["uebungen"] for day in manifest["stunden"])


def test_einheit_ohne_material_nur_fertige_verwendbare_blaetter():
    data = {"fertig": True, "arbeitsblaetter_fertig": {"a": True, "b": False, "c": True},
            "nicht_verwendet": ["c"], "einsatz": [{"datum": "2026-12-02"}]}
    candidates = publication.collect_candidates([entry(unit(data=data), {"a": {}, "b": {}, "c": {}})], TODAY)
    assert [item["name"] for item in candidates[0]["materials"]] == ["a"]


# --- due (Stundenende) ---------------------------------------------------------

def test_lesson_ends_max_ende_ohne_ausfall():
    events = [
        {"startDate": "2026-12-03", "end": "2026-12-03T09:30:00", "teaching": {"klasse": "klasse-05"}},
        {"startDate": "2026-12-03", "end": "2026-12-03T14:45:00", "teaching": {"klasse": "klasse-05"}},
        {"startDate": "2026-12-03", "end": "2026-12-03T23:59:00", "teaching": {}, "cancelled": True},
        {"startDate": "2026-12-04", "holiday": True, "teaching": {}},
    ]
    assert publication.lesson_ends(events) == {"2026-12-03": "2026-12-03T14:45:00"}
    assert publication.lesson_ends([]) == {}


# --- Sets, Fördermaterial, Manifest --------------------------------------------

def test_load_sets(tmp_path):
    assert publication.load_sets(tmp_path) == []
    (tmp_path / "online_uebungen.yaml").write_text(
        "schema: 1\nsets:\n  - id: malkreuz-2x2\n    titel: Malkreuz\n    app: c5_malkreuz\n    vorgabe: {modus: malkreuz}\n", encoding="utf-8")
    sets = publication.load_sets(tmp_path)
    assert sets == [{"id": "malkreuz-2x2", "titel": "Malkreuz", "app": "c5_malkreuz", "vorgabe": {"modus": "malkreuz"}}]


def test_set_url_ohne_code():
    url = publication.set_url("c5_malkreuz", "malkreuz-2x2", "2026-12-03")
    assert url == "/apps/c5_malkreuz.html?set=malkreuz-2x2&stunde=2026-12-03"
    assert "code" not in url


def test_find_angebote(tmp_path):
    angebot = tmp_path / "foerdermaterial/mathe/zahlen/angebot-1"
    angebot.mkdir(parents=True)
    (angebot / "angebot.yaml").write_text(
        "schema: 1\nid: mathe-zahlen-vergleichen-basis\ntitel: Zahlen vergleichen\naufgaben:\n  - quelle: ab_zahlen.qmd\n", encoding="utf-8")
    found = publication.find_angebote(tmp_path, ["mathe-zahlen-vergleichen-basis", "fehlt"])
    assert found["mathe-zahlen-vergleichen-basis"]["titel"] == "Zahlen vergleichen"
    assert found["mathe-zahlen-vergleichen-basis"]["quelle"].endswith("ab_zahlen.qmd")
    assert "fehlt" not in found
    (angebot / "angebot.yaml").write_text("id: privat\naufgaben:\n  - quelle: ab_zahlen-draft.qmd\n")
    assert publication.find_angebote(tmp_path, ["privat"]) == {}


def test_build_manifest_schema_due_pflicht_und_bereinigte_materialien():
    u = unit(data={
        "titel": "Multiplikation", "thema": "Arithmetik", "fertig": True,
        "online": {"pflicht": ["malkreuz-2x2"], "foerder": ["angebot-1"]},
        "einsatz": [{"datum": "2026-12-03", "lerngruppe": "5a", "material": "ab_bereinigt.qmd"}],
    })
    materials = {"ab_bereinigt.qmd": {"kind": "worksheet"}, "ab_original.qmd": {"kind": "worksheet"}}
    meta = {
        "ab_bereinigt.qmd": {"titel": "AB (bereinigt)", "online": True, "pdf": "build/pdf/ab_bereinigt.pdf"},
        "ab_original.qmd": {"titel": "AB (Original, Lizenz problematisch)", "online": False, "pdf": "build/pdf/ab_original.pdf"},
    }
    candidates = publication.collect_candidates([entry(u, materials, meta)], TODAY, klasse="klasse-05")
    assert len(candidates) == 1
    ends = {"2026-12-03": "2026-12-03T14:45:00"}
    sets = {u["path"]: [{"id": "malkreuz-2x2", "titel": "Malkreuz", "app": "c5_malkreuz", "vorgabe": {}}]}
    angebote = {"angebot-1": {"id": "angebot-1", "titel": "Zahlen vergleichen", "pdf": "build/pdf/foerder/ab_zahlen.pdf"}}
    manifest = publication.build_manifest("klasse-05", candidates, ends, sets, angebote, "2026-12-04T10:00:00+00:00")

    assert manifest["schema"] == 1 and manifest["klasse"] == "klasse-05"
    stunde = manifest["stunden"][0]
    assert stunde["due"] == "2026-12-03T14:45:00"
    # nur die bereinigte Version mit vorhandener PDF landet im Manifest
    assert [m["name"] for m in stunde["material"]] == ["ab_bereinigt.qmd"]
    assert stunde["uebungen"] == [{"set": "malkreuz-2x2", "titel": "Malkreuz",
                                  "url": "/apps/c5_malkreuz.html?set=malkreuz-2x2&stunde=2026-12-03",
                                  "pflicht": True}]
    assert stunde["foerder"] == [{"id": "angebot-1", "titel": "Zahlen vergleichen", "pdf": "build/pdf/foerder/ab_zahlen.pdf"}]


def test_build_manifest_due_faellt_auf_tagesende():
    u = unit(data={"titel": "A", "thema": "T", "fertig": True, "einsatz": [{"datum": "2026-12-01"}]})
    candidates = publication.collect_candidates([entry(u)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T10:00:00+00:00")
    assert manifest["stunden"][0]["due"] == "2026-12-01T23:59:00"


def test_stundenkennung_bleibt_bei_titelkorrektur_gleich():
    u = unit(data={"titel": "Vorbereitung", "fertig": True, "einsatz": [{"datum": "2026-12-01"}]})
    einsaetze = publication.collect_candidates([entry(u)], TODAY)
    wahl = [einsaetze[0], {**einsaetze[0], "titel": "Korrigierter Titel"}, {**einsaetze[0], "datum": "2026-12-02"}]
    stunden = publication.build_manifest("klasse-05", wahl, {}, {}, {}, "2026-12-04T10:00:00+00:00")["stunden"]
    assert stunden[0]["id"] == stunden[1]["id"]
    assert stunden[0]["id"] != stunden[2]["id"]


def test_build_manifest_selbstdiagnose_frist_bis_vortag_der_klausur():
    """Stunde mit Selbstdiagnosebogen in einer Klausureinheit: due = Vortag der Klausur."""
    u = unit(data={"titel": "Vorbereitung", "thema": "T", "fertig": True, "einsatz": [
        {"datum": "2026-12-01", "material": "selbstdiagnose.qmd"},
        {"datum": "2026-12-15", "material": "klassenarbeit-a.qmd"}]})
    materials = {"selbstdiagnose.qmd": {"kind": "worksheet"}, "klassenarbeit-a.qmd": {"kind": "exam"}}
    meta = {"selbstdiagnose.qmd": {"titel": "Das kann ich", "online": True, "pdf": "s.pdf",
                                   "diagnose": [{"nr": "1", "text": "Ich kann"}]},
            "klassenarbeit-a.qmd": {"titel": "KA", "online": True, "pdf": "k.pdf", "klausur": True}}
    candidates = publication.collect_candidates([entry(u, materials, meta)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {"2026-12-01": "2026-12-01T13:00:00"}, {}, {},
                                          "2026-12-04T10:00:00+00:00")
    assert manifest["stunden"][0]["due"] == "2026-12-14T23:59:00"
    # Ohne Selbstdiagnosebogen bleibt es beim Stundenende.
    del meta["selbstdiagnose.qmd"]["diagnose"]
    candidates = publication.collect_candidates([entry(u, materials, meta)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {"2026-12-01": "2026-12-01T13:00:00"}, {}, {},
                                          "2026-12-04T10:00:00+00:00")
    assert manifest["stunden"][0]["due"] == "2026-12-01T13:00:00"


def test_make_package_zip_mit_relativen_pfaden(tmp_path):
    target = tmp_path / "build/online/klasse-05"
    (target / "material/x").mkdir(parents=True)
    (target / "manifest.json").write_text('{"schema": 1}', encoding="utf-8")
    (target / "material/x/ab.pdf").write_bytes(b"%PDF")
    package = publication.make_package(target)
    import io, zipfile
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        names = sorted(zf.namelist())
    assert names == ["klasse-05/manifest.json", "klasse-05/material/x/ab.pdf"]
    assert all(not n.startswith("/") and ".." not in n.split("/") for n in names)


def test_stage_materials_schreibt_web_pfade_ins_manifest(tmp_path):
    # Build-Quelle liegt unter build/pdf/... mit ggfs. abweichendem Dateinamen (output_filename).
    src = tmp_path / "build/pdf/unterricht/mathematik/klasse-05/ab_bereinigt_online.pdf"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"%PDF-test")
    loesung_src = tmp_path / "build/pdf/unterricht/mathematik/klasse-05/ab_bereinigt_loesung.pdf"
    loesung_src.write_bytes(b"%PDF-loesung")
    u = unit(data={"titel": "A", "thema": "T", "fertig": True,
                   "einsatz": [{"datum": "2026-12-01", "material": "ab_bereinigt.qmd"}]})
    materials = {"ab_bereinigt.qmd": {"kind": "worksheet"}}
    meta = {"ab_bereinigt.qmd": {"titel": "AB", "online": True, "pdf": src.relative_to(tmp_path).as_posix(),
                                 "loesung": {"name": "ab_bereinigt-loesung.qmd", "pdf": loesung_src.relative_to(tmp_path).as_posix(),
                                             "freigabe": "datei"}}}
    candidates = publication.collect_candidates([entry(u, materials, meta)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T10:00:00+00:00")

    target = tmp_path / "build/online/klasse-05"
    copied = publication.stage_materials(tmp_path, target, manifest)

    # Manifest verweist auf die ausgelieferte Datei, nicht auf die Build-Quelle —
    # auch für die Lösungs-Zeile (kind: loesung, zu: Arbeitsblatt).
    mats = manifest["stunden"][0]["material"]
    assert [(m.get("kind"), m["pdf"]) for m in mats] == [
        ("worksheet", copied[0]), ("loesung", copied[1])]
    assert mats[1]["zu"] == mats[0]["name"]
    assert copied[0].startswith("material/") and copied[0].endswith("ab_bereinigt_online.pdf")
    assert copied[1].startswith("material/") and copied[1].endswith("ab_bereinigt_loesung.pdf")
    assert (target / copied[0]).read_bytes() == b"%PDF-test"
    assert (target / copied[1]).read_bytes() == b"%PDF-loesung"
    written = __import__("json").loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert written["stunden"][0]["material"][0]["pdf"] == copied[0]
    assert written["stunden"][0]["material"][1]["pdf"] == copied[1]
    # erneutes Staging (mit frischem Manifest, wie die Build-Route es baut) ersetzt das Ziel sauber
    manifest2 = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T11:00:00+00:00")
    assert publication.stage_materials(tmp_path, target, manifest2) == copied
    assert (target / "manifest.json").is_file()



def test_rolle_aus_frontmatter():
    assert publication.rolle({}) == "unterricht"
    assert publication.rolle({"rolle": "foerder"}) == "foerder"
    assert publication.rolle({"rolle": "Förder"}) == "foerder"
    assert publication.rolle({"foerder": True}) == "foerder"
    assert publication.rolle({"rolle": "unterricht"}) == "unterricht"


def test_stage_materials_vorschaubild_und_rolle(tmp_path):
    # Echte PDF: erste Seite wird als JPEG neben das Blatt gelegt (nicht für Lösungen), `rolle` geht ins Manifest.
    import pymupdf

    src = tmp_path / "build/pdf/ab.pdf"
    src.parent.mkdir(parents=True)
    with pymupdf.open() as dokument:
        dokument.new_page().insert_text((72, 72), "Workout")
        dokument.save(src)
    loesung_src = tmp_path / "build/pdf/ab-loesung.pdf"
    loesung_src.write_bytes(src.read_bytes())
    u = unit(data={"titel": "A", "thema": "T", "fertig": True,
                   "einsatz": [{"datum": "2026-12-01", "material": "ab.qmd"}]})
    meta = {"ab.qmd": {"titel": "Workout", "online": True, "pdf": "build/pdf/ab.pdf", "rolle": "foerder",
                       "loesung": {"name": "ab-loesung.qmd", "pdf": "build/pdf/ab-loesung.pdf", "freigabe": "datei"}}}
    candidates = publication.collect_candidates([entry(u, {"ab.qmd": {"kind": "worksheet"}}, meta)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T10:00:00+00:00")
    target = tmp_path / "build/online/klasse-05"
    copied = publication.stage_materials(tmp_path, target, manifest)

    blatt, loesung = manifest["stunden"][0]["material"]
    assert blatt["rolle"] == "foerder"
    assert blatt["thumb"] == blatt["pdf"][:-4] + ".jpg" and blatt["thumb"] in copied
    assert (target / blatt["thumb"]).read_bytes()[:2] == b"\xff\xd8"      # JPEG
    assert "thumb" not in loesung and "rolle" not in loesung


# --- online-Block in einheit.yaml ----------------------------------------------

@pytest.fixture
def service(tmp_path):
    folder = tmp_path / "unterricht/mathematik/klasse-05/arithmetik/multiplikation"
    folder.mkdir(parents=True)
    docs = SimpleNamespace(repository=SimpleNamespace(lock=threading.RLock()), qmd_sources=lambda: [])
    return UnitService(AppConfig(tmp_path), docs), folder


def basis(data):
    data.setdefault("titel", "Multiplikation")
    data.setdefault("thema", "Arithmetik")
    data.setdefault("kurzbeschreibung", "")
    return data


def test_validate_online_block_wird_normalisiert(service):
    svc, folder = service
    data = svc.validate(basis({"online": {"pflicht": [" malkreuz-2x2 ", "malkreuz-2x2"], "foerder": ["angebot-1"]}}), folder)
    assert data["online"] == {"pflicht": ["malkreuz-2x2"], "foerder": ["angebot-1"]}


def test_validate_online_block_abgelehnt(service):
    svc, folder = service
    with pytest.raises(InvalidInput):
        svc.validate(basis({"online": ["malkreuz-2x2"]}), folder)
    with pytest.raises(InvalidInput):
        svc.validate(basis({"online": {"pflicht": [42]}}), folder)
    # ohne online-Block bleibt alles wie bisher
    assert "online" not in svc.validate(basis({}), folder)


# --- Lizenzfeld und Publish-Sperre (Plan Abschnitt 3.2) ------------------------

def test_lizenz_frei_nur_eigen_cc0_ofl():
    for value in ("eigen", "CC0", "cc0-1.0", "OFL", "ofl-1.1"):
        assert publication.lizenz_frei(value), value
    for value in ("", None, "cc-by", "cc-by-sa-4.0", "verlag"):
        assert not publication.lizenz_frei(value), value


def test_online_klausur_freigabe_nur_mit_beiden_schaltern():
    assert publication.online_klausur_freigabe({"online": True, "online_klausur": True})
    assert not publication.online_klausur_freigabe({"online": True})
    assert not publication.online_klausur_freigabe({"online_klausur": True})
    assert not publication.online_klausur_freigabe({"online": True, "online_klausur": False})
    assert not publication.online_klausur_freigabe(None)


def test_online_datei_ok_nur_relativer_pdf():
    assert publication.online_datei_ok("build/pdf/foo/ab_bereinigt.pdf")
    assert not publication.online_datei_ok("/etc/passwd.pdf")
    assert not publication.online_datei_ok("../ab.pdf")
    assert not publication.online_datei_ok("bild.png")
    assert not publication.online_datei_ok("build/pdf/ab-draft.pdf")
    assert not publication.online_datei_ok("")
    assert not publication.online_datei_ok(None)


def test_ausliefer_pdf_und_sperre():
    frei = {"online": True, "lizenz": "cc0", "pdf": "build/pdf/ab.pdf", "online_datei": None}
    assert publication.ausliefer_pdf(frei) == "build/pdf/ab.pdf"
    assert publication.ausliefer_pdf(dict(frei, pdf="build/pdf/ab-draft.pdf")) is None
    assert publication.lizenz_gesperrt(frei) is False
    # nicht freie Lizenz: ausschließlich die bereinigte Datei, nie das Original
    bereinigt = {"online": True, "lizenz": "cc-by", "pdf": "build/pdf/orig.pdf",
                 "online_datei": "build/pdf/ab_bereinigt.pdf"}
    assert publication.ausliefer_pdf(bereinigt) == "build/pdf/ab_bereinigt.pdf"
    assert publication.lizenz_gesperrt(bereinigt) is False
    # nicht freie Lizenz ohne bereinigte Datei: Sperre
    gesperrt = {"online": True, "lizenz": "cc-by", "pdf": "build/pdf/orig.pdf", "online_datei": None}
    assert publication.ausliefer_pdf(gesperrt) is None
    assert publication.lizenz_gesperrt(gesperrt) is True
    # leere Lizenz gilt als nicht frei
    leer = {"online": True, "lizenz": "", "pdf": "build/pdf/orig.pdf", "online_datei": None}
    assert publication.lizenz_gesperrt(leer) is True
    # nicht online freigegeben: weder Auslieferung noch Sperre
    offline = {"online": False, "lizenz": "", "pdf": None, "online_datei": None}
    assert publication.ausliefer_pdf(offline) is None
    assert publication.lizenz_gesperrt(offline) is False


def test_collect_candidates_uebernimmt_lizenz_und_sperre():
    u = unit(data={"titel": "A", "thema": "T", "fertig": True, "einsatz": [{"datum": "2026-12-02", "lerngruppe": "5a"}]})
    meta = {
        "ab_frei.qmd": {"titel": "frei", "online": True, "pdf": "build/pdf/ab_frei.pdf",
                        "lizenz": "cc0", "lizenz_gesperrt": False},
        "ab_gesperrt.qmd": {"titel": "gesperrt", "online": True, "pdf": None,
                            "lizenz": "cc-by", "lizenz_gesperrt": True},
    }
    candidates = publication.collect_candidates([entry(u, materials={"ab_frei.qmd": {"kind": "worksheet"}, "ab_gesperrt.qmd": {"kind": "worksheet"}}, meta=meta)], TODAY)
    materials = {m["name"]: m for m in candidates[0]["materials"]}
    assert materials["ab_frei.qmd"]["lizenz"] == "cc0" and materials["ab_frei.qmd"]["lizenz_gesperrt"] is False
    assert materials["ab_gesperrt.qmd"]["lizenz_gesperrt"] is True and materials["ab_gesperrt.qmd"]["pdf"] is None


def test_pdf_ohne_autor_entfernt_nur_den_namen(tmp_path):
    # Word-Ausgaben tragen den Namen der Lehrkraft; er darf nicht mit online gehen.
    import pymupdf

    src = tmp_path / "quelle.pdf"
    with pymupdf.open() as dokument:
        dokument.new_page().insert_text((72, 72), "Arbeitsblatt")
        dokument.set_metadata({"title": "Titel", "author": "Andreas Siebel"})
        dokument.save(src)

    ziel = tmp_path / "ziel.pdf"
    publication.pdf_ohne_autor(src, ziel)

    with pymupdf.open(ziel) as dokument:
        assert not dokument.metadata.get("author")
        assert dokument.metadata.get("title") == "Titel"
        assert dokument.page_count == 1
        assert "Arbeitsblatt" in dokument[0].get_text()
    # Die Quelle bleibt unangetastet.
    with pymupdf.open(src) as dokument:
        assert dokument.metadata.get("author") == "Andreas Siebel"


def test_pdf_ohne_autor_entfernt_auch_den_xmp_eintrag(tmp_path):
    # Neuere Word-Ausgaben tragen den Namen zusätzlich im XMP-Paket.
    import pymupdf

    src = tmp_path / "quelle.pdf"
    with pymupdf.open() as dokument:
        dokument.new_page().insert_text((72, 72), "Arbeitsblatt")
        dokument.set_metadata({"author": "Andreas Siebel"})
        dokument.set_xml_metadata(
            '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
            'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<dc:creator><rdf:Seq><rdf:li>Andreas Siebel</rdf:li></rdf:Seq></dc:creator>"
            "</rdf:Description></rdf:RDF></x:xmpmeta>")
        dokument.save(src)

    ziel = tmp_path / "ziel.pdf"
    publication.pdf_ohne_autor(src, ziel)

    assert "iebel" not in ziel.read_bytes().decode("latin-1")
    with pymupdf.open(ziel) as dokument:
        assert not dokument.get_xml_metadata()
        assert dokument.page_count == 1
        assert "Arbeitsblatt" in dokument[0].get_text()


def test_pdf_ohne_autor_kopiert_unlesbare_datei_unveraendert(tmp_path):
    # Kein PDF: der Publish-Weg darf daran nicht scheitern.
    src = tmp_path / "kaputt.pdf"
    src.write_bytes(b"%PDF-test")
    ziel = tmp_path / "ziel.pdf"

    publication.pdf_ohne_autor(src, ziel)

    assert ziel.read_bytes() == b"%PDF-test"


# --- Vorab-Freigabe, Klausursperre, Lösungen, Übungen (2026-12-09) ---------------

def test_vorab_veroeffentlicht_vor_dem_datum_nur_mit_haken():
    flags = {"ab_a.qmd": True}
    einsatz = {"datum": TODAY, "material": "ab_a.qmd", "vorab": True}
    assert publication.einsatz_publishable(einsatz, {}, flags, TODAY) is True
    assert publication.einsatz_publishable({**einsatz, "vorab": "ja"}, {}, flags, TODAY) is False   # nur echtes true
    assert publication.einsatz_publishable(einsatz, {}, {}, TODAY) is False                          # Häkchen bleibt Pflicht
    assert publication.einsatz_blocked_reason(einsatz, {}, {}, TODAY) == "Material nicht abgehakt"


def _stunde(meta, materials=None):
    u = unit(data={"titel": "KA 2", "thema": "T", "fertig": True,
                   "einsatz": [{"datum": "2026-12-03", "lerngruppe": "05C"}]})
    materials = materials or {name: {"kind": "worksheet"} for name in meta}
    candidates = publication.collect_candidates([entry(u, materials, meta)], TODAY)
    return publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T10:00:00+00:00",
                                      lambda s, datum: f"/klasse-05/apps/{s['datei']}?set={s['id']}&stunde={datum}")


def test_draft_mit_abweichendem_pdf_nimmt_auch_keine_uebungen_mit():
    manifest = _stunde({
        'ab_a.qmd': {'online': True, 'pdf': 'blatt.pdf', 'loesung': {
            'name': 'ab_a-loesungen-draft.qmd', 'pdf': 'antworten.pdf', 'freigabe': 'datei'}},
        'ab_a-draft.qmd': {'online': True, 'pdf': 'neu.pdf', 'uebungen': [
            {'id': 'probe', 'titel': 'Probe', 'datei': 'probe.html'}]},
    })
    stunde = manifest['stunden'][0]
    assert [item['name'] for item in stunde['material']] == ['ab_a.qmd']
    assert not stunde['uebungen']


def test_klausur_geht_nie_online_auch_mit_online_true():
    manifest = _stunde({
        "ab_stationen.qmd": {"titel": "Stationen", "online": True, "pdf": "build/pdf/ab_stationen.pdf"},
        "ab_klassenarbeit.qmd": {"titel": "Klassenarbeit", "online": True, "pdf": "build/pdf/ka.pdf", "klausur": True,
                                 "loesung": {"name": "ka-loesung.qmd", "pdf": "build/pdf/ka-loesung.pdf"},
                                 "uebungen": [{"id": "x", "titel": "X", "datei": "x.html"}]},
    })
    stunde = manifest["stunden"][0]
    assert [m["name"] for m in stunde["material"]] == ["ab_stationen.qmd"]
    assert stunde["uebungen"] == []
    text = __import__("json").dumps(manifest)
    assert "Klassenarbeit" not in text and "ka.pdf" not in text and "ka-loesung" not in text and "klausur" not in text


def test_fachliche_metadaten_im_klassenmanifest():
    daten = dict(app_titel="Punktefeld", app_thema="Multiplikation", titel_alt="Zerlegen", thema_alt="Rechnen")
    angebot = dict(id="feld", titel="Nr. 1", datei="c8_punktefeld.html", **daten)
    manifest = _stunde({"blatt.qmd": {"titel": "Blatt", "online": True, "pdf": "blatt.pdf", "uebungen": [angebot]}})
    uebung = manifest["stunden"][0]["uebungen"][0]
    assert daten.items() <= uebung.items()
    assert uebung["titel"] == "Nr. 1"


def test_loesung_und_uebung_am_arbeitsblatt():
    s = {"id": "selbstdiagnose-c8-punktefeld-zerlegen-1", "titel": "Zerlegen", "datei": "c8_punktefeld.html", "pflicht": True}
    manifest = _stunde({"selbstdiagnose.qmd": {
        "titel": "Das kann ich", "online": True, "pdf": "build/pdf/sd.pdf",
        "loesung": {"name": "selbstdiagnose_loesungen.qmd", "pdf": "build/pdf/sd-l.pdf", "lizenz": "eigen"},
        "uebungen": [s, dict(s)]}})
    stunde = manifest["stunden"][0]
    # Die Lösung bleibt eigener Eintrag, verweist aber per `zu` auf das Arbeitsblatt —
    # der Zeitstrahl stellt beide zusammen dar wie in der Materialwerkstatt.
    assert [(m["name"], m["titel"], m["pdf"], m.get("zu")) for m in stunde["material"]] == [
        ("selbstdiagnose.qmd", "Das kann ich", "build/pdf/sd.pdf", None),
        ("selbstdiagnose_loesungen.qmd", "Lösungen: Das kann ich", "build/pdf/sd-l.pdf", "selbstdiagnose.qmd")]
    assert all("loesung" not in m and "uebungen" not in m for m in stunde["material"])
    assert stunde["uebungen"] == [{"set": s["id"], "titel": "Zerlegen", "pflicht": True, "app": "c8_punktefeld.html", "gruppe": "Das kann ich",
                                   "url": f"/klasse-05/apps/c8_punktefeld.html?set={s['id']}&stunde=2026-12-03"}]  # doppelt nur einmal


def test_stage_materials_kopiert_apps_in_den_klassenordner(tmp_path):
    app = tmp_path / "dist/c8_punktefeld.html"
    app.parent.mkdir()
    app.write_text("<html>app</html>", encoding="utf-8")
    manifest = {"schema": 1, "stunden": []}
    target = tmp_path / "build/online/klasse-05"
    copied = publication.stage_materials(tmp_path, target, manifest, {"c8_punktefeld.html": app})
    assert copied == ["apps/c8_punktefeld.html"]
    assert (target / "apps/c8_punktefeld.html").read_text(encoding="utf-8") == "<html>app</html>"


def test_make_package_ohne_uebungen_laesst_apps_und_links_weg(tmp_path):
    import io, json, zipfile
    target = tmp_path / "klasse-05"
    (target / "apps").mkdir(parents=True)
    (target / "apps/c8_punktefeld.html").write_text("<html>", encoding="utf-8")
    manifest = {"schema": 1, "stunden": [{"uebungen": [{"set": "x", "url": "/klasse-05/apps/c8_punktefeld.html"}]}]}
    (target / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert publication.zaehle_uebungen(target) == 1
    with zipfile.ZipFile(io.BytesIO(publication.make_package(target, ohne_uebungen=True))) as zf:
        assert zf.namelist() == ["klasse-05/manifest.json"]
        assert json.loads(zf.read("klasse-05/manifest.json"))["stunden"][0]["uebungen"] == []
    with zipfile.ZipFile(io.BytesIO(publication.make_package(target))) as zf:
        assert sorted(zf.namelist()) == ["klasse-05/apps/c8_punktefeld.html", "klasse-05/manifest.json"]


def test_uebungen_natuerlich_nach_titel_sortiert():
    sets = [{"id": f"s{n}", "titel": f"Nr. {n}: X", "datei": "a.html"} for n in (10, 2, 8, 1)]
    manifest = _stunde({"ab.qmd": {"titel": "AB", "online": True, "pdf": "build/pdf/ab.pdf", "uebungen": sets}})
    assert [u["titel"] for u in manifest["stunden"][0]["uebungen"]] == ["Nr. 1: X", "Nr. 2: X", "Nr. 8: X", "Nr. 10: X"]


def test_uebungen_nach_arbeitsblatt_gruppiert():
    mk = lambda n, blatt: {"id": f"{blatt}-{n}", "titel": f"Nr. {n}: X", "datei": "a.html"}  # noqa: E731
    manifest = _stunde({
        "ab_workout-dividieren.qmd": {"titel": "Workout Dividieren", "online": True, "pdf": "d.pdf", "uebungen": [mk(10, "d"), mk(8, "d")]},
        "ab_workout-multiplizieren.qmd": {"titel": "Workout Multiplizieren", "online": True, "pdf": "m.pdf", "uebungen": [mk(12, "m"), mk(1, "m")]},
    })
    got = [(u["gruppe"], u["titel"]) for u in manifest["stunden"][0]["uebungen"]]
    assert got == [("Workout Multiplizieren", "Nr. 1: X"), ("Workout Multiplizieren", "Nr. 12: X"),
                   ("Workout Dividieren", "Nr. 8: X"), ("Workout Dividieren", "Nr. 10: X")]


# --- Lösungsfreigabe je Klasse und Notizen ----------------------------------------

def test_loesung_frei_nach_datum_der_klasse():
    datei = {"pdf": "l.pdf", "freigabe": "datei"}
    klasse = {"pdf": "l.pdf", "freigabe": "klasse"}
    assert publication.loesung_frei(datei, "2026-12-08", None) is True          # online: true an der Lösung
    assert publication.loesung_frei(klasse, "2026-12-08", None) is False        # keine Freigabe
    assert publication.loesung_frei(klasse, "2026-12-08", "2026-12-08") is True  # einschließlich
    assert publication.loesung_frei(klasse, "2026-12-09", "2026-12-08") is False
    assert publication.loesung_frei({"pdf": None, "freigabe": "datei"}, "2026-12-01", "2026-12-08") is False


def test_build_manifest_nimmt_loesungen_bis_zur_freigabe_mit():
    meta = {"ab_a.qmd": {"titel": "A", "online": True, "pdf": "build/pdf/a.pdf",
                         "loesung": {"name": "ab_a-loesung.qmd", "pdf": "build/pdf/a-l.pdf", "lizenz": "eigen",
                                     "freigabe": "klasse"}}}
    u = unit(data={"titel": "E", "thema": "T", "fertig": True,
                   "einsatz": [{"datum": "2026-12-01"}, {"datum": "2026-12-03"}]})
    candidates = publication.collect_candidates([entry(u, {"ab_a.qmd": {"kind": "worksheet"}}, meta)], TODAY)

    def loesungen(bis):
        manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "x", loesungen_bis=bis)
        return [[(m.get("name"), m.get("zu")) for m in s["material"] if m.get("kind") == "loesung"]
                for s in manifest["stunden"]]

    assert loesungen(None) == [[], []]
    assert loesungen({"klasse-05": "2026-12-01"}) == [[("ab_a-loesung.qmd", "ab_a.qmd")], []]
    assert loesungen({"klasse-10": "2026-12-31"}) == [[], []]   # gilt nur für die eigene Klasse


def test_ist_notiz():
    assert publication.ist_notiz("winterfest-notizen")
    assert publication.ist_notiz("ab_mini_kopfuebung-2026-12-08-notizen")
    assert publication.ist_notiz("notiz_winterfest")
    assert publication.ist_notiz("", "Winterfest Notizen")
    assert not publication.ist_notiz("ab_notizzettel-vorlage", "Potenzen")
    assert not publication.ist_notiz(None)


def test_preview_loesungsfreigabe_und_notizen_ende_zu_ende(tmp_path, monkeypatch):
    import httpx

    from material_ui.app import create_app
    from material_ui.plugins.online import delivery

    base = tmp_path / "unterricht/mathematik/klasse-10/potenzen"
    einheit = base / "01-einfuehrung"
    notizen = base / "winterfest-notizen"
    for folder in (einheit, notizen):
        folder.mkdir(parents=True)
    (einheit / "einheit.yaml").write_text(
        "titel: Einführung\nthema: Potenzen\nkurzbeschreibung: x\nfertig: true\neinsatz:\n- datum: '2026-11-03'\n", encoding="utf-8")
    (einheit / "ab_a.qmd").write_text("---\ntitle: A\nonline: true\nlizenz: eigen\n---\nText\n", encoding="utf-8")
    (einheit / "ab_a-loesung.qmd").write_text("---\ntitle: Lösung A\nkind: Lösung\n---\nText\n", encoding="utf-8")
    (einheit / "ab_a-notizen.md").write_text("Privat\n", encoding="utf-8")
    (notizen / "einheit.yaml").write_text(
        "titel: Winterfest Notizen\nthema: W\nkurzbeschreibung: ''\neinsatz:\n- datum: '2026-11-04'\n", encoding="utf-8")
    pdf = tmp_path / "build/pdf/unterricht/mathematik/klasse-10/potenzen/01-einfuehrung"
    pdf.mkdir(parents=True)
    (pdf / "ab_a.pdf").write_bytes(b"%PDF-1.4\n")
    (pdf / "ab_a-loesung.pdf").write_bytes(b"%PDF-1.4\n")
    stamp_pdf(tmp_path, einheit / "ab_a.qmd")
    stamp_pdf(tmp_path, einheit / "ab_a-loesung.qmd")

    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    client = app.test_client()
    api = "/api/plugins/online-material"
    monkeypatch.setenv("OM_PUBLISH_URL", "https://material.example.org")
    monkeypatch.setenv("OM_PUBLISH_KEY", "test-key")
    published = {}
    uploads = []

    def get_manifest(url, **kwargs):
        assert url == "https://material.example.org/api/publish"
        assert kwargs["params"] == {"klasse": "klasse-10"}
        assert kwargs["headers"]["Authorization"] == "Bearer test-key"
        request = httpx.Request("GET", url)
        if not published:
            return httpx.Response(404, headers={"X-Material-Previous": "-"}, request=request)
        response = httpx.Response(200, json=published, request=request)
        response.headers["X-Material-Previous"] = hashlib.sha256(response.content).hexdigest()
        return response

    def upload(url, *, params, content, headers, **kwargs):
        assert url == "https://material.example.org/api/publish"
        assert params == {"klasse": "klasse-10"}
        expected = hashlib.sha256(httpx.Response(200, json=published).content).hexdigest() if published else "-"
        assert headers["X-Material-Previous"] == expected
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            manifest = json.loads(archive.read("klasse-10/manifest.json"))
        published.clear()
        published.update(manifest)
        uploads.append(manifest)
        return httpx.Response(200, json={"klasse": manifest["klasse"], "release_id": "a" * 64}, request=httpx.Request("PUT", url))

    monkeypatch.setattr(delivery.httpx, "get", get_manifest)
    monkeypatch.setattr(delivery.httpx, "put", upload)

    def prepare():
        response = client.post(f"{api}/prepare", json={"klasse": "10"})
        assert response.status_code == 200
        return response.json

    def confirm(review):
        return client.post(f"{api}/publish", json={
            "klasse": review["klasse"], "dry_run": False, "revision": review["revision"],
        })

    try:
        data = client.get(f"{api}/preview?klasse=10").get_json()
        assert [s["titel"] for s in data["stunden"]] == ["Einführung"]          # Notiz-Einheit fehlt
        assert all("Winterfest" not in w["titel"] for w in data["wartet"])
        assert "ab_a-notizen.md" not in data["not_online"]
        stunde = data["stunden"][0]
        assert [m["name"] for m in stunde["material"]] == ["ab_a.qmd"]
        assert (stunde["loesungen_online"], stunde["loesungen_privat"], data["loesungen_bis"]) == (0, 1, None)
        review = prepare()
        assert review["stand"] == "leer"
        assert [item["titel"] for item in review["aenderungen"]["neu"]] == ["A"]
        assert client.post(f"{api}/publish", json={"klasse": "10", "dry_run": False}).status_code == 400
        source = einheit / "ab_a.qmd"
        original = source.read_text(encoding="utf-8")
        source.write_text(original + "Geänderte Aufgabe\n", encoding="utf-8")
        assert confirm(review).status_code == 409
        assert uploads == []
        source.write_text(original.replace("online: true", "online: false"), encoding="utf-8")
        assert confirm(review).status_code == 409
        assert uploads == []
        source.write_text(original, encoding="utf-8")
        review = prepare()
        response = confirm(review)
        assert response.status_code == 200
        assert response.json["release_id"] == "a" * 64
        assert not any(prepare()["aenderungen"].values())

        assert client.post(f"{api}/loesungen", json={"klasse": "10", "bis": "2026-11-03"}).status_code == 200
        data = client.get(f"{api}/preview?klasse=10").get_json()
        stunde = data["stunden"][0]
        assert data["loesungen_bis"] == "2026-11-03"
        assert [(m["name"], m["titel"], m.get("zu")) for m in stunde["material"]] == [
            ("ab_a.qmd", "A", None), ("ab_a-loesung.qmd", "Lösungen: A", "ab_a.qmd")]
        assert (stunde["loesungen_online"], stunde["loesungen_privat"]) == (1, 0)
        (pdf / "ab_a.pdf").write_bytes(b"%PDF-1.4\nneue Fassung")
        stamp_pdf(tmp_path, source)
        assert confirm(review).status_code == 409
        review = prepare()
        assert [item["art"] for item in review["aenderungen"]["neu"]] == ["Lösung"]
        assert [item["titel"] for item in review["aenderungen"]["ersetzt"]] == ["A"]
        assert client.post(f"{api}/publish", json={
            "klasse": "11", "dry_run": False, "revision": review["revision"],
        }).status_code == 400
        published["generated"] = "extern aktualisiert"
        assert confirm(review).status_code == 409
        assert len(uploads) == 1
        review = prepare()
        assert confirm(review).status_code == 200

        assert client.post(f"{api}/loesungen", json={"klasse": "", "bis": "2026-11-03"}).status_code == 400
        assert client.post(f"{api}/loesungen", json={"klasse": "10", "bis": "morgen"}).status_code == 400
        assert client.post(f"{api}/loesungen", json={"klasse": "10", "bis": None}).status_code == 200
        review = prepare()
        assert [item["art"] for item in review["aenderungen"]["entfaellt"]] == ["Lösung"]
        staged_pdf = next((tmp_path / "build/online/klasse-10/material").rglob("ab_a.pdf"))
        staged_pdf.write_bytes(b"%PDF-1.4\nungepruefte Fassung")
        assert confirm(review).status_code == 409
        assert client.get(f"{api}/preview?klasse=10").get_json()["loesungen_bis"] is None
    finally:
        app.extensions["material_runtime"].close()


def test_pdf_pruefung_baut_nur_freigegebene_quellen_und_erhaelt_letztes_paket(tmp_path, monkeypatch):
    from material_core.builds import BuildService
    from material_core.lernstand import pdf_path
    from material_ui.app import create_app
    from material_ui.plugins.online import delivery

    folder = tmp_path / 'unterricht/mathematik/klasse-05/teilung'
    folder.mkdir(parents=True)
    (folder / 'einheit.yaml').write_text(
        "titel: Division\nthema: Teilen\nkurzbeschreibung: Test\nfertig: true\neinsatz:\n"
        "- {datum: '2020-12-01', material: ab_a.qmd}\n- {datum: '2020-12-02', material: ab_a.qmd}\n"
        "- {datum: '2020-12-02', material: ab_fremd.qmd}\n- {datum: '2099-12-01', material: ab_b.qmd}\n")
    source = folder / 'ab_a.qmd'
    solution = folder / 'ab_a-loesung.qmd'
    source.write_text('---\ntitle: A\nonline: true\nlizenz: eigen\n---\nAlt\n')
    solution.write_text('---\ntitle: Antwort\nkind: Lösung\n---\nLösung\n')
    (folder / 'ab_b.qmd').write_text('---\ntitle: B\nonline: true\nlizenz: eigen\n---\nPrivat\n')
    (folder / 'ab_fremd.qmd').write_text(
        '---\ntitle: Fremd\nonline: true\nlizenz: fremd\nonline_datei: frei.pdf\n---\nOriginal\n')
    (tmp_path / 'frei.pdf').write_bytes(b'%PDF-bereinigt')
    built = []

    def render(service, path):
        built.append(path)
        if 'Fehler' in path.read_text():
            raise ValueError('Renderfehler')
        pdf = pdf_path(path, tmp_path)
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(b'%PDF-' + path.read_bytes())
        stamp_pdf(tmp_path, path)

    monkeypatch.setattr(BuildService, 'build_document', render)
    monkeypatch.setattr(delivery, 'target_for', lambda klasse: ('', '', ''))
    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    client = app.test_client()
    api = '/api/plugins/online-material'
    try:
        preview = client.get(f'{api}/preview?klasse=05').json
        assert preview['missing_pdf'] == ['ab_a.qmd']
        assert not preview['lizenz_gesperrt'] and built == []
        assert client.post(f'{api}/build', json={'klasse': '05'}).status_code == 200
        assert built == [source]
        source.write_text(source.read_text().replace('Alt', 'Neu'))
        preview = client.get(f'{api}/preview?klasse=05').json
        assert preview['missing_pdf'] == ['ab_a.qmd'] and built == [source]
        assert 'veraltet' in str(preview['pdf_probleme'])
        assert client.post(f'{api}/loesungen', json={'klasse': '05', 'bis': '2020-12-01'}).status_code == 200
        result = client.post(f'{api}/prepare', json={'klasse': '05'})
        assert result.status_code == 200 and result.json['vorschau']['missing_pdf'] == []
        assert built == [source, source, solution]
        package = tmp_path / 'build/online/klasse-05'
        staged = next(package.rglob('ab_a.pdf'))
        assert b'Neu' in staged.read_bytes()
        assert next(package.rglob('frei.pdf')).read_bytes() == b'%PDF-bereinigt'
        assert client.post(f'{api}/build', json={'klasse': '05'}).status_code == 200
        assert built == [source, source, solution]
        BuildService(tmp_path, None).render_stamp(source).unlink()
        assert 'Nachweis' in str(client.get(f'{api}/preview?klasse=05').json['pdf_probleme'])
        source.write_text(source.read_text() + 'Fehler\n')
        failed = client.post(f'{api}/prepare', json={'klasse': '05'})
        assert failed.status_code == 400 and 'ab_a.qmd' in failed.get_data(as_text=True)
        assert b'Neu' in staged.read_bytes()
        assert client.post(f'{api}/publish', json={'klasse': '05'}).status_code == 409
    finally:
        app.extensions['material_runtime'].close()


def test_drafts_bleiben_trotz_freigabe_und_loesungslink_privat(tmp_path):
    from material_ui.app import create_app

    folder = tmp_path / 'unterricht/mathematik/klasse-05/teilung'
    folder.mkdir(parents=True)
    (folder / 'einheit.yaml').write_text(
        "titel: Division\nthema: Teilen\nkurzbeschreibung: Test\nfertig: true\n"
        "einsatz:\n- datum: '2020-12-01'\n")
    pdfs = tmp_path / 'build/pdf' / folder.relative_to(tmp_path)
    pdfs.mkdir(parents=True)
    for stem in ('ab_a', 'ab_a-draft', 'ab_a-loesungen-draft'):
        link = 'loesung: ab_a-loesungen-draft.qmd\n' if stem == 'ab_a' else ''
        (folder / f'{stem}.qmd').write_text(f'---\ntitle: A\nonline: true\nlizenz: eigen\n{link}---\nText\n')
        (pdfs / f'{stem}.pdf').write_bytes(b'%PDF-1.4\n')
        stamp_pdf(tmp_path, folder / f'{stem}.qmd')
    app = create_app(config=AppConfig(tmp_path))
    try:
        result = app.test_client().get('/api/plugins/online-material/preview?klasse=05').get_json()
        assert [item['name'] for item in result['stunden'][0]['material']] == ['ab_a.qmd']
        assert 'draft' not in json.dumps(result)
    finally:
        app.extensions['material_runtime'].close()


def test_probeklausur_nur_mit_ausdruecklicher_freigabe_online(tmp_path):
    """Probeklausur ist Vorbereitungsmaterial — aber nur mit `online_klausur: true` publish-fähig."""
    from material_ui.app import create_app

    folder = tmp_path / "unterricht/informatik/klasse-12/klausur/klausur"
    folder.mkdir(parents=True)
    (folder / "einheit.yaml").write_text(
        "titel: Klausur\nthema: Klausur\nkurzbeschreibung: Vorbereitung\ntyp: klausur\nfertig: false\n"
        "arbeitsblaetter_fertig:\n  probeklausur.qmd: true\n"
        "einsatz:\n- datum: '2026-12-16'\n  lerngruppe: Q1\n  material: probeklausur.qmd\n  vorab: true\n",
        encoding="utf-8")
    blatt = "---\ntitle: Probeklausur\nkind: Arbeitsblatt\ntags: [informatik, klausur, Probeklausur]\n"
    kopf = "online: true\nlizenz: eigen\nloesung: probeklausur-loesungen.qmd\n"
    (folder / "probeklausur.qmd").write_text(blatt + kopf + "---\nText\n", encoding="utf-8")
    (folder / "probeklausur-loesungen.qmd").write_text(
        "---\ntitle: Musterlösung\nkind: Lösung\n" + kopf + "---\nText\n", encoding="utf-8")
    pdf = tmp_path / "build/pdf/unterricht/informatik/klasse-12/klausur/klausur"
    pdf.mkdir(parents=True)
    for name in ("probeklausur.pdf", "probeklausur-loesungen.pdf"):
        (pdf / name).write_bytes(b"%PDF-1.4\n")

    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    client = app.test_client()
    api = "/api/plugins/online-material"
    try:
        data = client.get(f"{api}/preview?klasse=12").get_json()
        assert [m["name"] for m in data["stunden"][0]["material"]] == []
        assert data["klausur_gesperrt"] == ["probeklausur.qmd"]

        (folder / "probeklausur.qmd").write_text(
            blatt + kopf + "online_klausur: true\n---\nText\n", encoding="utf-8")
        (folder / "probeklausur-loesungen.qmd").write_text(
            "---\ntitle: Musterlösung\nkind: Lösung\n" + kopf + "online_klausur: true\n---\nText\n", encoding="utf-8")
        stamp_pdf(tmp_path, folder / "probeklausur.qmd")
        stamp_pdf(tmp_path, folder / "probeklausur-loesungen.qmd")
        data = client.get(f"{api}/preview?klasse=12").get_json()
        assert data["klausur_gesperrt"] == []
        assert [(m["name"], m.get("zu")) for m in data["stunden"][0]["material"]] == [
            ("probeklausur.qmd", None), ("probeklausur-loesungen.qmd", "probeklausur.qmd")]
        assert (data["stunden"][0]["loesungen_online"], data["stunden"][0]["loesungen_privat"]) == (1, 0)

        build = client.post(f"{api}/build", json={"klasse": "12"})
        assert build.status_code == 200
        manifest = build.get_json()["manifest"]
        assert [m["name"] for m in manifest["stunden"][0]["material"]] == [
            "probeklausur.qmd", "probeklausur-loesungen.qmd"]
    finally:
        app.extensions["material_runtime"].close()


@pytest.mark.skipif(not shutil.which("rsync"), reason="rsync ist nicht installiert")
@pytest.mark.parametrize("via_ssh", [False, True])
def test_rsync_vergleicht_und_ersetzt_nur_die_ausgewaehlte_klasse(tmp_path, monkeypatch, via_ssh):
    from material_ui.plugins.online import delivery

    remote = tmp_path / "web root"
    other_class = remote / "klasse-06"
    other_class.mkdir(parents=True)
    (other_class / "manifest.json").write_text("{}")
    monkeypatch.delenv("OM_PUBLISH_URL", raising=False)
    address = str(remote)
    if via_ssh:
        # rsync baut den Remote-Befehl wie für SSH, der Test startet ihn lokal.
        remote_shell = tmp_path / "remote-shell"
        remote_shell.write_text('#!/bin/sh\nshift\nexec sh -c "$*"\n')
        remote_shell.chmod(0o700)
        monkeypatch.setenv("RSYNC_RSH", str(remote_shell))
        address = f"example.org:{remote}"
    monkeypatch.setenv("OM_PUBLISH_TARGET", address)
    target = delivery.target_for("klasse-05")
    assert delivery.published_manifest(target, "klasse-05") == ({}, "-")
    stage = tmp_path / "klasse-05"
    stage.mkdir()
    manifest = {"schema": 1, "klasse": "klasse-05", "stunden": [
        {"id": "std-alt", "datum": "2026-12-03", "einheit": "brueche", "titel": "Vorher"}]}
    manifest_path = stage / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    pdf = stage / "ab.pdf"
    pdf.write_bytes(b"alte Fassung")
    os.utime(pdf, (1700000000, 1700000000))
    delivery.upload(stage, target, False, "-")
    assert delivery.published_manifest(target, "klasse-05") == (manifest, publication.file_hash(manifest_path))
    previous = publication.file_hash(manifest_path)
    pdf.write_bytes(b"neue Fassung")
    os.utime(pdf, (1700000000, 1700000000))
    manifest["generated"] = "zweite Veröffentlichung"
    manifest["stunden"][0].update(id="std2-neu", titel="Nachher")
    manifest_path.write_text(json.dumps(manifest))
    published = remote / "klasse-05"
    (published / "veraltet.pdf").touch()
    delivery.upload(stage, target, False, previous)
    neu, _ = delivery.published_manifest(target, "klasse-05")
    assert neu["stunden"][0]["id_alt"] == ["std-alt"]
    assert "id_alt" not in json.loads(manifest_path.read_text())["stunden"][0]
    assert (published / "ab.pdf").read_bytes() == b"neue Fassung"
    assert not (published / "veraltet.pdf").exists()
    with pytest.raises(Conflict):
        delivery.upload(stage, target, False, previous)
    assert (other_class / "manifest.json").is_file()


def test_manifest_vergleicht_foerderangebote():
    def manifest(*entries):
        return {"stunden": [{"datum": "2026-12-03", "einheit": "brueche", "foerder": list(entries)}]}

    before = manifest({"id": "a", "titel": "Wird aktualisiert", "pdf": "alt.pdf"},
                      {"id": "b", "titel": "Entfällt"})
    after = manifest({"id": "a", "titel": "Wird aktualisiert", "pdf": "neu.pdf"},
                     {"id": "c", "titel": "Kommt hinzu"})
    changes = publication.manifest_changes(before, after)
    for key, title in (("neu", "Kommt hinzu"), ("ersetzt", "Wird aktualisiert"), ("entfaellt", "Entfällt")):
        assert [(item["art"], item["titel"]) for item in changes[key]] == [("Förderangebot", title)]


def test_sortierung_vertraegt_hochgestellte_zahlen_und_sterne_im_titel():
    titel = ["Nr. 6 ★★ Quadratzahlen bis 30²", "Nr. 6 ★ Quadratzahlen bis 12²", "Nr. 10 ★ Rest", "Nr. 7 ★ Potenz⁴"]
    sets = [{"id": f"s{i}", "titel": t, "datei": "a.html"} for i, t in enumerate(titel)]
    manifest = _stunde({"ab.qmd": {"titel": "AB", "online": True, "pdf": "build/pdf/ab.pdf", "uebungen": sets}})
    assert [u["titel"] for u in manifest["stunden"][0]["uebungen"]] == [
        "Nr. 6 ★ Quadratzahlen bis 12²", "Nr. 6 ★★ Quadratzahlen bis 30²", "Nr. 7 ★ Potenz⁴", "Nr. 10 ★ Rest"]


# --- Selbstdiagnose: Nummern für die Eingabe auf der Einstiegsseite -------------

def test_diagnose_eintraege_aus_tabelle_und_aus_ueberschriften():
    tabelle = ("---\ntitle: Bogen\n---\n\n::: {.selbstdiagnose}\n| Nr. | Ich kann … | Beispiel | 🙂 | 😕 |\n"
               "|:---:|:---|:---|:---:|:---:|\n| 1 | … Potenzen berechnen. | Berechne $2^6 \\qquad 3^2$. | ○ | ○ |\n"
               "| 2 | … mit [Potenzen]{.loesung} zählen.<br>Mehr | Lies ab. [Koordinatensystem \\| x=-3..3] | ○ | ○ |\n:::\n")
    assert diagnose.eintraege(tabelle) == [
        {"nr": "1", "text": "Potenzen berechnen.", "beispiel": "Berechne 2⁶, 3²."},
        {"nr": "2", "text": "mit Potenzen zählen. Mehr", "beispiel": "Lies ab. (Abbildung im Bogen)"}]
    kopf = ("---\ntitle: Bogen\n---\n\n## 1 Ergebnisse einschätzen\n\n::: {.kompetenz stufe=\"1\"}\nIch kann $x$ schätzen.\n:::\n\n"
            "text\n\n::: {.kompetenz stufe=\"2\"}\nIch kann rechnen.\n:::\n\n## 2 Zerlegen\n\n## 2 Zerlegen, Teil 2\n")
    assert diagnose.eintraege(kopf) == [
        {"nr": "1", "text": "Ergebnisse einschätzen", "kompetenzen": ["Ich kann x schätzen.", "Ich kann rechnen."]},
        {"nr": "2", "text": "Zerlegen"}]


def test_kompetenztest_kommt_aus_dem_bogen_ins_paket(tmp_path):
    ordner = tmp_path / "unterricht/thema/einheit"
    ordner.mkdir(parents=True)
    (ordner / "selbstdiagnose.qmd").write_text(
        "## 1 Zahlen\n\n::: {.kompetenz stufe=\"1\"}\nIch kann zählen.\n:::\n\n## 2 Formen\n", encoding="utf-8")
    aufgaben = ordner / "selbstdiagnose.test.yaml"
    aufgaben.write_text("titel: Teste dich\nnummern:\n  1:\n    - {kompetenz: 1, typ: eingabe, text: 1 + 1, "
                        "felder: [{loesung: 2}]}\n  2:\n    - {typ: eingabe, text: 2 + 2, felder: [{loesung: 4}]}\n",
                        encoding="utf-8")
    ziel = tmp_path / "klasse-05"
    ziel.mkdir()
    fremd = {"set": "a", "titel": "Nr. 1", "url": "/klasse-05/apps/a.html"}
    manifest = {"stunden": [{"einheit": "unterricht/thema/einheit", "uebungen": [fremd], "material": [
        {"name": "selbstdiagnose.qmd", "titel": "Bogen", "diagnose": [{"nr": "1", "text": "alt", "tipp": "Tipp"}]}]}]}
    for _ in range(2):                    # erneuter Lauf ersetzt, statt zu verdoppeln
        pfade = diagnose.ins_paket(tmp_path, ziel, manifest)
    assert pfade == ["tests/thema-einheit-selbstdiagnose.json"]
    test = json.loads((ziel / pfade[0]).read_text())
    assert test["schema"] == "classroom.test/1"
    assert test["kompetenzen"] == [
        {"id": "1", "titel": "Zahlen", "tipp": "Tipp", "aufgaben": [
            {"typ": "eingabe", "text": "1 + 1", "felder": [{"loesung": 2}], "kompetenz": "Ich kann zählen."}]},
        {"id": "2", "titel": "Formen", "aufgaben": [
            {"typ": "eingabe", "text": "2 + 2", "felder": [{"loesung": 4}]}]}]
    stunde = manifest["stunden"][0]
    assert stunde["material"][0]["diagnose"] == [
        {"nr": "1", "text": "Zahlen", "kompetenzen": ["Ich kann zählen."], "tipp": "Tipp",
         "test": "test-thema-einheit-selbstdiagnose"},
        {"nr": "2", "text": "Formen", "test": "test-thema-einheit-selbstdiagnose"}]
    assert [u["set"] for u in stunde["uebungen"]] == ["a", "test-thema-einheit-selbstdiagnose"]
    assert stunde["uebungen"][1]["sha256"] == publication.file_hash(ziel / pfade[0])

    (ziel / "manifest.json").write_text(json.dumps(manifest))
    with zipfile.ZipFile(io.BytesIO(publication.make_package(ziel, ohne_uebungen=True))) as paket:
        assert paket.namelist() == ["klasse-05/manifest.json"]
        assert '"test"' not in paket.read("klasse-05/manifest.json").decode()

    aufgaben.write_text("titel: T\nnummern: {1: [{kompetenz: 1, typ: eingabe, text: x, felder: [{loesung: 2}]}]}\n",
                        encoding="utf-8")
    with pytest.raises(ValueError, match="Nummern ohne Aufgaben: 2"):
        diagnose.ins_paket(tmp_path, ziel, manifest)
    aufgaben.write_text("titel: T\nnummern: {1: [{typ: eingabe, text: x, felder: [{loesung: 2}]}], "
                        "2: [{typ: eingabe, text: y, felder: [{loesung: 4}]}]}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Ich kann zählen"):
        diagnose.ins_paket(tmp_path, ziel, manifest)
    aufgaben.write_text("titel: T\nnummern: {9: []}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="fehlen im Bogen: 9"):
        diagnose.ins_paket(tmp_path, ziel, manifest)


def test_kopfuebung_kommt_aus_dem_arbeitsblatt_ins_paket(tmp_path):
    ordner = tmp_path / "unterricht/thema/einheit"
    ordner.mkdir(parents=True)
    (ordner / "ab_mini_kopfuebung.qmd").write_text("# Kopfübung\n", encoding="utf-8")
    aufgaben = ordner / "ab_mini_kopfuebung.test.yaml"
    gut = ("titel: Kopfübung\nthema: Zahlen\naufgaben:\n"
           "  - {id: plus, titel: Addieren, ueben: {app: a, modus: b, stufe: 1}, typ: eingabe, text: 1 + 1, "
           "felder: [{loesung: 2}]}\n  - {id: minus, titel: Subtrahieren, typ: eingabe, text: 3 - 1, felder: [{loesung: 2}]}\n")
    aufgaben.write_text(gut, encoding="utf-8")
    ziel = tmp_path / "klasse-05"
    ziel.mkdir()
    manifest = {"stunden": [{"einheit": "unterricht/thema/einheit", "material": [
        {"name": "ab_mini_kopfuebung.qmd", "titel": "Blatt"},
        {"name": "ab_mini_kopfuebung.qmd", "titel": "Blatt", "kind": "loesung"}]}]}
    for _ in range(2):
        pfade = diagnose.ins_paket(tmp_path, ziel, manifest)
    assert pfade == ["tests/thema-einheit-ab-mini-kopfuebung.json"]
    assert json.loads((ziel / pfade[0]).read_text()) == {
        "schema": "classroom.test/1", "titel": "Kopfübung", "kompetenzen": [
            {"id": "plus", "titel": "Addieren", "ueben": {"app": "a", "modus": "b", "stufe": 1}, "aufgaben": [
                {"typ": "eingabe", "text": "1 + 1", "felder": [{"loesung": 2}]}]},
            {"id": "minus", "titel": "Subtrahieren", "aufgaben": [
                {"typ": "eingabe", "text": "3 - 1", "felder": [{"loesung": 2}]}]}]}
    uebung, = manifest["stunden"][0]["uebungen"]
    assert (uebung["set"], uebung["gruppe"], uebung["thema_alt"], uebung["art"]) == (
        "test-thema-einheit-ab-mini-kopfuebung", "Blatt", "Zahlen", "Kopfübung")
    assert uebung["sha256"] == publication.file_hash(ziel / pfade[0])

    for alt, neu, meldung in (("id: minus", "id: plus", "doppelt"), ("id: plus", "id: Plus!", "`id`"),
                              ("titel: Addieren, ", "", "`titel` fehlt"), ("stufe: 1", "stufe: x", "`ueben`"),
                              ("thema:", "tema:", "Unbekannte Angaben: tema"), ("aufgaben:", "nummern:", "`aufgaben`")):
        aufgaben.write_text(gut.replace(alt, neu, 1), encoding="utf-8")
        with pytest.raises(ValueError, match=meldung):
            diagnose.ins_paket(tmp_path, ziel, manifest)
    aufgaben.unlink()                     # ohne Quelle verschwindet die Übung wieder
    assert diagnose.ins_paket(tmp_path, ziel, manifest) == []
    assert manifest["stunden"][0]["uebungen"] == []


@pytest.mark.parametrize("bogen", [{}, {"diagnose": [{"nr": "1", "text": "Zahlen"}]}])
def test_revision_beruecksichtigt_test_yaml(tmp_path, bogen):
    quelle = tmp_path / "unterricht/thema/selbstdiagnose.qmd"
    quelle.parent.mkdir(parents=True)
    quelle.write_text("## 1 Zahlen", encoding="utf-8")
    pdf = tmp_path / "build/pdf/selbstdiagnose.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"pdf")
    manifest = {"stunden": [{"einheit": "unterricht/thema", "material": [
        {"name": "selbstdiagnose.qmd", "pdf": "build/pdf/selbstdiagnose.pdf",
         **bogen}]}]}
    plan = PublicationPlan(TODAY, [], [], manifest, {}, {}, {})
    vorher = plan.revision(tmp_path)
    aufgaben = quelle.with_suffix(".test.yaml")
    aufgaben.write_text("titel: Test\nnummern: {}\n", encoding="utf-8")
    angelegt = plan.revision(tmp_path)
    assert angelegt != vorher
    aufgaben.write_text("titel: Geändert\nnummern: {}\n", encoding="utf-8")
    assert plan.revision(tmp_path) != angelegt
    aufgaben.unlink()
    assert plan.revision(tmp_path) == vorher


def test_kompetenztest_ueben_verweis_je_nummer(tmp_path):
    """`ueben` im .test.yaml landet je Kompetenz im Test (Lernapp nach einem Fehler)."""
    ordner = tmp_path / "unterricht/thema/einheit"
    ordner.mkdir(parents=True)
    (ordner / "selbstdiagnose.qmd").write_text("## 1 Zahlen\n", encoding="utf-8")
    yaml_datei = ordner / "selbstdiagnose.test.yaml"
    yaml_datei.write_text(
        "titel: Teste dich\nueben:\n  1: {app: c3_einmaleins, modus: blitz, stufe: 3}\n"
        "nummern:\n  1:\n    - {typ: auswahl, text: 2 + 2, optionen: [{text: '4', richtig: true}]}\n",
        encoding="utf-8")
    items = diagnose.eintraege((ordner / "selbstdiagnose.qmd").read_text(encoding="utf-8"))
    test = diagnose.kompetenztest(YAML(typ="safe").load(yaml_datei.read_text(encoding="utf-8")),
                                  items, yaml_datei.name)
    assert test["kompetenzen"][0]["ueben"] == {"app": "c3_einmaleins", "modus": "blitz", "stufe": 3}


def test_ist_selbstdiagnose_nach_name_oder_frontmatter():
    assert publication.ist_selbstdiagnose("selbstdiagnose.qmd")
    assert not publication.ist_selbstdiagnose("selbstdiagnose_loesungen.qmd")
    assert publication.ist_selbstdiagnose("ab_check.qmd", {"diagnose": True})
    assert not publication.ist_selbstdiagnose("selbstdiagnose.qmd", {"diagnose": False})


def test_diagnose_landet_im_manifest_aber_nie_bei_klausuren():
    u = unit(data={"titel": "Klausur", "thema": "Potenzen", "fertig": True,
                   "einsatz": [{"datum": "2026-12-01", "material": "selbstdiagnose.qmd"}],
                   "arbeitsblaetter_fertig": {"selbstdiagnose.qmd": True}})
    items = [{"nr": "1", "text": "Potenzen berechnen."}]
    meta = {"selbstdiagnose.qmd": {"titel": "Bogen", "online": True, "pdf": "b.pdf", "diagnose": items},
            "klausur.qmd": {"titel": "Klausur", "online": True, "pdf": "k.pdf", "klausur": True, "diagnose": items}}
    c = publication.collect_candidates([entry(u, {"selbstdiagnose.qmd": {}, "klausur.qmd": {}}, meta)], TODAY)
    by = {m["name"]: m for m in c[0]["materials"]}
    assert by["selbstdiagnose.qmd"]["diagnose"] == items
    assert "klausur.qmd" not in by
    manifest = publication.build_manifest("klasse-05", c, {}, {}, {}, "jetzt")
    assert manifest["stunden"][0]["material"][0]["diagnose"] == items


# --- Klartext: keine LaTeX-/Markdown-Reste auf der Einstiegsseite -----------------

def test_klartext_formeln_und_auszeichnung():
    from material_ui.plugins.online.klartext import klartext
    assert klartext("berechnen, wie sich eine Vergrößerung von $x$ auf $y$ auswirkt.") == \
        "berechnen, wie sich eine Vergrößerung von x auf y auswirkt."
    assert klartext(r"Berechne $2^6$ und $\text{0,1}^3$.") == "Berechne 2⁶ und 0,1³."
    assert klartext(r"$\left(\frac34\right)^{-1}$") == "(3/4)⁻¹"
    assert klartext(r"$125^{2/3}$ und $\sqrt[3]{54}$") == "125^(2/3) und ³√54"
    assert klartext(r"$y=-3(x+2)^3-1$") == "y = -3(x + 2)³ - 1"
    assert klartext(r"$x\ne0$, $a_n$, $45^\circ$, $\mathbb{R}$") == "x ≠ 0, aₙ, 45°, ℝ"
    assert klartext(r"**a)** [Potenzen]{.loesung} `self`<br>mehr") == "a) Potenzen self mehr"
    assert klartext("Preis 3 $ und 4 $") == "Preis 3 $ und 4 $"          # kein Mathe-Paar: bleibt
    assert klartext("Nr. 7 ★★ Terme") == "Nr. 7 ★★ Terme"


def test_diagnose_und_manifest_in_klartext():
    bogen = "| 20 | … berechnen, wie $x$ auf $y$ wirkt. | $y=a\\cdot x^2$ | ○ | ○ |\n"
    assert diagnose.eintraege(bogen) == [{"nr": "20", "text": "berechnen, wie x auf y wirkt.", "beispiel": "y = a · x²"}]
    u = unit(data={"titel": "Potenzen $a^n$", "thema": "Potenzen", "fertig": True,
                   "einsatz": [{"datum": "2026-12-01", "material": "ab.qmd"}], "arbeitsblaetter_fertig": {"ab.qmd": True}})
    meta = {"ab.qmd": {"titel": "Rechnen mit $10^{-3}$", "online": True, "pdf": "a.pdf"}}
    c = publication.collect_candidates([entry(u, {"ab.qmd": {}}, meta)], TODAY)
    manifest = publication.build_manifest("klasse-10", c, {}, {}, {}, "jetzt")
    assert manifest["stunden"][0]["material"][0]["titel"] == "Rechnen mit 10⁻³"
    assert "$" not in str(manifest)


# --- URL-basierte Materialien (Kind qmd): gerendertes HTML + Quelle statt PDF -----

def _qmd_eintrag(u, html="build/neutral/unterricht/dokument.html", quelle="unterricht/dokument.qmd"):
    materials = {"dokument.qmd": {"kind": "qmd"}, "ab_alt.qmd": {"kind": "worksheet"}}
    meta = {
        "dokument.qmd": {"titel": "Dokument", "online": True, "pdf": None,
                         "html": html, "quelle": quelle},
        "ab_alt.qmd": {"titel": "AB", "online": True, "pdf": "build/pdf/ab_alt.pdf"},
    }
    return publication.collect_candidates([entry(u, materials, meta)], TODAY)


def test_build_manifest_qmd_url_basiert_mit_html_und_quelle():
    u = unit(data={"titel": "A", "thema": "T", "fertig": True, "einsatz": [{"datum": "2026-12-01"}]})
    manifest = publication.build_manifest("klasse-05", _qmd_eintrag(u), {}, {}, {}, "2026-12-04T10:00:00+00:00")
    mats = {m["name"]: m for m in manifest["stunden"][0]["material"]}
    # qmd landet URL-basiert im Manifest (url + quelle), das PDF-AB wie bisher
    assert mats["dokument.qmd"]["kind"] == "qmd"
    assert mats["dokument.qmd"]["url"] == "build/neutral/unterricht/dokument.html"
    assert mats["dokument.qmd"]["quelle"] == "unterricht/dokument.qmd"
    assert not mats["dokument.qmd"].get("pdf")
    assert mats["ab_alt.qmd"]["pdf"] == "build/pdf/ab_alt.pdf"
    assert "url" not in mats["ab_alt.qmd"] and "quelle" not in mats["ab_alt.qmd"]
    # ohne gerendertes HTML (fehlt oder veraltet) bleibt das qmd draußen, das AB bleibt
    manifest2 = publication.build_manifest("klasse-05", _qmd_eintrag(u, html=None), {}, {}, {},
                                           "2026-12-04T10:00:00+00:00")
    assert [m["name"] for m in manifest2["stunden"][0]["material"]] == ["ab_alt.qmd"]
    ohne_quelle = publication.build_manifest("klasse-05", _qmd_eintrag(u, quelle=None), {}, {}, {},
                                             "2026-12-04T10:00:00+00:00")
    dokument = next(m for m in ohne_quelle["stunden"][0]["material"] if m["name"] == "dokument.qmd")
    assert dokument["url"] and "quelle" not in dokument


def test_stage_materials_qmd_html_und_quelle_ins_paket(tmp_path):
    einheit = "unterricht/mathematik/klasse-05/arithmetik/multiplikation"
    html_src = tmp_path / "build/neutral" / einheit / "dokument.html"
    html_src.parent.mkdir(parents=True)
    html_src.write_text("<html>neutral</html>", encoding="utf-8")
    qmd_src = tmp_path / einheit / "dokument.qmd"
    qmd_src.parent.mkdir(parents=True, exist_ok=True)
    qmd_src.write_text("# Dokument", encoding="utf-8")
    pdf_src = tmp_path / "build/pdf/ab_alt.pdf"
    pdf_src.parent.mkdir(parents=True, exist_ok=True)
    pdf_src.write_bytes(b"%PDF-alt")
    u = unit(data={"titel": "A", "thema": "T", "fertig": True, "einsatz": [{"datum": "2026-12-01"}]})
    candidates = _qmd_eintrag(u, html=html_src.relative_to(tmp_path).as_posix(),
                              quelle=qmd_src.relative_to(tmp_path).as_posix())
    manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T10:00:00+00:00")

    target = tmp_path / "build/online/klasse-05"
    copied = publication.stage_materials(tmp_path, target, manifest)

    m = next(m for m in manifest["stunden"][0]["material"] if m["name"] == "dokument.qmd")
    ab = next(m for m in manifest["stunden"][0]["material"] if m["name"] == "ab_alt.qmd")
    assert m["url"].startswith("dokumente/") and m["url"].endswith("dokument.html")
    assert m["quelle"].startswith("dokumente/") and m["quelle"].endswith("dokument.qmd")
    assert (target / m["url"]).read_text(encoding="utf-8") == "<html>neutral</html>"
    assert (target / m["quelle"]).read_text(encoding="utf-8") == "# Dokument"
    assert m["sha256"] == publication.file_hash(target / m["url"])
    # PDF-AB läuft unverändert über den material/-Zweig, qmd über dokumente/
    assert ab["pdf"].startswith("material/") and (target / ab["pdf"]).read_bytes() == b"%PDF-alt"
    assert {m["url"], m["quelle"], ab["pdf"]} <= set(copied)
    written = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    eintrag = next(m for m in written["stunden"][0]["material"] if m["name"] == "dokument.qmd")
    assert eintrag["url"] == m["url"] and eintrag["quelle"] == m["quelle"]


def test_arbeitsblatt_liefert_bereinigte_quelle_mit_pdf_ins_paket(tmp_path):
    assert publication.quelle_frei("worksheet", True, "eigen", None)
    assert not publication.quelle_frei("worksheet", True, "eigen", False)
    assert not publication.quelle_frei("worksheet", True, "", None)
    assert not publication.quelle_frei("worksheet", False, "eigen", True)
    assert not publication.quelle_frei("qmd", True, "eigen", None)

    source = tmp_path / "unterricht/ab_plus.qmd"
    source.parent.mkdir(parents=True)
    source.write_text("---\ntitle: Plus\nauthor: Privat\n---\n# Aufgabe\n\n::: {.solution}\nGEHEIM\n:::\n", encoding="utf-8")
    pdf = tmp_path / "build/pdf/ab_plus.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF-plus")
    u = unit(data={"titel": "A", "thema": "T", "fertig": True, "einsatz": [{"datum": "2026-12-01"}]})
    meta = {"ab_plus.qmd": {"titel": "Plus", "online": True, "pdf": "build/pdf/ab_plus.pdf", "quelle": "unterricht/ab_plus.qmd"}}
    candidates = publication.collect_candidates([entry(u, {"ab_plus.qmd": {"kind": "worksheet"}}, meta)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T10:00:00+00:00")
    target = tmp_path / "build/online/klasse-05"
    publication.stage_materials(tmp_path, target, manifest)

    item = manifest["stunden"][0]["material"][0]
    assert "url" not in item and item["quelle"].startswith("lehrkraft/") and item["quelle"].endswith("ab_plus.qmd")
    assert item["renderpaket"].startswith("lehrkraft/")
    text = (target / item["quelle"]).read_text(encoding="utf-8")
    assert "# Aufgabe" in text and "GEHEIM" not in text and "Privat" not in text
    assert {a["role"] for a in item["artifacts"]} == {"pdf", "quelle", "renderpaket"}
    assert item["renderpaket"].endswith(".render.zip")
    assert item["hashes"]["renderpaket"] == publication.file_hash(target / item["renderpaket"])
    with zipfile.ZipFile(target / item["renderpaket"]) as paket:
        paketmanifest = json.loads(paket.read("manifest.json"))
        assert paketmanifest["schema"] == "material-renderer.bundle/1"
        assert b"GEHEIM" not in paket.read(paketmanifest["source"])
    assert item["sha256"] == item["hashes"]["pdf"]


def test_stage_materials_qmd_erhaelt_verzeichnisse_und_prueft_kollisionen(tmp_path):
    from copy import deepcopy

    items = []
    for folder in ("a", "b"):
        html = tmp_path / f"build/neutral/unit/{folder}/deck.html"
        html.parent.mkdir(parents=True, exist_ok=True)
        html.write_text(f"<html>{folder}</html>", encoding="utf-8")
        qmd = tmp_path / f"unit/{folder}/deck.qmd"
        qmd.parent.mkdir(parents=True, exist_ok=True)
        qmd.write_text(f"# {folder}", encoding="utf-8")
        items.append({"name": f"{folder}/deck.qmd", "kind": "qmd", "html_art": "neutral",
                      "url": html.relative_to(tmp_path).as_posix(),
                      "quelle": qmd.relative_to(tmp_path).as_posix()})
    manifest = {"stunden": [{"einheit": "unit", "material": items}]}
    target = tmp_path / "target"
    first = deepcopy(manifest)
    publication.stage_materials(tmp_path, target, first)
    material = first["stunden"][0]["material"]
    assert material[0]["url"] == "dokumente/unit/a/deck.html"
    assert material[1]["url"] == "dokumente/unit/b/deck.html"
    assert (target / material[0]["url"]).read_text() == "<html>a</html>"
    assert (target / material[1]["url"]).read_text() == "<html>b</html>"

    collision = deepcopy(manifest)
    collision["stunden"][0]["material"][1]["name"] = "a/deck.qmd"
    with pytest.raises(ValueError, match="Doppeltes Ziel"):
        publication.stage_materials(tmp_path, target, collision)
    assert (target / material[0]["url"]).is_file()


def test_manifest_changes_erfasst_url_basierte_materialien():
    neu = {"stunden": [{"datum": "2026-12-01", "lerngruppe": "", "einheit": "e", "titel": "A", "due": "d",
                        "material": [{"name": "dokument.qmd", "titel": "D", "kind": "qmd",
                                      "url": "dokumente/e/dokument.html", "quelle": "dokumente/e/dokument.qmd",
                                      "sha256": "x"}]}]}
    changes = publication.manifest_changes({"stunden": []}, neu)
    assert [c["titel"] for c in changes["neu"]] == ["D"]
    # Inhaltswechsel des HTML (gleicher Pfad, neuer Hash) zählt als ersetzt
    neu2 = json.loads(json.dumps(neu))
    neu2["stunden"][0]["material"][0]["sha256"] = "y"
    changes2 = publication.manifest_changes(neu, neu2)
    assert [c["titel"] for c in changes2["ersetzt"]] == ["D"]


def test_manifest_changes_unbekannte_artefakt_hashes_nicht_als_ersatz_melden():
    current = {"stunden": [{"datum": "2026-12-01", "lerngruppe": "", "einheit": "e", "titel": "A", "due": "d",
                        "material": [{"name": "dokument.qmd", "titel": "D", "kind": "qmd",
                                      "url": "dokumente/e/dokument.html", "quelle": "dokumente/e/dokument.qmd",
                                      "sha256": "x", "hashes": {"url": "x", "quelle": "q"}}]}]}
    previous = json.loads(json.dumps(current))
    del previous["stunden"][0]["material"][0]["hashes"]
    changes = publication.manifest_changes(previous, current)
    assert changes["ersetzt"] == []
    assert [c["titel"] for c in changes["dateistand_unbekannt"]] == ["D"]

    changed = json.loads(json.dumps(current))
    changed["stunden"][0]["material"][0]["hashes"]["quelle"] = "neu"
    changes = publication.manifest_changes(current, changed)
    assert [c["titel"] for c in changes["ersetzt"]] == ["D"]


def test_publication_plan_revision_mit_url_materialien(tmp_path):
    from material_ui.plugins.online import PublicationPlan
    html = tmp_path / "build/neutral/dokument.html"
    html.parent.mkdir(parents=True)
    html.write_text("<html>v1</html>", encoding="utf-8")
    qmd = tmp_path / "unterricht/dokument.qmd"
    qmd.parent.mkdir(parents=True)
    qmd.write_text("# Dok", encoding="utf-8")
    (tmp_path / "build/pdf").mkdir(parents=True)
    (tmp_path / "build/pdf/ab.pdf").write_bytes(b"%PDF")
    manifest = {"schema": 1, "generated": "g", "klasse": "klasse-05", "stunden": [
        {"datum": "2026-12-01", "material": [
            {"name": "ab.qmd", "pdf": "build/pdf/ab.pdf"},
            {"name": "dokument.qmd", "kind": "qmd", "pdf": None,
             "url": "build/neutral/dokument.html", "quelle": "unterricht/dokument.qmd"}]}]}
    plan = PublicationPlan("2026-12-04", [], [], manifest, {}, {}, {})
    rev1 = plan.revision(tmp_path)
    html.write_text("<html>v2</html>", encoding="utf-8")
    assert plan.revision(tmp_path) != rev1          # HTML-Wechsel ändert die Revision
    qmd.write_text("# Dok neu", encoding="utf-8")
    assert plan.revision(tmp_path) != rev1          # Quellen-Wechsel ebenfalls

    # Ohne URL-Materialien zählen nur PDFs, Apps, Testdateien und die Regeln der öffentlichen Fassung.
    legacy_manifest = {"schema": 1, "generated": "g", "klasse": "k", "stunden": [
        {"datum": "d", "material": [{"name": "ab.qmd", "pdf": "build/pdf/ab.pdf"}]}]}
    from material_core.publication_assets import asset_rules
    legacy = PublicationPlan("2026-12-04", [], [], legacy_manifest, {}, {}, {})
    source = {k: v for k, v in legacy_manifest.items() if k != "generated"}
    source["pdfs"] = {"build/pdf/ab.pdf": publication.file_hash(tmp_path / "build/pdf/ab.pdf")}
    source["apps"], source["test_yaml"] = {}, {}
    source["public_render"] = {"version": 1, "assets": asset_rules()}
    erwarted = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
    assert legacy.revision(tmp_path) == erwarted


def test_build_route_publiziert_qmd_als_html_mit_quelle(tmp_path, monkeypatch):
    """End-to-end über die App: kind: qmd + online -> Build rendert HTML (public_html) und
    paketiert url + quelle; die Vorschau meldet vorher 'HTML fehlt'."""
    from material_ui.app import create_app
    import material_core.publication_assets as assets

    folder = tmp_path / "unterricht/mathematik/klasse-05/arithmetik/multiplikation"
    folder.mkdir(parents=True)
    source = folder / "dokument.qmd"
    source.write_text(
        "---\ntitle: Dokument\nkind: qmd\nonline: true\nonline_quelle: true\nlizenz: eigen\n---\n# Inhalt\n", encoding="utf-8")
    (folder / "einheit.yaml").write_text(
        "titel: Einheit\nthema: Arithmetik\nkurzbeschreibung: Kurz\nfertig: true\n"
        "einsatz:\n  - datum: '2020-01-06'\n    material: dokument.qmd\n    lerngruppe: 5a\n",
        encoding="utf-8")

    gerenderte = []

    def fake_public_html(root, source):
        root = Path(root)
        dest = root / "build/neutral" / Path(source).relative_to(root).with_suffix(".html")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("<html>neutral</html>", encoding="utf-8")
        gerenderte.append(dest)
        return dest

    monkeypatch.setattr(assets, "public_html", fake_public_html)
    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    try:
        client = app.test_client()
        preview = client.get("/api/plugins/online-material/preview?klasse=05")
        assert preview.status_code == 200
        probleme = {p["grund"] for p in preview.get_json()["pdf_probleme"]}
        assert "HTML fehlt" in probleme

        response = client.post("/api/plugins/online-material/build", json={"klasse": "05"})
        assert response.status_code == 200, response.get_data(as_text=True)
        assert gerenderte, "public_html wurde nicht aufgerufen"

        target = tmp_path / "build/online/klasse-05"
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        eintrag = next(m for m in manifest["stunden"][0]["material"] if m["name"] == "dokument.qmd")
        assert eintrag["kind"] == "qmd"
        assert eintrag["url"].startswith("dokumente/") and eintrag["url"].endswith("dokument.html")
        assert eintrag["quelle"].startswith("dokumente/") and eintrag["quelle"].endswith("dokument.qmd")
        assert (target / eintrag["url"]).read_text(encoding="utf-8") == "<html>neutral</html>"
        assert (target / eintrag["quelle"]).is_file()

        source.write_text(source.read_text(encoding="utf-8").replace("online_quelle: true\n", ""),
                          encoding="utf-8")
        response = client.post("/api/plugins/online-material/build", json={"klasse": "05"})
        assert response.status_code == 200, response.get_data(as_text=True)
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        eintrag = next(m for m in manifest["stunden"][0]["material"] if m["name"] == "dokument.qmd")
        assert "quelle" not in eintrag
        assert not list(target.rglob("*.qmd"))
    finally:
        app.extensions["material_runtime"].close()


def test_build_route_publiziert_praesentation_als_foliensatz_zum_pdf(tmp_path, monkeypatch):
    """End-to-end: Präsentation (stem slide) mit `online_folien: true` bekommt zusätzlich
    zum PDF einen HTML-Foliensatz (url + quelle unter folien/); Vorschau meldet
    'Folien fehlt', der Build rendert über folien_html und baut das PDF nach."""
    from material_ui.app import create_app
    from material_core.builds import BuildService
    from material_core.lernstand import pdf_path
    import material_core.folien_html as folien_modul

    folder = tmp_path / "unterricht/mathematik/klasse-05/arithmetik/multiplikation"
    folder.mkdir(parents=True)
    (folder / "slide.qmd").write_text(
        "---\ntitle: Deck\nonline: true\nlizenz: eigen\nonline_folien: true\nonline_quelle: true\n---\n"
        "## Erste Folie\nText\n", encoding="utf-8")
    (folder / "einheit.yaml").write_text(
        "titel: Einheit\nthema: Arithmetik\nkurzbeschreibung: Kurz\nfertig: true\n"
        "einsatz:\n  - datum: '2020-01-06'\n    material: slide.qmd\n    lerngruppe: 5a\n",
        encoding="utf-8")

    gerenderte_folien = []
    gebaute_pdf = []

    def fake_folien_html(root, source):
        root = Path(root)
        dest = root / "build/folien" / Path(source).relative_to(root).with_suffix(".html")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("<html><section class=\"folie\">Folie</section></html>", encoding="utf-8")
        dest.with_name(folien_modul.VIEWER_FILE).write_text(folien_modul.VIEWER_JS)
        gerenderte_folien.append(dest)
        return dest

    def fake_build_document(self, source, **kwargs):
        ziel = pdf_path(Path(source), tmp_path)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_bytes(b"%PDF-dummy")
        gebaute_pdf.append(ziel)
        return ziel

    monkeypatch.setattr(folien_modul, "folien_html", fake_folien_html)
    monkeypatch.setattr(BuildService, "build_document", fake_build_document)
    monkeypatch.setattr(BuildService, "pdf_is_current", lambda self, source, text=None: True)

    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    try:
        client = app.test_client()
        preview = client.get("/api/plugins/online-material/preview?klasse=05")
        assert preview.status_code == 200
        gruende = {p["grund"] for p in preview.get_json()["pdf_probleme"]}
        assert any("Folien fehlt" in g for g in gruende), gruende

        response = client.post("/api/plugins/online-material/build", json={"klasse": "05"})
        assert response.status_code == 200, response.get_data(as_text=True)
        assert gerenderte_folien and gebaute_pdf

        target = tmp_path / "build/online/klasse-05"
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        eintrag = next(m for m in manifest["stunden"][0]["material"] if m["name"] == "slide.qmd")
        assert eintrag["kind"] == "presentation"
        # PDF bleibt (material/), Foliensatz und Quelle liegen unter folien/
        assert eintrag["pdf"].startswith("material/") and (target / eintrag["pdf"]).is_file()
        assert eintrag["url"].startswith("folien/") and eintrag["url"].endswith("slide.html")
        assert eintrag["quelle"].startswith("folien/") and eintrag["quelle"].endswith("slide.qmd")
        assert (target / eintrag["url"]).is_file() and (target / eintrag["quelle"]).is_file()
    finally:
        app.extensions["material_runtime"].close()


@pytest.mark.parametrize("loesung", ["", "\n[Rot GEHEIM]\n\n[Lösung: 1]\n\nGEHEIM\n\n[/Lösung]\n"])
def test_build_route_publiziert_excalideck_als_present_bundle(tmp_path, monkeypatch, loesung):
    """End-to-end: Folien-QMD mit `online_folien: excalideck` -> Present-Bundle + Deck-Artefakt
    als Ordner unter folien/, Manifest-url mit ?deck=-Parameter; Vorschau meldet 'Deck fehlt'."""
    from material_ui.app import create_app
    from material_core.builds import BuildService
    from material_core.lernstand import pdf_path
    import material_ui.deck_routes as deck_routes

    folder = tmp_path / "unterricht/mathematik/klasse-05/arithmetik/multiplikation"
    folder.mkdir(parents=True)
    (folder / "slide.qmd").write_text(
        "---\ntitle: Deck\nonline: true\nlizenz: eigen\nonline_folien: excalideck\n---\n"
        "## Erste Folie\nText\n" + loesung, encoding="utf-8")
    (folder / "einheit.yaml").write_text(
        "titel: Einheit\nthema: Arithmetik\nkurzbeschreibung: Kurz\nfertig: true\n"
        "einsatz:\n  - datum: '2020-01-06'\n    material: slide.qmd\n    lerngruppe: 5a\n",
        encoding="utf-8")

    dist = tmp_path / "present-dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>present</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("// app", encoding="utf-8")

    def fake_build_document(self, source, **kwargs):
        ziel = pdf_path(Path(source), tmp_path)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_bytes(b"%PDF-dummy")
        return ziel

    monkeypatch.setattr(BuildService, "build_document", fake_build_document)
    monkeypatch.setattr(BuildService, "pdf_is_current", lambda self, source, text=None: True)
    monkeypatch.setattr(deck_routes, "PRESENT_DIST", dist)
    from material_ui.plugins.online import delivery
    monkeypatch.setattr(delivery, "accepts_teacher_decks", lambda klasse: True)

    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    try:
        client = app.test_client()
        preview = client.get("/api/plugins/online-material/preview?klasse=05")
        assert preview.status_code == 200
        gruende = {p["grund"] for p in preview.get_json()["pdf_probleme"]}
        assert any("Deck fehlt" in g for g in gruende), gruende

        response = client.post("/api/plugins/online-material/build", json={"klasse": "05"})
        assert response.status_code == 200, response.get_data(as_text=True)

        target = tmp_path / "build/online/klasse-05"
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        eintrag = next(m for m in manifest["stunden"][0]["material"] if m["name"] == "slide.qmd")
        assert eintrag["kind"] == "presentation"
        assert eintrag["url"].startswith("viewer/excalideck/index.html?deck=../../folien/")
        assert (target / "viewer/excalideck/assets/app.js").is_file()
        assert (target / eintrag["deck"]).is_file()
        assert "quelle" not in eintrag and not list(target.rglob("*.qmd"))
        # Schülerdeck aus bereinigter Quelle; eine Druckfassung mit Lösungen bleibt zurück.
        assert "GEHEIM" not in (target / eintrag["deck"]).read_text(encoding="utf-8")
        if loesung:
            assert "pdf" not in eintrag and not list((target / "material").rglob("*.pdf"))
            # Zusätzlich ein Deck mit Aufdeckschritten, ausschließlich für Lehrkräfte.
            lehrkraft = manifest["stunden"][0]["material"][1]
            assert lehrkraft["visibility"] == "teacher" and lehrkraft["titel"].endswith("(mit Lösungen)")
            assert lehrkraft["deck"] != eintrag["deck"] and "quelle" not in lehrkraft
            deck = (target / lehrkraft["deck"]).read_text(encoding="utf-8")
            assert "GEHEIM" in deck and "solutionStep" in deck
        else:
            assert eintrag["pdf"].startswith("material/") and (target / eintrag["pdf"]).is_file()
            assert len(manifest["stunden"][0]["material"]) == 1
        # Ein zweiter Lauf baut nichts neu.
        erneut = client.get("/api/plugins/online-material/preview?klasse=05").get_json()
        assert not erneut["pdf_probleme"], erneut["pdf_probleme"]
    finally:
        app.extensions["material_runtime"].close()


def test_paketlinks_folgen_ausgelieferten_dateien(tmp_path):
    folder = tmp_path / "build/neutral/u"
    folder.mkdir(parents=True)
    (folder / "text.html").write_text('<a href="../../../u/Mein%20Blatt.pdf#page=2">PDF</a>\n'
        '<a href="../../../u/privat.qmd">Privat</a><a href="#intern">Intern</a>'
        '<a href="https://example.org">Web</a>')
    (tmp_path / "Mein Blatt.pdf").write_bytes(b"pdf")
    item = dict(kind="qmd", name="text.qmd", url="build/neutral/u/text.html")
    manifest = {"stunden": [{"einheit": "u", "material": [
        item, dict(name="ab.qmd", kind="worksheet", pdf="Mein Blatt.pdf")]}]}
    warnings = set()
    target = tmp_path / "target"
    publication.stage_materials(tmp_path, target, manifest, warnings=warnings)
    html = (target / item["url"]).read_text()
    assert '../../material/u/Mein%20Blatt.pdf#page=2' in html
    assert "privat.qmd" not in html and len(warnings) == 1
    assert 'href="#intern"' in html and 'href="https://example.org"' in html
    assert item["artifacts"][0]["sha256"] == publication.file_hash(target / item["url"])


@pytest.mark.parametrize("fmt,body", [("html", "Text"), ("pdf", "::: {.notes}\nVertraulich\n:::\n")])
def test_folien_ohne_druckfassung(tmp_path, fmt, body):
    from material_ui.app import create_app
    folder = tmp_path / "unterricht/mathematik/klasse-05/arithmetik/multiplikation"
    folder.mkdir(parents=True)
    (folder / "slide.qmd").write_text(
        f"---\ntitle: Titel\nformat: {fmt}\nonline: true\nlizenz: eigen\nonline_folien: html\n"
        f"online_quelle: true\n---\n\n## Start\n\n{body}\n\nEnde\n")
    (folder / "einheit.yaml").write_text(
        "titel: Einheit\nthema: Arithmetik\nkurzbeschreibung: Kurz\nfertig: true\n"
        "einsatz:\n  - datum: '2020-01-06'\n    material: slide.qmd\n    lerngruppe: 5a\n")
    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    try:
        response = app.test_client().post("/api/plugins/online-material/build", json={"klasse": "05"})
        assert response.status_code == 200, response.get_data(as_text=True)
        target = tmp_path / "build/online/klasse-05"
        item = response.json["manifest"]["stunden"][0]["material"][0]
        assert not item.get("pdf") and not list(target.rglob("*.pdf"))
        assert {a["role"] for a in item["artifacts"]} == {"url", "quelle", "script"}
        for field in ("url", "quelle"):
            text = (target / item[field]).read_text()
            assert "Ende" in text and "Vertraulich" not in text
    finally:
        app.extensions["material_runtime"].close()


def test_pdf_pfad_behaelt_das_schema_der_veroeffentlichten_klassen(tmp_path):
    """Classroom bildet Material-IDs aus dem PDF-Pfad: Ein anderes Schema verwaist Freigaben und Lernstände."""
    einheit = "unterricht/mathematik/klasse-05/brueche"
    (tmp_path / einheit).mkdir(parents=True)
    (tmp_path / einheit / "ab.pdf").write_bytes(b"%PDF")
    item = dict(kind="worksheet", name="ab.qmd", pdf=f"{einheit}/ab.pdf")
    publication.stage_materials(tmp_path, tmp_path / "ziel", {"stunden": [{"einheit": einheit, "material": [item]}]})
    assert item["pdf"] == "material/unterricht__mathematik__klasse-05__brueche/ab.pdf"
