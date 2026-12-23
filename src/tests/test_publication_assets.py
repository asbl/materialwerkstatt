from pathlib import Path
import shutil
import subprocess

import pymupdf
import pytest

from material_core import publication_assets as assets
from material_core.builds import BuildService
from material_core.pandoc_typst import _stage_template


def test_private_template_is_staged_with_partials_without_touching_original(tmp_path):
    original = tmp_path / 'layout.typst'
    partial = tmp_path / 'header.typst'
    original.write_text('$header.typst()$\n$body$')
    partial.write_text('#let design-name = "Privat"\n#image("motiv.png")\n#set image(width: 1cm)')
    output = _stage_template(original, {}, tmp_path / 'online', public=True)
    public = (output.parent / partial.name).read_text()
    assert 'Privat' not in public and '#publication-art(' in public
    assert '#set image(width: 1cm)' in public
    assert original.read_text() == '$header.typst()$\n$body$'
    assert '#image(' in partial.read_text()
    assert _stage_template(original, {}, tmp_path / 'print').read_text() == original.read_text()


def test_explicit_private_labels_and_functions():
    text = '#let logo(s) = [Marke]\n#logo(1)\n#let kopf-attribution = "Quelle"'
    output = assets.neutral_template(text, {'remove': ['Marke'], 'hide_functions': ['logo']})
    assert 'Quelle' not in output and 'Marke' not in output
    assert '#let logo(..args) = none' in output


def test_failed_render_never_returns_print_copy(tmp_path, monkeypatch):
    qmd = tmp_path / 'ab.qmd'
    qmd.write_text('---\npublic-variant: true\n---\nAufgabe')
    def fail(*args, **kwargs):
        raise ValueError('Renderfehler')
    monkeypatch.setattr(BuildService, 'build_document', fail)
    with pytest.raises(ValueError, match='Renderfehler'):
        assets.public_pdf(tmp_path, qmd, tmp_path / 'druck.pdf')


@pytest.mark.skipif(not all(map(shutil.which, ['pandoc', 'typst'])), reason='braucht Pandoc und Typst')
def test_private_raster_is_absent_and_body_picture_survives(tmp_path):
    for name, width in [('privat', 7), ('aufgabe', 11)]:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, 10), False)
        pix.clear_with(123)
        pix.save(tmp_path / (name + '.png'))
    template = tmp_path / 'kopf.typst'
    template.write_text('#image("privat.png")\n\n$body$')
    qmd = tmp_path / 'ab.qmd'
    qmd.write_text('---\npublic-variant: true\nformat:\n  typst:\n    template: kopf.typst\n---\n'
                   'Aufgabe\n\n```{=typst}\n#image("aufgabe.png")\n```\n')
    printed = BuildService(tmp_path, subprocess.run).build_document(qmd).pdf_path
    before = printed.read_bytes()
    public = assets.public_pdf(tmp_path, qmd, printed)
    assert public != printed and printed.read_bytes() == before
    with pymupdf.open(public) as doc:
        assert [item[2] for item in doc[0].get_images()] == [11]
        assert 'Aufgabe' in doc[0].get_text()


def test_external_resource_scanner_findings():
    cases = [
        ('<img src="https://example.org/x.png">', True),
        ("<img src='//example.org/x.png'>", True),
        ('<script src="https://example.org/x.js"></script>', True),
        ('<link rel="stylesheet" href="https://example.org/x.css">', True),
        ('<link rel="stylesheet" href="//example.org/x.css">', True),
        ('<base href="https://example.org/">', True),
        ('<svg><image href="https://example.org/x.png"/></svg>', True),
        ('<img srcset="a.png 1x, https://example.org/b.png 2x">', True),
        ('<div style="background: url(https://example.org/x.png)"></div>', True),
        ('<style>@import "https://example.org/x.css";</style>', True),
        ('<meta http-equiv="refresh" content="0; url=https://example.org/">', True),
        ('<form action="https://example.org/send"></form>', True),
        # Aktiv: Script, Event-Handler, aktive Schemata — auch in Klicklinks.
        ('<script>fetch("https://example.org")</script>', True),
        ('<img src="bild.png" onerror="alert(1)">', True),
        ('<a href="javascript:alert(1)">klick</a>', True),
        ('<iframe src="data:text/html,<b>x</b>"></iframe>', True),
        ('<iframe srcdoc="<img src=\'https://example.org/x.png\'>"></iframe>', True),
        # Erlaubt: anklickbare Links, eingebettete data:-URIs, Text (auch in <code>).
        ('<a href="https://example.org">Link</a>', False),
        ('<area href="https://example.org" alt="x">', False),
        ('<img src="data:image/svg+xml,<svg xmlns=\'http://www.w3.org/2000/svg\'/>">', False),
        ('<meta name="description" content="Siehe https://example.org">', False),
        ('<p><code>src=https://example.org/x.png</code></p>', False),
        ('<p>Text mit https://example.org als Text</p>', False),
        ('<style>.a { background: url(/lokal.png) }</style>', False),
        ('<img src="bild.png">', False),
    ]
    for html, expected in cases:
        assert (assets.external_resource(html) is not None) == expected, html


