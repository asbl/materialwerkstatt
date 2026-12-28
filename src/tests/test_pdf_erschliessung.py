from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from material_core import pdf_erschliessung as modul  # noqa: E402


QMD_MIT_IMPORT = """---
title: 01 Erste Übungen
lang: de
format:
  pdf:
    output-file: 01-erste-ubungen-entwurf.pdf
material:
  import:
    kind: onlyoffice
    mode: positioned-draft
    source: _eingang/onlyoffice/klasse-10/trigonometrie/01 Erste Übungen.docx
    source-pages: 5
tags:
- mathematik
---

Körper.
"""


def _pdf(root: Path, pfad: str, inhalt: bytes = b"%PDF-1.4 test") -> Path:
    datei = root / pfad
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_bytes(inhalt)
    return datei


def test_erschliessen_verschiebt_und_verzeichnet(tmp_path):
    quelle = _pdf(tmp_path, "_eingang/onlyoffice/arbeitsblatt.pdf")
    ergebnis = modul.erschliessen(quelle, "arbeitsblatt/mathematik/klasse-10/trigonometrie", root=tmp_path)
    assert ergebnis.status == modul.STATUS_ERSCHLOSSEN
    ziel = tmp_path / "wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie/arbeitsblatt.pdf"
    assert ziel.is_file()
    assert not quelle.exists()
    daten = modul.manifest_laden(tmp_path)
    assert ergebnis.pruefsumme in daten["eintraege"]
    assert daten["eintraege"][ergebnis.pruefsumme]["pfad"] == "arbeitsblatt/mathematik/klasse-10/trigonometrie/arbeitsblatt.pdf"


def test_dublikat_wird_nur_einmal_gespeichert(tmp_path):
    erste = _pdf(tmp_path, "_eingang/a/erste-version.pdf", inhalt=b"%PDF-1.4 inhalt")
    zweite = _pdf(tmp_path, "_eingang/b/umbenannt.pdf", inhalt=b"%PDF-1.4 inhalt")
    modul.erschliessen(erste, "arbeitsblatt/mathematik/klasse-10/trigonometrie", root=tmp_path)
    ergebnis = modul.erschliessen(zweite, "arbeitsblatt/mathematik/klasse-10/trigonometrie", root=tmp_path)
    assert ergebnis.status == modul.STATUS_DUPLIKAT
    assert ergebnis.ziel is None
    assert ergebnis.duplikat_von == tmp_path / "wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie/erste-version.pdf"
    # Dublette bleibt am Ort und wird nicht ein zweites Mal gespeichert.
    assert zweite.is_file()
    assert len(list((tmp_path / "wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie").glob("*.pdf"))) == 1
    assert len(modul.manifest_laden(tmp_path)["eintraege"]) == 1


def test_original_suffix_wird_entfernt(tmp_path):
    quelle = _pdf(tmp_path, "_eingang/01-erste-ubungen-original.pdf")
    ergebnis = modul.erschliessen(quelle, "arbeitsblatt/mathematik/klasse-10/trigonometrie", root=tmp_path)
    assert ergebnis.ziel is not None
    assert ergebnis.ziel.name == "01-erste-ubungen.pdf"


def test_gleicher_name_anderer_inhalt_wird_abgelehnt(tmp_path):
    erste = _pdf(tmp_path, "_eingang/erste.pdf", inhalt=b"%PDF-1.4 a")
    zweite = _pdf(tmp_path, "_eingang/zweite.pdf", inhalt=b"%PDF-1.4 b")
    modul.erschliessen(erste, "arbeitsblatt/x", root=tmp_path)
    zweite.replace(tmp_path / "_eingang/erste.pdf")
    try:
        modul.erschliessen(tmp_path / "_eingang/erste.pdf", "arbeitsblatt/x", root=tmp_path)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Kollision erwartet")


def test_erschliessen_akzeptiert_bilder(tmp_path):
    quelle = _pdf(tmp_path, "_eingang/aufgabe.png", inhalt=b"\x89PNG\r\n\x1a\ntest")
    ergebnis = modul.erschliessen(quelle, "aufgaben/mathematik/klasse-06/bruchrechnung", root=tmp_path)
    assert ergebnis.status == modul.STATUS_ERSCHLOSSEN
    ziel = tmp_path / "wissen/aufgaben/mathematik/klasse-06/bruchrechnung/aufgabe.png"
    assert ziel.is_file()


def test_erschliessen_lehnt_andere_dateitypen_ab(tmp_path):
    quelle = _pdf(tmp_path, "_eingang/notiz.txt", inhalt=b"kein pdf oder bild")
    try:
        modul.erschliessen(quelle, "arbeitsblatt/x", root=tmp_path)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("FileNotFoundError erwartet")


