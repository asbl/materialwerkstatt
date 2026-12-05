"""Kapitel aus PDF-Gliederungen oder bereits vorhandenen OCR-Texten."""

from collections import Counter
from itertools import islice
import json
import logging
import re
import shutil
import subprocess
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
# Verzeichnisse ohne Kapitelnummern listen „Titel … Seitenzahl“ (auch „12–13“).
LISTING_ENTRY = re.compile(
    r"^(?P<title>.+?)\s+(?P<start>\d{1,3})(?:\s*[-–—]\s*(?P<end>\d{1,3}))?\s*[.,;:/]?$"
)
# Manche Verzeichnisse setzen die Seitenzahl in die Folgezeile unter die Punktlinie.
NUMBER_LINE = re.compile(r"^(\d{1,3})(?:\s*[-–—]\s*\d{1,3})?[.,;:/]?$")
# Seitenzahlen stehen in Kopf- oder Fußzeile, oft neben einem Kolumnentitel.
PAGE_HEAD = re.compile(r"^(\d{1,4})(?:\s+[^\W\d_]|\s*$)")
PAGE_FOOT = re.compile(r"[^\W\d_]\s+(\d{1,4})$")
# Einzelwörter, die als Zeilenrest keine Kapitelüberschrift bezeichnen.
LISTING_STOPWORDS = {"kapitel", "teil", "band", "inhalt", "seite", "übersicht"}
LISTING_MIN_ENTRIES = 5
# Ohne „Inhalt“-Überschrift zählt nur eine dichte Punktlinien-Seite als Verzeichnis;
# einzelne Lücken zum Ausfüllen auf Aufgabenseiten bleiben so außen vor.
LISTING_MIN_DOTTED = 8
# Verzeichnisse mit getrennten Spalten (Titelblock neben Zahlenblock) brauchen die
# Wortpositionen; die Zahlen stehen dort in einer eigenen Spalte.
NUMBER_CELL = re.compile(r"^(\d{1,3})(?:\s*[-–—]\s*\d{1,3})?[.,;:/]?$")
WORDS_DPI = 200
# Seiten, die erst nach dem Verzeichnis kommen, werden für die Spaltenerkennung
# nicht mehr ausgewertet; die Texterkennung läuft nur auf verdächtigen Frontseiten.
LAYOUT_OCR_LIMIT = 4
# Texterkennung ist der teuerste Schritt; je Buch werden höchstens so viele Seiten
# erkannt, auch wenn weitere Seiten nach einem Verzeichnis aussehen.
LAYOUT_OCR_PAGES = 4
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


LISTING_TRIM = " .,;:_-|·:–—\"'»«‚“”‘’"


def listing_title(raw):
    """Titelzeile eines Verzeichnisses ohne Kapitelnummer bereinigen."""
    title = DOT_LEADER.sub(" ", raw)
    title = LEADING_NOISE.sub("", title)
    # OCR-Kästchen vor Aufgaben („O Vielfache bestimmen“, „O _ Primzahlen“).
    title = re.sub(r"^[O0]\s*[_|·:.\-–—]*\s*(?=[A-ZÄÖÜ])", "", title)
    # Ein einzelner Buchstabe vor dem Titel ist ein Erkennungsrest aus der
    # Spaltenmarkierung („B Zehn hoch“, „E] Training“).
    title = re.sub(r"^[A-Za-zÄÖÜäöüß]\s*[\]\[(){}|.,:;\-–—]*\s+(?=[A-ZÄÖÜ])", "", title)
    title = title.strip(LISTING_TRIM)
    # Ein einzelner Buchstabe oder eine Symbolfolge am Ende ist ein Erkennungsrest.
    if len(title.split()) > 2:
        title = re.sub(r"\s+[A-Za-zÄÖÜäöüß]\s*$", "", title)
    title = re.sub(r"\s+\?\s*$", "", title)
    title = re.sub(r"[\s©®™•·|;:,_.\-–—]+$", "", title)
    return title.strip(LISTING_TRIM)


