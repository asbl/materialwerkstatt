# Klausur- und Arbeitsblatt-Syntax

Markdown ist die Autorensprache. Pandoc bereitet die `.qmd`-Quellen auf und setzt sie
nach LaTeX beziehungsweise Typst, daraus entsteht das PDF;
`src/support/filters/exam.lua` uebersetzt semantische Markdown-Divs wie `aufgabe`, `teil`
und `kasten` in LaTeX-Kommandos aus `src/support/templates/exam-header.tex`. Die
LaTeX-Grundstruktur liegt in `src/support/templates/latex-template.tex`.

Neues Material schreibt rohes LaTeX/Typst (`{=latex}`/`{=typst}`-Rohbloecke,
eigene `\newcommand`/`\newenvironment`, `\begin{tikzpicture}`, `\input{...}`)
grundsaetzlich nicht direkt, sondern nutzt vorhandene Shortcuts oder erweitert
`src/support/filters/exam.lua` um einen neuen. `src/tests/test_no_raw_latex_shortcuts.py`
prueft das automatisiert gegen eine Basislinie bestehender Ausnahmen (die
Basislinie liegt wegen der privaten Pfade in `unterricht/.raw-latex-baseline.json`,
nicht in diesem Repo); ein KI-Agent, der auf diese Warnung stoesst, soll einen
bestehenden Shortcut verwenden oder in `exam.lua` einen neuen bauen bzw. einen
bestehenden erweitern (z. B. `farben=`/`kommentar=` bei `[Modell rechenstrich]`),
statt die Stelle unveraendert zu lassen. Wichtige Lektion dabei: Markdown-Shortcuts
werden innerhalb von `{}`-Argumenten eigener LaTeX-Makros oder in rohen
`\begin{...}...\end{...}`-Umgebungen von Pandoc nicht verarbeitet (als unveraendertes
Rohmaterial durchgereicht) -- solche Stellen muessen auf Pandoc-native Konstrukte
(`:::`-Divs, Markdown-Listen/-Tabellen) umgestellt werden, damit ein Shortcut darin
wirkt.

### LaTeX-Befehl oder Shortcut?

Auch die kurzen LaTeX-Befehle gehoeren nicht ins Material, sondern ihr Shortcut:

| Statt | Shortcut | Anmerkung |
|---|---|---|
| `\vspace{2mm}`, `\vskip` | `[abstand 2mm]` | eigene Zeile mit Leerzeile davor und danach |
| `\newpage`, `\clearpage`, `\pagebreak` | `[Seitenumbruch]` | braucht `exam-header.tex` im Dokument |
| `\platz[2cm]`, `\blank[2cm]`, `\smallblank`, `\checkline` | `[Platz 2cm]`, `[Antwortlinie 2cm]`, `[Antwortlinie]` (füllend) | |
| `\workbox{2cm}`, `\antwortkasten{2cm}` | `[Antwortkasten: 2cm]` | |
| `\tasknum{1}` | Markdown-Nummerierung oder `**1)**` | kein eigener Shortcut |
| `\lernbox`, `\hinweisbox`, `\beispielbox`, `\denkbox`, `\fehlerbox`, `\algobox`, `\loesungsbox` | `[Tippbox]`, `[Infobox]`, `[Warnbox]`, `[Lösung: ...]` | jeweils mit `[/Tippbox]` usw. geschlossen |
| `\begin{tabular}`, `tabularx`, `longtable` | Markdown-Tabelle, `[Eingabetabelle]`, `[Rechengitter ...]` | |
| `\importbild{…}{…}{…}{…}{pfad}`, `\importtext` | `![Beschreibung](pfad){width=…}` | Positionsmakros des PDF-Imports |
| `\karte`, `\kv`, `\kr`, `\kartenzeile`, `\kreuz` | `[Karten …]` | |
| `\begin{mathedeckblatt}{…}{…}` | `[Mathe-Deckblatt] … [/Mathe-Deckblatt]` | |
| `\textbf{…}` | `**…**` | nur ausserhalb von LaTeX-Argumenten |

