# Plugin `schueler`: Schülerdaten, schnelle Erfassung, Kompetenzlücken und Förderung

Plan vom 2026-12-06. **Stand (2026-12-09): umgesetzt im privaten Repo `material-ui-schuelerdaten`** (M1–M7 sowie
Verlauf, Verwaltung, Sicherungen, Schuljahreswechsel; Audit-Befunde behoben, siehe dort `docs/audit-2026-12-06.md` und
`docs/loeschkonzept.md`). **M4 umgesetzt (2026-12-09):** eigener Sync-Listener (`sync.py`, default localhost:8791,
TLS-Pflicht außerhalb localhost) + Companion-PWA (`schuelerdaten/companion/`), Pairing per Einmaltoken mit QR,
minimale Datenhaltung auf dem Handy (persistent nur UUID+Kürzel, Namen flüchtig mit no-store), idempotente
Ereignisse, Undo je Gerät, Widerruf mit lokalem Wipe. Details siehe README des privaten Repos. Abweichungen vom Plan: Schutz der Daten
über eine an das Entsperren gebundene Sitzung statt Host-Token; Capability `personal-data` ist im Host eingeführt (`network-inbound`
folgt mit der App); Portal-Import ist streng abgesichert und sperrt bei Layoutwechsel.

## 1. Ziele

1. Verschlüsselte SQLite (`schuelerdaten-26-27`) hält alle Schülerdaten eines Schuljahres.
2. Mündliche Noten, vergessene Hausaufgaben und weitere Beobachtungen werden in Sekunden
   erfasst, auch mehrere Dinge und mehrere Schüler auf einmal.
3. Eine Companion-App am Handy beschleunigt die Erfassung (auch offline).
4. Lerngruppen und Schülerlisten lassen sich mit dem Schulportal Hessen (SPH) abgleichen.
5. Klassenarbeiten werden angelegt, Ergebnisse je Aufgabe erfasst.
6. Endziel: Kompetenzlücken aus fehlerhaft bearbeiteten Aufgaben ableiten, daraus Förderpläne
   und Fördermaterial erzeugen.

## 2. Befunde aus dem Bestand

| Befund | Folge für den Plan |
| --- | --- |
| Plugin-System ist ausgereift (`plugin.json`, `register(ctx)`, `ctx.register_service`, Jobs, `PluginStorage`, Views, Marketplace). | Neues Plugin `schueler` nach dem Muster von `lernstand`/`kalender`. Kein Kernumbau nötig. |
| `http.py` erlaubt nur `127.0.0.1`/`localhost` (`TRUSTED_HOSTS`) und prüft CSRF-Token. | Das Handy kann **nicht** an die Material-UI. Es braucht einen eigenen, schmalen Listener (siehe 5). |
| `KNOWN_CAPABILITIES` kennt nur `network-outbound`, `repo-read`, `state-write`. | Neue Capabilities `personal-data` und `network-inbound` einführen, damit Installation und Marketplace die Brisanz sichtbar machen. |
| `.gitignore` und `inv oss-pruefen` schützen personenbezogene Daten im Werkzeug-Repo. | `*.sqlite*`, `*.db`, Exporte ergänzen; Plugin-Code darf ins Repo, Daten nie. |
| `PluginStorage.shared_path()` liegt unter `daten/plugins/<id>/` und wird zwischen Rechnern synchronisiert. | Für Schülerdaten **nicht** verwenden (siehe 3.2). |
| `sph_login` liefert nur eine angemeldete HTTP-Sitzung, keine Fachlogik für Lerngruppen/Noten. | SPH-Adapter ist ein eigenes Teilprojekt mit Erkundungsphase. |
| `plugins/wissen` + `wissen/kompetenzraster/<fach>/` kennen Kompetenz-IDs, `einheit.yaml` und QMD-Frontmatter verknüpfen sie mit Material. | Kompetenzmodell **referenziert** diese IDs, baut kein zweites Raster. |
| `exam.lua` + `docs/klausur-syntax.md`: Klausuren entstehen aus `## Aufgabe n: … [10 P]`. | Aufgabenstruktur (Nr., Punkte) aus der Klausur-QMD importieren statt doppelt eintippen. |
| `foerder_online.py`, `lernstand_tasks.py`: Fördermaterial-Pipeline existiert. | Förderplan-Ausgabe hängt dort an, statt neu zu entstehen. |
| `chat`-Plugin (KI, MCP-Subprozess). | Schülerdaten dürfen dort **nie** ankommen (siehe 8). |

