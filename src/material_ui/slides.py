from __future__ import annotations

import json
import hashlib
import os
import tempfile
import threading
import time
import weakref
from pathlib import Path
from contextlib import ExitStack, contextmanager, nullcontext

from excalideck.generator import generate_deck
from excalideck.processes import process_scope
from excalideck.outline import ImageBlock, ModelBlock, SolutionMark, parse_outline
from material_core.designs import template_slide_design, resolved_slide_design
from material_core.render_inputs import render_content
from material_core.builds import OUTPUT_ARTIFACT_DIR, OUTPUT_ROOT
from material_core.filesystem import atomic_copy_file, atomic_write_text
from material_ui.jobs import ResourceJobQueue

_LOCKS_GUARD = threading.Lock()
# Schwache Referenzen: Der Eintrag verschwindet, sobald kein Lauf mehr auf dem
# Deck arbeitet. Ein Halten ueber die Laufzeit hinaus wuerde je Deck einen
# Eintrag fuer immer behalten.
_LOCKS: weakref.WeakValueDictionary = weakref.WeakValueDictionary()

# Sicherungen je Deck: die Juengsten bleiben als Rueckfall erhalten, aeltere
# wuerden den Build-Ordner mit eingebetteten Bildern unbegrenzt wachsen lassen.
BACKUP_LIMIT = 10


def deck_lock(deck: Path):
    key = deck.resolve()
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _LOCKS[key] = lock
        return lock


@contextmanager
def deck_locks(*decks: Path):
    """Mehrere Deck-Locks in stabiler Reihenfolge nehmen.

    Zwei Deck-Locks in beliebiger Reihenfolge koennen sich mit einem zweiten
    Lauf verklemmen, der dieselben Decks in anderer Reihenfolge nimmt. Sortiert
    nach Pfad ist die Ordnung fuer alle Aufrufer gleich.
    """
    with ExitStack() as stack:
        for deck in sorted({deck.resolve() for deck in decks}):
            stack.enter_context(deck_lock(deck))
        yield


def annotations_path(deck: Path) -> Path:
    return deck.parent / '.material-annotations' / deck.name


def annotation_targets(element) -> set:
    """Folienbezuege einer Anmerkung: frameId und customData.annotationSlide."""
    if not isinstance(element, dict):
        return set()
    targets = set()
    if isinstance(element.get('frameId'), str):
        targets.add(element['frameId'])
    custom = element.get('customData')
    if isinstance(custom, dict) and isinstance(custom.get('annotationSlide'), str):
        targets.add(custom['annotationSlide'])
    return targets


def _reading_frames(scene) -> list:
    if not isinstance(scene, dict):
        return []
    elements = scene.get('elements')
    frames = [element for element in (elements or []) if isinstance(element, dict)
              and element.get('type') == 'frame' and not element.get('isDeleted')
              and isinstance(element.get('id'), str)]
    return sorted(frames, key=lambda element: (element.get('y') or 0, element.get('x') or 0))


def _frame_key(frame) -> str | None:
    """Folienkennung eines Frames, falls der Build eine vergeben hat."""
    custom = frame.get('customData')
    key = custom.get('slideKey') if isinstance(custom, dict) else None
    return key if isinstance(key, str) and key else None


def _by_frame_key(frames) -> dict:
    """Frames mit eindeutiger Folienkennung; doppelte Kennungen bleiben aussen vor.

    Doppelte entstehen etwa beim Duplizieren einer Folie in der Present-App:
    Sie werden nicht gepaart, damit keine Anmerkung auf die falsche Folie wandert.
    """
    keyed = [(key, frame) for key, frame in ((_frame_key(frame), frame) for frame in frames) if key]
    counts: dict[str, int] = {}
    for key, _ in keyed:
        counts[key] = counts.get(key, 0) + 1
    return {key: frame for key, frame in keyed if counts[key] == 1}


class FrameMapping(dict):
    """Alte auf neue Frame-IDs; `offsets` nennt je alter ID die Verschiebung der Folie."""

    def __init__(self, ids, old_frames, new_frames):
        super().__init__(ids)
        old = {frame['id']: frame for frame in old_frames}
        new = {frame['id']: frame for frame in new_frames}
        self.offsets = {a: ((new[b].get('x') or 0) - (old[a].get('x') or 0),
                            (new[b].get('y') or 0) - (old[a].get('y') or 0))
                        for a, b in ids.items()}


