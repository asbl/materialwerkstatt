# Plan: Online-Übungen für Klasse 5 mit einem Fork des Kursbaukastens

Stand: 2026-12-03. Grundlage: `https://bingenberger.github.io/mathe_lernapps/baukasten.html`
(MATHE-LERNAPPS, Fassung 1.0, CC0-1.0) und die Klasse-5-Materialien im Inhaltsordner
`unterricht/mathematik/klasse-05/`. Der Plan beschreibt, wie aus den vorhandenen Arbeitsblättern
passende Online-Übungen werden, ohne die Materialien doppelt zu pflegen.
Geprüft am Quelltext und an den Einheiten; die Befunde aus dem Audit vom selben Tag sind in
Abschnitt 13 gesammelt.

## 1. Was der Kursbaukasten ist (geprüft am Quelltext)

Der Baukasten ist kein Autorensystem für neue Aufgaben, sondern ein **Verpacker** vorhandener
Übungs-Apps mit einer festen Vorgabe:

- **App** = eigenständige HTML-Datei (z. B. `a5_zahlenstrahl.html`) mit eingebettetem Kern
  (`core/*.js`), gebaut von `build.py` aus `apps/<app>/` (`manifest.json`, `app.js`, `app.css`,
  `texts.json`, `tasks.test.js`, `handbuch.md`). Zielgröße 400 KB, harte Grenze 800 KB pro Datei.
- **Manifest** = die einzige Beschreibungsquelle: `id`, `title`, `klassen`, `leitidee`,
  `components`, `modes` (je Modus eigene `levels` und `profiles`), `levels`, `settings`,
  `settingsInfo`, `requiredSettings`, `competences` (mit Heftverweisen), `related`.
- **Baukasten-Seite** = `dist/baukasten.html`, erzeugt von `build.py --all|--index`; die Daten
  im Skript (`BK_DATA.apps`) werden vollständig aus den Manifesten gebildet, die Seite selbst
  bringt nur Oberfläche (`core/baukasten/ui.js`) und Logik (`core/baukasten/lib.js`) mit.
  Suche geht über Kürzel, Titel, Untertitel, Heftverweise und Übungstitel; eine **Klasse als
  Filter gibt es nicht** (kleine, sinnvolle Erweiterung für einen Klasse-5-Fork).
- **Vorgabe** = `{ v:1, app, modi[], stufe, stufeFest, profil, runde, nichtleser, app_settings,
  abschluss, titel }`. Geprüft und angewandt wird sie in `core/preset.js`: unbekannte Felder
  fallen weg, `modi` schaltet die übrigen Übungen ab, eine einzelne Übung startet gesperrt,
  festgelegte Einstellungen erscheinen im Lehrkraftbereich als gesperrt.
- **Drei Ausgaben aus derselben Vorgabe:** SCORM-1.2-ZIP (`imsmanifest.xml` + `index.html` mit
  `LA_DATA.build.scorm = true`), einzelne HTML-Datei (Vorgabe als `LA_PRESET` eingebettet),
  Link (`app.html?vorgabe=<base64url-JSON>`, für LearningView oder ohne LMS).
- **Fortschritt:** im SCORM-Paket über `cmi.interactions`, `suspend_data` und
  `lesson_status` (`core/scorm.js`), sonst `localStorage`. Eine Vorgabe speichert in einem
  eigenen Bereich (`<app>~<hash>`), die normale App auf dem Gerät bleibt unberührt.
- **Kein Server, keine Konten:** der Baukasten baut das ZIP im Browser, es wird nichts
  hochgeladen. Lokal (`file://`) verweigert er die Arbeit.
- **Lernwege** sind datengetrieben (`core/profiles.js`): `F` = Kleine Schritte,
  `S` = Standard, `Fuchs` = Forscher; ein Modus kann sie einschränken oder über `unlock` öffnen.
- **Heftbezüge** liegen in `core/hefte.json` (Themen-IDs → Heftnummer/Titel). Ein Manifest, das
  ein unbekanntes Thema nennt, bricht den Build ab – der Bezug ist also erzwungen konsistent.
- **Prüfpfad je App:** `./test.sh <app>` = Build mit SCORM, `tests/core.test.js`,
  `apps/<app>/tasks.test.js`, `tests/check_dist.py`, `tests/e2e_<app>.js` (Playwright).
  Für den Baukasten selbst: `tests/baukasten.test.js`, `tests/preset.test.js`,
  `tests/e2e_baukasten.js` (ZIP entpacken, `imsmanifest.xml` prüfen, Vorgabe gegen
  nachgebaute `window.API` testen).

**Folge für den Plan:** Ein Fork braucht für Klasse 5 fast keine Änderung an der
Baukasten-Logik. Erweiterung heißt: Manifeste anpassen, fehlende Apps ergänzen, Heftbezüge auf
die eigenen Einheiten umstellen – und die Vorgaben als Daten pflegen statt sie zu klicken.

## 2. Zielbild: was „Online-Übung zu einer Einheit“ konkret ist

Ein **Übungsset** = eine App + eine Vorgabe + ein Titel + ein Verweis auf Material, Kompetenz und
Stufe. Es gibt drei Ausgabeformen, die dasselbe Übungsset abbilden:

| Form | Wofür | Fortschritt |
| --- | --- | --- |
| `moodle-<set>.zip` (SCORM) | Üben zu Hause und in der Schule, Abschluss zählt | in Moodle, geräteübergreifend |
| `<set>_vorgabe.html` | Offline, Tablet-Koffer, Vertretung | nur auf dem Gerät |
| `<set>.link` (`?vorgabe=`) | LearningView, Schulhomepage, QR auf dem Arbeitsblatt | nur auf dem Gerät |

Verankert werden die Sets an drei Stellen:

1. **Arbeitsblatt (PDF):** QR/Shortlink zur passenden Übung als Zusatzangebot, nicht als
   Pflichtweg – gedruckt bleibt das führende Medium.
2. **Moodle-Kurs Mathematik 5:** je Einheit ein Abschnitt mit Wiederholung (Klasse-4-Stufen),
   Übung (aktuelle Stufe) und Sicherung (Forscher-/Sternchenaufgabe).