## 3. Datenhaltung

### 3.1 Verschlüsselung

- **SQLCipher** (`sqlcipher3-binary` o. ä.) als optionales Extra `schueler`; nicht installiert, daher
  vor der Zusage ein Spike: läuft das Paket auf Linux/macOS/Windows der Zielrechner?
  Fallback: SQLite + Feldverschlüsselung ist schlechter (Suche, Indizes); lieber SQLCipher
  oder Dateiverschlüsselung (age/`cryptography`) mit Entschlüsselung in ein `tmpfs`.
- Schlüssel: Passphrase → KDF; Ablage im OS-Schlüsselbund (`keyring`) **oder** Eingabe beim
  Start. Nie in `plugin.json`, `.material-ui/`, Jobs-Log oder Repo. Auto-Sperre nach Leerlauf.
- Verlust des Schlüssels = Datenverlust: Wiederherstellungsschlüssel einmalig ausdrucken lassen.

### 3.2 Ablageort

- Datei **außerhalb** des Repos und außerhalb von `daten/`: z. B.
  `${XDG_DATA_HOME}/material-ui/schueler/schuelerdaten-26-27.sqlite` (0600).
- Zwischen Rechnern nicht per Git/Datei-Sync (Konfliktgefahr bei gleichzeitigen Schreibzugriffen,
  Klartext-Leck im Repo). Stattdessen: ein „führender“ Rechner, Backups als verschlüsselte
  Exportdatei mit Zeitstempel.
- Ein Schuljahr = eine Datei. Beim Wechsel wird `schuelerdaten-27-28` neu angelegt und
  Lerngruppen/Schüler werden bewusst übernommen; Noten und Beobachtungen bleiben im Archiv.
  Aufbewahrungsfristen (Löschkonzept) pro Datenart einplanen.

### 3.3 Modell (Ereignisprotokoll statt veränderlicher Zähler)

```text
schuljahr, lerngruppe(fach, klasse, kuerzel), schueler(id, vorname, name, kuerzel, sph_id?),
mitgliedschaft(schueler, lerngruppe, von, bis)

ereignis            -- append-only, die Wahrheit
  id (UUIDv7, vom Gerät vergeben), geraet_id, erfasst_am, schueler, lerngruppe,
  art  (muendlich_note | hausaufgabe_fehlt | mitarbeit | fehlt | stoerung | notiz | …),
  wert, notiz, ersetzt_id?   -- Korrektur = neues Ereignis, kein UPDATE

leistungsnachweis(lerngruppe, titel, datum, art, notenschluessel, quelle_qmd?)
aufgabe(nachweis, nr, bezeichnung, max_punkte)
aufgabe_kompetenz(aufgabe, kompetenz_id, gewicht)       -- n:m auf Kompetenzraster-IDs
ergebnis(nachweis, schueler, aufgabe, punkte, fehlertyp?)
kompetenzbefund(schueler, kompetenz_id, stand, evidenz, bestaetigt_von_lehrkraft, stand_vom)
foerderplan(schueler|gruppe, kompetenz_id, massnahmen, material, status, ziel_datum)
```

Begründung: Das Handy kann Ereignisse offline sammeln und idempotent nachsenden (UUID ist der
Schlüssel, doppeltes Senden ist harmlos). Undo, Audit („wer hat wann was erfasst“) und
Notenberechnung als Sicht auf die Ereignisse fallen gratis an. Notenlogik (Gewichtung mündlich
zu schriftlich) ist **konfigurierbar** je Lerngruppe und nur Vorschlag, die Zeugnisnote bleibt
Entscheidung der Lehrkraft.

## 4. Schnelle Erfassung (Desktop)

- Ansicht „Schüler“ in der Rail (`ctx.views.register`), Sitzplan-/Namensraster der Lerngruppe.
- **Mehrfachauswahl × Aktionen**: n Schüler antippen, dann ein Chip (`HA fehlt`, `2+`, `Mitarbeit +`)
  → ein Ereignis je Schüler. Umgekehrt: ein Schüler, mehrere Chips nacheinander, ohne
  Dialog.
- Tastatursyntax für Geübte, z. B. `ali 2+ ha; ben ha; cem 3-`; Namen per Kürzel/Präfix, eindeutige
  Treffer sofort, mehrdeutige per Rückfrage. Vorschau vor dem Speichern, Undo 10 s.
