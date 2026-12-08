from pathlib import Path
import shutil
import subprocess

import pytest


FILTERS = Path(__file__).resolve().parents[1] / "quarto/filters"
pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="Pandoc fehlt")


@pytest.mark.parametrize(("writer", "layout", "answer"), [
    ("latex", r"\dimexpr(\linewidth-3mm*1-0pt*2)/2\relax", r"\antwortlinie[1.2cm]"),
    ("typst", "columns: (1fr, 1fr, ), column-gutter: 3mm, row-gutter: 2.5mm", "#antwortlinie(width: 1.2cm)"),
])
def test_aufgabenraster_behält_reihenfolge_und_antwortfelder(writer, layout, answer):
    source = r"""
::: {.aufgabenraster spalten="2" spaltenabstand="3mm" zeilenabstand="2,5mm"}
- Erste Zelle $40 + 70 =$ [Antwortlinie 1.2cm]
- Zweite Zelle mit **Fettdruck**
- Dritte Zelle
:::
"""
    result = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", writer,
         "--lua-filter", str(FILTERS / "exam.lua"),
         "--lua-filter", str(FILTERS / "autorenlayout.lua")],
        input=source, text=True, capture_output=True, timeout=30, check=True,
    )
    body = result.stdout
    assert layout in body
    assert "[Antwortlinie" not in body
    assert body.index("Erste Zelle") < body.index(answer) < body.index("Zweite Zelle") < body.index("Dritte Zelle")


def test_namenszeile_lässt_sich_im_latex_dokument_abschalten():
    result = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "latex", "--lua-filter", str(FILTERS / "autorenlayout.lua")],
        input="---\nnamenszeile: false\n---\n\nInhalt\n",
        text=True, capture_output=True, timeout=30, check=True,
    )
    assert result.stdout.index(r"\loesungsdokument") < result.stdout.index("Inhalt")
