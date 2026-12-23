# Plan: Online-Material auf dem eigenen Server (material.it-teaching.de)

> Historischer Plan. Für den aktuellen [Classroom-Veröffentlichungsweg](gemeinsam-veroeffentlichen.md) gelten die dort beschriebenen API- und Release-Regeln.

Stand: 2026-12-04. Dieser Plan baut auf `docs/online-uebungen-klasse-5-plan.md` auf, ersetzt aber
die Plattformfrage: **eigener Server statt Moodle/LearningView**. Entscheidungen aus dem Thread:

- Alles läuft auf `material.it-teaching.de` (eigener Host, siehe `server_migration/runbooks/`).
- Schüler verbinden sich mit einem **Code** (kein Konto, kein Name). Der Server beherrscht zusätzlich
  **LTI 1.3** und übergibt dabei den Code (Muster: `miniworlds-lti/`).
- **Möglichst wenig personenbezogene Daten** — nur pseudonyme Codes, keine Namen/E-Mails.
- Auswertung für die Lehrkraft: Zeit, richtig / mit Hilfe richtig / falsch, Zusatzaufgaben danach,
  vor/nach Fälligkeit, Pflicht- vs. optionale Aufgaben.

Geprüft am Quelltext: `mathe-lernapps/core/` (engine.js, log.js, scorm.js, embed.js, link.js,
recorder.js), `materialwerkstatt/src/material_ui/` (units.py, unit-planning.js, Plugin-Architektur,
lernstand-Plugin), `materialwerkstatt/src/material_core/lernstand.py`, `miniworlds-lti/app/`,
`server_migration/runbooks/`.

---

## 1. Zielbild

```
Materialwerkstatt (lokal)                material.it-teaching.de
┌──────────────────────────┐   Publish   ┌─────────────── nginx ───────────────┐
│ Plugin „online-material" │ ──────────► │  /            statisch: Zeitstrahl, │
│  · Häkchen + vergangene   │  manifest   │               bereinigte PDFs,      │
│    Stunden prüfen         │  + Dateien  │               Fördermaterial        │
│  · bereinigte Versionen   │ ──────────► │  /api/*, /lti/*  → uvicorn (127.0.0.1)│
│  · Fördermaterial anhängen│             │               SQLite: Codes + Events  │
│  · Codes erzeugen (einmalig│            │  /lehrkraft     Dashboard + Export    │
│    sichtbar)              │             └──────────────────────────────────────┘
└──────────────────────────┘                          ▲
                                                      │ Code im Header/Fragment
                                     Schüler: Code von Webseite / QR / LTI-Launch
                                     Apps: mathe-lernapps (report.js) + H5P (xAPI-lite)
```

- **Zeitstrahl:** vergangene, gehakte Stunden als chronologische Übersicht je Klasse — gespiegelt
  aus der Planungsansicht der Materialwerkstatt (`einheit.yaml`-Einsätze × Kalender-Stunden).
- **Arbeitsblätter:** nur **bereinigte Versionen** (lizenzrechtlich unbedenklich) online.
- **Fördermaterial** je Stunde: PDF-Download oder interaktive Form (Lernapp mit Code / H5P mit xAPI).
- **Interaktive Übungen:** mathe-lernapps melden jeden Aufgabenversuch an den Server; die Lehrkraft
  sieht, welcher Code was bearbeitet hat.

---

## 2. Architektur

Zwei Prozesse auf dem bekannten neuen Host (169.58.201.195, INWX-DNS, Muster aus
`server_migration/runbooks/backend-migration.txt` und `bettermarks-lernstand-migration.txt`):

