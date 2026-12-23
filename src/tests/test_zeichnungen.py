from pathlib import Path
import shutil
import subprocess

import pytest


FILTER = Path(__file__).resolve().parents[1] / "support/filters/exam.lua"
pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="Pandoc fehlt")

SOURCE = """\
---
title: Zeichnungen
typst-zeichnungen: diagnose
---

[Zeichnung kopf | A]

[Zeichnung quadratzahlen | 121,144 | loesungen=144]

[Zeichnung kreuz | 3 | summe=408 | ·,30,4,12,360,48]

[Zeichnung lizenz]

[Zeichnung sprungfelder]

Rechenweg

[/Zeichnung]
"""


def render(writer, source=SOURCE):
    return subprocess.run(
        ["pandoc", "-f", "markdown", "-t", writer, "--lua-filter", str(FILTER)],
        input=source, text=True, capture_output=True, timeout=30, check=True,
    ).stdout


def test_zeichnungskatalog_wird_geladen():
    body = render("typst")
    assert "#let diagnose_smiley(" in body
    assert body.index("#let diagnose_smiley") < body.index("#kopf(\"A\")")


def test_zeichnungs_marker_erzeugen_typst_aufrufe():
    body = render("typst")
    assert '#kopf("A")' in body
    assert "#quadratzahlen((121,144), loesungen: (144))" in body
    assert "#kreuz(3, summe: [408], [·], [30], [4], [12], [360], [48])" in body
    assert "#lizenz()" in body
    assert "#sprungfelder[" in body
    assert "[/Zeichnung]" not in body


def test_sprungfelder_wird_geschlossen():
    body = render("typst")
    assert body.rstrip().endswith("]")
    assert "#sprungfelder[" in body


def test_diagnose_smiley_ist_ein_inline_marker():
    source = "---\ntypst-zeichnungen: diagnose\n---\n\n☐ [Smiley ueben] 0–2 P: üben\n"
    body = render("typst", source)
    assert "#let diagnose_smiley(" in body
    assert '#diagnose_smiley("ueben")' in body
    assert "[Smiley" not in body


def test_namenszeile_kommt_aus_metadaten():
    source = "---\ntypst-namenszeile: true\n---\n\nInhalt\n"
    body = render("typst", source)
    assert "#namenszeile" in body
    assert body.index("#namenszeile") < body.index("Inhalt")


def test_namenszeile_folgt_der_blatt_show_regel():
    source = "---\ntypst-blatt: tor\ntypst-namenszeile: true\ntypst-banner: tor\n---\n\nInhalt\n"
    body = render("typst", source)
    assert body.index("#show: blatt") < body.index("#namenszeile") < body.index("#banner")


def test_namenszeile_false_blendet_aus():
    body = render("typst", "---\ntypst-namenszeile: false\n---\n\nInhalt\n")
    assert "#namenszeile" not in body


def test_typst_helfer_als_inline_marker():
    source = "Text [Lücke 18mm], [Freiraum 4mm], [Linien 2] und [Zeilenumbruch].\n"
    body = render("typst", source)
    assert "#gap(18mm)" in body
    assert "#h(4mm)" in body
    assert "#ruled(2)" in body
    assert "#linebreak()" in body
    assert "[Lücke" not in body


def test_latex_erhaelt_keinen_typst_katalog():
    body = render("latex")
    assert "#let kopf" not in body
    assert "#kopf(" not in body


def test_spaltenbreite_bleibt_bei_ihrer_spalte():
    source = (
        ':::: {.columns}\n\n::: {.column}\n\nText\n\n:::\n\n'
        '::: {.column width="33%"}\n\nBild\n\n:::\n\n::::\n'
    )
    body = render("typst", source)
    assert "#grid(columns: (67fr, 33fr)" in body

def test_privater_katalog(tmp_path, monkeypatch):
    support = tmp_path / "quarto"
    shutil.copytree(FILTER.parent, support / "filters")
    monkeypatch.setitem(globals(), "FILTER", support / "filters/exam.lua")
    monkeypatch.setenv("MATERIAL_PRIVATE_DIR", "privat")
    catalog = support / "privat/templates/zeichnungen/eigen.typst"
    catalog.parent.mkdir(parents=True)
    catalog.write_text("#let eigen() = [Probe]")
    assert "#let eigen()" in render("typst", SOURCE.replace("diagnose", "eigen"))
