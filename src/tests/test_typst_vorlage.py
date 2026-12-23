from pathlib import Path
import shutil
import subprocess

import pytest


FILTER = Path(__file__).resolve().parents[1] / "support/filters/exam.lua"
pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="Pandoc fehlt")

SOURCE = """\
---
title: Vorlage
typst-vorlage: "assets/vorlage.typst"
typst-blatt: "tor"
typst-banner: "tor"
typst-ueberschriften:
  schrift: heading-font
  groesse: 13pt
  oben: 14pt
  unten: 4pt
  farbe: primary
---

[Banner eis | titelzeile=false]

Inhalt
"""


def render(writer, source):
    return subprocess.run(
        ["pandoc", "-f", "markdown", "-t", writer, "--lua-filter", str(FILTER)],
        input=source, text=True, capture_output=True, timeout=30, check=True,
    ).stdout


def test_typst_vorlage_kommt_aus_metadaten():
    body = render("typst", SOURCE)
    assert body.startswith('#import "assets/vorlage.typst": *')
    assert '#show: blatt.with("tor")' in body
    assert '#banner("tor")' in body
    assert "#show heading: it => block(above: 14pt, below: 4pt, sticky: true)" in body
    assert "size: 13pt" in body
    assert "fill: primary" in body
    assert body.index("#import") < body.index("#banner")


def test_banner_marker_unterstuetzt_titelzeile():
    body = render("typst", SOURCE)
    assert '#banner("eis", titelzeile: false)' in body


def test_latex_erhaelt_keine_typst_vorlage():
    body = render("latex", SOURCE)
    assert "#import" not in body
    assert "#banner" not in body
    assert "Inhalt" in body
