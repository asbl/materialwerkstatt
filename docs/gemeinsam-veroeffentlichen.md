# Übungen und öffentliche Arbeitsblätter

Classroom verwaltet die Inhalte als Releases. Die Materialdomain nimmt Klassenpakete entgegen und zeigt die zugeordnete Ansicht. Die Ansicht kann auf einem älteren Stand bleiben. Ein Auftrag für eine Lerngruppe entsteht erst in Classroom.

## Verbindung

`OM_PUBLISH_URL` bezeichnet die HTTPS-Basisadresse der Materialdomain. `OM_PUBLISH_KEY` ist der Materialschlüssel. Die Werkstatt liest das Schema-1-Manifest mit authentifiziertem GET auf `/api/publish?klasse=klasse-NN`. Der Header `X-Material-Previous` muss zum Manifest passen. Nur HTTP 404 mit dem Wert `-` bezeichnet eine neue Klasse. Die Werkstatt sendet das geprüfte ZIP per PUT mit derselben Revision. Classroom erzeugt daraus einen Release. Die Klasse muss dafür auf dem Server freigeschaltet sein.

Die Online-Ansicht der Werkstatt kann eine neue Klasse erstmals veröffentlichen. Das folgende Werkzeug ergänzt einen vorhandenen Bestand. Es benötigt ein Klassen-ZIP mit exakt dem aktuellen Manifest. Ein abweichender Stand erfordert zuerst einen Abgleich mit dem aktuellen Release. Das separate rsync-Ziel unterstützt ausschließlich eigenständige Dateibestände.

## Ablauf

Im Inhaltsordner mit der Material-UI-Pythonumgebung ausführen. Die Variablen `OM_SERVER_DIR`, `MATERIAL_LERNAPPS_DIR` und `OM_MATHE_APPS` verweisen auf das Online-Repository, den Mathe-Container und die App-Quellen. Für `--bestand` genügt davon `OM_SERVER_DIR`. Die Serverumgebung benötigt classroom_core und classroom_frontend. Zwei benachbarte Quellordner werden automatisch erkannt. Dazu kommen die vorhandenen Publish-Einstellungen der Materialwerkstatt. Der Server-Checkout benötigt seine Python-Umgebung, Playwright, den direkten App-Katalog und das zum Live-Manifest passende Klassen-ZIP.

```sh
python -m material_ui.plugins.online.gemeinsam "unterricht/mathematik/klasse-05/thema/einheit"
python -m material_ui.plugins.online.gemeinsam --publish "unterricht/mathematik/klasse-05/thema/einheit"
python -m material_ui.plugins.online.gemeinsam --verify "unterricht/mathematik/klasse-05/thema/einheit"
python -m material_ui.plugins.online.gemeinsam --bestand klasse-12 --publish
```

Der erste Aufruf prüft ohne Upload. Mehrere Ordner aus verschiedenen Klassen sind möglich. Bei mehreren Terminen wählt `--datum 2026-09-14` den Einsatz. Optional filtert `--lerngruppe 5a` die Arbeitsblätter lokal. Bei Mehrdeutigkeit zeigt das Werkzeug die möglichen Termine. Ein Lauf verarbeitet je Klasse eine Einheit und ein Datum. Die Übungen gelten für die gewählte Stunde. Alle Gruppen desselben Tages teilen sich in Classroom eine Stunde. Die Auswahl beschränkt keine Zugriffsrechte. Bereits enthaltene Materialien bleiben erhalten. Mehrfach verwendete PDFs werden für alle Verweise aktualisiert. Die Übungen stehen in `online_uebungen.yaml`. Die Liste `arbeitsblaetter` wählt zusätzlich eingesetzte, fertige, frei lizenzierte und mit `online: true` freigegebene Blätter aus.

