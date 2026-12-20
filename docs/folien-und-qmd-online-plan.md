# Einheitlicher Upload für Folien und QMDs — Plan und Marketplace-Alignment

Stand: 2026-12-19. Zugehöriger Thread: „Einheitlicher Upload für Folien und QMDs".
Verwandt: [online-material-eigener-server-plan.md](online-material-eigener-server-plan.md),
PR #25 (öffentliche HTML-Lesefassung, Branch `feature/public-html-lesefassung`).

## 1. Zielbild

Genau **eine Render-Instanz** (Materialwerkstatt, Build-Zeit) und **ein Artefakt-Vertrag**
(Manifest), den Server, Webroot, Classroom und Statistik nur konsumieren. Der Server
material.it-teaching.de bleibt render-frei (Invariante: „Der Server führt keinen Paketcode
aus" — eine qmd kann Codezellen enthalten; private Templates dürfen nicht auf den
publicen Server).

## 2. Artefakt-Vertrag (Manifest Schema 1, additiv)

Ein neuer `kind`-Wert plus eine neue Variante des etablierten Deck-Kinds in
`stunden[].material[]`, abwärtskompatibel. **`presentation` ist der in beiden Repos
etablierte Kind für Decks** (Materialwerkstatt `units.py` vergibt ihn, Webroot
`zeitstrahl.js` rendert `folie: m.kind === 'presentation'`, Server-`lernstatistik.py`
kennt ihn) — kein paralleles Kind erfinden:

```json
{ "name": "deck.qmd", "titel": "Brüche kürzen", "kind": "presentation",
  "pdf": "material/.../deck.pdf",           // Alt-Variante: PDF-Deck wie bisher
  "thumb": "..." }
{ "name": "deck.qmd", "titel": "Brüche kürzen", "kind": "presentation",
  "html_art": "folien",
  "url": "folien/brueche/deck.html",       // HTML-Folien im Paket
  "quelle": "folien/brueche/deck.qmd",      // optional: nur mit online_quelle: true
  "pdf": "material/.../deck.pdf" }          // optional: Druckfassung dazu
{ "name": "uebung.qmd", "titel": "Übungsblatt", "kind": "qmd",
  "url": "dokumente/uebung.html",           // gerendertes HTML, Pflicht
  "quelle": "dokumente/uebung.qmd" }        // optional: nur mit online_quelle: true
```

