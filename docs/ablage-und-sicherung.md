# Ablage und Sicherung

Was versioniert wird, richtet sich nach einer Regel: **Text in Git, Ableitungen
nicht, Unersetzliches gesichert.**

## Was in welchem Repo liegt

| Bestand | Versioniert | Warum |
| --- | --- | --- |
| `unterricht/` QMD, MD, YAML, SVG | ja (`asbl/unterricht`) | eigener Text, Diffs und Historie sind der Zweck |
| `unterricht/` `assets/<slug>/media/` | nein | pandoc-Extrakte aus den DOCX, aus `archiv/` neu erzeugbar |
| `wissen/` Scans (1,1 GB PDF) | ja (`asbl/wissen`) | unersetzliche Originale, von Dossiers und Karten zitiert |
| `ressourcen/`, `archiv/` (28 GB) | nein | zu groß für Git; Sicherung über `inv sichern` |
| `foerderempfehlungen/` | nein | personenbezogen, gehört nicht auf ein Remote |

Die `.gitignore` setzt die Regel um: `*.pdf`, `*.docx`, `build/` und
`**/assets/*/media/` bleiben draußen. Die Entwürfe (`…-entwurf.qmd`) sind
versioniert, weil committete QMDs sie per `material.import.editable-draft`
referenzieren; im Klon fehlen ihre Bilder, ein Build der Hauptdatei rendert
trotzdem, weil die Seiten aus `wissen/` eingebunden werden.

## Sicherung der unversionierten Bestände

```bash
inv sichern /media/<benutzer>/<platte>          # echtes zweites Medium
inv sichern /pfad --trocken                     # nur zeigen, was käme
inv sichern /pfad --gleiche-platte              # Notlösung auf derselben Platte
```

Gesichert werden `ressourcen/` und `archiv/`. Jeder Lauf legt
`<ziel>/material-<datum>/` an und verlinkt unveränderte Dateien per `--link-dest`
mit dem letzten Stand (`<ziel>/aktuell`), sodass nur der Zuwachs Platz kostet.
Ein Ziel auf demselben Datenträger wird abgelehnt: eine Kopie neben dem Original
schützt vor einem versehentlichen Löschen, nicht vor einem Plattenausfall.

## Offen

Ein zweites Medium ist nicht angebunden. Bis dahin existiert von den 28 GB in
`ressourcen/` und `archiv/` genau eine Kopie.
