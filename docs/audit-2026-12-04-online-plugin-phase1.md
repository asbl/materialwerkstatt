# Audit Phase 1: Plugin `online` (Veröffentlichung auf material.it-teaching.de), 04.12.2026

Gegenstand: Commit `e549b69` (Plugin `src/material_ui/plugins/online/`, `online:`-Block in
`units.py`, Tests `src/tests/test_online_material_plugin.py`) plus Nachbesserungen `a72306a`.
Geprüft lokal: Quelltext (frisch gelesen), 12 Unit-Tests (grün), Manifest-Loader des Plugin-Hosts,
AST-Parse, bestehende units-Tests unverändert (82 passed; Fehler/Errors sind das in dieser
Umgebung fehlende flask — vor dem Audit identisch). Kein Browser/kein Flask in dieser Umgebung.

## 1. Bestätigt

- **Veröffentlichungsregel wie geplant:** Einsatz in der Vergangenheit + Häkchen. `fertig` der
  Einheit bzw. `arbeitsblaetter_fertig` des konkreten Einsatz-Materials, inkl. Erbe-Regel für
  Decks (`material_done_flags` repliziert `UnitService._read`). Tests decken Zukunft/heute,
  Material-vs-Einheit-Häkchen ab.
- **due automatisch:** Ende der letzten Unterrichtsstunde je Tag aus den Kalender-Events
  (`lesson_ends`), Ausfall/Feiertag ignoriert, Fallback `T23:59:00`. Getestet.
- **Nur bereinigte Versionen online:** Manifest-Material nur mit `online: true` im QMD-Frontmatter
  UND vorhandener PDF; Preview meldet getrennt `not_online` und `missing_pdf`. Getestet.
- **Manifest Schema 1:** Sets aus `online_uebungen.yaml` mit URL `/apps/<app>.html?set=…&stunde=…`
  (Code nie in der URL — Test), `pflicht` aus `online.plicht`, Fördermaterial über `angebot.yaml`
  aufgelöst. Getestet.
- **`online:`-Block in `einheit.yaml`:** `pflicht`/`foerder` werden validiert und normalisiert
  (Duplikate entfernt), ungültige Werte abgelehnt, ohne Block bleibt alles wie bisher. Getestet.
- **Plugin-Host:** Manifest lädt (`id` = Ordnername = `online`, Assets existieren, `active_by_default`
  als builtin), `systemRequirements` (rsync) wird geparst.
- **Publish sicher voreingestellt:** `dry_run` default true, Ziel nur aus `OM_PUBLISH_TARGET`
  (nie aus dem Request), rsync als Systemanforderung deklariert.
- **Datenschutz im Plugin:** keine Personen-/Secret-Daten; Codes ausschließlich serverseitig,
  nie in URLs; Routen liegen unter dem Plugin-Token-Schutz des Hosts.

## 2. Befunde (alle in `a72306a` behoben)

- **B1 (mittel, Korrektheit):** `build` schrieb das Manifest mit den Build-Quellpfaden
  (`build/pdf/…`) und kopierte PDFs unter `stem.pdf` — `output_filename` kann den Namen ändern.
  Die ausgelieferte Seite hätte falsche PDF-Links gehabt. Fix: `stage_materials()` in
  `publication.py`; Manifest-`pdf` zeigt auf `material/<einheit>/<echter-name>.pdf`.
- **B2 (mittel, Aliasing):** `build_manifest` übernahm die Material-Dicts der Kandidaten per
  Referenz; `stage_materials` mutierte `pdf` und damit auch die Preview-Daten. Fix: `dict(m)`-Kopie
  in `build_manifest`. Test fängt beides (Web-Pfad im Manifest, erneutes Staging mit frischem Manifest).
- **B3 (niedrig):** `__import__("json")` in der Route, dafür ungenutzte Imports (`re`, `shutil`) in
  `__init__.py`. Fix: `json`/`shutil` per Top-Level-Import in `publication.py`, Route aufgeräumt.
- **B4 (niedrig):** rsync war nicht als Systemanforderung deklariert. Fix: `systemRequirements` in
  `plugin.json`.
- **B5 (Hinweis):** Plugin-ID muss zum Ordnernamen passen und `[a-z0-9-]+` erfüllen — deshalb
  einwortiges `online` statt `online-material` (Underscore-Paket + relative Imports wären sonst
  gebrochen). Umbenennung vor dem ersten Commit erfolgt.

## 3. Nicht geprüft (in dieser Umgebung nicht möglich)

- Routen Ende-zu-Ende über Flask-Testclient (`/preview`, `/build`, `/publish`) und die Rail-Ansicht
  im Browser — flask/playwright fehlen hier (bestehende Browser-Tests fallen deshalb aus).
  `ctx.api(url)` ohne Optionen gegen `api.js` geprüft (`options = {}` default) — Signatur ok.
- Kalender-Anbindung (`ctx.service("calendar").events`) nur best-effort mit Fallback auf `{}`;
  gegen ein laufendes kalender-Plugin nicht exerchrt.
- PDF-Aktualität: Preview prüft nur Datei-Existenz, nicht `pdf_is_current` (Build-Abhängigkeiten)
  — wie beim lernstand-Export erst im Build-Pipeline-Schritt vorgesehen.

## 4. Nachtrag 04.12.2026

Behebung B1–B4 in Commit `a72306a`; Tests 12/12 grün (`test_online_material_plugin.py`),
units-Suite unverändert. Offen aus Phase 1 bleibt bewusst: statisches Zeitstrahl-HTML und echter
Upload (erst sinnvoll, wenn der Server aus Phase 0 live ist).
