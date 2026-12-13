"""Regressionen fuer Formerkennung, Lasso und Marker/Radierer — inklusive der
Audit-Befunde: Undo nach Formerkennung, Lasso-Schutz ausgeblendeter Inhalte,
geometrisch korrekte Lasso-Treffer, Werkzeugwechsel deaktiviert Lasso,
Tastaturfokus nach Lasso, stoerender Zweitfinger. Lokale Fixture, eigener Port."""
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright
from regression_test import SCENE

PORT = 4189

# Zusaetzliche Fixture-Elemente: eine noch nicht eingeblendete Loesung auf Folie A
# und eine Anmerkung auf Folie B — das Lasso darf beides nicht auswaehlen.
EXTRA = [
    {"id": "hidden-solution", "type": "rectangle", "x": 600, "y": 600, "width": 120, "height": 80,
     "frameId": "frame", "customData": {"solutionStep": 2}},
    {"id": "other-slide-note", "type": "freedraw", "x": 100, "y": 1300, "width": 100, "height": 50,
     "points": [[0, 0], [100, 50]], "frameId": "frame-2", "customData": {"annotationSlide": "frame-2"}},
]


def run():
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
        fixture = Path(directory) / "shapes.excalidraw"
        fixture.write_text(json.dumps({**SCENE, "elements": [*SCENE["elements"], *EXTRA]}))
        browser = pw.chromium.launch()
        p = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(f"http://127.0.0.1:{PORT}")
        p.wait_for_selector("canvas")
        p.set_input_files("input[type=file]", str(fixture))
        p.wait_for_timeout(500)
        if p.get_by_title("Präsentationsmodus starten", exact=True).is_visible():
            p.get_by_title("Präsentationsmodus starten", exact=True).click()
        p.wait_for_timeout(400)
        p.evaluate("window.__excalidraw.updateScene({appState:{zoom:{value:1},scrollX:0,scrollY:0}})")
        p.wait_for_timeout(200)

        def to_screen(x, y):
            ox, oy, z = p.evaluate("(()=>{const s=window.__excalidraw.getAppState();return [s.offsetLeft+s.scrollX*s.zoom.value, s.offsetTop+s.scrollY*s.zoom.value, s.zoom.value]})()")
            return (ox + x * z, oy + y * z)

        def stroke(points, hold=0):
            sx, sy = to_screen(*points[0])
            p.mouse.move(sx, sy)
            p.mouse.down()
            for x, y in points[1:]:
                mx, my = to_screen(x, y)
                p.mouse.move(mx, my, steps=3)
            if hold:
                p.wait_for_timeout(hold)
            p.mouse.up()
            p.wait_for_timeout(150)

        def elements():
            return p.evaluate("(()=>window.__excalidraw.getSceneElements().filter(e=>!e.isDeleted))()")

        def count(type_):
            return p.evaluate("t=>(window.__excalidraw.getSceneElements().filter(e=>!e.isDeleted&&e.type===t).length)", type_)

        def selected_meta():
            return p.evaluate("""(()=>{const s=window.__excalidraw.getAppState();
                return window.__excalidrawNative.getSceneElements()
                  .filter(e=>s.selectedElementIds[e.id])
                  .map(e=>({id:e.id, step:Number(e.customData?.solutionStep)||0, ann:e.customData?.annotationSlide||null}))})()""")

        # 1) Marker und Radierer sind unterscheidbar: eigene sichtbare Labels,
        #    eigene Titel, Marker mit Farbspur.
        marker_btn = p.get_by_title("Marker: dicker, halbtransparenter Strich", exact=True)
        eraser_btn = p.get_by_title("Radierer", exact=True)
        assert marker_btn.locator(".deck-tool-label").inner_text() == "Marker"
        assert eraser_btn.locator(".deck-tool-label").inner_text() == "Radierer"
        assert marker_btn.locator(".deck-marker-swatch").count() == 1
        assert eraser_btn.locator(".deck-marker-swatch").count() == 0
        print("[PASS] Marker/Radierer unterscheidbar (Labels, Titel, Farbspur)")

        # 2) Rechteck mit Halten am Ende wird erkannt.
        rect_path = [[100, 100], [400, 100], [400, 300], [100, 300], [100, 100]]
        flat = []
        for i in range(len(rect_path) - 1):
            (ax, ay), (bx, by) = rect_path[i], rect_path[i + 1]
            for s in range(6):
                flat.append([ax + ((bx - ax) * s) / 6, ay + ((by - ay) * s) / 6])
        freedraw_before = count("freedraw")
        rects_before = count("rectangle")
        stroke(flat, hold=350)
        rects = [e for e in elements() if e["type"] == "rectangle" and e["frameId"] == "frame" and e["width"] > 250]
        assert rects and count("rectangle") == rects_before + 1, [e["type"] for e in elements()]
        r = rects[-1]
        assert abs(r["x"] - 100) < 25 and abs(r["y"] - 100) < 25 and abs(r["width"] - 300) < 40 and abs(r["height"] - 200) < 40, r
        assert count("freedraw") == freedraw_before  # Originalstrich als geloescht markiert
        print("[PASS] Rechteck aus Freihand erkannt (Halten am Ende)")

        # 2b) Audit: Undo nach Formerkennung — erstes Rueckgaengig stellt den
        #     Freihandstrich wieder her, zweites entfernt ihn.
        stroke([[100, 500], [500, 520]], hold=0)  # bleibt Freihand
        assert count("freedraw") == freedraw_before + 1
        stroke(flat, hold=350)  # wird Rechteck
        assert count("rectangle") == rects_before + 2 and count("freedraw") == freedraw_before + 1
        p.locator(".excalidraw").focus()
        p.keyboard.press("Control+z")
        p.wait_for_timeout(200)
        assert count("rectangle") == rects_before + 1 and count("freedraw") == freedraw_before + 2, \
            (count("rectangle"), count("freedraw"))
        p.keyboard.press("Control+z")
        p.wait_for_timeout(200)
        assert count("rectangle") == rects_before + 1 and count("freedraw") == freedraw_before + 1, \
            (count("rectangle"), count("freedraw"))
        print("[PASS] Undo stellt nach Formerkennung zuerst den Freihandstrich wieder her")

        # 3) Kreis mit Halten -> Ellipse.
        circle = [[700 + 100 * math.cos(a), 200 + 100 * math.sin(a)] for a in [i * 2 * math.pi / 40 for i in range(41)]]
        stroke(circle, hold=350)
        ellipses = [e for e in elements() if e["type"] == "ellipse" and abs(e["x"] + e["width"] / 2 - 700) < 40]
        assert ellipses, [e["type"] for e in elements()]
        assert abs(ellipses[-1]["width"] - 200) < 40 and abs(ellipses[-1]["height"] - 200) < 40, ellipses[-1]
        print("[PASS] Kreis aus Freihand erkannt")

        # 4) Gerade Linie ohne Halten bleibt Freihand; mit Halten wird sie Linie.
        stroke([[100, 500], [500, 520]], hold=0)
        assert count("freedraw") == freedraw_before + 2
        lines_before = count("line")
        stroke([[100, 600], [500, 620]], hold=350)
        assert count("line") == lines_before + 1 and count("freedraw") == freedraw_before + 2
        print("[PASS] Linie nur bei Halten erkannt, sonst Freihand")

        # 5) Marker wird nicht erkannt.
        p.get_by_title("Marker: dicker, halbtransparenter Strich", exact=True).click()
        p.wait_for_timeout(150)
        marker_before = count("freedraw")
        stroke(flat, hold=350)
        assert count("freedraw") == marker_before + 1 and count("rectangle") == rects_before + 1
        p.get_by_role("button", name="Stift", exact=True).click()
        p.wait_for_timeout(150)
        print("[PASS] Marker-Striche werden nicht in Formen umgewandelt")

        # 6) Formerkennung abschaltbar.
        def toggle_recognition():
            p.get_by_role("button", name="Weitere Werkzeuge", exact=True).click()
            p.wait_for_selector(".deck-more-tools button", timeout=5000)
            p.get_by_title("Formerkennung: Stift-Strich", exact=False).click()
            p.wait_for_timeout(150)
        toggle_recognition()
        assert p.evaluate("(()=>localStorage.getItem('excalideck:shape-recognition'))()") == "off"
        off_before = count("freedraw")
        stroke(flat, hold=350)
        assert count("freedraw") == off_before + 1 and count("rectangle") == rects_before + 1
        toggle_recognition()  # wieder an
        assert p.evaluate("(()=>localStorage.getItem('excalideck:shape-recognition'))()") == "on"
        p.keyboard.press("Escape")
        p.wait_for_timeout(150)
        print("[PASS] Formerkennung per Schalter deaktivierbar")

        # 7) Lasso: gezeichneten Freihand-Strich frei umfahren -> selektiert.
        stroke([[900, 500], [1100, 520]], hold=0)  # bleibt Freihand (kein Halten)
        target = p.evaluate("(()=>window.__excalidraw.getSceneElements().filter(e=>e.type==='freedraw'&&!e.isDeleted&&e.x>850).at(-1).id)()")
        target_ann = p.evaluate("id=>(window.__excalidraw.getSceneElements().find(e=>e.id===id)?.customData?.annotationSlide)||null", target)
        lasso_btn = p.get_by_title("Lasso: frei umfahren", exact=False)
        lasso_btn.click()
        assert lasso_btn.get_attribute("aria-pressed") == "true"
        loop = [[1000 + 180 * math.cos(math.radians(a)), 510 + 90 * math.sin(math.radians(a))] for a in range(0, 361, 15)]
        stroke(loop, hold=0)
        selected = p.evaluate("(()=>Object.keys(window.__excalidraw.getAppState().selectedElementIds))()")
        assert target in selected, (target, selected)
        assert lasso_btn.get_attribute("aria-pressed") == "false"
        print("[PASS] Lasso selektiert umfahrenen Strich")

        # 7b) Audit: Entf funktioniert direkt nach der Lasso-Auswahl (Fokus).
        p.keyboard.press("Delete")
        p.wait_for_timeout(200)
        gone = p.evaluate("id=>!window.__excalidraw.getSceneElements().some(e=>e.id===id&&!e.isDeleted)", target)
        assert gone, "Strich nach Lasso+Entf nicht geloescht"
        print("[PASS] Entf direkt nach Lasso-Auswahl loescht (Fokus auf Canvas)")

        # 8) Lasso ueber leerem Bereich selektiert nichts.
        lasso_btn.click()
        stroke([[1300 + 50 * math.cos(math.radians(a)), 700 + 50 * math.sin(math.radians(a))] for a in range(0, 361, 20)], hold=0)
        selected = p.evaluate("(()=>Object.keys(window.__excalidraw.getAppState().selectedElementIds))()")
        assert not selected, selected
        print("[PASS] Lasso ueber leerem Bereich selektiert nichts")

        # 8b) Audit: Lasso neben einem Diagonalstrich trifft ihn nicht, kreuzt er ihn, schon.
        p.get_by_role("button", name="Stift", exact=True).click()
        p.wait_for_timeout(150)
        stroke([[900, 500], [1100, 520]], hold=0)
        diag = p.evaluate("(()=>window.__excalidraw.getSceneElements().filter(e=>e.type==='freedraw'&&!e.isDeleted&&e.x>850).at(-1).id)()")
        lasso_btn.click()
        beside = [[900, 620], [1000, 620], [1100, 620], [1100, 720], [1000, 720], [900, 720], [900, 620]]
        stroke(beside, hold=0)
        selected = p.evaluate("(()=>Object.keys(window.__excalidraw.getAppState().selectedElementIds))()")
        assert diag not in selected, (diag, selected)
        lasso_btn.click()
        crossing = [[1000 + 90 * math.cos(math.radians(a)), 510 + 40 * math.sin(math.radians(a))] for a in range(0, 361, 15)]
        stroke(crossing, hold=0)
        selected = p.evaluate("(()=>Object.keys(window.__excalidraw.getAppState().selectedElementIds))()")
        assert diag in selected, (diag, selected)
        print("[PASS] Lasso trifft nur tatsaechlich umfahrenes/kreuzendes (Geometrie statt BBox)")

        # 8c) Audit: ausgeblendete Loesung und Anmerkung anderer Folie werden nicht gewaehlt.
        lasso_btn.click()
        big = [[60, 60], [800, 60], [1540, 60], [1540, 440], [1540, 840], [800, 840], [60, 840], [60, 60]]
        stroke(big, hold=0)
        sel = selected_meta()
        assert sel, "Lasso ueber ganzer Folie sollte sichtbare Anmerkungen treffen"
        assert all(x["step"] == 0 for x in sel), sel
        assert all(x["ann"] in (None, target_ann) for x in sel), sel
        print("[PASS] Lasso schuetzt ausgeblendete Loesungen und andere Folien")

        # 8d) Audit: zusaetzlicher Finger stoert laufende Lasso-Geste nicht.
        p.get_by_role("button", name="Stift", exact=True).click()
        p.wait_for_timeout(150)
        stroke([[900, 500], [1100, 520]], hold=0)
        diag2 = p.evaluate("(()=>window.__excalidraw.getSceneElements().filter(e=>e.type==='freedraw'&&!e.isDeleted&&e.x>850).at(-1).id)()")
        lasso_btn.click()
        cdp = p.context.new_cdp_session(p)
        cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})
        sx, sy = to_screen(1000, 510)
        p.mouse.move(sx, sy)
        p.mouse.down()
        for a in range(0, 181, 30):
            mx, my = to_screen(1000 + 180 * math.cos(math.radians(a)), 510 + 90 * math.sin(math.radians(a)))
            p.mouse.move(mx, my, steps=2)
        # Zweitkontakt waehrend der Geste: darf weder abbrechen noch die Punkte veraendern.
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [dict(x=300, y=300, id=7)]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        for a in range(181, 361, 30):
            mx, my = to_screen(1000 + 180 * math.cos(math.radians(a)), 510 + 90 * math.sin(math.radians(a)))
            p.mouse.move(mx, my, steps=2)
        p.mouse.up()
        p.wait_for_timeout(200)
        selected = p.evaluate("(()=>Object.keys(window.__excalidraw.getAppState().selectedElementIds))()")
        assert diag2 in selected, (diag2, selected)
        print("[PASS] Zusaetzlicher Finger stoert Lasso-Geste nicht")

        # 9) Audit: Werkzeugwechsel deaktiviert Lasso — nächster Strich ist ein Strich.
        lasso_btn.click()
        assert lasso_btn.get_attribute("aria-pressed") == "true"
        p.get_by_role("button", name="Stift", exact=True).click()
        p.wait_for_timeout(200)
        assert lasso_btn.get_attribute("aria-pressed") == "false"
        before = count("freedraw")
        stroke([[200, 700], [400, 720]], hold=0)
        assert count("freedraw") == before + 1, (before, count("freedraw"))
        print("[PASS] Werkzeugwechsel deaktiviert Lasso (Stiftstrich geht nicht verloren)")

        # 10) Audit: Esc deaktiviert Lasso.
        lasso_btn.click()
        assert lasso_btn.get_attribute("aria-pressed") == "true"
        p.keyboard.press("Escape")
        p.wait_for_timeout(150)
        assert lasso_btn.get_attribute("aria-pressed") == "false"
        print("[PASS] Esc deaktiviert Lasso")

        assert not errors, errors
        browser.close()
        print("PASS: Formerkennung, Lasso, Marker/Radierer inkl. Audit-Regressionen")


if __name__ == "__main__":
    server = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "--bind", "127.0.0.1", "-d", str(Path(__file__).parent / "dist")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        run()
    finally:
        server.terminate()