3. **Lernstand:** jede Vorgabe nennt Kompetenz und Stufe, vermittelt über eine Zuordnungstabelle
   zu `einheit.yaml` (Abschnitt 4); damit liegen Diagnose, Förderblatt und Online-Übung auf
   derselben Achse.
4. **Förder-Voreinstellungen je Set:** Lernweg `F` (Kleine Schritte) als Vorgabe,
   `stufeFest: true` (kein Auf- und Absteigen ohne Lehrkraft), kleine Runden (`runde: 5–10`),
   `nichtleser: true` wo die Übung ohne Lesen bedienbar ist, `abschluss` niedrig (1–2 Runden).
   Bewertung dient der Rückmeldung, nicht der Note.

## 3. Fork-Setup

- **Lizenz:** Upstream steht unter CC0-1.0, ein Fork ist ohne Auflagen möglich. Im README des
  Forks bleibt ein Dank plus Link auf das Original – nicht Pflicht, aber die einzige Spur, wenn
  Kinder/Lehrkräfte später fragen, woher eine App kommt.
- **Remotes:** `origin` = eigener Fork, `upstream` = Bingenberger/mathe_lernapps, `main` bleibt
  ein fast unveränderter Nachbau des Upstreams. Eigene Arbeit auf `klasse-5` (Apps + Manifeste),
  damit `git rebase upstream/main` sauber bleibt.
- **Eigene Apps** liegen in `apps/k5_<thema>/` (Präfix verhindert Kollision mit neuen
  Upstream-Apps), eigene Bereichs-/Regalzuordnung über `manifest.regal`.
- **Adresse:** `WEB` in `build.py` auf die eigene Pages-Adresse umstellen, sonst zeigen
  Direktlinks und QR-Codes weiter auf die Upstream-Seite. Zusätzlich steht die alte Adresse fest
  in der Prüfliste von `tests/check_dist.py` (`ALLOWED`) – ohne Anpassung schlägt der
  Auslieferungstest fehl.
- **Veröffentlichung:** `.github/workflows/pages.yml` **baut nichts und testet nichts**, es lädt
  den eingecheckten Ordner `dist/` hoch (Vorschaubilder brauchen Playwright auf dem eigenen
  Rechner). Der Fork erbt damit „lokal bauen, `dist/` committen“; ein eigenes CI mit Build und
  Tests ist eine zusätzliche Entscheidung, kein Erbe.
- **Werkzeuge für die Tests:** Node und Playwright sind Entwicklung, nicht Laufzeit. `test.sh`
  liest `PW_PATH`/`CHROME_PATH` aus `tests/env.local.sh`. Auf diesem Rechner liegt
  `/usr/bin/node` nur mit bereinigter `LD_LIBRARY_PATH` korrekt vor, das Playwright-Node-Modul
  gar nicht – Phase 0 muss das einrichten, sonst gibt es keine e2e-Prüfung.
- **Heftbezüge:** `core/hefte.json` ist erzeugt (`tools/hefte_bauen.py` erwartet die CSV der
  Verlagsübersicht) und `core/hefte.js` bildet das Etikett fest als `K<klasse>-<heft>`. Eine
  eigene Klasse-5-Reihe würde also als „K5-…“ erscheinen und mit späteren Verlagsheften
  kollidieren; ein eigener Vorsatz (`E5-…`) ist eine Änderung am Kern. Alternative: Heftbezüge
  im Fork nicht nutzen und die Bindung über das neue Feld `material` (Abschnitt 4) führen.
- **Trennung wie im Werkzeugrepo gewohnt:** der Fork enthält Code und Apps (öffentlich, ohne
  Personenbezug), die Klasse-5-Bezüge und Set-Listen bleiben im privaten Inhaltsordner.

### 3a. Beitragsstrategie: fork-first, upstream-second

Die Frage „Fork oder Pull Request“ ist keine Grundsatzentscheidung, sondern eine Aufteilung nach
Art der Änderung. Empfehlung: **der Fork ist die Betriebsquelle, Upstream bekommt die
generischen Teile.**

| Art der Änderung | Wohin | Warum |
| --- | --- | --- |
| `core/`-Verallgemeinerungen (Klassenfilter im Baukasten, `material`-Feld, `check_dist.py` ohne feste Adresse) | PR an Upstream | kleine, reviewbare Diffs, Nutzen für alle, spart dauerhaft Pflege |
| Neue Apps mit Grundschulstoff (z. B. Plättchenfeld bis 1000, Rechengeschichten bis 1000) | erst Fork, später PR | im Fork erproben, dann als sauberen Patch anbieten |
| Eigene Manifeste (`klassen: [4, 5]`), Set-Listen, Zuordnungstabellen, eigene Adresse | nur Fork | enthält Materialbezüge, ist nicht allgemein gültig |
| Eigene Förder-Apps mit spezieller Didaktik | nur Fork | Upstream-Roadmap ist Regelgrundschule |

Praktische Regeln, die den Mittelweg tragen:

1. **Zwei Sorten Commits:** `upstream:` (PR-fähig, ohne eigene Adressen/Namen) und `lokal:`
   (alles andere). Damit lässt sich jederzeit ein PR-Zweig abschneiden.
2. **Kern schmal halten:** jede Änderung an `core/` ist eine Rebase-Baustelle. Ziel: unter 200
   Zeilen eigener Kern-Diff. Alles andere in Manifesten, Apps und Daten.
3. **`main` bleibt Upstream-Nachbau**, eigene Arbeit auf `klasse-5`; Rebase pro Halbjahr mit
   Termin, nicht „wenn Zeit ist“.
4. **PR nur für Fertiges:** ein PR mit Tests, Handbuchabschnitt und grüner `test.sh` – halbe
   Features im Upstream kosten Review-Zeit und Vertrauen.
5. **Umgekehrt lernen:** Upstream-Fixes (Bug, neue Komponente) per Rebase übernehmen, nicht
   nachbauen. Das ist der eigentliche Gewinn des Forks gegenüber einer Abspaltung.

Warum nicht „nur PR“: die Förderarbeit hat Halbjahresrhythmus, ein fremder Maintainer hat
Review-Zeit. Warum nicht „fork ohne Rückfluss“: 52 Apps und der Kern werden weiterentwickelt;
ohne Rebase veraltet der Fork und wird zur teuren eigenen Codebasis.