Shortcuts wirken ausschliesslich auf Blockebene: nicht in `{}`-Argumenten eigener
Makros und nicht in rohen `\begin{...}`-Umgebungen. Dort hilft nur der Umbau auf
Pandoc-native Konstrukte. Steht der Befehl mitten im Absatz, braucht der Marker eine
eigene Zeile mit Leerzeile davor und danach.

Prüfen und Basislinie pflegen (im Inhaltsordner ausführen):

```sh
inv check-shortcuts               # meldet neue Fundstellen gegen die Basislinie
inv check-shortcuts --basislinie  # nach bewusster Umstellung nachziehen
```

Der Git-pre-commit aus `inv konventionen-hook` ruft dieselbe Prüfung auf, sobald ein
Commit `.qmd`-Dateien enthält.

### Typst-Layouts migrieren

`inv check-shortcuts` meldet zusätzlich zur LaTeX-/Typst-Basislinie isolierte Typst-Blöcke,
für die es Markdown-Kürzel gibt. Die Regel `typst-shortcut` erscheint auch in
den Prüfhinweisen der Material-UI und ist kein Commit-Verbot.

```sh
inv shortcuts-migrieren --pfad unterricht/mathematik --probelauf
inv shortcuts-migrieren --pfad unterricht/mathematik/ab_beispiel.qmd
```

Der Probelauf listet Fundstellen ohne Rendern auf. Ohne `--probelauf` rendert der
Task Original und Vorschlag je Dokument getrennt und schreibt die Quelle nur bei
identischer Seitenzahl, Seitengröße, Textfolge und pixelgleichem Raster (144 dpi).
Bestehende PDFs werden nicht ersetzt. Fehler, offene Vorlagenentscheidungen und
Abweichungen lassen die betreffende Quelle unverändert und führen zu einem
Fehlerstatus. Die Vorlagenentscheidung ggf. zuerst mit `inv build` treffen.

Erkannt werden alleinstehende `#pagebreak()`-Blöcke, `#columns` mit zwei Spalten
und einem expliziten Umbruch, zweizellige `#grid`-Blöcke mit festen oder relativen
Breiten, zentrierte Blöcke mit Breite und `#merk` mit einfachem Titel. Die Inhalte
zwischen den Typst-Blöcken müssen Markdown sein. Freie Typst-Programme und
unvollständige Konstruktionen werden nicht auf Verdacht umgeschrieben.

### Fachliche Layouts

In Typst-Dokumenten umschließt `.loesungstitel` eine Lösungsüberschrift,
`.kontext` einen Kontextabschnitt (Vorlage mit `kontext`-Makro) und
`.bildausschnitt hoehe="35mm"` einen zentrierten, beschnittenen Bildbereich.
`.kurzloesungen` dreht zwei `.spalte`-Blöcke am Seitenende um 180 Grad.
Mit `$x^{\exponentenfeld}$` entsteht ein graues Feld für den Exponenten.
`$\num{0,25}x$` setzt ein Dezimalkomma ohne zusätzlichen Abstand.

`.wertetabelle kopfbreite="19mm" breite="12mm"` enthält eine einfache
Markdown-Tabelle. `.vielfachentabelle zeilenhoehe="6.7mm"` erwartet vier
Spalten und verwendet die Vorlagenfarbe `rule-gray`. Keine verbundenen Zellen,
Zwischenüberschriften oder Tabellenbeschriftungen verwenden.

In `.struktogramm` wird jeder Absatz zu einer Anweisung. In `.solange` ist
der erste Absatz der Schleifenkopf, danach folgen die Anweisungen. In `.wenn`
folgen auf die Bedingung die beiden Blöcke `.ja` und `.nein`. Diese dürfen
leer sein (Strich) oder weitere Schleifen und Verzweigungen enthalten.

```markdown
::::: {.struktogramm}
:::: {.wenn}
Ist die Liste leer?

::: {.ja}
Beenden
:::

::: {.nein}
Erstes Element lesen
:::
::::
:::::
```

