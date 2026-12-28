"""Förderplanung: private Förderpläne aus Rechenbaustein-Diagnosen erzeugen.

Die Oberfläche und API arbeiten ausschließlich mit Dateien unter
``foerderempfehlungen/``; die allgemeine Material-UI blended diesen Bereich weiter aus.
"""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, jsonify, request, send_file

from material_core import foerderplanung
from material_ui.errors import InvalidInput


def _json(daten: dict, status: int = 200):
    antwort = jsonify(daten)
    antwort.status_code = status
    antwort.headers["Cache-Control"] = "no-store"
    return antwort


def register(ctx):
    root = Path(ctx.config.root).resolve()
    bp = Blueprint("foerderplan", __name__, url_prefix="/api/plugins/foerderplan")

    def payload():
        daten = request.get_json(silent=True)
        if not isinstance(daten, dict):
            raise InvalidInput("JSON-Objekt erwartet.")
        return daten

    @bp.get("/einheiten")
    def einheiten():
        return _json({"einheiten": foerderplanung.verfuegbare_einheiten(root)})

    @bp.post("/vorschau")
    def vorschau():
        try:
            text = foerderplanung.erstelle_qmd(payload(), root)
        except ValueError as error:
            raise InvalidInput(str(error)) from error
        return _json({"qmd": text})

    @bp.post("/erzeugen")
    def erzeugen():
        daten = payload()
        pdf = daten.get("pdf") is True
        daten = {schluessel: wert for schluessel, wert in daten.items() if schluessel != "pdf"}
        try:
            ziele = foerderplanung.schreibe(daten, root, pdf=pdf)
        except ValueError as error:
            raise InvalidInput(str(error)) from error
        antwort = {art: pfad.relative_to(root).as_posix() for art, pfad in ziele.items()}
        antwort["dateien"] = {
            art: f"/api/plugins/foerderplan/datei?name={pfad.stem}&typ={art}" for art, pfad in ziele.items()
        }
        return _json(antwort)

    @bp.get("/datei")
    def datei():
        try:
            pfad = foerderplanung.datei_pfad(root, request.args.get("name", ""), request.args.get("typ", "pdf"))
        except ValueError as error:
            raise InvalidInput(str(error)) from error
        typ = "application/pdf" if pfad.suffix == ".pdf" else "text/markdown; charset=utf-8"
        antwort = send_file(pfad, mimetype=typ, as_attachment=True, download_name=pfad.name)
        antwort.headers["Cache-Control"] = "no-store"
        antwort.headers["X-Content-Type-Options"] = "nosniff"
        return antwort

    ctx.register_routes(bp)
