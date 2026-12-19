import shutil

import pytest

from material_core import publication_assets as assets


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
def test_public_html_rejects_external_resources_and_keeps_previous_version(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: Alt\n---\n\nText\n')
    dest = assets.public_html(tmp_path, source)
    before = dest.read_text()
    source.write_text('---\ntitle: Neu\n---\n\n<img src="https://example.org/x.png">\n')
    with pytest.raises(ValueError, match='externe Inhalte'):
        assets.public_html(tmp_path, source)
    assert dest.read_text() == before


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_keeps_plain_raw_typst_text_but_drops_typst_code(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: T\n---\n\n„ja`“`{=typst} und `#v(1cm)`{=typst} Ende\n')
    html = assets.public_html(tmp_path, source).read_text()
    assert '„ja“' in html and '#v(' not in html


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_rejects_external_stylesheet_and_keeps_previous_version(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: Alt\n---\n\nText\n')
    dest = assets.public_html(tmp_path, source)
    before = dest.read_text()
    source.write_text('---\ntitle: Neu\ncss: https://example.org/evil.css\n---\n\nText\n')
    with pytest.raises(ValueError, match='externe Inhalte'):
        assets.public_html(tmp_path, source)
    assert dest.read_text() == before


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_rejects_raw_html_loading_and_redirect(tmp_path):
    for name, raw in [('link', '<link rel="stylesheet" href="//example.org/evil.css">'),
                      ('refresh', '<meta http-equiv="refresh" content="0; url=https://example.org/evil">')]:
        source = tmp_path / f'{name}.qmd'
        source.write_text(f'---\ntitle: T\n---\n\n```{{=html}}\n{raw}\n```\n')
        with pytest.raises(ValueError, match='externe Inhalte'):
            assets.public_html(tmp_path, source)


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_public_html_allows_code_samples_and_clickable_links(tmp_path):
    source = tmp_path / 'blatt.qmd'
    source.write_text('---\ntitle: T\n---\n\n'
                      'Attribut `src=https://example.org/x.png` und [Link](https://example.org).\n\n'
                      '```\n<img src="https://example.org/y.png">\n```\n')
    html = assets.public_html(tmp_path, source).read_text()
    assert 'https://example.org/x.png' in html and 'https://example.org/y.png' in html
