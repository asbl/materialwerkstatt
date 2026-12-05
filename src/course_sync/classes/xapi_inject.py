"""xAPI-lite-Inject für statische H5P-Player (Online-Material-Server).

h5p-standalone liest `window.H5PIntegration.lrs` (endpoint + auth). Der Schüler-Code
steht im `sessionStorage` (Schlüssel "code", von der Einstiegsseite aus dem URL-Fragment
`#code=…` gesetzt — nie im Query-String, damit er nicht in Server-Logs landet). Ohne
Code wird nichts injiziert: Die Seite verhält sich wie bisher (reine Lokal-Nutzung).

Server-seitig (xAPI-lite, `POST /xapi/statements`): Auth per Basic-User, der Code steht
im User-Namen (`Basic base64(<code>:xapi)`), das Passwort wertet der Server nicht aus.
"""

from __future__ import annotations

import json

MARKER = "data-xapi-lrs"
SESSION_KEY = "code"


def xapi_lrs_script(endpoint: str) -> str:
    """Inline-<script>, das `H5PIntegration.lrs` vor dem H5P-Bootstrap setzt."""
    return (
        f"<script {MARKER}>\n"
        "(function () {\n"
        '  var code = "";\n'
        "  try { code = sessionStorage.getItem(" + json.dumps(SESSION_KEY) + ') || ""; } catch (e) {}\n'
        "  if (!code) return;\n"
        "  window.H5PIntegration = window.H5PIntegration || {};\n"
        "  window.H5PIntegration.lrs = {\n"
        f"    endpoint: {json.dumps(endpoint)},\n"
        '    auth: "Basic " + btoa(code + ":xapi")\n'
        "  };\n"
        "})();\n"
        "</script>"
    )


def inject_xapi_lrs(html_text: str, endpoint: str) -> str:
    """Fügt den LRS-Inject vor dem h5p-standalone-Bootstrap ein.

    Idempotent (Marker verhindert Dopplung); ohne Endpoint oder bereits vorhandenem
    Marker bleibt der Text unverändert. Fallback ohne main.bundle.js: vor </body>.
    """
    if not endpoint or MARKER in html_text:
        return html_text
    script = xapi_lrs_script(endpoint)
    anchor = html_text.find("main.bundle.js")
    if anchor != -1:
        start = html_text.rfind("<script", 0, anchor)
        if start != -1:
            return html_text[:start] + script + "\n        " + html_text[start:]
    body = html_text.find("</body>")
    if body != -1:
        return html_text[:body] + "      " + script + "\n" + html_text[body:]
    return html_text + "\n" + script