| Schicht | Umsetzung | Muster |
|---|---|---|
| Webroot statisch | `/srv/online-material/html`, nginx-Site, Zertifikat per `online-material-tls-bootstrap`-Timer, Health via `sites.json` | `scripts/static_site_install.py` |
| API + LTI | Uvicorn/FastAPI, rootless Docker unter `containers`, nur `127.0.0.1:18005`, Host-nginx proxyt `/api/*` und `/lti/*` und setzt `X-Forwarded-For` neu | miniworlds-backend (`compose.json`, Host-nginx) |
| Daten | eine SQLite-Datei im Daten-Volume, täglicher Backup-Timer 03:45 + Offsite-Verify, Health prüft Backup-Alter < 26 h | miniworlds-backend |
| Statisch veröffentlicht | `manifest.json` + PDFs + `index.html` (Zeitstrahl), erzeugt vom Materialwerkstatt-Plugin, hochgeladen per rsync/SSH-Schlüssel oder authentifiziertem POST `/api/publish` | lernstand-Plugin `export.py` (katalog.json, Export-Lock, Revisions-Hashes) |

Die Apps laden weiterhin **nur eigene Assets** (bestehende Regel, `tests/check_dist.py`) — der
Server ist die einzige externe Adresse, die ein Schülergerät braucht.

---

## 3. Veröffentlichung aus der Materialwerkstatt (Plugin `online-material`)

Neues Plugin unter `src/material_ui/plugins/online_material/` (Manifest wie `plugins/kalender/`
 bzw. externes Paket wie `material-ui-stundenplan/stundenplan/plugin.json`).

### 3.1 Was wird veröffentlicht — Häkchen + Vergangenheit

Eine **Stunde** = Kalender-Einsatz (`teaching`, Klasse, Datum; siehe `unit-planning.js`) mit
zugewiesenem Einsatz aus `einheit.yaml` (`einsatz: [{datum, lerngruppe, material, notiz}]`).

**Regel:** Eine Stunde erscheint online, wenn

1. `datum` in der **Vergangenheit** liegt (Publish-Zeitpunkt), und
2. in Material-ui das **Häkchen** gesetzt ist: `fertig: true` der Einheit bzw.
   `arbeitsblaetter_fertig: {<datei>: true}` für das konkrete Arbeitsblatt
   (`units.py:144-149, 207-215`, Schalter in `unit-editor.js` „Fertig – Bearbeitung abgeschlossen“).

Das Plugin zeigt in der Planungsansicht je vergangener Stunde den Publish-Status und bietet
**Vorschau vor dem Veröffentlichen** (Liste der betroffenen Stunden/Materialien). Nichts wird ohne
diese Vorschau hochgeladen.

Als Klausur erkannte Dateien (also auch „Probeklausur“) bleiben gesperrt, selbst mit `online: true`.
Für Probeklausuren als Vorbereitungsmaterial gibt es eine ausdrückliche Freigabe: `online: true`
**und** `online_klausur: true` im QMD-Frontmatter (`publication.online_klausur_freigabe`). Die
zugehörige Musterlösung braucht dieselben beiden Schalter, sonst bleibt sie privat. Echte Klausuren
und Klassenarbeiten werden dadurch nicht freigegeben; die Vorschau listet weiter gesperrte Dateien
unter `klausur_gesperrt`.

### 3.2 Bereinigte Versionen bei problematischen Lizenzen

- Pro Material wird die Lizenz im QMD-Frontmatter erfasst (`lizenz: eigen|cc0|ofl|…`,
  versionsanhänge wie `cc0-1.0` gelten als frei). Alles, was nicht **eigen / CC0 / OFL**
  ist (z. B. CC-BY-Bilder ohne mitgeführtes Impressum, Verlags-Cliparts), gilt als „nicht
  online-fähig“; ein leeres Feld gilt als nicht frei.
- Zu jedem solchen Material gehört eine **bereinigte Version** (Fremdcontent entfernt/ersetzt,
  Quellenangabe verbleibt), referenziert als `online_datei: <relativer .pdf-Pfad>` im selben
  Frontmatter (Validierung wie `online_pfad` im `lernstand`-Block, `material_core/lernstand.py`).
  Online wird **ausschließlich** die bereinigte Datei ausgeliefert — nie das Original.