```yaml
arbeitsblaetter: [ab_beispiel.qmd]
sets:
  - id: teiler-erkennen-1
    app: c14_teilbarkeit
    titel: Teiler erkennen
    titel_alt: Teilbarkeit ohne Rest prüfen
    thema_alt: Teiler
    vorgabe: {modi: [teilt], stufe: 1, profil: F, runde: 6}
```

Stabile IDs aktualisieren einen Eintrag. Bestehende andere Einträge bleiben erhalten. Entfernen aus der Liste zieht eine Veröffentlichung nicht zurück. `--bestand` aktualisiert die öffentlichen PDFs einer Klasse ohne neue Übungen. Alle Pakete durchlaufen vor dem ersten Upload den Paket- und Browsertest. Der Upload prüft den bisherigen Manifest-Hash. Klassen werden nacheinander übertragen. Bei einem Fehler bleiben bereits aktualisierte Klassen online. Die vorige Fassung liegt lokal als `klasse-NN.vorher.zip` vor.

## Prüfung

`--verify` vergleicht die lokalen PDF-Dateien und ihre Zuordnung mit den Prüfsummen im Release. Für Übungen prüft es Set, Titel, URL, Pflichtstatus und die aus der App-Datei berechnete Version. Die Prüfung deckt den gespeicherten Release ab. Die Sichtbarkeit in einer bestimmten Ansicht und die Anmeldung von Lernenden sind getrennt zu prüfen. Alte ZIPs ohne PDF-Prüfsumme erhalten diese beim Paketbau. Vor einer erneuten Veröffentlichung lässt sich ein fehlender Online-Hash nicht bestätigen.

Bei explizit gewählten Arbeitsblättern wird auch eine bereits enthaltene Standard-PDF aus dem aktuellen Build erneuert. `--bestand` prüft dafür die freien Quellen der gesamten Klasse. Fehlt eine aktuelle Fassung oder die Freigabe, bricht der Lauf ab. Gesondert bereinigtes Fremdmaterial bleibt unverändert.

## Neutrale Ausgaben

`inv vorschau --neutral -s PFAD.qmd` rendert die öffentliche Fassung zur Ansicht. Die Druckfassung bleibt unter `build/pdf`, die öffentliche Kopie liegt unter `build/neutral`. Für Typst-Vorlagen im privaten Bereich werden Bildaufrufe der Vorlage und ihrer Partials beim Rendern ausgeblendet. Layout, fachlicher Titel und Bilder im Aufgabeninhalt bleiben erhalten. Das gilt auch für eingefrorene Releases. Die Originalvorlage wird nicht geändert.

Für zusätzliche Textmarken und gezeichnete Logos enthält `src/support/_local/publication-assets.json` Regeln je Vorlagen- oder Partialdatei. `remove` entfernt feste Textmarken, `hide_functions` schaltet benannte Dekorfunktionen ab, `replace` setzt neutrale Alternativen ein. `keep_heading_font` erhält die Schrift bei kritischen Umbrüchen. Die öffentliche Ausgabe verwendet diese Regeln im Online-Paket, beim Lernstandsexport und bei Förder-PDFs. Fehler beim Rendern brechen den Export ab.

Fachlich notwendige Bilder, Figuren und Texte im Inhalt sind einzeln zu prüfen. Für eine Alternative im Dokument `public-variant: true` setzen und in Typst mit `sys.inputs.at("publication", default: "print") == "public"` zwischen beiden Ausgaben wählen. Die Lizenzfreigabe bleibt erforderlich. Extern erstellte Dateien und manuelle Uploads werden nicht automatisch geprüft.

## Vertrag mit dem Server

Welche Felder ein Materialeintrag im Klassenmanifest haben darf, einschließlich der geplanten Felder `html`, `deck` und `quelle` für gerenderte qmd und präsentierbare Folien, beschreibt `docs/material-artefakte.md` im Repository online-material. Gerendert wird nur hier mit `material_core`. Classroom prüft das Paket und verwaltet die Artefakte pro Release.