- Standard-Zeitpunkt ist „jetzt“ und die aktuelle Lerngruppe aus dem Stundenplan
  (`@calendar`/Stundenplan-Plugin), damit kein Fach/Klasse gewählt werden muss.
- Klassenarbeiten: Anlegen aus Klausur-QMD (Aufgaben + Punkte übernehmen) oder manuell;
  Ergebnisraster Schüler × Aufgabe, nur Tastatur (Tab/Pfeile), Notenschlüssel live; optional
  pro Fehler ein Fehlertyp-Kürzel.

## 5. Companion-App

**Grundproblem:** Die Material-UI lauscht nur lokal, und eine Service-Worker-PWA braucht
HTTPS (Secure Context); im Schul-WLAN gilt häufig Client-Isolation. „Handy öffnet Webseite des
Laptops“ funktioniert so nicht verlässlich.

Optionen:

| Variante | Vorteil | Nachteil |
| --- | --- | --- |
| A. PWA, Desktop-Listener im LAN/Tailscale mit TLS | kein App-Store, ein Codestand | Zertifikat/Tailscale-Einrichtung, Desktop muss erreichbar sein |
| B. Native/Kapsel-App (z. B. Flutter oder Capacitor) | zuverlässig offline, Biometrie, sicherer Speicher | Build/Signierung, mehr Aufwand |
| C. A oder B + E2E-verschlüsselter Relay (z. B. auf dem vorhandenen Server) | Handy braucht den Laptop nicht live; Relay sieht nur Chiffretext | zusätzlicher Dienst, Schlüsselmanagement |

**Empfehlung (Android bestätigt):** Mit **A (PWA, Tailscale-HTTPS)** starten, weil der Sync-Vertrag (idempotente
Ereignisse) für B/C identisch bleibt. C später, wenn „Laptop nicht im Netz“ im Alltag stört.

Gemeinsame Regeln:

- **Eigener Listener** `schueler-sync`, nicht die Material-UI öffnen. Nur diese Endpunkte:
  `GET /roster` (UUID + Kürzel), `GET /names` (flüchtige Vollnamen) und `POST /events` (idempotent).
- Pairing per QR-Code (Einmaltoken → Gerätetoken, pro Gerät widerrufbar). Kein Schreibzugriff
  auf Stammdaten, keine Notenberechnung auf dem Handy.
- Datensparsamkeit auf dem Gerät: nur Lerngruppen, die man dort braucht; Anzeigename
  wahlweise als Kürzel/Vorname; Offline-Speicher verschlüsselt, Gerätesperre Pflicht, Wipe bei
  Widerruf.
- Eingabe: ≤ 2 Taps je Ereignis, großes Namensraster, Mehrfachauswahl, Chips wie am Desktop,
  Undo, sichtbarer Sync-Status („3 offen“).
- Konflikte sind selten (append-only); Korrekturen laufen über `ersetzt_id`.

## 6. Schulportal-Sync

Unsicherheit ehrlich benannt: SPH hat keine dokumentierte öffentliche API; alles läuft über die
Weboberfläche (fragil, kann sich ändern, Nutzungsbedingungen prüfen).

1. **Spike** (1–2 Tage): Welche Seiten/Endpunkte liefern Lerngruppen, Schülerlisten,
   Notenübersicht? Ergebnis: dokumentierte Adapter-Schnittstelle plus Beispielantworten (anonymisiert).
2. **Import zuerst, nur lesend:** Lerngruppen + Schüler mit `sph_id`; Änderungen als Diff
   („neu / abgemeldet / umbenannt“) zur Bestätigung, nie stilles Überschreiben.
3. **Export später, nur nach Review:** Notenvorschlag als Diff, Lehrkraft bestätigt. Kein
   automatischer Schreibzugriff in Zeugnisnoten.
4. Fallback unabhängig von SPH: CSV-/Excel-Import der Klassenliste. Das Plugin muss ohne SPH
   vollständig nutzbar sein.
5. Zugangsdaten über die vorhandene Kurse/`sph_login`-Mechanik, rechnerlokal (0600), nie in der DB.

## 7. Kompetenzlücken und Förderung

Ablauf: Fehler in Aufgaben → Evidenz je Kompetenz → Befund → Förderplan → Material.

