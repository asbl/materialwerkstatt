from pathlib import Path
import shutil
import subprocess

import pytest


FILTERS = Path(__file__).resolve().parents[1] / "support/filters"
pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="Pandoc fehlt")


def render_layout(source, writer="typst"):
    return subprocess.run(
        ["pandoc", "-f", "markdown", "-t", writer, "--lua-filter", str(FILTERS / "exam.lua"),
         "--lua-filter", str(FILTERS / "autorenlayout.lua")],
        input=source, text=True, capture_output=True, timeout=30,
    )


@pytest.mark.parametrize(("source", "expected"), [
    ('::: {.loesungstitel}\nLösungen\n:::', 'weight: "bold"'),
    ('::: {.bildausschnitt hoehe="35mm"}\nBild\n:::', 'height: 35mm, clip: true'),
    ('::: {.kontext}\nText\n:::', '#kontext['),
    ('::: {.wertetabelle kopfbreite="19mm"}\n\n|x|y|\n|---|---|\n|1|2|\n\n:::', 'columns: (19mm, 12mm,'),
    ('::: {.vielfachentabelle}\n\n|a|b|c|d|\n|---|---|---|---|\n|1|2|3|4|\n\n:::', 'grid.hline('),
    (':::: {.kurzloesungen}\n::: {.spalte}\nA\n:::\n::: {.spalte}\nB\n:::\n::::', 'rotate(180deg'),
    ('::: {.aufgabenraster breiten="1fr,34mm" ausrichtung="mitte"}\n- Links\n- Rechts\n:::',
     'columns: (1fr, 34mm, ), column-gutter: 2mm, row-gutter: 2mm, align: horizon'),
    ('::: {.asset-center breite="42mm"}\nText\n:::', '#align(center, block(width: 42mm)['),
    ('::: {.merke titel="Potenz"}\nText\n:::', '#merk("Potenz")['),
    (':::: {.spalten abstand="9mm"}\n::: {.spalte}\nLinks\n:::\n::: {.spalte}\nRechts\n:::\n::::',
     'column-gutter: 9mm'),
])
def test_layout_shortcuts(source, expected):
    result = render_layout(source)
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout


@pytest.mark.parametrize("options", ['breiten="1fr,0mm"', 'breiten="1fr,2mm" spalten="3"',
                                    'breiten="1fr,auto"', 'ausrichtung="links"'])
def test_invalid_grid_options(options):
    result = render_layout('::: {.aufgabenraster ' + options + '}\n- Links\n- Rechts\n:::')
    assert result.returncode != 0
    assert 'Aufgabenraster' in result.stderr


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


def test_struktogramm_mit_leerem_zweig():
    result = render_layout(''':::::: {.struktogramm}
::::: {.solange}
weiter

:::: {.wenn}
fertig?

::: {.ja}
Ende
:::
::: {.nein}
:::
::::
:::::
::::::''')
    assert 'sg-schleife([weiter], sg-wenn([fertig?], sg-feld[Ende], sg-feld[#align(center)[–]])' in result.stdout


@pytest.mark.parametrize(('source', 'expected'), [
    ('::: {.aufgabenraster layout="tabularx"}\n- A\n- B\n- C\n:::', 'C & '),
    ('::: {.foerdertabelle}\n\n|A|B|\n|---|---|\n|1|2|\n\n:::', r'\kopf A & B'),
    (':::: {.selbstcheck}\n::: {.fragen}\nA\n:::\n::: {.ergebnisse}\nB\n:::\n::::', r'\selbstcheck{A}{B}'),
    ('::: {.satzwechsel schriftgroesse="normal"}\n:::', r'\normalsize'),
])
def test_latex_layout(source, expected):
    result = render_layout(source, 'latex')
    assert expected in result.stdout, result.stderr


def test_dezimalkomma_und_exponentenfeld():
    result = subprocess.run(
        ['pandoc', '-f', 'markdown', '-t', 'typst', '--lua-filter', str(FILTERS / 'antwortfelder.lua')],
        input=r'$\num{12,25}x^{\exponentenfeld}$', text=True, capture_output=True, timeout=30, check=True,
    )
    assert '12","25' in result.stdout
    assert '#box(width: 6mm, height: 3.2mm' in result.stdout


def test_namenszeile_lässt_sich_im_latex_dokument_abschalten():
    result = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "latex", "--lua-filter", str(FILTERS / "autorenlayout.lua")],
        input="---\nnamenszeile: false\n---\n\nInhalt\n",
        text=True, capture_output=True, timeout=30, check=True,
    )
    assert result.stdout.index(r"\loesungsdokument") < result.stdout.index("Inhalt")