def is_listing_title(title):
    """Nur überschriftenartige Zeilen als Kapitel zulassen.

    Übungsseiten enden ebenfalls häufig auf einer Zahl („Rechne 4“). Verworfen
    werden deshalb Zeilen, die klein schreiben, nur aus einem Stichwort bestehen
    oder wie eine Aufgabenanweisung aussehen.
    """
    if not is_usable_title(title) or SUPPLEMENT.match(title) or CONTENTS_LABEL.fullmatch(title):
        return False
    letters = [char for char in title if char.isalpha()]
    if not letters or not letters[0].isupper():
        return False
    return title.casefold().strip(" .;:") not in LISTING_STOPWORDS


def listing_page_entries(lines):
    """Einträge einer Verzeichnisseite: „Titel … Zahl“ oder Punktlinie + Folgezeile."""
    found = []
    for index, line in enumerate(lines):
        match = LISTING_ENTRY.match(line)
        if match:
            title = listing_title(match.group("title"))
            start = int(match.group("start"))
            if is_listing_title(title) and 1 <= start <= 400:
                found.append((title, start))
            continue
        # Punktlinie ohne Zahl am Zeilenende: die Seitenzahl steht darunter.
        if not DOT_LEADER.search(line) or index + 1 >= len(lines):
            continue
        number = NUMBER_LINE.fullmatch(lines[index + 1])
        if not number:
            continue
        title = listing_title(line)
        start = int(number.group(1))
        if is_listing_title(title) and 1 <= start <= 400:
            found.append((title, start))
    return found


