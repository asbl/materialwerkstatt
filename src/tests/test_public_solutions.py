"""Lösungen dürfen weder in Lesefassung noch Folien, QMD-Download oder Schülerdeck landen."""

import pytest

from material_core.folien_html import folien_html
from material_core.public_solutions import has_solutions, strip_solutions
from material_core.publication_assets import public_html, public_qmd

MARKIERT = """---
title: Titel
format: html
---

## Aufgabe

Rechne die Aufgabe.

[Lösung: 1]

GEHEIM1

[/Lösung]

[Loesung: 2]

GEHEIM2

[/Loesung]

[Erwartungshorizont: Kurz]

GEHEIM3

[/Erwartungshorizont]

[Rot GEHEIM4 $x \\\\in [0;1)$]

Antwort: [Rot GEHEIM5] und [GEHEIM6]{.loesung}.

- Punkt [Rot GEHEIM7]

::: {.loesung}
GEHEIM8

::: {.columns}
GEHEIM9
:::
:::

::: loesung
GEHEIM10
:::

::: {.content-hidden}
GEHEIM11
:::

::: {.content-visible when-profile="lehrkraft"}
GEHEIM12
:::

::: {.mini-auswertung}
| Nr. | Lösung | Heftaufgaben |
|---|---|---|
| 1 | GEHEIM13 | 5 |
:::

[Zeichnung kopf | B | loesung]

[Zeichnung quadratzahlen | 121,144 | loesungen=GEHEIM14]

Danach geht es weiter.
"""


def _sauber(text):
    assert "GEHEIM" not in text
    assert "Rechne die Aufgabe" in text


def test_quelltext_ohne_loesungen():
    text = strip_solutions(MARKIERT)
    _sauber(text)
    assert "Danach geht es weiter." in text and "- Punkt" in text
    assert "[Zeichnung kopf | B]" in text and "[Zeichnung quadratzahlen | 121,144]" in text
    assert has_solutions(MARKIERT) and not has_solutions(text)


def test_ohne_marker_unveraendert():
    text = ("# Titel\n\n[abstand 2cm]\n\n[Antwortlinie 2cm] und `[Rot Beispiel]` im Code.\n\n"
            "```text\n[Lösung: 1]\n```\n\n::: {.columns}\nLoesungsweg erklären\n:::\n")
    assert strip_solutions(text) == text


def test_alle_oeffentlichen_ausgaben(tmp_path):
    quelle = tmp_path / "ab.qmd"
    quelle.write_text(MARKIERT, encoding="utf-8")
    _sauber(public_qmd(quelle))
    _sauber(public_html(tmp_path, quelle).read_text(encoding="utf-8"))
    _sauber(folien_html(tmp_path, quelle).read_text(encoding="utf-8"))


@pytest.mark.parametrize("text", [
    "[Lösung: 1]\n\nGEHEIM\n",
    "[Lösung: 1]\nGEHEIM\n[/Lösung] GEHEIM\n",
    "> [Lösung: 1]\n>\n> GEHEIM\n>\n> [/Lösung]\n",
    "- [Lösung: 1]\n",
    "[Rot GEHEIM\n\nGEHEIM]\n",
    "```{=typst}\n#loesung[GEHEIM]\n```\n",
    "\\\\loesungsbox{GEHEIM}\n",
    "## Teil {.loesung}\n\nGEHEIM\n",
    "<div class=\"loesung\">GEHEIM</div>\n",
    "::: {.markdown-einbinden}\nx.md\n:::\n",
])
def test_unsicheres_wird_abgewiesen(text):
    with pytest.raises(ValueError):
        strip_solutions(text)
    assert has_solutions(text)
