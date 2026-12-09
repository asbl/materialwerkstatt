"""Tests für das Plugin online-material: reine Publish-Logik (publication.py) + online-Block in einheit.yaml."""
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from ruamel.yaml import YAML

from material_ui.config import AppConfig
from material_ui.errors import InvalidInput
from material_ui.units import UnitService
from material_ui.plugins.online import publication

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
                     "/api/plugins/online-material/publish"):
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
    u = unit(data={"titel": "A", "thema": "T", "fertig": True,
                   "einsatz": [{"datum": "2026-12-01", "material": "ab_bereinigt.qmd"}]})
    materials = {"ab_bereinigt.qmd": {"kind": "worksheet"}}
    meta = {"ab_bereinigt.qmd": {"titel": "AB", "online": True, "pdf": src.relative_to(tmp_path).as_posix()}}
    candidates = publication.collect_candidates([entry(u, materials, meta)], TODAY)
    manifest = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T10:00:00+00:00")

    target = tmp_path / "build/online/klasse-05"
    copied = publication.stage_materials(tmp_path, target, manifest)

    # Manifest verweist auf die ausgelieferte Datei, nicht auf die Build-Quelle.
    assert manifest["stunden"][0]["material"][0]["pdf"] == copied[0]
    assert copied[0].startswith("material/") and copied[0].endswith("ab_bereinigt_online.pdf")
    assert (target / copied[0]).read_bytes() == b"%PDF-test"
    written = __import__("json").loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert written["stunden"][0]["material"][0]["pdf"] == copied[0]
    # erneutes Staging (mit frischem Manifest, wie die Build-Route es baut) ersetzt das Ziel sauber
    manifest2 = publication.build_manifest("klasse-05", candidates, {}, {}, {}, "2026-12-04T11:00:00+00:00")
    assert publication.stage_materials(tmp_path, target, manifest2) == copied
    assert (target / "manifest.json").is_file()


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


def test_online_datei_ok_nur_relativer_pdf():
    assert publication.online_datei_ok("build/pdf/foo/ab_bereinigt.pdf")
    assert not publication.online_datei_ok("/etc/passwd.pdf")
    assert not publication.online_datei_ok("../ab.pdf")
    assert not publication.online_datei_ok("bild.png")
    assert not publication.online_datei_ok("")
    assert not publication.online_datei_ok(None)


def test_ausliefer_pdf_und_sperre():
    frei = {"online": True, "lizenz": "cc0", "pdf": "build/pdf/ab.pdf", "online_datei": None}
    assert publication.ausliefer_pdf(frei) == "build/pdf/ab.pdf"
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


def test_loesung_und_uebung_am_arbeitsblatt():
    s = {"id": "selbstdiagnose-c8-punktefeld-zerlegen-1", "titel": "Zerlegen", "datei": "c8_punktefeld.html", "pflicht": True}
    manifest = _stunde({"selbstdiagnose.qmd": {
        "titel": "Das kann ich", "online": True, "pdf": "build/pdf/sd.pdf",
        "loesung": {"name": "selbstdiagnose_loesungen.qmd", "pdf": "build/pdf/sd-l.pdf", "lizenz": "eigen"},
        "uebungen": [s, dict(s)]}})
    stunde = manifest["stunden"][0]
    assert [(m["name"], m["titel"], m["pdf"]) for m in stunde["material"]] == [
        ("selbstdiagnose.qmd", "Das kann ich", "build/pdf/sd.pdf"),
        ("selbstdiagnose_loesungen.qmd", "Lösungen: Das kann ich", "build/pdf/sd-l.pdf")]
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


def test_apps_bereit_erkennt_die_csp_der_app_regel():
    alt = "HTTP/1.1 404 Not Found\r\nContent-Security-Policy: default-src 'self'; frame-ancestors 'self'\r\n"
    neu = ("HTTP/1.1 404 Not Found\r\nContent-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; "
           "style-src 'unsafe-inline'\r\n")
    assert publication.apps_bereit(alt) is False
    assert publication.apps_bereit(neu) is True
    assert publication.apps_bereit("") is False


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


def test_sortierung_vertraegt_hochgestellte_zahlen_und_sterne_im_titel():
    titel = ["Nr. 6 ★★ Quadratzahlen bis 30²", "Nr. 6 ★ Quadratzahlen bis 12²", "Nr. 10 ★ Rest", "Nr. 7 ★ Potenz⁴"]
    sets = [{"id": f"s{i}", "titel": t, "datei": "a.html"} for i, t in enumerate(titel)]
    manifest = _stunde({"ab.qmd": {"titel": "AB", "online": True, "pdf": "build/pdf/ab.pdf", "uebungen": sets}})
    assert [u["titel"] for u in manifest["stunden"][0]["uebungen"]] == [
        "Nr. 6 ★ Quadratzahlen bis 12²", "Nr. 6 ★★ Quadratzahlen bis 30²", "Nr. 7 ★ Potenz⁴", "Nr. 10 ★ Rest"]
