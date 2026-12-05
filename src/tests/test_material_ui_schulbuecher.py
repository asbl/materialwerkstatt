import json
import logging
import os
import time
from pathlib import Path

import pymupdf
import pytest

from material_ui.app import create_app
from material_ui.config import AppConfig
from material_ui.plugins.schulbuecher import books as book_store
from material_ui.plugins.schulbuecher.contents import (
    cached_text, column_entries, layout_outline, listing_title, scan_outline)
from test_material_ui import LiveServer, free_port, sync_playwright, write_qmd


BOOK = "mathematik/schulbücher/klasse-5/Brüche & Zahlen (ISBN 978-0-00-000000-2).PDF"
API = "/api/plugins/schulbuecher"


def write_pdf(path, *, outline=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as pdf:
        for index in range(5):
            pdf.new_page(width=400, height=550).insert_text((50, 55), f"Seite {index + 1}")
        if outline:
            pdf.set_toc([[1, "Brüche", 2], [2, "Erweitern", 4], [1, "Zahlen", 5]])
        pdf.save(path)


def write_ocr_cache(root, relative, pages):
    """Wissensbasis-Eintrag samt Textcache, wie ihn das OCR-Plugin hinterlässt."""
    path = root / "ressourcen/quellen" / relative
    stamp = path.stat()
    key = "a" * 64
    manifest = root / "wissen" / Path(relative).parts[0] / "_system/manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"dokumente": [{
        "pfad": Path("ressourcen/quellen").joinpath(relative).as_posix(),
        "sha256": key, "groesse": stamp.st_size, "mtime_ns": stamp.st_mtime_ns,
    }]}))
    cache = root / f"wissen/.cache/text/{key}.jsonl"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text("\n".join(json.dumps({"p": page, "t": text}) for page, text in pages.items()))
    return manifest