### 3b. Stand Phase 0: lokal geklont und geprüft (2026-12-03)

```text
Pfad        ~/clone/mathe-lernapps   (421 MB, davon .git 327 MB)
Remote      upstream = Bingenberger/mathe_lernapps   (origin bleibt für das eigene Repo frei)
Branch      klasse-5 ab df1bc61 (main = Nachbau von upstream/main)
Adresse     eigene Pages-Adresse: https://asbl.github.io/mathe_lernapps/
            (build.py:WEB und tests/check_dist.py ALLOWED, dist/ HTML + SCORM neu gebaut)
```

Was läuft (auf diesem Rechner nachgewiesen, Stand 2026-12-04):

| Prüfung | Ergebnis |
| --- | --- |
| `python3 build.py --all --scorm` | 52 Apps + SCORM-Pakete, `dist/` konsistent zur neuen Adresse |
| `python3 tests/check_dist.py` | Größen- und Netzprüfung bestanden |
| `node tests/core.test.js` | 23 Tests |
| `node tests/report.test.js` | 9 Tests |
| `node tests/preset.test.js` / `tests/baukasten.test.js` | 13 / 10 Tests |
| `node apps/z0_demo/tasks.test.js` | 15 Tests |
| `node tests/e2e_baukasten.js` | 42 Prüfungen (Auswahl, Sperren, ZIP, Moodle-Attrappe) |
| `node tests/e2e_z0_demo.js` | 183 Prüfungen |

Zwei Umgebungsfallen, beide gelöst und in `tests/env.local.sh` (gitignoriert) festgehalten:

1. **Node braucht eine bereinigte `LD_LIBRARY_PATH`** (`env -u LD_LIBRARY_PATH node …`), sonst
   scheitert `/usr/bin/node` an einer fremden `libstdc++`.
2. **Playwright-Node-Modul fehlt global.** Es wird über `PW_PATH` auf eine vorhandene
   Installation gezeigt; `CHROME_PATH` zeigt auf
   `~/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome` (Verzeichnis heißt
   `chrome-linux64`, nicht `chrome-linux`).

Nebenbefund: `python3 build.py --index` erzeugt beim Neubau ein byte-anders zusammengepacktes
`dist/pakete/mathe_lernapps_html.zip` (gleiche Dateien, gleiche CRC, anderer ZIP-Block) –
diese Artefakte nicht unbedacht mitcommitten.

Phase 0, erledigt (2026-12-04): eigene Adresse gesetzt (`WEB` **und** `ALLOWED` in
`tests/check_dist.py`, `dist/` inklusive SCORM neu gebaut — Commit `e01f9f5` im Fork auf
`klasse-5`), alle Prüfungen oben grün. Offen bleibt: eigenes Repo als `origin`
(GitHub-Repo `asbl/mathe_lernapps` existiert noch nicht — Anlegen und
`git remote add origin …` von Hand) und die Entscheidung zum CI. Erst danach wird `klassen`
erweitert.

## 4. Datenmodell: was für Klasse 5 dazukommt

Alle Erweiterungen sind additiv, damit Upstream-Manifeste unverändert bauen:

1. `klassen: [4, 5]` statt `[3, 4]`, wo die Stufen schon bis 1 000 000 reichen (siehe Abschnitt 5).
2. `material` (neu, optional) im Manifest je Kompetenz:
   `{"einheit": "mathematik-05-multiplikation-malkreuz", "kompetenz": "malkreuz",
   "stufe": "2", "blatt": "ab-uebungen"}`. `build.py` reicht das in `BK_DATA` durch, der
   Baukasten zeigt es als Zeile „Material“ und nimmt es in die Suche auf.
3. `competences[].id` verwendet **dieselben IDs wie `lernstand.kompetenzen` in `einheit.yaml`**,
   wo das fachlich passt. Das ist enger, als es klingt: der Förderkurs führt sieben grobe
   Bereiche (`addition`, `division`, `multiplikation`, `operationsverstaendnis`, `subtraktion`,
   `ueberschlag`, `zahlenverstaendnis`) mit Stufen wie `stufe-1`/`stufe-2a`, die App-Manifeste
   führen feinere Kompetenzen je Übungsform. Eine 1:1-Gleichheit gibt es nicht, es braucht eine
   **Zuordnungstabelle** `lernstand.kompetenz+stufe → app+modus+stufe` – gepflegt, geprüft,
   versioniert.
4. **Voraussetzung dafür:** nur eine der 38 Einheiten unter `klasse-05/` hat überhaupt einen
   `lernstand`-Block (`lernstandsdiagnose/arithmetische-grundlagen`), und `validate()` in
   `src/material_core/lernstand.py` verlangt gefüllte `materialien` und eine Rolle aus
   `diagnose|nachtest|foerdermaterial|wegweiser`. Für die übrigen Einheiten ist die
   Lernstand-Anbindung damit erst herzustellen, nicht abzurufen.
5. `requiredSettings` bleibt die Sperre gegen Sackgassen (z. B. Verfahren bei `b6`): der
   Baukasten verweigert den Download, solange eine Pflicht-Einstellung leer ist.
6. Zwei kleine Eingriffe in `core/baukasten/ui.js`: Klassenfilter (`5`),
   Materialzeile; beide ohne Einfluss auf Upstream-Manifeste.

## 5. Zuordnung: vorhandene Einheiten → Übungssets

Geprüft an den Manifesten der dort genannten Apps (Stufen und Klassen aus dem Manifest, nicht im
Unterricht erprobt) und an den Einheiten in `unterricht/mathematik/klasse-05/`. „Stand“ sagt,
ob die App heute schon passt.

### 5a. Leitachse: der Förderkurs (Entscheidung: Fördermaterial)

Weil die Sets Fördermaterial begleiten, ist die Achse nicht das Halbjahrsthema, sondern der
Förderkurs `lernstandsdiagnose/arithmetische-grundlagen/` – die einzige Einheit mit
`lernstand`-Block, sieben Kompetenzen, eigenen Stufen und 49 Materialien. Damit gibt es die
Zuordnung „Kompetenz + Stufe“ schon, sie muss nur auf Apps abgebildet werden (Vorschlag,
fachlich zu prüfen):

