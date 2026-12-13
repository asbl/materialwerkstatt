"""Druckempfehlung für den aktuellen Dokument-PDF (siehe material_core.print_empfehlung)."""

from __future__ import annotations

from flask import jsonify, request
from werkzeug.exceptions import NotFound

from material_core.print_empfehlung import empfehlung
from material_ui.errors import InvalidInput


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
        return jsonify(empfehlung(pdf_path, source_path=source))
