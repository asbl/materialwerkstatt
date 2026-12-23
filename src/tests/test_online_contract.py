"""Optionaler Vertragstest mit echtem Online-Material-Checkout und isoliertem Webroot."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from material_core.folien_html import VIEWER_FILE, folien_html
from material_core.publication_assets import public_html
from material_ui.plugins.online.publication import make_package, stage_materials


@pytest.mark.skipif(not os.getenv("OM_TEST_REPO"), reason="OM_TEST_REPO fehlt")
def test_klassenpaket_und_rollback(tmp_path):
    import pymupdf
    from excalideck.generator import generate_deck

    repo = Path(os.environ["OM_TEST_REPO"]).resolve()
    folder = tmp_path / "Brüche 1"
    folder.mkdir()
    original = "---\ntitle: Titel\nformat: html\n---\n\n## Start\n\n::: {.notes}\nTestnotiz\n:::\n\n"
    doc = folder / "Lesen.qmd"
    doc.write_text(original + "[Blatt](Blatt.pdf#page=1)\n")
    slides = folder / "slide.qmd"
    slides.write_text(original + "Text\n\n## Ende\n")
    outline = folder / "Mein Deck.md"
    outline.write_text("# Titel\n\n## Start\n\nText\n")
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.save(folder / "Blatt.pdf")

    def relative(path):
        return path.relative_to(tmp_path).as_posix()

    items = [
        dict(kind="qmd", name=doc.name, url=relative(public_html(tmp_path, doc)), quelle=relative(doc)),
        dict(kind="presentation", name=slides.name, html_art="folien", url=relative(folien_html(tmp_path, slides))),
        dict(kind="presentation", name="deck.qmd", html_art="excalideck", url=relative(generate_deck(outline))),
        dict(kind="worksheet", name="Blatt.qmd", pdf=relative(folder / "Blatt.pdf")),
    ]
    manifest = dict(schema=1, klasse="klasse-05",
                    stunden=[dict(datum="2026-01-02", einheit=folder.name, material=items)])
    target = tmp_path / "klasse-05"
    stage_materials(tmp_path, target, manifest)
    for path in [items[0]["quelle"], items[0]["url"], items[1]["url"]]:
        assert "Testnotiz" not in (target / path).read_text()
    assert "../../material/Br%C3%BCche%201/Blatt.pdf#page=1" in (target / items[0]["url"]).read_text()
    (tmp_path / "full.zip").write_bytes(make_package(target))
    (target / items[1]["url"]).with_name(VIEWER_FILE).unlink()
    (tmp_path / "broken.zip").write_bytes(make_package(target))

    # Beide Projekte behalten ihre eigenen Python-Umgebungen. Keine Netzwerkverbindung.
    subprocess.run([os.environ.get("OM_TEST_PYTHON", sys.executable), "-c", """
from pathlib import Path
import sys
from unittest.mock import patch
from test_publish import PublishTest, GOOD, publish_cli
case = PublishTest()
case.setUp()
try:
    root = Path(case.webroot.name) / "klasse-05"
    assert case.post(GOOD).status_code == 200
    response = case.post(Path(sys.argv[1], "full.zip").read_bytes())
    assert response.status_code == 200, response.text
    before = (root / "manifest.json").read_bytes()
    assert (root / "viewer/excalideck/index.html").is_file()
    assert case.post(Path(sys.argv[1], "broken.zip").read_bytes()).status_code == 400
    assert (root / "manifest.json").read_bytes() == before
    with patch.object(sys, "argv", ["app.publish", "--rollback", "klasse-05"]):
        publish_cli()
    assert (root / "foo.txt").is_file() and not (root / "viewer").exists()
finally:
    case.tearDown()
""", str(tmp_path)], cwd=repo, check=True,
        env={**{k: v for k, v in os.environ.items() if not k.startswith(("OM_", "LTI_"))},
             "PUBLISH_KEY": "test-publish-key", "CODE_PEPPER": "test-pepper",
             "TEACHER_PASSWORD_HASH": "$2b$12$test", "PYTHONPATH": "tests"})
