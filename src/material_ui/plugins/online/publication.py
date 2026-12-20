"""Publish-Logik für material.it-teaching.de — reine Funktionen, ohne Flask testbar.

Veröffentlichungsregel (Plan Abschnitt 3.1): Eine Stunde (Einsatz in `einheit.yaml`) erscheint
online, wenn ihr Datum in der Vergangenheit liegt UND in Material-ui das Häkchen gesetzt ist —
`fertig: true` der Einheit bzw. `arbeitsblaetter_fertig` für das konkrete Arbeitsblatt des Einsatzes.

`due` = Ende der letzten Unterrichtsstunde des Tages (Kalender-Events), sonst Tagesende 23:59.
Online ausgeliefert werden nur Materialien mit `online: true` im QMD-Frontmatter (bereinigte
Version) und vorhandener, aktueller PDF.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import zipfile
from dataclasses import dataclass
from urllib.parse import quote
from datetime import date, timedelta
from pathlib import Path

from ruamel.yaml import YAML

from material_core.metadata import is_material_draft
from material_ui.metadata import online_material_role as rolle
from material_ui.plugins.online.klartext import klartext, klartext_manifest

SCHEMA = 1
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
SET_FILE = "online_uebungen.yaml"

# Online-fähige Lizenzen (Plan Abschnitt 3.2): alles andere braucht eine bereinigte Datei.
FREE_LICENSES = {"eigen", "cc0", "ofl"}


NOTIZ_RE = re.compile(r"(?i)(?:^|[-_\s])notiz(?:en)?(?:$|[-_\s.])")


def ist_notiz(*texte) -> bool:
    """Notizen gehen nie online — Datei- oder Ordnername bzw. Titel mit „Notiz“/„Notizen“."""
    return any(NOTIZ_RE.search(str(t or "")) for t in texte)


def loesung_frei(loesung, datum, bis) -> bool:
    """Lösung einer Stunde veröffentlichen?

    `freigabe: "datei"` (die Lösung trägt selbst `online: true`) gilt immer; sonst entscheidet die
    Freigabe der Klasse: alle Lösungen von Stunden bis einschließlich `bis` (Datum) gehen mit.
    """
    if not loesung or not loesung.get("pdf"):
        return False
    if loesung.get("freigabe", "datei") == "datei":
        return True
    return bool(bis) and str(datum) <= str(bis)


def lizenz_frei(lizenz) -> bool:
    """eigen/CC0/OFL (auch mit Versionsanhang wie cc0-1.0) sind online-fähig; leer gilt als nicht frei."""
    value = str(lizenz or "").strip().lower()
    if not value:
        return False
    return value.split("-")[0].split()[0] in FREE_LICENSES


def online_datei_ok(value) -> bool:
    """Bereinigte Datei: relativer .pdf-Pfad ohne '..' (wie lernstand.online_pfad)."""
    if not isinstance(value, str) or not value.strip():
        return False
    p = Path(value.strip())
    return not p.is_absolute() and ".." not in p.parts and p.suffix.lower() == ".pdf" and not is_material_draft(p)


def ausliefer_pdf(meta) -> str | None:
    """Auszuliefernde Datei (relativ zum Inhalts-Root) oder None.

    online=true mit freier Lizenz -> Original-PDF; sonst ausschließlich die bereinigte
    online_datei. Nie das Original bei nicht freier Lizenz.
    """
    if not meta.get("online"):
        return None
    if lizenz_frei(meta.get("lizenz")):
        pdf = meta.get("pdf")
        return None if pdf and is_material_draft(pdf) else pdf
    candidate = meta.get("online_datei")
    return candidate if online_datei_ok(candidate) else None


_SD_ZEILE = re.compile(r"^\|\s*(\d{1,3})\s*\|\s*(.+?)\s*\|", re.M)
_SD_KOPF = re.compile(r"^##\s+(\d{1,3})(?:\s+und\s+\d{1,3})?\s+(.+?)\s*$", re.M)


def ist_selbstdiagnose(name, metadata=None) -> bool:
    """Selbstdiagnosebogen: `diagnose: true` im Frontmatter oder Dateiname mit „selbstdiagnose“ (ohne Lösung)."""
    metadata = metadata or {}
    if metadata.get("diagnose") is not None:
        return metadata.get("diagnose") is True
    stem = Path(str(name)).stem.lower()
    return "selbstdiagnose" in stem and "loesung" not in stem and "lösung" not in stem


THUMB_BREITE = 240


def vorschaubild(pdf, ziel, breite=THUMB_BREITE) -> bool:
    """Erste Seite als JPEG (Breite in Pixeln) für die Vorschau auf der Einstiegsseite. False bei Fehler."""
    try:
        import pymupdf
        with pymupdf.open(pdf) as dokument:
            if not dokument.page_count:
                return False
            seite = dokument[0]
            zoom = breite / max(seite.rect.width, 1)
            pix = seite.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            pix.save(str(ziel), output="jpg", jpg_quality=72)
        return True
    except Exception:  # noqa: BLE001 - ohne Vorschau zeigt die Seite einen Platzhalter
        return False


def diagnose_eintraege(text) -> list[dict]:
    """Nummern eines Selbstdiagnosebogens für die Online-Eingabe: [{"nr": "3", "text": "…"}].

    Zwei Formen: Tabellenzeilen `| 3 | … Ich-kann-Satz | …` (kompakter Bogen) oder Überschriften
    `## 3 Thema` (Bogen mit Abschnitten). Doppelte Nummern zählen einmal, Reihenfolge wie im Bogen."""
    body = str(text or "")
    if body.startswith("---"):
        ende = body.find("\n---", 3)
        body = body[ende + 4:] if ende >= 0 else body
    treffer = [(m[1], m[2]) for m in _SD_ZEILE.finditer(body)] or [(m[1], m[2]) for m in _SD_KOPF.finditer(body)]
    out, seen = [], set()
    for nr, satz in treffer:
        if nr in seen:
            continue
        seen.add(nr)
        satz = re.sub(r"^(\.\.\.|…)\s*", "", klartext(satz)).strip()   # LaTeX/Markdown -> lesbarer Text
        out.append({"nr": nr, "text": satz[:160]})
    return out


def lizenz_gesperrt(meta) -> bool:
    """Publish-Sperre: online freigegeben, aber Lizenz nicht frei und keine bereinigte Datei."""
    return bool(meta.get("online")) and not lizenz_frei(meta.get("lizenz")) and ausliefer_pdf(meta) is None


def online_klausur_freigabe(meta) -> bool:
    """Ausdrückliche Freigabe einer erkannten Klausur fürs Online-Material.

    Klausuren bleiben grundsätzlich gesperrt — auch mit `online: true`. Eine Probeklausur
    als Vorbereitungsmaterial braucht zusätzlich `online_klausur: true` im Frontmatter.
    """
    meta = meta or {}
    return meta.get("online") is True and meta.get("online_klausur") is True


def material_done_flags(unit_data, materials):
    """Fertig-Schalter je Material — dieselbe Logik wie UnitService._read (units.py)."""
    stored = bool(unit_data.get("fertig", False))
    states = unit_data.get("arbeitsblaetter_fertig")
    flags = {}
    for name, material in materials.items():
        if states is None:
            flags[name] = stored
        else:
            flags[name] = bool(states.get(name, stored if material.get("kind") == "presentation" else False))
    return flags


def vorab(einsatz) -> bool:
    """`vorab: true` am Einsatz: schon vor dem Datum veröffentlichen (bewusste Entscheidung der Lehrkraft,
    z. B. ein Selbstdiagnosebogen, der am selben Tag als Hausaufgabe gebraucht wird)."""
    return einsatz.get("vorab") is True


def einsatz_publishable(einsatz, unit_data, done_flags, today):
    """Einsatz in der Vergangenheit (oder `vorab`) + Häkchen (Material des Einsatzes, sonst Einheit)."""
    datum = str(einsatz.get("datum") or "")
    if not DATE_RE.fullmatch(datum) or (datum >= today and not vorab(einsatz)):
        return False
    material = einsatz.get("material")
    if material:
        return bool(done_flags.get(material, False))
    return bool(unit_data.get("fertig", False))


def einsatz_blocked_reason(einsatz, unit_data, done_flags, today):
    """Offener Punkt eines vergangenen Einsatzes oder None, wenn er publizierbar ist.

    Künftige und undatierte Einsätze sind kein offener Punkt: sie kommen später von selbst.
    """
    datum = str(einsatz.get("datum") or "")
    if not DATE_RE.fullmatch(datum) or (datum >= today and not vorab(einsatz)):
        return None
    material = einsatz.get("material")
    if material:
        return None if done_flags.get(material, False) else "Material nicht abgehakt"
    return None if unit_data.get("fertig", False) else "Einheit nicht abgehakt"


def collect_blocked(entries, today, klasse=None):
    """Vergangene Einsätze, die auf ein Häkchen warten — mit Grund, damit die Vorschau ihn nennt."""
    out = []
    for entry in entries:
        unit = entry["unit"]
        if klasse and unit.get("klasse") != klasse:
            continue
        data = unit.get("data") or {}
        done = material_done_flags(data, entry.get("materials") or {})
        for einsatz in data.get("einsatz") or []:
            reason = einsatz_blocked_reason(einsatz, data, done, today)
            if reason is None:
                continue
            out.append({
                "einheit": unit["path"], "klasse": unit.get("klasse"), "titel": data.get("titel", ""),
                "datum": str(einsatz.get("datum") or ""), "lerngruppe": einsatz.get("lerngruppe", ""),
                "material": einsatz.get("material") or None, "grund": reason,
            })
    out.sort(key=lambda c: (c["datum"], c["einheit"]))
    return out


def collect_candidates(entries, today, klasse=None):
    """Publish-fähige Einsätze aus Einheiten.

    entries: [{'unit': unit_dict, 'materials': {name: {'kind': ...}},
               'material_meta': {name: {'titel': str, 'online': bool, 'pdf': str | None}}}]
    Rückgabe: sortierte Liste von Stunden-Dicts (siehe build_manifest).
    """
    out = []
    for entry in entries:
        unit = entry["unit"]
        if klasse and unit.get("klasse") != klasse:
            continue
        data = unit.get("data", {})
        available = {name: material for name, material in (entry.get("materials") or {}).items()
                     if not is_material_draft(name)}
        done = material_done_flags(data, available)
        meta = entry.get("material_meta") or {}
        materials = []
        for name, material in available.items():
            m = meta.get(name, {})
            klausur = bool(m.get("klausur"))
            solution = m.get("loesung")
            if solution and is_material_draft(solution["name"]):
                solution = None
            materials.append({
                "name": name, "titel": m.get("titel") or name, "kind": material.get("kind", ""),
                "fertig": done.get(name, False),
                # Klausuren gehen nie online, auch nicht mit online: true (harte Sperre).
                "online": bool(m.get("online")) and not klausur, "pdf": None if klausur else m.get("pdf"),
                "lizenz": str(m.get("lizenz") or ""), "lizenz_gesperrt": bool(m.get("lizenz_gesperrt")) and not klausur,
                "klausur": klausur,
                "loesung": None if klausur else solution,
                "uebungen": [] if klausur else list(m.get("uebungen") or []),
                **({"diagnose": list(m["diagnose"])} if m.get("diagnose") and not klausur else {}),
                "rolle": m.get("rolle") or "unterricht",
                # URL-basierte Materialien (Kind qmd, Folien): gerendertes HTML + Quelle statt/zusätzlich PDF.
                **({"html": m["html"], "quelle": m["quelle"], "html_art": m.get("html_art", "neutral")}
                   if m.get("html") and m.get("quelle") else {}),
            })
        # Termine der Klausur dieser Einheit (Einsatz einer gesperrten Klausurdatei): Eine Stunde
        # mit Selbstdiagnosebogen davor bleibt bis zum Vortag „Heute dran“ (siehe build_manifest).
        klausur_namen = {m["name"] for m in materials if m["klausur"]}
        klausur_termine = sorted({str(e.get("datum") or "") for e in data.get("einsatz", [])
                                  if e.get("material") in klausur_namen and DATE_RE.fullmatch(str(e.get("datum") or ""))})
        uses = data.get("einsatz", [])
        scheduled = {use["material"] for use in uses if use.get("material")}
        unused = set(data.get("nicht_verwendet", []))
        by_date = {}
        for use in uses:
            if einsatz_publishable(use, data, done, today):
                by_date.setdefault(use["datum"], []).append(use)
        for datum, day in by_date.items():
            einsatz = day[0]
            selected = {use.get("material") for use in day if use.get("material")}
            if any(not use.get("material") for use in day):
                selected.update(name for name, ready in done.items() if ready and name not in scheduled)
            selected.difference_update(unused)
            out.append({
                "einheit": unit["path"], "klasse": unit.get("klasse"), "fach": unit.get("fach"),
                "titel": data.get("titel", ""), "thema": data.get("thema", ""),
                "datum": datum, "lerngruppe": einsatz.get("lerngruppe", ""),
                "material": einsatz.get("material") or None, "notiz": einsatz.get("notiz", ""),
                "fertig": bool(data.get("fertig", False)),
                "online": data.get("online") if isinstance(data.get("online"), dict) else {},
                "materials": [item for item in materials if item["name"] in selected],
                "klausur_datum": next((d for d in klausur_termine if d > datum), None),
            })
    out.sort(key=lambda c: (c["datum"], c["einheit"]))
    return out


def lesson_ends(events):
    """datum -> Ende der letzten Unterrichtsstunde (ISO). Ausgefallene/Feiertage ignorieren."""
    ends = {}
    for event in events or []:
        if not isinstance(event, dict) or not event.get("teaching") or event.get("cancelled") or event.get("holiday"):
            continue
        day = str(event.get("startDate") or "")
        if not DATE_RE.fullmatch(day):
            continue
        end = str(event.get("end") or (day + "T23:59:00"))
        if day not in ends or end > ends[day]:
            ends[day] = end
    return ends


def load_sets(folder):
    """`online_uebungen.yaml` im Einheitenordner -> [{id, titel, app, vorgabe}] (leer ohne Datei)."""
    path = Path(folder) / SET_FILE
    if not path.is_file():
        return []
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
    sets = data.get("sets") or []
    out = []
    for item in sets:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("app"), str):
            out.append({
                "id": item["id"], "titel": str(item.get("titel") or item["id"]), "app": item["app"],
                "vorgabe": item.get("vorgabe") if isinstance(item.get("vorgabe"), dict) else {},
            })
    return out


def set_url(app, set_id, datum):
    """App-Adresse auf dem Server; set/stunde landen als URL-Parameter, der Code nie in der URL."""
    return f"/apps/{app}.html?set={set_id}&stunde={datum}"


def find_angebote(root, ids):
    """Fördermaterial-Angebote (foerdermaterial/**/angebot.yaml) nach ID auflösen."""
    root = Path(root)
    wanted = set(ids)
    found = {}
    base = root / "foerdermaterial"
    if not wanted or not base.is_dir():
        return found
    for directory, children, files in os.walk(base):
        children[:] = [name for name in children if not name.startswith(".")]
        if "angebot.yaml" not in files:
            continue
        path = Path(directory) / "angebot.yaml"
        try:
            data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if isinstance(data.get("id"), str) and data["id"] in wanted:
            aufgaben = data.get("aufgaben") or []
            quelle = aufgaben[0].get("quelle") if aufgaben and isinstance(aufgaben[0], dict) else None
            if quelle and is_material_draft(quelle):
                continue
            found[data["id"]] = {
                "id": data["id"], "titel": str(data.get("titel") or data["id"]),
                "quelle": str(path.parent / quelle) if quelle else None,
            }
    return found


_PDF_META = {
    "title", "author", "subject", "keywords", "creator", "producer",
    "creationDate", "modDate", "trapped",
}

# Personenname im XMP-Paket: nur ein belegtes dc:creator/rdf:li zählt, nicht xmp:CreatorTool.
_XMP_CREATOR = re.compile(r"<dc:creator>.*?<rdf:li>\s*[^<\s]", re.S)


def pdf_ohne_autor(src, dst) -> None:
    """PDF ins Ziel kopieren und den Autor aus den Metadaten nehmen.

    Beim Verlassen des privaten Bereichs soll der Name der Lehrkraft nicht
    mitreisen; er steht in den Word-Ausgaben fast aller Altmaterialien, teils im
    DocInfo, teils zusätzlich im XMP-Paket. Dateien ohne Personennamen werden
    unverändert kopiert, unlesbare ebenso — Publizieren darf nicht an Metadaten
    scheitern.
    """
    try:
        import pymupdf

        with pymupdf.open(src) as dokument:
            meta = {k: v for k, v in (dokument.metadata or {}).items() if k in _PDF_META}
            xmp = dokument.get_xml_metadata() or ""
            if not meta.get("author") and not _XMP_CREATOR.search(xmp):
                shutil.copy2(src, dst)
                return
            meta["author"] = ""
            dokument.set_metadata(meta)
            if _XMP_CREATOR.search(xmp):
                dokument.del_xml_metadata()
            dokument.save(dst, garbage=3, deflate=True, no_new_id=True)
    except Exception:  # noqa: BLE001 - Kopie ist besser als ein Abbruch
        shutil.copy2(src, dst)


@dataclass(frozen=True)
class PublicationArtifact:
    kind: str
    source: Path
    target: Path


def artifacts(root, manifest):
    """Gemeinsamer Dateiplan für Revision und Staging, vor dem ersten Schreibzugriff geprüft."""
    try:
        from material_core.folien_html import VIEWER_FILE
    except ImportError:  # QMD-Paketbau ohne den später gestapelten Folien-Writer
        VIEWER_FILE = None
    from material_ui.deck_routes import PRESENT_DIST

    occupied = {}
    viewer = None
    for day in manifest["stunden"]:
        for item in day["material"]:
            unit = Path(day.get("einheit", ""))
            folder = unit / Path(item["name"]).parent
            web = Path("folien" if item.get("kind") == "presentation" else "dokumente") / folder
            files = []
            for field, base in (("pdf", Path("material") / folder), ("quelle", web), ("url", web)):
                if not item.get(field):
                    continue
                src = root / item[field]
                if not src.resolve().is_relative_to(root.resolve()):
                    raise ValueError(f"Ungültige Quelle: {item['name']}")
                if field == "url" and item.get("html_art") == "excalideck":
                    if viewer is None:
                        viewer = [PublicationArtifact("viewer", path, Path("viewer/excalideck") / path.relative_to(PRESENT_DIST))
                                  for path in sorted(PRESENT_DIST.rglob("*")) if path.is_file()]
                        if not any(a.target.name == "index.html" for a in viewer):
                            raise ValueError("Present-App nicht gebaut.")
                    files.extend(viewer)
                    field = "deck"
                files.append(PublicationArtifact(field, src, base / src.name))
                if field == "url" and item.get("html_art") == "folien":
                    if VIEWER_FILE is None:
                        raise ValueError("Folien-Writer nicht verfügbar.")
                    files.append(PublicationArtifact("script", src.with_name(VIEWER_FILE), web / VIEWER_FILE))
            for artifact in files:
                dst = artifact.target
                if dst.is_absolute() or ".." in dst.parts or any(c in str(dst) for c in "?#%\\"):
                    raise ValueError(f"Ungültiger Paketpfad: {dst}")
                if occupied.setdefault(dst, artifact) != artifact:
                    raise ValueError(f"Doppeltes Ziel im Klassenpaket: {dst}")
            yield item, files


def stage_materials(root, target, manifest, apps=None):
    """Paket einmal je Ziel schreiben, für jeden Einsatz dieselben Prüfsummen verwenden."""
    from material_core.publication_assets import public_qmd

    root, target = Path(root), Path(target)
    plan = list(artifacts(root, manifest))
    if target.exists():
        shutil.rmtree(target)
    (target / "material").mkdir(parents=True)
    copied, hashes = [], {}
    for item, files in plan:
        checksums = {}
        for artifact in files:
            field, src, rel = artifact.kind, artifact.source, artifact.target
            path = rel.as_posix()
            dst = target / rel
            if path not in hashes:
                dst.parent.mkdir(parents=True, exist_ok=True)
                pdf_ohne_autor(src, dst)
                m["pdf"] = dst.relative_to(target).as_posix()
                m["sha256"] = file_hash(dst)
                copied.append(m["pdf"])
                # Vorschaubild der ersten Seite (nicht für Lösungen): erkennt man auf der Einstiegsseite wieder.
                if m.get("kind") != "loesung":
                    bild = dst.with_suffix(".jpg")
                    if vorschaubild(dst, bild):
                        m["thumb"] = bild.relative_to(target).as_posix()
                        copied.append(m["thumb"])
            if m.get("url") or m.get("quelle"):
                # URL-basierte Materialien: gerendertes HTML und QMD-Quelle ins Paket —
                # Folien (Kind presentation) unter folien/, Dokumente unter dokumente/<einheit>/.
                # sha256 bleibt der Hash des Hauptauszugs (PDF, sonst HTML); Inhaltswechsel der
                # Quelle allein wird über den url-Pfad in manifest_changes mitverwaltet.
                ablage = target / ("folien" if m.get("kind") == "presentation" else "dokumente") \
                    / stunde["einheit"].replace("/", "__")
                for feld in ("url", "quelle"):
                    if not m.get(feld):
                        continue
                    src = root / m[feld]
                    dst = ablage / Path(m[feld]).name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                hashes[path] = file_hash(dst)
                copied.append(path)
            if field == "viewer":
                continue
            checksums[field] = hashes[path]
            if field != "script":
                item[field] = path
            if field == "pdf" and item.get("kind") != "loesung":
                bild = dst.with_suffix(".jpg")
                if bild.is_file() or vorschaubild(dst, bild):
                    item["thumb"] = bild.relative_to(target).as_posix()
                    if item["thumb"] not in copied:
                        copied.append(item["thumb"])
        if "deck" in checksums:
            viewer = {k: v for k, v in hashes.items() if k.startswith("viewer/")}
            checksums["viewer"] = hashlib.sha256(json.dumps(viewer, sort_keys=True).encode()).hexdigest()
            item["url"] = "viewer/excalideck/index.html?deck=" + quote("../../" + item["deck"])
        if checksums:
            item["sha256"] = next(checksums[k] for k in ("pdf", "deck", "url") if k in checksums)
            if item.get("url"):
                item["hashes"] = checksums
    # Lernapps: eigenständige HTML-Dateien, eine Kopie je benutzter App im Klassenordner (apps/<datei>).
    for name, src in sorted((apps or {}).items()):
        dst = target / "apps" / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(dst.relative_to(target).as_posix())
    app_hashes = {name: file_hash(target / "apps" / name) for name in (apps or {})}
    for stunde in manifest["stunden"]:
        for uebung in stunde.get("uebungen", []):
            checksum = app_hashes.get(uebung.get("app"))
            if checksum:
                uebung["sha256"] = checksum
    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return copied


def file_hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def manifest_changes(previous, current):
    """Vergleicht Arbeitsblätter, Lösungen, Übungen und Förderangebote je Einsatz."""
    def entries(manifest):
        indexed = {}
        for stunde in manifest.get("stunden", []):
            slot = (stunde.get("datum"), stunde.get("lerngruppe"), stunde.get("einheit"))
            for kind, items, identity in (
                ("Material", stunde.get("material", []), "name"),
                ("Übung", stunde.get("uebungen", []), "set"),
                ("Förderangebot", stunde.get("foerder", []), "id"),
            ):
                for item in items:
                    if kind == "Material" and not (item.get("pdf") or item.get("url")):
                        continue
                    item_kind = "Lösung" if item.get("kind") == "loesung" else kind
                    key = (*slot, item_kind, item.get(identity), item.get("zu"))
                    details = {field: item.get(field) for field in
                               ("titel", "pdf", "rolle", "lizenz", "url", "quelle", "deck", "hashes", "pflicht", "gruppe", "diagnose")}
                    details.update(due=stunde.get("due"), stunde=stunde.get("titel"))
                    label = {"datum": slot[0], "lerngruppe": slot[1], "stunde": stunde.get("titel"),
                             "art": item_kind, "titel": item.get("titel") or item.get(identity)}
                    indexed[key] = (details, item.get("sha256"), label)
        return indexed

    before, after = entries(previous), entries(current)
    changes = {key: [] for key in ("neu", "ersetzt", "entfaellt", "dateistand_unbekannt")}
    for key, (details, checksum, label) in after.items():
        if key not in before:
            changes["neu"].append(label)
            continue
        old_details, old_checksum, _ = before[key]
        core = {key: value for key, value in details.items() if key != "hashes"}
        old_core = {key: value for key, value in old_details.items() if key != "hashes"}
        hashes, old_hashes = details.get("hashes"), old_details.get("hashes")
        if core != old_core or (checksum and old_checksum and checksum != old_checksum):
            changes["ersetzt"].append(label)
        elif hashes != old_hashes:
            if hashes and old_hashes:
                changes["ersetzt"].append(label)
            else:
                changes["dateistand_unbekannt"].append(label)
        elif checksum and not old_checksum:
            changes["dateistand_unbekannt"].append(label)
    changes["entfaellt"] = [label for key, (_, _, label) in before.items() if key not in after]
    return changes


def make_package(target, ohne_uebungen=False):
    """build/online/<klasse>/ als ZIP (Bytes) — für POST /api/publish auf den Server.

    Nur reguläre Dateien, flache relative Pfade; das Server-Ende validiert erneut (Zip-Slip).
    ohne_uebungen: Lernapps (apps/) weglassen und die Übungen aus dem Manifest nehmen — solange der
    Server die Apps noch nicht ausliefern kann (siehe apps_bereit).
    """
    target = Path(target)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(target.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(target)
            if ohne_uebungen and rel.parts[0] == "apps":
                continue
            if ohne_uebungen and rel.as_posix() == "manifest.json":
                manifest = json.loads(path.read_text(encoding="utf-8"))
                for stunde in manifest.get("stunden", []):
                    stunde["uebungen"] = []
                zf.writestr(path.relative_to(target.parent).as_posix(),
                            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
                continue
            zf.write(path, path.relative_to(target.parent).as_posix())
    return buffer.getvalue()


def zaehle_uebungen(target) -> int:
    """Anzahl der Übungen im gebauten Manifest."""
    try:
        manifest = json.loads((Path(target) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return sum(len(s.get("uebungen") or []) for s in manifest.get("stunden", []))


def apps_bereit(headers: str) -> bool:
    """Liefert der Server unter <klasse>/apps/ eine CSP aus, mit der die Lernapps laufen?

    Die Apps sind eigenständige HTML-Dateien mit Inline-Skript; die allgemeine CSP des Servers
    (default-src 'self') blockiert sie. Erkannt an den Kopfzeilen einer Probe-Anfrage (auch 404)."""
    for line in str(headers or "").splitlines():
        name, _, value = line.partition(":")
        if name.strip().lower() == "content-security-policy":
            for directive in value.split(";"):
                parts = directive.split()
                if parts and parts[0] == "script-src" and "'unsafe-inline'" in parts:
                    return True
    return False


def build_manifest(klasse, candidates, ends, sets_by_unit, angebote, generated, url_for=None, loesungen_bis=None):
    """Manifest Schema 1 für eine Klasse. Nur bereinigte Materialien (online + PDF) kommen hinein.

    Zu einem veröffentlichten Arbeitsblatt kommt seine Lösung als eigener Eintrag mit `zu: <name>`
    (Verweis auf das Arbeitsblatt), wenn die Lösung selbst `online: true` trägt oder die Klasse sie
    freigibt — der Zeitstrahl stellt beide zusammen wie in der Materialwerkstatt. Dazu die Übungen aus
    dem Frontmatter. url_for(set, datum) baut die Übungsadresse (Plugin @uebungen); ohne url_for gilt
    das alte Format aus online_uebungen.yaml. loesungen_bis: {klasse: Datum} — siehe loesung_frei.
    """
    loesungen_bis = loesungen_bis or {}
    url_for = url_for or (lambda s, datum: set_url(s["app"], s["id"], datum))
    stunden = []
    for c in candidates:
        datum = c["datum"]
        online = c.get("online") or {}
        pflicht = set(online.get("pflicht") or [])
        material, sets = [], []
        for m in c["materials"]:
            # Quelldownload nur bei gesonderter Freigabe.
            if not (m["online"] and (m["pdf"] or m.get("html"))):
                continue
            # dict(m): Kopie — stage_materials schreibt die Web-Pfade ins Manifest, die
            # Kandidaten (Preview) müssen die Build-Quellpfade behalten.
            item = {k: v for k, v in m.items() if k not in ("loesung", "uebungen", "klausur", "html", "quelle", "html_art")}
            if m.get("html") and m.get("quelle"):
                item["url"] = m["html"]
                if m.get("quelle"):
                    item["quelle"] = m["quelle"]
            material.append(item)
            loesung = m.get("loesung")
            if loesung_frei(loesung, datum, loesungen_bis.get(c.get("klasse"))):
                # Eigener Eintrag mit Verweis auf das Arbeitsblatt (`zu`); der Zeitstrahl stellt
                # Lösung und Arbeitsblatt zusammen dar wie in der Einheiten-Ansicht. Ohne das
                # neue zeitstrahl.js erscheint einfach die Zeile „Lösungen: …“ wie bisher.
                material.append({"name": loesung["name"], "titel": "Lösungen: " + m["titel"], "kind": "loesung",
                                 "zu": m["name"],
                                 "fertig": True, "online": True, "pdf": loesung["pdf"], "lizenz": loesung.get("lizenz", ""),
                                 "lizenz_gesperrt": False})
            sets.extend(dict(x, gruppe=m["titel"]) for x in m.get("uebungen") or [])
        sets.extend(sets_by_unit.get(c["einheit"], []))
        uebungen, seen = [], set()
        for s in sets:
            if s["id"] in seen:
                continue
            seen.add(s["id"])
            uebung = {"set": s["id"], "titel": s["titel"], "url": url_for(s, datum),
                      "pflicht": s["id"] in pflicht or s.get("pflicht") is True}
            if s.get("datei"):
                uebung["app"] = s["datei"]
            if s.get("gruppe"):
                uebung["gruppe"] = s["gruppe"]      # Arbeitsblatt, zu dem die Übung gehört (Zeitstrahl gruppiert)
            uebungen.append(uebung)
        # Gruppiert nach Arbeitsblatt, Gruppen nach ihrer kleinsten Übung, darin natürlich nach Titel
        # („Nr. 2 …“ vor „Nr. 10 …“), damit Kinder die Nummer ihres roten Smileys finden.
        natural = lambda text: [int(t) if t.isdecimal() else t.lower() for t in re.split(r"(\d+)", text)]  # noqa: E731
        first = {}
        for u in uebungen:
            g = u.get("gruppe") or u["titel"]
            first[g] = min(first.get(g, natural(u["titel"])), natural(u["titel"]))
        uebungen.sort(key=lambda u: (first[u.get("gruppe") or u["titel"]], u.get("gruppe") or "", natural(u["titel"])))
        due = ends.get(datum, f"{datum}T23:59:00")
        # Klausurvorbereitung: Mit Selbstdiagnosebogen gilt die Frist bis zum Vortag der Klausur —
        # so bleibt die Stunde auf der Schülerseite „Heute dran“, und das Dashboard zählt das Üben
        # bis zur Klausur als „vor due“.
        if c.get("klausur_datum") and any(m.get("diagnose") for m in material):
            vortag = (date.fromisoformat(c["klausur_datum"]) - timedelta(days=1)).isoformat()
            due = max(due, f"{vortag}T23:59:00")
        foerder_ids = online.get("foerder") or []
        foerder = []
        for fid in foerder_ids:
            angebot = angebote.get(fid)
            if not angebot:
                foerder.append({"id": fid, "titel": fid, "pdf": None})
                continue
            foerder.append({"id": fid, "titel": angebot["titel"], "pdf": angebot.get("pdf")})
        stunden.append({
            "id": "std2-" + hashlib.sha256(json.dumps([datum, c["einheit"]], ensure_ascii=False).encode()).hexdigest()[:24],
            "datum": datum, "lerngruppe": c["lerngruppe"], "titel": c["titel"], "thema": c["thema"],
            "einheit": c["einheit"], "due": due,
            "material": material, "uebungen": uebungen, "foerder": foerder,
        })
    # Einstiegsseite und Dashboard zeigen reinen Text: keine $Formeln$, **Auszeichnung** oder [Text]{.klasse}.
    return klartext_manifest({"schema": SCHEMA, "generated": generated, "klasse": klasse, "stunden": stunden})
