"""Sperren je Buch und begrenzter Speicher-Cache für gerenderte Seiten."""

from collections import OrderedDict
from threading import Lock

# Gerenderte Seiten: groß genug für ein durchgeblättertes Buch, klein genug, um
# neben Editor und Vorschau nicht aufzufallen (rund 180 Seiten à 1440 px).
PAGE_CACHE_BYTES = 64 * 1024 * 1024
COVER_EDGE = 420

LOCKS_GUARD = Lock()
LOCKS: dict[str, Lock] = {}


def lock_for(path) -> Lock:
    """Sperre je Buch: parallele Tabs verschiedener Bücher warten nicht aufeinander."""
    key = str(path)
    with LOCKS_GUARD:
        lock = LOCKS.get(key)
        if lock is None:
            lock = LOCKS[key] = Lock()
        return lock


class PageCache:
    """FIFO-Cache für JPEG-Bytes mit Byte-Budget statt fester Trefferzahl.

    Die Größe einer Seite schwankt mit Auflösung und Inhalt (180 KB bis 1,4 MB);
    ein Budget in Bytes hält den Speicherbedarf planbar.
    """

    def __init__(self, budget: int = PAGE_CACHE_BYTES):
        self.budget = budget
        self.entries: OrderedDict = OrderedDict()
        self.size = 0
        self.lock = Lock()

    def get(self, key):
        with self.lock:
            data = self.entries.get(key)
            if data is not None:
                self.entries.move_to_end(key)
            return data

    def put(self, key, data: bytes) -> None:
        with self.lock:
            if key in self.entries:
                self.size -= len(self.entries.pop(key))
            if len(data) > self.budget:
                return
            self.entries[key] = data
            self.size += len(data)
            while self.size > self.budget:
                _, dropped = self.entries.popitem(last=False)
                self.size -= len(dropped)

    def clear(self) -> None:
        with self.lock:
            self.entries.clear()
            self.size = 0


PAGES = PageCache()