@pytest.fixture()
def library(tmp_path, monkeypatch):
    monkeypatch.delenv("MATERIAL_UI_PLUGIN_PATHS", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    root = tmp_path / "inhalte"
    write_pdf(root / "ressourcen/quellen" / BOOK)
    book_store.clear_caches()
    app = create_app(config=AppConfig(root))
    try:
        yield root, app
    finally:
        app.extensions["material_runtime"].close()
        book_store.clear_caches()


def test_catalogue_pages_and_pdf_outline_are_scoped_to_book_folders(library):
    root, app = library
    source = root / "ressourcen/quellen"
    write_pdf(source / "mathematik/materialien/Arbeitsblatt.pdf")
    (source / "mathematik/schulbücher/Fremddatei.pdf").symlink_to(source / "mathematik/materialien/Arbeitsblatt.pdf")
    client = app.test_client()
    books = client.get(API + "/books").json["books"]
    versions = [book.pop("version") for book in books]
    assert all(len(version.split("-")) == 3 for version in versions)
    assert books == [{
        "id": BOOK, "title": "Brüche & Zahlen", "isbn": "978-0-00-000000-2",
        "subject": "mathematik", "group": "klasse 5",
    }]

    def get(resource, identifier=BOOK):
        return client.get(f"{API}/{resource}", query_string={"id": identifier})

    details = get("book").json
    assert details["pages"] == 5
    assert details["outline"][0]["children"] == [{"title": "Erweitern", "page": 4, "children": []}]
    assert get("cover").data.startswith(b"\xff\xd8")
    assert get("page/5").data.startswith(b"\xff\xd8")
    assert get("pdf").data.startswith(b"%PDF")
    assert get("page/6").status_code == 404
    assert get("cover", "mathematik/materialien/Arbeitsblatt.pdf").status_code == 404
    assert get("pdf", "mathematik/schulbücher/../materialien/Arbeitsblatt.pdf").status_code == 404
    assert get("pdf", "mathematik/schulbücher/Fremddatei.pdf").status_code == 404


def test_scan_uses_matching_ocr_cache_for_chapter_jumps(library):
    root, app = library
    relative = Path("mathematik/schulbuecher/Scan.pdf")
    write_pdf(root / "ressourcen/quellen" / relative, outline=False)
    write_ocr_cache(root, relative, {
        2: "Inhaltsverzeichnis\n\nGrößen und Einheiten\nBleib fit: Längen 3\n1.1 Masse messen",
        3: "Bleib fit: Längen\nWiederholung",
        4: "1 Größen und\nEinheiten\nEinleitung",
    })

    result = app.test_client().get(API + "/book", query_string={"id": relative.as_posix()})
    assert result.json == {
        "pages": 5, "tocPage": 2, "outlineSource": "text", "outlineConfidence": "low",
        "outline": [{"title": "1 Größen und Einheiten", "page": 4, "children": []}],
    }


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_shelf_and_reader_in_material_ui(library):
    _, app = library
    with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 850})
        page.goto(url)
        page.get_by_role("button", name="Schulbücher", exact=True).click()
        shelf = page.get_by_role("region", name="Schulbücher")
        shelf.get_by_role("heading", name="Schulbücher").wait_for()
        assert not page.locator(".editor-pane").is_visible()
        search = shelf.get_by_role("searchbox")
        search.fill("nicht vorhanden")
        shelf.get_by_text("Für diese Auswahl wurden keine Schulbücher gefunden.").wait_for()
        search.fill("978-0-00-000000-2")
        card = shelf.get_by_role("button", name="Brüche & Zahlen", exact=False)
        card.click()
        reader = page.get_by_role("dialog")
        reader.get_by_role("img", name="PDF-Seite 1", exact=True).wait_for()
        reader.get_by_text("Brüche", exact=True).click()
        reader.get_by_role("button", name="Erweitern", exact=False).click()
        reader.get_by_role("img", name="PDF-Seite 4", exact=True).wait_for()
        reader.get_by_role("button", name="Doppelseite").click()
        reader.get_by_role("img", name="PDF-Seite 5", exact=True).wait_for()
        reader.get_by_role("button", name="Lesezeichen setzen").click()
        reader.get_by_role("button", name="Notizen", exact=True).click()
        reader.get_by_role("textbox", name="Notiz zu PDF-Seite 4").fill("Im Unterricht verwenden")
        reader.get_by_role("button", name="Zum Regal").click()

        page.reload()
        card.click()
        assert reader.get_by_role("spinbutton", name="PDF-Seite").input_value() == "4"
        reader.get_by_role("button", name="Lesezeichen", exact=True).click()
        reader.get_by_role("button", name="Seite 4", exact=False).wait_for()
        reader.get_by_role("button", name="Notizen", exact=True).click()
        assert reader.get_by_role("textbox", name="Notiz zu PDF-Seite 4").input_value() == "Im Unterricht verwenden"
        page.keyboard.press("Escape")
        reader.wait_for(state="hidden")
        page.set_viewport_size({"width": 390, "height": 780})
        card.click()
        navigation = reader.get_by_role("button", name="Buchnavigation ein- oder ausblenden")
        navigation.wait_for()
        assert navigation.get_attribute("aria-expanded") == "false"
        navigation.click()
        reader.get_by_role("button", name="Umschlag", exact=False).click()
        assert navigation.get_attribute("aria-expanded") == "false"
        assert reader.get_by_role("spinbutton", name="PDF-Seite").input_value() == "1"
        reader.get_by_role("button", name="Zum Regal").click()
        page.get_by_role("button", name="Ordner", exact=True).click()
        page.locator(".editor-pane").wait_for()
        browser.close()


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_reader_opens_pdf_inline_and_zooms_with_ctrl_wheel(library):
    _, app = library
    with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 850})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        page.get_by_role("button", name="Schulbücher", exact=True).click()
        page.locator(".sb-card").first.click()
        reader = page.get_by_role("dialog")
        reader.get_by_role("img", name="PDF-Seite 1", exact=True).wait_for()
        tabs_before = len(page.context.pages)
        pdf_button = reader.get_by_role("button", name="PDF öffnen")

        # Das Original-PDF öffnet inline in der Buchansicht, nicht in einem neuen Tab.
        pdf_button.click()
        overlay = reader.locator(".sb-pdf")
        overlay.wait_for(state="visible")
        frame = overlay.locator("iframe")
        assert "/api/plugins/schulbuecher/pdf" in (frame.get_attribute("src") or "")
        assert len(page.context.pages) == tabs_before
        assert reader.get_by_role("link", name="Neuer Tab").get_attribute("target") == "_blank"
        # Der Kopf-Button zeigt den gedrückten Zustand; das Overlay nennt den Buchtitel.
        assert pdf_button.get_attribute("aria-pressed") == "true"
        assert overlay.get_attribute("role") == "region"
        assert overlay.get_attribute("aria-label") == "Original-PDF inline"
        assert "Brüche & Zahlen" in overlay.locator("[data-pdf-title]").inner_text()

        # Escape schließt zuerst die inline-PDF-Ansicht, nicht den ganzen Reader.
        page.keyboard.press("Escape")
        overlay.wait_for(state="hidden")
        assert reader.is_visible()
        assert pdf_button.get_attribute("aria-pressed") == "false"
        pdf_button.click()
        overlay.wait_for(state="visible")
        reader.get_by_role("button", name="PDF-Ansicht schließen").click()
        overlay.wait_for(state="hidden")
        assert pdf_button.get_attribute("aria-pressed") == "false"

        # Strg + Mausrad/Trackpoint zoomt; normales Scrollen lässt den Zoom unverändert.
        zoom = reader.locator("[data-zoom]")
        spread = reader.locator(".sb-spread")
        assert zoom.input_value() == "1"
        reader.locator(".sb-viewport").hover()
        page.mouse.wheel(0, 240)
        assert zoom.input_value() == "1"
        page.keyboard.down("Control")
        page.mouse.wheel(0, -240)
        page.keyboard.up("Control")
        zoomed = float(zoom.input_value())
        assert 1 < zoomed <= 3
        assert f"--sb-zoom: {zoom.input_value()}" in (spread.get_attribute("style") or "")
        page.keyboard.down("Control")
        page.mouse.wheel(0, 240)
        page.keyboard.up("Control")
        assert float(zoom.input_value()) < zoomed
        # Zurückzoomen rastet wieder exakt bei der Vorgabe 100 % ein.
        assert zoom.input_value() == "1"

        # Zoom per Tastatur: + und - in Stufen, 0 setzt auf 100 % zurück.
        page.keyboard.press("+")
        assert float(zoom.input_value()) == 1.25
        page.keyboard.press("-")
        assert zoom.input_value() == "1"
        page.keyboard.press("+")
        page.keyboard.press("+")
        assert float(zoom.input_value()) > 1.5
        page.keyboard.press("0")
        assert zoom.input_value() == "1"

        # Die Zoomstufe wird pro Buch gemerkt und beim erneuten Öffnen wiederhergestellt.
        page.keyboard.press("+")
        remembered = float(zoom.input_value())
        assert remembered == 1.25
        page.wait_for_timeout(600)  # Persistierung ist gedrosselt
        reader.get_by_role("button", name="Zum Regal").click()
        page.locator(".sb-card").first.click()
        reader.get_by_role("img", name="PDF-Seite 1", exact=True).wait_for()
        assert abs(float(reader.locator("[data-zoom]").input_value()) - remembered) < 1e-9
        reader.locator("[data-zoom]").select_option("1")
        assert not errors
        reader.get_by_role("button", name="Zum Regal").click()
        browser.close()


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_shelf_card_text_has_normal_color_and_header_stays_compact(library):
    _, app = library
    with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 850}, color_scheme="dark")
        page.goto(url)
        page.get_by_role("button", name="Schulbücher", exact=True).click()
        shelf = page.get_by_role("region", name="Schulbücher")
        card = shelf.locator(".sb-card").first
        card.wait_for()
        title_color = card.locator("strong").evaluate("element => getComputedStyle(element).color")
        heading_color = shelf.locator("h1").evaluate("element => getComputedStyle(element).color")
        assert title_color == heading_color
        header_height = shelf.locator(".sb-shelf-header").evaluate("element => element.getBoundingClientRect().height")
        assert header_height < 100
        browser.close()


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_outline_marks_chapter_range_and_keeps_expansion(library):
    _, app = library
    with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 850})
        page.goto(url)
        page.get_by_role("button", name="Schulbücher", exact=True).click()
        page.locator(".sb-card").first.click()
        reader = page.get_by_role("dialog")
        reader.get_by_role("img", name="PDF-Seite 1", exact=True).wait_for()
        group = reader.locator(".sb-outline-group").first
        toggle = group.locator(".sb-outline-toggle")
        title = group.locator(".sb-chapter-title-button")
        child_list = group.locator(".sb-outline-children")

        title.click()
        assert reader.get_by_role("spinbutton", name="PDF-Seite").input_value() == "2"
        assert toggle.get_attribute("aria-expanded") == "true"
        assert title.get_attribute("aria-current") == "page"

        child = reader.get_by_role("button", name="Erweitern", exact=False)
        child.click()
        assert reader.get_by_role("spinbutton", name="PDF-Seite").input_value() == "4"
        assert child.get_attribute("aria-current") == "page"
        assert title.get_attribute("aria-current") is None

        number = reader.get_by_role("spinbutton", name="PDF-Seite")
        number.fill("3")
        number.press("Enter")
        # Seite 3 liegt zwischen Kapitelanfang (2) und Unterkapitel (4): das
        # übergeordnete Kapitel bleibt markiert.
        assert title.get_attribute("aria-current") == "page"
        assert child.get_attribute("aria-current") is None

        toggle.click()
        assert child_list.is_hidden()
        reader.get_by_role("button", name="Lesezeichen", exact=True).click()
        reader.get_by_role("button", name="Inhalt", exact=True).click()
        assert child_list.is_hidden()
        title.click()
        assert child_list.is_visible()
        browser.close()


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_shelf_reload_and_document_creation_with_existing_material(library):
    root, app = library
    write_qmd(root / "unterricht/test.qmd")
    with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 850})
        page.goto(url)
        page.wait_for_url("**/?path=unterricht%2Ftest.qmd")
        shelf_button = page.get_by_role("button", name="Schulbücher", exact=True)
        shelf_button.click()
        page.locator(".sb-card").wait_for()
        assert "?path=" not in page.url

        with page.expect_response(lambda response: "/api/document?" in response.url):
            page.reload()
        page.locator(".sb-card").wait_for()
        assert shelf_button.get_attribute("aria-pressed") == "true"
        assert "?path=" not in page.url

        page.goto(url + "/?path=unterricht/test.qmd")
        page.locator(".editor-pane").wait_for()
        page.wait_for_function(
            'document.getElementById("folderViewButton").getAttribute("aria-pressed") === "true"'
            ' && document.title.startsWith("Testmaterial")'
        )
        shelf_button.click()
        page.locator("#newDoc").click()
        page.locator("#newKind").select_option("Notiz")
        page.locator("#newTitle").fill("Neue Buchaufgabe")
        page.locator("#createNewDoc").click()
        page.wait_for_url("**/?path=**neue-buchaufgabe**")
        assert page.locator(".editor-pane").is_visible()
        assert shelf_button.get_attribute("aria-pressed") == "false"
        browser.close()


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_parallel_reading_preserves_updates_to_legacy_book_state(library):
    _, app = library
    scope = app.test_client().get(API + "/books").json["scope"]
    legacy_key = f"material-ui:schulbuecher:{scope}:{BOOK}"
    with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1360, "height": 850})
        first, second = context.new_page(), context.new_page()
        first.goto(url)
        first.evaluate(
            "([key, value]) => localStorage.setItem(key, JSON.stringify(value))",
            [legacy_key, {"page": 2, "bookmarks": [2], "notes": {"4": "Alte Notiz"}}],
        )

        def open_book(page):
            page.locator(".sb-card").click()
            return page.locator(".sb-reader")

        for page in [first, second]:
            page.goto(url)
            page.get_by_role("button", name="Schulbücher", exact=True).click()
            open_book(page).get_by_role("img", name="PDF-Seite 2", exact=True).wait_for()

        a, b = [page.locator(".sb-reader") for page in [first, second]]
        a.get_by_role("button", name="Notizen", exact=True).click()
        a.get_by_role("textbox", name="Notiz zu PDF-Seite 2").fill("Neue Notiz")
        b.get_by_role("button", name="Lesezeichen entfernen").click()
        b.get_by_role("button", name="Nächste Seite").click()
        b.get_by_role("button", name="Lesezeichen setzen").click()
        b.get_by_role("button", name="Notizen", exact=True).click()
        b.get_by_role("textbox", name="Notiz zu PDF-Seite 3").fill("Zweite Notiz")

        a.get_by_role("button", name="Zum Regal").click()
        a = open_book(first)
        a.get_by_role("img", name="PDF-Seite 3", exact=True).wait_for()
        a.get_by_role("button", name="Lesezeichen", exact=True).click()
        a.get_by_role("button", name="Seite 3", exact=False).wait_for()
        assert a.get_by_role("button", name="Seite 2", exact=False).count() == 0
        a.get_by_role("button", name="Notizen", exact=True).click()
        assert a.get_by_role("textbox", name="Notiz zu PDF-Seite 3").input_value() == "Zweite Notiz"
        a.get_by_role("button", name="Neue Notiz", exact=False).click()
        note = a.get_by_role("textbox", name="Notiz zu PDF-Seite 2")
        assert note.input_value() == "Neue Notiz"
        note.fill("")
        a.get_by_role("button", name="Alte Notiz", exact=False).click()
        assert a.get_by_role("textbox", name="Notiz zu PDF-Seite 4").input_value() == "Alte Notiz"
        b.get_by_role("button", name="Zum Regal").click()
        b = open_book(second)
        b.get_by_role("button", name="Notizen", exact=True).click()
        assert b.get_by_role("button", name="Neue Notiz", exact=False).count() == 0
        browser.close()