def test_trocken_laesst_alles_am_ort(tmp_path):
    quelle = _pdf(tmp_path, "_eingang/arbeitsblatt.pdf")
    ergebnis = modul.erschliessen(quelle, "arbeitsblatt/mathematik/klasse-10/trigonometrie", root=tmp_path, trocken=True)
    assert ergebnis.status == modul.STATUS_TROCKEN
    assert quelle.is_file()
    assert not (tmp_path / "wissen").exists()


def test_unzulaessiges_ziel_wird_abgelehnt(tmp_path):
    quelle = _pdf(tmp_path, "_eingang/arbeitsblatt.pdf")
    for ziel in ("", "..", "arbeitsblatt/../quellen", ".versteckt"):
        try:
            modul.erschliessen(quelle, ziel, root=tmp_path)
        except ValueError:
            continue
        raise AssertionError(f"ValueError erwartet fuer {ziel!r}")


def test_verlinse_import_pdf_ersetzt_docx_referenz(tmp_path):
    qmd = tmp_path / "01-erste-ubungen-entwurf.qmd"
    qmd.write_text(QMD_MIT_IMPORT, encoding="utf-8")
    modul.verlinse_import_pdf(qmd, "wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie/01-erste-ubungen.pdf")
    text = qmd.read_text(encoding="utf-8")
    assert "source: _eingang/onlyoffice" not in text
    assert "    source-pdf: wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie/01-erste-ubungen.pdf\n" in text
    # Header bleibt sonst unangetastet: Titel, tags und Koerper stehen noch.
    assert "title: 01 Erste Übungen" in text
    assert "- mathematik" in text
    assert text.endswith("\nKörper.\n")


def test_verlinse_ersetzt_auch_includepdf_pfad(tmp_path):
    qmd = tmp_path / "unterricht" / "klasse-10" / "arbeitsblaetter" / "01-erste-ubungen.qmd"
    qmd.parent.mkdir(parents=True)
    qmd.write_text(
        "---\n"
        "title: 01 Erste Übungen\n"
        "material:\n"
        "  import:\n"
        "    kind: onlyoffice\n"
        "    mode: pdfpages\n"
        "    source: _eingang/onlyoffice/klasse-10/trigonometrie/01 Erste Übungen.docx\n"
        "    source-pages: 5\n"
        "---\n\n"
        "\\includepdf[pages=-,fitpaper=true]{../../../../_eingang/onlyoffice/klasse-10/trigonometrie/01-erste-ubungen-original.pdf}\n",
        encoding="utf-8",
    )
    modul.verlinse_import_pdf(
        qmd,
        "wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie/01-erste-ubungen.pdf",
        root=tmp_path,
    )
    text = qmd.read_text(encoding="utf-8")
    assert "source-pdf: wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie/01-erste-ubungen.pdf" in text
    assert "\\includepdf[pages=-,fitpaper=true]{../../../wissen/arbeitsblatt/mathematik/klasse-10/trigonometrie/01-erste-ubungen.pdf}" in text


def test_verlinse_ersetzt_jeden_includepdf_verweis(tmp_path):
    """Mehrteilige Arbeitsblätter haben mehrere include-Verweise; alle müssen dem PDF folgen."""
    qmd = tmp_path / "unterricht" / "klasse-10" / "01-erste-ubungen.qmd"
    qmd.parent.mkdir(parents=True)
    qmd.write_text(
        "---\n"
        "title: 01 Erste Übungen\n"
        "material:\n"
        "  import:\n"
        "    kind: onlyoffice\n"
        "    mode: pdfpages\n"
        "    source: _eingang/onlyoffice/01 Erste Übungen.docx\n"
        "    source-pages: 5\n"
        "---\n\n"
        "\\includepdf[pages=1-2,noautoscale=true]{../../../_eingang/onlyoffice/01-original.pdf}\n"
        "\\includepdf[pages=5,noautoscale=true]{../../../_eingang/onlyoffice/01-original.pdf}\n",
        encoding="utf-8",
    )
    modul.verlinse_import_pdf(qmd, "wissen/arbeitsblatt/mathematik/klasse-10/01.pdf", root=tmp_path)
    text = qmd.read_text(encoding="utf-8")
    assert "_eingang/onlyoffice/01-original.pdf" not in text
    assert text.count(r"\includepdf") == 2
    assert text.count("wissen/arbeitsblatt/mathematik/klasse-10/01.pdf") == 3  # Header einmal, Körper zweimal


def test_verlinse_ohne_docx_quelle_wird_abgelehnt(tmp_path):
    qmd = tmp_path / "ohne-import.qmd"
    qmd.write_text("---\ntitle: Ohne\n---\n\nKörper.\n", encoding="utf-8")
    try:
        modul.verlinse_import_pdf(qmd, "wissen/x/y.pdf")
    except ValueError:
        pass
    else:
        raise AssertionError("ValueError erwartet")
    assert qmd.read_text(encoding="utf-8") == "---\ntitle: Ohne\n---\n\nKörper.\n"


