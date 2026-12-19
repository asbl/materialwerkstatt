"""Tests für Excalideck online: Bundle-Writer, Staging der Bundle-Ordner, Revision."""
from pathlib import Path

import pytest

from material_ui.plugins.online import publication
from material_ui.plugins.online.excalideck import excalideck_bundle


class FakeSlides:
    """SlidesService-Ersatz: Deck-Artefakt unter build/artefakte/, signaturbasiert aktuell."""

    def __init__(self, root, deck_text='{"elements": []}'):
        self.root = Path(root)
        self.deck_text = deck_text

    def deck_path(self, source):
        rel = Path(source).relative_to(self.root)
        return self.root / "build/artefakte" / rel.parent / f"{Path(source).stem}.excalidraw"

    def ensure(self, source):
        deck = self.deck_path(source)
        deck.parent.mkdir(parents=True, exist_ok=True)
        deck.write_text(self.deck_text, encoding="utf-8")
        return deck, True

    def is_current(self, source):
        return True


def _dist(tmp_path):
    dist = tmp_path / "present-dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>present</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("// app", encoding="utf-8")
    return dist


def test_excalideck_bundle_legt_ordner_mit_deck_an(tmp_path):
    source = tmp_path / "unterricht/mathematik/klasse-05/Deck/slide.qmd"
    source.parent.mkdir(parents=True)
    source.write_text("---\ntitle: Deck\n---\n## Folie\nText\n", encoding="utf-8")

    index = excalideck_bundle(tmp_path, source, FakeSlides(tmp_path), _dist(tmp_path))

    assert index == tmp_path / "build/folien/unterricht/mathematik/klasse-05/Deck/slide/index.html"
    assert (index.parent / "assets" / "app.js").is_file()
    assert (index.parent / "deck.excalidraw").read_text(encoding="utf-8") == '{"elements": []}'


def test_excalideck_bundle_ohne_present_build_mit_fehler(tmp_path):
    source = tmp_path / "slide.qmd"
    source.write_text("---\ntitle: D\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Present-App nicht gebaut"):
        excalideck_bundle(tmp_path, source, FakeSlides(tmp_path), tmp_path / "gibt-es-nicht")


def test_stage_materials_excalideck_bundle_als_ordner(tmp_path):
    einheit = "unterricht/mathematik/klasse-05/arithmetik/multiplikation"
    bundle = tmp_path / "build/folien" / einheit / "slide"
    (bundle / "assets").mkdir(parents=True)
    (bundle / "index.html").write_text("<html>present</html>", encoding="utf-8")
    (bundle / "assets" / "app.js").write_text("// app", encoding="utf-8")
    (bundle / "deck.excalidraw").write_text('{"elements": []}', encoding="utf-8")
    qmd = tmp_path / einheit / "slide.qmd"
    qmd.parent.mkdir(parents=True, exist_ok=True)
    qmd.write_text("# Deck", encoding="utf-8")
    manifest = {"stunden": [{"einheit": einheit, "material": [{
        "name": "slide.qmd", "kind": "presentation", "html_art": "excalideck",
        "url": f"build/folien/{einheit}/slide/index.html?deck=deck.excalidraw",
        "quelle": f"{einheit}/slide.qmd"}]}]}

    target = tmp_path / "build/online/klasse-05"
    publication.stage_materials(tmp_path, target, manifest)

    m = manifest["stunden"][0]["material"][0]
    assert m["url"].startswith("folien/") and m["url"].endswith("/slide/index.html?deck=deck.excalidraw")
    bundle_ziel = (target / m["url"].partition("?")[0]).parent
    assert (bundle_ziel / "assets" / "app.js").is_file()
    assert (bundle_ziel / "deck.excalidraw").is_file()
    assert m["sha256"] == publication.file_hash(bundle_ziel / "deck.excalidraw")
    assert m["quelle"].endswith("slide.qmd") and (target / m["quelle"]).is_file()


def test_revision_mit_excalideck_url_und_deck(tmp_path):
    from material_ui.plugins.online import PublicationPlan
    bundle = tmp_path / "build/folien/unterricht/slide"
    bundle.mkdir(parents=True)
    (bundle / "index.html").write_text("<html>p</html>", encoding="utf-8")
    (bundle / "deck.excalidraw").write_text('{"elements": []}', encoding="utf-8")
    qmd = tmp_path / "unterricht/slide.qmd"
    qmd.parent.mkdir(parents=True, exist_ok=True)
    qmd.write_text("# D", encoding="utf-8")
    manifest = {"schema": 1, "generated": "g", "klasse": "k", "stunden": [{"datum": "d", "material": [{
        "name": "slide.qmd", "kind": "presentation", "html_art": "excalideck",
        "url": "build/folien/unterricht/slide/index.html?deck=deck.excalidraw",
        "quelle": "unterricht/slide.qmd"}]}]}
    plan = PublicationPlan("2026-12-04", [], [], manifest, {}, {}, {})

    rev1 = plan.revision(tmp_path)
    (bundle / "deck.excalidraw").write_text('{"elements": [{"id": "x"}]}', encoding="utf-8")
    assert plan.revision(tmp_path) != rev1        # Deck-Wechsel ändert die Revision
