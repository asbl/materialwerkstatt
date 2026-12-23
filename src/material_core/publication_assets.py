"""Public rendering keeps the worksheet layout and separates template art from lesson content."""
from __future__ import annotations

import json
import os
from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess
import tempfile

from material_core import template_roots
from material_core.metadata import read_metadata, template_value
from material_core.template_updates import review_before_build

_LABEL = re.compile(r'(?m)^(#let (?:design-name|kopf-attribution)\s*=\s*).+$')
_FONT = re.compile(r'(?m)^(#let (?:[\w-]+-)?(?:title|heading)-font\s*=\s*)\("[^\n]+$')


# Only template calls are private. Pandoc inserts the body and its images afterwards.
_IMAGE = re.compile(r'(?<![\w.-])(?<!set )(?<!let )image(?=\s*\()')
PUBLIC_ART = "#let publication-art(..args) = hide(image(..args))\n"


def asset_rules():
    path = template_roots.private_root() / "publication-assets.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def neutral_template(text, rules=None):
    rules = rules or {}
    text = _IMAGE.sub('publication-art', text)
    text = _LABEL.sub(r'\1""', text)
    if not rules.get("keep_heading_font"):
        text = _FONT.sub(r'\1("Material Outfit", "Noto Sans", "Liberation Sans")', text)
    text = re.sub(r'(?m)^(#let slide-heading-ink = ).*$', r'\1rgb("#172033")', text)
    for name in rules.get("hide_functions", []):
        text = text.replace(f"#let {name}(", f"#let {name}(..args) = none\n#let private-{name}(")
    for label in rules.get("remove", []):
        text = text.replace(label, "")
    for old, new in rules.get("replace", {}).items():
        text = text.replace(old, new)
    return text


def needs_neutral(root, text):
    meta = read_metadata(text)
    name = Path(template_value(text) or '').name
    support = Path(root) / 'src/support'
    return bool(meta.get('public-variant') or
                template_roots.private_dirname() in Path(str(meta.get('template-release', ''))).parts or
                (name and (template_roots.private_templates(support) / name).is_file()))


def public_pdf(root, source, original=None):
    """Render a separate managed PDF. Never substitute the print copy after a failure."""
    from material_core.builds import BuildService
    root, source = Path(root).resolve(), Path(source).resolve()
    rel = source.relative_to(root)
    text = source.read_text(encoding='utf-8')
    if not needs_neutral(root, text):
        if original is None:
            raise ValueError(f'Kein Original für {rel}')
        return Path(original)
    review_before_build(root, source, interactive=False)
    dest = root / 'build/neutral' / rel.with_suffix('.pdf')
    dest.parent.mkdir(parents=True, exist_ok=True)
    service = BuildService(root, subprocess.run)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staged = Path(tmp) / dest.name
        service.build_document(source, snapshot={'text': text}, comparison_pdf=staged, public=True)
        if source.read_text(encoding='utf-8') != text:
            raise ValueError(f'Quelle während des Exports geändert: {rel}')
        os.replace(staged, dest)
    return dest


# Personenbezogene Kopfangaben, die eine öffentliche Lesefassung nicht mitnehmen darf.
PRIVATE_HTML_METADATA = frozenset({"author", "authors", "autor", "autorin", "email", "institute", "affiliation"})
# Eine öffentliche Lesefassung lädt nichts nach und enthält keinen aktiven Inhalt
# (Datenschutz der Schüler). Eine CSP der Auslieferung ist im Repo nicht belegt —
# diese Prüfung ist die Garantie. Geprüft wird das geparste HTML statt des Rohtextes:
# Text in <code>/<pre> und eingebettete data:-URIs (außer data:text/html) werden so
# nicht für externe Aufrufe gehalten, und href-basierte Aufrufe (Stylesheet,
# Basis-URL, SVG-Bilder, Meta-Refresh) werden ebenfalls erkannt.
_EXTERNAL_START = re.compile(r'(?:https?:)?//', re.IGNORECASE)
_ACTIVE_URL = re.compile(r'^\s*(?:javascript|vbscript):|^\s*data:text/html', re.IGNORECASE)
_CSS_EXTERNAL = re.compile(r'url\(\s*["\']?\s*(?:https?:)?//|@import\s+(?:url\(\s*)?["\']?\s*(?:https?:)?//',
                           re.IGNORECASE)
_REFRESH_EXTERNAL = re.compile(r'url\s*=\s*["\']?\s*(?:https?:)?//', re.IGNORECASE)
# Attribute, deren Wert beim Laden der Seite automatisch abgerufen wird.
_LOADING_ATTRS = frozenset({'src', 'poster', 'data', 'action', 'background', 'xlink:href'})
# URL-tragende Attribute, in denen außerdem aktive Schemata (javascript:, data:text/html)
# verboten sind — auch in anklickbaren Links.
_URL_ATTRS = _LOADING_ATTRS | {'href', 'formaction'}
# Anklickbare Links sind keine automatischen Aufrufe und bleiben erlaubt.
_CLICKABLE_HREF_TAGS = frozenset({'a', 'area'})


def _verschachtelt(finding, kontext):
    """Findings aus rekursiv geprüftem HTML (srcdoc) mit Kontext versehen."""
    if finding.startswith('aktiv '):
        return 'aktiv ' + kontext + ' (' + finding[6:] + ')'
    return kontext + ' (' + finding + ')'



def _external_start(value):
    return bool(_EXTERNAL_START.match(value.strip().lstrip('\'"').lstrip()))