def test_dokument_uebersetzt_eintrag_der_erschliessung():
    eintrag = {"pfad": "arbeitsblatt/mathematik/klasse-06/winkel/01 Winkel.pdf", "erschlossen": "2026-12-05"}
    dokument = modul._dokument("a" * 64, eintrag)
    assert dokument["pfad"] == "wissen/arbeitsblatt/mathematik/klasse-06/winkel/01 Winkel.pdf"
    assert dokument["format"] == "pdf"
    assert dokument["sha256"] == "a" * 64
    assert dokument["text"] == {} and dokument["komprimierung"] == {}


def test_dokument_erkennt_bilder():
    assert modul._dokument("b" * 64, {"pfad": "arbeitsblatt/x/scan.png"})["format"] == "image"


def test_kompression_zieht_eintrag_auf_neue_pruefsumme():
    eintrag = {"pfad": "arbeitsblatt/x/scan.pdf", "erschlossen": "2026-12-05"}
    daten = {"version": 1, "eintraege": {"alt": eintrag}}
    info = {"status": "komprimiert", "vorher_bytes": 10, "nachher_bytes": 4}
    modul._kompression_uebernehmen(daten, "alt", "neu", eintrag, info)
    assert "alt" not in daten["eintraege"]
    assert daten["eintraege"]["neu"]["pfad"] == "arbeitsblatt/x/scan.pdf"
    assert daten["eintraege"]["neu"]["komprimierung"] == info
    assert daten["eintraege"]["neu"]["erschlossen"] == "2026-12-05"


def test_abgebrochene_kompression_wird_nachgezogen(tmp_path):
    datei = _pdf(tmp_path, "wissen/arbeitsblatt/x/scan.pdf", b"%PDF-1.4 klein")
    neu = modul.pruefsumme(datei)
    eintrag = {"pfad": "arbeitsblatt/x/scan.pdf", "erschlossen": "2026-12-05",
               "komprimierung": {"status": "ausstehend", "neu_sha256": neu, "vorher_bytes": 99}}
    daten = {"version": 1, "eintraege": {"alt": eintrag}}

    assert modul._ausstehende_kompression(daten, tmp_path) == 1
    assert list(daten["eintraege"]) == [neu]
    assert daten["eintraege"][neu]["komprimierung"] == {"status": "komprimiert", "vorher_bytes": 99}


def test_abgebrochene_kompression_ohne_ersatz_wird_verworfen(tmp_path):
    datei = _pdf(tmp_path, "wissen/arbeitsblatt/x/scan.pdf", b"%PDF-1.4 alt")
    alt = modul.pruefsumme(datei)
    eintrag = {"pfad": "arbeitsblatt/x/scan.pdf", "erschlossen": "2026-12-05",
               "komprimierung": {"status": "ausstehend", "neu_sha256": "0" * 64}}
    daten = {"version": 1, "eintraege": {alt: eintrag}}

    assert modul._ausstehende_kompression(daten, tmp_path) == 0
    assert list(daten["eintraege"]) == [alt]
    assert "komprimierung" not in daten["eintraege"][alt]


def test_ocr_erschlossene_holt_offene_restseiten_nach(tmp_path, monkeypatch):
    """Auch bei Status ok bleiben liegengebliebene Seiten (Abbruch, Fehlerseite) offen."""
    from wissensbasis import extract

    datei = _pdf(tmp_path, "wissen/arbeitsblatt/test/seite.pdf")
    summe = modul.pruefsumme(datei)
    daten = {"version": 1, "eintraege": {summe: {
        "pfad": "arbeitsblatt/test/seite.pdf", "erschlossen": "2026-12-26T00:00:00+00:00",
        "text": {"status": "ok", "einheit": "seite", "einheiten": 2, "zeichen": 100},
    }}}
    modul.manifest_speichern(tmp_path, daten)
    seiten = [{"p": 1, "t": "x" * 100}, {"p": 2, "t": "", "ocr": True, "fehler": True}]
    monkeypatch.setattr(extract, "load_pages", lambda sha: seiten)
    monkeypatch.setattr(extract, "text_status", lambda fmt, pages, einheit: {
        "status": "ok", "einheit": "seite", "einheiten": 2, "zeichen": 100, "ocr_seiten": 1})
    aufrufe = []

    def fake_ocr_document(dokument, **kwargs):
        aufrufe.append(dokument["pfad"])
        dokument["text"] = {"status": "ok", "einheit": "seite", "einheiten": 2, "zeichen": 100, "ocr_seiten": 2}
        return 1

    monkeypatch.setattr(extract, "ocr_document", fake_ocr_document)
    zaehler = modul.ocr_erschlossene(root=tmp_path, log=lambda *args: None)
    assert aufrufe == ["wissen/arbeitsblatt/test/seite.pdf"]
    assert zaehler["erkannt"] == 1
    assert modul.manifest_laden(tmp_path)["eintraege"][summe]["text"]["ocr_seiten"] == 2