def test_assets_are_cached_only_with_matching_file_version(library):
    _, app = library
    client = app.test_client()
    version = client.get(API + "/books").json["books"][0]["version"]
    for resource in ["cover", "page/5", "pdf"]:
        plain = client.get(f"{API}/{resource}", query_string={"id": BOOK})
        assert plain.status_code == 200
        assert plain.headers["Cache-Control"] == "no-store"
        current = client.get(f"{API}/{resource}", query_string={"id": BOOK, "v": version})
        assert current.headers["Cache-Control"] == "private, max-age=31536000, immutable"
        stale = client.get(f"{API}/{resource}", query_string={"id": BOOK, "v": "1-1-1"})
        assert stale.headers["Cache-Control"] == "no-store"


def test_page_rejects_unknown_resolution(library):
    _, app = library
    response = app.test_client().get(API + "/page/1", query_string={"id": BOOK, "edge": "1000"})
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_input"


def test_rendered_pages_are_reused_until_the_file_changes(library, monkeypatch):
    root, app = library
    rendered = []
    original = book_store.render_page

    def counting(*args):
        rendered.append(args)
        return original(*args)

    monkeypatch.setattr(book_store, "render_page", counting)
    client = app.test_client()
    for _ in range(2):
        assert client.get(API + "/page/3", query_string={"id": BOOK}).status_code == 200
    assert len(rendered) == 1

    path = root / "ressourcen/quellen" / BOOK
    later = time.time_ns() + 10**9
    os.utime(path, ns=(later, later))
    assert client.get(API + "/page/3", query_string={"id": BOOK}).status_code == 200
    assert len(rendered) == 2


