from __future__ import annotations

import re
import shutil
import subprocess

import pymupdf
import pytest

from conftest import make_scan_pdf, needs_tools

from wissensbasis import pipeline, textebene
from wissensbasis.config import Fach
from wissensbasis.extract import cache_path, load_pages
from wissensbasis.notes import read_note
from wissensbasis.scan import file_hash, load_manifest

FACH = Fach("testfach")


def doc_of(name: str) -> dict:
    return next(doc for doc in load_manifest(FACH)["dokumente"] if doc["pfad"].endswith(name))


def write_card(doc_id: str, sha: str):
    card = FACH.karten / doc_id / "01-karte.md"
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text(f"---\ntitel: Karte\nquelle: {doc_id}\nquelle_hash: {sha}\nseite: 1\n---\n\nText\n", encoding="utf-8")
    return card


def _poppler_bbox(path, wort: str):
    out = subprocess.run(["pdftotext", "-bbox", str(path), "-"], capture_output=True, text=True, check=True).stdout
    treffer = re.search(rf'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">{wort}', out)
    return tuple(float(wert) for wert in treffer.groups()) if treffer else None


@needs_tools
@pytest.mark.parametrize("drehung", [0, 90, 180, 270])
def test_textebene_liegt_auch_auf_gedrehten_seiten_deckungsgleich(tmp_path, drehung):
    """Gescannte Seiten mit /Rotate: die unsichtbare Schicht muss in Anzeige-Koordinaten über dem Wort liegen."""
    with pymupdf.open() as vorlage:
        seite = vorlage.new_page(width=400, height=600)
        seite.insert_text((50, 100), "Quadratwurzel Hypotenuse", fontsize=20)
        pixmap = seite.get_pixmap(dpi=200)
    bild = pymupdf.open()
    bild.new_page(width=400, height=600).insert_image(pymupdf.Rect(0, 0, 400, 600), pixmap=pixmap)
    scan = pymupdf.open()
    breite, hoehe = (400, 600) if drehung in (0, 180) else (600, 400)
    seite = scan.new_page(width=breite, height=hoehe)
    seite.show_pdf_page(seite.rect, bild, 0, rotate=drehung)
    seite.set_rotation(drehung)
    quelle = tmp_path / "scan.pdf"
    scan.save(quelle)

    textpdf = textebene._textseite(quelle, 1, "deu", tmp_path)
    erwartet = _poppler_bbox(textpdf, "Hypotenuse")
    assert erwartet is not None and erwartet[2] - erwartet[0] > erwartet[3] - erwartet[1], "Anzeige ist aufrecht"
    with pymupdf.open(quelle) as pdf, pymupdf.open(textpdf) as text:
        textebene.ueberlagern(pdf[0], text)
        pdf.save(tmp_path / "mit-text.pdf")

    gefunden = _poppler_bbox(tmp_path / "mit-text.pdf", "Hypotenuse")
    assert gefunden is not None
    assert all(abs(a - b) < 3 for a, b in zip(gefunden, erwartet))
    with pymupdf.open(tmp_path / "mit-text.pdf") as pdf:
        assert pdf[0].rotation == drehung


@needs_tools
def test_ocr_komprimieren_textebene_in_dieser_reihenfolge(project):
    path = project / "quellen-testfach" / "buecher" / "scan.pdf"
    make_scan_pdf(path)
    pipeline.update("testfach")
    card = write_card(doc_of("scan.pdf")["id"], doc_of("scan.pdf")["sha256"])

    pipeline.text_layer("testfach")
    assert not doc_of("scan.pdf").get("textebene"), "ohne OCR passiert nichts"
    pipeline.ocr("testfach")
    pipeline.text_layer("testfach")
    assert not doc_of("scan.pdf").get("textebene"), "erst nach der Komprimierung"

    pipeline.update("testfach", compress=True, text_layer=True)

    doc = doc_of("scan.pdf")
    info = doc["textebene"]
    assert info["status"] == "eingebettet" and info["seiten"] == 3 and info["fehlseiten"] == []
    assert info["vorher_sha256"] != doc["sha256"] == file_hash(path)
    assert info["kennzahlen"]["sicht_korrelation"] >= 0.999
    with pymupdf.open(path) as pdf:
        assert "Grundvorstellungen" in pdf[0].get_text()
        assert pdf[0].search_for("Rechteckmodell") or pdf[1].search_for("Rechteckmodell")
    assert read_note(card)[0]["quelle_hash"] == doc["sha256"]
    assert cache_path(doc["sha256"]).exists() and not cache_path(info["vorher_sha256"]).exists()
    assert all(page.get("ocr") for page in load_pages(doc["sha256"])), "der Zwischenspeicher bleibt die OCR-Fassung"
    assert not list(path.parent.glob(".textebene-*"))

    # ein weiterer Lauf ändert nichts mehr, der Scan erkennt die Datei wieder
    pipeline.update("testfach", compress=True, text_layer=True)
    assert file_hash(path) == doc["sha256"] and doc_of("scan.pdf")["id"] == doc["id"]


@needs_tools
def test_trockenlauf_und_qualitaetspruefung_lassen_original_stehen(project, monkeypatch):
    path = project / "quellen-testfach" / "buecher" / "scan.pdf"
    make_scan_pdf(path)
    pipeline.update("testfach", ocr_all=True, compress=True)
    vorher = file_hash(path)

    pipeline.text_layer("testfach", dry_run=True)
    assert file_hash(path) == vorher and not doc_of("scan.pdf").get("textebene")

    monkeypatch.setattr(textebene, "MIN_SICHT_KORRELATION", 1.01)
    pipeline.text_layer("testfach")
    info = doc_of("scan.pdf")["textebene"]
    assert info["status"] == "qualitaet_nicht_bestanden" and info["gruende"]
    assert file_hash(path) == vorher


@needs_tools
def test_unterbrochener_tausch_wird_abgeschlossen(project, monkeypatch):
    path = project / "quellen-testfach" / "buecher" / "scan.pdf"
    make_scan_pdf(path)
    pipeline.update("testfach", ocr_all=True, compress=True)

    def abbruch(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(textebene, "_finalize", abbruch)
    with pytest.raises(KeyboardInterrupt):
        pipeline.text_layer("testfach")
    assert doc_of("scan.pdf")["textebene"]["status"] == "ausstehend"
    monkeypatch.undo()

    pipeline.update("testfach")
    doc = doc_of("scan.pdf")
    assert doc["textebene"]["status"] == "eingebettet" and doc["sha256"] == file_hash(path)
    assert cache_path(doc["sha256"]).exists()
