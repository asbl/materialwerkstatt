"""Kapitel aus PDF-Gliederungen oder bereits vorhandenen OCR-Texten."""

from collections import Counter
from itertools import islice
import json
import logging
import re
import unicodedata

logger = logging.getLogger(__name__)

CONTENTS_LABEL = re.compile(r"^(?:\d+\s+)?(?:inhalt(?:sverzeichnis)?)(?:\s+\d+)?$", re.IGNORECASE)
FIRST_SECTION = re.compile(r"^(\d{1,2})\s*\.\s*1(?!\d)[.\s]*")
PAGE_NUMBER = re.compile(r"\s+\d{1,4}$")
CHAPTER_TITLE = re.compile(r"^(\d{1,2})\s+([^\W\d_].*)$")
SECTION_NUMBER = re.compile(r"^\d{1,2}\s*\.\s*\d+")
SECTION_HEADING = re.compile(r"^(\d{1,2})\s*\.\s*(\d+)\s+(.+)$")
LEADING_NOISE = re.compile(r"^[\]\[()|]+\s*")
DOT_LEADER = re.compile(r"\.{3,}|[_|]{2,}")
# Klammern, Striche und Rechenzeichen stammen aus Formeln im erkannten Text, nicht
# aus Kapiteltiteln; ihre Anwesenheit verrät eine falsch erkannte Überschrift.
FORMULA = re.compile(r"[\[\]{}|<>\\]")
SUPPLEMENT = re.compile(
    r"^(?:bleib\s+fit|bist\s+du\s+fit|check[ -]?up|fokus|selbstlernen|vermischte\s+aufgaben)\b",
    re.IGNORECASE,
)

# Inhaltsverzeichnis steht bei Schulbüchern in den ersten Seiten; Kapitelüberschriften
# folgen auf den Verzeichnisseiten (Überschriften können umbrechen).
TOC_LIMIT = 20
TOC_PAGES = 8
# Anteil der Kapitel, deren Sprungziel durch die gedruckte Seitenzahl bestätigt ist.
CONFIRMED_SHARE = 0.6


def pdf_outline(pdf):
    root = []
    stack = [(0, root)]
    for level, title, page in pdf.get_toc():
        while stack[-1][0] >= level and len(stack) > 1:
            stack.pop()
        node = {"title": title.strip(), "page": page if 1 <= page <= pdf.page_count else None, "children": []}
        stack[-1][1].append(node)
        stack.append((level, node["children"]))

    def remove_empty(nodes):
        for node in nodes:
            node["children"] = list(remove_empty(node["children"]))
            if node["title"] and (node["page"] or node["children"]):
                yield node
            else:
                yield from node["children"]

    return list(remove_empty(root))


def cached_text(config, path):
    """Erkannter Text aus der Wissensbasis, sofern Manifest und Cache zur Datei passen.

    Fehlende Einträge sind normal (Buch noch nicht erkannt); unlesbare Manifeste oder
    fehlende Cache-Dateien dagegen werden protokolliert, weil sie sonst als „kein Text“
    erscheinen und die Kapitelerkennung stillschweigend leer bleibt.
    """
    relative = path.relative_to(config.root)
    subject = relative.parts[2] if len(relative.parts) > 2 else ""
    base = config.root / "wissen"
    manifest = base / subject / "_system/manifest.json"
    try:
        documents = json.loads(manifest.read_text(encoding="utf-8"))["dokumente"]
    except FileNotFoundError:
        logger.debug("Kein OCR-Manifest für Fach %s", subject)
        return {}
    except (OSError, ValueError, KeyError, TypeError) as error:
        logger.warning("OCR-Manifest %s nicht lesbar: %s", manifest, error)
        return {}
    if not isinstance(documents, list):
        logger.warning("OCR-Manifest %s führt keine Dokumentliste.", manifest)
        return {}
    entry = next((item for item in documents if isinstance(item, dict)
                  and item.get("pfad") == relative.as_posix()), None)
    if entry is None:
        logger.debug("Kein OCR-Eintrag für %s", relative.as_posix())
        return {}
    try:
        stamp = path.stat()
    except OSError as error:
        logger.warning("Buchdatei %s nicht lesbar: %s", relative.as_posix(), error)
        return {}
    key = entry.get("sha256")
    mtime = entry.get("mtime_ns")
    # Synchronisierte Dateien können auf ganze Sekunden gerundete Zeitstempel haben.
    if (stamp.st_size != entry.get("groesse") or not isinstance(mtime, int)
            or stamp.st_mtime_ns // 10**9 != mtime // 10**9
            or not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key)):
        logger.debug("OCR-Cache passt nicht zu %s (Datei geändert)", relative.as_posix())
        return {}
    cache = base / ".cache/text" / (key + ".jsonl")
    try:
        with cache.open(encoding="utf-8") as lines:
            return {row["p"]: row["t"] for row in map(json.loads, lines)
                    if type(row.get("p")) is int and isinstance(row.get("t"), str)}
    except FileNotFoundError:
        logger.warning("OCR-Text zu %s fehlt: %s", relative.as_posix(), cache)
        return {}
    except (OSError, ValueError) as error:
        logger.warning("OCR-Text zu %s nicht lesbar: %s", relative.as_posix(), error)
        return {}