def frame_mapping(old_scene, new_scene) -> FrameMapping:
    """Frame-IDs der alten auf die neue Deck-Fassung abbilden.

    Der Folienbau vergibt bei jedem Durchlauf neue Element-IDs; Anmerkungen
    haengen an Folien, nicht an IDs. Zugeordnet wird ueber die stabile
    Folienkennung (`customData.slideKey`): Sie stammt aus der Autoren-ID
    `{#…}` der Ueberschrift oder aus dem Folientitel und ueberlebt damit eine
    geaenderte Reihenfolge, mit gesetzter ID auch das Umbenennen.

    Decks ohne Kennung (aeltere Fassungen) werden wie bisher ueber Rechteck und
    Titel gepaart. Ohne Abbildung bleibt eine Folie bewusst ohne Zuordnung,
    damit nie still eine Anmerkung auf die falsche Folie wandert.
    """
    old_frames = _reading_frames(old_scene)
    new_frames = _reading_frames(new_scene)
    old_by_key = _by_frame_key(old_frames)
    new_by_key = _by_frame_key(new_frames)
    mapping = {old_by_key[key]['id']: new_by_key[key]['id']
               for key in old_by_key.keys() & new_by_key.keys()}
    paired_old, paired_new = set(mapping), set(mapping.values())

    def rect_key(frame):
        return (round(frame.get('x') or 0, 1), round(frame.get('y') or 0, 1),
                round(frame.get('width') or 0, 1), round(frame.get('height') or 0, 1))

    old_by_rect = {rect_key(frame): frame for frame in old_frames if frame['id'] not in paired_old}
    for frame in new_frames:
        if frame['id'] in paired_new:
            continue
        old = old_by_rect.get(rect_key(frame))
        if old is not None and old.get('name') == frame.get('name'):
            mapping[old['id']] = frame['id']
    return FrameMapping(mapping, old_frames, new_frames)


def own_frames(elements) -> set:
    """Zusatzfolien aus der Present-App: Ihre Frames liegen bei den Anmerkungen, nicht im Deck."""
    return {element['id'] for element in elements if isinstance(element, dict)
            and element.get('type') == 'frame' and isinstance(element.get('id'), str)}


def remap_annotation(element, mapping, own=frozenset()):
    """Eine Anmerkung auf die neue Deck-Fassung umschreiben; None, wenn unbildbar.

    Koordinaten sind absolut: Rückt die Folie, rückt die Anmerkung mit. Bezüge auf
    Zusatzfolien (`own`) bleiben, wie sie sind. Kehrt das Element unverändert
    zurück, wenn schon alles passt; None bedeutet, dass die Ziel-Folie fehlt.
    """
    if not isinstance(element, dict):
        return element
    if not annotation_targets(element) - own <= set(mapping):
        return None
    updated = dict(element)
    frame_id = element.get('frameId')
    if isinstance(frame_id, str):
        updated['frameId'] = mapping.get(frame_id, frame_id)
    custom = element.get('customData')
    slide = None
    if isinstance(custom, dict):
        slide = custom.get('annotationSlide')
        changed = {key: mapping[custom[key]] for key in ('annotationSlide', 'insertAfter')
                   if isinstance(custom.get(key), str) and custom[key] in mapping}
        if changed:
            updated['customData'] = {**custom, **changed}
    anchor = slide if isinstance(slide, str) else frame_id
    if isinstance(anchor, str) and anchor not in own:
        dx, dy = getattr(mapping, 'offsets', {}).get(anchor, (0, 0))
        for key, delta in (('x', dx), ('y', dy)):
            if delta and isinstance(element.get(key), (int, float)):
                updated[key] = element[key] + delta
    return element if updated == element else updated


def mapped_annotations(elements, mapping):
    """Alle Anmerkungen umschreiben; None, wenn eine nicht abgebildet werden kann."""
    if not isinstance(elements, list):
        return None
    own = own_frames(elements)
    result = []
    for element in elements:
        mapped = remap_annotation(element, mapping, own)
        if mapped is None:
            return None
        result.append(mapped)
    return result