- **Umgesetzt** im Plugin `online` (`publication.py`: `lizenz_frei` / `ausliefer_pdf` /
  `lizenz_gesperrt`): `POST /build` verweigert das Hochladen mit Fehlerliste, solange ein
  freigegebenes (`online: true`) Material nicht freie Lizenz und keine bereinigte Datei hat
  (Publish-Sperre); `GET /preview` listet diese Materialien unter `lizenz_gesperrt`.
- Lizenz-Übersicht der Vorlagen: `THIRD-PARTY-NOTICES.md` und `assets/symbole/` der Lernapps
  (CC BY 4.0 mit Namensnennung — `build.py` bettet die Nennung ein, bleibt also online zulässig).

### 3.3 Zeitstrahl und Publish-Format

Im Tab **Online** eine Klasse auswählen und **Veröffentlichung prüfen** anklicken.
Die Vorschau vergleicht das vorbereitete Paket mit dem Manifest am Ziel. Sie zeigt,
welche Materialien, Lösungen, Übungen und Förderangebote hinzukommen, ersetzt werden oder entfallen.
Bei älteren Veröffentlichungen ohne Prüfsumme ist der Dateistand separat gekennzeichnet.
**Klasse jetzt veröffentlichen** prüft die Freigaben nochmals und überträgt das
geprüfte Paket. Eine Änderung am Paket, an den freigegebenen Inhalten oder am
veröffentlichten Stand erfordert eine neue Vorschau. HTTPS verwendet dafür
`PUT /api/publish` und benötigt den passenden Stand des Online-Servers.
Bei rsync zeigt `OM_PUBLISH_TARGET` auf das Webroot oder den Ordner der gewählten
Klasse. Das Ziel ist lokal oder über SSH erreichbar und benötigt `flock` und
`sha256sum`. Nur rsync arbeitet direkt mit einem Dateibestand. Classroom verwaltet den Release atomar.

Publish erzeugt unter `build/online/<klasse>/` (analog lernstand-`export.py`: Lock, Revisions-Hashes
gegen zwischenzeitliche Änderungen):

```
manifest.json                     # je Klasse: [{datum, stunde, titel, thema, material[], foerder[], uebungen[]}]
material/<einheit>/<datei>.pdf    # nur bereinigte Versionen
foerder/<einheit>/<angebot>.pdf   # Fördermaterial
index.html + zeitstrahl.js        # statischer Zeitstrahl (chronologisch, nach Klasse gruppiert)
```

`uebungen[]` verweist auf Übungssets aus `online-uebungen.yaml` (Plan Abschnitt 7 des Klasse-5-Plans)
mit `url` (App-Adresse mit `?set=<id>&stunde=<datum>`) und `pflicht: true/false`.

**Fälligkeit (due)** wird automatisch aus dem Kalender bestimmt: Ende der letzten Unterrichtsstunde
des Tages für die Lerngruppe (zum Publish-Zeitpunkt als `due` ins Manifest geschrieben —
entschieden 2026-12-04). **Pflicht/optional** kommt als neuer optionaler Block in `einheit.yaml`
(additiv, `units.py validate()` erweitert — unbekannte Schlüssel werden heute still ignoriert):

```yaml
online:
  pflicht: [malkreuz-2x2]     # Set-IDs, die als Pflicht gelten; Rest = optional (Zusatz für schnelle)
```

### 3.4 Fördermaterial je Stunde

Pro Stunde optional angehängt (aus `foerdermaterial/<fach>/<thema>/<angebot>/angebot.yaml`,
Schema 1 siehe `docs/foerdermaterial-und-empfehlungen.md`):

- **PDF:** bereinigte Fassung, Download über die Zeitstrahl-UI.
- **Interaktiv:** Link auf die passende Lernapp mit Code (`<app>.html?set=<id>#code=…` — Code im
  Fragment, siehe Abschnitt 4) oder eingebettetes H5P mit xAPI an den eigenen Server (Abschnitt 6).