def text_lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def key_words(text):
    folded = unicodedata.normalize("NFKD", text.casefold())
    letters = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(re.findall(r"[^\W\d_]+", letters))


def is_usable_title(title):
    """Kapiteltitel auf Brauchbarkeit prüfen.

    Kurze Titel („Daten“, „Brüche“) sind gültig. Verworfen werden Punkte-Führungslinien,
    Trennzeichenflächen, überwiegend aus Ziffern bestehende Zeilen und Text, in dem
    Buchstaben gegenüber Zeichenresten der Texterkennung untergehen.
    """
    cleaned = title.strip(" ._-|·:")
    if not 2 <= len(cleaned) <= 80 or DOT_LEADER.search(cleaned) or FORMULA.search(cleaned):
        return False
    letters = sum(char.isalpha() for char in cleaned)
    visible = sum(not char.isspace() for char in cleaned)
    return letters >= 2 and letters >= 0.6 * visible


def section_heading(line):
    """Unterkapitelzeile des Inhaltsverzeichnisses: „1.2 Zählen 7“."""
    match = SECTION_HEADING.match(line)
    if not match:
        return None
    rest = match[3]
    printed = PAGE_NUMBER.search(rest)
    title = PAGE_NUMBER.sub("", rest).strip(" ._-|")
    if not is_usable_title(title) or SUPPLEMENT.match(title):
        return None
    chapter, section = int(match[1]), match[2]
    return chapter, section, title, int(printed[0]) if printed else None


def contents_pages(pages):
    return {number for number in range(2, TOC_LIMIT + 1)
            if any(CONTENTS_LABEL.fullmatch(line) for line in pages.get(number, []))}


def printed_offset(pages):
    offsets = Counter()
    for number, lines in pages.items():
        for label in set(lines[:2] + lines[-2:]):
            if label.isdecimal() and len(label) <= 4 and 0 <= number - int(label) <= 24:
                offsets[number - int(label)] += 1
    ranked = offsets.most_common(2)
    if ranked and ranked[0][1] >= 5 and (len(ranked) == 1 or ranked[0][1] >= ranked[1][1] * 2):
        return ranked[0][0]
    return None


