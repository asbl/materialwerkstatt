"""Vergleich und Übertragung eines vorbereiteten Klassenpakets."""

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from werkzeug.exceptions import Conflict

from material_ui.errors import InvalidInput
from material_ui.plugins.online import publication

PREVIOUS_HEADER = "X-Material-Previous"
CHANGED = "Der Online-Stand wurde geändert oder eine Veröffentlichung läuft bereits. Veröffentlichung erneut prüfen."
RSYNC_GUARD = """
set -eu
webroot=$1
klasse=$2
expected=$3
shift 3
exec 9<"$webroot"
if ! flock -n 9; then
    echo MATERIAL_PUBLISH_CONFLICT >&2
    exit 42
fi
manifest="$webroot/$klasse/manifest.json"
actual=-
if [ -e "$manifest" ]; then
    actual=$(sha256sum < "$manifest")
    actual=${actual%% *}
fi
if [ "$expected" != "$actual" ]; then
    echo MATERIAL_PUBLISH_CONFLICT >&2
    exit 42
fi
exec "$@"
"""


def target_for(klasse):
    url = os.environ.get("OM_PUBLISH_URL", "").rstrip("/")
    key = os.environ.get("OM_PUBLISH_KEY", "")
    if url and key:
        if not url.startswith("https://"):
            raise InvalidInput("OM_PUBLISH_URL muss HTTPS verwenden.")
        return "https", url, key
    target = os.environ.get("OM_PUBLISH_TARGET", "")
    if target:
        if target.startswith("rsync://") or re.match(r"(?:\[[^]]+\]|[^/:]+)::", target):
            raise InvalidInput("Für rsync ist ein lokales Ziel oder ein Ziel über SSH erforderlich.")
        base = target.rstrip("/")
        if base.endswith(f"/{klasse}"):
            base = base.rsplit("/", 1)[0]
        elif base.rsplit("/", 1)[-1].startswith("klasse-"):
            raise InvalidInput("Das rsync-Ziel zeigt auf einen anderen Klassenordner.")
        return "rsync", base + "/", ""
    return "", "", ""


def accepts_teacher_decks(klasse):
    """Nimmt der Classroom-Server Lösungsdecks für Lehrkräfte an? Ohne Antwort: nein.

    Ältere Server lehnten sonst das ganze Paket ab; ein statischer Webroot (rsync) kann sie nicht schützen."""
    url = os.environ.get("OM_PUBLISH_URL", "").rstrip("/")
    key = os.environ.get("OM_PUBLISH_KEY", "")
    if not (url.startswith("https://") and key):
        return False
    try:
        response = httpx.get(f"{url}/api/publish", params={"klasse": klasse},
                             headers={"Authorization": f"Bearer {key}", "Cache-Control": "no-cache"}, timeout=20)
    except httpx.HTTPError:
        return False
    return "teacher-decks" in response.headers.get("X-Material-Features", "")


def published_manifest(target, klasse):
    transport, address, key = target
    try:
        if transport == "https":
            response = httpx.get(
                f"{address}/api/publish", params={"klasse": klasse},
                headers={"Authorization": f"Bearer {key}", "Cache-Control": "no-cache"}, timeout=20,
            )
            previous = response.headers.get(PREVIOUS_HEADER)
            if response.status_code == 404 and previous == "-":
                return {}, "-"
            response.raise_for_status()
            content = response.content
            if previous != hashlib.sha256(content).hexdigest():
                raise ValueError("Classroom-Revision fehlt oder passt nicht zum Manifest")
        elif transport == "rsync":
            with TemporaryDirectory() as folder:
                subprocess.run(
                    ["rsync", "--relative", "--ignore-missing-args", "--", f"{address}./{klasse}/manifest.json", folder + "/"],
                    check=True, capture_output=True, timeout=30,
                )
                path = Path(folder) / klasse / "manifest.json"
                if not path.is_file():
                    return {}, "-"
                content = path.read_bytes()
        else:
            return {}, "-"
        manifest = json.loads(content)
        if (not isinstance(manifest, dict) or manifest.get("schema") != publication.SCHEMA
                or manifest.get("klasse", klasse) != klasse or not isinstance(manifest.get("stunden"), list)):
            raise ValueError("Ungültiges Klassenmanifest")
        return manifest, hashlib.sha256(content).hexdigest()
    except (httpx.HTTPError, OSError, ValueError, subprocess.SubprocessError) as error:
        raise InvalidInput("Der veröffentlichte Klassenstand konnte nicht geladen werden. Vorschau erneut laden.") from error


