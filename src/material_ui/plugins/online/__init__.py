"""Online-Material (Phase 1): Veröffentlichung vergangener, gehakter Stunden.

Routen (alle unter /api/plugins/online-material/):
  GET  preview?klasse=05    publish-fähige Stunden mit Material-/Set-Status (Vorschau)
  POST build   {klasse}     Manifest + PDFs nach build/online/<klasse>/ schreiben
  POST publish {klasse, dry_run}  per rsync auf den Server (OM_PUBLISH_TARGET); dry_run ist Default

Veröffentlichungsregel und Manifest-Format: publication.py bzw. Plan-Doku
materialwerkstatt/docs/online-material-eigener-server-plan.md Abschnitt 3.
"""

from __future__ import annotations

import os
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

# Blueprints werden ohne url_prefix registriert; jedes Plugin trägt seinen Pfad selbst
# (vgl. context.PluginContext.register_routes).
API = "/api/plugins/online-material"


def _normalize_klasse(value):
    """'05' oder 'klasse-05' -> 'klasse-05'; leer -> None (alle Klassen)."""
    value = (value or "").strip()
    if not value:
        return None
    return value if value.startswith("klasse-") else "klasse-" + value


def register(ctx) -> None:
    from flask import Blueprint, request

    from material_core.lernstand import pdf_path
    from material_ui.errors import InvalidInput
    from material_ui.metadata import read_metadata
    from material_ui.plugins.online import publication

    service = ctx.unit_service
    root = ctx.config.root
    bp = Blueprint("online_material", __name__)

    def _entries(klasse):
        sources = service.documents.qmd_sources() if service.documents is not None else None
        entries = []
        for unit in service.scheduled_units():
            if klasse and unit.get("klasse") != klasse:
                continue
            folder = service.folder(unit["path"])
            materials = service.completion_materials(folder, sources)
            meta = {}
            for name in materials:
                path = folder / name
                entry = service.material_entry(folder, path) or {}
                try:
                    metadata = read_metadata(path.read_text(encoding="utf-8"))
                except (OSError, ValueError, UnicodeError):
                    metadata = {}
                pdf = pdf_path(path, root)
                pdf_rel = pdf.relative_to(root).as_posix() if pdf.is_file() else None
                online = metadata.get("online") is True       # nur bereinigte Versionen dürfen ins Netz
                lizenz = metadata.get("lizenz")
                online_datei = metadata.get("online_datei")
                if not publication.online_datei_ok(online_datei) or not (root / str(online_datei).strip()).is_file():
                    online_datei = None
                lizenz_meta = {"online": online, "lizenz": lizenz, "pdf": pdf_rel, "online_datei": online_datei}
                meta[name] = {
                    "titel": entry.get("title") or name,
                    "online": online,
                    # Auszuliefernde Datei: bei nicht freier Lizenz nur die bereinigte online_datei.
                    "pdf": publication.ausliefer_pdf(lizenz_meta),
                    "pdf_quelle": pdf_rel,
                    "lizenz": str(lizenz or ""),
                    "online_datei": online_datei,
                    "lizenz_gesperrt": publication.lizenz_gesperrt(lizenz_meta),
                }
            entries.append({"unit": unit, "materials": materials, "material_meta": meta})
        return entries

    def _lesson_ends(today):
        try:
            calendar = ctx.service("calendar")
            raw = calendar.events("2020-08-01", today + "T23:59:59")
            events = raw.get("events") if isinstance(raw, dict) else raw
        except Exception:
            events = []
        return publication.lesson_ends(events)

    def _payload(klasse):
        today = date.today().isoformat()
        entries = _entries(klasse)
        candidates = publication.collect_candidates(entries, today, klasse)
        ends = _lesson_ends(today)
        sets = {e["unit"]["path"]: publication.load_sets(service.folder(e["unit"]["path"])) for e in entries}
        foerder_ids = sorted({fid for c in candidates for fid in (c.get("online") or {}).get("foerder", [])})
        angebote = publication.find_angebote(root, foerder_ids)
        for angebot in angebote.values():
            if angebot.get("quelle"):
                pdf = pdf_path(Path(angebot["quelle"]), root)
                angebot["pdf"] = pdf.relative_to(root).as_posix() if pdf.is_file() else None
        generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest = publication.build_manifest(klasse or "alle", candidates, ends, sets, angebote, generated)
        for stunde, c in zip(manifest["stunden"], candidates):
            stunde["einheit_titel"] = c["titel"]
        return today, entries, candidates, manifest

    def _lizenz_gesperrt(candidates):
        return sorted({f"{c['einheit']}:{m['name']}" for c in candidates for m in c["materials"] if m.get("lizenz_gesperrt")})

    def _publish_ziel():
        """Ist ein Übertragungsziel eingerichtet? Nur als Kennzeichen — Adresse und Schlüssel bleiben im Server."""
        https = bool(os.environ.get("OM_PUBLISH_URL") and os.environ.get("OM_PUBLISH_KEY"))
        rsync = bool(os.environ.get("OM_PUBLISH_TARGET"))
        return {"https": https, "rsync": rsync, "bereit": https or rsync}

    @bp.get(f"{API}/preview")
    def preview():
        klasse = _normalize_klasse(request.args.get("klasse", ""))
        today, entries, candidates, manifest = _payload(klasse)
        return {
            "klasse": klasse or "alle", "today": today, "schema": publication.SCHEMA,
            "count": len(candidates), "stunden": manifest["stunden"],
            "not_online": sorted({m["name"] for c in candidates for m in c["materials"] if not m["online"]}),
            "missing_pdf": sorted({m["name"] for c in candidates for m in c["materials"] if m["online"] and not m["pdf"]}),
            "lizenz_gesperrt": _lizenz_gesperrt(candidates),
            # Vergangene Stunden ohne Häkchen: nennen, was als Nächstes zu tun ist.
            "wartet": publication.collect_blocked(entries, today, klasse),
            "ziel": _publish_ziel(),
        }

    @bp.post(f"{API}/build")
    def build():
        payload = request.get_json(force=True)
        if not isinstance(payload, dict):
            raise InvalidInput("JSON-Body fehlt.")
        klasse = _normalize_klasse(payload.get("klasse"))
        today, entries, candidates, manifest = _payload(klasse)
        gesperrt = _lizenz_gesperrt(candidates)
        if gesperrt:
            raise InvalidInput(
                "Publish gesperrt — Lizenz nicht frei (erlaubt: eigen/cc0/ofl) und keine bereinigte "
                "online_datei im QMD-Frontmatter: " + ", ".join(gesperrt))
        target = root / "build/online" / (klasse or "alle")
        copied = publication.stage_materials(root, target, manifest)
        return {"target": target.relative_to(root).as_posix(), "stunden": len(manifest["stunden"]),
                "pdfs": copied, "manifest": manifest}

    @bp.post(f"{API}/publish")
    def publish():
        payload = request.get_json(force=True)
        if not isinstance(payload, dict):
            raise InvalidInput("JSON-Body fehlt.")
        klasse = _normalize_klasse(payload.get("klasse"))
        if not klasse:
            raise InvalidInput("klasse fehlt (z. B. 05).")
        dry_run = payload.get("dry_run", True) is not False
        src = root / "build/online" / klasse
        if not (src / "manifest.json").is_file():
            raise InvalidInput("Kein Build vorhanden — zuerst /build aufrufen.")
        # Bevorzugt: HTTPS-POST ans Server-API (OM_PUBLISH_URL + OM_PUBLISH_KEY); sonst rsync.
        publish_url = os.environ.get("OM_PUBLISH_URL", "").rstrip("/")
        publish_key = os.environ.get("OM_PUBLISH_KEY", "")
        if publish_url and publish_key:
            if dry_run:
                return {"dry_run": True, "url": f"{publish_url}/api/publish?klasse={klasse}",
                        "method": "POST application/zip (Roh-Body), Bearer OM_PUBLISH_KEY"}
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
                tmp.write(publication.make_package(src))
                tmp_path = tmp.name
            try:
                response = subprocess.run(
                    ["curl", "-sS", "-X", "POST", "-H", f"Authorization: Bearer {publish_key}",
                     "-H", "Content-Type: application/zip", "--data-binary", f"@{tmp_path}",
                     "--max-time", "600", f"{publish_url}/api/publish?klasse={klasse}"],
                    capture_output=True, text=True, check=True)
            finally:
                os.unlink(tmp_path)
            return {"dry_run": False, "url": publish_url, "response": response.stdout.strip()}
        target_env = os.environ.get("OM_PUBLISH_TARGET", "")
        command = ["rsync", "-a", "--delete", str(src) + "/", target_env or "<OM_PUBLISH_TARGET>"]
        if dry_run or not target_env:
            return {"dry_run": True, "command": " ".join(command),
                    "hinweis": "OM_PUBLISH_URL+OM_PUBLISH_KEY (HTTPS) oder OM_PUBLISH_TARGET (rsync, z. B. andreas@169.58.201.195:/srv/online-material/html/) setzen und dry_run:false für echtes Publish."}
        subprocess.run(command, check=True)
        return {"dry_run": False, "published": target_env, "from": src.relative_to(root).as_posix()}

    ctx.register_routes(bp)
