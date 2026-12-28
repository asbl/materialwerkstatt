# Einheitlicher Upload für Folien und QMDs — Plan und Marketplace-Alignment

Stand: 2026-12-20. Zugehöriger Thread: „Einheitlicher Upload für Folien und QMDs".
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
{ "name": "deck.qmd", "kind": "presentation", "html_art": "excalideck",
  "url": "viewer/excalideck/index.html?deck=../../folien/brueche/deck.excalidraw",
  "deck": "folien/brueche/deck.excalidraw",
  "hashes": { "deck": "...", "viewer": "..." } }
```

Regeln (Server, PR #23 und Review-Korrekturen): `qmd` benötigt `url`; `presentation`
benötigt mindestens `pdf` oder `url`, beide sind auch gemeinsam möglich. `quelle` ist
optional. Arbeitsblätter mit `online: true` und freier Lizenz liefern sie immer mit, damit
Lehrkräfte in Classroom eine eigene Fassung anlegen können; `online_quelle: false` schließt
ein Blatt aus. Dokumente und Folien liefern sie nur mit `online_quelle: true`.
`public_qmd()` übernimmt dabei nur öffentliche Kopfangaben und entfernt HTML-Kommentare;
der freigegebene Lesetext bleibt erhalten. Lokale Referenzen müssen im Paket vorhanden
sein, externe HTTP(S)-Verweise bleiben Links. Excalideck benötigt zusätzlich das lokale
Deck, den gemeinsamen Present-Viewer und passende Deck-/Viewer-Hashes. Arbeitsblätter
und alle anderen Kinds behalten die PDF-Pflicht (`qualitaet()` liest bei Diagnose-Zielen
direkt `material[blatt]['pdf']`).

Die relative Verzeichnisstruktur bleibt erhalten; gleichnamige Dateien in verschiedenen
Unterverzeichnissen kollidieren nicht. Statische Dateien liegen unter
`{klasse}/folien/`, `{klasse}/dokumente/` und `{klasse}/material/`. Der Present-Viewer
liegt genau einmal unter `{klasse}/viewer/excalideck/`; alle Decks eines Pakets teilen
ihn über den `?deck=…`-Parameter.

## 3. Producer (alle in der Materialwerkstatt)

| Art | Erzeugung | Paket-Inhalt | Online-Darstellung | Stand |
|---|---|---|---|---|
| Excalideck | Deck-Artefakt via `SlidesService.ensure()` oder vorhandenes Frontmatter-`deck`; Opt-in `online_folien: excalideck`; statischer Modus `?deck=…` ohne Material-UI-API | ein Viewer unter `viewer/excalideck/` plus Decks unter `folien/<relative-pfad>/`; QMD und PDF optional | Present-App im Browser (Tafelsoftware: zeichnen während der Präsentation) | **umgesetzt** (Branch `feature/excalideck-online`; Browser-Test `static_mode_test.py`: Laden per URL, keine /api/-Aufrufe, Navigation) |
| QMD-Folien | `folien_html()` (`material_core/folien_html.py`): public_html-Render + Split an `#`/`##` + Viewer für Tastatur, Touch, Zoom, Vollbild, Deep-Link und Druck; Opt-in über `online_folien: true` oder `html` | `folien/<relative-pfad>.html` plus versionierte lokale Viewer-JS; QMD und PDF optional | Foliensatz im Browser | **umgesetzt** (Branch `feature/folien-html`) |
| PDF-Decks | vorhandener Typst/LaTeX-Build wie Arbeitsblätter | `material/.../deck.pdf` + `thumb` | Browser-PDF-Viewer | besteht unverändert |
| QMD-Dokumente | `public_html()` (PR #25) via `_ready_plan`, Neutral-Variante ohne Autorangaben/aktive Inhalte | `dokumente/<relative-pfad>.html`; QMD-Download nur mit `online_quelle: true` | gerendertes HTML, Source optional anklickbar | **umgesetzt** (Branch `feature/qmd-paketbau`) |

Derselbe Writer erzeugt lokale Vorschau und Online-Artefakt — einmal geschrieben, zweimal
aufgerufen.

## 4. Änderungen je Repo

- **materialwerkstatt:** `_entries` setzt die Build-Pfade für HTML, Deck und optionale
  Quelle; `online_quelle: true` ist die gesonderte Freigabe für den QMD-Download.
  `_check_outputs` prüft PDF, Deck und HTML getrennt. `publication_signature()` baut auf
  `BuildService.render_signature()` auf und erfasst damit Quelle, Bilder, Filter,
  Vorlagen und Renderer; `_ready_plan()` dispatcht über strukturierte Job-Arten statt
  über Fehlertexte. `artifacts()` plant alle Zieldateien vor dem ersten Schreibzugriff,
  erhält Unterverzeichnisse und verweist auf Kollisionen. `stage_materials()` verwendet
  denselben Plan für Kopien und Hashes, bereinigt freigegebene QMDs mit `public_qmd()`
  und legt den Present-Viewer nur einmal ab. `PublicationPlan.revision()` und
  `manifest_changes()` nutzen Artefakt-Hashes; fehlende Hashes in Alt-Manifesten werden
  als unbekannter Dateistand statt als gesicherter Austausch gemeldet. Handgepflegte
  Decks werden über das vorhandene Frontmatter-`deck` zugeordnet. Der statische
  Present-Modus lädt Decks same-origin ohne Credentials; `static_mode_test.py` prüft
  Laden, Navigation, fehlende Decks und das Fehlen von `/api/`-Aufrufen.
- **online-material:** `_manifest` in `app/publish.py` akzeptiert die additiven Felder;
  `qmd` benötigt `url`, `presentation` mindestens `pdf` oder `url`, und `quelle` ist
  optional. Für Excalideck prüft der Server Deck-Pfad, exakte Viewer-URL, vorhandene
  Viewer-JavaScript-Dateien sowie Deck- und Viewer-Hashes. Content-Type für `.qmd` ist
  Host-nginx-Sache; die Online-Anzeige läuft über die gerenderte HTML-`url`.
  `materialLinks()` im Webroot bietet Hauptaktion sowie vorhandene PDF-, Deck- und
  QMD-Links an und erhält externe HTTP(S)-Verweise sowie kodierte Query-Parameter.
  Der Classroom zeigt Folien und Dokumente nur eingeloggten Lehrkräften; die öffentliche
  Gastansicht enthält weiterhin keine Unterrichtsdaten. Die HTML-Folien-Navigation liegt
  in einer separaten lokalen JavaScript-Datei, nicht in einem Inline-Script.
- **classroom / om-statistik:** nur Anzeige/Filter beim Manifest-Konsum, keine Render-Logik.

### Freigabe und Prüfung

Der öffentliche Export unterstützt auch reine HTML-QMDs. Die Klassen `.notes`,
`.speaker-notes` und `.private` markieren private Pandoc-Blöcke und Spans.
Bei Online-Folien mit solchen Markierungen oder reinem HTML-Format entfällt die
zusätzliche Druckfassung. Die Quelle bleibt lokal, außer wenn `online_quelle: true`
gesetzt ist. Das erzeugt eine bereinigte QMD mit ausgewählten Kopffeldern. Bei
markierten Blöcken kann Pandoc die Markdown-Formatierung normalisieren. Freitext
und separat verknüpfte, handgepflegte Decks vor der Freigabe selbst prüfen.

Links in HTML werden auf die tatsächlich veröffentlichten Ziele umgeschrieben.
Fehlende lokale Ziele erscheinen beim Vorbereiten als Warnung und der Linktext
bleibt ohne anklickbare Adresse erhalten.

Die optionale Liste `artifacts` im Materialeintrag enthält für jede Paketdatei
`role`, `path` und `sha256`. Rollen sind `url`, `pdf`, `quelle`, `deck` und
`script`. Der gemeinsam verwendete Present-Viewer behält seinen Verzeichnishash.
Schema 1 bleibt für ältere Clients lesbar.

### Lokaler Vertragstest mit beiden Repositories

Nach `inv deck-present-build` mit einem Checkout von online-material und dessen
Python-Umgebung aus dem Stamm der Materialwerkstatt starten:

```sh
OM_TEST_REPO=/pfad/online-material OM_TEST_PYTHON=/pfad/online-material/.venv/bin/python \
  PYTHONPATH=src python3 -m pytest -q src/tests/test_online_contract.py
```

Der Test nutzt ein temporäres Webroot, veröffentlicht synthetische Materialien
per TestClient, prüft die Ablehnung eines beschädigten Pakets und führt einen
Rollback aus. Es werden keine Live-Daten übertragen.

## 5. Rollout

1. Vertrag in den Docs beider Repos festschreiben (dieses Dokument).
2. online-material zuerst: Validierung + Tests + Deploy (akzeptiert neue Felder, bevor
   ein Paket sie benutzt). **Erledigt als PR #23** (online-material, `feat/manifest-folien-qmd`);
   Deploy nach Merge.
3. Materialwerkstatt: Writer + Paketbau + Tests; pro Folien-Art ein Pilot-Paket.
   **QMD-Dokumente, QMD-Folien und Excalideck umgesetzt** in den gestapelten Branches
   `feature/qmd-paketbau`, `feature/folien-html` und `feature/excalideck-online`.
   Die Review-Korrekturen umfassen Quellenfreigabe, Kollisionsschutz, signaturbasierte
   Aktualität, gemeinsamen Viewer und strukturierte Build-Jobs. Ein gemischtes Paket
   mit Arbeitsblatt, QMD, HTML-Folien und einem Excalideck durchläuft den echten
   Server-Entpack- und Validierungscode.
4. Anzeige in Webroot und Classroom nachziehen. **Webroot-Links und Classroom-Anzeige
   umgesetzt**; externe HTTP(S)-Materialien und optionale Formate folgen demselben
   Vertrag. Alt-Pakete laufen unverändert weiter.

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
  "capabilities": ["status", "overview", "launch"]
}
```

Gleiche-Herkunft-Pflicht ist erfüllt (alles auf material.it-teaching.de). Installation
wie bei jedem Plugin: Admin trägt Manifest-URL + API-Token unter `/classroom/plugins`
ein; optionaler Eintrag im Verzeichnis-Feed (`OM_PLUGIN_DIRECTORY_URL`).

**Umsetzungsstand 28.12.2026:** Manifest und API liegen im Server-Repo
(`online-material`, PR #77), die Übersicht im Classroom-Frontend-Adapter
(`classroom_frontend`, PR #49). Die Version im Manifest/Status ist die Version des
laufenden Servers; `repository` zeigt auf `asbl/materialwerkstatt`. Ohne gesetztes
`MATERIAL_PLUGIN_API_TOKEN` (oder `..._FILE`) antworten Manifest und API mit 404.
Die Routen sind sowohl im Altbetrieb (`app/main.py`) als auch im Classroom-Betrieb
auf der Materialdomain (`app/classroom_runtime.py`, Host-Portal) registriert. Im
Classroom-Betrieb kommen Bestand und Links aus den aktiven Klassen-Releases
(`/classroom/seite/<klasse>?seite=…` für Dokumente/Folien,
`/classroom/katalog-datei/<klasse>/…` für PDFs/Vorschaubilder); im Altbetrieb aus
den Webroot-Manifesten. Die nginx-Regeln stehen in `deploy/material-domain.nginx`
des Server-Repos.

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
datenminimiert wie im Protokoll gefordert. Das Protokoll erwartet die Liste unter
`cards`; jede Karte ist ein deduplizierter Materialeintrag mit absolutem Link auf
`<base_url>/<klasse>/…`:

| Overview-Feld | Quelle | Bemerkung |
|---|---|---|
| `klasse` | Klassenordner (`klasse-05` …) | |
| `titel` | `material[].titel` | |
| `kind` | `material[].kind` (`worksheet`/`presentation`/`qmd`) | nur diese drei Arten |
| `url` | `material[].url` (neutrales HTML, HTML-Folien oder Present-Viewer) bzw. `material[].pdf` | absolute URL der freigegebenen Fassung; im Classroom-Betrieb auf die Lehrkraftrouten der Classroom-Domain, im Altbetrieb direkt unter der Materialdomain |
| `thumb` | `material[].thumb` | optionales Vorschaubild |
| — | `author`, nicht freigegebene `quelle`- und Print-PDF-Dateien | **bewusst nicht enthalten** (Datenminimierung); der Classroom-Adapter verwirft Unbekanntes zusätzlich |

Die Antwort wird so begrenzt, dass sie unter dem 64-KiB-Limit des Protokolls bleibt
(`status.material.eintraege` nennt die Gesamtzahl).

`POST <api_base>/launch` (Bearer) ist umgesetzt: Body `{"user": "<classroom-user>",
"optionen": {"url": "<übersicht-url>"}}`. Startbar sind nur veröffentlichte
Präsentationen; die Antwort enthält eine einmalige, 300 s gültige `launch_url` auf
`https://material.it-teaching.de/plugin/launch?ticket=…` mit gleicher Herkunft wie
`api_base`. Beim Einlösen leitet der Dienst per 303 auf die Materialdomain weiter:
im Classroom-Betrieb auf `/inhalt/<kurzlebiges-ticket>/…` (Lehrkraft-Ticket aus
Release und Betrachterprüfsumme, 12 h), im Altbetrieb auf die veröffentlichte
Webroot-URL. Externe Verweise werden nicht als Launch-Ziel verwendet.

