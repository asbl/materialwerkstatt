# Druckempfehlung: eine Seite, lange/kurze Seite

Ziel: Fehldrucke vermeiden, indem die Bindung aus dem Material abgeleitet und – wo
möglich – automatisch voreingestellt wird. Umgesetzt in drei Schichten:

| Schicht | Was passiert |
|---|---|
| Build | Jedes erzeugte PDF bekommt die Viewer-Preference `/Duplex` (PDF-Standard). Druckdialoge, die PDF-Einstellungen übernehmen, sind damit voreingestellt. |
| Material-UI | „PDF drucken“ zeigt vor dem Dialog die Empfehlung als Status an und reicht sie an Plugin-Druckwege sowie `material:print-started` weiter (`/api/print-empfehlung?path=…`). |
| `drucker`-Plugin | Der Dialog wählt die empfohlene Bindung vor. Drucker, Exemplare und Bindung sind änderbar. Erst „Drucken“ sendet den gewählten `sides`-Wert an CUPS. Bei Fehlern bleibt der Dialog offen. „Browserdialog …“ ist eine manuelle Alternative. |

## Entscheidungsregeln

Die Empfehlung liegt in `src/material_core/print_empfehlung.py` und wird von allen
drei Schichten gemeinsam genutzt:

1. **Explizite Vorgabe im Frontmatter** hat immer Vorrang:
   `print: kurz`, `print: lang`, `print: einseitig` (auch `one-sided`,
   `duplex: false`, `two-sided-long-edge` usw.).
2. **Folien/Decks** (`kind: Folien`, Präsentationsvorlagen) → **einseitig**, damit
   nichts durchscheint.
3. **Nur eine Seite** → **einseitig** (Duplex wäre wirkungslos).
4. **Gemischte Seitenformate** → **einseitig** (sicherste Wahl).
5. **Querformat** → **an der kurzen Seite**, **Hochformat** → **an der langen Seite**.
   Quadratische Seiten gelten wie Hochformat.

Das Ergebnis enthält `modus`, `label`, `grund`, `quelle`, `ausrichtung`, `seiten`
sowie die Zielwerte `pdfDuplex` und `cupsSides`. Bei der Build-Nachbearbeitung wird
der Modus best effort gesetzt – ein Problem dabei lässt den Build nicht scheitern.

## Exemplare und Papierbedarf

Bei entsperrtem Schülerdaten-Plugin nutzt der Dialog die Gruppengrößen, keine Namenslisten.
Er gleicht Fach und Klassenstufe im Materialpfad mit den Lerngruppen ab und berücksichtigt
zuerst die Einsätze des Materials, dann die der Einheit und zuletzt die Kalenderzuordnung
des aktuellen Schuljahres. Nur bei eindeutigem Treffer setzt er die
Exemplare automatisch. Die Lerngruppe und die Zahl lassen sich ändern. Ohne Zuordnung
bleibt es bei einem Exemplar. Bei `ab_mini_` werden zwei Arbeitsblätter pro Exemplar
angenommen. Der Papierbedarf rundet bei Duplex für jedes Exemplar separat auf.

## Browser-Grenze

Der Browser-Druckdialog lässt sich per JavaScript **nicht** voreinstellen. Deshalb
bleibt dort nur der Hinweis; die tatsächliche Auswahl übernimmt entweder die
PDF-Viewer-Preference (wenn der Viewer sie beachtet) oder der CUPS-Druckweg des
Plugins. Ohne Plugin und ohne CUPS stellt der Benutzer die Optionen selbst um.
