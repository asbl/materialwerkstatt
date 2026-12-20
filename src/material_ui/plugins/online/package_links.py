"""Lokale Pandoc-Links anhand des tatsächlichen Klassenpakets auflösen."""
from html import escape
from html.parser import HTMLParser
import os
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit


def destinations(root, plan):
    paths = {}
    for item, files in plan:
        for artifact in files:
            if artifact.kind not in ("pdf", "url", "deck"):
                continue
            # Paketpfade enthalten vor dem Dateinamen die Einheit und ggf. Unterordner.
            folder = root.joinpath(*artifact.target.parts[1:-1])
            source = folder / Path(item["name"]).name
            paths[artifact.source.resolve()] = artifact.target
            paths[(folder / artifact.source.name).resolve()] = artifact.target
            if artifact.kind == "pdf":
                paths[source.with_suffix(".pdf").resolve()] = artifact.target
                paths.setdefault(source.resolve(), artifact.target)
            elif artifact.kind == "url":
                paths[source.resolve()] = artifact.target
    return paths


class PackageLinks(HTMLParser):
    """Ersetze nur tatsächliche Link-Tags, erhalte Pandoc-Markup und Codebeispiele."""
    def __init__(self, artifact, paths, warnings):
        super().__init__(convert_charrefs=False)
        self.artifact = artifact
        self.paths = paths
        self.warnings = warnings
        self.changes = []

    def rewrite(self, html):
        self.offsets = [0]
        for line in html.splitlines(keepends=True):
            self.offsets.append(self.offsets[-1] + len(line))
        self.feed(html)
        self.close()
        pieces = []
        last = 0
        for start, end, tag in self.changes:
            pieces.extend((html[last:start], tag))
            last = end
        return "".join(pieces) + html[last:]

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if not href or href.startswith(("/", "#", "?")):
            return
        url = urlsplit(href)
        if url.scheme or url.netloc:
            return
        src = (self.artifact.source.parent / unquote(url.path)).resolve()
        target = self.paths.get(src)
        if target is None:
            self.warnings.add(f"{self.artifact.target.name}: Linkziel nicht im Paket: {href}")
            attrs = [(k, v) for k, v in attrs if k != "href"]
        else:
            rel = quote(Path(os.path.relpath(target, self.artifact.target.parent)).as_posix())
            link = urlunsplit(("", "", rel, url.query, url.fragment))
            attrs = [(k, link if k == "href" else v) for k, v in attrs]
        line, column = self.getpos()
        start = self.offsets[line - 1] + column
        new = "<a" + "".join(f' {k}="{escape(v or "")}"' for k, v in attrs) + ">"
        self.changes.append((start, start + len(self.get_starttag_text()), new))