class _ExternalScan(HTMLParser):
    """Findet die erste Stelle mit externem oder aktivem Inhalt.

    Findings für aktive Inhalte beginnen mit 'aktiv ', damit public_html
    zwischen den beiden Fehlermeldungen unterscheiden kann."""

    def __init__(self, tiefe=0):
        super().__init__(convert_charrefs=True)
        self.finding = None
        self._in_style = False
        self._style_chunks = []
        self._tiefe = tiefe

    def handle_starttag(self, tag, attrs):
        self._scan(tag, attrs)
        if tag == 'style':
            self._in_style = True

    def handle_endtag(self, tag):
        if tag == 'style' and self._in_style:
            self._in_style = False
            self._scan_css(''.join(self._style_chunks), '<style>')
            self._style_chunks = []

    def handle_data(self, data):
        if self._in_style:
            self._style_chunks.append(data)

    def finish(self):
        if self._in_style:   # nicht geschlossenes <style> am Dokumentende
            self._scan_css(''.join(self._style_chunks), '<style>')

    def _scan(self, tag, attrs):
        if self.finding:
            return
        if tag == 'script':
            self.finding = 'aktiv <script>'
            return
        attr_map = dict(attrs)
        for name, value in attrs:
            if value is None or self.finding:
                continue
            if name.startswith('on') and len(name) > 2:
                self.finding = f'aktiv <{tag} {name}>'
            elif name in _URL_ATTRS and _ACTIVE_URL.match(value):
                self.finding = f'aktiv <{tag} {name}>'
            elif name == 'srcdoc':
                self._scan_srcdoc(tag, value)
            elif name == 'href':
                if tag not in _CLICKABLE_HREF_TAGS and _external_start(value):
                    self.finding = f'<{tag} href>'
            elif name in _LOADING_ATTRS:
                if _external_start(value):
                    self.finding = f'<{tag} {name}>'
            elif name == 'srcset':
                for candidate in value.split(','):
                    url = candidate.strip().split(None, 1)[0] if candidate.strip() else ''
                    if url and _external_start(url):
                        self.finding = f'<{tag} srcset>'
                        break
            elif name == 'style':
                self._scan_css(value, f'<{tag} style>')
            elif (tag == 'meta' and name == 'content'
                  and (attr_map.get('http-equiv') or '').strip().lower() == 'refresh'):
                if _REFRESH_EXTERNAL.search(value):
                    self.finding = '<meta refresh>'

    def _scan_css(self, text, where):
        if not self.finding and _CSS_EXTERNAL.search(text):
            self.finding = where

    def _scan_srcdoc(self, tag, value):
        """srcdoc ist selbst HTML — rekursiv prüfen, tiefenbegrenzt."""
        if self._tiefe >= 3:
            self.finding = 'aktiv <iframe srcdoc (zu tief verschachtelt)>'
            return
        sub = _ExternalScan(tiefe=self._tiefe + 1)
        sub.feed(value)
        sub.close()
        sub.finish()
        if sub.finding:
            self.finding = _verschachtelt(sub.finding, f'<{tag} srcdoc>')


def external_resource(html):
    """Erste Stelle mit externem oder aktivem Inhalt, oder None.

    Findings für aktive Inhalte beginnen mit 'aktiv '."""
    scanner = _ExternalScan()
    scanner.feed(html)
    scanner.close()
    scanner.finish()
    return scanner.finding


def public_html(root, source):
    """Öffentliche HTML-Lesefassung unter build/neutral/<pfad>.html rendern.

    Dieselbe Pipeline wie die HTML-Ausgabe neben dem PDF (render_html), aber ohne
    private Vorlage, ohne Autorangaben, ohne PDF-Link, ohne Nachladen aus dem Netz
    und ohne aktive Inhalte (Script, Event-Handler, javascript:-URLs).
    Bei einem Fehler bleibt eine vorhandene Fassung unverändert.
    """
    from material_core.builds import BuildService
    from material_core.pandoc_latex import render_html, resolve_pandoc
    root, source = Path(root).resolve(), Path(source).resolve()
    rel = source.relative_to(root)
    text = source.read_text(encoding='utf-8')
    service = BuildService(root, subprocess.run)
    inputs = resolve_pandoc(root, source, service.render_text(source, text))
    if inputs is None:
        raise ValueError(f'Keine HTML-Fassung möglich (Format nicht unterstützt): {rel}')
    inputs.html = dict(inputs.html or {})  # None → {} : render_html ruft options.get auf
    inputs.metadata = {k: v for k, v in inputs.metadata.items() if k.lower() not in PRIVATE_HTML_METADATA}
    dest = root / 'build/neutral' / rel.with_suffix('.html')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staged = Path(tmp) / dest.name
        result = render_html(inputs, source, staged, dest, None, service.run_process,
                             service.render_environment(text), 300)
        if result.returncode or not staged.is_file() or not staged.stat().st_size:
            raise ValueError(f'HTML-Fassung fehlgeschlagen: {rel}\n{(result.stdout or "")[-2000:]}')
        html = staged.read_text(encoding='utf-8')
        finding = external_resource(html)
        if finding:
            if finding.startswith('aktiv '):
                raise ValueError(f'HTML-Fassung enthält aktive Inhalte ({finding[6:]}): {rel}')
            raise ValueError(f'HTML-Fassung lädt externe Inhalte nach ({finding}): {rel}')
        if source.read_text(encoding='utf-8') != text:
            raise ValueError(f'Quelle während des Exports geändert: {rel}')
        os.replace(staged, dest)
    return dest
