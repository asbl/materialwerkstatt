from __future__ import annotations

import threading
import time
from typing import Callable


class TTLCache:
    """Zeitbegrenzter Cache mit Invalidate; die Berechnung laeuft unter dem eigenen Lock."""

    def __init__(self, ttl: float) -> None:
        self.ttl = ttl
        self.lock = threading.Lock()
        self.expires = 0.0
        self.value = None

    def get(self, build: Callable[[], object]):
        with self.lock:
            if self.value is not None and self.expires > time.monotonic():
                return self.value
            self.value = build()
            # Ab Ende des Aufbaus zaehlen: ein Aufbau, der laenger als die TTL dauert,
            # waere sonst schon bei der Rueckgabe abgelaufen und der naechste Aufruf
            # (z. B. ein Retry nach Timeout) baute erneut von vorn.
            self.expires = time.monotonic() + self.ttl
            return self.value

    def invalidate(self) -> None:
        with self.lock:
            self.expires = 0.0
