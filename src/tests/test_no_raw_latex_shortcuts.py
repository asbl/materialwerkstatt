"""Verhindert neue rohe LaTeX/Typst-Konstrukte in Unterrichtsmaterial.

Prueft, dass niemand (auch kein KI-Agent) statt eines Markdown-Shortcuts aus
src/quarto/filters/exam.lua rohes LaTeX/Typst direkt in neues Material schreibt:
Rohbloecke ({=latex}/{=typst}), eigene \\newcommand/\\newenvironment, TikZ,
\\input{...} und die Kurzbefehle, fuer die es einen Shortcut gibt (\\vspace,
\\newpage, \\platz, \\workbox, \\tasknum, Box-Makros, Tabellen, \\importbild,
Karten, Deckblatt, \\textbf). Bestehende Vorkommen sind in einer Basislinie
erfasst (siehe BASELINE_PATH); die Zahl darf pro Datei nicht wachsen.

Die Basislinie liegt bewusst in den privaten Inhaltsrepos (unterricht/,
foerdermaterial/), nicht in diesem Werkzeugrepo, da sie Dateipfade aus dort
referenziert.

Ausfuehren (Arbeitsverzeichnis muss der Inhaltsordner sein):

    inv check-shortcuts
    inv check-shortcuts --basislinie  # nach bewusster Umstellung nachziehen

Baseline direkt aktualisieren, nachdem rohes LaTeX/Typst bewusst durch einen
Shortcut ersetzt wurde (Zahl sinkt) oder ein neuer, gepruefter Ausnahmefall
entstanden ist:

    python3 src/tests/test_no_raw_latex_shortcuts.py --update-baseline
"""
import json
import re
import sys
from pathlib import Path

try:  # der Git-Hook ruft die Datei ohne pytest auf (--check)
    import pytest
except ImportError:
    pytest = None

ROOTS = ["unterricht", "foerdermaterial"]
BASELINE_PATH = Path("unterricht/.raw-latex-baseline.json")

# Strukturelles LaTeX: unabhaengig vom Kontext immer ein Fehler, weil Pandoc es
# nicht mehr in Shortcuts uebersetzen kann.
STRUCTURAL_PATTERNS = {
    "raw_format": re.compile(r"\{=(?:latex|typst)\}"),
    "newcommand": re.compile(r"\\(?:re)?newcommand\{"),
    "newenvironment": re.compile(r"\\(?:re)?newenvironment\{"),
    "tikzpicture": re.compile(r"\\begin\{tikzpicture\}"),
    "raw_input": re.compile(r"\\input\{"),
}

# Kurzbefehle, die ein Shortcut ersetzt. Sie zaehlen nur auf Blockebene: in einem
# {} -Argument oder in einer rohen \\begin{...}-Umgebung kann Pandoc keinen
# Shortcut einsetzen, dort waere der Hinweis also falsch.
SHORTCUT_PATTERNS = {
    "abstand": (re.compile(r"\\vspace\*?\{|\\vskip\b"), "[abstand 1cm] bzw. [abstand 2mm]"),
    "seitenumbruch": (re.compile(r"\\(?:newpage|clearpage|pagebreak)\b"), "[Seitenumbruch]"),
    "antwortfeld": (re.compile(r"\\(?:platz|blank|smallblank|checkline)\b"),
                    "[Platz 2cm] bzw. [Antwortlinie 2cm]"),
    "antwortkasten": (re.compile(r"\\workbox\b"), "[Antwortkasten: 2cm]"),
    "aufgabennummer": (re.compile(r"\\tasknum\b"), "Markdown-Nummerierung oder **1)**"),
    "box": (re.compile(r"\\(?:lernbox|hinweisbox|beispielbox|denkbox|fehlerbox|algobox|"
                       r"loesungsbox|quellenbox|selbstcheck|zweispalten)\b"),
            "[Tippbox], [Infobox], [Warnbox] oder [Loesung: ...]"),
    "tabelle": (re.compile(r"\\begin\{(?:tabular|tabularx|longtable|array)\}"),
                "Markdown-Tabelle, [Eingabetabelle] oder [Rechengitter ...]"),
    "bild": (re.compile(r"\\(?:importbild|importtext)\b"), "![Beschreibung](pfad){width=...}"),
    "karten": (re.compile(r"\\(?:karte|kv|kr|kartenzeile|kreuz|kartenblatt)\b"), "[Karten ...]"),
    "deckblatt": (re.compile(r"\\begin\{mathedeckblatt\}"), "[Mathe-Deckblatt] ... [/Mathe-Deckblatt]"),
    "fett": (re.compile(r"\\textbf\{"), "**fett**"),
}

HINT = (
    "Rohes LaTeX/Typst statt Markdown-Shortcut gefunden. Kurzbefehle gehoeren auf "
    "Blockebene durch den Shortcut ersetzt (Marker brauchen eine eigene Zeile mit "
    "Leerzeile davor und danach), alles andere in src/quarto/filters/exam.lua "
    "ergaenzt (siehe docs/klausur-syntax.md). Ersetzungen:\n"
    + "\n".join(
        f"  {name}: {replacement}"
        for name, (_pattern, replacement) in SHORTCUT_PATTERNS.items()
    )
    + "\n  strukturell: {=latex}/{=typst}, \\newcommand/\\newenvironment, "
    "\\begin{tikzpicture}, \\input{...} haben keinen Shortcut."
)

EXCLUDED_PATH_PARTS = (
    "/.material-history/",
    "/_eingang/",
    # Build-Temps: der Build rendert eine Kopie neben der Quelle und laesst sie
    # bei Abbruch liegen. Kein Material, gehoert nicht in die Pruefung.
    "/material-ui-render-",
    "/.material-render-",
)