- **Evidenz** je Schüler × Kompetenz: Liste aus (Aufgabe, Punktequote, Datum, Fehlertyp). Quelle sind
  Klassenarbeiten, später Tests/Diagnosen (`selbstdiagnose`-Vorlage) und mündliche Beobachtungen.
- **Aggregation transparent und einfach:** gewichtete Quote mit Zeitabklang, **Mindestanzahl
  Evidenzen** (z. B. ≥ 2 Aufgaben), Ampel (grün/gelb/rot) statt Scheingenauigkeit. Die Formel steht
  sichtbar im UI; die Lehrkraft kann einen Befund bestätigen, überschreiben oder verwerfen.
- **Aufgabe → Kompetenz-Zuordnung** ist der Engpass: in Klausur-QMD per Frontmatter/Kurzform
  (`kompetenzen: [id, …]` je Aufgabe, analog zu bestehenden Verknüpfungen) pflegen, nicht
  nachträglich per Hand. Fehlt sie, zeigt das Plugin „Aufgabe ohne Kompetenz“ als Mangel.
- **Fehlertypen** (Rechenfehler, Vorzeichen, Verständnis, Flüchtigkeit …) pro Aufgabe wählbar;
  unterscheidet „Lücke“ von „Flüchtigkeit“ und ist das, was Förderung wirklich steuert.
- **Förderplan:** Lerngruppen-Sicht „wer hat Lücke X“ → Fördergruppen. Vorschläge für Material
  aus dem vorhandenen Index (Einheiten mit `kompetenzen:`-Verknüpfung, `foerder_online`).
  Generierung neuer Aufgaben via KI nur **ohne Personenbezug** (nur Kompetenz, Niveau, Fehlertyp).
- Ausgabe: PDF je Fördergruppe/Schüler über die bestehende Quarto-Pipeline, Vorlage analog
  `selbstdiagnose`-Template.

## 8. Datenschutz und Sicherheit (Querschnitt)

- Vor dem Einsatz klären: Ist private Verarbeitung von Schülerdaten am Laptop/Handy durch Schule
  und Datenschutzbeauftragte(n) gedeckt (Dienstanweisung, ggf. Verfahrensverzeichnis)? Das ist keine
  Technikfrage, aber Voraussetzung. Ich gebe hier keine Rechtsberatung; bitte mit dem schulischen DSB abklären.
- `personal-data`-Capability, Hinweis beim Aktivieren, Plugin standardmäßig **aus**.
- Keine Namen in Logs, Jobs (`jobs.json`), Fehlermeldungen, Suchindex, `.material-ui/`-Caches.
- `chat`-Plugin/MCP: Schülerdienst wird nicht über `ctx.service` für `chat` freigegeben; Tool-Allowlist
  prüfen. KI nur mit Pseudonymen (`S-014`) und Kompetenzdaten.
- Tests ausschließlich mit synthetischen Daten; `oss-pruefen`-Hook um `*.sqlite*`, `*.db`, Exporte erweitern.
- Backups verschlüsselt, getrennt vom Repo; Löschfunktion je Schüler/Schuljahr (inkl. Handy-Wipe).
- Listener: nur an eine Schnittstelle binden, Rate-Limit, Gerätetoken hashen, TLS Pflicht.

## 9. Architektur im Repo

Eigenes privates Repo `material-ui-schueler` (wie `material-ui-stundenplan`: `pip install -e .`,
Plugin-Ordner per Symlink nach `${XDG_DATA_HOME}/material-ui/plugins/schueler`). Die
Material-Datenbank erhält nur die Kernänderungen: Capabilities `personal-data` und
`network-inbound`, `.gitignore`/OSS-Hook-Muster. Kein Schülercode und keine Daten im Werkzeug-Repo.

```text
material-ui-schueler/
  schueler/              (Plugin-Paket)
  plugin.json            capabilities: state-write, personal-data, network-inbound
  __init__.py            register(ctx): Blueprint /api/plugins/schueler/…, View, Service @schueler
  db.py                  Öffnen/Schlüssel/Migrationen (schema_version), Sperre
  models.py, events.py   Ereignisse, Validierung, Idempotenz
  grades.py              Notenschlüssel, Mündlich-Aggregation (rein, gut testbar)
  exams.py               Klassenarbeiten, QMD-Import
  competence.py          Evidenz → Befund (rein, gut testbar)
  sph_adapter.py         Schnittstelle + Implementierung nach Spike
  sync_server.py         schmaler Listener für die Companion-App
  assets/                plugin.js, CSS (Vanilla-ES wie die anderen Plugins)
companion/               PWA (Android-Chrome; später ggf. Capacitor-Hülle)
tests/test_schueler_*.py
```