---

## 4. Zugang: Schüler-Code und LTI 1.3

### 4.1 Code-Modell (minimale Daten)

- **Ein Code pro Schüler** (entschieden 2026-12-04): Die Lehrkraft erzeugt im Plugin pro Lerngruppe
  eine Liste einzelner Schüler-Codes (POST `/api/admin/codes`, Auth siehe 7.3). Der Server gibt die
  Klartext-Codes **einmalig** aus (Liste + druckbare QR-Seite);
  gespeichert wird nur `SHA-256(code + Pepper)` plus eine interne ID. Format: 8 Zeichen
  Crockford-Base32 (ohne I/L/O/U), gruppiert `XXXX-XXXX` (~40 Bit; mit Rate-Limiting und
  Sperre nach Fehlversuchen nicht brute-forcebar).
- Code → Kind-Zuordnung bleibt **lokal** (ausgedruckte Liste der Lehrkraft). Der Server kennt
  weder Namen noch E-Mails.
- Der Code läuft im **URL-Fragment** (`…/#code=XXXX-XXXX`) oder im **Request-Header**
  (`X-Code:`) — nie im Query-String, damit er nicht in Server-Logs landet. Die Einstiegsseite liest
das Fragment, legt den Code in `sessionStorage`, und entfernt es per `history.replaceState` aus der
Adresszeile (Muster: miniworlds `#lti=`).
- Apps auf derselben Domain lesen den Code aus `sessionStorage` (Schlüssel **`code`**, von der
  Einstiegsseite gesetzt; `report.js` Abschnitt 5, H5P-xAPI-Inject Abschnitt 6).

### 4.2 LTI 1.3 — der Server übergibt den Code

Port von `miniworlds-lti/app/` (validiert, datensparsam, ohne eigene Datenbank für den Launch):

```
Moodle ──Launch(JWT)──► /lti/login + /lti/launch ──302──► https://material.it-teaching.de/#code=XXXX-XXXX
```

- JWT-Prüfung wie `miniworlds-lti/app/verify.py` (JWKS der Plattform, `client_id`,
  `deployment_ids`); `state` verschlüsselt im `app/state.py`-Muster.
- Aus `iss + deployment_id + context_id + sub` wird das **Pseudonym**
  `HMAC-SHA256(SALT_<schuljahr>, …)` gebildet (`app/pseudonym.py`) — der Server speichert weder
  `sub` noch Name/E-Mail. Das Salz wechselt zum Schuljahr (31.07.) und „vergisst“ damit alle
  LTI-Bindungen (`LTI_SALT_2026`/`LTI_SALT_2027`-Mechanismus).
- Pseudonym → Code-Bindung: existiert eine Bindung, wird deren Code übergeben; sonst wird ein
  neuer Code erzeugt (nur Hash gespeichert) und gebunden.
- Deep Linking: optional kann der Launch ein bestimmtes Set/eine Stunde adressieren
  (`target_link_uri` mit `?set=…`); Default ist der Zeitstrahl.
- Moodle-Registrierung: eine Tool-Konfiguration (client_id, Login-/Launch-URL, JWKS-URL,
  Redirect-URI) — Doku für die IT-Administration der Schule.

---

## 5. Erfassung in den Apps: `core/report.js` (neu, upstream-fähig)

Die Apps protokollieren jeden Versuch bereits lokal — `engine.js` `_close()` erzeugt exakt den
Satz, den der Server braucht:

```js
{ t, app, mode, level, task, q, answer, ok, tries, hint, ms, err, obs, c, rep, gesture }
```

`report.js` (additiv; ohne Code verhält sich die App wie heute — `localStorage` only):

- aktiv, sobald ein Code im `sessionStorage` steht (von der Einstiegsseite gesetzt) oder manuell
  eingegeben wird; das bestätigt `LA.scorm`-Logik bleibt unberührt (SCORM/Moodle parallel möglich).