Bei LaTeX mit Fördervorlage setzt `.foerdertabelle` eine Markdown-Tabelle
mit farbiger Kopfzeile und flexibler letzter Spalte. `.selbstcheck` enthält
genau die beiden Blöcke `.fragen` und `.ergebnisse`. Ein leerer Block
`.satzwechsel schriftgroesse="normal"` stellt die Standardschriftgröße wieder her.

### Aufgabengitter

Der Block `aufgabenraster` verteilt Listeneinträge zeilenweise auf gleich breite
Spalten. Jede Zelle kann Markdown, Formeln und Antwortfelder enthalten.
`spalten` hat den Standardwert 2. `spaltenabstand` und `zeilenabstand` stehen
standardmäßig auf 2 mm, `seitenabstand` auf 0 pt. Der Filter unterstützt Typst,
LaTeX und HTML. Bei LaTeX mit dem Paket `tabularx` wählt `layout="tabularx"`
flexible X-Spalten über die gesamte Zeilenbreite. Hier gelten die horizontalen
Abstände der Tabelle statt `spaltenabstand` und `seitenabstand`.

```markdown
::: {.aufgabenraster spalten="3" spaltenabstand="2mm" zeilenabstand="2.5mm"}
- $40 + 70 =$ [Antwortlinie 1.2cm]
- $130 - 60 =$ [Antwortlinie 1.2cm]
- $6 \cdot 7 =$ [Antwortlinie 1.2cm]
:::
```

Für Typst kann `breiten` statt `spalten` eine Liste positiver Breiten in `mm`,
`cm`, `pt` oder `fr` angeben. `ausrichtung="mitte"` zentriert die Zellen vertikal.

```markdown
::: {.aufgabenraster breiten="1fr,34mm" spaltenabstand="3mm" ausrichtung="mitte"}
- Lies die Nullstellen ab.
- [Koordinatensystem | x=-3..3 | y=-1..5 | funktionen=x^2]
:::
```

Bei `.spalten` legt `abstand="9mm"` den Typst-Spaltenabstand fest. `.asset-center`
akzeptiert `breite="42mm"` für einen zentrierten Block. `.merke titel="Potenz"`
verwendet das `merk`-Makro einer entsprechend ausgestatteten Typst-Vorlage.
Eingefrorene Filter älterer Vorlagen können neue Optionen noch nicht kennen.

`namenszeile: false` im YAML-Kopf blendet die Namenszeile auf den
Folgeseiten der LaTeX-Klausurvorlage aus.

### Lernkarten

`::: {.lernkarten}` erzeugt zweiseitige Lernkarten. Jede Listeneintrag hat die Form
`kennung | Kategorie | Vorderseite :: Rückseite`; Kennungen dürfen nur Buchstaben,
Ziffern und `_` enthalten. Vorder- und Rückseite dürfen Markdown, Formeln und
Absätze enthalten. `pro_zeile` (Standard 2) und `zeilen` (Standard 4) bestimmen
das Raster. Der Filter erzeugt die Kartenzeilen und -blätter sowie die
gespiegelten Rückseiten und Seitenumbrüche selbst.

```markdown
::: {.lernkarten titel="Mein Körper" pro_zeile="2" zeilen="4"}
- sk1 | Skelett | Wozu ist das Skelett da? :: Es ist das Gerüst des Körpers.
- ge1 | Gelenke | Was ist ein Gelenk? :: Eine Verbindung zwischen zwei Knochen.
:::
```

Für LaTeX müssen `kartev`, `karter`, `kartenzeile` und `kartenblatt` aus
`sachkunde-header.tex` geladen sein. Für Typst entsteht ein einfaches Raster mit
den Vorderseiten.

### Typst-Vorlage und Banner

Vorlagenanweisungen gehören nicht in den Inhalt, sondern in den YAML-Kopf.
`exam.lua` setzt daraus den Typst-Preamble zusammen:

```yaml
typst-vorlage: "assets/vorlage.typst"   # #import "...": *
typst-blatt: "eis"                       # #show: blatt.with("eis")
typst-banner: "eis"                      # #banner("eis")
typst-ueberschriften:                    # #show heading: ...
  schrift: heading-font
  groesse: 13pt
  oben: 14pt
  unten: 4pt
  farbe: primary
```