def revision(src, target, expected, without_apps, release_date):
    transport, address, _ = target
    digest = hashlib.sha256()
    digest.update(json.dumps([src.name, transport, address, expected, without_apps, release_date]).encode())
    for path in sorted(path for path in src.rglob("*") if path.is_file()):
        digest.update(json.dumps([path.relative_to(src).as_posix(), publication.file_hash(path)]).encode())
    return digest.hexdigest()


def _rsync_command(src, address, expected):
    args = ["-a", "--checksum", "--delay-updates", "--delete-delay"]
    remote = re.match(r"^(?:[^/:]+@)?(?:\[[^]]+\]|[^/:]+):(.*)$", address)
    if remote:
        guard = shlex.join(["sh", "-c", RSYNC_GUARD, "sh", remote[1], src.name, expected, "rsync"])
        command = ["rsync", f"--rsync-path={guard}", *args]
    else:
        command = ["sh", "-c", RSYNC_GUARD, "sh", str(Path(address).resolve()), src.name, expected, "rsync", *args]
    return [*command, "--", str(src) + "/", f"{address}{src.name}/"]


def _rsync_mit_stundenkennungen(src, target, expected):
    previous, actual = published_manifest(target, src.name)
    if expected != actual:
        raise Conflict(CHANGED)
    manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    alt, neu = defaultdict(list), defaultdict(list)
    for daten, slots in ((previous, alt), (manifest, neu)):
        for stunde in daten.get("stunden", []):
            slots[stunde.get("datum"), stunde.get("einheit")].append(stunde)
    geaendert = False
    for slot, stunden in neu.items():
        if not slot[1] or len(stunden) != 1 or len(alt[slot]) != 1:
            continue
        stunde, vorher = stunden[0], alt[slot][0]
        aliasse = [*stunde.get("id_alt", []), vorher.get("id"), *vorher.get("id_alt", [])]
        aliasse = list(dict.fromkeys(k for k in aliasse if k and k != stunde.get("id")))
        if aliasse and aliasse != stunde.get("id_alt"):
            stunde["id_alt"] = aliasse
            geaendert = True
    address = target[1]
    if not geaendert:
        subprocess.run(_rsync_command(src, address, expected), check=True, capture_output=True, timeout=600)
        return
    # Dateien für die bestätigte Vorschau bleiben unverändert. Nur das Versandmanifest bekommt Aliasse.
    with TemporaryDirectory(prefix=".online-rsync-", dir=src.parent) as folder:
        stage = Path(folder) / src.name
        shutil.copytree(src, stage, copy_function=os.link)
        pfad = stage / "manifest.json"
        pfad.unlink()
        pfad.write_text(json.dumps(manifest, ensure_ascii=False) + "\n", encoding="utf-8")
        subprocess.run(_rsync_command(stage, address, expected), check=True, capture_output=True, timeout=600)


def upload(src, target, without_apps, expected):
    transport, address, key = target
    try:
        if transport == "https":
            response = httpx.put(
                f"{address}/api/publish", params={"klasse": src.name},
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/zip", PREVIOUS_HEADER: expected},
                content=publication.make_package(src, ohne_uebungen=without_apps),
                timeout=httpx.Timeout(600, connect=20),
            )
            response.raise_for_status()
            result = {"dry_run": False, "url": address, "response": response.text.strip()}
            try:
                report = response.json()
            except ValueError:
                report = None
            if isinstance(report, dict) and re.fullmatch(r"[a-f0-9]{64}", str(report.get("release_id"))):
                result["release_id"] = report["release_id"]
            return result
        _rsync_mit_stundenkennungen(src, target, expected)
        return {"dry_run": False, "published": f"{address}{src.name}/"}
    except httpx.HTTPStatusError as error:
        if error.response.status_code in (409, 412):
            raise Conflict(CHANGED) from error
        if error.response.status_code == 405:
            raise InvalidInput("Der Online-Server unterstützt die gesicherte Veröffentlichung noch nicht. Server aktualisieren.") from error
        raise InvalidInput(f"Die Übertragung ist fehlgeschlagen (HTTP {error.response.status_code}).") from error
    except subprocess.CalledProcessError as error:
        if b"MATERIAL_PUBLISH_CONFLICT" in (error.stderr or b""):
            raise Conflict(CHANGED) from error
        raise InvalidInput("Die Übertragung ist fehlgeschlagen. rsync-Ziel und Sperrdatei prüfen.") from error
    except (httpx.RequestError, OSError, subprocess.SubprocessError) as error:
        raise InvalidInput("Die Übertragung ist fehlgeschlagen. Ziel prüfen und Vorschau erneut laden.") from error
