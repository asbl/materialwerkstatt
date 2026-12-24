# Digitale Übungen an Arbeitsblättern

Lernapps aus `mathe-apps-apps` werden über die Materialwerkstatt an Arbeitsblätter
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
    profil: F                   # optional: F, S, Fuchs (sonst das leichteste, das der Modus anbietet)
    runde: 8                    # optional: Aufgaben je Runde (3–30)
  - c8_punktefeld/ergaenzen/1   # Kurzform app/modus/stufe
```

Die Übung erscheint in der Stunde, in der das Arbeitsblatt erscheint (gleiche Regeln: Einsatz
vorbei oder `vorab: true`, Häkchen gesetzt). Innerhalb der Stunde sind die Übungen natürlich nach
Titel sortiert, Titel wie „Nr. 2: …“ ordnen sich also nach der Nummer. Im Zeitstrahl stehen sie
gruppiert nach ihrem Arbeitsblatt (Manifestfeld `gruppe`); die Gruppen folgen ihrer kleinsten Nummer. Ungültige Angaben (unbekannte App, Modus oder Stufe,
ein Profil, in dem es den Modus nicht gibt, App nicht gebaut) stehen in der Vorschau unter „Übung wird nicht veröffentlicht“.

Beim Bauen kopiert das Plugin die App-Datei nach `build/online/<klasse>/apps/`. Der Link im
Zeitstrahl lautet `/<klasse>/apps/<app>.html?modus=…&stufe=…&lock=1&embed=1&set=…&stunde=…`;
der Zeitstrahl hängt den Schülercode als `#code=` an, die App meldet jeden Versuch an
`/api/events`. Im Lehrkraftbereich stehen je Code die Sets mit Fehlertypen.

## Plugins

- `uebungen` (eingebaut, ohne Oberfläche): Katalog der Lernapps, Prüfung der Angaben, Adressen.
  Der Katalog liest die Manifeste aus dem Apps-Submodul des Containers
  (`apps/grundschule/apps/` und `apps/sek/apps/`) und die gebauten HTML-Dateien aus `dist/`.
  Die Materialwerkstatt lädt Mathe und Informatik gemeinsam. Die Sammlungen werden über
  `MATERIAL_LERNAPPS_DIR` (Mathe-Container) und `MATERIAL_INFORMATIK_LERNAPPS_DIR` (Informatik-Container)
  angegeben — unabhängig davon, wo die Repositories auf dem Dateisystem liegen. Ohne diese Variablen
  stehen keine digitalen Übungen zur Verfügung.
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

Die Werkstatt überträgt Apps und PDFs gemeinsam als [Classroom-Release](gemeinsam-veroeffentlichen.md).
Die App-Pfade im Manifest dienen der Zuordnung im Paket. Classroom stellt die Übungen über die Lernansicht bereit.

## QR-Codes auf dem Arbeitsblatt

Verlinke die Startseite der Materialdomain ohne Zugangscode. Nach der Anmeldung wählen die
Lernenden die Übung im Zeitstrahl. Die frühere Vorauswahl über `?uebung=` ist dort nicht verfügbar.

Die QR-Codes sind SVG-Bilder, damit sie mit jeder Vorlagenversion funktionieren (freigegebene
Vorlagen frieren ihre Lua-Filter ein). Erzeugen, ohne Netz und ohne Fremdbibliothek:

```sh
python -m material_ui.plugins.uebungen.qr "https://<server>/" assets/qr/nr-5.svg
```

Einbinden im Arbeitsblatt: `![](assets/qr/nr-5.svg){width=13mm}`. In den Workouts steht der Code neben
seinem Abschnitt (Abschnitt in einer Spalte mit 87 %, rechts eine schmale Spalte mit Code und „Nr. 5“), und
die Überschrift trägt dieselbe Nummer wie der Selbstdiagnosebogen (`## 5 Nachbaraufgaben`). In Lösungen
Ergebnisse mit Abstand (`$\qquad$`) trennen, nicht mit „·“ – das liest sich wie ein Malpunkt. Der Encoder ist die
Python-Fassung von `core/qr.js` der Mathe-Engine (`mathe-apps-container`, `engines/grundschule`) und erzeugt Modul für Modul dasselbe Bild.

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

## Kopfübungen

Liegt neben einem Arbeitsblatt `ab_mini_kopfuebung.qmd` die Datei `ab_mini_kopfuebung.test.yaml`, entsteht daraus
beim Paketbau ein Kompetenztest in derselben Stunde. Jede Aufgabe erscheint einzeln und wird sofort ausgewertet.

```yaml
titel: "Kopfübung: Ganzzahlige Exponenten"
thema: Potenzen                 # optional
aufgaben:
  - id: potenz-negativ          # Fertigkeit, auf allen Blättern gleich, höchstens 32 Zeichen
    titel: Negative Exponenten  # Überschrift, verrät die Lösung nicht
    ueben: {app: c11_potenzrechnung, modus: negativ, stufe: 1}   # optional: Übung nach einem Fehler
    typ: eingabe
    text: Berechne.
    felder: [{vor: "{{a}} =", loesung: "{{e}}"}]
    varianten: [{a: "2^{-3}", e: "1/8"}, {a: "3^{-2}", e: "1/9"}]
```

- Zuerst die Fassungen der Gruppen A und B, dann weitere. Für regelmäßiges Training mindestens 6 je Aufgabe.
- `id` nie umbenennen und nicht für eine andere Fertigkeit wiederverwenden.
- `ueben` zeigt Classroom nach einem Fehler als „Das übst du hier“. Nötig ist ein `classroom_core`, dessen Testformat
  `ueben` kennt; ältere Server lehnen das Paket ab. Die App muss im App-Katalog von Classroom stehen.
- „Schreibe 0,75 als Bruch“ braucht `art: term`, sonst gilt auch 0,75 als richtig.
- Aufgabentypen und Feldarten: `docs/kompetenztest.md` in `classroom_core`. `inv paketcheck` prüft jede Variante.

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
