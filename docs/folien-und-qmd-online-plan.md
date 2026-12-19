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

Zwei neue `kind`-Werte in `stunden[].material[]`, abwärtskompatibel:

```json
{ "name": "deck.qmd", "titel": "Brüche kürzen", "kind": "folien",
  "url": "folien/brueche/index.html",      // Präsentations-HTML im Paket
  "quelle": "folien/brueche.qmd",           // Pflicht: Originaldatei
  "pdf": "material/.../deck.pdf",           // optional: Druckfassung
  "thumb": "..." }
{ "name": "uebung.qmd", "titel": "Übungsblatt", "kind": "qmd",
  "quelle": "dokumente/uebung.qmd",          // Pflicht: .qmd als Source
  "url": "dokumente/uebung.html" }           // gerendertes HTML
```

`quelle` ist Pflicht (Re-Render-Fähigkeit für künftige Instanzen). Ablage wie heute
`apps/*.html` und `material/*.pdf`: statische Dateien unter `{klasse}/folien/` bzw.
`{klasse}/dokumente/`.

## 3. Producer (alle in der Materialwerkstatt)

| Art | Erzeugung | Paket-Inhalt | Online-Darstellung |
|---|---|---|---|
| Excalideck | Present-Bundle via `present_build.py`, Online-Modus (read-only, Deck per URL-Parameter) | `folien/present/` + `folien/<name>.excalidraw` | statisch im Browser |
| QMD-Folien | neuer HTML-Folien-Writer neben `pandoc_typst.py` (z. B. Pandoc → reveal.js, Assets lokal) | `folien/<name>/index.html` + Assets, `quelle` | gerendertes HTML |
| PDF-Decks | vorhandener Typst/LaTeX-Build wie Arbeitsblätter | `material/.../deck.pdf` + `thumb` | Browser-PDF-Viewer |
| QMD-Dokumente | HTML-Writer über vorhandene Pipeline, Neutral-Varianten wie `public_pdf` | `dokumente/<name>.qmd` + `.html` | gerendertes HTML, Source anklickbar |

Derselbe Writer erzeugt lokale Vorschau und Online-Artefakt — einmal geschrieben, zweimal
aufgerufen.

## 4. Änderungen je Repo

- **materialwerkstatt:** Paketbau in `plugins/online/publication.py` um YAML-Listen
  `folien:`/`dokumente:` erweitern (analog `arbeitsblaetter:`, gleiche Freigabelogik
  `online: true`/`lizenz_frei`); Writer in `material_core`; `gemeinsam.py`-Flow unverändert.
- **online-material:** `_manifest` in `app/publish.py` akzeptiert neue Felder/Kinds
  (`quelle` in `_referenz`). Umgesetzt in PR #23 (Branch `feat/manifest-folien-qmd`):
  Kinds `folien`/`qmd` sind URL-basiert — `name`, `url` und `quelle` Pflicht, PDF optional;
  **alle anderen Materialien behalten die bisherige PDF-Pflicht** (bewusst konservativ:
  `qualitaet()` greift bei Diagnose-Zielen direkt auf `material[blatt]['pdf']` zu, und
  Alt-Pakete bleiben unverändert valide). Content-Type für `.qmd` ist Host-nginx-Sache
  (Config liegt außerhalb des Repos; Download als octet-stream ist akzeptabel, Online-Anzeige
  läuft über die gerenderte HTML-`url`); Webroot-Seiten verlinken nur.
- **classroom / om-statistik:** nur Anzeige/Filter beim Manifest-Konsum, keine Render-Logik.

## 5. Rollout

1. Vertrag in den Docs beider Repos festschreiben (dieses Dokument).
2. online-material zuerst: Validierung + Tests + Deploy (akzeptiert neue Felder, bevor
   ein Paket sie benutzt). **Erledigt als PR #23** (online-material, `feat/manifest-folien-qmd`);
   Deploy nach Merge.
3. Materialwerkstatt: Writer + Paketbau + Tests; pro Folien-Art ein Pilot-Paket.
4. Anzeige in Webroot und Classroom nachziehen. Alt-Pakete laufen unverändert weiter.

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
(`classroom_frontend/classroom_katalog.py`: `Path(webroot)/klasse/manifest.json`,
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
| `kind` | `material[].kind` (`worksheet`/`folien`/`qmd`) | |
| `url` | **öffentliche Lesefassung**: `public_html()`-Ausgabe unter `build/neutral/` (kind `qmd`/`folien`) bzw. neutrales PDF via `public_pdf()` (kind `worksheet`) | niemals Autor-PDF; ohne aktive Inhalte (Script, Event-Handler, javascript:-URLs) |
| `thumb` | `material[].thumb` | Vorschaubild |
| — | `author`, `quelle` (qmd/excalidraw), Print-PDF | **bewusst nicht enthalten** (Datenminimierung) |

`POST <api_base>/launch` (sobald die Spezifikation im Marketplace-Thread final ist;
dortiger Stand: Single-Use-Ticket, Classroom redirectet die Lehrkraft nur auf die
Ticket-URL): Abbildung „Folien präsentieren" als Lehrkraft-Aktion — Ticket für
`https://material.it-teaching.de/{klasse}/folien/<name>/index.html?ticket=…`.
Launch-Ziel muss wegen der Herkunfts-Regel auf material.it-teaching.de liegen.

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
