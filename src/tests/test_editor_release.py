import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_release_pfade_und_versionssprung(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("editor_release", ROOT / "packages/material-editor/release.py")
    release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)
    assert release.VERSION_FILE.is_file()
    assert (release.SOURCE / "static" / "editor.bundle.js").is_file()
    for name in ("VERSION_FILE", "PYPROJECT", "EDITOR_PACKAGE"):
        copy = tmp_path / name
        copy.write_text(getattr(release, name).read_text(encoding="utf-8"), encoding="utf-8")
        monkeypatch.setattr(release, name, copy)
    release.bump("9.8.7")
    for name in ("VERSION_FILE", "PYPROJECT", "EDITOR_PACKAGE"):
        assert "9.8.7" in getattr(release, name).read_text(encoding="utf-8")