In der Übersicht rendert der Classroom-Adapter für Präsentationen den Knopf
**Präsentieren**, der `optionen.url` als Formularfeld an `/classroom/plugins/material/start`
übergibt; der generische Starten-Knopf der Marketplace-Karte entfällt dafür
(`LAUNCH_UEBER_KARTEN`).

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

- `status`, `overview` und `launch` sind umgesetzt. Für den Betrieb auf dem Server
  müssen noch die nginx-Regeln aus `deploy/material-domain.nginx` nachgezogen und
  `MATERIAL_PLUGIN_API_TOKEN` in der geschützten `.env` gesetzt werden.
- Abstimmungsnotiz an den Marketplace-Thread wurde am 2026-12-19 gesendet.
- Audit 2026-12-19: Scanner-Lücken geschlossen (iframe-srcdoc rekursiv, aktive Inhalte
  wie Script/Event-Handler/javascript:-URLs werden blockiert), Lua-Filter als
  prüfbare Zeichensuche umgeschrieben — PR #25, Commit `05a0128`.

## Lösungen in öffentlichen Ausgaben

Lesefassung, HTML-Folien, QMD-Download und Schülerdeck entfernen Lösungen auf dem Quelltext
(`material_core/public_solutions.py`): `[Lösung: …]`, `[Erwartungshorizont: …]`, `[Rot …]`, `.loesung`,
`.content-hidden`, profilabhängiges `.content-visible`, `.mini-auswertung` und `loesung`-Angaben in
Zeichnungen. Lässt sich eine Markierung nicht sicher entfernen, wird nicht veröffentlicht.

- Folien mit Lösungen bekommen in den Online-Modi keine Druckfassung.
- Das Schülerdeck entsteht neu unter `build/excalideck/`, ohne Anmerkungen aus dem Lehrkraftdeck.
- Handgepflegte Decks werden bei Lösungen in der Quelle oder roter Schrift abgewiesen.
- Nicht erkennbar sind Lösungen ohne Markierung, in Bildern oder handschriftlich in anderer Farbe.