- schickt Sätze **gebündelt** an `POST /api/events` (`X-Code`-Header), Queue in `localStorage`,
  Retry mit Backoff, Mitnahme über Sitzungen, `navigator.sendBeacon` bei `pagehide`.
- Ereignistypen: `task` (LA.log-Satz + `set`/`stunde` aus den URL-Parametern, die die
  Zeitstrahl-Seite an die App-URL hängt), `round` (`engine.Round.summary()`: correct, total,
  withHelp, errors, durationMs, pct, stars, repeats), `session` (Start/Ende, App), `open` (Material/H5P geöffnet).
- **Sprachaufnahmen bleiben auf dem Gerät** — bestehende Entscheidung aus `recorder.js` (nie
  exportiert, nie übertragen) bleibt bestehen.

---

## 6. Server: API und Datenspeicherung

SQLite, eine Datei, append-only für Events:

```sql
codes(id INTEGER PK, hash TEXT UNIQUE, klasse TEXT, lerngruppe TEXT,
      lti_pseudonym TEXT UNIQUE NULL, created TEXT, expires TEXT)
events(id INTEGER PK, code_id INTEGER, ts INTEGER, type TEXT, set TEXT, stunde TEXT, data TEXT)
-- data = JSON des LA.log-Satzes bzw. der Runden-Zusammenfassung
CREATE INDEX idx_events_code ON events(code_id, type, ts);
```

Endpunkte:

| Route | Zweck |
|---|---|
| `POST /api/events` | Events entgegennehmen (Batch ≤ 200, Code via Header) |
| `GET /api/manifest/<klasse>` | Publish-Manifest (Zeitstrahl, Materialien, Sets, due, pflicht) |
| `PUT /api/publish` | Bestätigtes Paket der Materialwerkstatt mit erwartetem Manifest-Hash veröffentlichen (Auth: Publish-Key) |
| `POST /api/publish` | Bestehender ZIP-Upload für CLI und Automatisierung (Auth: Publish-Key) |
| `POST /api/admin/codes` · `GET /api/admin/codes` | Codes erzeugen (einmalige Klartext-Ausgabe) / Liste (nur Hashes+Status) |
| `/lti/login`, `/lti/launch`, `/.well-known/jwks.json` | LTI 1.3 (Port miniworlds-lti) |
| `POST /xapi/statements` | **xAPI-lite** für interaktive H5P-Inhalte (Auth: Code), Statements werden gespeichert, Actor-Hash → code_id |
| `/lehrkraft/*` | Dashboard (Abschnitt 7), Auth: Lehrkraft-Login |

Sicherheit: TLS, Backend nur auf `127.0.0.1`, `limit_req` auf Code-/LTI-Endpunkten, keine
Query-Strings mit Codes loggen (nginx-Log ohne `$args` für `/api`), Pepper aus
Docker-Secret (`_FILE`-Variante wie miniworlds-lti).

**LRS-Inject in H5P-Pakete (course_sync):** Beim statischen Export (`course-sync export-site
--xapi-endpoint /xapi/statements` oder Umgebungsvariable `H5P_XAPI_ENDPOINT`) injiziert
`course_sync/classes/xapi_inject.py` vor dem h5p-standalone-Bootstrap ein Skript
(Marker `data-xapi-lrs`, idempotent), das `window.H5PIntegration.lrs` setzt:
`endpoint` = der xAPI-lite-Endpunkt, `auth = "Basic " + btoa(code + ":xapi")` mit dem Code aus
`sessionStorage["code"]`. Ohne Code wird nichts gesetzt — die Seite bleibt lokal. Der Server
nimmt den Code als Basic-User entgegen (Abschnitt oben: „Code als X-Code oder Basic-User“).

---

## 7. Auswertung für die Lehrkraft (`/lehrkraft`)

Direkte Abbildung der gewünschten Auswertungen auf das Event-Schema:

| Frage | Auswertung |
|---|---|
| Wie viel Zeit investiert? | Summe `ms` je Aufgabe (aktive Zeit) + Sitzungs-Spannen (`session`-Events, Runden-`durationMs`) — pro Code, Set und Tag |
| Was war richtig / mit Hilfe richtig / falsch? | `ok && !hint` = ohne Hilfe richtig; `ok && hint > 0` = mit Hilfe richtig; `!ok` = falsch (Lösung gezeigt) — dieselbe Logik wie `log.js noHelp()` |
| Wo gab es danach Zusatzaufgaben? | `rep = 1` (Wiederholungsaufgaben, `engine.js`) — je Code: Anzahl + ob die Wiederholung dann ohne Hilfe gelang |
| Was wurde vor/nach Fälligkeit gelöst? | Event-`ts` gegen `online.due` der Stunde — je Code und Set, "in time / late" |
| Pflicht vs. optional | Sets mit `pflicht: true` im Manifest; Erledigt = `abschluss`-Runden (Baukasten-Logik) bzw. definierter Anteil ohne Hilfe; optional = Zusatz für schnelle Schüler, rein informativ |
| Welcher Code hat was bearbeitet? | Dashboard-Liste pro Lerngruppe: Code → Sets, Zeiten, Quoten, Fehlertypen (`err`-Codes mit Beispielen `q → answer`, wie `log.js errorStats`) |
| Klassenüberblick | je Set: Lösungsquote, häufigste Fehlertypen, Förderliste (Codes unter Schwelle), Verlauf (`trend` wie `log.js competenceStats`) |

Export: CSV (Semikolon, deutsches Format wie `log.js toCSV`) und JSON — zum Schuljahresende vor
 dem Löschen (Abschnitt 8).

Lehrkraft-Login: **eigene Zugangsdaten** (entschieden 2026-12-04) — Bcrypt-Hash aus Docker-Secret,
HttpOnly-SameSite-Session-Cookie.

---

## 8. Datenschutz

- **Keine Namen, keine E-Mails, keine Moodle-`sub`** im Server. Schüler = Code (gepepperter
  Hash) bzw. LTI-Pseudonym (HMAC mit Schuljahres-Salz; `miniworlds-lti/app/pseudonym.py`).
- Code→Kind-Zuordnung existiert nur lokal bei der Lehrkraft (Papier/ausgedruckte Liste).
- Events enthalten Aufgabentext (`q`) und Antwort (`answer`) — generierte Übungsdaten, pseudonym;
  keine freien Texteingaben der Kinder (heute keine im Log; H5P-Freitextfelder werden im xAPI-lite
  auf die Statement-Typen ohne Freitext beschränkt bzw. serverseitig verworfen).
- Sprachaufnahmen verlassen das Gerät nicht (`recorder.js`).
- Logs: nginx ohne `$args` auf `/api/*`; Codes nur in Header/Fragment.
- Löschfristen: Codes und Events werden zum Schuljahresende gelöscht (Ablaufdatum im `codes`-Feld,
  Salz-Rotation vergisst LTI-Bindungen); vorher Export für die Lehrkraft.
- AVV mit der Schule, Verzeichnis der Verarbeitung, Verschlüsselung at rest (Volume), Backups
  verschlüsselt (bestehendes Offsite-Muster). Entsprechendes Protokoll wie
  `server_migration/runbooks/datenschutz-aenderung-protokolle.txt`.

---

## 9. Betrieb

Wie bestehende Dienste auf dem Host (Runbooks in `server_migration/runbooks/`):
DNS (INWX) → 169.58.201.195, nginx-Site + `online-material-tls-bootstrap`-Timer (Certbot),
rootless Docker (`containers`-Konto), `compose.json` mit Image-ID, Uvicorn nur auf
`127.0.0.1:18005`, täglicher Backup-Timer + Offsite-Verify, Health-Check (Backup-Alter, HTTPS/API,
Zertifikatsrestlaufzeit, `sites.json`). Monitoring über die bestehende externe Überwachung.