def test_catalogue_and_book_payload_are_cached_per_file_state(library):
    _, app = library
    client = app.test_client()
    book_store.describe_book.cache_clear()
    book_store.book_metadata.cache_clear()
    for _ in range(2):
        client.get(API + "/books")
        client.get(API + "/book", query_string={"id": BOOK})
    assert book_store.describe_book.cache_info().misses == 1
    assert book_store.describe_book.cache_info().hits == 1
    assert book_store.book_metadata.cache_info().misses == 1
    assert book_store.book_metadata.cache_info().hits == 1


def test_catalogue_keeps_titles_without_isbn_and_nested_groups(library):
    root, app = library
    write_pdf(root / "ressourcen/quellen/mathematik/schulbücher/oberstufe/qualifikationsphase/Mathe Q1.pdf")
    books = app.test_client().get(API + "/books").json["books"]
    entry = next(book for book in books if book["title"] == "Mathe Q1")
    assert entry["isbn"] == ""
    assert entry["subject"] == "mathematik"
    assert entry["group"] == "oberstufe / qualifikationsphase"


def test_book_without_recognisable_text_has_no_outline(library):
    root, app = library
    write_pdf(root / "ressourcen/quellen/mathematik/schulbuecher/ohne-text.pdf", outline=False)
    result = app.test_client().get(API + "/book", query_string={"id": "mathematik/schulbuecher/ohne-text.pdf"})
    assert result.json["outline"] == []
    assert result.json["outlineSource"] is None
    assert result.json["outlineConfidence"] is None