Weitere Banner im Dokument entstehen mit `[Banner tor]` oder
`[Banner tor | titelzeile=false]`. Für LaTeX erzeugen diese Angaben nichts.

Layout-Raster werden als `::: {.columns}`-Divs mit
`::: {.column width="..."}`-Kindern geschrieben.

### Zeichnungs-Katalog

Wiederkehrende Zeichnungen liegen als Typst-Assets unter
`src/support/templates/zeichnungen/<name>.typst` und werden über
`typst-zeichnungen: <name>` in den Preamble geladen. Die Aufrufe stehen als
Marker im Inhalt; `src/support/filters/zeichnungen.lua` übersetzt sie:

```markdown
[Zeichnung kopf | A]
[Zeichnung kopf | B | loesung]
[Zeichnung quadratzahlen | 121,144 | loesungen=144]
[Zeichnung kreuz | 3 | summe=408 | ·,30,4,12,360,48]
[Zeichnung lizenz]

[Zeichnung sprungfelder]
[Modell rechenstrich | ...]
[/Zeichnung]
```

Neue Zeichnung: Asset anlegen und in `zeichnungen.lua` einen Aufruf ergänzen.
Für LaTeX erzeugen die Marker nichts.

Die Typst-Helfer der Vorlagen stehen ebenfalls als Inline-Marker zur Verfügung:
`[Lücke 18mm]` → `#gap(18mm)`, `[Freiraum 4mm]` → `#h(4mm)`,
`[Linien 2]` → `#ruled(2)` und `[Zeilenumbruch]` → `#linebreak()`.
Verschachtelte Grids werden als `:::: {.columns}` mit `::: {.column width="…"}`
und `:::`/`::::` geschrieben; Tabellen als Markdown-Tabellen.

**Wichtig für bestehende Dokumente:** Solange ein QMD `template-release` angibt,
setzt der Build `MATERIAL_TEMPLATE_FILTER_DIR` auf die eingefrorenen Filter der
Version – neue Marker aus `exam.lua` wirken dort **nicht**. Vor der Umstellung
eines gepinnten Dokuments muss dessen Versionsbindung auf eine neue Freigabe
gehoben werden (`template-versions` bzw. `template-freigeben`); das bloße
Entfernen der Bindung kann umgekehrt ältere, nur im Snapshot vorhandene
Shortcuts wegbrechen lassen. Neue Shortcuts daher zuerst an unpinnenten oder
neu freigegebenen Dokumenten einsetzen.

### Selbsteinschätzung

`::: {.kompetenz stufe="1"}` umschließt eine Kann-Aussage mit Feldern zur
Selbsteinschätzung. `stufe` ist 1, 2 oder 3. Ein leerer
`::: {.kompetenz-legende}`-Block erklärt die Stufen. Ein
`::: {.uebungshinweis}`-Block nennt passendes Übungsmaterial. Jeder Block
endet mit `:::`.

Typst-Dokumente können `blockabstand`, `absatzabstand` und `zeilenabstand`
im YAML-Kopf festlegen, etwa `absatzabstand: 0.65em`. Die Angaben akzeptieren
mm, cm, pt und em. `schriftgroesse` und `formelgroesse` akzeptieren mm, cm
und pt. Ein leerer Block `::: {.satzwechsel absatzabstand="0.55em"}` mit
abschließendem `:::` ändert die Einstellungen an dieser Stelle im Dokument.

Klausuren koennen ohne Pandoc-`:::`-Bloecke geschrieben werden:

```markdown
[Deckblatt: Klausur · Informatik · E2 | Python · Einführungsphase 2 | Untertitel]
[Schuelerfelder]
[Bewertungsfelder: 54]

[Hinweise]
- Namen auf jede Seite schreiben

[/Hinweise]

[Notenspiegel]
[Seitenumbruch]

## Aufgabe 1: Code lesen [10 P]

### a) [6 P]

Rückgabewert: [Antwortlinie]

[Antwortkasten: 2.5cm]
```

Weitere Marker:

- `[Antwortlinie füllend]` erzeugt eine Antwortlinie über die volle verfügbare
  Breite; in Tabellenzellen füllt sie die Zelle (auch `[antwortlinie fuellend]`).
  Feste Breiten mit `[antwortlinie 1cm]` sind weiterhin möglich.
- `[Platz 1.5cm]` erzeugt ein kleines, hellgraues, randloses Antwortfeld
  (Füllfarbe `#eeeeee`, Höhe 0.45cm) zum Einsetzen eines Ergebnisses mitten im
  Fließtext, z. B. `$356+125=$[Platz 1cm]`. Ohne Breitenangabe (`[Platz]`) gilt
  1.5cm. Breiten in cm, mm oder pt, auch mit Dezimalkomma. Für ein größeres
  Rechenfeld über die volle Breite `[Antwortkasten: <Höhe>]` verwenden.
- `[Eingabetabelle] ... [/Eingabetabelle]` stellt Tabellen mit größerem
  Zellenrand für handschriftliche Eingaben dar. Mit Höhenangabe
  `[Eingabetabelle 1.2cm]` erhält jede Zeile diese Höhe (cm, mm oder pt,
  auch mit Dezimalkomma); der Zellinhalt sitzt unten, sodass über den
  Antwortlinien genug Schreibraum bleibt. In LaTeX wird die Höhe über
  `\extrarowheight` angenähert.
- `[Abstand 2mm]` fügt einen festen vertikalen Abstand ein (cm, mm oder pt),
  auch innerhalb verschachtelter Aufgaben- und Spaltenlayouts.
- `[Schülerfelder 1cm]` fügt über den Schülerfeldern zusätzlichen Platz ein.
  Der Abstand ist in cm frei wählbar (z. B. `0,5cm`); auch
  `[Schuelerfelder 1cm]` funktioniert. Ohne Maß bleibt das bisherige Layout erhalten.
- `[Code-Hinweis] ... [/Code-Hinweis]`
- `[Referenz] ... [/Referenz]`
- `[Infobox: Titel] ... [/Infobox]`, `[Warnbox: Titel] ... [/Warnbox]`,
  `[Tippbox: Titel] ... [/Tippbox]`: hervorgehobene Kästen mit farbigem
  Titel für Erklärungen, Warnungen und Tipps. Der Titel ist optional
  (`[Infobox]` nutzt den Standardtitel Info, Warnbox: Warnung, Tippbox: Tipp).
  Funktionieren mit Typst und LaTeX und stehen in der Material-UI unter
  **Shortcuts** bereit.
- `::: {.box farbe="blau"} ... :::` rahmt Inhalt in einem schlichten,
  farbigen Kasten ohne Titelleiste (Text beginnt meist mit `**Überschrift**`
  als erster Zeile). `farbe` ist `blau`, `tuerkis`, `orange` oder `lila`
  (Standard `blau`); für benannte Kästen mit Titelleiste stattdessen
  Infobox/Warnbox/Tippbox verwenden. Nützlich, um mehrere farblich
  unterschiedene Beispiele nebeneinander darzustellen (siehe `.spalten`
  unten). Funktioniert mit Typst und LaTeX.
- `::: {.spalten} ::: {.spalte} ... ::: ::: {.spalte} ... ::: :::` (auch
  `.columns`/`.column`) setzt beliebig viele Blöcke nebeneinander; optional
  `breite="38"` (Prozent) pro Spalte, Rest wird gleichmäßig verteilt. Jede
  Spalte darf mehrere Absätze/Blöcke enthalten (auch verschachtelte `.box`
  oder Bilder). Für reine Aufzählungen mit festen Spalten eignet sich
  stattdessen eingebautes `::: {layout-ncol="3"} a) ... b) ... :::`
  (fließt Listenpunkte gleichmäßig in N Spalten, kein eigener Shortcut nötig).