def test_external_resource_findings_unterscheiden_aktiv_und_extern():
    assert assets.external_resource('<script>alert(1)</script>').startswith('aktiv ')
    assert assets.external_resource('<a href="javascript:alert(1)">x</a>').startswith('aktiv ')
    assert not assets.external_resource('<img src="https://example.org/x.png">').startswith('aktiv ')
    assert assets.external_resource(
        '<iframe srcdoc="<script>alert(1)</script>"></iframe>').startswith('aktiv ')


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_is_selfcontained_without_author_and_pdf_link(tmp_path):
    source = tmp_path / 'unit' / 'blatt.qmd'
    source.parent.mkdir()
    (source.parent / 'bild.svg').write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><circle r="1"/></svg>')
    source.write_text('---\ntitle: Brüche\nauthor: Erika Muster\nformat: pdf\n---\n\n'
                      '## Aufgabe\n\n![Bild](bild.svg)\n\n$\\frac{1}{2}$\n')
    dest = assets.public_html(tmp_path, source)
    assert dest == tmp_path / 'build/neutral/unit/blatt.html'
    html = dest.read_text()
    assert 'Brüche' in html and 'Erika Muster' not in html
    assert 'src="data:image/svg+xml' in html and '<math' in html
    assert '.pdf' not in html
    assert source.read_text().startswith('---\ntitle: Brüche')


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_filters_author_from_metadata_layer(tmp_path):
    (tmp_path / '_metadata.yml').write_text('author: Erika Muster\n', encoding='utf-8')
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: T\n---\n\nText\n', encoding='utf-8')
    html = assets.public_html(tmp_path, source).read_text(encoding='utf-8')
    assert 'Erika Muster' not in html


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_rejects_external_resources_and_keeps_previous_version(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: Alt\n---\n\nText\n')
    dest = assets.public_html(tmp_path, source)
    before = dest.read_text()
    source.write_text('---\ntitle: Neu\n---\n\n<img src="https://example.org/x.png">\n')
    with pytest.raises(assets.PublicationError) as error:
        assets.public_html(tmp_path, source)
    assert error.value.category == "external"
    assert dest.read_text() == before


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_rejects_iframe_srcdoc(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: T\n---\n\n```{=html}\n'
                      '<iframe srcdoc="<img src=\'https://example.org/x.png\'>"></iframe>\n```\n')
    with pytest.raises(ValueError, match='externe Inhalte'):
        assets.public_html(tmp_path, source)


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_rejects_active_content(tmp_path):
    faelle = [
        ('script', '<script>fetch("https://example.org")</script>'),
        ('onevent', '<img src="data:image/png;base64,AAAA" onerror="fetch(\'https://example.org\')">'),
        ('javascript-href', '<a href="javascript:alert(1)">klick</a>'),
        ('data-html', '<iframe src="data:text/html,<b>x</b>"></iframe>'),
    ]
    for name, raw in faelle:
        source = tmp_path / f'{name}.qmd'
        source.write_text(f'---\ntitle: T\n---\n\n```{{=html}}\n{raw}\n```\n')
        with pytest.raises(ValueError, match='aktive Inhalte'):
            assets.public_html(tmp_path, source)


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_keeps_plain_raw_typst_text_but_drops_typst_code(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: T\n---\n\n„ja`“`{=typst} und `#v(1cm)`{=typst} Ende\n')
    html = assets.public_html(tmp_path, source).read_text()
    assert '„ja“' in html and '#v(' not in html


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_raw_typst_codechars(tmp_path):
    """Jedes Code-Zeichen verwirft den Rohtext; klare Kurztexte bleiben (Heuristik)."""
    code = ['#v(1cm)', 'a$b', 'x<y', 'x>y', 'a[b', 'x]y', 'x{y', 'x}y', 'a\\b', '100% Rest']
    roh = ' '.join(f'`{c}`{{=typst}}' for c in code)
    source = tmp_path / 'blatt.qmd'
    source.write_text(f'---\ntitle: T\n---\n\nKlar `“`{{=typst}} und `red`{{=typst}} und {roh} Ende.\n',
                     encoding='utf-8')
    html = assets.public_html(tmp_path, source).read_text(encoding='utf-8')
    assert '“' in html and ' red ' in html          # klare Rohtexte bleiben (Heuristik)
    for c in code:                                   # Code-Zeichen verwerfen den Rohtext
        assert c not in html, c


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_rejects_external_stylesheet_and_keeps_previous_version(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: Alt\n---\n\nText\n')
    dest = assets.public_html(tmp_path, source)
    before = dest.read_text()
    source.write_text('---\ntitle: Neu\ncss: https://example.org/evil.css\n---\n\nText\n')
    with pytest.raises(assets.PublicationError) as error:
        assets.public_html(tmp_path, source)
    assert error.value.category == "external"
    assert dest.read_text() == before


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_rejects_raw_html_loading_and_redirect(tmp_path):
    for name, raw in [('link', '<link rel="stylesheet" href="//example.org/evil.css">'),
                      ('refresh', '<meta http-equiv="refresh" content="0; url=https://example.org/evil">')]:
        source = tmp_path / f'{name}.qmd'
        source.write_text(f'---\ntitle: T\n---\n\n```{{=html}}\n{raw}\n```\n')
        with pytest.raises(assets.PublicationError) as error:
            assets.public_html(tmp_path, source)
        assert error.value.category == "external"


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_allows_code_samples_and_clickable_links(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: T\n---\n\n'
                      'Attribut `src=https://example.org/x.png` und [Link](https://example.org).\n\n'
                      '```\n<img src="https://example.org/y.png">\n```\n')
    html = assets.public_html(tmp_path, source).read_text()
    assert 'https://example.org/x.png' in html and 'https://example.org/y.png' in html


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_entfernt_html_kommentare(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: T\n---\n\nText\n\n```{=html}\n<!-- geschlossene Notiz -->\n```\n\n'
                      '```{=html}\n<!-- unclosed Notiz\n```\n', encoding='utf-8')
    html = assets.public_html(tmp_path, source).read_text(encoding='utf-8')
    assert 'geschlossene Notiz' not in html
    assert 'unclosed Notiz' not in html
    assert 'Text' in html


def test_public_qmd_uebernimmt_nur_oeffentliche_kopfangaben(tmp_path):
    source = tmp_path / 'blatt.qmd'
    original = ('---\ntitle: Öffentlich\nauthor: Private Person\nonline_quelle: true\n---\n'
                '<!-- interne Notiz -->\n# Inhalt\n')
    source.write_text(original, encoding='utf-8')
    public = assets.public_qmd(source)
    assert 'title: Öffentlich' in public
    assert '# Inhalt' in public
    assert 'Private Person' not in public
    assert 'online_quelle' not in public
    assert 'interne Notiz' not in public
    assert source.read_text(encoding='utf-8') == original


def test_publication_signature_erfasst_bildabhaengigkeiten(tmp_path):
    import subprocess
    from material_core.builds import BuildService

    source = tmp_path / 'blatt.qmd'
    bild = tmp_path / 'bild.svg'
    source.write_text('---\ntitle: T\n---\n\n![Bild](bild.svg)\n', encoding='utf-8')
    bild.write_text('<svg xmlns="http://www.w3.org/2000/svg"><circle r="1"/></svg>', encoding='utf-8')
    service = BuildService(tmp_path, subprocess.run)
    first = assets.publication_signature(service, source)
    bild.write_text('<svg xmlns="http://www.w3.org/2000/svg"><circle r="2"/></svg>', encoding='utf-8')
    assert assets.publication_signature(service, source) != first


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
@pytest.mark.parametrize("fmt", ["html", "\n  html:\n    toc: true", "pdf"])
def test_public_html_ohne_notizen(tmp_path, fmt):
    from material_core.pandoc_latex import resolve_pandoc
    source = tmp_path / "folie.qmd"
    source.write_text(f"---\ntitle: Titel\nformat: {fmt}\n---\n\n## Sichtbar\n\n"
                      ":::: {.notes}\n::: {.box}\nIntern\n:::\n::::\n\n"
                      "::: private\nIntern\n:::\n\n[Intern]{.speaker-notes}\n\nEnde\n")
    html = assets.public_html(tmp_path, source).read_text()
    assert "Intern" not in html and "Sichtbar" in html and "Ende" in html
    if "html" in fmt:
        assert resolve_pandoc(tmp_path, source, source.read_text()) is None


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_download_entfernt_verschachtelte_notizen(tmp_path):
    source = tmp_path / "deck.qmd"
    source.write_text("---\ntitle: Titel\n---\n\n## Start\n\n:::: {.notes}\n::: box\nGeheim\n:::\n::::\n\n"
                      "::: private\nVertraulich\n:::\n\nEnde\n")
    result = assets.public_qmd(source)
    assert "Geheim" not in result and "Vertraulich" not in result
    assert "Start" in result and "Ende" in result and "title: Titel" in result