def word_lines(words):
    """Wörter nach Zeilen ordnen; die Toleranz folgt der Schrifthöhe."""
    cleaned = [(word[0], word[1], word[2], word[3], word[4].strip())
               for word in words if word[4].strip()]
    if not cleaned:
        return [], 10.0
    heights = sorted(word[3] - word[1] for word in cleaned if word[3] > word[1])
    height = heights[len(heights) // 2] if heights else 10.0
    tolerance = max(1.0, height * 0.6)
    lines = []
    for word in sorted(cleaned, key=lambda item: ((item[1] + item[3]) / 2, item[0])):
        center = (word[1] + word[3]) / 2
        if lines and abs(center - lines[-1]["y"]) <= tolerance:
            lines[-1]["words"].append(word)
        else:
            lines.append({"y": center, "words": [word]})
    for line in lines:
        line["words"].sort(key=lambda word: word[0])
    return lines, height


def line_cells(line, height):
    """Zellen einer Zeile: Wörter, die durch größere Lücken getrennt sind."""
    cells = []
    gap = max(2.0, height * 1.2)
    for word in line["words"]:
        if cells and word[0] - cells[-1]["x1"] <= gap:
            cells[-1]["text"] += " " + word[4]
            cells[-1]["x1"] = max(cells[-1]["x1"], word[2])
        else:
            cells.append({"x0": word[0], "x1": word[2], "text": word[4], "y": line["y"]})
    return cells


def rising_share(values):
    if len(values) < 2:
        return 1.0
    rising = sum(1 for before, after in zip(values, values[1:]) if after >= before)
    return rising / (len(values) - 1)


def page_number_columns(cells, height):
    """Zahlenzellen nach ihrer rechten Kante bündeln.

    Als Zahlenspalte zählt nur eine Spalte mit genügend Einträgen, die in
    Leserichtung ansteigen; Ziffern aus Abbildungen bilden keine solche Reihe.
    """
    numbers = []
    for cell in cells:
        match = NUMBER_CELL.fullmatch(cell["text"])
        if not match:
            continue
        value = int(match.group(1))
        if 1 <= value <= 400:
            numbers.append({"y": cell["y"], "x0": cell["x0"], "x1": cell["x1"], "value": value})
    tolerance = max(2.0, height * 1.2)
    columns = []
    for number in sorted(numbers, key=lambda item: item["y"]):
        for column in columns:
            if abs(column["x1"] - number["x1"]) <= tolerance:
                column["rows"].append(number)
                break
        else:
            columns.append({"x1": number["x1"], "rows": [number]})
    return [column for column in columns
            if len(column["rows"]) >= LISTING_MIN_DOTTED
            and rising_share([row["value"] for row in column["rows"]]) >= 0.8]


def text_columns(cells, limit, height):
    """Textzellen links der Zahlenspalte nach ihrem linken Rand bündeln."""
    tolerance = max(2.0, height * 1.2)
    columns = []
    for cell in sorted((cell for cell in cells
                        if cell["x1"] < limit - height and any(char.isalpha() for char in cell["text"])),
                       key=lambda item: (item["x0"], item["y"])):
        for column in columns:
            if abs(column["x0"] - cell["x0"]) <= tolerance:
                column["cells"].append(cell)
                break
        else:
            columns.append({"x0": cell["x0"], "cells": [cell]})
    columns.sort(key=lambda column: column["x0"])
    return columns


def pair_column_entries(cells, numbers, height):
    """Titelzellen der Seite den nächstgelegenen Seitenzahlen zuordnen.

    Der nächste Titel gehört zur nächsten Seitenzahl; umgebrochene Titel liefern
    mehrere Zellen und werden in Leserichtung verbunden. Zellen weit weg von jeder
    Seitenzahl (Kopfzeile, Abbildungstext) entfallen.
    """
    positions = [number["y"] for number in numbers]
    gaps = sorted(after - before for before, after in zip(positions, positions[1:])
                  if after - before > height * 0.5)
    spacing = gaps[len(gaps) // 2] if gaps else height * 3
    limit = spacing * 0.6
    grouped = [[] for _ in numbers]
    for cell in cells:
        distances = [abs(cell["y"] - number["y"]) for number in numbers]
        index = min(range(len(numbers)), key=lambda item: distances[item])
        if distances[index] <= limit:
            grouped[index].append(cell)
    entries = []
    for index, number in enumerate(numbers):
        near = sorted(grouped[index], key=lambda cell: (cell["y"], cell["x0"]))
        if not near:
            continue
        title = listing_title(" ".join(cell["text"] for cell in near))
        if is_listing_title(title):
            entries.append((title, number["value"]))
    return entries


def column_entries(words):
    """Einträge eines Verzeichnisses mit getrennten Titel- und Zahlenspalten."""
    lines, height = word_lines(words)
    cells = [cell for line in lines for cell in line_cells(line, height)]
    columns = page_number_columns(cells, height)
    if not columns:
        return []
    # Die linke der brauchbaren Zahlenspalten gehört zum Verzeichnis; weitere
    # Spalten (etwa Übungsseiten) stehen weiter rechts.
    numbers = sorted(min(columns, key=lambda column: column["x1"])["rows"],
                     key=lambda item: item["y"])
    limit = min(number["x0"] for number in numbers)
    columns = text_columns(cells, limit, height)
    # Spaltenmarkierungen stehen dicht vor dem Titel und bilden eigene Zellen;
    # benachbarte Textspalten gehören deshalb zusammen.
    merged = []
    for column in columns:
        if merged and column["x0"] - merged[-1]["x0"] <= height * 3.5:
            merged[-1]["cells"].extend(column["cells"])
        else:
            merged.append(column)
    for column in merged:
        entries = pair_column_entries(column["cells"], numbers, height)
        if (len(entries) >= LISTING_MIN_DOTTED
                and rising_share([value for _, value in entries]) >= 0.8):
            return sorted(set(entries), key=lambda entry: entry[1])
    return []


def looks_like_listing(lines):
    """Frontseite, deren Text nach einem Verzeichnis aussieht (für gezielte OCR)."""
    bare = sum(1 for line in lines if NUMBER_LINE.fullmatch(line))
    dotted = sum(1 for line in lines if DOT_LEADER.search(line))
    return bare >= 4 or dotted >= 3


def ocr_words(page):
    """Wortpositionen einer gescannten Seite über tesseract ermitteln."""
    binary = shutil.which("tesseract")
    if not binary:
        return []
    try:
        image = page.get_pixmap(dpi=WORDS_DPI).tobytes("png")
        # psm 3 (automatische Segmentierung) trennt die Spalten eines Verzeichnisses;
        # psm 6 verschmilzt sie zu einem Block und verliert die Seitenzahlen.
        result = subprocess.run(
            [binary, "stdin", "stdout", "-l", "deu", "--psm", "3", "tsv"],
            input=image, capture_output=True, timeout=60, check=False)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        logger.debug("Texterkennung für Verzeichnis fehlgeschlagen: %s", error)
        return []
    words = []
    scale = 72.0 / WORDS_DPI
    for row in result.stdout.decode("utf-8", "replace").splitlines()[1:]:
        fields = row.split("\t")
        if len(fields) < 12 or not fields[11].strip():
            continue
        try:
            left, top, width, height = (int(value) for value in fields[6:10])
        except ValueError:
            continue
        words.append((left * scale, top * scale, (left + width) * scale,
                      (top + height) * scale, fields[11].strip()))
    return words


def page_words(pdf, number, allow_ocr):
    """Wortpositionen einer Seite aus der Textebene, sonst bei Bedarf aus OCR."""
    page = pdf[number - 1]
    words = page.get_text("words")
    if words:
        return [(word[0], word[1], word[2], word[3], word[4]) for word in words]
    return ocr_words(page) if allow_ocr else []


def entries_outline(entries, toc, last_page, offset, page_count):
    """Kapitel aus Verzeichniseinträgen und bekanntem Seitenversatz bauen."""
    outline = []
    for title, printed in entries:
        page = printed + offset
        # Kapitel beginnen hinter dem Verzeichnis; verlesene Seitenzahlen davor
        # (etwa 11 → 1) würden sonst auf die Titelseite springen.
        if last_page < page <= page_count:
            outline.append({"title": title, "page": page, "printedPage": printed})
    # Ein falsch geschätzter Versatz lässt fast alle Einträge aus dem Buch fallen;
    # dann ist das Verzeichnis nicht brauchbar.
    if len(outline) < LISTING_MIN_ENTRIES or len(outline) < 0.5 * len(entries):
        return [], toc, None
    return outline, toc, "low"


def layout_outline(pages, pdf):
    """Kapitel aus Verzeichnissen mit getrennten Titel- und Zahlenspalten.

    Die Wortpositionen stammen aus der Textebene des PDFs; gescannte Frontseiten
    werden nur dann nachträglich erkannt, wenn ihr Text wie ein Verzeichnis aussieht.
    """
    entries = []
    toc = None
    last_page = 0
    leerlauf = 0
    ocr_budget = LAYOUT_OCR_PAGES
    for number in range(2, min(TOC_LIMIT, pdf.page_count) + 1):
        lines = text_lines(pages.get(number, ""))
        # Nur Seiten ohne Textebene kosten eine Erkennung; das Budget hält die
        # Laufzeit je Buch planbar, auch wenn viele Seiten nach Verzeichnis aussehen.
        allow_ocr = (ocr_budget > 0
                     and not pdf[number - 1].get_text("words")
                     and (looks_like_listing(lines) or (not lines and number <= LAYOUT_OCR_LIMIT)))
        if allow_ocr:
            ocr_budget -= 1
        found = column_entries(page_words(pdf, number, allow_ocr))
        if len(found) < LISTING_MIN_DOTTED:
            # Das Verzeichnis steht zusammenhängend; zwei Seiten ohne Einträge
            # beenden die Suche, damit keine weiteren Seiten erkannt werden müssen.
            if toc is not None:
                leerlauf += 1
                if leerlauf >= 2:
                    break
            continue
        leerlauf = 0
        if toc is None:
            toc = number
        last_page = number
        for entry in found:
            if not entries or entries[-1] != entry:
                entries.append(entry)
    if toc is None or len(entries) < LISTING_MIN_DOTTED:
        return [], None, None
    entries = sorted(set(entries), key=lambda entry: entry[1])
    text_pages = {number: text_lines(text) for number, text in pages.items()}
    offset = listing_offset(text_pages, toc, last_page, entries)
    if offset is None:
        return [], toc, None
    return entries_outline(entries, toc, last_page, offset, pdf.page_count)


def listing_entries(pages, page_count):
    """Einträge „Titel Seitenzahl“ der Verzeichnisseiten einsammeln.

    Gelesen wird über markierte Verzeichnisseiten hinaus, solange die Folgeseiten
    eine Reihe von Einträgen liefern. Verzeichnisse ohne „Inhalt“-Überschrift
    werden an ihren Punktführungslinien erkannt; einzelne Aufgabenzeilen (etwa
    „Rechne 4“) sind kein Verzeichnis und beenden die Suche.
    """
    marked = {number for number in range(2, TOC_LIMIT + 1)
              if any(CONTENTS_LABEL.fullmatch(line) for line in pages.get(number, [])[:3])}
    if marked:
        toc_pages = marked
    else:
        toc_pages = {number for number in range(2, TOC_LIMIT + 1)
                     if len(listing_page_entries(pages.get(number, []))) >= LISTING_MIN_DOTTED
                     and any(DOT_LEADER.search(line) for line in pages.get(number, []))}
    if not toc_pages:
        return [], None, 0
    toc = min(toc_pages)
    entries = []
    last_page = toc
    for number in range(toc, min(toc + TOC_PAGES, page_count) + 1):
        found = listing_page_entries(pages.get(number, []))
        if number != toc and number not in toc_pages and len(found) < 2:
            break
        last_page = number
        for entry in found:
            if not entries or entries[-1] != entry:
                entries.append(entry)
    # Die Texterkennung verwechselt gelegentlich Ziffern (11 → 1, 17 → 47).
    # Die Reihenfolge im Buch folgt der gedruckten Seite; sortieren hält dadurch
    # alle brauchbaren Einträge, statt nach einem Fehler den Rest zu verwerfen.
    entries.sort(key=lambda entry: entry[1])
    unique = []
    seen = set()
    for entry in entries:
        if entry not in seen:
            seen.add(entry)
            unique.append(entry)
    return unique, toc, last_page


def listing_offset(pages, toc, last_page, entries):
    """Versatz zwischen gedruckter und PDF-Seite bestimmen."""
    votes = Counter()
    for number, lines in pages.items():
        for line in (lines[:2] + lines[-2:]):
            for match in (PAGE_HEAD.match(line), PAGE_FOOT.search(line)):
                if not match:
                    continue
                label = int(match.group(1))
                if 0 <= number - label <= 24:
                    votes[number - label] += 1
    ranked = votes.most_common(2)
    if ranked and ranked[0][1] >= 4 and (len(ranked) == 1 or ranked[0][1] >= ranked[1][1] * 3):
        return ranked[0][0]
    # Ohne erkannte Seitenzahlen im Text beginnt der Inhalt direkt nach dem Verzeichnis.
    first = min(start for _, start in entries)
    guess = (last_page + 1) - first
    if 0 <= guess <= 10:
        return guess
    return None


def listing_outline(pages, page_count):
    """Kapitel aus einem Verzeichnis „Titel Seitenzahl“ (ohne Kapitelnummern)."""
    entries, toc, last_page = listing_entries(pages, page_count)
    if toc is None or len(entries) < LISTING_MIN_ENTRIES:
        return [], toc, None
    offset = listing_offset(pages, toc, last_page, entries)
    if offset is None:
        return [], toc, None
    return entries_outline(entries, toc, last_page, offset, page_count)


def scan_outline(text, page_count):
    """Kapitelanfänge aus erkanntem Text.

    Rückgabe: (Kapitel, Seite des Inhaltsverzeichnisses, Konfidenz). Die Konfidenz ist
    „high“, wenn die gedruckten Seitenzahlen die Sprungziele bestätigen und die
    Kapitelnummern lückenlos sind; sonst „low“ – die Oberfläche bittet dann um Prüfung.
    """
    pages = {number: text_lines(value) for number, value in text.items() if 1 <= number <= page_count}
    marked = contents_pages(pages)
    if not marked:
        # Verzeichnisse ohne Überschrift (nur Punktführungslinien) trotzdem prüfen.
        return listing_outline(pages, page_count)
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
        return listing_outline(pages, page_count)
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
        return listing_outline(pages, page_count)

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
        front = {number: text_lines(text) for number, text in pages.items()}
        if contents_pages(front) or listing_entries(front, pdf.page_count)[0]:
            pages.update((index + 1, pdf[index].get_text(sort=True)) for index in range(front_count, pdf.page_count))
    outline, toc, confidence = scan_outline(pages, pdf.page_count)
    if not outline:
        # Verzeichnisse, deren Titel und Seitenzahlen getrennte Spalten bilden,
        # brauchen die Wortpositionen statt der reinen Textzeilen.
        outline, toc, confidence = layout_outline(pages, pdf)
    return {"outline": outline, "tocPage": toc,
            "outlineSource": "text" if outline else None,
            "outlineConfidence": confidence}
