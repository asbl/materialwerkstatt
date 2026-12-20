"""Veröffentlichungsplan für mehrere Decks und optionale QMD-Downloads."""
from copy import deepcopy
from urllib.parse import parse_qs, urlsplit

import pytest

from material_ui.plugins.online import PublicationPlan, publication


def test_gleiche_namen_getrennt_viewer_einmal(tmp_path, monkeypatch):
    from material_ui import deck_routes
    dist = tmp_path / "dist"
    monkeypatch.setattr(deck_routes, "PRESENT_DIST", dist)
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")
    script = dist / "app.js"
    script.write_text("a")
    items = []
    for name in ("a", "b"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "deck.excalidraw").write_text(name)
        (folder / "deck.qmd").write_text("---\nauthor: Privat\ntitle: Titel\n---\n<!-- Privat -->\n" + name)
        (folder / "deck.pdf").write_bytes(name.encode())
        items.append(dict(name=f"{name}/deck.qmd", kind="presentation", html_art="excalideck",
                          url=f"{name}/deck.excalidraw", quelle=f"{name}/deck.qmd", pdf=f"{name}/deck.pdf"))
    manifest = {"stunden": [{"einheit": "u", "material": items}]}
    plan = PublicationPlan("", [], [], manifest, {}, {}, {})
    rev = plan.revision(tmp_path)
    target = tmp_path / "target"

    def stage():
        current = deepcopy(manifest)
        publication.stage_materials(tmp_path, target, current)
        return current

    first = stage()
    assert len(list(target.rglob("app.js"))) == 1
    for name, item in zip(("a", "b"), first["stunden"][0]["material"]):
        url = urlsplit(item["url"])
        deck = (target / url.path).parent / parse_qs(url.query)["deck"][0]
        assert deck.read_text() == name
        assert (target / item["pdf"]).read_text() == name
        assert "Privat" not in (target / item["quelle"]).read_text()
    (tmp_path / "a/deck.excalidraw").write_text("neu")
    second = stage()
    assert len(publication.manifest_changes(first, second)["ersetzt"]) == 1
    assert rev != plan.revision(tmp_path)
    (tmp_path / "a/deck.qmd").write_text("Neu")
    third = stage()
    assert len(publication.manifest_changes(second, third)["ersetzt"]) == 1
    script.write_text("b")
    fourth = stage()
    assert len(publication.manifest_changes(third, fourth)["ersetzt"]) == 2
    items[1]["name"] = "a/deck.qmd"
    with pytest.raises(ValueError, match="Doppeltes Ziel"):
        stage()
    assert (target / "viewer/excalideck/app.js").is_file()


def test_fehlende_present_app_wird_vor_dem_schreibzugriff_abgelehnt(tmp_path, monkeypatch):
    from material_ui import deck_routes
    monkeypatch.setattr(deck_routes, "PRESENT_DIST", tmp_path / "fehlt")
    (tmp_path / "deck.excalidraw").write_text('{"elements": []}')
    target = tmp_path / "target"
    target.mkdir()
    sentinel = target / "vorhanden.txt"
    sentinel.write_text("unveraendert")
    manifest = {"stunden": [{"einheit": "u", "material": [{
        "name": "deck.qmd", "kind": "presentation", "html_art": "excalideck",
        "url": "deck.excalidraw"}]}]}

    with pytest.raises(ValueError, match="Present-App nicht gebaut"):
        publication.stage_materials(tmp_path, target, manifest)
    assert sentinel.read_text() == "unveraendert"


def test_deck_enthaelt_keine_notizen(tmp_path):
    from excalideck.generator import generate_deck
    source = tmp_path / "folie.md"
    source.write_text("# Titel\n\n## Folie\n\nÖffentlich\n\n::: {.notes}\nTestnotiz\n:::\n")
    deck = generate_deck(source).read_text()
    assert "Testnotiz" not in deck and "Öffentlich" in deck
