"""Sperren fuer die Material-Konventionen: Agent-Hook und Git-pre-commit.

Beide Wege rufen dieselben Regeln auf wie ``inv konventionen`` und die Editor-Diagnose
(``material_core.conventions``). Es blockieren nur klare Verstoesse (Warnungen); Hinweise zum
Pruefen bleiben dem Menschen ueberlassen.

Aufrufe (stdlib genuegt, daher auch mit ``python3 -I`` lauffaehig):

    conventions_guard.py hook                 # Claude-Code-Hook (PostToolUse Write/Edit), JSON auf stdin
    conventions_guard.py bash-hook            # Claude-Code-Hook (PostToolUse Bash): seit dem letzten
                                              # Aufruf geaenderte Materialdateien pruefen
    conventions_guard.py files --root DIR F…  # Git-pre-commit: F… relativ zu DIR (Repo-Wurzel)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

if __package__ in {None, ""}:  # direkter Aufruf: src/ in den Suchpfad, nicht den Modulordner
    sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != Path(__file__).resolve().parent]
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from material_core.conventions import SKIP_DIRS, check_conventions, check_file_name, position  # noqa: E402

MATERIAL_DIR = "unterricht"
MAX_LINES = 8
# Zeitstempel des letzten Bash-Hooks; build/ ist ignoriert und wird nicht synchronisiert.
BASH_STAMP = Path("build") / ".konventionen-hook-stempel"
# Beim ersten Aufruf ohne Stempel nur juengst geaenderte Dateien pruefen.
FIRST_WINDOW = 600.0


def is_material(path: Path, material_root: Path) -> bool:
    """Liegt ``path`` im Materialbestand (nicht in alt/, build/, kurse/ oder Punktordnern)?"""
    try:
        parts = path.resolve().relative_to(material_root.resolve()).parts
    except ValueError:
        return False
    return not any(part in SKIP_DIRS or part.startswith(".") for part in parts[:-1])


def violations(path: Path) -> list[str]:
    """Klare Verstoesse einer Datei als Zeilen ``pfad:zeile: [regel] titel - detail``."""
    lines: list[str] = []
    findings = [(0, finding) for finding in check_file_name(path)]
    if path.suffix == ".qmd" and path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace")
        findings += [(position(text, finding.offset)[0], finding) for finding in check_conventions(path, text)]
    for line, finding in findings:
        if finding.level == "warning":
            lines.append(f"{path}{f':{line}' if line else ''}: [{finding.code}] {finding.title} – {finding.detail}")
    return lines


def report(lines: list[str], hint: str) -> str:
    shown = lines[:MAX_LINES]
    if len(lines) > MAX_LINES:
        shown.append(f"… und {len(lines) - MAX_LINES} weitere Stelle(n).")
    return "Material-Konventionen verletzt:\n" + "\n".join(shown) + f"\n{hint}\n"


def hook(stdin: str, project_dir: Path) -> tuple[int, str]:
    """Claude-Code-Hook: Exitcode 2 liefert die Meldung an den Agenten zurueck."""
    try:
        payload = json.loads(stdin or "{}")
    except ValueError:
        return 0, ""
    raw = (payload.get("tool_input") or {}).get("file_path")
    if not isinstance(raw, str) or not raw:
        return 0, ""
    path = Path(raw)
    if not path.is_absolute():
        path = project_dir / path
    if not is_material(path, project_dir / MATERIAL_DIR):
        return 0, ""
    lines = violations(path)
    if not lines:
        return 0, ""
    return 2, report(lines, "Bitte in dieser Datei beheben (Regeln: AGENTS.md, „Konventionsprüfung“; Details mit `inv konventionen --pfad <datei>`).")


def changed_material(material_root: Path, since: float) -> list[Path]:
    """Materialdateien (QMD, Hinweisdateien, .typ) unter ``material_root``, geaendert nach ``since``."""
    changed: list[Path] = []
    if not material_root.is_dir():
        return changed
    for directory, subdirectories, filenames in os.walk(material_root):
        subdirectories[:] = sorted(name for name in subdirectories if name not in SKIP_DIRS and not name.startswith("."))
        for filename in filenames:
            if not filename.endswith((".qmd", ".md", ".typ")):
                continue
            path = Path(directory) / filename
            try:
                if path.stat().st_mtime > since:
                    changed.append(path)
            except OSError:
                continue
    return sorted(changed)


def bash_hook(project_dir: Path, now: float | None = None) -> tuple[int, str]:
    """Claude-Code-Hook nach Bash-Befehlen: Aenderungen per sed, Python usw. pruefen.

    Der Write/Edit-Hook sieht nur Dateien, die ueber diese Werkzeuge geschrieben werden. Hier
    werden alle Materialdateien geprueft, die seit dem letzten Bash-Hook geaendert wurden.
    """
    now = time.time() if now is None else now
    stamp = project_dir / BASH_STAMP
    try:
        since = stamp.stat().st_mtime
    except OSError:
        since = now - FIRST_WINDOW
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.touch()
        os.utime(stamp, (now, now))
    except OSError:
        pass
    lines: list[str] = []
    for path in changed_material(project_dir / MATERIAL_DIR, since):
        lines.extend(violations(path))
    if not lines:
        return 0, ""
    return 2, report(lines, "Diese Dateien wurden seit dem letzten Befehl geändert. Bitte die Verstöße beheben "
                            "(Regeln: AGENTS.md, „Konventionsprüfung“; Details mit `inv konventionen --pfad <datei>`).")


def check_files(root: Path, names: list[str]) -> tuple[int, str]:
    """Git-pre-commit: prueft die uebergebenen Dateien relativ zur Repo-Wurzel ``root``."""
    lines: list[str] = []
    for name in names:
        path = root / name
        if path.is_file() and is_material(path, root):
            lines.extend(violations(path))
    if not lines:
        return 0, ""
    return 1, report(lines, "Commit abgebrochen. Verstöße beheben oder bewusst mit `git commit --no-verify` übergehen.")


def main(argv: list[str]) -> int:
    mode = argv[0] if argv else ""
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
    if mode == "hook":
        code, message = hook(sys.stdin.read(), project)
    elif mode == "bash-hook":
        sys.stdin.read()
        code, message = bash_hook(project)
    elif mode == "files" and len(argv) >= 3 and argv[1] == "--root":
        code, message = check_files(Path(argv[2]), argv[3:])
    else:
        print(__doc__, file=sys.stderr)
        return 64
    if message:
        print(message, file=sys.stderr, end="")
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
