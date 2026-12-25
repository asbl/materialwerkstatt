"""Tests für den HTML-Foliensatz (material_core/folien_html): Folien-Split, Viewer, Ablage."""
import shutil
from pathlib import Path

import pytest

from material_core import folien_html as fh

PANDOC_HTML = """<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>Deck</title>
<style>body { max-width: 36em; }</style>
</head>
<body>
<header id="title-block-header">
<h1 class="title">Deck</h1>
<p class="subtitle">Untertitel</p>
</header>
<h2 id="eins">Erste Folie</h2>
<p>Text &auml; und &#8222;Zitat&#8220;.</p>
<!-- Notiz zur Folie -->
<h2 id="zwei">Zweite Folie</h2>
<h3>Abschnitt</h3>
<p>Bleibt in Folie zwei.</p>
</body>
</html>
"""


def _folie(out, nummer):
    return out.split(f'id="folie-{nummer}">')[1].split("</section>")[0]


def test_splitte_folien_titel_und_grenzen():
    out = fh.splitte_folien(PANDOC_HTML)
    assert out.count("<section class=\"folie") == 3
    # Cover aus dem Title-Block, dann je h2 eine Folie; h3 bleibt in ihrer Folie
    assert '<section class="folie cover" id="folie-1">' in out
    assert "title-block-header" in _folie(out, 1)
    assert "Erste Folie" in _folie(out, 2) and "Notiz zur Folie" not in _folie(out, 2)
    assert "Zweite Folie" in _folie(out, 3) and "<h3>Abschnitt</h3>" in _folie(out, 3)
    assert "Bleibt in Folie zwei." in _folie(out, 3)


def test_splitte_folien_erhaelt_dokument_und_entities():
    out = fh.splitte_folien(PANDOC_HTML)
    assert out.startswith("<!DOCTYPE html>")
    assert "&auml;" in out and "&#8222;" in out          # Entities unverändert
    assert "Notiz zur Folie" not in out
    assert '<style>body { max-width: 36em; }</style>' in out


def test_splitte_folien_injiziert_viewer():
    out = fh.splitte_folien(PANDOC_HTML)
    head = out.split("</head>")[0]
    assert fh.VIEWER_CSS.strip()[:40] in head              # Viewer-CSS im Head
    body_ende = out.split("</body>")[0]
    assert 'class="folien-navigation"' in body_ende
    assert "folien-zaehler" in body_ende and "folie-weiter" in body_ende
    assert f'<script src="{fh.VIEWER_FILE}"></script>'  in body_ende  # genau ein Script, am Ende
    assert out.count("<script ") == 1


def test_splitte_folien_ohne_ueberschriften_eine_folie():
    out = fh.splitte_folien("<!DOCTYPE html>\n<html><head><title>x</title></head>"
                            "<body><p>Nur Text.</p></body></html>")
    assert out.count("<section class=\"folie") == 1
    assert "Nur Text." in _folie(out, 1)


def test_splitte_folien_vorspann_ohne_titelblock_als_cover():
    html = ("<!DOCTYPE html>\n<html><head><title>x</title></head><body>"
            "<p>Vorspann</p><h2>Folie</h2><p>Inhalt</p></body></html>")
    out = fh.splitte_folien(html)
    assert out.count("<section class=\"folie") == 2
    assert '<section class="folie cover" id="folie-1">' in out
    assert "Vorspann" in _folie(out, 1)
    assert "Folie" in _folie(out, 2)


def test_splitte_folien_leerer_vorspann_wird_verworfen():
    html = ("<!DOCTYPE html>\n<html><head><title>x</title></head><body>\n  "
            "<h2>Erste</h2><p>Inhalt</p></body></html>")
    out = fh.splitte_folien(html)
    assert out.count("<section class=\"folie") == 1       # kein leerer Cover
    assert "Erste" in _folie(out, 1)


