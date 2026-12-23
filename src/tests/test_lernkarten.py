from pathlib import Path
import shutil
import subprocess

import pytest


FILTERS = Path(__file__).resolve().parents[1] / "support/filters"
pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="Pandoc fehlt")

SOURCE = """\
::: {.lernkarten titel="Test" pro_zeile="2" zeilen="2"}
- sk1 | Skelett | Wozu ist das Skelett da? :: Es ist das **Gerüst** des Körpers.
- sk2 | Gelenke | Wie viele Knochen hat ein Mensch? :: **206 bis 220**.
- mu1 | Muskeln | Warum arbeiten Muskeln zu zweit? :: Sie ziehen nur in eine Richtung.
- ge1 | Gelenke | Was ist ein Gelenk? :: Eine Verbindung zwischen zwei Knochen.
:::
"""


def render(writer, source=SOURCE):
    return subprocess.run(
        ["pandoc", "-f", "markdown", "-t", writer,
         "--lua-filter", str(FILTERS / "exam.lua")],
        input=source, text=True, capture_output=True, timeout=30, check=True,
    ).stdout


def test_lernkarten_latex_erzeugt_kartenblaetter_und_gespiegelte_rueckseiten():
    body = render("latex")
    assert r"\karte{sk1}{Skelett}{Wozu ist das Skelett da?}{Es ist das \textbf{Gerüst} des Körpers.}" in body
    assert r"\kartenzeile{\kv{sk1}}{\kv{sk2}}" in body
    assert r"\kartenzeile{\kv{mu1}}{\kv{ge1}}" in body
    assert r"\kartenzeile{\kr{sk2}}{\kr{sk1}}" in body
    assert r"\kartenzeile{\kr{ge1}}{\kr{mu1}}" in body
    assert body.count(r"\begin{kartenblatt}") == 2
    assert body.index(r"\kv{sk1}") < body.index(r"\kr{sk2}")


def test_lernkarten_typst_erzeugt_raster():
    body = render("typst")
    assert body.startswith("#grid(columns: (2fr,)")
    assert "Wozu ist das Skelett da?" in body
    assert "Test" not in body  # Der Titel ist LaTeX-Kommentar, kein Inhalt.


def test_lernkarten_erkennt_unvollstaendige_karten():
    source = SOURCE.replace("sk1 | Skelett | Wozu ist das Skelett da? :: Es ist das **Gerüst** des Körpers.",
                            "sk1 | Skelett | Nur eine Vorderseite")
    with pytest.raises(subprocess.CalledProcessError) as error:
        render("latex", source)
    assert "Vorderseite :: Rückseite" in error.value.stderr