def test_scan_keeps_short_chapter_titles():
    text = {
        2: "Inhaltsverzeichnis\nDaten\n1.1 Zählen\nRechnen\n2.1 Addieren",
        10: "Daten\nAlles wird gezählt",
        20: "Rechnen\nAddieren und Subtrahieren",
    }
    outline, toc, confidence = scan_outline(text, 40)
    assert toc == 2
    assert [(node["title"], node["page"]) for node in outline] == [("1 Daten", 10), ("2 Rechnen", 20)]
    assert confidence == "low"


def test_scan_drops_formula_lines_as_chapter_titles():
    # Solche Zeilen stehen im erkannten Text unter Rechenaufgaben, nicht im Verzeichnis.
    text = {
        2: ("Inhaltsverzeichnis\n"
            "Das Integral lässt sich durch Rechtecke annähern [Skizze] 7\n"
            "1.1 Nähern\n"
            "Daten 9\n"
            "2.1 Zählen"),
        10: "Daten\nAlles wird gezählt",
        12: "Das Integral lässt sich durch Rechtecke annähern [Skizze]\nSkizze",
    }
    outline, _, _ = scan_outline(text, 40)
    assert [(node["title"], node["page"]) for node in outline] == [("2 Daten", 10)]


def test_scan_reads_contents_after_twelve_pages():
    text = {1: "Titel", 2: "Vorwort", 3: "Impressum",
            15: "Inhaltsverzeichnis\nDaten\n1.1 Zählen",
            30: "Daten\nKapitel eins"}
    outline, toc, _ = scan_outline(text, 60)
    assert toc == 15
    assert [(node["title"], node["page"]) for node in outline] == [("1 Daten", 30)]


def test_scan_confirms_chapters_by_printed_page_numbers():
    text = {
        2: "Inhaltsverzeichnis\n1 Daten 3\n1.1 Zählen 4\n2 Rechnen 6\n2.1 Addieren 7",
        3: "1\nVorwort", 4: "2\nHinweise", 5: "3\nDaten\nEinführung", 6: "4\nÜbungen",
        7: "5\nWeiter", 8: "6\nRechnen\nAufgaben", 9: "7\nBildnachweis", 10: "8\nRegister",
    }
    outline, _, confidence = scan_outline(text, 40)
    assert [(node["title"], node["page"]) for node in outline] == [("1 Daten", 5), ("2 Rechnen", 8)]
    assert confidence == "high"


