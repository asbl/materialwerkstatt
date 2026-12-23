"""Druckempfehlung: Material → Bindung, PDF-Viewer-Preference und API."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pymupdf
import pytest

from material_core.print_empfehlung import (
    CUPS_SIDES, EINSEITIG, KURZE_SEITE, LANGE_SEITE, PDF_DUPLEX,
    apply_empfehlung, empfehlung, set_pdf_duplex,
)
from material_ui.app import create_app
from material_ui.config import AppConfig
from material_ui.print_routes import _print_groups


def make_pdf(path: Path, *, size=(595, 842), pages=2) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as document:
        for _ in range(pages):
            document.new_page(width=size[0], height=size[1])
        document.save(path)
    return path


def make_source(path: Path, frontmatter: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n\n# Material\n", encoding="utf-8")
    return path


@pytest.fixture()
def material(tmp_path):
    source = make_source(tmp_path / "unterricht" / "ab.qmd", "kind: Arbeitsblatt\n")
    return source, make_pdf(tmp_path / "build" / "pdf" / "unterricht" / "ab.pdf")


def test_hochformat_empfiehlt_lange_seite(material):
    source, pdf = material
    result = empfehlung(pdf, source_path=source)
    assert result["modus"] == LANGE_SEITE
    assert result["label"] == "An der langen Seite"
    assert result["pdfDuplex"] == "/DuplexFlipLongEdge"
    assert result["cupsSides"] == "two-sided-long-edge"


def test_querformat_empfiehlt_kurze_seite(tmp_path):
    source = make_source(tmp_path / "ab.qmd", "kind: Arbeitsblatt\n")
    pdf = make_pdf(tmp_path / "ab.pdf", size=(842, 595))
    assert empfehlung(pdf, source_path=source)["modus"] == KURZE_SEITE


def test_einseitig_bei_einer_seite_und_folien(tmp_path):
    source = make_source(tmp_path / "ab.qmd", "kind: Arbeitsblatt\n")
    assert empfehlung(make_pdf(tmp_path / "einz.pdf", pages=1), source_path=source)["modus"] == EINSEITIG
    folien = make_source(tmp_path / "folien.qmd", "kind: Folien\n")
    assert empfehlung(make_pdf(tmp_path / "mehr.pdf"), source_path=folien)["modus"] == EINSEITIG


def test_gemischte_seitenformate_sind_einseitig(tmp_path):
    source = make_source(tmp_path / "ab.qmd", "kind: Arbeitsblatt\n")
    pdf = tmp_path / "gemischt.pdf"
    with pymupdf.open() as document:
        document.new_page(width=595, height=842)
        document.new_page(width=842, height=595)
        document.save(pdf)
    result = empfehlung(pdf, source_path=source)
    assert result["modus"] == EINSEITIG and result["ausrichtung"] == "gemischt"


@pytest.mark.parametrize("vorgabe,modus", [
    ("print: kurz\n", KURZE_SEITE),
    ("duplex: einseitig\n", EINSEITIG),
    ("print: one-sided\n", EINSEITIG),
])
def test_frontmatter_vorgabe_geht_vor(tmp_path, vorgabe, modus):
    source = make_source(tmp_path / "ab.qmd", vorgabe)
    result = empfehlung(make_pdf(tmp_path / "ab.pdf"), source_path=source)
    assert result["modus"] == modus and result["quelle"] == "vorgabe"


def test_pdf_viewer_preference_wird_gesetzt_und_behalten(tmp_path):
    pdf = make_pdf(tmp_path / "ab.pdf")
    with pymupdf.open(pdf) as document:
        document.xref_set_key(document.pdf_catalog(), "ViewerPreferences", "<< /PrintScaling /None >>")
        document.saveIncr()
    assert set_pdf_duplex(pdf, KURZE_SEITE) is True
    with pymupdf.open(pdf) as document:
        value = document.xref_get_key(document.pdf_catalog(), "ViewerPreferences")[1]
    assert "/PrintScaling/None" in value and PDF_DUPLEX[KURZE_SEITE] in value
    assert set_pdf_duplex(pdf, LANGE_SEITE) is True
    with pymupdf.open(pdf) as document:
        value = document.xref_get_key(document.pdf_catalog(), "ViewerPreferences")[1]
    assert PDF_DUPLEX[LANGE_SEITE] in value and PDF_DUPLEX[KURZE_SEITE] not in value


def test_apply_empfehlung_setzt_duplex(material):
    source, pdf = material
    result = apply_empfehlung(pdf, source_path=source)
    assert result["viewerPreferencesGesetzt"] is True
    with pymupdf.open(pdf) as document:
        value = document.xref_get_key(document.pdf_catalog(), "ViewerPreferences")[1]
    assert result["pdfDuplex"] in value
    assert CUPS_SIDES[result["modus"]] == "two-sided-long-edge"


def test_druck_lerngruppe_bevorzugt_material_im_aktuellen_schuljahr(tmp_path):
    repo = tmp_path / 'repo'
    folder = repo / 'unterricht/mathematik/klasse-05/thema'
    source = make_source(folder / 'ab.qmd', 'kind: Arbeitsblatt')
    (folder / 'einheit.yaml').write_text(
        'titel: Test\nthema: Test\nkurzbeschreibung: Test\neinsatz:\n'
        '  - {datum: 2026-09-10, lerngruppe: 5A}\n'
        '  - {datum: 2026-09-11, lerngruppe: 5B, material: ab.qmd}\n'
        '  - {datum: 2026-07-10, lerngruppe: 5C, material: ab.qmd}\n', encoding='utf-8')
    app = create_app(config=AppConfig(repo))
    runtime = app.extensions['material_runtime']
    try:
        assert _print_groups(runtime.services.units, source, repo, date(2026, 12, 14)) == ['5B']
        assert _print_groups(runtime.services.units, source, repo, date(2026, 7, 1)) == ['5C']
    finally:
        runtime.close()


def test_route_liefert_empfehlung(tmp_path):
    repo = tmp_path / "repo"
    source = make_source(repo / "unterricht" / "ab.qmd", "kind: Arbeitsblatt\n")
    make_pdf(repo / "build" / "pdf" / "unterricht" / "ab.pdf", size=(842, 595))
    app = create_app(config=AppConfig(repo))
    app.testing = True
    try:
        client = app.test_client()
        response = client.get("/api/print-empfehlung", query_string={"path": "unterricht/ab.qmd"})
        assert response.status_code == 200, response.get_json()
        assert response.get_json()["modus"] == KURZE_SEITE
        assert client.get("/api/print-empfehlung?path=fehlt.qmd").status_code == 404
        assert client.get("/api/print-empfehlung?path=../geheim.qmd").status_code == 400
    finally:
        app.extensions["material_runtime"].close()
