# Digitale Übungen an Arbeitsblättern

Stand: 2026-12-09. Lernapps aus `mathe-apps-apps` werden über die Materialwerkstatt an Arbeitsblätter
gehängt und mit der Ansicht „Online“ auf material.it-teaching.de veröffentlicht. Es gibt keine
eigene Ansicht dafür: die Angabe steht im Arbeitsblatt, die Vorschau in „Online“ zeigt das Ergebnis.

## Eine Übung anhängen

Im Frontmatter des Arbeitsblatts (das Blatt braucht `online: true`):

```yaml
online: true
lizenz: eigen
uebungen:
  - app: c8_punktefeld          # App-Ordner oder Kennung (c8)
    modus: zerlegen             # Modus aus dem App-Manifest
    stufe: 1                    # Stufe, die der Modus kennt
    titel: "Nr. 2 a: Punktefeld zerlegen"   # optional
    pflicht: true               # optional, sonst freiwillig
    profil: F                   # optional: F, S, Fuchs
    runde: 8                    # optional: Aufgaben je Runde (3–30)
  - c8_punktefeld/ergaenzen/1   # Kurzform app/modus/stufe
```

Die Übung erscheint in der Stunde, in der das Arbeitsblatt erscheint (gleiche Regeln: Einsatz
vorbei oder `vorab: true`, Häkchen gesetzt). Innerhalb der Stunde sind die Übungen natürlich nach
Titel sortiert, Titel wie „Nr. 2: …“ ordnen sich also nach der Nummer. Im Zeitstrahl stehen sie
gruppiert nach ihrem Arbeitsblatt (Manifestfeld `gruppe`); die Gruppen folgen ihrer kleinsten Nummer. Ungültige Angaben (unbekannte App, Modus oder Stufe,
App nicht gebaut) stehen in der Vorschau unter „Übung wird nicht veröffentlicht“.

Beim Bauen kopiert das Plugin die App-Datei nach `build/online/<klasse>/apps/`. Der Link im
Zeitstrahl lautet `/<klasse>/apps/<app>.html?modus=…&stufe=…&lock=1&embed=1&set=…&stunde=…`;
der Zeitstrahl hängt den Schülercode als `#code=` an, die App meldet jeden Versuch an
`/api/events`. Im Lehrkraftbereich stehen je Code die Sets mit Fehlertypen.

## Plugins

- `uebungen` (eingebaut, ohne Oberfläche): Katalog der Lernapps, Prüfung der Angaben, Adressen.
  Der Katalog liest die Manifeste aus dem Apps-Submodul des Containers
  (`apps/grundschule/apps/` und `apps/sek/apps/`) und die gebauten HTML-Dateien aus `dist/`.
  Die Materialwerkstatt lädt Mathe und Informatik gemeinsam. Sie sucht Mathe unter
  `../mathe-apps-container` oder `../mathe-apps-refactored/mathe-apps-container` und Informatik unter
  `../informatik-apps` oder `../informatik/informatik-apps`. Abweichende Stammordner lassen sich über
  `MATERIAL_LERNAPPS_DIR` und `MATERIAL_INFORMATIK_LERNAPPS_DIR` einstellen.
- `online`: nimmt Übungen, Lösungen und PDFs ins Manifest auf.

Die Apps einmal vor der ersten Veröffentlichung und nach Änderungen im Container bauen:

```sh
git clone --recurse-submodules https://github.com/asbl/mathe-apps-container.git
cd mathe-apps-container
python3 tools/sammlung.py bauen
```

## Lösungen und Klausuren

- Lösungen findet „Online“ wie die Arbeitsblatt-Ansicht: dort zugeordnet, sonst `loesung:` im
  Arbeitsblatt, sonst die gleichnamige `…-loesung(en).qmd` im selben Ordner. Im Manifest ist die
  Lösung eine eigene Zeile mit `zu: <Arbeitsblatt>`; der Zeitstrahl stellt sie als „Lösung“-Zeile
  direkt unter dem Arbeitsblatt dar — wie in der Einheiten-Ansicht.
- Freigabe je Klasse in der Ansicht „Online“ (Klasse eingeben): „Lösungen bis hier veröffentlichen“
  an einer Stunde gibt die Lösungen dieser und aller älteren Stunden frei; eine gestrichelte Linie
  zeigt die Grenze, „zurücknehmen“ hebt sie auf. Gespeichert in `daten/plugins/online/loesungen.json`.