def test_scan_nests_subsections_and_keeps_printed_pages():
    text = {
        2: ("Inhaltsverzeichnis\n1 Daten 3\n1.1 Zählen 4\n1.2 Vergleichen 5\n"
            "2 Rechnen 8\n2.1 Addieren 9"),
        5: "3\nDaten\nEinführung",
        6: "4\nZählen\nAufgaben",
        7: "5\nVergleichen\nAufgaben",
        10: "8\nRechnen\nAufgaben",
        11: "9\nAddieren\nÜbungen",
    }
    outline, _, confidence = scan_outline(text, 20)
    assert confidence == "high"
    assert [(node["title"], node["page"], node.get("printedPage"),
             [(child["title"], child["page"], child.get("printedPage")) for child in node["children"]])
            for node in outline] == [
        ("1 Daten", 5, 3, [("1.1 Zählen", 6, 4), ("1.2 Vergleichen", 7, 5)]),
        ("2 Rechnen", 10, 8, [("2.1 Addieren", 11, 9)]),
    ]


def test_scan_reads_listing_contents_with_trailing_pages():
    text = {
        2: ("Inhaltsverzeichnis\n"
            "Übung macht den Meister 4-5\n"
            "Gebrochene Zahlen 6-10\n"
            "Schätzen und runden 8-9\n"
            "Rechnen mit natürlichen Zahlen 10-11\n"
            "Ornamente 12-13"),
        4: "4\nÜbung macht den Meister",
        5: "5\nWeitere Übungen",
        6: "6\nGebrochene Zahlen",
        7: "7\nBrüche ordnen",
        8: "8\nSchätzen und runden",
        9: "9\nRunden",
        10: "10\nRechnen mit natürlichen Zahlen",
        12: "12\nOrnamente",
        13: "13\nMuster",
    }
    outline, toc, confidence = scan_outline(text, 40)
    assert toc == 2
    assert confidence == "low"
    assert [(node["title"], node["page"], node["printedPage"]) for node in outline] == [
        ("Übung macht den Meister", 4, 4),
        ("Gebrochene Zahlen", 6, 6),
        ("Schätzen und runden", 8, 8),
        ("Rechnen mit natürlichen Zahlen", 10, 10),
        ("Ornamente", 12, 12),
    ]


def test_scan_keeps_listing_entries_after_misread_page_number():
    # Ein verlesenes Sprungziel (17 → 47) darf nicht alle folgenden Einträge verwerfen.
    text = {
        2: ("Inhaltsverzeichnis\nVielfache 4\nWinkel 13\nKreise 47\n"
            "Brüche 19\nDezimalzahlen 45"),
        4: "4\nVielfache", 13: "13\nWinkel", 17: "17\nKreise",
        19: "19\nBrüche", 45: "45\nDezimalzahlen",
    }
    outline, _, confidence = scan_outline(text, 60)
    assert confidence == "low"
    assert [node["printedPage"] for node in outline] == [4, 13, 19, 45, 47]


def test_scan_ignores_listing_label_below_the_header():
    # Arbeitsheft-Seiten enthalten das Wort „Inhaltsverzeichnis“ auch im Fließtext.
    text = {
        2: ("Mehr Aufgaben\nRechne 4\nAddiere 5\nHalbiere 6\nDividiere 7\n"
            "Multipliziere 8\nInhaltsverzeichnis"),
        4: "4\nTeilbarkeit",
    }
    outline, toc, confidence = scan_outline(text, 20)
    assert (outline, toc, confidence) == ([], None, None)


def test_scan_estimates_listing_offset_after_front_matter():
    # Ohne erkennbare Seitenzahlen im Text beginnt der Inhalt direkt nach dem Verzeichnis.
    text = {
        2: ("Inhaltsverzeichnis\nDaten 4-5\nZahlen 6-7\nFiguren 8-9\n"
            "Größen 10-11\nMessen 12-13\nSachrechnen 14-15"),
        3: "Daten sammeln 16-17\nZahlen ordnen 18-19",
    }
    outline, toc, confidence = scan_outline(text, 40)
    assert toc == 2
    assert confidence == "low"
    assert [node["page"] for node in outline] == [4, 6, 8, 10, 12, 14, 16, 18]