Frontend nach Konvention der Plugins (`ctx.views.register`, `hostApis`). Eigene Tasks `inv schueler.*`
(Backup, Schlüsselwechsel, Schuljahreswechsel).

## 10. Meilensteine

| # | Inhalt | Fertig, wenn |
| --- | --- | --- |
| M0 | Spikes: SQLCipher-Installierbarkeit, SPH-Endpunkte, Tailscale-HTTPS vom Handy | Kurzbericht je Spike, Entscheidung A/B/C |
| M1 | DB-Kern: Verschlüsselung, Migrationen, Ereignismodell, Backup, `.gitignore`/Hook | Tests mit synthetischen Daten, falscher Schlüssel schlägt sauber fehl |
| M2 | Desktop-Erfassung: Raster, Mehrfachauswahl, Tastatursyntax, Undo, mündliche Note aggregiert | Klasse mit 28 Schülern: HA-Fehlen für 5 Schüler in < 10 s |
| M3 | Klassenarbeiten: Aufgaben, Punkte, Notenschlüssel, QMD-Import, Ergebnisraster | Arbeit von Klausur-QMD angelegt, Noten live berechnet |
| M4 | Companion v1: Pairing, Offline-Outbox, Roster, Ereignisse | Flugmodus-Erfassung wird nach Verbindung ohne Duplikate übernommen |
| M5 | SPH-Import (lesend, mit Diff) | Lerngruppe importiert, Änderungen nur nach Bestätigung |
| M6 | Kompetenzen: Aufgabe↔Kompetenz, Fehlertypen, Evidenz, Ampel-Befund | Klassenspiegel „Lücke je Kompetenz“ für eine echte (anonymisierte) Arbeit |
| M7 | Förderpläne: Fördergruppen, Materialvorschlag, PDF-Ausgabe | Plan für eine Gruppe als PDF aus bestehender Pipeline |
| M8 | SPH-Export (Review-Diff), Relay (Variante C) – nur bei Bedarf | – |

Reihenfolge ist bewusst so, dass M1–M4 allein schon im Alltag nutzbar sind. Das Kompetenzziel
(M6/M7) hängt an sauber gepflegten Aufgabe-Kompetenz-Zuordnungen, daher M3 so bauen, dass das Feld
von Anfang an existiert (leer erlaubt).

## 11. Was am Vorhaben noch verbessert werden sollte

1. **Datenschutz/Rechtsgrundlage zuerst klären**, nicht nachträglich. Sie bestimmt, ob das Handy
   Daten überhaupt speichern darf (sonst nur Pseudonyme/Kürzel).
2. **Handy ↔ Laptop-Weg war im Wunsch offen** und ist der größte Architekturpunkt (kein HTTPS im
   LAN, Client-Isolation, Material-UI nur lokal). Entscheidung A/B/C früh treffen.
3. **Kein Datei-Sync der SQLite** zwischen Rechnern; sonst Konflikte und Klartext-Risiko. Ein
   führender Rechner plus Handy-Ereignisse, mehr nicht.
4. **Ereignisprotokoll statt „Note speichern“**: macht Offline, Undo, Audit und Korrektur sauber.
5. **Mehrfacherfassung als Kernfunktion modellieren** (n×m), nicht als Zusatz am Einzel-Dialog.
6. **SPH-Sync als Risiko behandeln**: erst lesen, nur mit Diff, Fallback CSV; kein stiller
   Schreibzugriff in Noten.
7. **Kompetenzlücken nicht wegrechnen:** wenige Evidenzen liefern keinen Befund; Ampel + Mindestzahl,
   Fehlertyp erfassen, Lehrkraft bestätigt. Sonst entstehen scheinexakte, falsche Förderpläne.
8. **Zuordnung Aufgabe→Kompetenz am Entstehungsort** (Klausur-QMD) pflegen; sonst bleibt sie leer und
   das Endziel scheitert an Dateneingabe, nicht an Technik.
9. **Kompetenz-IDs aus `wissen/kompetenzraster` wiederverwenden**, kein zweites Raster, und
   Versionierung der IDs beachten (Umbenennungen dürfen alte Befunde nicht verwaisen).