| Kompetenz (Förderkurs) | Stufen | Passende Apps und Übungen |
| --- | --- | --- |
| `addition` | `stufe-1`, `stufe-2` | B3 Rechenstrich (1–8), B5 Schriftlich (1–3), B4 (`ergaenzen`), B1, A3 |
| `subtraktion` | `stufe-1`, `stufe-2` | B3 Rechenstrich, B6 Schriftlich (1–3), B4 (`unterschied`), A3 |
| `multiplikation` | `stufe-1`, `stufe-2` | C1/C2/C3 (Malaufgaben, Malwinkel, Einmaleins), C5 Malkreuz (1–3, 7), B2 |
| `division` | `stufe-1`, `stufe-2` | C4 Teilen (1–4), C5 (`teilen` 4–5), C7 (`verteilen`, `probe`) |
| `operationsverstaendnis` | `stufe-1a/-1b/-1c`, `stufe-2`, `stufe-3` | B2 Aufgabenwerkstatt, B4 Aufgabenfamilien, B8 Rechengeschichten, D5 Gleich-Werkstatt, C1 (`term`) |
| `ueberschlag` | `stufe-1` | B7 Rechendetektiv (`ueberschlag`), B5/C6 (`ueberschlag`) |
| `zahlenverstaendnis` | `stufe-1`, `-2a`, `-2b`, `-3` | A5 Zahlenstrahl (1–7), A8 Stellenwert (1–4), A9 Vergleichen, A12 Runden |

Die App-Kompetenzen heißen anders (`anzahl20`, `zerlegen`, `verstehen`, `verfahren`, `ueberschlag`
…): die Tabelle ist eine gepflegte Zuordnung, keine ID-Gleichheit. Sie gehört als Datei in den
Fork, damit der Katalogtest sie prüfen kann.

### 5b. Weitere Einheiten (nachrangig, soweit sie im Halbjahr gebraucht werden)

| Einheit (Klasse 5) | App(s) | Stand | Nötig |
| --- | --- | --- | --- |
| `zahlenverstaendnis/zahlenstrahl` | A5 Zahlenstrahl (Stufen 8–11 bis 1 000 000) | passt | `klassen` +5 |
| `zahlenverstaendnis/natuerliche-zahlen` | A8 Stellenwert (bis 1 000 000), A12 Runden (bis 1 000 000, Überschlag) | passt | `klassen` +5, Stufe „Milliarden“ fehlt |
| `zahlenverstaendnis/zahlsysteme` | – | Lücke | neue App (Stellenwerttafel/Zahlsysteme) oder A8 erweitern |
| `rechenstrategien/rechenstrich` | B3 Rechenstrich (Stufen 9–11 bis 1 000 000) | passt | `klassen` +5 |
| `rechenstrategien/rechentricks-*` | B3 (`geschickt`), B7 Rechendetektiv/Überschlag | passt | `klassen` +5 |
| `addition-subtraktion/schriftliche-verfahren` | B5 (bis 1 000 000, 3 Summanden), B6 | passt | `klassen` +5 |
| `subtraktion/mehrere-subtrahenden-*` | B6, B5 (`drei Summanden`) | passt | `klassen` +5 |
| `multiplikation/malkreuz-und-schriftliche-*` | C5 Malkreuz (2×2, bis 10 000), C6 (bis 1 000 000) | passt | `klassen` +5 |
| `multiplikation/punktefeld-malkreuz` | C1/C5 (`rechteck`, `malkreuz`) | passt | `klassen` +5 |
| `multiplikation/rechengesetze` | B4 Aufgabenfamilien (Ansätze) | Lücke | neue App „Rechengesetze/Rechenvorteile“ |
| `multiplikation/numeracy-modelle` | A1 Plättchenfeld (nur Kl. 1–2, kleine Zahlen) | Lücke | Stufen bis 1 000 000 ergänzen oder neue Stellenwert-App |
| `division/halbschriftliches-dividieren` | C5 (`teilen` 4–6), C7 | passt | `klassen` +5 |
| `division/dividieren`, `teilung/…` | C4, C5, C7 (`probe`) | passt | `klassen` +5 |
| `teilbarkeit/division-verstehen` | – (Teiler, Vielfache, Regeln, Primzahlen) | Lücke | neue App „Teilbarkeit“ |
| `arithmetik/potenzen/*`, `potenzen/*` | – | Lücke | neue App „Quadratzahlen und Potenzen“ |
| `daten/fussballarenen-2026-27` | G1 Diagramme (Kl. 1–3), E6 Sachaufgaben (bis 1 000 000, Tabellen), G3 Kombinieren | teilweise | G1-Stufen für Auswertung mehrerer Datenreihen, `klassen` +5 |
| `lernstandsdiagnose/arithmetische-grundlagen` | mehrere (B3, B5, C5 …) | Bündel | Übungsset je Kompetenz/Stufe aus `einheit.yaml` ableiten |
| Größen/Geometrie (E4, E7, F7, F8, F9, F2) | vorhanden, Klasse 3–4 | passt für Wiederholung | `klassen` +5, Winkel/Körper für Klasse 5 prüfen |

Ergebnis: Für Fördermaterial ist der größte Teil der Arbeit **Wiederholung und Vertiefung auf
vorhandenen Apps mit höheren Stufen** – billig und sofort nutzbar. Teilbarkeit, Potenzen,
Rechengesetze und große Zahlen sind Klasse-5/6-Stoff des Regelunterrichts und für eine
Fördergruppe nachrangig (siehe Abschnitt 6).

## 6. Erweiterungen statt neuer Apps

Mit der Entscheidung „Fördermaterial“ schrumpft dieser Block: gebraucht werden keine neuen
Themen-Apps, sondern **tiefere Stufen in den vorhandenen Grundlagen-Apps** – und genau dort
liegen heute die Grenzen (`klassen: [1, 2]`, kleine Zahlenräume).