def test_scan_drops_listing_pages_inside_the_contents():
    # Ein verlesenes „11 → 1“ würde sonst als Kapitel auf die Titelseite springen.
    text = {
        2: ("Inhaltsverzeichnis\nZahlen 1\nDaten 14\nFiguren 20\n"
            "Größen 26\nMessen 32\nOrnamente 38"),
        4: "4\nZahlen", 14: "14\nDaten", 20: "20\nFiguren",
        26: "26\nGrößen", 32: "32\nMessen", 38: "38\nOrnamente",
    }
    outline, _, _ = scan_outline(text, 60)
    assert [(node["title"], node["page"]) for node in outline] == [
        ("Daten", 14), ("Figuren", 20), ("Größen", 26), ("Messen", 32), ("Ornamente", 38),
    ]


def test_listing_title_removes_ocr_remnants():
    assert listing_title("O Vielfache bestimmen") == "Vielfache bestimmen"
    assert listing_title("Rechnen mit Dezimalbrüchen E") == "Rechnen mit Dezimalbrüchen"
    assert listing_title("Tabellen untersuchen .....") == "Tabellen untersuchen"
    assert listing_title('"Gebrochene Zahlen"') == "Gebrochene Zahlen"
    assert listing_title("Geobrett – —") == "Geobrett"


def test_scan_reads_listing_with_dot_leaders():
    text = {
        2: ("Inhaltsverzeichnis\n"
            "Kapitel 1 Rechnen ....... 8\n"
            "Kapitel 2 Zahlen ....... 12\n"
            "Kapitel 3 Figuren ....... 16\n"
            "Kapitel 4 Größen ....... 20\n"
            "Kapitel 5 Daten ....... 24"),
        8: "8\nKapitel 1 Rechnen", 9: "9\nAufgaben", 10: "10\nÜbungen",
        12: "12\nKapitel 2 Zahlen", 13: "13\nAufgaben",
        16: "16\nKapitel 3 Figuren", 17: "17\nAufgaben",
        20: "20\nKapitel 4 Größen", 21: "21\nAufgaben",
        24: "24\nKapitel 5 Daten", 25: "25\nAufgaben",
    }
    outline, _, confidence = scan_outline(text, 40)
    assert confidence == "low"
    assert [(node["title"], node["page"]) for node in outline] == [
        ("Kapitel 1 Rechnen", 8),
        ("Kapitel 2 Zahlen", 12),
        ("Kapitel 3 Figuren", 16),
        ("Kapitel 4 Größen", 20),
        ("Kapitel 5 Daten", 24),
    ]


def block_column_words(rows, group=None, title_x=200, number_x=700, top=100, step=20):
    """Wortpositionen eines Verzeichnisses mit getrennten Titel- und Zahlenspalten."""
    words = []
    for index, (title, number) in enumerate(rows):
        y = top + index * step
        x = title_x
        for token in title.split():
            words.append((x, y, x + 8 * len(token), y + 10, token))
            x += 8 * len(token) + 4
        text = str(number)
        words.append((number_x - 8 * len(text), y, number_x, y + 10, text))
    for index, label in enumerate(group or []):
        y = top + index * step
        x = 10
        for token in label.split():
            words.append((x, y, x + 8 * len(token), y + 10, token))
            x += 8 * len(token) + 4
    return words


class FakePage:
    def __init__(self, words=()):
        self.words = list(words)

    def get_text(self, kind):
        return self.words if kind == "words" else ""


class FakePdf:
    def __init__(self, pages, page_count=30):
        self._pages = pages
        self.page_count = page_count

    def __getitem__(self, index):
        return self._pages[index]


def test_column_entries_pair_titles_with_page_numbers():
    rows = [
        ("Immer grösser, immer mal zehn", 3),
        ("Rechnen in Dänemark/Rechnen in Ungarn", 5),
        ("Addieren und subtrahieren", 7),
        ("Bahnkilometer/Wie lange unterwegs?", 9),
        ("Multiplizieren und dividieren", 11),
        ("Muster zeichnen", 13),
        ("Folgen fortsetzen", 15),
        ("Rechnen mit dem Rechenbaum", 17),
    ]
    # Eine schmale Spalte am linken Rand (Gruppenüberschrift) darf nicht gewinnen.
    words = block_column_words(rows, group=["Überblick", "Orientierung", "Addition"])
    assert column_entries(words) == rows


def test_layout_outline_reads_columns_without_heading():
    rows = [("Kapitel %d" % index, 3 + 2 * index) for index in range(8)]
    pages = [FakePage() for _ in range(30)]
    pages[1] = FakePage(block_column_words(rows))
    # Frontseiten mit Text, damit die Spaltenerkennung keine OCR startet.
    text = {number: "Seite" for number in range(3, 9)}
    outline, toc, confidence = layout_outline(text, FakePdf(pages))
    assert toc == 2
    assert confidence == "low"
    assert [(node["title"], node["printedPage"], node["page"]) for node in outline] == [
        (title, printed, printed) for title, printed in rows
    ]


