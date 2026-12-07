from material_ui.app import create_app
from material_ui.config import AppConfig


def start(root):
    app = create_app(config=AppConfig(root))
    return app.extensions["material_runtime"]


def entries(runtime):
    return {entry["path"]: entry for entry in runtime.services.documents.qmd_entries_cached()}


def test_restart_reuses_unchanged_entries_and_rereads_changed_ones(tmp_path, monkeypatch):
    (tmp_path / "a.qmd").write_text("---\ntitle: Alt\n---\n")
    (tmp_path / "b.qmd").write_text("---\ntitle: Bleibt\ntags: [x]\n---\n")
    first = start(tmp_path)
    before = entries(first)
    first.close()

    (tmp_path / "a.qmd").write_text("---\ntitle: Neuer Titel\n---\n")
    (tmp_path / "build/pdf").mkdir(parents=True)
    (tmp_path / "build/pdf/b.pdf").write_bytes(b"%PDF")
    second = start(tmp_path)
    parsed = []
    catalog = second.services.documents.catalog
    original = catalog.metadata
    monkeypatch.setattr(catalog, "metadata", lambda path: parsed.append(path.name) or original(path))
    after = entries(second)
    second.close()

    assert parsed == ["a.qmd"]
    assert after["a.qmd"]["title"] == "Neuer Titel"
    assert after["b.qmd"] == {**before["b.qmd"], "pdf": "build/pdf/b.pdf"}


def test_damaged_or_outdated_cache_is_rebuilt(tmp_path):
    (tmp_path / "a.qmd").write_text("---\ntitle: Blatt\n---\n")
    cache = tmp_path / ".material-ui/index-cache.json"
    cache.parent.mkdir()
    for content in ("{kaputt", '{"version": "alt", "entries": {}, "meta": {}}', "[]"):
        cache.write_text(content)
        runtime = start(tmp_path)
        assert entries(runtime)["a.qmd"]["title"] == "Blatt"
        runtime.close()
        assert "Blatt" in cache.read_text()
