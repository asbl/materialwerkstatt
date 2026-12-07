from pathlib import Path

import pytest

from course_sync.main import main
from material_ui.config import AppConfig
from material_ui.errors import InvalidInput


def test_remote_workspace_keeps_local_courses_out_of_the_editor(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIAL_HOME", str(tmp_path))
    monkeypatch.delenv("KURSRAUM_SYNC_URL", raising=False)
    course = tmp_path / "unterricht" / "kurse" / "oop"
    course.mkdir(parents=True)
    (course / "index.mdx").write_text("# Lokal", encoding="utf-8")
    (tmp_path / "kurs-alias").symlink_to(course, target_is_directory=True)
    (tmp_path / ".env").write_text("KURSRAUM_SYNC_URL=https://kursraum.example.org\n", encoding="utf-8")

    config = AppConfig(tmp_path)
    for path in ("unterricht/kurse/oop/index.mdx", "kurs-alias/index.mdx", "unterricht/kurse"):
        assert not config.is_visible(tmp_path / path)
        with pytest.raises(InvalidInput, match="Kursserver"):
            config.safe_path(path)
    assert config.safe_path("unterricht/informatik") == tmp_path / "unterricht" / "informatik"
    with pytest.raises(SystemExit, match="Serverkurse"):
        main()


def test_independent_workspace_can_still_edit_courses(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIAL_HOME", str(tmp_path))
    monkeypatch.setenv("KURSRAUM_SYNC_URL", "https://kursraum.example.org")
    offline_workspace = tmp_path / "anderer-arbeitsbereich"
    offline_workspace.mkdir()
    local_config = AppConfig(offline_workspace)
    source = "unterricht/kurse/oop/index.mdx"
    assert local_config.safe_path(source) == offline_workspace / Path(source)
