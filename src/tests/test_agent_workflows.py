"""Hilfen fuer wiederkehrende Ablaeufe: Bash-Hook der Konventionen, Zielblock-Regel, Vorschau, Shortcut-Katalog."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from material_core.conventions import check_conventions
from material_core.conventions_guard import bash_hook, changed_material

HEADER = '---\ntitle: "Potenzen"\n---\n\n'
GUARD = Path(__file__).resolve().parents[1] / "material_core" / "conventions_guard.py"


def test_goals_block_is_a_hint_on_worksheets_only():
    for body in ("## Deine Ziele\n\n- Ich kann ...\n", "**Deine Ziele:** Ich kann ...\n"):
        findings = check_conventions("unterricht/m/ab_x.qmd", HEADER + body)
        assert [(f.code, f.level) for f in findings] == [("zielblock", "info")]
    assert check_conventions("unterricht/m/ab_x-loesung.qmd", HEADER + "## Deine Ziele\n") == []
    assert check_conventions("unterricht/m/klausur.qmd", HEADER + "## Deine Ziele\n") == []
    assert check_conventions("unterricht/m/ab_x.qmd", HEADER + "Erreichst du deine Ziele?\n") == []


def _material(tmp_path, name, text, mtime):
    path = tmp_path / "unterricht" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


def test_bash_hook_reports_only_files_changed_since_last_call(tmp_path):
    now = time.time()
    _material(tmp_path, "m/ab_alt.qmd", HEADER + "## 1 · Alt\n", now - 3600)
    _material(tmp_path, "m/alt/ab_skip.qmd", HEADER + "## 1 · Skip\n", now)
    neu = _material(tmp_path, "m/ab_neu.qmd", HEADER + "## 1 · Neu\n", now)

    code, message = bash_hook(tmp_path, now=now)
    assert code == 2 and "ab_neu.qmd:5" in message and "ab_alt" not in message and "ab_skip" not in message
    # Zweiter Aufruf ohne neue Aenderung: nichts zu melden.
    assert bash_hook(tmp_path, now=now + 30) == (0, "")
    # Datei korrigiert und erneut geaendert: sauber.
    neu.write_text(HEADER + "## 1 Neu\n", encoding="utf-8")
    os.utime(neu, (now + 40, now + 40))
    assert bash_hook(tmp_path, now=now + 50) == (0, "")


def test_bash_hook_cli_uses_project_dir_and_ignores_stdin(tmp_path):
    _material(tmp_path, "m/ab_x.qmd", HEADER + "## 1 · Titel\n", time.time())
    result = subprocess.run([sys.executable, "-I", str(GUARD), "bash-hook"], input=json.dumps({"tool_input": {}}),
                            capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)})
    assert result.returncode == 2 and "ueberschrift-trenner" in result.stderr
    assert (tmp_path / "build" / ".konventionen-hook-stempel").is_file()


def test_changed_material_without_material_dir_is_empty(tmp_path):
    assert changed_material(tmp_path / "unterricht", 0) == []


# --- agent_tasks: reine Hilfsfunktionen -------------------------------------------------------

agent_tasks = pytest.importorskip("agent_tasks")


def test_parse_seiten():
    assert agent_tasks._parse_seiten("", 3) == [1, 2, 3]
    assert agent_tasks._parse_seiten("3, 1-2", 4) == [1, 2, 3]
    with pytest.raises(SystemExit):
        agent_tasks._parse_seiten("5", 4)


def test_catalog_sections_skip_code_fences_and_collect_marker_examples():
    text = (
        "# Titel\n\nEinleitung\n\n## Punktefeld\n\n```markdown\n## kein Abschnitt\n"
        "[Modell punktefeld | zeilen=3]\n[Modell punktefeld | zeilen=4]\n```\n\n"
        "## Graphen\n\n[Koordinatensystem | x=-1..1]\n[Link](https://example.org)\n"
    )
    teile = agent_tasks.abschnitte(text, Path("x.md"))
    assert [teil.titel for teil in teile] == ["Titel", "Punktefeld", "Graphen"]
    assert agent_tasks.marker(teile[1].text) == ["[Modell punktefeld | zeilen=3]"]
    assert agent_tasks.marker(teile[2].text) == ["[Koordinatensystem | x=-1..1]"]
