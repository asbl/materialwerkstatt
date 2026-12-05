"""Regal und Reader für Schulbuch-PDFs im Inhaltsordner."""

from hashlib import sha256
from io import BytesIO

from flask import Blueprint, request, send_file

from material_ui.errors import InvalidInput
from material_ui.plugins.schulbuecher.books import (
    book_cover, book_metadata, book_page, book_path, file_stamp, inventory, text_cache_stamp,
)


def register(ctx):
    config = ctx.config
    scope = sha256(config.root.as_posix().encode()).hexdigest()[:16]
    bp = Blueprint("schulbuecher", __name__, url_prefix="/api/plugins/schulbuecher")

    def versioned(response, version):
        """Nur Adressen mit passender Dateiversion dürfen im Browser-Cache liegen.

        Gleiches Muster wie /api/pdf: Die Version steckt in der Adresse, deshalb ist
        eine dauerhafte Ablage unbedenklich; ohne passende Version wird nicht gecacht.
        """
        response.headers["Cache-Control"] = (
            "private, max-age=31536000, immutable" if request.args.get("v") == version else "no-store")
        return response

    @bp.get("/books")
    def books():
        return {"scope": scope, "books": inventory(config)}

    @bp.get("/book")
    def book():
        identifier = request.args.get("id", "")
        path = book_path(config, identifier)
        metadata = book_metadata(config, identifier, file_stamp(path.stat()), text_cache_stamp(config, identifier))
        return dict(metadata)

    @bp.get("/cover")
    def cover():
        identifier = request.args.get("id", "")
        path = book_path(config, identifier)
        version = file_stamp(path.stat())
        return versioned(send_file(BytesIO(book_cover(path, version)), mimetype="image/jpeg"), version)

    @bp.get("/page/<int:number>")
    def page(number):
        identifier = request.args.get("id", "")
        path = book_path(config, identifier)
        edge = request.args.get("edge", 1440, type=int)
        if edge not in {1440, 2160, 3000}:
            raise InvalidInput("Ungültige Bildauflösung.")
        version = file_stamp(path.stat())
        return versioned(send_file(BytesIO(book_page(path, version, number, edge)), mimetype="image/jpeg"), version)

    @bp.get("/pdf")
    def pdf():
        path = book_path(config, request.args.get("id", ""))
        version = file_stamp(path.stat())
        return versioned(send_file(path, mimetype="application/pdf", download_name=path.name), version)

    ctx.register_routes(bp)