def test_folien_html_schreibt_nach_build_folien(tmp_path, monkeypatch):
    source = tmp_path / "unterricht/mathematik/klasse-05/Deck/slide.qmd"
    source.parent.mkdir(parents=True)
    source.write_text("---\ntitle: Deck\n---\n## Eins\nText\n", encoding="utf-8")
    neutral = tmp_path / "build/neutral/unterricht/mathematik/klasse-05/Deck/slide.html"
    neutral.parent.mkdir(parents=True)
    neutral.write_text(PANDOC_HTML, encoding="utf-8")

    aufrufe = []

    def fake_public_html(root, src):
        aufrufe.append(Path(src))
        return neutral

    monkeypatch.setattr(fh, "public_html", fake_public_html)
    dest = fh.folien_html(tmp_path, source)

    assert aufrufe == [source.resolve()]
    assert dest == tmp_path / "build/folien/unterricht/mathematik/klasse-05/Deck/slide.html"
    text = dest.read_text(encoding="utf-8")
    assert text.count("<section class=\"folie") == 3
    assert "folien-navigation" in text


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_folien_html_echter_render_mit_pandoc(tmp_path):
    """Realer Pipeline-Lauf: pandoc-Render (MathML, eingebettete Bilder, Autor-Filter,
    Scanner) + Folien-Split + Viewer — alles in einer Datei ohne externe Referenzen."""
    import re
    import shutil
    source = tmp_path / "unit" / "slide.qmd"
    source.parent.mkdir()
    (source.parent / "bild.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><circle r="1"/></svg>')
    source.write_text(
        "---\ntitle: Deck\nauthor: Erika Muster\nformat: pdf\n---\n\n"
        "## Erste Folie\n\nText mit $\\frac{1}{2}$ und ![Bild](bild.svg)\n\n"
        "<!-- Notiz zur Folie -->\n\n"
        "## Zweite Folie\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")

    dest = fh.folien_html(tmp_path, source)

    assert dest == tmp_path / "build/folien/unit/slide.html"
    html = dest.read_text(encoding="utf-8")
    assert html.count('<section class="folie') == 3          # Cover + zwei Folien
    assert "Erika Muster" not in html                        # Autor gestrippt
    assert "<math" in html                                   # MathML-Mathe
    assert 'src="data:image/svg+xml' in html                 # Bild eingebettet
    assert "Notiz zur Folie" not in html
    assert dest.with_name(fh.VIEWER_FILE).read_text() == fh.VIEWER_JS
    assert "folien-navigation" in html and html.count("<script ") == 1
    assert not re.search(r'(?:src|href)="https?://', html)   # keine externen Referenzen
    assert ".pdf" not in html                                # kein PDF-Link

@pytest.mark.parametrize("tag", ["<br>", "<hr>", '<img src="a">', "<br />"])
def test_void_elemente_erhalten_foliengrenzen(tag):
    out = fh.splitte_folien(f"<body><h1>A</h1><p>x{tag}y</p><h2>B</h2></body>")
    assert "<h2>B</h2>" in _folie(out, 2)


def test_private_notizen_im_browser(tmp_path):
    pytest.importorskip("playwright.sync_api")
    from geteilter_browser import sync_playwright
    src = tmp_path / "slide.qmd"
    src.write_text("---\ntitle: Titel\nformat: html\n---\n\n## A\n\nText<br>Weiter\n\n"
                   "::: {.notes}\nTestnotiz\n:::\n\n## B\n\nEnde\n")
    dest = fh.folien_html(tmp_path, src)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(dest.as_uri() + "#folie-2")
        assert "Weiter" in page.locator("section.aktiv").inner_text()
        assert "Testnotiz" not in page.content()
        page.keyboard.press("ArrowRight")
        assert "Ende" in page.locator("section.aktiv").inner_text()
        page.emulate_media(media="print")
        assert page.locator("section.folie:visible").count() == 3
        browser.close()
