"""Klartext für die Online-Einstiegsseite: Markdown/Quarto-Auszeichnung und LaTeX-Formeln lesbar machen.

Texte aus den Materialien (Ich-kann-Sätze der Selbstdiagnose, Titel von Stunden, Blättern und Übungen)
werden auf der Einstiegsseite und im Lehrkraft-Dashboard als reiner Text angezeigt. Dort darf kein
`$x$`, `\\frac{3}{4}` oder `**fett**` stehen. `klartext()` macht daraus „x“, „3/4“ und „fett“; Hoch- und
Tiefstellungen werden, wo Unicode es erlaubt, zu ², ⁻¹, ₙ, sonst zu ^(…) bzw. _(…).
"""

from __future__ import annotations

import re

HOCH = dict(zip("0123456789+-=()niax", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵃˣ"))
TIEF = dict(zip("0123456789+-=()aeoxnimk", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₙᵢₘₖ"))
SYMBOLE = {
    "cdot": "·", "times": "×", "div": ":", "ne": "≠", "neq": "≠", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥",
    "approx": "≈", "pm": "±", "mp": "∓", "infty": "∞", "pi": "π", "alpha": "α", "beta": "β", "gamma": "γ",
    "delta": "δ", "Delta": "Δ", "varepsilon": "ε", "epsilon": "ε", "lambda": "λ", "mu": "μ", "sigma": "σ",
    "varphi": "φ", "phi": "φ", "omega": "ω", "Rightarrow": "⇒", "Leftrightarrow": "⇔", "rightarrow": "→",
    "to": "→", "mapsto": "↦", "in": "∈", "notin": "∉", "subset": "⊂", "cup": "∪", "cap": "∩", "emptyset": "∅",
    "dots": "…", "ldots": "…", "cdots": "…", "degree": "°", "circ": "°", "%": "%", "{": "{", "}": "}",
    "angle": "∠", "perp": "⊥", "parallel": "∥", "triangle": "△", "sqrt": "√", "cdotp": "·",
}
BB = {"R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ"}
WEG = ("left", "right", "displaystyle", "big", "Big", "bigl", "bigr", "quad", "qquad", "limits")


def _gruppe(s: str, i: int) -> tuple[str, int]:
    """Argument ab Position i: {…} (verschachtelt), \\befehl oder ein Zeichen. -> (inhalt, neue Position)."""
    while i < len(s) and s[i] == " ":
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "{":
        tiefe, j = 0, i
        while j < len(s):
            tiefe += {"{": 1, "}": -1}.get(s[j], 0)
            if tiefe == 0:
                return s[i + 1:j], j + 1
            j += 1
        return s[i + 1:], len(s)
    if s[i] == "\\":
        m = re.match(r"\\([A-Za-z]+|.)", s[i:])
        return m.group(0), i + len(m.group(0))
    return s[i], i + 1


def _hoch_tief(inhalt: str, tabelle: dict, zeichen: str) -> str:
    text = formel(inhalt)
    roh = text.replace("−", "-")
    if roh and all(c in tabelle for c in roh):
        return "".join(tabelle[c] for c in roh)
    return f"{zeichen}({text})" if len(text) > 1 else f"{zeichen}{text}"


def _klammer(text: str) -> str:
    return text if re.fullmatch(r"[\w,.²³⁰¹⁴-⁹]+", text) else f"({text})"


def formel(s: str) -> str:
    """LaTeX-Mathematik (ohne $) als lesbarer Text."""
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", s[i:])
            name, i = m.group(1), i + len(m.group(0))
            if name in ("frac", "dfrac", "tfrac"):
                z, i = _gruppe(s, i)
                n, i = _gruppe(s, i)
                out.append(f"{_klammer(formel(z))}/{_klammer(formel(n))}")
            elif name == "sqrt":
                wurzel = ""
                if i < len(s) and s[i] == "[":
                    j = s.find("]", i)
                    wurzel, i = _hoch_tief(s[i + 1:j], HOCH, "^"), j + 1
                arg, i = _gruppe(s, i)
                out.append(f"{wurzel}√{_klammer(formel(arg))}")
            elif name in ("text", "mathrm", "textrm", "mathit", "textit", "textbf", "mathbf", "operatorname", "mbox", "mathsf"):
                arg, i = _gruppe(s, i)
                out.append(formel(arg) if name.startswith("math") or name == "operatorname" else arg)
            elif name == "mathbb":
                arg, i = _gruppe(s, i)
                out.append(BB.get(arg, arg))
            elif name in (",", ";", ":", " ", "!"):
                out.append("" if name == "!" else " ")
            elif name in WEG:
                pass
            elif name in SYMBOLE:
                out.append(SYMBOLE[name])
            else:
                out.append(name)
        elif c in "^_":
            arg, i = _gruppe(s, i + 1)
            if c == "^" and arg in ("\\circ", "{\\circ}"):
                out.append("°")
            else:
                out.append(_hoch_tief(arg, HOCH if c == "^" else TIEF, c))
        elif c in "{}":
            i += 1
        elif c == "~":
            out.append(" ")
            i += 1
        else:
            out.append(c)
            i += 1
    text = "".join(out)
    text = re.sub(r"(?<=[\w)²³¹⁰⁴⁵⁶⁷⁸⁹ⁿ])\s*([·×≤≥≠≈=<>+:±])\s*(?=[\w(√-])", r" \1 ", text)   # Abstände um Operatoren
    text = re.sub(r"(?<=[\w)²³¹⁰⁴⁵⁶⁷⁸⁹ⁿ])\s*-\s*(?=[\w(√])", " - ", text)                   # binäres Minus
    return re.sub(r"\s+", " ", text).strip()


_MATHE = re.compile(r"\$\$(.+?)\$\$|\$(?!\s)([^$\n]+?)(?<!\s)\$|\\\((.+?)\\\)", re.S)


def klartext(text) -> str:
    """Markdown/Quarto + LaTeX -> lesbarer Klartext (eine Zeile)."""
    if not isinstance(text, str) or not text:
        return text if isinstance(text, str) else ""
    s = text.replace("<br>", " ").replace("<br/>", " ").replace("<br />", " ")
    s = _MATHE.sub(lambda m: formel(m.group(1) or m.group(2) or m.group(3)), s)
    s = re.sub(r"\[([^\]]*)\]\{[^}]*\}", r"\1", s)                 # [Text]{.klasse}
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)                 # [Text](link)
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s)                      # **fett**
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s)   # *kursiv*
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"<[^>]+>", "", s)                                  # übrige HTML-Tags
    return re.sub(r"\s+", " ", s).strip()


def klartext_manifest(manifest: dict) -> dict:
    """Alle Anzeigetexte des Manifests in Klartext (in place, gibt das Manifest zurück)."""
    for st in manifest.get("stunden") or []:
        for k in ("titel", "thema", "einheit_titel"):
            if isinstance(st.get(k), str):
                st[k] = klartext(st[k])
        for m in st.get("material") or []:
            if isinstance(m.get("titel"), str):
                m["titel"] = klartext(m["titel"])
            for d in m.get("diagnose") or []:
                if isinstance(d, dict) and isinstance(d.get("text"), str):
                    d["text"] = klartext(d["text"])
        for liste in ("uebungen", "foerder"):
            for u in st.get(liste) or []:
                for k in ("titel", "gruppe", "app_titel", "app_thema", "subject", "topic_id", "subtopic", "titel_alt", "thema_alt"):
                    if isinstance(u.get(k), str):
                        u[k] = klartext(u[k])
    return manifest