| Prio | Vorhaben | Warum | Aufwand |
| --- | --- | --- | --- |
| 1 | `klassen: [4, 5]` bei A5, A8, A12, B3, B4, B5, B6, C4, C5, C6, C7, B7, E6 — **umgesetzt** (`lokal: b6a7a9d`, alle 13 Apps) | die Stufen reichen schon bis 1 000 000, nur das Etikett fehlt | Stunden |
| 1 | A1 Plättchenfeld / A3 Rechenrahmen: Stufen bis 1000 (Numeracy-Modelle) | die Einheit `*/numeracy-modelle` ist Klasse-5-Kern, die App endet bei 20/100 | 1–2 Tage je App |
| 2 | B8 Rechengeschichten und D5 Gleich-Werkstatt: Stufen bis 1000, Nichtleser-Fassung | `operationsverstaendnis` hat fünf Stufen im Förderkurs, die Apps nur kleine Zahlen | 2–3 Tage |
| 2 | A4 Zahlenhaus / B1 / B2: `klassen` +5 und Stufen über 100 | Zerlegen und Ableiten bleibt in der Förderung lange Thema | 1 Tag je App |
| 3 | Neue App `k5_teilbarkeit`, `k5_potenzen` | nur falls die Lerngruppe Richtung Regelabschluss geht | 8–11 Tage, zurückgestellt |

Jede Änderung folgt dem Muster der vorhandenen Apps: `manifest.json` mit Modi/Stufen/Lernwegen,
`texts.json` (Du-Form, Vorlesefassung für den Nichtleser-Modus), `tasks.test.js` für die
Aufgabenlogik, `e2e_<app>.js` für den Bedienweg, `handbuch.md` für die Lehrkraftseite.
Leitplanken: ein Modus = eine Grundvorstellung, Stufen bleiben Zahlen, Modus-, Stufen- und
Einstellungs-IDs werden nicht umbenannt (Vorgaben und Links hängen daran).

## 7. Übungssets als Daten, nicht als Klickarbeit

Ein Fork, in dem 40 Sets von Hand zusammengeklickt und als ZIP abgelegt werden, veraltet beim
ersten Stufenwechsel. Vorschlag: die Sets als YAML im Inhaltsordner, Erzeugung per `inv`.

```yaml
# unterricht/mathematik/klasse-05/.../online-uebungen.yaml
schema: 1
einheit: mathematik-05-multiplikation-malkreuz
sets:
  - id: malkreuz-2x2
    titel: 'C5 Malkreuz – Zehner-Einer mal Zehner-Einer'
    app: c5_malkreuz
    vorgabe: { modi: [malkreuz], stufe: 7, profil: S, runde: 10 }
    material: { kompetenz: malkreuz, stufe: '2', blatt: ab-uebungen }
    ausgabe: [scorm, link, qr]
```

Der Task (neues Modul im Werkzeugrepo, etwa `src/material_core/online_uebungen.py` plus
`src/online_uebungen_tasks.py`) macht vier Dinge:

1. **Prüfen:** Vorgabe gegen das Manifest der App validieren – dieselben Regeln wie
   `core/baukasten/lib.js` und `core/preset.js` (bekannte Modi/Stufen/Lernwege, Pflicht-
   Einstellungen gesetzt, gemeinsame Stufen bei mehreren Modi). Fehler statt stiller Korrektur.
2. **Erzeugen:** SCORM-ZIP und `?vorgabe=`-Link ohne Browser. Das ist ein kleiner Python-Port
   von `buildKasten.link()`/`scormZip()`: base64url, Skriptblock einsetzen, ZIP mit
   `zipfile`. Rund 100 Zeilen, testbar gegen die Upstream-JS-Fixtures.
3. **Ausgeben:** `build/online/<einheit>/` mit `katalog.json` (wie `lernstand.export`),
   ZIPs, Linkliste als Markdown, QR-PNG je Set.
4. **Einordnen:** Ein eigener Block `online_uebungen:` je Einheit (eigene Datei oder im
   `lernstand`-Block). **Nicht** über die Materialliste: deren Rollen sind in
   `src/material_core/lernstand.py` auf `diagnose|nachtest|foerdermaterial|wegweiser` festgelegt,
   und `online` ist dort bereits ein boolesches Freigabe-Kennzeichen („PDF darf ins Netz“) –
   eine Rolle oder ein Feld gleichen Namens wäre eine Bedeutungs-Kollision. Ein eigener,
   unbekannter Schlüssel wird von `validate()` stillschweigend ignoriert; Validierung heißt
   also entweder Schema erweitern (Code im Werkzeugrepo) oder ein eigenes Prüfskript.

Damit bleibt eine Kette ohne Doppelpflege: `einheit.yaml` → Arbeitsblatt (PDF, Quarto) +
Übungsset (Vorgabe) + Lernstand-Zuordnung – ein Stufenwechsel ist eine Zeile YAML.

## 8. Moodle, LearningView, Grenzen

- **SCORM vs. H5P:** Der Baukasten liefert SCORM-1.2-Lernpakete; `course-sync` im
  Werkzeugrepo liefert H5P für Moodle-Kurse. Beide Wege sind berechtigt und sollten getrennt
  bleiben: SCORM-Pakete für **interaktive Übungs-Apps** (Bedienung, Material, adaptives
  Weitergehen), H5P für **Itemformate mit automatischer Auswertung** (Lücken, Zuordnen,
  Multiple Choice) und für die Kursstruktur. Ein Mathematik-5-Kurs kann also die Struktur aus
  `course-sync` nehmen und die Übungsphasen als Lernpakete enthalten.
- **Upload-Weg fehlt noch:** `course-sync` erzeugt und synchronisiert H5P-Aufgaben im Kursrepo
  (`unterricht/kurse/<kurs>/`), Lernpakete (`mod_scorm`) kann es nicht anlegen – die Kurse dort
  sind alle Informatik (`python-2026`, `oop-2026`, `sql`, …), ein Mathematik-Kurs existiert
  nicht. Für Phase 5 heißt das: neue Kursstruktur anlegen und die ZIPs entweder von Hand
  hochladen (eine Aktivität je Einheit, vertretbar) oder den Moodle-Webservice anbinden (eigener
  Aufwand, eigene Rechtefrage).
- **Abschluss und Bewertung:** `abschluss: n` Runden steuert `lesson_status = completed`;
  Bewertung „höchste Bewertung“, auf Tablets Darstellung „Neues Fenster“. Das ist derselbe
  Mechanismus wie heute im Regal und bleibt unverändert.
