"""Lösungen dürfen weder in Lesefassung noch Folien, QMD-Download oder Schülerdeck landen."""

import json

import pytest

from material_core.folien_html import folien_html
from material_core.public_solutions import has_solutions, strip_solutions
from material_core.publication_assets import check_linked_deck, public_deck, public_html, public_qmd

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


def test_schuelerdeck_und_lehrkraftdeck(tmp_path):
    pytest.importorskip("excaligen")
    from excalideck.generator import generate_deck

    quelle = tmp_path / "slide.qmd"
    quelle.write_text("# Titel\n\n## Folie\n\nRechne die Aufgabe.\n\n[Rot GEHEIM]\n\n"
                      "[Lösung: 1]\n\nGEHEIM2\n\n[/Lösung]\n", encoding="utf-8")
    lehrkraft = generate_deck(quelle).read_text(encoding="utf-8")
    assert "GEHEIM" in lehrkraft and "GEHEIM2" in lehrkraft
    _sauber(public_deck(tmp_path, quelle).read_text(encoding="utf-8"))
    assert (tmp_path / "slide.excalidraw").read_text(encoding="utf-8") == lehrkraft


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


def test_handdeck_nur_ohne_loesungen(tmp_path):
    quelle, deck = tmp_path / "slide.qmd", tmp_path / "hand.excalidraw"
    quelle.write_text("# Titel\n")
    deck.write_text(json.dumps({"elements": [{"strokeColor": "#000000"}]}))
    check_linked_deck(quelle, deck)
    deck.write_text(json.dumps({"elements": [{"strokeColor": "#C62828"}]}))
    with pytest.raises(ValueError, match="rote Einträge"):
        check_linked_deck(quelle, deck)
    deck.write_text(json.dumps({"elements": []}))
    quelle.write_text("[Rot 5]\n")
    with pytest.raises(ValueError, match="nicht bereinigen"):
        check_linked_deck(quelle, deck)