def strip_frontmatter(text):
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            return text[end + 4 :]
    return text


def block_level_mask(body):
    """Markiert Zeichen, die auf Blockebene stehen.

    Blockebene heisst: keine offene {} -Klammer, keine offene \\begin{...}-Umgebung,
    kein Code-Block und keine Formel. Nur dort kann Pandoc einen Shortcut einsetzen.
    In Formeln ($...$, $$...$$, \\(...\\), \\[...\\]) sind LaTeX-Befehle wie \\platz
    oder \\frac zulaessig; ein Markdown-Shortcut wuerde dort als Text gerendert.
    """
    mask = [False] * len(body)
    brace = environment = 0
    fence = False
    index = 0
    length = len(body)
    at_line_start = True
    while index < length:
        if at_line_start:
            line_end = body.find("\n", index)
            line_end = length if line_end == -1 else line_end
            at_line_start = False
            if body[index:line_end].strip().startswith("```"):
                fence = not fence
                index = line_end + 1
                continue
        character = body[index]
        mask[index] = (not fence) and brace == 0 and environment == 0
        if character == "\n":
            at_line_start = True
        elif character == "\\":
            following = body[index + 1] if index + 1 < length else ""
            if following in "{}":
                # Escapte Klammer: zaehlt nicht zur Tiefe.
                index += 2
                continue
            if following in "([":
                # Formel: Shortcuts greifen dort nicht.
                closing = "\\)" if following == "(" else "\\]"
                end = body.find(closing, index + 2)
                end = length if end == -1 else end + 2
                for position in range(index, end):
                    mask[position] = False
                index = end
                continue
            match = re.match(r"\\(begin|end)\{", body[index:])
            if match:
                environment = max(environment + (1 if match.group(1) == "begin" else -1), 0)
        elif character == "$":
            # Doppeltes $ ist eine Display-Formel, einfaches eine Inline-Formel.
            delimiter = "$$" if body.startswith("$$", index) else "$"
            end = body.find(delimiter, index + len(delimiter))
            if end != -1:
                end += len(delimiter)
                for position in range(index, end):
                    mask[position] = False
                index = end
                continue
        elif character == "{":
            brace += 1
        elif character == "}":
            brace = max(brace - 1, 0)
        index += 1
    return mask


def scan_text(body):
    """Zaehlt die Fundstellen im Rumpf einer Datei (ohne Frontmatter)."""
    counts = {}
    for name, pattern in STRUCTURAL_PATTERNS.items():
        counts[name] = len(pattern.findall(body))
    mask = block_level_mask(body)
    for name, (pattern, _replacement) in SHORTCUT_PATTERNS.items():
        counts[name] = sum(1 for match in pattern.finditer(body) if mask[match.start()])
    return counts


def scan_file(path):
    return sum(scan_text(strip_frontmatter(path.read_text(encoding="utf-8"))).values())


def current_counts():
    counts = {}
    for root in ROOTS:
        base = Path(root)
        if not base.is_dir():
            continue
        for qmd in sorted(base.rglob("*.qmd")):
            posix = qmd.as_posix()
            if any(part in posix for part in EXCLUDED_PATH_PARTS):
                continue
            n = scan_file(qmd)
            if n:
                counts[posix] = n
    return counts


def load_baseline():
    if not BASELINE_PATH.is_file():
        return {}
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


_skip_ohne_inhalt = (pytest.mark.skipif(not Path("unterricht").is_dir(), reason="unterricht/ nicht ausgecheckt")
                     if pytest else (lambda funktion: funktion))


def test_formeln_zaehlen_nicht_als_rohe_kurzbefehle():
    # \\platz in einer Formel ist zulaessig; der Shortcut wuerde dort als Text erscheinen.
    assert scan_text(r"$40:2=\platz[1cm]$ und $x=\frac12$")["antwortfeld"] == 0
    assert scan_text(r"\[\platz[1cm]\] und \(x=\frac12\)")["antwortfeld"] == 0
    # Auf Blockebene bleibt der Kurzbefehl ein Fund.
    assert scan_text("\\platz[1cm]")["antwortfeld"] == 1


@_skip_ohne_inhalt
def test_no_new_raw_latex_outside_baseline():
    _current, problems = outstanding()
    assert not problems, report(problems)


def outstanding(current=None, baseline=None):
    """Dateien melden, die mehr Vorkommen haben als die Basislinie erlaubt."""
    current = current_counts() if current is None else current
    baseline = load_baseline() if baseline is None else baseline
    problems = [
        f"{path}: {count} Vorkommen (Basislinie erlaubt {baseline.get(path, 0)})"
        for path, count in sorted(current.items())
        if count > baseline.get(path, 0)
    ]
    return current, problems


def report(problems):
    return HINT + "\n\nBetroffene Dateien:\n" + "\n".join(problems)


if __name__ == "__main__":
    counts, problems = outstanding()
    if "--update-baseline" in sys.argv:
        BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
        BASELINE_PATH.write_text(
            json.dumps(counts, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(f"Basislinie geschrieben: {BASELINE_PATH} ({len(counts)} Dateien)")
    elif "--check" in sys.argv:
        # Fuer den Git-pre-commit: kurze Meldung, Exitcode 1 bei neuen Fundstellen.
        if problems:
            print(report(problems), file=sys.stderr)
            sys.exit(1)
        print(f"Shortcuts in Ordnung ({len(counts)} Dateien).")
    else:
        print(f"Aktueller Stand: {len(counts)} Dateien, {sum(counts.values())} Fundstellen")
        print("Nutzung: python3 src/tests/test_no_raw_latex_shortcuts.py "
              "--check | --update-baseline")
