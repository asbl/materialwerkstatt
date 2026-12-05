from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from material_ui.plugins.office import converter


def _pdf_mit_seiten(path: Path, seiten: list[tuple[float, float]]) -> None:
    with pymupdf.open() as document:
        for breite, hoehe in seiten:
            document.new_page(width=breite, height=hoehe)
        document.save(path)


def test_pdfpages_koerper_einheitliches_format(tmp_path):
    quelle = tmp_path / "quelle.pdf"
    _pdf_mit_seiten(quelle, [(595.28, 841.89)] * 3)
    koerper = converter._pdfpages_koerper(quelle, "quelle.pdf")
    assert koerper == "\\includepdf[pages=-,fitpaper=true]{quelle.pdf}\n"


def test_pdfpages_koerper_gemischte_orientierung(tmp_path):
    quelle = tmp_path / "quelle.pdf"
    _pdf_mit_seiten(quelle, [(595.28, 841.89)] * 3 + [(841.89, 595.28)] * 2)
    koerper = converter._pdfpages_koerper(quelle, "quelle.pdf")
    assert (
        koerper
        == "\\pdfpagewidth=595.28bp \\pdfpageheight=841.89bp\n"
        "\\includepdf[pages=1-3,noautoscale=true]{quelle.pdf}\n"
        "\\pdfpagewidth=841.89bp \\pdfpageheight=595.28bp\n"
        "\\includepdf[pages=4-5,noautoscale=true]{quelle.pdf}\n"
    )