class SlidesService:
    """PDF-Template und Quelle bestimmen das Deck im zentralen Build-Ordner."""

    def __init__(self, config, *, repository=None, runner=None, jobs=None, submit=None):
        self.config = config
        self.repository = repository
        self.runner = runner
        self.build_lock = threading.RLock()
        self.closed = threading.Event()
        self.queue = ResourceJobQueue(jobs, submit) if jobs is not None else None

    def start(self, source: Path, *, force=False) -> str:
        from material_ui.document_types import ensure_renderable
        ensure_renderable(source)
        if self.queue is None:
            raise RuntimeError('Folien-Auftragsverwaltung fehlt.')
        if not template_slide_design(source.read_text(encoding='utf-8'), source)[0]:
            raise ValueError('Bitte zuerst ein Template mit Foliendesign wählen.')

        def work():
            deck, generated, backup, warning = self._prepare(source, force)
            result = {'ok': True, 'deck': self.config.relative(deck), 'generated': generated,
                      'backup': self.config.relative(backup), 'message': 'Präsentation bereit.'}
            if warning:
                result['annotation_warning'] = warning
            return result

        return self.queue.start(self.config.relative(source), 'slides-rebuild' if force else 'slides-ensure', work)

    def _prepare(self, source: Path, force: bool) -> tuple[Path, bool, Path | None, str | None]:
        """Deck bereitstellen und den Hinweis zu Anmerkungen mitliefern."""
        deck = self.deck_path(source)
        with self.build_lock:
            if not force and self.is_current(source):
                return deck, False, None, None
            deck, backup, warning = self.rebuild(source)
            return deck, True, backup, warning

    def close(self):
        self.closed.set()
        if self.queue is not None:
            self.queue.close()

    def deck_path(self, source: Path) -> Path:
        rel = source.relative_to(self.config.root)
        return self.config.root / OUTPUT_ROOT / OUTPUT_ARTIFACT_DIR / rel.parent / f'{source.stem}.excalidraw'

    def source_stamp(self, deck: Path) -> Path:
        return deck.parent / '.material-source' / f'{deck.name}.json'

    def signature(self, source: Path) -> str:
        text = source.read_text(encoding='utf-8')
        enabled, design = template_slide_design(text, source)
        if not enabled:
            raise ValueError('Bitte zuerst ein Template mit Foliendesign wählen.')
        design = resolved_slide_design(text, source, self.config.root)
        digest = hashlib.sha256((render_content(text, source) + json.dumps(design, sort_keys=True, ensure_ascii=False)).encode('utf-8'))
        from material_core.publication_assets import has_private_blocks
        from material_renderer import resource_path
        if has_private_blocks(text):
            digest.update(b"public-content-v1")
            digest.update(resource_path("public_content.lua").read_bytes())
        dependencies = set()

        def visit(blocks):
            for block in blocks:
                if isinstance(block, SolutionMark):
                    # Decks von vor den Aufdeckschritten gelten als veraltet.
                    digest.update(b"solution-steps-v1")
                elif isinstance(block, ImageBlock):
                    dependencies.add((source.parent / block.path).resolve())
                elif isinstance(block, ModelBlock):
                    from excalideck.generator import MODEL_FILTER
                    dependencies.add(MODEL_FILTER.resolve())
                    sketches = MODEL_FILTER.with_name('algorithm_sketches.lua')
                    if sketches.is_file():
                        dependencies.add(sketches.resolve())
                visit(getattr(block, 'blocks', ()))
                for column in getattr(block, 'columns', ()):
                    visit(column.blocks)

        for slide in parse_outline(source).slides:
            visit(slide.blocks)
        for asset in sorted(dependencies):
            digest.update(str(asset).encode('utf-8'))
            with asset.open('rb') as handle:
                digest.update(hashlib.file_digest(handle, 'sha256').digest())
        return digest.hexdigest()

    def is_current(self, source: Path) -> bool:
        deck = self.deck_path(source)
        try:
            signature = self.signature(source)
            with deck_lock(deck):
                stamp = json.loads(self.source_stamp(deck).read_text(encoding='utf-8'))
                return deck.is_file() and isinstance(stamp, dict) and stamp.get('signature') == signature
        except (OSError, ValueError):
            return False

    def ensure(self, source: Path) -> tuple[Path, bool]:
        deck = self.deck_path(source)
        with self.build_lock:
            if self.is_current(source):
                return deck, False
            self.rebuild(source)
            return deck, True

    def rebuild(self, source: Path) -> tuple[Path, Path | None, str | None]:
        """Erst fertig generieren, dann Deck und Anmerkungen gemeinsam sichern.

        Alte Anmerkungen werden der Sicherung zugeordnet, nicht dem neuen Deck.
        Bei fehlgeschlagener Generierung bleibt die bisherige Fassung verfügbar.
        Der dritte Wert ist ein Hinweis zu Anmerkungen, die nicht uebertragen
        werden konnten; er gehoert in die Rueckmeldung an die Oberflaeche.
        """
        deck = self.deck_path(source)
        with self.build_lock:
            if self.closed.is_set():
                raise RuntimeError('Folienverwaltung ist beendet.')
            source_text = source.read_text(encoding='utf-8')
            signature = self.signature(source)
            deck.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=deck.parent, prefix='.deck-render-') as directory:
                staged = Path(directory) / deck.name
                with process_scope(self.runner):
                    generate_deck(source, output_path=staged)
                if self.signature(source) != signature:
                    raise ValueError('Die Quelle wurde während des Folienbaus geändert. Bitte erneut rendern.')
                # Always take the deck lock before the repository lock. Waiting for
                # a presenter or copying its scene must not block other documents.
                with deck_lock(deck):
                    return self._publish(source, source_text, deck, staged, signature)

    def _publish(self, source, source_text, deck, staged, signature):
        backup = None
        sidecar = annotations_path(deck)
        # Der gemeinsame Lock wird auch beim Speichern in der Present-App benutzt.
        old_deck = deck.read_text(encoding='utf-8') if deck.is_file() else None
        if deck.is_file() or sidecar.is_file():
            backup = deck.with_name(f'{deck.name}.bak-{time.strftime("%Y%m%d-%H%M%S")}-{time.time_ns()}')
            if deck.is_file():
                atomic_copy_file(deck, backup)
            if sidecar.is_file():
                atomic_copy_file(sidecar, annotations_path(backup))
        old_stamp = self.source_stamp(deck).read_text() if self.source_stamp(deck).is_file() else None
        # Sources or embedded resources may have changed during a slow backup.
        # Hashing resources stays outside the global document lock as well.
        if self.signature(source) != signature:
            raise ValueError('Die Quelle wurde während des Folienbaus geändert. Bitte erneut rendern.')
        published = False
        annotation_warning = None
        try:
            with self.repository.lock if self.repository is not None else nullcontext():
                if self.closed.is_set():
                    raise RuntimeError('Folienverwaltung ist beendet.')
                if source.read_text(encoding='utf-8') != source_text:
                    raise ValueError('Die Quelle wurde während des Folienbaus geändert. Bitte erneut rendern.')
                os.replace(staged, deck)
                published = True
                atomic_write_text(self.source_stamp(deck), json.dumps({'signature': signature}))
            # Folien neu gebaut: Anmerkungen aus dem Unterricht gehoeren zur
            # Folienstruktur, nicht zu den Zufalls-IDs des Builds. Sie werden
            # auf die neue Fassung umgeschrieben (Reihenfolge und Folientitel
            # muessen passen); ohne Bezuege ueberleben sie unangetastet. Nicht
            # mehr abbildbare Anmerkungen entfallen, und der Hinweis nennt sie
            # (Backup und Versionshistorie bewahren weiterhin alles auf).
            annotation_warning = self._reconcile_annotations(deck, sidecar, old_deck)
            self._prune_backups(deck)
        except BaseException:
            # Keep the deck lock while restoring, but release the repository lock
            # before copying the (potentially large) saved scene and annotations.
            if published:
                if backup is not None and backup.is_file():
                    atomic_copy_file(backup, deck)
                else:
                    deck.unlink(missing_ok=True)
                if backup is not None and annotations_path(backup).is_file():
                    atomic_copy_file(annotations_path(backup), sidecar)
                if old_stamp is None:
                    self.source_stamp(deck).unlink(missing_ok=True)
                else:
                    atomic_write_text(self.source_stamp(deck), old_stamp)
            raise
        return deck, backup, annotation_warning

    def _prune_backups(self, deck: Path) -> None:
        """Nur die juengsten Sicherungen behalten; Namenssortierung ist Zeitfolge.

        Jeder Rebuild legt eine Deck-Kopie samt Anmerkungen ab. Ohne Grenze
        waechst der Build-Ordner mit den eingebetteten Bildern unbegrenzt.
        """
        try:
            backups = sorted(deck.parent.glob(f'{deck.name}.bak-*'))
            for old in backups[:-BACKUP_LIMIT]:
                old.unlink(missing_ok=True)
                annotations_path(old).unlink(missing_ok=True)
        except OSError:
            # Sicherungen sind Rueckfall, nicht Bedingung: Plattenhygiene darf
            # den fertigen Folienbau nicht nachtraeglich anfechten.
            return

    def _reconcile_annotations(self, deck: Path, sidecar: Path, old_deck: str | None) -> str | None:
        """Sidecar-Anmerkungen nach dem Folienbau auf die neue Fassung umschreiben.

        Liefert einen Hinweis fuer die Oberflaeche, wenn Anmerkungen nicht
        uebertragen werden konnten. Bei Stoerungen bleibt die Datei liegen,
        statt stillschweigend entfernt zu werden; die Rebuild-Sicherung enthaelt
        in jedem Fall die Fassung davor.
        """
        try:
            if old_deck is None or not sidecar.is_file():
                return None
            mapping = frame_mapping(json.loads(old_deck), json.loads(deck.read_text(encoding='utf-8')))
            parsed = json.loads(sidecar.read_text(encoding='utf-8'))
            elements = parsed.get('elements') if isinstance(parsed, dict) else None
            if not isinstance(elements, list):
                # Eine unlesbare Datei blockiert das Laden der Praesentation;
                # die Fassung davor liegt in der Sicherung.
                sidecar.unlink(missing_ok=True)
                return ('Gespeicherte Anmerkungen waren unlesbar und wurden verworfen. '
                        'Die Fassung davor liegt in der Sicherung des Decks.')
            own = own_frames(elements)
            kept = [remap_annotation(element, mapping, own) for element in elements]
            rebuilt = []
            dropped = 0
            for original, mapped in zip(elements, kept):
                if mapped is None:
                    dropped += 1
                    continue
                rebuilt.append(mapped if mapped is not original else original)
            if not rebuilt:
                sidecar.unlink(missing_ok=True)
                return self._dropped_hint(dropped) if dropped else None
            if not dropped and all(a is b for a, b in zip(rebuilt, elements)):
                return None
            parsed['elements'] = rebuilt
            file_ids = {element.get('fileId') for element in rebuilt if isinstance(element, dict)}
            files = parsed.get('files')
            if isinstance(files, dict):
                parsed['files'] = {key: value for key, value in files.items() if key in file_ids}
            atomic_write_text(sidecar, json.dumps(parsed, ensure_ascii=False))
            return self._dropped_hint(dropped) if dropped else None
        except (OSError, ValueError, TypeError):
            # Der Folienbau ist bereits erfolgt; Anmerkungen duerfen ihn nicht
            # anfechten. Die Datei bleibt liegen, damit nichts verloren geht.
            return ('Anmerkungen konnten nicht auf die neue Fassung übertragen werden. '
                    'Sie bleiben unverändert erhalten.')

    @staticmethod
    def _dropped_hint(dropped: int) -> str:
        """Hinweis auf Anmerkungen, deren Folie es nicht mehr gibt."""
        note = ('1 Anmerkung ohne passende Folie wurde nicht übertragen.'
                if dropped == 1 else
                f'{dropped} Anmerkungen ohne passende Folie wurden nicht übertragen.')
        return f'{note} Die Fassung davor liegt in der Sicherung des Decks.'