- Eine Lösung mit `online: true` geht immer mit, eine mit `online: false` nie. Ohne eigene
  `lizenz:` erbt sie eine freie Lizenz ihres Arbeitsblatts.
- Notizen gehen nie online: Einheiten und Dateien mit „Notiz“/„Notizen“ im Namen oder Titel.
- Klausuren gehen nie online: Dateien, die die Materialwerkstatt als Klausur erkennt oder die nach
  Klausur/Klassenarbeit heißen, sind gesperrt, auch mit `online: true`. Material aus einem
  Klausurordner (Selbstdiagnose, Stationen) braucht `kind: Arbeitsblatt` und `online: true`.
- Ausnahme für Probeklausuren als Vorbereitungsmaterial: zusätzlich `online_klausur: true` im
  Frontmatter (und `online: true`, freie Lizenz, vorhandenes PDF). Damit gehen auch die
  Musterlösungen mit, wenn sie dieselben beiden Schalter tragen. Die Sperre für echte Klausuren
  bleibt davon unberührt.
- `vorab: true` an einem Einsatz in `einheit.yaml` veröffentlicht schon vor dem Datum.

## Server

Die Apps sind eigenständige HTML-Dateien mit Inline-Skript. Die allgemeine CSP des Servers blockiert
sie; `server_migration/scripts/online_material_install.py` enthält dafür eine eigene Regel für
`/klasse-*/apps/*.html`. Solange sie nicht ausgerollt ist, erkennt das Plugin das vor dem Hochladen
und hält die Übungen zurück (die PDFs gehen trotzdem online).

## QR-Codes auf dem Arbeitsblatt

Ein QR-Code führt zur Einstiegsseite mit `?uebung=<Titelanfang>`, zum Beispiel `/?uebung=Nr.+5`.
Nach der Code-Eingabe zeigt die Seite oben alle Übungen, deren Titel so beginnt („Nr. 5“ passt
nicht auf „Nr. 50“), aus der jüngsten Stunde, die welche hat. Der Code des Kindes hängt an jedem Link.

Die QR-Codes sind SVG-Bilder, damit sie mit jeder Vorlagenversion funktionieren (freigegebene
Vorlagen frieren ihre Lua-Filter ein). Erzeugen, ohne Netz und ohne Fremdbibliothek:

```sh
python -m material_ui.plugins.uebungen.qr "https://<server>/?uebung=Nr.+5" assets/qr/nr-5.svg
```

Einbinden im Arbeitsblatt: `![](assets/qr/nr-5.svg){width=13mm}`. In den Workouts steht der Code neben
seinem Abschnitt (Abschnitt in einer Spalte mit 87 %, rechts eine schmale Spalte mit Code und „Nr. 5“), und
die Überschrift trägt dieselbe Nummer wie der Selbstdiagnosebogen (`## 5 Nachbaraufgaben`). In Lösungen
Ergebnisse mit Abstand (`$\qquad$`) trennen, nicht mit „·“ – das liest sich wie ein Malpunkt. Der Encoder ist die
Python-Fassung von `core/qr.js` aus mathe-lernapps und erzeugt Modul für Modul dasselbe Bild.

## Code merken, Häkchen und Zurück-Knopf (Schülersicht)

- **Code merken:** Auf der Einstiegsseite gibt es das Häkchen „Code auf diesem Gerät merken“.
  Ein **Klassencode** wird automatisch auf dem Gerät gemerkt (localStorage) — einmal eingeben,
  jeder QR-Scan funktioniert danach direkt. Ein **Schülercode** wird nur gemerkt, wenn das
  Häkchen gesetzt ist. „Code vergessen“ (oben rechts) löscht den gemerkten Code wieder.
- **Häkchen je Übung:** Beendet ein Kind eine Runde, setzt die App ein Häkchen für das Set
  (`?set=…`): bei einem **Klassencode** im localStorage des Geräts (`om-done:v1`, dort liest die
  Einstiegsseite es), bei einem **Schülercode** im UserStorage des Servers
  (`PUT /api/userstorage`, key `done` — der Server antwortet bei Klassencodes mit 403).
  Die Einstiegsseite zeigt das Häkchen mit „x von y ohne Hilfe“ an der Übung.
- **Zurück-Knopf:** Am Rundenende gibt es bei fester Übung (`lock=1&embed=1`, wie die QR-Links)
  den Knopf „Zurück zu meinen Übungen“ — zurück zur Einstiegsseite (Code im Fragment, wird
  sofort aus der Adresse entfernt). Offline/ohne Code bleibt es beim bisherigen Verhalten.
