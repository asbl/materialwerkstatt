"""Druckempfehlung für den aktuellen Dokument-PDF (siehe material_core.print_empfehlung)."""

from __future__ import annotations

from datetime import date

from flask import jsonify, request
from werkzeug.exceptions import NotFound

from material_core.print_empfehlung import empfehlung
from material_ui.catalog import UNIT_MANIFEST
from material_ui.errors import InvalidInput


def _print_groups(units, source, root, today):
    year = today.year - (today.month < 8)
    unit_groups = set()
    material_groups = set()
    for folder in source.parents:
        if not folder.is_relative_to(root / 'unterricht'):
            break
        if not (folder / UNIT_MANIFEST).is_file():
            continue
        try:
            unit = units.read(units.folder(folder.relative_to(root).as_posix()), sources=[source])
        except (InvalidInput, OSError):
            continue
        local_groups = set()
        for use in unit['data'].get('einsatz', []):
            if not f'{year}-08-01' <= use['datum'] < f'{year + 1}-08-01':
                continue
            group = use.get('lerngruppe', '').strip()
            if not group:
                continue
            if use.get('material') == source.relative_to(folder).as_posix():
                material_groups.add(group)
            elif not use.get('material'):
                local_groups.add(group)
        if not unit_groups:
            unit_groups = local_groups
    return sorted(material_groups or unit_groups)


def register_print_routes(app, runtime):
    config = runtime.config
    builds = runtime.services.builds

    @app.get("/api/print-empfehlung")
    def print_empfehlung():
        source = config.safe_path(request.args.get("path", ""))
        if source.suffix.lower() not in {".qmd", ".md"} or not source.is_file():
            raise NotFound("Dokument nicht gefunden.")
        pdf_path = None
        pdf_arg = request.args.get("pdf", "")
        if pdf_arg:
            candidate = config.safe_path(pdf_arg)
            if candidate.suffix.lower() == ".pdf" and candidate.is_file():
                pdf_path = candidate
        if pdf_path is None:
            pdf_path = builds.find_pdf(source)
        if pdf_path is None or not pdf_path.is_file():
            raise NotFound("Noch kein PDF für dieses Dokument vorhanden.")
        result = empfehlung(pdf_path, source_path=source)
        result['lerngruppen'] = _print_groups(runtime.services.units, source, config.root, date.today())
        return jsonify(result)
