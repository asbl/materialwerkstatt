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
    from material_ui.units import is_exam_name

    service = ctx.unit_service
    root = ctx.config.root
    bp = Blueprint("online_material", __name__)

    def _uebungen_service():
        """Plugin @uebungen (Lernapps-Katalog) oder None, wenn es nicht geladen ist."""
        try:
            return ctx.service("uebungen")
        except LookupError:
            return None

    def _pdf_rel(path):
        pdf = pdf_path(path, root)
        return pdf.relative_to(root).as_posix() if pdf.is_file() else None

    def _read_meta(path):
        try:
            return read_metadata(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            return {}

    def _klausur(path, entry):
        """Harte Sperre: als Klausur erkannte Dateien (Erkennung der Materialwerkstatt) und alles, was
        nach Klausur heißt, gehen nie online. Nicht der Titel: „Das kann ich vor Klassenarbeit 2“ ist Vorbereitung."""
        return bool(entry.get("exam")) or is_exam_name(path.stem)

    def _loesung(folder, path, metadata, worksheet_title):
        """Lösung zum Arbeitsblatt (Frontmatter `loesung:`), nur wenn sie selbst `online: true` trägt."""
        name = metadata.get("loesung")
        if not isinstance(name, str) or not name.strip():
            return None
        candidate = (path.parent / name.strip()).resolve()
        if not candidate.is_file() or not candidate.is_relative_to(folder.resolve()) or candidate.suffix != ".qmd":
            return None
        meta = _read_meta(candidate)
        if meta.get("online") is not True or is_exam_name(candidate.stem):
            return None
        lizenz_meta = {"online": True, "lizenz": meta.get("lizenz"), "pdf": _pdf_rel(candidate),
                       "online_datei": meta.get("online_datei") if publication.online_datei_ok(meta.get("online_datei")) else None}
        pdf = publication.ausliefer_pdf(lizenz_meta)
        return {"name": candidate.relative_to(folder.resolve()).as_posix(), "pdf": pdf, "lizenz": str(meta.get("lizenz") or ""),
                "titel": worksheet_title}

    def _entries(klasse):
        sources = service.documents.qmd_sources() if service.documents is not None else None
        uebungen = _uebungen_service()
        entries = []
        for unit in service.scheduled_units():
            if klasse and unit.get("klasse") != klasse:
                continue
            folder = service.folder(unit["path"])
            materials = service.completion_materials(folder, sources)
            meta = {}
            fehler = []
            for name in materials:
                path = folder / name
                entry = service.material_entry(folder, path) or {}
                metadata = _read_meta(path)
                pdf_rel = _pdf_rel(path)
                online = metadata.get("online") is True       # nur bereinigte Versionen dürfen ins Netz
                lizenz = metadata.get("lizenz")
                online_datei = metadata.get("online_datei")
                if not publication.online_datei_ok(online_datei) or not (root / str(online_datei).strip()).is_file():
                    online_datei = None
                lizenz_meta = {"online": online, "lizenz": lizenz, "pdf": pdf_rel, "online_datei": online_datei}
                titel = entry.get("title") or name
                sets, set_fehler = ([], [])
                if uebungen is not None and online:
                    sets, set_fehler = uebungen.aus_frontmatter(metadata, f"{unit['path']}/{name}", Path(name).stem)
                elif metadata.get("uebungen"):
                    set_fehler = [f"{unit['path']}/{name}: Übungen angegeben, aber das Plugin „uebungen“ ist nicht geladen"]
                fehler.extend(set_fehler)
                meta[name] = {
                    "titel": titel,
                    "online": online,
                    # Auszuliefernde Datei: bei nicht freier Lizenz nur die bereinigte online_datei.
                    "pdf": publication.ausliefer_pdf(lizenz_meta),
                    "pdf_quelle": pdf_rel,
                    "lizenz": str(lizenz or ""),
                    "online_datei": online_datei,
                    "lizenz_gesperrt": publication.lizenz_gesperrt(lizenz_meta),
                    "klausur": _klausur(path, entry),
                    "loesung": _loesung(folder, path, metadata, titel) if online else None,
                    "uebungen": sets,
                }
            unit_sets = []
            if uebungen is not None:
                pflicht = ((unit.get("data") or {}).get("online") or {}).get("pflicht") or []
                unit_sets, unit_fehler = uebungen.aus_einheit(folder, pflicht)
                fehler.extend(unit_fehler)
            entries.append({"unit": unit, "materials": materials, "material_meta": meta,
                            "sets": unit_sets, "fehler": fehler})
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
        uebungen = _uebungen_service()
        if uebungen is not None:
            sets = {e["unit"]["path"]: e["sets"] for e in entries}
            klasse_dir = klasse or "alle"
            url_for = lambda s, datum: uebungen.url(s, klasse_dir, datum)  # noqa: E731
        else:
            sets = {e["unit"]["path"]: publication.load_sets(service.folder(e["unit"]["path"])) for e in entries}
            url_for = None
        foerder_ids = sorted({fid for c in candidates for fid in (c.get("online") or {}).get("foerder", [])})
        angebote = publication.find_angebote(root, foerder_ids)
        for angebot in angebote.values():
            if angebot.get("quelle"):
                pdf = pdf_path(Path(angebot["quelle"]), root)
                angebot["pdf"] = pdf.relative_to(root).as_posix() if pdf.is_file() else None
        generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest = publication.build_manifest(klasse or "alle", candidates, ends, sets, angebote, generated, url_for)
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
            "klausur_gesperrt": sorted({m["name"] for c in candidates for m in c["materials"] if m.get("klausur")}),
            "uebungen_fehler": sorted({f for e in entries for f in e["fehler"]}),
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
        uebungen = _uebungen_service()
        apps = {}
        if uebungen is not None:
            for e in entries:
                for s in e["sets"] + [x for m in e["material_meta"].values() for x in m["uebungen"]]:
                    path = uebungen.datei(s)
                    if path is not None:
                        apps[s["datei"]] = path
        used = {u.get("app") for st in manifest["stunden"] for u in st["uebungen"]}
        target = root / "build/online" / (klasse or "alle")
        copied = publication.stage_materials(root, target, manifest, {k: v for k, v in apps.items() if k in used})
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
            # Übungen nur mitschicken, wenn der Server die Lernapps ausliefern kann (nginx-Regel für
            # <klasse>/apps/, server_migration/scripts/online_material_install.py) — sonst kaputte Links.
            uebungen = publication.zaehle_uebungen(src)
            bereit = True
            if uebungen:
                probe = subprocess.run(["curl", "-sS", "-I", "--max-time", "20", f"{publish_url}/{klasse}/apps/probe.html"],
                                       capture_output=True, text=True)
                bereit = probe.returncode == 0 and publication.apps_bereit(probe.stdout)
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
                tmp.write(publication.make_package(src, ohne_uebungen=not bereit))
                tmp_path = tmp.name
            try:
                response = subprocess.run(
                    ["curl", "-sS", "-X", "POST", "-H", f"Authorization: Bearer {publish_key}",
                     "-H", "Content-Type: application/zip", "--data-binary", f"@{tmp_path}",
                     "--max-time", "600", f"{publish_url}/api/publish?klasse={klasse}"],
                    capture_output=True, text=True, check=True)
            finally:
                os.unlink(tmp_path)
            result = {"dry_run": False, "url": publish_url, "response": response.stdout.strip()}
            if not bereit:
                result["uebungen_zurueckgehalten"] = uebungen
                result["hinweis"] = ("Übungen zurückgehalten: Der Server liefert die Lernapps noch nicht aus "
                                     "(nginx-Regel fehlt). Installer ausführen, dann erneut veröffentlichen.")
            return result
        target_env = os.environ.get("OM_PUBLISH_TARGET", "")
        command = ["rsync", "-a", "--delete", str(src) + "/", target_env or "<OM_PUBLISH_TARGET>"]
        if dry_run or not target_env:
            return {"dry_run": True, "command": " ".join(command),
                    "hinweis": "OM_PUBLISH_URL+OM_PUBLISH_KEY (HTTPS) oder OM_PUBLISH_TARGET (rsync, z. B. andreas@169.58.201.195:/srv/online-material/html/) setzen und dry_run:false für echtes Publish."}
        subprocess.run(command, check=True)
        return {"dry_run": False, "published": target_env, "from": src.relative_to(root).as_posix()}

    ctx.register_routes(bp)