- **Dashboard:** Die Lehrkraft sieht unter „Übungen je Nummer“ je Set über alle Codes die
  Aufgaben, die häufigsten Fehlertypen und wie viele Häkchen (Einzelcodes) es gibt; im
  Code-Detail je Set die Häkchen-Spalte. Bei Klassencodes liegen die Häkchen lokal auf den
  Geräten der Kinder — das Dashboard zählt sie nicht.

## Anfängermodus und Titel mit ★

Jede Übung läuft standardmäßig im Anfängermodus: Profil F (kleine Schritte, 5 Aufgaben je Runde, lila
Eule), ein vorgerechnetes Beispiel „So geht es“ vor der ersten Aufgabe (`beispiel=1`) und keine
automatische Sprachausgabe im Klassenzimmer (`leise=1`; der Lautsprecherknopf bleibt). `profil:` im
Frontmatter überschreibt das Profil. Die Einstiegsseite hat dazu den Schalter „Leicht üben“ (Standard an,
im Gerät gemerkt); aus heißt Profil S und kein Beispiel.

Die Einstiegsseite gruppiert nach Nummer und Stufe, wenn der Titel so beginnt:

```
Nr. 7 ★ Als Potenz schreiben        # Start
Nr. 7 ★★ Potenzen vergleichen       # Weiter, wenn es klappt
```

Je Nummer entsteht eine Karte mit „Start“ (★) und „Weiter“ (★★). Zu jeder Nummer lohnt sich ein
leichter Einstieg: für jede App gibt es meist eine Stufe 1 mit kleinen Zahlen.

Konkrete Rückmeldung beim ersten Fehler: `check()` einer App kann `tip` zurückgeben (ein kurzer Satz,
der den erkannten Fehler benennt); die Eule sagt ihn statt „Schau noch einmal genau hin“.

## Selbstdiagnose online eintragen

- Ein Selbstdiagnosebogen (Dateiname mit `selbstdiagnose`, ohne Lösung, oder `diagnose: true` im
  Frontmatter) bekommt im Manifest seine Nummern: `material[].diagnose = [{nr, text, …}]`. Gelesen
  werden die Tabellenzeilen `| 3 | … Ich-kann-Satz | Beispielaufgabe |` oder, wenn es keine gibt, die
  Überschriften `## 3 Thema` mit den Ich-kann-Sätzen aus `::: {.kompetenz}`. Klausuren bekommen das nie.
- Liegt neben dem Bogen `<bogen>.test.yaml`, entsteht daraus ein Kompetenztest. Jede Bogennummer braucht
  einen Eintrag und jede Ich-kann-Aussage eine Aufgabe; fehlende Angaben brechen den Bau ab. Die YAML-Datei
  ist Teil der Veröffentlichungsrevision. Format und Beispiele: `docs/kompetenztest.md` in `classroom_core`.
- Die Einstiegsseite zeigt dazu die Karte „Ergebnisse eintragen“: je Nummer „Kann ich“ oder
  „Übe ich“. Danach steht oben „Das rechnest du: Nr. 3, Nr. 9“ (Sprung zur Nummer; gestrichelt,
  wenn es nur das Arbeitsblatt gibt), und die Nummern-Karten tragen „Das rechnest du“ bzw.
  „Kann ich“. Gespeichert wie die Häkchen: Klassencode im Gerät (`om-diagnose:v1`), Schülercode
  im UserStorage (key `diagnose`).
- QR-Code auf dem Bogen: `/?diagnose=1` öffnet nach der Code-Eingabe direkt die Eingabe.
- Klausurvorbereitung: Liegt der Bogen in einer Einheit mit Klausur-Einsatz (Klassenarbeit mit Datum
  in `einheit.yaml`), gilt die Frist (`due`) der Stunde bis zum Vortag der Klausur. Auf der
  Einstiegsseite ist „Heute dran“ dann diese Stunde (fällige Stunden mit Bogen gehen vor); solange
  nichts eingetragen ist, führt der große Knopf zuerst zu „Selbstdiagnose eintragen“.
- Die Stufen der Übungen erscheinen auf der Einstiegsseite als Figuren in derselben Farbe wie auf
  den Workout-Blättern (grün Grundwissen, orange weiter, rot knifflig).
