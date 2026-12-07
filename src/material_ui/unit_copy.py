"""Materialien als eigenständige Kopien in eine neue Lerneinheit übernehmen."""

import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from material_ui.errors import InvalidInput
from material_ui.metadata import read_metadata

REFERENCE_PATTERNS = (
    r'!?\[[^\]]*\]\(\s*(<[^>]+>|[^\s)]+)',
    r'(?m)^\s*\[[^\]]+\]:\s*(<[^>]+>|\S+)',
    r'\{\{<\s*include\s+([^>]+?)\s*>}}',
    r'\\(?:includegraphics|includepdf|input|include)(?:\[[^\]]*\])?\{([^}]+)\}',
    r'(?:\b(?:image|read|csv|json|yaml|bibliography)\s*\(|#(?:include|import)\s+)[\s]*["\']([^"\']+)',
    r'\b(?:src|href)\s*=\s*["\']([^"\']+)',
)
# Namensteil, an dem Lösung und Notiz zu ihrem Blatt gehören.
ROLE_SUFFIX = re.compile(r'[-_](?:l(?:ö|oe|o)sung(?:en)?|notiz(?:en)?)$', re.I)


def local_references(source, text):
    """Alle relativen Verweise, die sich auf den Ordner der Quelle beziehen."""
    references = []
    for pattern in REFERENCE_PATTERNS:
        references.extend(re.findall(pattern, text))
    # Catch local files in named Typst arguments and less common metadata keys.
    for value in re.findall(r'["\']([^"\'\n]+)["\']', text):
        candidate = source.parent / value
        if not urlsplit(value).scheme and (candidate.is_file() or ('/' in value and candidate.is_dir())):
            references.append(value)

    def metadata_paths(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {'resources', 'bibliography', 'csl', 'css', 'include-in-header',
                           'include-before-body', 'include-after-body'}:
                    references.extend(item if isinstance(item, list) else [item])
                elif key in {'template', 'template-partials', 'filters'}:
                    for path in item if isinstance(item, list) else [item]:
                        if isinstance(path, str) and (source.parent / path).exists():
                            references.append(path)
                else:
                    metadata_paths(item)

    metadata_paths(read_metadata(text))
    cleaned = (value.strip().strip('<>"\'') for value in references if isinstance(value, str))
    return list(dict.fromkeys(
        value for value in cleaned
        if value and not value.startswith(('/', '#')) and not urlsplit(value).scheme))


def _replace_reference(text, old, new):
    return re.sub(rf'(?<=[({{"\'<\s]){re.escape(old)}(?=[)}}"\'>\s#?]|$)', lambda _: new, text)


def _target_names(sources, folder):
    """Flache, eindeutige Dateinamen; Blatt, Lösung und Notiz behalten denselben Stamm."""
    families = {}
    for source in sources:
        base = ROLE_SUFFIX.sub('', source.stem)
        families.setdefault((source.parent, base.casefold()), []).append((source, base))
    taken, targets = set(), {}
    for members in families.values():
        number = 1
        while True:
            names = {source: (source.name if number == 1
                              else f'{base}-{number}{source.stem[len(base):]}{source.suffix}')
                     for source, base in members}
            if not taken.intersection(name.casefold() for name in names.values()):
                break
            number += 1
        taken.update(name.casefold() for name in names.values())
        targets.update({source: folder / name for source, name in names.items()})
    return targets


def plan_copies(config, sources, folder):
    """Zieldatei -> Inhalt für alle Quellen samt der Bilder und Dateien daneben.

    Verweise auf Dateien neben der Quelle werden mitkopiert. Verweise aus dem
    Quellordner heraus (z. B. auf die Wissensbasis) zeigen weiter auf dasselbe Ziel.
    Geschrieben wird hier nichts.
    """
    targets = _target_names(sources, folder)
    files = {}

    def add_resource(resource, wanted, value):
        """Ressource einplanen; bei gleichem Namen mit anderem Inhalt ausweichen."""
        content = resource.read_bytes()
        target, number = wanted, 1
        while files.setdefault(target, content) != content:
            number += 1
            target = folder / f'uebernommen-{number}' / value
        return target

    for source, target in targets.items():
        try:
            text = source.read_bytes().decode('utf-8')
        except (OSError, UnicodeDecodeError) as error:
            raise InvalidInput(f'Material kann nicht gelesen werden: {config.relative(source)}') from error
        renamed = {other.name: copy.name for other, copy in targets.items()
                   if other.parent == source.parent and other.name != copy.name}
        if target.name != source.name:
            text = _replace_reference(text, f'{source.stem}.pdf', f'{target.stem}.pdf')
        for value in local_references(source, text):
            plain = unquote(value.split('#')[0].split('?')[0])
            if not plain:
                continue
            if plain in renamed:
                text = _replace_reference(text, value, renamed[plain])
                continue
            resource = Path(os.path.normpath(source.parent / plain))
            if not resource.exists() or resource in targets:
                continue
            written = value.split('#')[0].split('?')[0]
            if not resource.is_relative_to(source.parent) or resource == source.parent:
                text = _replace_reference(text, written, Path(os.path.relpath(resource, target.parent)).as_posix())
                continue
            members = [resource] if resource.is_file() else sorted(p for p in resource.rglob('*') if p.is_file())
            relative = resource.relative_to(source.parent)
            for member in members:
                member = config.safe_visible_path(str(member))
                inner = relative if resource.is_file() else relative / member.relative_to(resource.resolve())
                placed = add_resource(member, folder / inner, inner)
                if placed != folder / inner and resource.is_file():
                    text = _replace_reference(text, written, placed.relative_to(folder).as_posix())
        files[target] = text.encode('utf-8')
    return files