- `[Versionen]`, `[Version]`, `[Version]`, `[/Versionen]`
- `[Mini-AB] ... [/Mini-AB]` rendert den Inhalt zweimal auf eine A4-Seite,
  getrennt durch eine gepunktete Schnittlinie in der Seitenmitte. Innerhalb des
  Blocks schaltet das Layout auf kompakte Stile (kleinere Schrift, engere
  Überschriften, einzeilige Schülerfelder, reduzierte Tabellenabstände);
  Tabellen verlieren ihre Rahmenlinien, Antwortlinien erscheinen dezent grau,
  damit das Blatt ruhig bleibt. `[Eingabetabelle 0.6cm]` passt gut zu den
  halben Seitenhöhen. Für Blätter im Mini-Format gilt die Namenskonvention
  `ab_mini_...` (Namensregel für Blätter, die mehrfach je Seite gedruckt werden). Funktioniert mit Typst und LaTeX.

Mathe-Arbeiten koennen zusaetzlich diese Marker verwenden:

- `[Mathe-Deckblatt: Titel | Datum] ... [/Mathe-Deckblatt]`
- `[Notentabelle]`
- `[Rechengitter 0.5 | 15]` mit Kästchengröße in cm und Zeilenzahl
- `[Rechengitter 0.5 | 15 | 36]` mit optionaler Spaltenzahl
- `[Schreiblinien 2]` als eigener Absatz: zwei feine Linien über die volle Textbreite
  mit 8 mm Schreibabstand (1–30 Zeilen, ohne Zahl eine Zeile). Funktioniert mit
  Typst und LaTeX und ist in der Material-UI unter **Shortcuts** verfügbar.
- `[Beweistabelle] ... [/Beweistabelle]`

Einheitskreis-Aufgaben lassen sich ohne Bilddateien mit `[Einheitskreis 75]`
zeichnen. Der Winkel wird in Grad angegeben (auch negativ oder mit Dezimalpunkt/-komma).
Von 0 bis 90 Grad wird ein Viertelkreis gezeichnet, sonst ein Vollkreis.
Achsen, Winkelmarkierung und Punkt P werden automatisch erzeugt; die Koordinaten
bleiben zum Berechnen offen. Bei mehr als einer Umdrehung zeigt die Markierung
eine volle Umdrehung, die Beschriftung weiterhin den eingegebenen Winkel.
Fuer Teilaufgaben nebeneinander:

```markdown
::: {.abbildungen .list-abc}
[Einheitskreis 75]

[Einheitskreis 45]

[Einheitskreis 30]
:::
```

Die Material-UI bietet beide Varianten unter **Shortcuts** an.
Der LaTeX/PDF-Export dieser Zeichnungen benoetigt `rsvg-convert` (Paket `librsvg2-bin`);
Typst verwendet die erzeugten SVG-Zeichnungen direkt.

Geometrische Planfiguren werden mit `[Skizze typ | option=Beschriftung]` erzeugt.
Sie sind schematisch; Beschriftungen veraendern keine Laengen oder Winkel.
Die Ausgabe enthaelt keine berechneten Ergebnisse. Beispiele:

```markdown
::: {.abbildungen .list-abc}
[Skizze dreieck | form=recht-C | a=7 cm | beta=14°]

[Skizze dreieck | form=allgemein | b=8 cm | c=10 cm | alpha=50° | hoehe=ja]
:::

::: {.abbildungen cols=2}
[Skizze steigung | x=7,5 m | h=3,2 m | s=s | alpha=α]

[Skizze pyramide | a=10 cm | h=12 cm | s=s]

[Skizze quader | laenge=9 m | breite=12 m | h=8 m]
:::
```

Typen: `dreieck`, `steigung`, `pyramide`, `quader`. Dreiecksformen: `allgemein`
(Standard), `gleichschenklig`, `recht-A`, `recht-B`, `recht-C`, `stumpf-A`,
`stumpf-C`. Die Dreiecksseiten heissen standardmaessig `a`, `b`, `c` und liegen
gegenueber von `A`, `B`, `C`; `alpha`, `beta`, `gamma` beschriften optional die
Winkel. `hoehe=ja` zeichnet im allgemeinen oder gleichschenkligen Dreieck die
Hoehe auf `AB` samt Fusspunkt `H` ein. Leere Werte blenden eine Beschriftung aus.
Die Material-UI bietet die vier Skizzentypen ebenfalls unter **Shortcuts** an.

