"""Online-Material (Phase 1): Veröffentlichung vergangener, gehakter Stunden.

Routen (alle unter /api/plugins/online-material/):
  GET  preview?klasse=05    publish-fähige Stunden mit Material-/Set-Status (Vorschau)
  POST build   {klasse}     Manifest + PDFs nach build/online/<klasse>/ schreiben
  POST prepare {klasse}    Klassenpaket bauen und mit dem veröffentlichten Stand vergleichen
  POST publish {klasse, dry_run, revision}  Probelauf oder bestätigtes Paket übertragen
  POST loesungen {klasse, bis}    Lösungen aller Stunden bis einschließlich `bis` freigeben (null: keine)

Veröffentlichungsregel und Manifest-Format: publication.py bzw. Plan-Doku
docs/gemeinsam-veroeffentlichen.md.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

from werkzeug.exceptions import Conflict

from material_core.filesystem import atomic_write_text
from material_core.metadata import is_material_draft
from material_ui.errors import InvalidInput

# Blueprints werden ohne url_prefix registriert; jedes Plugin trägt seinen Pfad selbst
# (vgl. context.PluginContext.register_routes).
API = "/api/plugins/online-material"


def _normalize_klasse(value):
    """'05' oder 'klasse-05' -> 'klasse-05'; leer -> None (alle Klassen)."""
    if value is not None and not isinstance(value, str):
        raise InvalidInput("Klasse im Format 05 oder klasse-05 erwartet.")
    value = (value or "").strip()
    if not value:
        return None
    klasse = value if value.startswith("klasse-") else "klasse-" + value
    if not re.fullmatch(r"klasse-[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*", klasse):
        raise InvalidInput("Ungültige Klasse (z. B. 05).")
    return klasse


@contextmanager
def _package_lock(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with (target.parent / f".{target.name}.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


@dataclass
class PublicationPlan:
    today: str
    entries: list
    candidates: list
    manifest: dict
    bis: dict
    pending: dict[Path, dict[str, str]]
    apps: dict[str, Path]

    def revision(self, root):
        from material_ui.plugins.online.publication import file_hash

        source = {key: value for key, value in self.manifest.items() if key != "generated"}
        from material_core.publication_assets import asset_rules
        from material_ui.plugins.online.publication import artifacts

        source["pdfs"] = {}
        for _, files in artifacts(root, self.manifest):
            for artifact in files:
                group = "pdfs" if artifact.kind == "pdf" else "artifacts"
                key = artifact.source.relative_to(root).as_posix() if group == "pdfs" else str(artifact.target)
                hashes = source.setdefault(group, {})
                if key not in hashes:
                    hashes[key] = file_hash(artifact.source)
        source["public_render"] = {"version": 1, "assets": asset_rules()}
        source["apps"] = {name: file_hash(path) for name, path in self.apps.items()}
        test_yaml = {}
        for day in source["stunden"]:
            for item in day["material"]:
                if item.get("kind") == "loesung":
                    continue
                quelle = root / (day.get("einheit") or "") / item["name"]
                aufgaben = quelle.with_suffix(".test.yaml")
                if aufgaben.is_file():
                    test_yaml[aufgaben.relative_to(root).as_posix()] = file_hash(aufgaben)
        source["test_yaml"] = test_yaml
        return hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()


def _source_record(target):
    return target.parent / f".{target.name}.source.json"


def register(ctx) -> None:
    from flask import Blueprint, request

    from material_core.folien_html import VIEWER_FILE, VIEWER_JS, folien_html
    from material_core.lernstand import pdf_path
    from material_ui.deck_routes import PRESENT_DIST
    from material_core.publication_assets import (check_linked_deck, has_private_blocks, public_deck,
                                                  public_html, publication_signature)
    from material_core.public_solutions import has_solutions
    from material_ui.metadata import read_metadata
    from material_ui.plugins.online import delivery, diagnose, publication
    from material_ui.units import is_exam_name, is_solution_file
    from material_ui.worksheet_routes import solution_key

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
        return pdf_path(path, root).relative_to(root).as_posix()

    def _output(path, kind, metadata):
        if kind != "excalideck":
            return (Path("build") / kind / path.relative_to(root).with_suffix(".html")).as_posix()
        generated = ctx.runtime.services.slides.deck_path(path).relative_to(root).as_posix()
        if metadata.get("deck"):
            deck = service.documents.deck_link(path, path.read_text(encoding="utf-8"))
            if not deck:
                raise InvalidInput(f"Verknüpftes Deck fehlt: {path.name}")
            if deck != generated:
                if (root / deck).is_file():
                    try:
                        check_linked_deck(path, root / deck)
                    except (OSError, ValueError) as error:
                        raise InvalidInput(str(error)) from error
                return deck
        return (Path("build/excalideck") / path.relative_to(root).with_suffix(".excalidraw")).as_posix()

    def _online_datei(metadata):
        value = metadata.get("online_datei")
        if not publication.online_datei_ok(value):
            return None
        name = value.strip()
        return name if ctx.config.safe_path(name).is_file() else None

    def _read_meta(path):
        try:
            return read_metadata(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            return {}

    def _klausur(path, entry, metadata):
        """Harte Sperre: als Klausur erkannte Dateien (Erkennung der Materialwerkstatt) und alles, was
        nach Klausur heißt, gehen nie online. Nicht der Titel: „Das kann ich vor Klassenarbeit 2“ ist Vorbereitung.

        Ausnahme: eine Probeklausur als Vorbereitungsmaterial, die im Frontmatter ausdrücklich
        `online: true` und `online_klausur: true` trägt (publication.online_klausur_freigabe)."""
        if publication.online_klausur_freigabe(metadata):
            return False
        return bool(entry.get("exam")) or is_exam_name(path.stem)

    loesungen_datei = ctx.storage.shared_path("loesungen.json")

    def _loesungen_bis():
        """Lösungsfreigabe je Klasse: {"klasse-10": "2026-12-02"} — Lösungen aller Stunden bis dahin gehen mit."""
        data = ctx.storage.read_json(loesungen_datei, default={})
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, str) and publication.DATE_RE.fullmatch(v)}

    def _solution_links():
        """Lösungszuordnung aus der Arbeitsblatt-Ansicht (worksheet-solutions.json); None = keine Lösung."""
        store = getattr(getattr(ctx.runtime, "services", None), "worksheets", None)
        try:
            return store.links() if store is not None else {}
        except (OSError, ValueError):
            return {}

    def _loesung_pfad(path, metadata, links):
        """Dieselbe Zuordnung wie die Arbeitsblatt-Ansicht: manuell > Frontmatter `loesung:` > gleichnamig."""
        key = path.relative_to(root).as_posix()
        if key in links:
            return (root / links[key]) if links[key] else None
        name = metadata.get("loesung")
        if isinstance(name, str) and name.strip() and "/" not in name and "\\" not in name:
            return path.parent / name.strip()
        stem = solution_key(path.stem)
        matches = [p for p in path.parent.glob("*.qmd")
                   if p != path and is_solution_file(p) and solution_key(p.stem) == stem]
        return matches[0] if len(matches) == 1 else None

    def _loesung(folder, path, metadata, worksheet_title, links):
        """Lösung zum Arbeitsblatt. `online: true` an der Lösung gibt sie immer frei, `online: false`
        sperrt sie; sonst entscheidet die Lösungsfreigabe der Klasse (Datum, siehe publication.loesung_frei)."""
        candidate = _loesung_pfad(path, metadata, links)
        if candidate is None or is_material_draft(candidate):
            return None
        candidate = candidate.resolve()
        if (is_material_draft(candidate) or not candidate.is_file() or not candidate.is_relative_to(root.resolve())
                or candidate.suffix != ".qmd" or candidate == path.resolve()):
            return None
        meta = _read_meta(candidate)
        if (meta.get("online") is False or publication.ist_notiz(candidate.stem)
                or (is_exam_name(candidate.stem) and not publication.online_klausur_freigabe(meta))):
            return None
        # Ohne eigene Lizenzangabe erbt die Lösung eine freie Lizenz ihres Arbeitsblatts — nie eine fremde.
        lizenz = meta.get("lizenz") or (metadata.get("lizenz") if publication.lizenz_frei(metadata.get("lizenz")) else None)
        lizenz_meta = {"online": True, "lizenz": lizenz, "pdf": _pdf_rel(candidate),
                       "online_datei": _online_datei(meta)}
        pdf = publication.ausliefer_pdf(lizenz_meta)
        name = candidate.relative_to(folder.resolve()).as_posix() if candidate.is_relative_to(folder.resolve()) else candidate.name
        return {"name": name, "quelle": candidate, "pdf": pdf, "lizenz": str(lizenz or ""), "titel": worksheet_title,
                "freigabe": "datei" if meta.get("online") is True else "klasse"}

    def _entries(klasse, auswahl):
        sources = service.documents.qmd_sources() if service.documents is not None else None
        links = _solution_links()
        entries = []
        for unit in service.scheduled_units():
            if klasse and unit.get("klasse") != klasse:
                continue
            # Notizen gehen nie online — weder Notiz-Einheiten noch Notizdateien in einer Einheit.
            if publication.ist_notiz(Path(unit["path"]).name, (unit.get("data") or {}).get("titel")):
                continue
            folder = service.folder(unit["path"])
            materials = {name: m for name, m in service.completion_materials(folder, sources).items()
                         if not publication.ist_notiz(Path(name).stem)}
            meta = {}
            fehler = []
            for name in materials:
                path = folder / name
                entry = service.material_entry(folder, path) or {}
                metadata = _read_meta(path)
                pdf_rel = _pdf_rel(path)
                online = metadata.get("online") is True       # nur bereinigte Versionen dürfen ins Netz
                lizenz = metadata.get("lizenz")
                online_datei = _online_datei(metadata)
                lizenz_meta = {"online": online, "lizenz": lizenz, "pdf": pdf_rel, "online_datei": online_datei}
                titel = entry.get("title") or name
                kind = materials[name].get("kind")
                klausur = _klausur(path, entry, metadata)
                mode = metadata.get("online_folien")
                if online and mode is not None and type(mode) is not bool and mode not in ("html", "excalideck"):
                    raise InvalidInput(f"{name}: online_folien muss true, false, html oder excalideck sein.")
                html_art = None
                if online and not klausur and publication.lizenz_frei(lizenz):
                    if kind == "qmd":
                        html_art = "neutral"
                    elif kind == "presentation" and mode:
                        html_art = "excalideck" if mode == "excalideck" else "folien"
                # Der normale Druck-Build enthält ggf. Lehrkraftnotizen und ist dann nicht freigegeben.
                fmt = metadata.get("format")
                html_only = fmt == "html" or (isinstance(fmt, dict) and set(fmt) == {"html"})
                skip_pdf = kind == "qmd" or (html_art and (
                    html_only or has_private_blocks(path.read_text(encoding="utf-8"))
                    or has_solutions(path.read_text(encoding="utf-8"))))
                sets, set_fehler = ([], [])
                if auswahl is not None and online:
                    sets, set_fehler = auswahl.aus_frontmatter(metadata, f"{unit['path']}/{name}", Path(name).stem)
                elif online and metadata.get("uebungen"):
                    set_fehler = [f"{unit['path']}/{name}: Übungen angegeben, aber das Plugin „uebungen“ ist nicht geladen"]
                fehler.extend(set_fehler)
                meta[name] = {
                    "titel": titel,
                    "online": online,
                    # Auszuliefernde Datei: bei nicht freier Lizenz nur die bereinigte online_datei.
                    # Kind qmd ist immer URL-basiert (HTML, Quelle optional), nie PDF.
                    "pdf": None if skip_pdf else publication.ausliefer_pdf(lizenz_meta),
                    "lizenz": str(lizenz or ""),
                    "lizenz_gesperrt": (bool(online and not publication.lizenz_frei(lizenz))
                                        if kind == "qmd" else publication.lizenz_gesperrt(lizenz_meta)),
                    "klausur": klausur,
                    "loesung": _loesung(folder, path, metadata, titel, links) if online else None,
                    "uebungen": sets,
                    # Selbstdiagnosebogen: Nummern für die Eingabe der eigenen Einschätzung auf der Einstiegsseite
                    "diagnose": (diagnose.eintraege(path.read_text(encoding="utf-8"))
                                 if online and publication.ist_selbstdiagnose(name, metadata) else []),
                    # Fördermaterial (`rolle: foerder`) steht auf der Einstiegsseite in einem eigenen Bereich.
                    "rolle": publication.rolle(metadata),
                    # Build-Quellpfade; stage_materials schreibt Web-Pfade.
                    **({"quelle": path.relative_to(root).as_posix()}
                       if publication.quelle_frei(kind, online, lizenz, metadata.get("online_quelle")) and not klausur else {}),
                    **({"html": _output(path, html_art, metadata), "html_art": html_art} if html_art else {}),
                }
            unit_sets = []
            if auswahl is not None:
                pflicht = ((unit.get("data") or {}).get("online") or {}).get("pflicht") or []
                unit_sets, unit_fehler = auswahl.aus_einheit(folder, pflicht)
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

    def _check_outputs(candidates, bis):
        pending = {}

        def pend(source, reason, kind="pdf"):
            pending.setdefault(source, {})[kind] = reason

        @cache
        def current(source, pdf):
            """PDF aktuell? Nur PDF-Probleme landen in pending — HTML-Probleme getrennt."""
            if not ctx.config.safe_path(pdf).is_file():
                pend(source, "PDF fehlt")
                return False
            state = ctx.builds.pdf_is_current(source)
            if state is not True:
                pend(source, "PDF veraltet" if state is False else "Render-Nachweis fehlt")
                return False
            return True

        for day in candidates:
            for item in day["materials"]:
                if not item["online"]:
                    continue
                source = root / day["einheit"] / item["name"]
                if item.get("html"):
                    html = root / item["html"]
                    kind = item["html_art"]
                    if kind == "excalideck" and not (PRESENT_DIST / "index.html").is_file():
                        raise InvalidInput("Present-App nicht gebaut — bitte inv deck-present-build ausführen.")
                    # Verknüpfte Handdecks sind selbst die Quelle; alles Erzeugte braucht einen aktuellen Nachweis.
                    if kind == "excalideck" and not item["html"].startswith("build/excalideck/"):
                        if not html.is_file():
                            item["html"] = None
                            pend(source, "Deck fehlt", kind)
                    else:
                        stamp = html.with_name(html.name + ".signature")
                        script = html.with_name(VIEWER_FILE)
                        script_ok = kind != "folien" or (script.is_file() and script.read_bytes() == VIEWER_JS.encode())
                        if not (script_ok and html.is_file() and stamp.is_file() and
                                stamp.read_text() == publication_signature(ctx.builds, source) + publication.file_hash(html)):
                            item["html"] = None
                            label = {"folien": "Folien", "excalideck": "Deck"}.get(kind, "HTML")
                            pend(source, label + (" veraltet" if html.is_file() else " fehlt"), kind)
                if (item["pdf"] and publication.lizenz_frei(item["lizenz"])
                        and not current(source, item["pdf"])):
                    item["pdf"] = None
                solution = item.get("loesung")
                if (publication.loesung_frei(solution, day["datum"], bis.get(day["klasse"]))
                        and publication.lizenz_frei(solution["lizenz"])
                        and not current(solution["quelle"], solution["pdf"])):
                    solution["pdf"] = None
        return pending

    def _payload(klasse, auswahl=None):
        today = date.today().isoformat()
        uebungen = _uebungen_service()
        if uebungen is not None and auswahl is None:
            auswahl = uebungen.durchlauf()
        entries = _entries(klasse, auswahl)
        candidates = publication.collect_candidates(entries, today, klasse)
        ends = _lesson_ends(today)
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
                source = Path(angebot["quelle"])
                if source.is_file() and ctx.builds.pdf_is_current(source) is True:
                    angebot["pdf"] = _pdf_rel(source)
        generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
        bis = _loesungen_bis()
        pending = _check_outputs(candidates, bis)
        manifest = publication.build_manifest(klasse or "alle", candidates, ends, sets, angebote, generated, url_for,
                                              loesungen_bis=bis)
        for stunde, c in zip(manifest["stunden"], candidates):
            stunde["einheit_titel"] = c["titel"]
        apps = {}
        if uebungen is not None:
            used = {u["app"] for day in manifest["stunden"] for u in day["uebungen"] if u.get("app")}
            for entry in entries:
                for spec in entry["sets"] + [spec for item in entry["material_meta"].values() for spec in item["uebungen"]]:
                    if spec["datei"] in used and spec["datei"] not in apps:
                        path = uebungen.datei(spec)
                        if path is not None:
                            apps[spec["datei"]] = path
        return PublicationPlan(today, entries, candidates, manifest, bis, pending, apps)

    def _lizenz_gesperrt(candidates):
        return sorted({f"{c['einheit']}:{m['name']}" for c in candidates for m in c["materials"] if m.get("lizenz_gesperrt")})

    def _publish_ziel():
        """Ist ein Übertragungsziel eingerichtet? Nur als Kennzeichen — Adresse und Schlüssel bleiben im Server."""
        https = bool(os.environ.get("OM_PUBLISH_URL") and os.environ.get("OM_PUBLISH_KEY"))
        rsync = bool(os.environ.get("OM_PUBLISH_TARGET"))
        return {"https": https, "rsync": rsync, "bereit": https or rsync}

    def _preview(klasse, data):
        today, entries, candidates, manifest, bis = data.today, data.entries, data.candidates, data.manifest, data.bis
        stunden = []
        for stunde, c in zip(manifest["stunden"], candidates):
            # Lösungen je Stunde: online bzw. noch privat (für die Markierung „Lösungen bis hier“).
            loesungen = [m["loesung"] for m in c["materials"] if m["online"] and (m["pdf"] or m.get("html")) and m.get("loesung")]
            frei = [l for l in loesungen if publication.loesung_frei(l, c["datum"], bis.get(c.get("klasse")))]
            stunden.append(dict(stunde, loesungen_online=len(frei),
                                loesungen_privat=sum(1 for l in loesungen if l.get("pdf") and l not in frei),
                                loesungen_ohne_pdf=sorted(l["name"] for l in loesungen if not l.get("pdf"))))
        return {
            "klasse": klasse or "alle", "today": today, "schema": publication.SCHEMA,
            "count": len(candidates), "stunden": stunden,
            "loesungen_bis": bis.get(klasse) if klasse else None,
            "not_online": sorted({m["name"] for c in candidates for m in c["materials"] if not m["online"]}),
            "missing_pdf": sorted({path.name for path, jobs in data.pending.items() if "pdf" in jobs}),
            "pdf_probleme": [{"quelle": path.relative_to(root).as_posix(), "grund": "; ".join(reason.values())}
                             for path, reason in data.pending.items()],
            "lizenz_gesperrt": _lizenz_gesperrt(candidates),
            "klausur_gesperrt": sorted({m["name"] for c in candidates for m in c["materials"] if m.get("klausur")}),
            "uebungen_fehler": sorted({f for e in entries for f in e["fehler"]}),
            # Vergangene Stunden ohne Häkchen: nennen, was als Nächstes zu tun ist.
            "wartet": publication.collect_blocked(entries, today, klasse),
            "ziel": _publish_ziel(),
        }

    @bp.get(f"{API}/preview")
    def preview():
        klasse = _normalize_klasse(request.args.get("klasse", ""))
        return _preview(klasse, _payload(klasse))

    @bp.post(f"{API}/loesungen")
    def loesungen():
        payload = request.get_json(force=True)
        if not isinstance(payload, dict):
            raise InvalidInput("JSON-Body fehlt.")
        klasse = _normalize_klasse(payload.get("klasse"))
        if not klasse:
            raise InvalidInput("Klasse wählen: Die Lösungsfreigabe gilt je Klasse.")
        bis = payload.get("bis")
        if bis is not None and (not isinstance(bis, str) or not publication.DATE_RE.fullmatch(bis)):
            raise InvalidInput("Datum im Format JJJJ-MM-TT oder null erwartet.")
        with _package_lock(_package_dir(klasse)), ctx.storage.lock:
            data = ctx.storage.read_json(loesungen_datei, default={})
            data = data if isinstance(data, dict) else {}
            if bis:
                data[klasse] = bis
            else:
                data.pop(klasse, None)
            ctx.storage.write_json(loesungen_datei, data)
        return {"klasse": klasse, "loesungen_bis": bis}

    def _request_payload():
        payload = request.get_json(force=True)
        if not isinstance(payload, dict):
            raise InvalidInput("JSON-Body fehlt.")
        return payload, _normalize_klasse(payload.get("klasse"))

    def _package_dir(klasse):
        return root / "build/online" / (klasse or "alle")

    def _require_licenses(data):
        gesperrt = _lizenz_gesperrt(data.candidates)
        if gesperrt:
            raise InvalidInput(
                "Publish gesperrt — Lizenz nicht frei (erlaubt: eigen/cc0/ofl) und keine bereinigte "
                "online_datei im QMD-Frontmatter: " + ", ".join(gesperrt))

    def _ready_plan(klasse):
        uebungen = _uebungen_service()
        auswahl = uebungen.durchlauf() if uebungen is not None else None
        data = _payload(klasse, auswahl)
        _require_licenses(data)
        if not data.pending:
            return data
        for source, jobs in data.pending.items():
            try:
                for kind in jobs:
                    if kind == "pdf":
                        ctx.builds.build_document(source)
                    else:
                        signature = publication_signature(ctx.builds, source)
                        writer = {"folien": folien_html, "neutral": public_html, "excalideck": public_deck}[kind]
                        output = writer(root, source)
                        atomic_write_text(output.with_name(output.name + ".signature"),
                                          signature + publication.file_hash(output))
            except (OSError, ValueError) as error:
                raise InvalidInput(f"Neubau fehlgeschlagen: {source.relative_to(root)}: {error}") from error
        data = _payload(klasse, auswahl)
        _require_licenses(data)
        if data.pending:
            paths = ", ".join(str(path.relative_to(root)) for path in data.pending)
            raise InvalidInput(f"Nach Neubau nicht aktuell: {paths}. Veröffentlichung erneut prüfen.")
        return data

    def _build_package(target, data):
        source_revision = data.revision(root)
        manifest = deepcopy(data.manifest)
        with TemporaryDirectory(dir=target.parent) as folder:
            stage = Path(folder) / target.name
            try:
                warnings = set()
                erlaubt = delivery.accepts_teacher_decks(target.name)
                if publication.add_teacher_decks(root, manifest, erlaubt) and not erlaubt:
                    warnings.add("Decks zum Aufdecken der Lösungen fehlen: Dafür braucht es die direkte "
                                 "Übertragung an einen aktuellen Classroom-Server (OM_PUBLISH_URL).")
                copied = publication.stage_materials(root, stage, manifest, data.apps, warnings=warnings)
            except ValueError as error:
                raise InvalidInput(str(error)) from error
            if source_revision != data.revision(root):
                raise Conflict("Dateien wurden während des Paketbaus geändert. Veröffentlichung erneut prüfen.")
            previous = Path(folder) / "previous"
            if target.exists():
                target.rename(previous)
            try:
                stage.rename(target)
            except OSError:
                if previous.exists():
                    previous.rename(target)
                raise
        atomic_write_text(_source_record(target), json.dumps([
            source_revision, publication.file_hash(target / "manifest.json"),
        ]))
        return {"target": target.relative_to(root).as_posix(), "stunden": len(manifest["stunden"]),
                "pdfs": copied, "manifest": manifest, "link_warnungen": sorted(warnings)}

    def _package_review(src, target, release_date):
        manifest_path = src / "manifest.json"
        if not manifest_path.is_file():
            raise InvalidInput("Kein Paket vorhanden. Zuerst die Veröffentlichung prüfen.")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        previous, expected = delivery.published_manifest(target, src.name)
        # Classroom übernimmt Apps im Release. Es gibt keinen öffentlichen Probe-Pfad.
        transport, _, _ = target
        try:
            changes = publication.manifest_changes(previous, manifest)
        except (AttributeError, TypeError) as error:
            raise InvalidInput("Das veröffentlichte Manifest enthält ungültige Einträge.") from error
        return {
            "dry_run": True,
            "klasse": src.name,
            "ziel": transport,
            "stand": "veroeffentlicht" if previous else ("leer" if transport else "kein_ziel"),
            "revision": delivery.revision(src, target, expected, False, release_date),
            "aenderungen": changes,
        }, expected

    def _check_source(src, klasse):
        data = _payload(klasse)
        try:
            record = json.loads(_source_record(src).read_text(encoding="utf-8"))
            if (not data.pending and not _lizenz_gesperrt(data.candidates)
                    and record == [data.revision(root), publication.file_hash(src / "manifest.json")]):
                return
        except (OSError, ValueError):
            pass
        raise Conflict("Die freigegebenen Inhalte haben sich geändert. Veröffentlichung erneut prüfen.")

    @bp.post(f"{API}/build")
    def build():
        _, klasse = _request_payload()
        src = _package_dir(klasse)
        with _package_lock(src):
            return _build_package(src, _ready_plan(klasse))

    @bp.post(f"{API}/prepare")
    def prepare():
        _, klasse = _request_payload()
        if not klasse:
            raise InvalidInput("Klasse für die Veröffentlichung wählen.")
        target = delivery.target_for(klasse)
        src = _package_dir(klasse)
        with _package_lock(src):
            data = _ready_plan(klasse)
            vorschau = _preview(klasse, data)
            vorschau["link_warnungen"] = _build_package(src, data)["link_warnungen"]
            review, _ = _package_review(src, target, vorschau["loesungen_bis"])
            return {**review, "vorschau": vorschau}

    @bp.post(f"{API}/publish")
    def publish():
        payload, klasse = _request_payload()
        if not klasse:
            raise InvalidInput("klasse fehlt (z. B. 05).")
        dry_run = payload.get("dry_run", True) is not False
        target = delivery.target_for(klasse)
        src = _package_dir(klasse)
        if not dry_run and not (target[0] and payload.get("revision")):
            raise InvalidInput("Für die Übertragung sind ein Ziel und eine bestätigte Vorschau erforderlich.")
        with _package_lock(src):
            review, expected = _package_review(src, target, _loesungen_bis().get(klasse))
            if not dry_run and payload["revision"] != review["revision"]:
                return {"error": {"code": "publication_changed", "message":
                                  "Das Paket oder der Online-Stand wurde geändert. Veröffentlichung erneut prüfen."}}, 409
            _check_source(src, klasse)
            if dry_run:
                return review
            return delivery.upload(src, target, False, expected)

    ctx.register_routes(bp)
