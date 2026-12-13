"""Shared source discovery and bounded text cache for navigation and search."""
from collections import OrderedDict
from pathlib import Path
import os
import stat
import threading
import time

from material_core.metadata import read_metadata_fast, split_frontmatter

HEAD_LIMIT = 16 * 1024
DISCOVERED_SUFFIXES = (".qmd", ".md", ".excalidraw")
IGNORED_DIRECTORIES = {"node_modules", "build", "h5p", "libraries"}
# These top-level collections have their own pipelines and can be several GB.
IGNORED_ROOT_DIRECTORIES = {"archiv", "foerderempfehlungen", "_eingang", "ressourcen", "wissen"}
UNIT_MANIFEST = "einheit.yaml"
UNIT_IGNORED_DIRECTORIES = IGNORED_DIRECTORIES | {"assets", "images", "kurse", "ressourcen"}


def fingerprint(path):
    info = path.stat()
    return info.st_mtime_ns, info.st_ctime_ns, info.st_size, info.st_ino


def _directory_stamp(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(path)
    return info.st_mtime_ns, info.st_ctime_ns, info.st_size, info.st_ino


class SourceCatalog:
    def __init__(self, config, max_bytes=64 * 1024 * 1024, max_heads=8192, max_metas=8192):
        self.config = config
        self.lock = threading.RLock()
        self.directories = {}
        self.directory_entries = {}
        self.paths = dict.fromkeys(DISCOVERED_SUFFIXES, ())
        self.unit_files = None
        self.expires = 0.0
        self.generation = 0
        self.texts = OrderedDict()
        self.bytes = 0
        self.max_bytes = max_bytes
        self.heads = OrderedDict()
        self.max_heads = max_heads
        self.metas = OrderedDict()
        self.max_metas = max_metas

    def sources(self, suffix):
        _, (paths,) = self.snapshot(suffix)
        return paths

    def snapshot(self, *suffixes):
        """Dateilisten und Generation nach demselben Verzeichnisabgleich."""
        with self.lock:
            changed = time.monotonic() >= self.expires
            if not changed:
                try:
                    changed = any(_directory_stamp(path) != stamp for path, stamp in self.directories.items())
                except OSError:
                    changed = True
            if changed:
                self._scan()
            return self.generation, tuple(list(self.paths[suffix]) for suffix in suffixes)

    def _scan(self):
        paths = {suffix: [] for suffix in DISCOVERED_SUFFIXES}
        directories = {}
        directory_entries = {}
        unit_files = []
        root = self.config.root
        pending = [root]
        while pending:
            parent = pending.pop()
            try:
                stamp = _directory_stamp(parent)
                if self.directories.get(parent) == stamp:
                    children, sources, unit_names = self.directory_entries[parent]
                else:
                    children, sources, unit_names = self._scan_directory(parent)
            except OSError:
                continue
            # Stamp before reading entries so a concurrent directory edit triggers a new scan.
            directories[parent] = stamp
            directory_entries[parent] = (children, sources, unit_names)
            if unit_names:
                unit_files.append((parent, unit_names))
            pending.extend(children)
            for suffix, path in sources:
                paths[suffix].append(path)
        new_paths = {suffix: tuple(sorted(items)) for suffix, items in paths.items()}
        # Generation nur bei tatsaechlicher Aenderung der Dateiliste erhoehen, nicht bei
        # jeder TTL-getriebenen Reconciliation ohne Befund: sonst erzwingt eine reine
        # Ablauf-Rueckkehr (z. B. nach einer Weile auf einer anderen Ansicht) stromabwaerts
        # (discover_sources, UnitService._stamped) eine volle Neuklassifizierung aller
        # Quellen, obwohl sich nichts geaendert hat.
        changed = new_paths != self.paths
        self.paths = new_paths
        self.directories = directories
        self.directory_entries = directory_entries
        self.unit_files = tuple(unit_files)
        if changed:
            self.generation += 1
        self.expires = time.monotonic() + self.config.qmd_cache_ttl
        live = set().union(*self.paths.values())
        for path in list(self.texts):
            if path not in live:
                self._discard(path)
        for path in list(self.heads):
            if path not in live:
                self.heads.pop(path, None)
        for path in list(self.metas):
            if path not in live:
                self.metas.pop(path, None)

    def _scan_directory(self, parent):
        children, sources, unit_names = [], [], []
        parts = parent.parts[len(self.config.root.parts):]
        unit_scope = parts[:1] == ("unterricht",) and not UNIT_IGNORED_DIRECTORIES.intersection(parts[1:])
        excluded = IGNORED_DIRECTORIES
        if parent == self.config.root:
            excluded = excluded | IGNORED_ROOT_DIRECTORIES
        with os.scandir(parent) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    is_directory = entry.is_dir()
                except OSError:
                    is_directory = False
                if is_directory:
                    if entry.name not in excluded and not entry.is_symlink():
                        children.append(parent / entry.name)
                else:
                    if unit_scope and (entry.name == UNIT_MANIFEST or entry.name.lower().endswith(".pdf")):
                        unit_names.append(entry.name)
                    if not entry.name.startswith("material-ui-render-"):
                        path = parent / entry.name
                        suffix = path.suffix
                        if suffix in DISCOVERED_SUFFIXES and not (suffix == ".qmd" and entry.name.endswith("-old.qmd")):
                            sources.append((suffix, path))
        return children, sources, unit_names

    def scan_result_visible(self, path):
        """Cheap visibility re-check for a path reached via source discovery.

        Discovery never recurses into a symlinked directory, so every
        directory on the way to `path` is already a canonical path free of escapes; only
        `path` itself can still be a symlink pointing outside the root (e.g. into
        foerderempfehlungen/). Callers that hold a path discovered through `sources()`
        (directly, or via a sibling file in an already-walked directory) can use this
        instead of `config.is_visible()` to skip its resolve() for the common non-symlink
        case. Not valid for arbitrary/untrusted paths that did not come from this scan.
        """
        if not path.is_symlink():
            return True
        return self.config.is_visible(path)

    def changed(self, path=None):
        with self.lock:
            if path is None:
                self.expires = 0.0
                return
            self._discard(path)
            # Known edits do not change discovery. Creation/deletion/rename does.
            known = path in self.paths.get(path.suffix, ())
            if known != path.is_file():
                self.expires = 0.0

    def _discard(self, path):
        self._discard_text(path)
        self.heads.pop(path, None)
        self.metas.pop(path, None)

    def _discard_text(self, path):
        previous = self.texts.pop(path, None)
        if previous is not None:
            self.bytes -= previous[2]

    def read_head(self, path, limit=HEAD_LIMIT):
        """Nur der Dateianfang (Frontmatter liegt vorn), fingerprint-geprueft gecached.

        Spart das Einlesen und Parsen des Volltexts, wenn bereits der Kopf zeigt,
        dass die Datei keine Notiz sein kann. Dekodiert mit "replace", damit ein
        Mehrbytezeichen an der Schnittkante nicht fehlschlaegt; U+FFFD im Kopf
        veranlasst den Aufrufer zum vollstaendigen Lesen (Lesefehler bleiben so
        als Warning erhalten).
        """
        return self._read_head(self.config.safe_visible_path(str(path)), limit)

    def _read_head(self, path, limit=HEAD_LIMIT):
        """read_head für einen bereits geprüften Pfad."""
        with self.lock:
            stamp = fingerprint(path)
            cached = self.heads.get(path)
            if cached and cached[0] == stamp and cached[2] == limit:
                self.heads.move_to_end(path)
                return cached[1]
            with path.open("rb") as handle:
                head = handle.read(limit).decode("utf-8", "replace")
            if fingerprint(path) != stamp:
                raise ValueError("Datei wurde während der Indexierung geändert.")
            self.heads[path] = (stamp, head, limit)
            while len(self.heads) > self.max_heads:
                self.heads.popitem(last=False)
            return head

    def metadata(self, path):
        """Geparster Frontmatter als Mapping, pro Datei-Fingerprint gecached."""
        path = self.config.safe_visible_path(str(path))
        with self.lock:
            stamp = fingerprint(path)
            cached = self.metas.get(path)
            if cached and cached[0] == stamp:
                self.metas.move_to_end(path)
                return cached[1]
            text = self._frontmatter_text(path, stamp)
            metadata = read_metadata_fast(text)
            if fingerprint(path) != stamp:
                raise ValueError("Datei wurde während der Indexierung geändert.")
            self.metas[path] = (stamp, metadata)
            while len(self.metas) > self.max_metas:
                self.metas.popitem(last=False)
            return metadata

    def _frontmatter_text(self, path, stamp):
        """Text, der den vollständigen Frontmatter enthält, möglichst ohne Volltext.

        Liegt der Volltext schon im Cache, wird er genutzt. Sonst reicht der Dateikopf,
        wenn er den Frontmatter samt abschließender Zeile enthält und dekodierbar ist;
        andernfalls (langer Kopf, Schnitt im Schlussstrich, Dekodierproblem) wie bisher
        der Volltext, damit Lesefehler unverändert beim Aufrufer ankommen.
        """
        cached = self.texts.get(path)
        if cached and cached[0] == stamp:
            self.texts.move_to_end(path)
            return cached[1]
        head = self._read_head(path)
        # Match Path.read_text()'s universal newlines when parsing frontmatter.
        if '\ufffd' not in head:
            head = head.replace('\r\n', '\n').replace('\r', '\n')
            if not head.lstrip('\ufeff').startswith('---'):
                return head
            parts = split_frontmatter(head)
            if parts is not None and (parts.body or stamp[2] <= HEAD_LIMIT):
                # If the read ended on the delimiter, it could be a truncated line.
                return head
        return self.read_text(path)

    def read_text(self, path):
        path = self.config.safe_visible_path(str(path))
        with self.lock:
            stamp = fingerprint(path)
            cached = self.texts.get(path)
            if cached and cached[0] == stamp:
                self.texts.move_to_end(path)
                return cached[1]
            text = path.read_text(encoding="utf-8")
            if fingerprint(path) != stamp:
                raise ValueError("Datei wurde während der Indexierung geändert.")
            self._discard_text(path)
            size = len(text.encode("utf-8"))
            if size <= self.max_bytes:
                self.texts[path] = (stamp, text, size)
                self.bytes += size
                while self.bytes > self.max_bytes:
                    self._discard_text(next(iter(self.texts)))
            return text
