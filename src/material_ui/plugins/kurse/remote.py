"""Weiterleitung des Kurs-Plugins an den Server mit den Kursquellen."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from flask import Blueprint, jsonify, request


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def register_remote_routes(ctx, base_url: str, token: str) -> None:
    bp = Blueprint("remote_kurse_routes", __name__)
    base_url = base_url.rstrip("/")
    parsed = urlsplit(base_url)
    configured = (
        parsed.scheme == "https" and bool(parsed.hostname) and bool(token)
        and not (parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment)
    )
    opener = build_opener(NoRedirect())

    def failure(message, status):
        return jsonify(error={"message": message}), status

    def call(path, body=None):
        if not configured:
            return failure("Kursraum-Adresse und Sync-Token konfigurieren.", 503)
        data = json.dumps(body).encode() if body is not None else None
        upstream = Request(base_url + "/api/kursraum-sync" + path, data=data, headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        })
        try:
            with opener.open(upstream, timeout=20) as response:
                result = json.load(response)
                if not isinstance(result, dict):
                    raise ValueError("JSON-Objekt erwartet")
                if path == "/overview":
                    result["sourceBaseUrl"] = base_url + "/teacher/sources"
                return jsonify(result), response.status
        except HTTPError as error:
            with error:
                if error.code == 409:
                    return failure("Auf dem Kursserver läuft bereits ein Moodle-Auftrag.", 409)
                if error.code in {400, 404}:
                    return failure("Kurs, Ziel oder Auftrag auf dem Kursserver nicht gefunden.", error.code)
        except (URLError, TimeoutError, ValueError):
            pass
        return failure("Kursserver nicht erreichbar oder Zugang abgelehnt.", 502)

    @bp.get("/api/kurse/sync-overview")
    def overview():
        return call("/overview")

    @bp.post("/api/kurse/<slug>/remote-moodle")
    def moodle(slug):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", slug):
            return failure("Ungültiger Kursname.", 404)
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return failure("JSON-Objekt erwartet.", 400)
        return call("/courses/" + quote(slug, safe="") + "/moodle", {
            "target": body.get("target"), "operation": body.get("operation"),
            "chapter": body.get("chapter"),
        })

    @bp.get("/api/kurse/remote-jobs/<identifier>")
    def job(identifier):
        if not re.fullmatch(r"[a-f0-9]{32}", identifier):
            return failure("Ungültiger Auftrag.", 404)
        return call("/jobs/" + quote(identifier, safe=""))

    @bp.post("/api/kurse/new")
    def new_kurs():
        return failure("Kurse werden im Remote-Betrieb auf dem Kursserver angelegt.", 409)

    ctx.register_routes(bp)
