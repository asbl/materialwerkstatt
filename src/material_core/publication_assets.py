"""Öffentliche HTML-Lesefassung: QMD-Quellen ohne Autorangaben und ohne Netz-Nachladen rendern."""
from __future__ import annotations

import os
from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess
import tempfile


# Personenbezogene Kopfangaben, die eine öffentliche Lesefassung nicht mitnehmen darf.
PRIVATE_HTML_METADATA = frozenset({"author", "authors", "autor", "autorin", "email", "institute", "affiliation"})
# Eine öffentliche Lesefassung lädt nichts nach (CSP der Auslieferung, Datenschutz der Schüler).
# Geprüft wird das geparste HTML statt des Rohtextes: Text in <code>/<pre> und eingebettete
# data:-URIs werden so nicht für externe Aufrufe gehalten, und href-basierte Aufrufe
# (Stylesheet, Basis-URL, SVG-Bilder, Meta-Refresh) werden ebenfalls erkannt.
_EXTERNAL_START = re.compile(r'(?:https?:)?//', re.IGNORECASE)
_CSS_EXTERNAL = re.compile(r'url\(\s*["\']?\s*(?:https?:)?//|@import\s+(?:url\(\s*)?["\']?\s*(?:https?:)?//',
                           re.IGNORECASE)
_REFRESH_EXTERNAL = re.compile(r'url\s*=\s*["\']?\s*(?:https?:)?//', re.IGNORECASE)
# Attribute, deren Wert beim Laden der Seite automatisch abgerufen wird.
_LOADING_ATTRS = frozenset({'src', 'poster', 'data', 'action', 'background', 'xlink:href'})
# Anklickbare Links sind keine automatischen Aufrufe und bleiben erlaubt.
_CLICKABLE_HREF_TAGS = frozenset({'a', 'area'})


def _external_start(value):
    return bool(_EXTERNAL_START.match(value.strip().lstrip('\'"').lstrip()))


class _ExternalScan(HTMLParser):
    """Findet die erste Stelle, die beim Laden der Seite externe Inhalte abrufen würde."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.finding = None
        self._in_style = False
        self._style_chunks = []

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
        attr_map = dict(attrs)
        for name, value in attrs:
            if value is None or self.finding:
                continue
            if name == 'href':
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


def external_resource(html):
    """Erste Stelle im HTML, die beim Laden externe Inhalte abrufen würde, oder None."""
    scanner = _ExternalScan()
    scanner.feed(html)
    scanner.close()
    scanner.finish()
    return scanner.finding


def public_html(root, source):
    """Öffentliche HTML-Lesefassung unter build/neutral/<pfad>.html rendern.

    Dieselbe Pipeline wie die HTML-Ausgabe neben dem PDF (render_html), aber ohne
    private Vorlage, ohne Autorangaben, ohne PDF-Link und ohne Nachladen aus dem Netz.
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
    inputs.html = dict(inputs.html or {})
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
            raise ValueError(f'HTML-Fassung lädt externe Inhalte nach ({finding}): {rel}')
        if source.read_text(encoding='utf-8') != text:
            raise ValueError(f'Quelle während des Exports geändert: {rel}')
        os.replace(staged, dest)
    return dest
