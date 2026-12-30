"""Nur die lokalen Programme freigeben. Sitzungen und Scans bleiben privat."""
from pathlib import Path

from flask import abort, send_file

ASSETS = frozenset("""
    index.html editor.html projekt.css layout.js archiv.js omr.js omr-alt.js
    vorlagen.js scan.js texte.js bericht.js app.js editor.js protokoll.js
    entwicklung.js analyse.js lib/pdf.min.js lib/pdf.worker.min.js lib/ocr-paket.js
    original.pdf lib/ocr-HINWEISE.txt lib/pdfjs-LICENSE.txt lib/tesseract-LICENSE.txt
""".split())


def register_umfragen(app, directory: Path) -> bool:
    root = directory.resolve()
    if not all((root / name).is_file() for name in ("index.html", "editor.html", "app.js")):
        return False

    @app.get("/umfragen/<path:asset>")
    def umfrage_asset(asset: str):
        if asset not in ASSETS:
            abort(404)
        path = root / asset
        if path.resolve() != path or not path.is_file():
            abort(404)
        return send_file(path, conditional=True)

    return True
