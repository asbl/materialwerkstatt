"""Regal, Seitenrendering und Zwischenspeicher für die Schulbuch-PDFs."""

from functools import lru_cache
from pathlib import Path
import re

import pymupdf

from material_ui.errors import InvalidInput
from material_ui.plugins.schulbuecher.contents import contents
from material_ui.plugins.schulbuecher.rendering import COVER_EDGE, PAGES, lock_for

SOURCE = Path("ressourcen/quellen")
BOOK_FOLDERS = {"schulbücher", "schulbuecher"}
ISBN = re.compile(r"\s*\(ISBN\s+([0-9X-]+)\)$", re.IGNORECASE)


def file_stamp(stat) -> str:
    """Dateiversion für URLs und Caches; ändert sich mit Inhalt und Zeitstempel."""
    return f"{stat.st_mtime_ns}-{stat.st_ctime_ns}-{stat.st_size}"


def is_book_relative(relative: Path) -> bool:
    """Nur PDFs unter `<fach>/schulbücher/…` im Quellordner sind Schulbücher."""
    return (not relative.is_absolute()
            and len(relative.parts) >= 3
            and relative.parts[1] in BOOK_FOLDERS
            and relative.suffix.lower() == ".pdf"
            and not any(part.startswith(".") for part in relative.parts))


def book_path(config, identifier: str) -> Path:
    relative = Path(identifier)
    candidate = config.root / SOURCE / relative
    if ("\0" in identifier or not is_book_relative(relative) or not config.is_visible(candidate)
            or candidate.resolve() != candidate or not candidate.is_file()):
        raise FileNotFoundError("Schulbuch nicht gefunden.")
    return candidate


def describe(relative: Path) -> dict:
    match = ISBN.search(relative.stem)
    return {
        "id": relative.as_posix(),
        "title": relative.stem[:match.start()] if match else relative.stem,
        "isbn": match[1] if match else "",
        "subject": relative.parts[0],
        "group": " / ".join(part.replace("-", " ") for part in relative.parts[2:-1]),
    }


@lru_cache(maxsize=1024)
def describe_book(config, relative: str, version: str):
    """Regaleintrag eines Buchs; zwischengespeichert bis sich die Datei ändert.

    `None` bedeutet: Die Datei liegt im Bücherordner, gilt aber nicht als Buch
    (Verlinkung nach außen, versteckter Pfad, keine PDF mehr).
    """
    try:
        book_path(config, relative)
    except FileNotFoundError:
        return None
    return {**describe(Path(relative)), "version": version}


def inventory(config) -> list[dict]:
    """Alle Bücher im Quellordner, sortiert nach Pfad; ein Dateistand je Buch."""
    source = config.root / SOURCE
    books = []
    for folder in sorted(BOOK_FOLDERS):
        for path in source.glob(f"*/{folder}/**/*"):
            if path.suffix.lower() != ".pdf":
                continue
            try:
                version = file_stamp(path.stat())
            except OSError:
                # Beim Durchlaufen können Dateien verschwinden (Sync, Cloud-Ablage).
                continue
            entry = describe_book(config, path.relative_to(source).as_posix(), version)
            if entry:
                books.append(dict(entry))
    return sorted(books, key=lambda book: book["id"])


def open_book(path: Path):
    try:
        pdf = pymupdf.open(path, filetype="pdf")
    except pymupdf.FileNotFoundError as error:
        raise FileNotFoundError("Schulbuch nicht gefunden.") from error
    except pymupdf.FileDataError as error:
        raise InvalidInput("Diese PDF-Datei konnte nicht gelesen werden.") from error
    if pdf.needs_pass or not pdf.page_count:
        pdf.close()
        raise InvalidInput("Das PDF ist geschützt oder enthält keine Seiten.")
    return pdf


def render_page(path: Path, number: int, edge: int) -> bytes:
    with open_book(path) as pdf:
        if not 1 <= number <= pdf.page_count:
            raise FileNotFoundError("Buchseite nicht gefunden.")
        page = pdf[number - 1]
        scale = edge / max(page.rect.width, page.rect.height)
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        return pixmap.tobytes("jpeg", jpg_quality=87)


def book_page(path: Path, version: str, number: int, edge: int) -> bytes:
    """Gerenderte Seite aus dem Cache; sonst rendern und ablegen."""
    key = (str(path), version, number, edge)
    data = PAGES.get(key)
    if data is not None:
        return data
    with lock_for(path):
        data = PAGES.get(key)
        if data is None:
            data = render_page(path, number, edge)
            PAGES.put(key, data)
    return data


def book_cover(path: Path, version: str) -> bytes:
    return book_page(path, version, 1, COVER_EDGE)


def text_cache_stamp(config, relative: str) -> str:
    """Stand des OCR-Manifests: ein neuer Textcache soll die Kapitel erneuern."""
    subject = Path(relative).parts[0]
    manifest = config.root / "wissen" / subject / "_system/manifest.json"
    try:
        return str(manifest.stat().st_mtime_ns)
    except OSError:
        return ""


@lru_cache(maxsize=64)
def book_metadata(config, relative: str, version: str, cache_stamp: str) -> dict:
    """Seitenzahl und Kapitel eines Buchs, zwischengespeichert bis Datei oder Textcache wechseln."""
    path = book_path(config, relative)
    with lock_for(path), open_book(path) as pdf:
        return {"pages": pdf.page_count, **contents(config, path, pdf)}


def clear_caches() -> None:
    describe_book.cache_clear()
    book_metadata.cache_clear()
    PAGES.clear()
