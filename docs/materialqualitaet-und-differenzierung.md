# Materialqualität und Differenzierung

## Nach einer Stunde Rückmeldung speichern

In der Unterrichtseinheit beim Material **Einsatz eintragen** oder den angezeigten Einsatz öffnen. Einen früheren Eintrag anklicken oder Datum und Lerngruppe wählen. Status und Rückmeldung eintragen, bei Bedarf **Überarbeitung vormerken** aktivieren und **Einsatz speichern** wählen.

Die Rückmeldung gehört genau zu diesem Material, Datum und dieser Lerngruppe. Eine geerbte Notiz der Einheit bleibt getrennt. Beim nächsten Öffnen erscheint die letzte Rückmeldung aus einem bereits erfolgten Einsatz mit Status „verwendet“. Um einen Überarbeitungswunsch zu erledigen, beim betreffenden Einsatz den Haken entfernen und speichern. Bei einem Versionskonflikt zuerst die Einheit neu laden und die Änderungen abgleichen.

## Material wiederfinden

In der Volltextsuche lassen sich **Einsatz** und **Kompetenz** auch ohne Suchwort kombinieren. Die Kompetenz-ID vollständig eingeben, etwa `M5-Teilbarkeit`. Die Treffer unterscheiden Kompetenzen aus der QMD und aus verknüpften Einheiten.

- **Überarbeiten** findet Material mit mindestens einer offenen Vormerkung.
- **Nicht verwendet** bezeichnet ausdrücklich so markierte Materialien. **Ohne Angabe** findet Materialien ohne erfassten Status oder Vormerkung.
- Ein Material kann sowohl für einen Termin verwendet als auch für einen weiteren geplant sein. Ein allgemeines Plandatum der Einheit allein zählt noch nicht als Materialeinsatz.

**Weitere laden** ruft die nächsten 50 Treffer ab. Bei den Einsatz- und Kompetenzfiltern bleiben externe Suchanbieter ohne Einheitsdaten außen vor.

## Layout und Vorlagen prüfen

Die Layoutprüfung meldet eine vermutlich leere letzte Seite und verlinkt auf die Seite im PDF. Wiederholte Kopf- und Fußzeilen mit wechselnden Seitenzahlen können dabei ignoriert werden. Zeichnungen, Bilder und Formularfelder zählen als Inhalt. Eine absichtliche Leerseite für den Duplexdruck kann daher eine Warnung auslösen.

Unter **Template ändern → Template bearbeiten → PDF-Vorschau** wird der aktuelle Editorinhalt mit der bisherigen Vorlage und mit dem Entwurf gerendert. Die geänderten Seiten aufklappen, um beide Fassungen zu vergleichen. Auch neue oder entfallene Seiten werden angezeigt. Der Vergleich berücksichtigt Text, Seitenformat und gerastertes Seitenbild. Die Vorschau gibt keine Vorlagenversion frei.

## Drei Niveaus mit passenden Lösungen erstellen

Die [Beispieldatei zur Teilbarkeit](beispiele/ab_teilbarkeit.qmd) zeigt eine vollständige QMD. Im Editor **Template ändern → Arbeitsblattvarianten → Sechs PDFs erstellen** öffnen. Für Basis, Standard und Erweiterung entsteht jeweils ein Arbeitsblatt und eine Fassung mit Lösungen. Die Vorschauen verwenden den aktuellen Editorstand und bleiben lokal. Der normale Build erzeugt die Standardfassung ohne markierte Musterantworten.

```markdown
::: {.hilfe variante="basis"}
Teile zuerst durch zwei.
:::

:::: {#extra .variantenaufgabe variante="erweiterung"}
Ist jede durch vier teilbare Zahl auch durch zwei teilbar?

::: {.musterantwort}
Ja. Jede Vierergruppe lässt sich in zwei Zweiergruppen teilen.
:::
::::
```

Ohne `variante` erscheint ein Block auf allen Niveaus. Zulässig sind `basis`, `standard` und `erweiterung`. Jede `.variantenaufgabe` braucht eine eindeutige ID und genau eine direkt verschachtelte `.musterantwort`. Die äußere Begrenzung mit vier Doppelpunkten hält Aufgabe und Antwort zusammen. Frei geschriebener Lösungstext außerhalb einer Musterantwort bleibt sichtbar. Vor Weitergabe die Schülerfassung prüfen und die QMD mit den Antworten privat halten.

## Reproduzierbare Teilbarkeitsaufgaben

Im YAML-Kopf der QMD die Generatorparameter ergänzen.

```yaml
teilbarkeit: {version: 1, startwert: 10, anzahl: 6, bis: 60, stufe: 1}
```

Im Arbeitsblatt den Aufgabenblock an der gewünschten Stelle einsetzen.

```markdown
::: {#teiler .teilbarkeit}
:::
```

Version 1 benötigt einen ganzzahligen Startwert. Möglich sind 1 bis 50 Aufgaben, eine Obergrenze von 10 bis 1000 und Teiler von 2 bis 5 auf Stufe 1 oder 2 bis 12 auf Stufe 2. Der Zahlenraum muss genug unterschiedliche Zahlenpaare enthalten. Gleiche Parameter liefern in allen Fassungen dieselben Aufgaben in gleicher Reihenfolge. Für eine neue Serie den Startwert ändern. Die Lösungen zeigen Quotient und Rest.

## Eine Stunde offline mitnehmen

1. Einheit speichern und aktuelle PDFs der Arbeitsblätter und Folien erstellen.
2. **Offline-Paket** öffnen, Ausgabe und bei Bedarf Termin wählen. Nach einem Wechsel die gewünschten Dateien einzeln anhaken.
3. **ZIP herunterladen**, vollständig entpacken und `index.html` öffnen. Den Ordner `material` daneben lassen.

Die **Schülerfassung** erfordert fertige, frei lizenzierte QMD-Materialien mit `online: true`. Der Export verwendet die öffentliche PDF-Fassung und schließt erkannte Lösungen aus. Die **Lehrkraftfassung** kann auch private Materialien und separat ausgewählte Lösungsdateien der Einheit enthalten. Sie ist nur für die Lehrkraft bestimmt.

Beide Pakete verzichten auf Klausuren, Entwürfe, Einsatznotizen und interaktive Apps. Die PDFs werden ohne Links und Anmerkungen übernommen. Die automatische Prüfung kann vertrauliche Angaben oder Lösungen in Bildern und Fließtext übersehen. Vor der Weitergabe alle ausgewählten Seiten ansehen und die Startseite ohne Netz auf dem Zielgerät testen.
