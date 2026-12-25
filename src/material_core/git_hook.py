#!/usr/bin/env python3
# Von `inv konventionen-hook` erzeugt.
"""Git-pre-commit des Materialbestands: prueft nur die Dateien dieses Commits.

`inv konventionen-hook` kopiert diese Datei unveraendert nach `.git/hooks/pre-commit`. Sie
enthaelt keine rechnerspezifischen Pfade: Programm und Python werden bei jedem Commit gesucht,
weil Arbeitsbereiche zwischen Rechnern synchronisiert werden und Programme umziehen.
Umgehen bewusst mit `git commit --no-verify`. Nur Standardbibliothek.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

GUARD = Path("src/material_core/conventions_guard.py")
SHORTCUT_TEST = Path("src/tests/test_no_raw_latex_shortcuts.py")
PACKAGE = Path("/usr/share/material-ui")
CHUNK = 500


def xdg(variable, fallback):
    return Path(os.environ.get(variable) or Path.home() / fallback)


def find_code(root):
    """Programmverzeichnis zum Repo: es selbst, sein Eintrag in workspace.json oder das Paket."""
    config = xdg("XDG_CONFIG_HOME", ".config") / "material-ui" / "workspace.json"
    try:
        entries = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        entries = {}
    for home in (root, *root.parents):
        if (home / GUARD).is_file():
            return home
        for code, workspace in entries.items():
            if Path(workspace) == home and (Path(code) / GUARD).is_file():
                return Path(code)
    return PACKAGE if (PACKAGE / GUARD).is_file() else None


def find_python(code):
    """Erstes Python, das die Pakete der Material-Umgebung hat."""
    prefix = os.environ.get("MATERIAL_UI_PREFIX") or xdg("XDG_DATA_HOME", ".local/share") / "material-ui"
    candidates = (os.environ.get("MATERIAL_UI_PYTHON"), Path(prefix) / "venv/bin/python",
                  code / ".venv/bin/python", sys.executable)
    for python in candidates:
        if python and Path(python).is_file():
            probe = subprocess.run([str(python), "-I", "-c", "import ruamel.yaml, material_renderer"], capture_output=True)
            if probe.returncode == 0:
                return str(python)
    return None


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def find_workspace(root):
    """Inhaltsordner zum Repo: der Ordner mit unterricht/ und tasks.py oberhalb der Repo-Wurzel."""
    for home in (root, *root.parents):
        if (home / "unterricht").is_dir() and (home / "tasks.py").is_file():
            return home
    return None


def main():
    names = [os.fsdecode(name) for name in
             git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split(b"\0") if name]
    if not names:
        return 0
    root = Path(os.fsdecode(git("rev-parse", "--show-toplevel")).rstrip("\n"))
    code = find_code(root)
    python = code and find_python(code)
    if not python:
        missing = "Python mit ruamel.yaml und material-renderer" if code else "Material-UI zu diesem Ordner (Einstellungen, Reiter Ordner)"
        print(f"Konventionspruefung nicht moeglich: {missing} nicht gefunden.\n"
              "Commit abgebrochen; bewusst ohne Pruefung mit `git commit --no-verify`.", file=sys.stderr)
        return 1
    results = [subprocess.run([python, "-I", str(code / GUARD), "files", "--root", str(root),
                               *names[start:start + CHUNK]]).returncode
               for start in range(0, len(names), CHUNK)]
    # Rohes LaTeX statt Shortcut: nur wenn dieser Commit Material anfasst, und
    # gegen die Basislinie im Inhaltsordner (nicht pro Datei, weil die Zahl dort steht).
    workspace = find_workspace(root)
    if workspace and (code / SHORTCUT_TEST).is_file() and any(name.endswith(".qmd") for name in names):
        results.append(subprocess.run([python, "-I", str(code / SHORTCUT_TEST), "--check"],
                                      cwd=workspace).returncode)
    return 1 if any(results) else 0


if __name__ == "__main__":
    sys.exit(main())