def test_scan_reads_dotted_contents_without_heading():
    # Lehrerbände setzen die Seitenzahl unter die Punktlinie und sparen sich „Inhalt“.
    text = {
        5: ("Verwendung des Lehrerbandes .....\n5\n"
            "Lineare Gleichungssysteme .....\n7\n"
            "Lineare Gleichungen mit zwei Variablen .....\n8\n"
            "Systeme zeichnerisch lösen .....\n10\n"
            "Systeme rechnerisch lösen .....\n13\n"
            "Aufgaben zur Differenzierung .....\n16\n"
            "Vermischte Übungen .....\n18\n"
            "Das kann ich! .....\n20"),
        6: "Rund um die Parabel .....\n139\nKreuz und quer .....\n142",
        7: "Verwendung des Lehrerbandes: Prozessbezogene Kompetenzen",
    }
    outline, toc, confidence = scan_outline(text, 200)
    assert toc == 5
    assert confidence == "low"
    assert [(node["title"], node["printedPage"], node["page"]) for node in outline] == [
        ("Verwendung des Lehrerbandes", 5, 7),
        ("Lineare Gleichungssysteme", 7, 9),
        ("Lineare Gleichungen mit zwei Variablen", 8, 10),
        ("Systeme zeichnerisch lösen", 10, 12),
        ("Systeme rechnerisch lösen", 13, 15),
        ("Aufgaben zur Differenzierung", 16, 18),
        ("Vermischte Übungen", 18, 20),
        ("Das kann ich!", 20, 22),
        ("Rund um die Parabel", 139, 141),
        ("Kreuz und quer", 142, 144),
    ]


def test_broken_ocr_manifest_is_logged(library, caplog):
    root, _ = library
    relative = Path("ressourcen/quellen/mathematik/schulbuecher/Scan.pdf")
    path = root / relative
    write_pdf(path, outline=False)
    manifest = root / "wissen/mathematik/_system/manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{kaputt")
    with caplog.at_level(logging.WARNING):
        assert cached_text(AppConfig(root), path) == {}
    assert "nicht lesbar" in caplog.text


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_empty_shelf_points_to_the_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("MATERIAL_UI_PLUGIN_PATHS", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    root = tmp_path / "leer"
    (root / "ressourcen/quellen").mkdir(parents=True)
    book_store.clear_caches()
    app = create_app(config=AppConfig(root))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            page.goto(url)
            page.get_by_role("button", name="Schulbücher", exact=True).click()
            page.get_by_text("Lege Schulbuch-PDFs", exact=False).wait_for()
            assert page.locator(".sb-card").count() == 0
            browser.close()
    finally:
        app.extensions["material_runtime"].close()
        book_store.clear_caches()


@pytest.mark.skipif(sync_playwright is None, reason="Playwright ist nicht installiert")
def test_chapter_editor_replaces_detected_chapters(library):
    _, app = library
    with LiveServer(app, free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 850})
        page.goto(url)
        page.get_by_role("button", name="Schulbücher", exact=True).click()
        page.locator(".sb-card").first.click()
        reader = page.get_by_role("dialog")
        reader.get_by_role("img", name="PDF-Seite 1", exact=True).wait_for()
        # Kapitel lassen sich auch korrigieren, wenn eine PDF-Gliederung vorliegt.
        reader.get_by_text("Kapitel bearbeiten").click()
        rows = reader.locator(".sb-chapter-edit-row")
        assert rows.count() == 3
        assert rows.nth(0).locator("input[type=text]").input_value() == "Brüche"
        rows.nth(0).click()
        reader.get_by_role("button", name="Unterkapitel hinzufügen").click()
        child = reader.locator('.sb-chapter-edit-row[data-selected="true"]')
        child.locator("input[type=text]").fill("Zählen")
        child.locator("input[type=number]").fill("3")
        reader.get_by_role("button", name="Speichern").click()
        reader.get_by_text("Brüche", exact=True).click()
        reader.get_by_role("button", name="Zählen", exact=False).click()
        reader.get_by_role("img", name="PDF-Seite 3", exact=True).wait_for()
        reader.get_by_text("Kapitel bearbeiten").click()
        assert reader.get_by_role("button", name="Automatische Kapitel verwenden").is_visible()
        rows = reader.locator(".sb-chapter-edit-row")
        assert rows.count() == 4
        assert rows.nth(1).locator("input[type=text]").input_value() == "Zählen"
        assert rows.nth(1).locator("input[type=number]").input_value() == "3"
        browser.close()