- **Grenzen ehrlich benennen:** SCORM 1.2 ist altbacken (keine xAPI-Auswertung, kein
  Cross-Device ohne LMS), `suspend_data` ist auf wenige Tausend Zeichen begrenzt (der Kern
  packt deshalb nur Stufen, Sterne und Zähler), und im HTML-/Link-Modus bleibt der Lernstand
  am Gerät – für Vertretung gut, als Lerntagebuch nicht.
- **Was ein „LearningView-Link“ ist:** eine ganz normale Adresse auf die gebaute App-Datei, die
  die Vorgabe im Query-String trägt – `…/c5_malkreuz.html?vorgabe=<base64url>` (Baukasten) oder
  `…?modus=malkreuz&stufe=7&profil=F&runde=10&nichtleser=1&lock=1` (Link-Generator im
  Lehrkraftbereich der App, mit QR-Code). Diese Adresse trägt man in LearningView als Material
  bzw. Aufgabe ein oder bettet sie mit `embed=1` ein. Kein LMS-API, kein Server,
  kein SCORM – deshalb funktioniert es dort überhaupt.
- **Was dabei verloren geht:** der Lernstand bleibt im `localStorage` des Geräts, es gibt keine
  Rückmeldung an die Lehrkraft. Für Fördermaterial ist das der entscheidende Unterschied zu
  Moodle: LearningView taugt nach Anbieterbeschreibung gut zum Zuweisen und Strukturieren
  (Lernbereiche → Lerneinheiten → Themen → Aufgaben, Niveauvarianten, Freischalten), aber nicht
  als Nachweis. Belegbar ist der Stand nur über den Lehrkraftbereich: „Auswertung als CSV“ und
  „Alles sichern (JSON)“, die das Kind zeigt oder abgibt. Ob LearningView selbst SCORM kann, ist
  im Upstream ausdrücklich ungeprüft – das ist eine Frage an die Schule, nicht an den Fork.
- **Folge für den Plan:** wenn Lernstandsnachweise gebraucht werden, ist Moodle (SCORM) der
  Hauptweg und LearningView die Ergänzung; wenn es nur ums Üben zu Hause geht, reicht der Link.
  Beides aus derselben Vorgabe, nur andere Ausgabe.

## 9. Datenschutz und Schule

- Keine Konten, keine Telemetrie, kein Server im Baukasten; die erzeugten Dateien laden nur
  von der eigenen Adresse nach.
- Im SCORM-Paket wird der Name aus `cmi.core.student_name` gelesen, nur um die Profilwahl zu
  sparen; die Speicherung passiert ausschließlich im LMS (Moodle), nicht im Paket.
- Abschlussdaten bleiben in den Moodle-Kursen der Schule; der Fork selbst führt keine Liste
  von Kindern. Set-Kataloge enthalten Kompetenzen und Stufen, keine Personen.
- **Lizenzen sind nicht pauschal CC0:** Quelltext, Texte und Maskottchen sind CC0-1.0, die
  Bildsymbole aus `assets/symbole/` stehen aber unter **CC BY 4.0** (`attribution:
  symbole.urff.app`, Freigabe je Bild über `approved`), die eingebettete Schrift ist eine
  Teilmenge von Andika New Basic unter der **OFL 1.1** (darf nicht umbenannt werden). Ein Fork,
  der Symbole nutzt, muss die Namensnennung mitführen – `build.py` bettet sie ein, das ⓘ im
  Startbildschirm zeigt sie an.
- Materialbezüge mit Einheitentiteln gehören ins private Inhalts-Repo, nicht in den
  öffentlichen Fork. Für den Fork fehlt ein Gegenstück zu `inv oss-pruefen`: Titel wie
  „Bibi & Tina“ oder „Fussballarenen“ in Manifesten wären sonst schnell mitveröffentlicht.

## 10. Prüfen und absichern

1. **Upstream-Tests bleiben grün:** `./test.sh <app>` für jede angefasste App,
   `tests/baukasten.test.js`, `tests/preset.test.js`, `tests/e2e_baukasten.js`,
   `python3 tests/check_dist.py`.
2. **Manifest-Regression:** Skript, das alle `klassen`, `modes[].levels` und `levels` gegen
   den Upstream-Stand diffed; jede Abweichung muss begründet sein (Klasse-5-Erweiterung),
   sonst ist es ein versehentlicher Bruch.
3. **Katalogtest:** jede YAML-Vorgabe wird gegen das Manifest geprüft und im Browser einmal
   geöffnet (Playwright): Vorgabe wirkt, gesperrte Einstellungen sind gesperrt, kein Set führt
   in eine Sackgasse.
4. **Set-Inventar im CI:** bricht der Build, wenn eine Einheit ein Set nennt, dessen App oder
   Modus fehlt – dasselbe Muster wie die Heftprüfung in `build.py`.
5. **Stille Degradation ausschließen:** `core/preset.js` prüft nachsichtig – ein unbekannter
   Modus, eine nicht vorhandene Stufe oder eine weggefallene Pflicht-Einstellung fällt **ohne
   Fehler weg**; die App startet dann ungesperrt mit allen Übungen. Verteilte Links dürfen
   deshalb nicht auf geänderte IDs treffen: Modus-, Stufen- und Einstellungs-IDs gelten als
   unveränderlich, und der Katalogtest öffnet jedes Set einmal im Browser (nicht nur beim Bauen).
   Für `requiredSettings` ist zusätzlich je App zu prüfen, was ohne Wert passiert – `b6` zeigt
   nur einen Hinweis, andere Apps prüfen es womöglich nicht.
6. **Link- und QR-Länge messen:** ein realistisches Set ergibt rund 230 Zeichen URL (Vorgabe
   als base64url); `core/qr.js` kann Byte-Modus bis Version 40, ein Druck-QR auf dem Arbeitsblatt
   wird darüber aber unbrauchbar grob. Regel: `titel` nicht in den Link, eigener Kurzpfad, und
   Grenzwert im Katalogtest.
7. **Barrierefreiheit stichprobenartig:** Nichtleser-Modus, Tastaturbedienung, 48-px-Ziele,
   Vorlesefassungen in `texts.json` – für Klasse 5 mit Förderbedarf kein Beiwerk.

## 11. Reihenfolge und Aufwand