---

## 10. Phasen und Aufwand (Schätzung)

| Phase | Inhalt | Aufwand |
|---|---|---|
| 0 | Server-Skelett: nginx statisch + Uvicorn + TLS + Backup + Health — **in Betrieb seit 2026-12-05**: `https://material.it-teaching.de/api/health` = `{"status":"ok"}`, Let's-Encrypt-Zertifikat aktiv, TLS-Bootstrap- und Backup-Timer laufen, `sites.json` enthält die Site, API-Log ohne Query-Strings; Publish-Key aus der Server-Installation ist in der Materialwerkstatt-`.env` (`OM_PUBLISH_URL`/`OM_PUBLISH_KEY`) verdrahtet. **Umgesetzt:** App-Skelett im Repo `online-material/` (`app/main.py` Health + DB-Schema, Tests grün), Deployment in `server_migration/stacks/online-material/`, Installer `server_migration/scripts/online_material_install.py`, Runbook `server_migration/runbooks/online-material-phase0.txt` | 2–3 Tage |
| 1 | Plugin `online` (src/material_ui/plugins/online/): Publish-Vorschau (vergangene+gehakte Stunden), Manifest Schema 1 mit `due` aus dem Kalender-Stundenende, nur bereinigte Materialien (`online: true` im QMD-Frontmatter + vorhandene PDF), Sets aus `online_uebungen.yaml` mit `pflicht`, Fördermaterial-IDs, Build nach `build/online/<klasse>/`. `online:`-Block in `einheit.yaml` validiert. **Stand: umgesetzt** — Upload bevorzugt als ZIP-POST auf `POST /api/publish` (OM_PUBLISH_URL+OM_PUBLISH_KEY; serverseitig Zip-Slip-Schutz + atomischer Tausch ins Webroot), rsync-Fallback; Einstiegsseite/Zeitstrahl liegen im Webroot. 13 Plugin-Tests + 40 Server-Tests + 9 Installer-Tests grün | 1–2 Wochen |
| 2 | Codes + LTI-Bridge + Einstiegsseite mit `#code` (Port miniworlds-lti) — **umgesetzt**: 2a Codes-API (Bearer PUBLISH_KEY, Klartext einmalig, Label `ABCD-****`), 2b LTI 1.3 (`/lti/login|launch|jwks`, Pseudonym-HMAC mit Schuljahres-Salz, find-or-create Bindung mit Fernet-verschlüsseltem Code, Redirect `/#code=…`, `/api/whoami`), Einstiegsseite `webroot/` (Zeitstrahl aus Manifest, Code nie in URL/Logs). Phase-0-Audit B1 (frame-ancestors fürs LTI-Iframe via OM_LTI_FRAME_ANCESTORS) und B2 (limit_req-Raten) im Installer mit behoben. 32 Server-Tests + 3 Node-Tests grün | 1 Woche |
| 3 | `core/report.js` in mathe-lernapps (Events an `/api/events` bei Code+https, sonst No-Op) **und** Empfang im `online-material`-Repo (`POST /api/events`: Hash-Verifikation, Dedup per Event-ID, 401 bei unbekannt/abgelaufen) — **umgesetzt**: 8 Node-Tests + 12 Server-Tests grün | 1 Woche |
| 4 | Lehrkraft-Dashboard mit den Auswertungen aus Abschnitt 7 + CSV/JSON-Export — **umgesetzt** (`/lehrkraft` im `online-material`-Repo: Bcrypt-Login, Übersicht je Code, Detail, CSV/JSON; Codes werden dort auch **erzeugt** (`/lehrkraft/codes`: Anzahl, Klasse, Lerngruppe, Ablauf; Klartext einmalig mit `no-store`, danach nur Kürzel; gemeinsame Validierung mit der Admin-API). **Nachgerüstet 2026-12-07:** Codes tragen einen Typ
(`einzeln`/`klasse`) — ein Klassencode gilt für die ganze Lerngruppe statt je Kind; der Bereich ist
neu aufgebaut (Sticky-Nav, KPI-Karten, Klassenfilter, Typ-Badges, druckbare Codeliste) und
`/lehrkraft/vorschau` zeigt je Klasse den Zeitstrahl im iframe (`/index.html?klasse=…&vorschau=1`),
also genau das, was die Klasse sieht. 65 Server-Tests + 4 Node-Tests grün) | 1–2 Wochen |
| 5 | H5P interaktiv über xAPI-lite + „welcher Code was“ im Dashboard — **umgesetzt**: `POST/GET /xapi/statements` + `/xapi/about` im `online-material`-Repo (Code als X-Code oder Basic-User; actor/Freitext werden nicht gespeichert; Dedup per Statement-ID), Dashboard-Code-Detail zeigt H5P-Aktivität. LRS-Endpunkt in H5P-Pakete beim Publish injizieren: **umgesetzt** in course_sync (`classes/xapi_inject.py`, `site_export` injiziert `H5PIntegration.lrs` in die statischen H5P-Player, gesteuert per `course-sync export-site --xapi-endpoint` bzw. `H5P_XAPI_ENDPOINT`; Code aus `sessionStorage`, ohne Code lokaler Betrieb). 46 Server-Tests + 5 Inject-Tests grün | 1–2 Wochen |
| 6 | Datenschutz (AVV, Schule), Betriebsdoku, Schuljahres-Rotation — **umgesetzt (code-seitig)**: Löschkonzept (`app/cleanup.py`: Ablauf → Codes samt Events/xAPI weg, beim Start + `POST /api/admin/cleanup`; Sperren löscht sofort), VVT/TOM/AVV-Doku in `online-material/docs/datenschutz.md`, Salz-Rotation im Runbook. 50 Server-Tests grün. Offen: AVV mit der Schule unterschreiben | laufend |