Dreiecke lassen sich mit `drehung=150` gegen den Uhrzeigersinn drehen;
Beschriftungen bleiben dabei aufrecht. `A=D | B=F | C=E` benennt die Ecken um,
`a=d | b=f | c=e` die jeweils gegenüberliegenden Seiten. `markiert=a,c,beta`
hebt Seiten und Winkel farbig und mit kräftigerer Linie hervor. Winkelmarkierungen
ohne eigene Beschriftung erhalten automatisch α, β bzw. γ.

```markdown
[Skizze dreieck | form=allgemein | drehung=150 | beta=β | markiert=a,c,beta]

[Skizze dreieck | form=allgemein | drehung=30 | hoehe=ja | h=h]
```

Bei Pyramiden markiert `alpha=φ` den Winkel zwischen Seitenkante und ihrer
Projektion in die Grundfläche.

Für verständnisorientierte Arithmetik-Aufgaben gibt es außerdem
`[Modell rechenstrich | knoten=3987,4000,4002 | spruenge=+?,+?]`,
`[Modell punktefeld | zeilen=4 | spalten=6]` und
`[Modell flaeche | oben=20,6 | links=10,4]`.
Diese Shortcuts funktionieren mit Typst und LaTeX und stehen in der Material-UI
bereit. Beispiele und Optionen: [Arithmetik-Modelle](../src/support/ARITHMETIK-MODELLE.md).

### Hautfarbe von Dialogfiguren

Die Hautfarbe lässt sich pro `dialogbeitrag` unabhängig von Frisur, Haar- und Akzentfarbe einstellen, z. B.:

```markdown
:::: {.schuelerdialog layout="kompakt"}
::: {.dialogbeitrag name="Mia" figur="zopf" haarfarbe="#d9b34a" hautfarbe="#ffe1bd" farbe="#498532"}
Ich erkläre meinen Weg.
:::
::::
```

`hautfarbe` erwartet einen sechsstelligen Hex-Farbcode. Ohne Angabe gilt die bisherige Vorgabe der Figur. Im Editor bietet „Schülerdialog: eigene Figurenfarben“ ein Hautfarbenfeld pro Person. Die Einstellung gilt für normales und kompaktes Layout sowie den LaTeX-Export.

### Mini-AB mit Diagnosekarten und kombinierter Auswertung

Mit `mini-diagnose: true` im YAML-Kopf und `worksheet-mini.typst` als Template
steht ein Diagnose-Layout zur Verfügung. Inhalte bleiben Markdown; die Gestaltung
liegt in `worksheet-mini-diagnose-layout.typst`. Die Material-UI bietet beide
Bausteine unter **Shortcuts** an.

```markdown
[Mini-AB]

# Mein Check

::: {.mini-karte nummer="1" titel="Einmaleins" hoehe="34mm"}
$7\cdot8=$ [Antwortlinie 12mm]
:::

[/Mini-AB]
```

Mehrere Karten werden mit dem vorhandenen `.columns`-/`.column`-Shortcut
nebeneinander angeordnet. `hoehe` ist eine feste Kartenhöhe von 20 bis 120 mm;
bei übervollen Karten Inhalte reduzieren oder Höhe anpassen. Die Kopfzeile
enthält Nummer, Titel und die Einschätzung S / ? / H.

```markdown
::: {.mini-auswertung}
| Nr. | Lösung | Heftaufgaben |
|---|---|---|
| 1 | $7\cdot8=56$<br>Vergleiche deinen Weg. | ☐ S. 45, Nr. 5 |
:::
```

Die Auswertung benötigt genau eine Tabelle mit drei Spalten, Kopf und mindestens
einer Inhaltszeile. `<br>` erzeugt einen Zeilenumbruch innerhalb einer Zelle.
Die Tabelle verwendet die ganze Mini-AB-Breite und lesbare 10,5-Punkt-Schrift.
Typst rendert das Diagnose-Layout; LaTeX erhält die Markdown-Inhalte ohne die
speziellen Diagnose-Rahmen. Punktefeld, Malkreuz, Rechengitter, Schreiblinien,
Antwortlinien und Abstände verwenden weiterhin die bestehenden Shortcuts.
