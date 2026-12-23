"""Explizite Dateiauswahl für eine einzelne Unterrichtseinheit, ohne Klassenmanifest."""
from html import escape
from io import BytesIO
from inspect import signature
import re
from zipfile import ZipFile, ZIP_DEFLATED

import pymupdf

from material_core.metadata import read_metadata
from material_core.publication_assets import public_pdf
from material_ui.errors import InvalidInput
from material_ui.plugins.online.publication import ist_notiz, lizenz_frei
from material_ui.storage import RevisionConflict
from material_ui.units import is_solution_file

PRIVATE = re.compile(r"file://|/(?:home|Users)/|[A-Za-z]:[\\/]Users[\\/]|[?&#](?:code|token|key|password)=", re.I)


def clean_pdf(path, title):
    with pymupdf.open(path) as original, pymupdf.open() as out:
        if original.needs_pass or not original.is_pdf or not len(original):
            raise InvalidInput(f"Keine lesbare PDF für {title}.")
        # Fresh document strips outlines, embedded files and document metadata.
        # Before PyMuPDF added the widgets option, insert_pdf skipped forms.
        options = {"widgets": False} if "widgets" in signature(out.insert_pdf).parameters else {}
        out.insert_pdf(original, links=False, annots=False, **options)
        if PRIVATE.search(title) or any(PRIVATE.search(page.get_text()) for page in out):
            raise InvalidInput("Lokalen Pfad oder Zugangsdaten vor dem Export entfernen.")
        out.scrub()
        return out.tobytes(garbage=4, deflate=True)


def offline_package(runtime, payload):
    config, services = runtime.config, runtime.services
    teacher = payload.get("teacher", False)
    names = payload.get("materials")
    if (type(teacher) is not bool or not isinstance(names, list) or not names
            or not all(isinstance(n, str) for n in names) or len(names) != len(set(names))):
        raise InvalidInput("Bitte einzelne Materialien auswählen.")
    unit = next((item for item in services.units.overview()["units"] if item["path"] == payload.get("path")), None)
    if not unit or unit["revision"] != payload.get("revision"):
        raise RevisionConflict("Einheit geändert. Bitte neu laden.")
    entries = {item["path"]: item for item in unit["materialEntries"]}
    folder = services.units.folder(unit["path"])
    solutions = {config.safe_visible_path(p) for p in services.worksheets.links().values() if p}
    for item in entries.values():
        if item.get("loesung"):
            solutions.add((folder / item["path"]).parent.joinpath(item["loesung"]).resolve())

    buffer = BytesIO()
    links = []
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for i, name in enumerate(names, 1):
            entry = entries.get(name)
            if not entry or entry.get("missing") or entry.get("draft") or entry.get("exam"):
                raise InvalidInput("Ungültiges Material, Entwurf oder Klausur ausgewählt.")
            source = config.safe_visible_path(str(folder / name))
            title = entry["title"]
            if source.suffix != ".qmd" or ist_notiz(source.stem, title, entry["kind"]):
                raise InvalidInput("Nur Arbeitsblätter und Folien als QMD auswählen.")
            solution = entry["solution"] or is_solution_file(source) or source in solutions
            if solution and not teacher:
                raise InvalidInput("Lösungen sind nur in der Lehrkraftfassung erlaubt.")
            if not solution and not (entry.get("worksheet") or entry.get("presentation")):
                raise InvalidInput(f"Kein Arbeitsblatt oder Foliensatz: {title}")
            text = source.read_text(encoding="utf-8")
            meta = read_metadata(text)
            if not teacher and (not entry.get("fertig") or meta.get("online") is not True
                                or not lizenz_frei(meta.get("lizenz"))):
                raise InvalidInput(f"{title} braucht Fertig-Status, Online-Freigabe und freie Lizenz.")
            pdf = services.builds.find_pdf(source)
            if not pdf or services.builds.pdf_is_current(source) is not True:
                raise InvalidInput(f"{title} braucht eine aktuelle PDF. Bitte zuerst rendern.")
            if not teacher:
                pdf = public_pdf(config.root, source, pdf)
            data = clean_pdf(pdf, title)
            if source.read_text(encoding="utf-8") != text or services.builds.pdf_is_current(source) is not True:
                raise RevisionConflict("Material während des Exports geändert.")
            path = f"material/{i:02}.pdf"
            archive.writestr(path, data)
            label = ("Lösung · " if solution else "") + title
            links.append(f'<li><a href="{path}">{escape(label)}</a></li>')
        heading = "Unterricht · Lehrkraft" if teacher else "Unterrichtsmaterial"
        archive.writestr("index.html", f"""<!doctype html><html lang="de"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{heading}</title>
<style>body{{max-width:42rem;margin:8vh auto;padding:1rem;font:1.15rem/1.6 system-ui;color:#183748}}
li{{padding:.6rem}}a{{color:#06685f}}</style><h1>{heading}</h1><ol>{''.join(links)}</ol></html>""")
    buffer.seek(0)
    return buffer