Regeln (Server, PR #23 und Review-Korrekturen): `qmd` benötigt `url`; `presentation`
benötigt mindestens `pdf` oder `url`, beide sind auch gemeinsam möglich. `quelle` ist
optional und wird nur nach gesonderter Freigabe mit `online_quelle: true` ausgeliefert.
`public_qmd()` übernimmt dabei nur öffentliche Kopfangaben und entfernt HTML-Kommentare;
der freigegebene Lesetext bleibt erhalten. Lokale Referenzen müssen im Paket vorhanden
sein, externe HTTP(S)-Verweise bleiben Links. Arbeitsblätter und alle anderen Kinds
behalten die PDF-Pflicht (`qualitaet()` liest bei Diagnose-Zielen direkt
`material[blatt]['pdf']`).

Die relative Verzeichnisstruktur bleibt erhalten; gleichnamige Dateien in verschiedenen
Unterverzeichnissen kollidieren nicht. Statische Dateien liegen unter
`{klasse}/folien/`, `{klasse}/dokumente/` und `{klasse}/material/`.

## 3. Producer (alle in der Materialwerkstatt)

| Art | Erzeugung | Paket-Inhalt | Online-Darstellung | Stand |
|---|---|---|---|---|
| Excalideck | Present-Bundle (dist, vite base `./`) + Deck-Artefakt via `SlidesService.ensure()`; Opt-in `online_folien: excalideck`; statischer Modus `?deck=…` in der Present-App (fetch ohne API, Speichern lädt herunter) | `folien/<einheit>/<name>/` (index.html + assets/ + deck.excalidraw) + `folien/<einheit>/<name>.qmd`, PDF bleibt unter `material/` | Present-App im Browser (Tafelsoftware: zeichnen während der Präsentation) | **umgesetzt** (Branch `feature/excalideck-online`; Browser-Test `static_mode_test.py`: Laden per URL, keine /api/-Aufrufe, Navigation) — **offen:** hand gepflegte Decks in `slides/`-Unterordnern (Deck-Assoziation wie folders.py) |
| QMD-Folien | `folien_html()` (`material_core/folien_html.py`): public_html-Render + Split an `#`/`##` (Semantik wie slide-pages.lua/outline.py) + schlanker Viewer (Tastatur, Zähler, Deep-Link, Druckansicht); Opt-in über Frontmatter `online_folien: true` | `folien/<name>.html` (eine Datei, Ressourcen eingebettet, MathML) + `folien/<name>.qmd`, PDF bleibt unter `material/` | Foliensatz im Browser | **umgesetzt** (Branch `feature/folien-html`) |
| PDF-Decks | vorhandener Typst/LaTeX-Build wie Arbeitsblätter | `material/.../deck.pdf` + `thumb` | Browser-PDF-Viewer | besteht unverändert |
| QMD-Dokumente | `public_html()` (PR #25) via `_ready_plan`, Neutral-Variante ohne Autorangaben/aktive Inhalte | `dokumente/<relative-pfad>.html`; QMD-Download nur mit `online_quelle: true` | gerendertes HTML, Source optional anklickbar | **umgesetzt** (Branch `feature/qmd-paketbau`) |

Derselbe Writer erzeugt lokale Vorschau und Online-Artefakt — einmal geschrieben, zweimal
aufgerufen.

## 4. Änderungen je Repo

- **materialwerkstatt:** Umgesetzt im Branch `feature/qmd-paketbau` (gestapelt auf PR #25)
  für **QMD-Dokumente** (Kind `qmd` aus Frontmatter `kind: qmd`):
  `completion_materials` (`units.py`) erkennt das Kind; `_entries` (`plugins/online/__init__.py`)
  setzt Meta `html` (Zielpfad unter `build/neutral/`) + `quelle` und `pdf: None` — gleiche
  Freigabelogik wie PDFs (`online: true` + freie Lizenz, sonst Publish-Sperre);
  `_check_pdfs` prüft die HTML-Aktualität (mtime gegen Quelle, „HTML fehlt/veraltet“ in
  `pending`); `_ready_plan` rendert nach via `public_html()`; `build_manifest` lässt
  URL-basierte Einträge durch das Gate `online and (pdf or html)` und schreibt `url` +
  `quelle`; `stage_materials` kopiert HTML + QMD-Quelle nach `dokumente/<einheit>/` und
  schreibt Web-Pfade + `sha256`; `PublicationPlan.revision()` hasht `urls`/`quellen`
  mit (Legacy-Hash ohne URL-Materialien unverändert); `manifest_changes` erfasst
  `url`/`quelle`. **Folien-Writer umgesetzt** im Branch `feature/folien-html`
  (gestapelt auf `feature/qmd-paketbau`): `material_core/folien_html.py` rendert über
  `public_html()` und teilt an `#`/`##` in Folien mit Viewer; `_entries` setzt für
  Präsentationen mit Frontmatter `online_folien: true` zusätzlich `html`
  (`build/folien/`) + `quelle` + `html_art`, das PDF bleibt; `_check_pdfs` meldet
  „Folien fehlt/veraltet“, `_ready_plan` dispatcht an `folien_html()`; `stage_materials`
  legt Folien unter `folien/<einheit>/` ab (Dokumente weiter unter `dokumente/`).
  **Excalideck umgesetzt** im Branch `feature/excalideck-online` (gestapelt auf
  `feature/folien-html`): statischer Modus `?deck=…` in der Present-App
  (`src/excalideck/present/src/App.jsx`), Writer `plugins/online/excalideck.py`
  (Present-dist + Deck-Artefakt via `SlidesService.ensure()` als Ordner unter
  `build/folien/<rel>/`), `_entries` mit `online_folien: excalideck` und
  Template-Erkennung (`template_slide_design`), `_check_pdfs` prüft Bundle gegen
  Deck-Artefakt (Hash + Signatur), `stage_materials` kopiert Bundle-Ordner mit
  Query-Erhalt, `revision()` hasht das Deck mit. Browser-Test `static_mode_test.py`.
  **Offen:** hand gepflegte Decks in `slides/`-Unterordnern und Classroom-Anzeige.
- **online-material:** `_manifest` in `app/publish.py` akzeptiert neue Felder/Kinds
  (`quelle` in `_referenz`). Umgesetzt in PR #23 (Branch `feat/manifest-folien-qmd`):
  `qmd` ist URL-basiert (`url` + `quelle` Pflicht, PDF optional); `presentation`
  (etablierter Deck-Kind) darf PDF wie bisher **oder** `url` + `quelle`;
  **alle anderen Materialien behalten die bisherige PDF-Pflicht** (bewusst konservativ:
  `qualitaet()` greift bei Diagnose-Zielen direkt auf `material[blatt]['pdf']` zu, und
  Alt-Pakete bleiben unverändert valide). Content-Type für `.qmd` ist Host-nginx-Sache
  (Config liegt außerhalb des Repos; Download als octet-stream ist akzeptabel, Online-Anzeige
  läuft über die gerenderte HTML-`url`). **Webroot-Verlinkung umgesetzt** (Commit 28ea282
  auf PR #23): `folienZeile` verlinkt den HTML-Foliensatz (`url`) bevorzugt,
  `blattKarte`/`blattZeile` behalten PDF wo vorhanden und fallen sonst auf „Öffnen“ (url)
  zurück — Legacy-Materialien unverändert. **Ops-Hinweis CSP:** Der Folien-Viewer bringt
  ein Inline-Script mit (Navigation); die Host-nginx-CSP muss für den `folien/`-Pfad
  Inline-Scripts erlauben (wie bei `apps/`).
- **classroom / om-statistik:** nur Anzeige/Filter beim Manifest-Konsum, keine Render-Logik.

## 5. Rollout

1. Vertrag in den Docs beider Repos festschreiben (dieses Dokument).
2. online-material zuerst: Validierung + Tests + Deploy (akzeptiert neue Felder, bevor
   ein Paket sie benutzt). **Erledigt als PR #23** (online-material, `feat/manifest-folien-qmd`);
   Deploy nach Merge.
3. Materialwerkstatt: Writer + Paketbau + Tests; pro Folien-Art ein Pilot-Paket.
   **QMD-Dokumente umgesetzt** (Branch `feature/qmd-paketbau`, PR #27 auf PR #25 gestapelt,
   inkl. End-to-End-Test über die Build-Route); **QMD-Folien umgesetzt** (Branch
   `feature/folien-html`, PR auf #27 gestapelt, inkl. echtem Pandoc-Render-Test und
   End-to-End über die Build-Route); **Excalideck-Online-Modus umgesetzt** (Branch
   `feature/excalideck-online`, PR auf #28 gestapelt, inkl. Playwright-Browser-Test
   des statischen Modus); **offen:** hand gepflegte Decks in `slides/`-Unterordnern.
4. Anzeige in Webroot und Classroom nachziehen. **Webroot-Links umgesetzt** (PR #23,
   Commit 28ea282); Classroom-Anzeige offen. Alt-Pakete laufen unverändert weiter.

## 6. Zukunftsoptionen (nicht gleichzeitig umsetzen)

- **office.opencoding.de:** Lehrer-Office online, optional Sync zur Offline-Werkstatt.
  Leitplanken: Pipeline headless/importierbar halten (`material_core` ist eigenständiges
  Paket), Sync-Fläche ist das Dateilayout (`unterricht/`, qmd in Git), Publish über
  denselben `/api/publish`-Vertrag.
- **slides.opencoding.de:** Slides erstellen, Excalideck als eigenständige Tafelsoftware.
  Leitplanken: Present-Bundle + `.excalidraw`-Format als versioniertes Artefakt-Paar,
  App nicht an Materialwerkstatt-Pfade koppeln. Siehe aber Abschnitt 7.4 (Herkunfts-Regel).

Konsistenzprinzip: **Vertrag + geteilte Codebasis statt Ort** — jede künftige Instanz
importiert die Pipeline und publish*t nach demselben Vertrag, statt neu zu implementieren.

## 7. Alignment mit dem Classroom-Marketplace (`classroom.plugin/1`)

Quelle: Thread [classroom marketplace->dungeonmaster](t3-thread://v2/86ed7557-0ca4-416a-8adf-07089b4256ec/4b74c1b8-7152-4714-865e-0461cb7efc47),
Protokoll-Doku: `classroom_core/docs/plugins.md`.

### 7.1 Ausgangslage

Das Classroom liest Material heute **handverdrahtet** aus dem geteilten Webroot
(`online-material/app/classroom_katalog.py`: `Path(webroot)/klasse/manifest.json`,
`klasse-katalog/katalog.json`; ebenso `classroom_core/player/catalog.py`). Das ist
dasselbe Integrationsmuster, das der Marketplace-Thread beim Spiele-Broker gerade durch
`classroom.plugin/1` ersetzt. Konsequenz: material.it-teaching.de wird selbst ein Plugin.

### 7.2 Manifest-Skizze

`GET https://material.it-teaching.de/.well-known/classroom-plugin.json` (öffentlich):

```json
{
  "protocol": "classroom.plugin/1",
  "id": "material",
  "name": "Online-Material (Materialwerkstatt)",
  "version": "0.1.0",
  "description": "Klassenpakete, Arbeitsblätter, Folien und Übungs-Apps aus der Materialwerkstatt; Übersicht verlinkt ausschließlich öffentliche Lesefassungen ohne Autorangaben.",
  "api_base": "https://material.it-teaching.de/plugin/api/v1",
  "join_url": "https://material.it-teaching.de/",
  "capabilities": ["status", "overview"]
}
```

Gleiche-Herkunft-Pflicht ist erfüllt (alles auf material.it-teaching.de). Installation
wie bei jedem Plugin: Admin trägt Manifest-URL + API-Token unter `/classroom/plugins`
ein; optionaler Eintrag im Verzeichnis-Feed (`OM_PLUGIN_DIRECTORY_URL`).

### 7.3 Endpunkte

`GET <api_base>/status` (Bearer, Read-Only-Token `MATERIAL_PLUGIN_API_TOKEN`, getrennt
vom schreibenden `PUBLISH_KEY`):

```json
{
  "protocol": "classroom.plugin/1", "ok": true,
  "name": "Online-Material (Materialwerkstatt)", "version": "0.1.0",
  "material": { "klassen": 12, "stunden": 340, "eintraege": 1250 }
}
```

`GET <api_base>/overview` — Mapping auf den Artefakt-Vertrag (Abschnitt 2), konsequent
datenminimiert wie im Protokoll gefordert:

| Overview-Feld | Quelle | Bemerkung |
|---|---|---|
| `titel` | `material[].titel` | |
| `kind` | `material[].kind` (`worksheet`/`presentation`/`qmd`) | |
| `url` | `material[].url` (neutrales HTML oder HTML-Folien) bzw. `material[].pdf` | nur freigegebene Fassungen; HTML ohne aktive Inhalte und ohne externes Nachladen |
| `thumb` | `material[].thumb` | Vorschaubild |
| — | `author`, nicht freigegebene `quelle`- und Print-PDF-Dateien | **bewusst nicht enthalten** (Datenminimierung) |

`POST <api_base>/launch` (sobald die Spezifikation im Marketplace-Thread final ist;
dortiger Stand: Single-Use-Ticket, Classroom redirectet die Lehrkraft nur auf die
Ticket-URL): Abbildung „Folien präsentieren" als Lehrkraft-Aktion — Ticket für die
jeweilige lokale `material[].url` unter `https://material.it-teaching.de/{klasse}/`.
Launch-Ziel muss wegen der Herkunfts-Regel auf material.it-teaching.de liegen; externe
Verweise werden nicht als Launch-Ziel verwendet.

### 7.4 Konsequenzen für diesen Plan

- **Folien-Präsentation läuft auf material.it-teaching.de selbst.** Ein separater Host
  (slides.opencoding.de, Abschnitt 6) wäre nur als *eigene* Plugin-ID mit eigenem
  Manifest zulässig, nicht als Launch-Ziel des Material-Plugins.
- **`public_html` (PR #25) wird Pflicht-Komponente:** Der Marketplace-`/overview` darf
  nur datenminimierte Lesefassungen verlinken — genau das leistet `public_html`
  (keine Autorangaben, kein Netz-Nachladen, Parser-Prüfung gegen externe Ressourcen).
- **Upload-Flow unverändert:** Materialwerkstatt → `POST /api/publish` → Webroot; die
  Plugin-API liegt lesend oben drauf. PR #25 bleibt unangetastet.

### 7.5 Offene Abstimmung

- Die `launch`-Spezifikation entsteht gerade im Marketplace-Thread (Core-Modelle drin,
  DB/Frontend/E2E offen). Das Material-Plugin **adoptiert die finale Form**, statt eine
  eigene zu definieren; bis dahin plant Abschnitt 7.3 nur mit `status`/`overview`.
- Der Marketplace-Code in `classroom_core`/`classroom_frontend` ist derzeit uncommitted
  (auf dem Player-Vertrag-Stand aufgesetzt) — das Protokoll kann sich noch bewegen.
- Abstimmungsnotiz an den Marketplace-Thread wurde am 2026-12-19 gesendet.
- Audit 2026-12-19: Scanner-Lücken geschlossen (iframe-srcdoc rekursiv, aktive Inhalte
  wie Script/Event-Handler/javascript:-URLs werden blockiert), Lua-Filter als
  prüfbare Zeichensuche umgeschrieben — PR #25, Commit `05a0128`.