def scan_outline(text, page_count):
    """Kapitelanfänge aus erkanntem Text.

    Rückgabe: (Kapitel, Seite des Inhaltsverzeichnisses, Konfidenz). Die Konfidenz ist
    „high“, wenn die gedruckten Seitenzahlen die Sprungziele bestätigen und die
    Kapitelnummern lückenlos sind; sonst „low“ – die Oberfläche bittet dann um Prüfung.
    """
    pages = {number: text_lines(value) for number, value in text.items() if 1 <= number <= page_count}
    marked = contents_pages(pages)
    if not marked:
        return [], None, None
    toc = min(marked)
    headings = {}
    subsections = {}
    last = toc
    for number in range(toc, min(toc + TOC_PAGES, page_count) + 1):
        lines = pages.get(number, [])
        sections = [(index, match) for index, line in enumerate(lines) if (match := FIRST_SECTION.match(line))]
        if not sections and number not in marked:
            break
        last = number
        for index, match in sections:
            if not index:
                continue
            chapter = match[1]
            title_index = index - 1
            while title_index >= 0 and SUPPLEMENT.match(lines[title_index]):
                title_index -= 1
            if title_index < 0:
                continue
            raw_title = lines[title_index]
            if SECTION_NUMBER.match(raw_title) or CONTENTS_LABEL.fullmatch(raw_title):
                continue
            prefix = re.search(rf"(?:^|\W){chapter}[.A-Za-z]?\s+[|_ .]*(?=[^\W\d_])", raw_title)
            title = raw_title[prefix.end():] if prefix else LEADING_NOISE.sub("", raw_title)
            printed = PAGE_NUMBER.search(title)
            title = PAGE_NUMBER.sub("", title).strip(" ._-|")
            section = PAGE_NUMBER.sub("", lines[index][match.end():]).strip(" ._-")
            if is_usable_title(title) and not SUPPLEMENT.match(title):
                headings.setdefault(int(chapter), (title, int(printed[0]) if printed else None, section))
        for index, line in enumerate(lines):
            match = CHAPTER_TITLE.match(line)
            if not match or SUPPLEMENT.match(match[2]):
                continue
            following = lines[index + 1:index + 5]
            if not any(re.match(rf"^{match[1]}\s*\.\s*2(?!\d)", item) for item in following):
                continue
            printed = PAGE_NUMBER.search(match[2])
            title = PAGE_NUMBER.sub("", match[2]).strip(" ._-|")
            if is_usable_title(title):
                headings.setdefault(int(match[1]), (title, int(printed[0]) if printed else None, ""))
        for line in lines:
            found = section_heading(line)
            if found:
                subsections.setdefault(found[:2], found[2:])

    if not headings:
        return [], toc, None
    offset = printed_offset(pages)
    outline = []
    by_chapter = {}
    after = last
    confirmed = 0
    numbers = []
    for chapter, (title, printed, section) in sorted(headings.items()):
        title_key = key_words(title)
        section_key = key_words(section)
        first_section = None
        best_match = None
        for page in range(after + 1, page_count + 1):
            lines = pages.get(page, [])
            leading = [(line, " ".join(lines[index:index + 2])) for index, line in enumerate(islice(lines, 6))]
            if any(key_words(line) == title_key or key_words(pair) == title_key for line, pair in leading):
                best_match = page
                break
            if len(section_key) >= 8 and any(key_words(line) == section_key for line, _ in leading):
                first_section = page
                break
        expected = printed + offset if printed is not None and offset is not None else None
        destination = best_match or first_section
        found_printed = bool(destination and expected is not None and destination == expected)
        if destination and expected is not None and after < expected <= page_count and abs(destination - expected) <= 5:
            destination = expected
            found_printed = True
        if destination:
            confirmed += found_printed
            numbers.append(chapter)
            node = {"title": f"{chapter} {title}", "page": destination, "children": []}
            if printed is not None:
                node["printedPage"] = printed
            outline.append(node)
            by_chapter[chapter] = node
            after = destination
    if not outline:
        return [], toc, None

    # Unterkapitel stehen im Inhaltsverzeichnis als „1.1 …“. Sie werden im Text
    # der ersten Seiten gesucht und unter ihrem Kapitel einsortiert.
    for (chapter, section), (title, printed) in sorted(
            subsections.items(), key=lambda item: (item[0][0], int(item[0][1]))):
        parent = by_chapter.get(chapter)
        if not parent:
            continue
        start = parent["page"]
        later = [node["page"] for node in outline if node["page"] > start]
        limit = min(later) - 1 if later else page_count
        if start >= limit:
            continue
        title_key = key_words(title)
        expected = printed + offset if printed is not None and offset is not None else None
        destination = None
        for number in range(start + 1, limit + 1):
            lines = pages.get(number, [])
            leading = [(line, " ".join(lines[index:index + 2])) for index, line in enumerate(islice(lines, 6))]
            if any(key_words(line) == title_key or key_words(pair) == title_key for line, pair in leading):
                destination = number
                break
        if not destination:
            continue
        if expected is not None and start < expected <= limit and abs(destination - expected) <= 5:
            destination = expected
        child = {"title": f"{chapter}.{section} {title}", "page": destination, "children": []}
        if printed is not None:
            child["printedPage"] = printed
        parent["children"].append(child)
    for node in outline:
        node["children"].sort(key=lambda child: child["page"])

    gaps = numbers != list(range(numbers[0], numbers[0] + len(numbers)))
    confidence = "high" if confirmed >= CONFIRMED_SHARE * len(outline) and not gaps else "low"
    return outline, toc, confidence


def contents(config, path, pdf):
    outline = pdf_outline(pdf)
    if outline:
        return {"outline": outline, "tocPage": None, "outlineSource": "pdf", "outlineConfidence": "high"}
    pages = cached_text(config, path)
    if not pages:
        front_count = min(TOC_LIMIT, pdf.page_count)
        pages = {index + 1: pdf[index].get_text(sort=True) for index in range(front_count)}
        if contents_pages({number: text_lines(text) for number, text in pages.items()}):
            pages.update((index + 1, pdf[index].get_text(sort=True)) for index in range(front_count, pdf.page_count))
    outline, toc, confidence = scan_outline(pages, pdf.page_count)
    return {"outline": outline, "tocPage": toc,
            "outlineSource": "text" if outline else None,
            "outlineConfidence": confidence}
