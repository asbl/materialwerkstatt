"""Gemeinsame Textnormalisierung für die Volltextsuche."""

import unicodedata


_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})
NORMALIZATION_VERSION = 2


def normalize_query(value: str) -> str:
    if value.isascii():
        return value.lower()
    value = unicodedata.normalize("NFC", value.casefold()).translate(_UMLAUTS)
    return "".join(char for char in unicodedata.normalize("NFKD", value) if not unicodedata.combining(char))


def source_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Ein Intervall im normalisierten Text auf den Originaltext zurückführen."""
    if text.isascii():
        return start, end
    offset = 0
    group_start = 0
    source_start = None
    for stop in range(1, len(text) + 1):
        if stop < len(text) and unicodedata.combining(text[stop]):
            continue
        offset += len(normalize_query(text[group_start:stop]))
        if source_start is None and offset > start:
            source_start = group_start
        if source_start is not None and offset >= end:
            return source_start, stop
        group_start = stop
    raise ValueError("Treffer liegt außerhalb des normalisierten Textes.")