Früher Nutzen nach Phase 1–2: Zeitstrahl + bereinigte Arbeitsblätter + Fördermaterial online,
auch ohne App-Anbindung.

---

## 11. Entscheidungen und offene Fragen

### Entschieden (2026-12-04)

1. **Code pro Schüler** — individuelle Codes; Code→Kind-Zuordnung bleibt lokal bei der Lehrkraft.
   Seit 2026-12-07 alternativ ein **Klassencode** je Lerngruppe (ein Code für alle Kinder, z. B. für
   die Tafel); die Auswertung läuft dann gemeinsam auf diesen Code.
2. **Fälligkeit automatisch:** `due` = Ende der letzten Unterrichtsstunde des Tages (Kalender),
   wird zum Publish-Zeitpunkt ins Manifest geschrieben; kein manuelles `due` in `einheit.yaml`.
3. **Lehrkraft-Login:** eigene Zugangsdaten (Bcrypt aus Secret), kein Schulportal-SSO.
4. **Lizenzbereinigung (2026-12-04):** Lizenzfeld `lizenz` je Material im QMD-Frontmatter; alles
   nicht eigen/CC0/OFL (inkl. leerem Feld) braucht eine bereinigte Datei (`online_datei`), sonst
   Publish-Sperre im Plugin `online` — umgesetzt in Abschnitt 3.2.

### Offen (nicht blockierend für Phase 0–1)

1. **LTI-Plattform:** Schul-Moodle — welche `iss`/`client_id`/`deployment_id`? Soll der Launch direkt
   eine Stunde/ein Set öffnen (Deep Linking) oder immer den Zeitstrahl?
2. **„Erledigt“ bei Pflicht-Sets:** die `abschluss`-Runden des Baukastens, oder ein Anteil ohne
   Hilfe?
3. **Speicherdauer:** Events bis Schuljahresende, dann löschen — oder länger für den Verlauf?
5. **Fördermaterial interaktiv:** H5P mit xAPI an den eigenen Server, oder reicht der Lernapp-Link
   mit Code?
