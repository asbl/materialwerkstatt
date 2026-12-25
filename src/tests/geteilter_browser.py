"""Ein Playwright-Treiber und ein Chromium je Testprozess statt eines Neustarts in jedem Test.

`sync_playwright()` und `chromium.launch()` verhalten sich für die Tests wie das Original: Jede Seite
bekommt einen eigenen Kontext (Cookies, localStorage), und `close()` bzw. das Ende des with-Blocks
schließt alle Kontexte dieses Tests. Nur der Prozess dahinter bleibt für den nächsten Test offen.
"""
from __future__ import annotations

import atexit

from playwright.sync_api import sync_playwright as _echt

_treiber = None      # Kontextmanager des laufenden Treibers
_playwright = None
_chromium = None


def schliessen() -> None:
    """Treiber beenden: nötig vor Tests, die selbst eine asyncio-Schleife in diesem Thread starten."""
    global _treiber, _playwright, _chromium
    treiber, _treiber, _playwright, _chromium = _treiber, None, None, None
    if treiber is not None:
        treiber.__exit__(None, None, None)


atexit.register(schliessen)


class _Browser:
    def __init__(self, browser):
        self._browser = browser
        self._kontexte = []

    def new_context(self, **optionen):
        kontext = self._browser.new_context(**optionen)
        self._kontexte.append(kontext)
        return kontext

    def new_page(self, **optionen):
        return self.new_context(**optionen).new_page()

    def close(self) -> None:
        kontexte, self._kontexte = self._kontexte, []
        if self._browser.is_connected():
            for kontext in kontexte:
                kontext.close()


class _Chromium:
    def __init__(self, offen):
        self._offen = offen

    def launch(self, *, headless: bool = True) -> _Browser:
        global _chromium
        assert headless, "Der geteilte Testbrowser läuft nur headless."
        if _chromium is None or not _chromium.is_connected():
            _chromium = _playwright.chromium.launch(headless=True)
        browser = _Browser(_chromium)
        self._offen.append(browser)
        return browser


class sync_playwright:  # noqa: N801 - gleicher Name wie das Original, die Tests bleiben unverändert
    def __enter__(self):
        global _treiber, _playwright
        if _playwright is None:
            _treiber = _echt()
            _playwright = _treiber.__enter__()
        self._offen = []
        self.chromium = _Chromium(self._offen)
        return self

    def __exit__(self, *_fehler):
        for browser in self._offen:
            browser.close()
        return False