10. **KI/Chat strikt trennen** von Personendaten; nur pseudonymisiert und nur Kompetenzdaten.
11. **Zeugnisnote bleibt Lehrerentscheidung**: Plugin liefert Vorschlag und Rechenweg, keine Automatik.
12. Aufbewahrung/Löschung (Schuljahreswechsel, Abgänger), Schlüsselverlust, Backup-Test als
    eigene Aufgaben nicht vergessen.

## 12. Entscheidungen (2026-12-06)

| Thema | Entscheidung | Folge |
| --- | --- | --- |
| Handy | erfasst **nur**; keine Auswertung, keine Stammdaten, keine Noten-Sicht | Sync-Vertrag: `GET /roster` (UUID+Kürzel), `GET /names` (flüchtig), `POST /events` |
| Namen am Handy | Kürzel persistent; Vollnamen nur live vom Host, nur im RAM | siehe 5.1, Endpunkt `GET /names` |
| Fächer | Mathematik, Informatik | Notenmodell je Lerngruppe, zwei Vorlagen; Kompetenzraster beider Fächer anbinden |
| Mündliche Noten | tragen eine **Notiz** | `ereignis.notiz` ist Pflichtfeld-fähig, schnelle Eingabe (Textbausteine, Diktat) |
| Handy-OS | Android | Tailscale läuft dort; PWA mit HTTPS möglich; native Hülle später optional |
| Ablage | eigenes, zunächst privates Repo | siehe 9 |

### 5.1 Kürzel auf dem Handy, Vollnamen nur live vom Host (entschieden)

- **Persistent auf dem Handy:** nur Roster aus `schueler_id` (UUID) + **Kürzel** je Lerngruppe. Ereignisse
  tragen nur die UUID. Ein Gerätediebstahl legt keine Klarnamen offen.
- **Kürzel** vergibt der Desktop, eindeutig je Lerngruppe und stabil über das Schuljahr (z. B. `AM`, bei
  Kollision `AM2`/`ANM`). Pflegbar am Desktop, per Regel (Initialen) mit manueller Korrektur.
- **Vollnamen-Übersetzung nur bei Verbindung:** Ein Schalter „Namen zeigen“ ruft
  `GET /names?lerngruppe=…` (Token, TLS) ab. Die Antwort liegt **nur im Arbeitsspeicher** (kein
  IndexedDB, keine Cache-API, `Cache-Control: no-store`). Sie verschwindet bei Tab-Wechsel in den Hintergrund
  nach Zeitlimit (z. B. 60 s), bei Schließen der App und bei Verbindungsverlust. Ohne Verbindung
  bleiben Kürzel sichtbar, Erfassen geht uneingeschränkt weiter.
- Zusätzlich: Tipp auf ein Kürzel zeigt den Vollnamen kurz (Peek), um Verwechslungen vor dem Speichern
  zu vermeiden.
- Sicherheit: `FLAG_SECURE` (keine Screenshots/Recents-Vorschau mit Namen), `allowBackup=false`,
  Gerätesperre Pflicht. Namensabruf wird am Host mitprotokolliert (Zeit, Gerät, Lerngruppe, nicht die Namen).
- Offline-Fähigkeit bleibt vollständig: Kürzel-Roster ist persistent, Ereignis-Outbox sendet idempotent nach.
- Offener Punkt: Kürzel sind pseudonym, aber für dich re-identifizierbar. Das ist gewollt, ändert
  aber nichts daran, dass die Schule die Verarbeitung freigeben muss (Abschnitt 8).

### Notizen zu mündlichen Noten

- Ereignis `muendlich_note`: `wert` (z. B. `2+`) + `notiz` (Freitext). Am Handy: Note per Chip, Notiz
  per Tastatur/Diktat, beides in einem Schritt; Textbausteine je Fach („Lösungsweg erklärt“,
  „Programmcode präsentiert“).
- Desktop: Notizen im Schülerverlauf, durchsuchbar, im Notenvorschlag als Begründung angezeigt.
- Notizen sind personenbezogen: gleiche Schutzregeln wie Noten, nie in KI-Eingaben.

## 13. Nächste Schritte

1. Neues privates Repo `material-ui-schueler` anlegen (Layout wie `material-ui-stundenplan`).
2. M0-Spikes: SQLCipher auf Linux, Tailscale-HTTPS-Zugriff von Android-Chrome auf einen
   Test-Listener, SPH-Endpunkte.
3. M1 (DB-Kern) test-getrieben mit synthetischen Daten.
