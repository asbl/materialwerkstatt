"""Statischer Modus der Present-App: ?deck=<url> laedt ein Deck ohne Material-UI-API.

Prueft mit Playwright gegen den gebauten dist-Stand und einem generierten Testdeck:
Deck laedt per URL-Parameter, es gibt keine /api/-Aufrufe (kein Server noetig),
Foliennavigation funktioniert, ein fehlendes Deck zeigt einen Ladefehler.

Aufruf: env -u LD_LIBRARY_PATH python3 src/excalideck/present/static_mode_test.py
(LD_LIBRARY_PATH muss in der Agent-Shell geleert werden, sonst faellt chromium beim Import.)
"""

import json
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from excalideck.generator import generate_deck  # noqa: E402

DIST = Path(__file__).resolve().parent / "dist"

OUTLINE = """# Static-Deck

## Folie A

- Punkt 1
- Punkt 2

## Folie B

Ein Absatz Text.
"""

failures = []


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        failures.append(name)


def main():
    import shutil

    if not (DIST / "index.html").is_file():
        print("dist/ fehlt — bitte zuerst `inv deck-present-build` ausfuehren.")
        return 1

    with socket.socket() as address:
        address.bind(("127.0.0.1", 0))
        port = address.getsockname()[1]
    url = f"http://127.0.0.1:{port}/viewer/excalideck/index.html"

    with tempfile.TemporaryDirectory() as tmp:
        served = Path(tmp) / "served"
        shutil.copytree(DIST, served / "viewer/excalideck")
        (served / "folien").mkdir()
        outline = Path(tmp) / "static-deck.md"
        outline.write_text(OUTLINE, encoding="utf-8")
        deck = generate_deck(outline)
        data = json.loads(deck.read_text(encoding="utf-8"))
        slides = sum(1 for element in data["elements"] if element["type"] == "frame")
        shutil.copy2(deck, served / "folien/Mein Deck.excalidraw")

        server = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", str(served)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1280, "height": 800})
                errors = []
                api_calls = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: api_calls.append(r.url) if "/api/" in r.url else None)

                # 1) Deck laedt per ?deck=-Parameter ohne jegliche Server-API.
                page.goto(f"{url}?deck=../../folien/Mein%20Deck.excalidraw")
                page.wait_for_selector("canvas", timeout=15000)
                page.wait_for_timeout(1500)
                check(
                    f"Folienzaehler zeigt 1 / {slides} nach URL-Laden",
                    page.locator(f"text=1 / {slides}").count() >= 1,
                )
                check("Keine /api/-Aufrufe im statischen Modus", not api_calls, str(api_calls[:3]))
                check("Keine Seitenfehler", not errors, str(errors[:2]))

                # 2) Foliennavigation per Tastatur.
                page.keyboard.press("PageDown")
                page.wait_for_timeout(400)
                check(
                    f"PageDown blaettert auf 2 / {slides}",
                    page.locator(f"text=2 / {slides}").count() >= 1,
                )
                page.keyboard.press("ArrowLeft")
                page.wait_for_timeout(400)
                check(
                    f"ArrowLeft blaettert zurueck auf 1 / {slides}",
                    page.locator(f"text=1 / {slides}").count() >= 1,
                )

                # 3) Fehlendes Deck zeigt einen Ladefehler statt still zu bleiben.
                page2 = browser.new_page(viewport={"width": 1280, "height": 800})
                page2.goto(f"{url}?deck=gibt-es-nicht.excalidraw")
                page2.wait_for_selector("canvas", timeout=15000)
                page2.wait_for_timeout(1500)
                check(
                    "Fehlendes Deck zeigt Ladefehler",
                    page2.locator("text=Deck konnte nicht geladen werden").count() >= 1,
                )
                browser.close()
        finally:
            server.terminate()
            server.wait()

    print(f"\n{len(failures)} Fehlschlag(e)" if failures else "\nAlle Checks bestanden")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