| Phase | Inhalt | Ergebnis | Aufwand |
| --- | --- | --- | --- |
| 0 | Fork, Remotes, `WEB` **und** `tests/check_dist.py` auf die eigene Adresse, Node/Playwright über `tests/env.local.sh`, Build und Tests nachweislich grün | lauffähiger Fork (**lokal geklont und geprüft, eigene Adresse gesetzt**, siehe 3b; `origin`/CI offen) | 1–2 Tage |
| 1 | `klassen`-Erweiterung der Grundlagen-Apps, Klassenfilter im Baukasten, Zuordnungstabelle Förderkurs → Apps | **umgesetzt** (2026-12-04): `klassen: [n, 5]` bei 13 Apps, Klassenfilter + Materialzeile im Baukasten (`upstream: 414131b`), Katalogdatei `data/foerderkurs-zuordnung.json` mit Test `tests/foerderkurs.test.js` (Prio-2-Lücken C1–C3, B2, B8, D5, A9 als `klassen_ausbau` markiert), `lokal: b6a7a9d`; alle Prüfungen grün (23+9+5+13+10+15 Kern-Tests, check_dist, 42+183 E2E) | 2–3 Tage |
| 2 | drei bis vier Sets von Hand zusammenstellen, im Förderunterricht erproben (Lernweg F, Stufe fest, Nichtleser-Modus) | belastbares Format statt Vermutung | 2 Tage (läuft nebenher) |
| 3 | Set-Katalog als YAML + `inv online.uebungen` (Prüfen, ZIP, Link, QR) | reproduzierbare Sets | 4–6 Tage |
| 4 | Stufen-Erweiterungen nach Abschnitt 6 (A1/A3/b8/D5 bis 1000, Rest `klassen`) | Lücken im Förderkurs geschlossen | 6–9 Tage |
| 5 | Moodle-Kurs bzw. LearningView-Einheiten je Kompetenz, Abschlussregeln, Kurzhandbuch | unterrichtsfertig | 3–5 Tage |

Früher Nutzen entsteht nach Phase 1: Wiederholungs- und Vertiefungssets zu Malkreuz,
Rechenstrich, schriftlichen Verfahren und Zahlenstrahl lassen sich sofort in Moodle stellen.

## 12. Risiken

- **Upstream-Drift:** Neue Upstream-Apps und Manifestfelder müssen nachgezogen werden. Gegen-
  mittel: eigene Apps mit Präfix, Änderungen an `core/` klein halten (Klassenfilter,
  Materialzeile), Rebase-Termin pro Halbjahr.
- **Stufen statt Aufgaben:** Die Apps üben Grundvorstellungen, sie prüfen keine Aufgaben aus
  dem Arbeitsblatt. Wer 1:1 dieselben Aufgaben online will, braucht H5P-Items – deshalb die
  Trennung in Abschnitt 8.
- **Pflege der Set-Liste:** Ohne Katalogtest veralten Sets still. Deshalb Prüfung im CI.
- **Zwei Speicherorte für Lernstand:** Moodle (SCORM) und Gerät (HTML/Link). Muss in der
  Lehrkräfte-Anleitung stehen, sonst entstehen falsche Erwartungen an „Lernstand“.
- **Umfang:** 52 Upstream-Apps plus sechs eigene heißt viel Oberfläche für Lehrkräfte. Der
  Klassenfilter und die Materialzuordnung sind deshalb nicht Komfort, sondern nötig.
- **Repo-Größe:** Upstream bringt rund 300 MB mit, weil `dist/` (Dateien, ZIPs, Vorschaubilder,
  Handbuchbilder) eingecheckt ist. Ein voller Fork erbt das; ein flacher Klon spart Platz,
  erschwert aber das Nachziehen von Upstream-Änderungen. Entscheidung vor dem ersten `clone`.

## 13. Was noch geklärt werden muss (Audit 2026-12-03)

Die Reihenfolge ist die Reihenfolge der Blockaden, nicht die Wichtigkeit. „Blockierend“ heißt:
ohne Antwort lässt sich die nächste Phase nicht sinnvoll beginnen.

### Entschieden (2026-12-03)

1. **Wer lernt hier? Entschieden: Fördermaterial.** Der Fork dient der Förderung (Klasse 5,
   Lernwege „Kleine Schritte/Standard/Forscher“), nicht dem Regelunterricht. Folge: Leitachse ist
   der Förderkurs statt des Halbjahrsthemas (Abschnitt 5a), Voreinstellung Lernweg `F` und feste
   Stufe (Abschnitt 2), neue Themen-Apps sind nachrangig (Abschnitt 6).
2. **Fork oder Upstream-Beitrag? Entschieden: fork-first, upstream-second** mit Aufteilung nach
   Änderungsart – Details und Regeln in Abschnitt 3a.
3. **Welche Plattform ist der Hauptweg?** Noch offen. Moodle mit Lernpaketen, LearningView mit
   Links (dort keine Rückmeldung, siehe Abschnitt 8) oder der Schulserver wie bei
   `inv lernstand.upload`. Die Antwort verschiebt Phase 5, nicht den Rest.
4. **Wo liegt die veröffentlichte Seite, und wer verantwortet sie?** Noch offen. GitHub Pages
   einer Privatperson ist für Schulbetrieb eine Abhängigkeit (Adresse, Verfügbarkeit, Freigabe).
   Das ist auch eine schulische Entscheidung, nicht nur eine technische.

### Vor Phase 1

5. **Welche Kompetenzen und Stufen zuerst?** Mit der Leitachse Förderkurs heißt die Auswahl:
   zwei bis drei Kompetenzen (z. B. `addition`, `zahlenverstaendnis`) mit je zwei Stufen. Der
   Rest folgt, wenn die ersten Sets im Unterricht bestehen.
6. **Eigene Regal-Kategorie „Klasse 5“ oder nur `klassen: [4, 5]`?** Die Kinderansicht kennt
   feste Bereiche (`KID_AREAS` in `build.py`); ein neuer Bereich ist eine Kernänderung, das
   bloße Ergänzen der Klassenzahl nicht.
7. **Heftbezüge ja/nein?** Eigene Reihe mit Vorsatz (`E5-…`) kostet eine Änderung an
   `core/hefte.js` und an `tools/hefte_bauen.py` (das erwartet die Verlags-CSV). Ohne
   Heftbezüge entfällt der Aufwand, dafür fehlt die Lehrkraft-Suche „welches Heft, welche
   Seite“.

