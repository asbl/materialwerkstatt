"""Oberflaechenrahmen: Kopfzeile, Befehlspalette, Rail, Frontmatter-Faltung, Gestaltungs-Tokens."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from material_ui.app import create_app
from material_ui.config import AppConfig
from test_material_ui import LiveServer, free_port, host_css, sync_playwright, write_qmd

STATIC = Path(__file__).resolve().parents[1] / "material_ui" / "static"
LONG_FRONTMATTER = (
    "---\ntitle: Langes Blatt\nlang: de\nformat:\n  pdf:\n    toc: false\n    papersize: a4\n"
    "header-includes:\n- \\usepackage{tikz}\n---\n\nInhaltstext\n"
)


def _open(playwright, url, tmp_viewport=(1400, 900), path="unterricht/blatt.qmd"):
    browser = playwright.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": tmp_viewport[0], "height": tmp_viewport[1]})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script(
        'localStorage.setItem("material-ui:auto-render", "false"); localStorage.setItem("material-ui:active-view", "folder")'
    )
    page.goto(f"{url}/?path={path}", wait_until="networkidle")
    return browser, page, errors


def test_host_stylesheets_are_split_in_cascade_order_and_use_tokens():
    template = (STATIC.parent / "templates" / "index.html").read_text(encoding="utf-8")
    names = re.findall(r"asset_url\('(app[\w-]*\.css)'\)", template)
    assert names[0] == "app.css" and len(names) == len(set(names)) >= 9
    for name in names:
        assert (STATIC / name).is_file(), name
    # Kein Stylesheet vergroessert sich wieder zur Sammeldatei.
    assert max(len((STATIC / name).read_text(encoding="utf-8").splitlines()) for name in names) < 700

    css = host_css()
    for token in ("--space-2:", "--radius-md:", "--shadow-2:", "--focus-ring:", "--bar-height:"):
        assert token in css
    # Radien und Fokusring kommen aus den Tokens, nicht aus Einzelwerten.
    assert not re.search(r"border-radius:\s*(?:[2-9]|1[0-9]|20)px\s*[;}]", css)
    assert "outline: 2px solid var(--accent);\n  outline-offset: 2px;" not in css


def test_header_has_single_row_controls_and_no_separate_view_strip():
    template = (STATIC.parent / "templates" / "index.html").read_text(encoding="utf-8")
    assert "workspace-view-controls" not in template
    header = template[template.index('<header class="app-header">'):template.index("</header>")]
    for element in ("view-switch", 'id="newDoc"', 'id="newMenuToggle"', 'id="toggleFocusMode"', 'id="themeToggle"', 'id="workspaceNavigation"'):
        assert element in header, element


def test_browser_header_menus_view_switch_and_command_palette(tmp_path):
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    write_qmd(tmp_path / "unterricht" / "blatt.qmd", "---\ntitle: Blatt\n---\n\nText\n")
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser, page, errors = _open(pw, url)
            from playwright.sync_api import expect

            # Ansichtsumschalter sitzt in der Kopfzeile und schaltet die Spalten um.
            expect(page.locator(".app-header .view-switch")).to_be_visible()
            expect(page.locator("#workspace")).to_have_attribute("data-view", "split")
            page.locator('[data-workspace-view="edit"]').click()
            expect(page.locator(".preview-pane")).to_be_hidden()
            page.locator('[data-workspace-view="split"]').click()
            expect(page.locator(".preview-pane")).to_be_visible()

            # Neu-Menue: Import ist ein Nebenweg, "Neu" bleibt ein Klick.
            expect(page.locator("#newMenuPanel")).to_be_hidden()
            if page.locator("#newMenuToggle").is_visible():
                page.locator("#newMenuToggle").click()
                expect(page.locator("#newMenuPanel")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.locator("#newMenuPanel")).to_be_hidden()

            # Farbschema und Optionen liegen im Einstellungsmenue.
            page.locator("#headerMenuToggle").click()
            expect(page.locator("#headerMenuPanel #themeToggle")).to_be_visible()
            page.keyboard.press("Escape")

            # Strg+K fokussiert die Suche, ">" schaltet auf Befehle.
            page.keyboard.press("Control+k")
            expect(page.locator("#documentSearch")).to_be_focused()
            page.locator("#documentSearch").fill(">dunkel")
            expect(page.locator("#documentResults .command-option")).to_have_count(1)
            expect(page.locator("#searchOverlay")).to_have_class(re.compile("command-mode"))
            expect(page.locator(".facet-filters")).to_be_hidden()
            page.keyboard.press("Enter")
            assert page.evaluate("document.documentElement.dataset.theme") == "dark"
            expect(page.locator("#searchOverlay")).to_be_hidden()

            # Befehle ohne Treffer sagen das, Material wird davon nicht beeinflusst.
            page.locator("#documentSearch").fill(">gibtesnicht")
            expect(page.locator("#documentResults")).to_contain_text("Kein Befehl gefunden")
            page.locator("#documentSearch").fill("blatt")
            expect(page.locator("#documentResults .document-option").first).to_contain_text("Blatt")
            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def test_browser_rail_has_labels_and_index_title_follows_view(tmp_path):
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    write_qmd(tmp_path / "unterricht" / "blatt.qmd", "---\ntitle: Blatt\n---\n\nText\n")
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser, page, errors = _open(pw, url)
            from playwright.sync_api import expect

            expect(page.locator("#folderViewButton .rail-label")).to_have_text("Ordner")
            expect(page.locator("#tagTreeViewButton .rail-label")).to_have_text("Material")
            # Jede sichtbare Beschriftung passt in den Knopf (kein Abschneiden).
            overflow = page.evaluate(
                "[...document.querySelectorAll('.index-rail-button .rail-label')]"
                ".filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.textContent)"
            )
            assert overflow == []
            expect(page.locator("#indexTitle")).to_have_text("Ordner und Dateien")
            page.locator("#tagTreeViewButton").click()
            expect(page.locator("#indexTitle")).to_have_text("Material finden")
            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def test_browser_collapsed_index_keeps_rail_and_resizer_works_from_keyboard(tmp_path):
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    write_qmd(tmp_path / "unterricht" / "blatt.qmd", "---\ntitle: Blatt\n---\n\nText\n")
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser, page, errors = _open(pw, url)
            from playwright.sync_api import expect

            page.locator("#toggleIndex").click()
            # Eingeklappt bleibt die Rail als Symbolleiste bedienbar.
            expect(page.locator("#viewRail")).to_be_visible()
            expect(page.locator("#folderViewButton")).to_be_visible()
            expect(page.locator("#expandIndex")).to_be_visible()
            expect(page.locator("#indexContent")).to_be_hidden()
            # Ein Klick auf eine Ansicht klappt den Index auf und zeigt sie.
            page.locator("#tagTreeViewButton").click()
            expect(page.locator("#indexContent")).to_be_visible()
            expect(page.locator("#indexTitle")).to_have_text("Material finden")
            # Breite per Tastatur aendern, Doppelklick setzt auf den Standard zurueck.
            page.locator("#indexResizer").focus()
            page.keyboard.press("ArrowRight")
            expect(page.locator("#indexResizer")).to_have_attribute("aria-valuenow", "310")
            page.locator("#indexResizer").dblclick()
            expect(page.locator("#indexResizer")).to_have_attribute("aria-valuenow", "300")
            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def test_browser_folder_tree_does_not_scroll_sideways(tmp_path):
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    folder = "unterricht/mathematik/klasse-05/thema/arbeitsblaetter"
    write_qmd(tmp_path / folder / "ab_blatt.qmd", "---\ntitle: Übungen\nkind: Arbeitsblatt\n---\n\nText\n")
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser, page, errors = _open(pw, url, path=f"{folder}/ab_blatt.qmd")
            from playwright.sync_api import expect

            page.locator("#navigationFolder").fill(folder)
            page.locator("#navigationFolder").press("Enter")
            page.locator("#navigationFolder").blur()
            page.wait_for_load_state("networkidle")
            expect(page.locator(f'#folderEntries button[data-document="{folder}/ab_blatt.qmd"]')).to_be_visible()
            # Aktionsknoepfe mittig in der Zeile statt fester Spaltenbreite: nichts laeuft seitlich weg.
            overflow = page.eval_on_selector("#indexContent", "node => node.scrollWidth - node.clientWidth")
            assert overflow <= 1, overflow
            note = page.locator("#folderEntries button[data-worksheet-note]").first
            assert note.bounding_box()["width"] <= 32
            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def test_browser_long_frontmatter_is_folded_and_short_stays_open(tmp_path):
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    write_qmd(tmp_path / "unterricht" / "lang.qmd", LONG_FRONTMATTER)
    write_qmd(tmp_path / "unterricht" / "kurz.qmd", "---\ntitle: Kurz\n---\n\nInhaltstext\n")
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser, page, errors = _open(pw, url, path="unterricht/lang.qmd")
            from playwright.sync_api import expect

            expect(page.locator(".qmd-fold-placeholder")).to_contain_text("Metadaten · Langes Blatt")
            expect(page.locator(".cm-content")).to_contain_text("Inhaltstext")
            expect(page.locator(".cm-content")).not_to_contain_text("papersize")
            page.locator(".qmd-fold-placeholder").click()
            expect(page.locator(".cm-content")).to_contain_text("papersize")

            page.goto(f"{url}/?path=unterricht/kurz.qmd", wait_until="networkidle")
            expect(page.locator(".cm-content")).to_contain_text("title: Kurz")
            expect(page.locator(".qmd-fold-placeholder")).to_have_count(0)
            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def test_browser_narrow_navigation_drawer_closes_on_outside_click(tmp_path):
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    write_qmd(tmp_path / "unterricht" / "blatt.qmd", "---\ntitle: Blatt\n---\n\nText\n")
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser, page, errors = _open(pw, url, tmp_viewport=(390, 844))
            from playwright.sync_api import expect

            # Telefonbreite: nichts laeuft horizontal aus dem Fenster.
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            expect(page.locator("#workspaceNavigation")).to_be_visible()
            page.locator("#workspaceNavigation").click()
            expect(page.locator(".workspace-index")).to_be_visible()
            page.locator("#workspace").click(position={"x": 370, "y": 20})
            expect(page.locator(".workspace-index")).to_be_hidden()
            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def _css_block(css, selector):
    start = css.index(selector)
    return css[start:css.index("}", start)]


def test_theme_catalog_matches_stylesheets_and_settings_tab():
    template = (STATIC.parent / "templates" / "index.html").read_text(encoding="utf-8")
    # Das Farbschema-Stylesheet folgt den Grundtokens, damit Varianten sie ueberschreiben.
    assert "asset_url('app.css')" in template
    assert template.index("app.css") < template.index("app-themes.css")
    # Das Boot-Skript setzt die gespeicherte Wahl vor dem ersten Aufbau.
    assert (STATIC / "theme-boot.js").is_file()
    assert template.index("theme-boot.js") < template.index("asset_url('app.css')")
    for element in ('id="settingsTabAppearance"', 'id="settingsAppearance"', 'id="themeModes"',
                    'id="themeLightChoices"', 'id="themeDarkChoices"', 'id="themeAccents"', 'id="themeStatus"'):
        assert element in template, element

    module = (STATIC / "theme.js").read_text(encoding="utf-8")
    catalog = re.findall(r'id: "([\w-]+)", scheme: "(\w+)"', module)
    assert [scheme for _id, scheme in catalog] == ["light"] * 4 + ["dark"] * 4
    # Jedes Theme hat eine Vorschau; die Standardpaletten erben ihre Farben.
    css = host_css()
    for theme, _scheme in catalog:
        assert f'[data-theme-preview="{theme}"]' in css, theme
    # Die Varianten muessen dieselben Tokens setzen wie der Dunkelmodus, sonst
    # erbt eine Palette einzelne Farben des Grundthemes.
    reference = set(re.findall(r"(--[\w-]+):", _css_block(
        (STATIC / "app.css").read_text(encoding="utf-8"), ':root[data-theme="dark"],')))
    themes_css = (STATIC / "app-themes.css").read_text(encoding="utf-8")
    variants = re.findall(r':root\[data-palette="([\w-]+)"\],', themes_css)
    # Katalog und Stylesheet nennen dieselben Varianten; die Standardpaletten
    # (hell in :root, dunkel in [data-theme="dark"]) brauchen keinen eigenen Block.
    assert set(variants) == {theme for theme, _scheme in catalog} - {"light", "dark"}
    assert len(variants) == len(set(variants))
    for variant in variants:
        tokens = set(re.findall(r"(--[\w-]+):", _css_block(themes_css, f':root[data-palette="{variant}"],')))
        assert tokens == reference, variant

    # Akzentfarben: je Akzent ein heller und ein dunkler Satz, "theme" nutzt die Palette.
    accent_catalog = re.search(r"export const ACCENTS = \[(.*?)\n\];", module, re.S).group(1)
    accents = re.findall(r'id: "([\w-]+)"', accent_catalog)
    assert accents == ["theme", "petrol", "blue", "green", "ochre", "violet", "red"]
    accent_tokens = {"--accent-light", "--accent-light-hover", "--accent-light-contrast",
                     "--accent-dark", "--accent-dark-hover", "--accent-dark-contrast"}
    for accent in accents[1:]:
        buttons = f'[data-accent="{accent}"], [data-accent-preview="{accent}"]'
        tokens = set(re.findall(r"(--[\w-]+):", _css_block(themes_css, buttons)))
        assert tokens == accent_tokens, accent


def test_browser_theme_settings_choose_light_and_dark_theme(tmp_path):
    if sync_playwright is None:
        pytest.skip("Playwright fehlt")
    from playwright.sync_api import expect
    write_qmd(tmp_path / "unterricht" / "blatt.qmd", "---\ntitle: Blatt\n---\n\nText\n")
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            # Helles System: "System" loest die helle Palette auf.
            page = browser.new_context(color_scheme="light").new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script('localStorage.setItem("material-ui:auto-render", "false")')
            page.goto(url, wait_until="networkidle")

            page.locator("#headerMenuToggle").click()
            page.locator("#showSettings").click()
            page.wait_for_selector("#settingsModal.open")
            page.locator("#settingsTabAppearance").click()
            assert page.locator("#themeLightChoices [data-theme-choice]").count() == 4
            assert page.locator("#themeDarkChoices [data-theme-choice]").count() == 4
            assert page.locator("[data-theme-mode]").count() == 3
            # Jede Vorschau traegt die Flaechenfarbe ihres Themes.
            assert page.eval_on_selector(
                '[data-theme-preview="light-warm"]',
                "el => getComputedStyle(el).getPropertyValue('--bg').trim()") == "#f7f2e7"
            assert page.eval_on_selector(
                '[data-theme-preview="dark-contrast"]',
                "el => getComputedStyle(el).getPropertyValue('--bg').trim()") == "#08090b"

            page.locator('#themeLightChoices [data-theme-choice="light-warm"]').click()
            assert page.evaluate("document.documentElement.dataset.palette") == "light-warm"
            assert page.evaluate("document.documentElement.dataset.theme") == "light"
            assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(247, 242, 231)"
            assert page.locator('#themeLightChoices [data-theme-choice="light-warm"]').get_attribute("aria-pressed") == "true"

            # Akzentfarbe: uebersteuert den Akzent der Palette, unabhaengig davon.
            assert page.locator("#themeAccents [data-accent-choice]").count() == 7
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()") == "#8a5a1e"
            page.locator('#themeAccents [data-accent-choice="violet"]').click()
            assert page.evaluate("document.documentElement.dataset.accent") == "violet"
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()") == "#6b3fb5"
            assert page.evaluate('localStorage.getItem("material-ui:accent")') == "violet"
            assert page.locator('#themeAccents [data-accent-choice="violet"]').get_attribute("aria-pressed") == "true"
            expect(page.locator("#themeStatus")).to_contain_text("Akzent Violett")

            page.locator('#themeDarkChoices [data-theme-choice="dark-nord"]').click()
            assert page.evaluate("document.documentElement.dataset.palette") == "dark-nord"
            assert page.evaluate("document.documentElement.dataset.theme") == "dark"
            assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(27, 32, 40)"
            assert page.locator('[data-theme-choice][aria-pressed="true"]').count() == 1
            expect(page.locator("#themeStatus")).to_contain_text("Nordlicht")
            # Im dunklen Schema gilt der dunkle Wert desselben Akzents.
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()") == "#bda2f7"

            # "Wie Theme" nimmt die Akzentwahl zurueck: der Palettenakzent gilt wieder.
            page.locator('#themeAccents [data-accent-choice="theme"]').click()
            assert page.evaluate("document.documentElement.dataset.accent") is None
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()") == "#8db4d6"
            assert page.evaluate('localStorage.getItem("material-ui:accent")') == "theme"

            # "System" merkt sich beide Paletten; welche gilt, entscheidet das System.
            page.locator('[data-theme-mode="system"]').click()
            assert page.evaluate("document.documentElement.dataset.theme") == ""
            assert page.evaluate("document.documentElement.dataset.palette") == "light-warm"
            assert page.evaluate('localStorage.getItem("material-ui:theme")') == "system"
            assert page.evaluate('localStorage.getItem("material-ui:theme-light")') == "light-warm"
            assert page.evaluate('localStorage.getItem("material-ui:theme-dark")') == "dark-nord"
            page.emulate_media(color_scheme="dark")
            expect(page.locator("html")).to_have_attribute("data-palette", "dark-nord")
            assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(27, 32, 40)"

            # Der Kopfumschalter bleibt der schnelle Wechsel der Betriebsart.
            page.locator("#closeSettingsModalButton").click()
            page.locator("#headerMenuToggle").click()
            page.locator('#themeToggle [data-theme-option="dark"]').click()
            assert page.evaluate("document.documentElement.dataset.theme") == "dark"
            assert page.evaluate("document.documentElement.dataset.palette") == "dark-nord"
            assert page.locator('#themeToggle [aria-pressed="true"]').get_attribute("aria-label") == "Dunkel"

            page.reload(wait_until="networkidle")
            assert page.evaluate("document.documentElement.dataset.palette") == "dark-nord"
            assert not errors
            browser.close()
    finally:
        app.extensions["material_runtime"].close()


def test_theme_boot_sets_stored_choice_before_the_page_builds():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js ist nicht installiert")
    module = STATIC / "theme-boot.js"
    script = '''
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

// Der Dateiinhalt laeuft je Fall in einem eigenen Kontext: als CommonJS-Modul
// wuerde node die Datei nur einmal ausfuehren.
const source = readFileSync(FILE, "utf8");

function boot(store, darkSystem) {
  const attributes = {};
  vm.runInNewContext(source, {
    localStorage: { getItem: key => (key in store ? store[key] : null) },
    document: { documentElement: { setAttribute: (name, value) => { attributes[name] = value; } } },
    window: { matchMedia: () => ({ matches: darkSystem }) },
  });
  return attributes;
}

// Feste Betriebsart: Theme, Palette und Akzent stehen vor dem ersten Aufbau.
assert.deepEqual(
  boot({ "material-ui:theme": "dark", "material-ui:theme-dark": "dark-nord", "material-ui:accent": "violet" }, false),
  { "data-theme": "dark", "data-palette": "dark-nord", "data-accent": "violet" });
// System: das Betriebssystem entscheidet, welche Palette gilt.
assert.deepEqual(boot({ "material-ui:theme-light": "light-warm" }, false), { "data-theme": "", "data-palette": "light-warm" });
assert.deepEqual(boot({ "material-ui:theme-dark": "dark-contrast" }, true), { "data-theme": "", "data-palette": "dark-contrast" });
// Paletten des anderen Farbschemas und "Wie Theme" bleiben aussen vor; theme.js
// prueft danach endgueltig.
assert.deepEqual(boot({ "material-ui:theme": "light", "material-ui:theme-light": "dark-nord", "material-ui:accent": "theme" }, false),
  { "data-theme": "light" });
assert.deepEqual(boot({ "material-ui:theme": "blau" }, false), { "data-theme": "" });
assert.deepEqual(boot({}, true), { "data-theme": "" });
'''.replace("FILE", json.dumps(str(module)))
    result = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
