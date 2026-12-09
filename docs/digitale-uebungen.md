# Digitale Übungen an Arbeitsblättern

Stand: 2026-12-09. Lernapps aus `mathe-lernapps` werden über die Materialwerkstatt an Arbeitsblätter
gehängt und mit der Ansicht „Online“ auf material.it-teaching.de veröffentlicht. Es gibt keine
eigene Ansicht dafür: die Angabe steht im Arbeitsblatt, die Vorschau in „Online“ zeigt das Ergebnis.

## Eine Übung anhängen

Im Frontmatter des Arbeitsblatts (das Blatt braucht `online: true`):

```yaml
online: true
lizenz: eigen
uebungen:
  - app: c8_punktefeld          # Ordner in mathe-lernapps/apps/ oder Kennung (c8)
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
  Ordner der Lernapps: `MATERIAL_LERNAPPS_DIR`, sonst `../mathe-lernapps` neben dem Werkzeugrepo.
- `online`: nimmt Übungen, Lösungen und PDFs ins Manifest auf.

## Lösungen und Klausuren

- Eine Lösung geht mit, wenn das Arbeitsblatt sie mit `loesung:` nennt und die Lösungsdatei selbst
  `online: true` trägt.
- Klausuren gehen nie online: Dateien, die die Materialwerkstatt als Klausur erkennt oder die nach
  Klausur/Klassenarbeit heißen, sind gesperrt, auch mit `online: true`. Material aus einem
  Klausurordner (Selbstdiagnose, Stationen) braucht `kind: Arbeitsblatt` und `online: true`.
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

Einbinden im Arbeitsblatt: `![](assets/qr/nr-5.svg){width=13mm}`. Der Encoder ist die
Python-Fassung von `core/qr.js` aus mathe-lernapps und erzeugt Modul für Modul dasselbe Bild.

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