### Vor Phase 2

8. **Wo liegt die Set-Liste?** Privater Inhaltsordner (enthält Einheitentitel, empfohlen) oder
   Fork (teilbar, aber mit Materialbezug im öffentlichen Repo). Bei „privat“ muss der Fork ohne
   die Liste vollständig funktionieren.
9. **Schema erweitern oder eigenes Prüfskript?** Ein unbekannter Schlüssel in `einheit.yaml`
   wird von `validate()` ignoriert – still. Entweder `src/material_core/lernstand.py` um
   `online_uebungen` erweitern (Validierung, Export, Material-UI) oder ein separates
   Prüfskript im Fork akzeptieren.
10. **Doppelte Wahrheit der Vorgabe-Logik:** JS im Fork (`core/baukasten/lib.js`,
    `core/preset.js`) und Python im Werkzeugrepo. Portieren heißt zwei Implementierungen
    pflegen; alternativ ruft Python die Node-CLI des Forks auf (braucht Node im Build, dafür
    eine Wahrheit). Diese Entscheidung ist zu treffen, bevor Code entsteht.
11. **CI:** eigenes Build- und Test-CI oder weiter „lokal bauen, `dist/` committen“ wie
    Upstream? Der Katalogtest aus Abschnitt 10 setzt CI oder einen verlässlichen lokalen Haken
    voraus.
12. **Kompetenz-Zuordnung:** Wer pflegt die Tabelle aus Abschnitt 5a
    (`lernstand.kompetenz+stufe → app+modus+stufe`)? Für den Förderkurs genügt sie als Datei im
    Fork; ein `lernstand`-Block für weitere Einheiten (mit nicht-leeren `materialien`) wäre
    Neuland und ist mit der Entscheidung „Fördermaterial“ nicht mehr nötig.

### Vor Phase 4

13. **Fachliche Spezifikation je Erweiterung:** welche Stufen in A1, A3, B8, D5 dazukommen
    (Zahlenraum, Aufgabenformate, Fehlercodes) und wer sie gegenliest. Ohne diese Vorgabe von
    der Unterrichtsseite baut man am Material vorbei – das ist der eigentliche Aufwand, nicht
    das Manifest.
14. **Namensraum, falls doch eine neue App kommt:** `k5_*` im Fork behalten oder upstream-fähig
    schneiden (Buchstaben A–G sind im Original belegt, `z0` ist die Demo)?

### Vor Phase 5

15. **Upload-Weg für Lernpakete:** von Hand (eine Aktivität je Kompetenz) oder über den
    Moodle-Webservice? `course-sync` hilft hier nicht, es kennt nur H5P.
16. **Kursstruktur:** neuer Förderkurs in Moodle oder Einheiten in LearningView – wer legt ihn
    an, wer pflegt Abschnitte, Abschlussregeln und Bewertung?
17. **Freigaben:** Schulleitung/Datenschutz für externes Hosting, Namensnennung der CC-BY-
    Symbole in jeder App, und eine Regel gegen Personennamen in Manifesten (Gegenstück zu
    `inv oss-pruefen`).
18. **Erfolgskriterien:** ab wann gilt eine Kompetenzstufe als „online begleitet“? Vorschlag:
    ein Set, im Förderunterricht einmal erprobt, ein Satz Rückmeldung von der Lehrkraft.

### Schwachstellen des Plans selbst

- **Die Aufwandsschätzungen in Abschnitt 6 und 11 sind unbelegt.** Belastbarer wären sie aus
  der Upstream-Historie (Commits je App, Tests je App) oder nach dem ersten fertigen Set.
- **Kein Rückfallpfad beschrieben.** Bricht die Pflege des Forks ab, bleiben die PDF-Materialien
  und die Upstream-Seite nutzbar; die eigenen Manifeste im Fork wären dann verloren. Ein Export
  der Set-Liste (CSV/JSON) als Sicherung ist billig und fehlt.

## 14. Anhang: die ersten drei Sets (Vorschlag für Phase 2)

Damit Phase 2 nicht abstrakt bleibt: drei Sets aus der Zuordnungstabelle 5a, mit Stufen, die es
in den Apps wirklich gibt (Stufentitel aus den Manifesten). Fachlich zu prüfen, dann im
Förderunterricht erproben.

```yaml
schema: 1
einheit: mathematik-05-arithmetische-grundlagen
sets:
  - id: addition-stufe-1-rechenstrich
    titel: 'Addition Stufe 1 – am Rechenstrich'
    app: b3_rechenstrich
    vorgabe: { modi: [schritt], stufe: 3, stufeFest: true, profil: F, runde: 8 }
    material: { kompetenz: addition, stufe: stufe-1 }
  - id: addition-stufe-2-schriftlich
    titel: 'Addition Stufe 2 – schriftlich mit einem Übertrag'
    app: b5_schriftlich_addieren
    vorgabe: { modi: [begleitet], stufe: 2, stufeFest: true, profil: F, runde: 6 }
    material: { kompetenz: addition, stufe: stufe-2 }
  - id: zahlenverstaendnis-stufe-2a-stellenwert
    titel: 'Zahlenverständnis Stufe 2a – Stellenwert bis 1000'
    app: a8_stellenwert
    vorgabe: { modi: [buendeln], stufe: 3, stufeFest: true, profil: F, runde: 8,
               nichtleser: true }
    material: { kompetenz: zahlenverstaendnis, stufe: stufe-2a }
```

Was daran bewusst gewählt ist: `profil: F` (Kleine Schritte) und `stufeFest: true`, damit das
Kind in der Förderstunde nicht in Stufen rutscht, die noch nicht erarbeitet sind; kurze Runden,
damit eine Übung in den Stundenrahmen passt; `nichtleser: true` nur dort, wo die App ohne Lesen
bedienbar ist (bei B5 prüfen). Die Stufennummern sind die IDs aus dem Manifest – `b3` Stufe 3 ist
„Einer mit Übergang (47 + 8)“, `b5` Stufe 2 „Ein Übertrag“, `a8` Stufe 3 „Bis 1000“.
