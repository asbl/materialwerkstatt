"""Ein gemeinsames Editor-Bundle bauen und versioniert veröffentlichen.

Ablauf für eine Änderung an `src/editor-app/` (offline und online):

    python packages/material-editor/release.py 0.1.1

Das Skript zieht die Versionsnummer an genau einer Stelle hoch, baut das Bundle
und das Wheel und erstellt auf Wunsch ein GitHub-Release mit dem Wheel als Asset.
Danach wird dieselbe Version in `classroom_frontend/pyproject.toml` und
`online-material/requirements.txt` gepinnt (Ausgabe des Skripts). Mit `--no-release`
bleibt alles lokal; `--release` ruft `gh release create` auf.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "packages" / "material-editor"
SOURCE = ROOT / "src" / "material_editor"
VERSION_FILE = SOURCE / "VERSION"
PYPROJECT = PACKAGE / "pyproject.toml"
EDITOR_PACKAGE = ROOT / "src" / "editor-app" / "package.json"
REPO = "asbl/materialwerkstatt"


def bump(version: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit("Version muss X.Y.Z sein.")
    VERSION_FILE.write_text(version + "\n", encoding="utf-8")
    text = PYPROJECT.read_text(encoding="utf-8")
    text, count = re.subn(r'^version = "\d+\.\d+\.\d+"$', f'version = "{version}"', text, count=1, flags=re.M)
    assert count == 1
    PYPROJECT.write_text(text, encoding="utf-8")
    data = json.loads(EDITOR_PACKAGE.read_text(encoding="utf-8"))
    data["version"] = version
    EDITOR_PACKAGE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(*args: str) -> None:
    subprocess.run(args, cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Neue Version X.Y.Z")
    parser.add_argument("--no-release", action="store_true", help="Nur lokal bauen, kein GitHub-Release")
    parser.add_argument("--release", action="store_true", help="GitHub-Release mit Wheel erstellen")
    args = parser.parse_args()
    version = args.version
    bump(version)
    run("npm", "--prefix", str(ROOT / "src" / "editor-app"), "ci")
    run("npm", "--prefix", str(ROOT / "src" / "editor-app"), "run", "build")
    dist = PACKAGE / "dist"
    dist.mkdir(exist_ok=True)
    wheel = dist / f"material_editor-{version}-py3-none-any.whl"
    if wheel.exists():
        wheel.unlink()
    run(sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
        "--wheel-dir", str(dist), str(PACKAGE))
    if not wheel.is_file():
        raise SystemExit(f"Wheel fehlt: {wheel}")
    url = f"https://github.com/{REPO}/releases/download/editor-v{version}/{wheel.name}"
    print(f"Bundle: {SOURCE / 'static' / 'editor.bundle.js'}")
    print(f"Wheel:  {wheel}")
    print(f"Pin in classroom_frontend/pyproject.toml und online-material/requirements.txt:")
    print(f"material-editor @ {url}")
    if args.release:
        run("gh", "release", "create", f"editor-v{version}", str(wheel),
            "--title", f"Editor-Bundle {version}")


if __name__ == "__main__":
    main()
