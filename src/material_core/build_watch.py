"""Hintergrund-Neubau geänderter Dokumente (Arbeitsblätter) ohne die Handarbeit zu stören.

Leitlinien:
- Nur Dokumente, die schon einmal gebaut wurden (Render-Stempel + PDF vorhanden), und
  deren Quelle seitdem geändert wurde. Es wird nie "alles" neu gebaut.
- Entprellung: Eine Quelle wird erst gebaut, wenn sie ``ruhe`` Sekunden unverändert ist.
  Wer gerade tippt oder die UI automatisch speichert, löst nichts aus.
- Höchstens ein Bau gleichzeitig, danach Pause; bei hoher Systemlast oder belegtem
  Render-Lock (manueller Bau/UI) wird der Durchlauf ausgesetzt.
- Der Bau selbst läuft über BuildService.build_document: Schnappschuss der Quelle,
  Revisionsprüfung vor dem Veröffentlichen, Render-Lock. Eine zwischenzeitliche
  Änderung verwirft das Ergebnis, ohne das vorhandene PDF anzutasten.
"""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

PRUNED_DIRECTORIES = {"build", "pdf", "node_modules", "__pycache__", "alt"}


def iter_sources(root: Path, subtree: str = "unterricht"):
    """Alle .qmd unterhalb von ``subtree``; versteckte, Build- und Altordner werden gar nicht betreten."""
    base = root / subtree
    for directory, subdirectories, filenames in os.walk(base):
        subdirectories[:] = [
            name for name in subdirectories
            if not name.startswith(".") and name not in PRUNED_DIRECTORIES and not name.endswith("_files")
        ]
        for name in filenames:
            if name.endswith(".qmd") and not name.startswith(("material-ui-render-", ".")):
                yield Path(directory) / name


def render_lock_free(root: Path) -> bool:
    """True, wenn gerade kein anderer Render (manuell/UI) das Render-Lock hält."""
    try:
        import fcntl
    except ImportError:
        return True
    lock_file = root / "build" / ".render.lock"
    try:
        handle = lock_file.open("w")
    except OSError:
        return True
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return True
    finally:
        handle.close()


@contextmanager
def manifest_lock(root: Path):
    """Kurzes exklusives Lock fuer Lesen-Aendern-Schreiben des Build-Manifests."""
    try:
        import fcntl
        lock_file = root / "build" / ".manifest.lock"
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        handle = lock_file.open("w")
    except (ImportError, OSError):
        yield
        return
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        handle.close()                 # schliessen gibt das Lock frei


def system_busy(max_load_per_cpu: float) -> bool:
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1) > max_load_per_cpu
    except (OSError, AttributeError):
        return False


def lower_priority() -> None:
    """CPU- und I/O-Priorität senken (vererbt sich an Quarto/LaTeX/Typst-Kindprozesse)."""
    try:
        os.nice(19)
    except (OSError, AttributeError):
        pass
    import shutil
    import subprocess
    if shutil.which("ionice"):
        subprocess.run(["ionice", "-c3", "-p", str(os.getpid())], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@dataclass
class Watcher:
    root: Path
    service: object                      # BuildService
    sources: callable                    # () -> iterable[Path]
    build: callable                      # (Path) -> None, wirft bei Fehler
    ruhe: float = 20.0                   # Sekunden Ruhe, bevor gebaut wird
    pause: float = 10.0                  # Pause nach jedem Bau
    max_last: float = 0.8                # Load pro CPU, darüber wird ausgesetzt
    log: callable = lambda text: print(text, flush=True)
    clock: callable = time.time
    _letzter_grund: str = ""
    _failed: dict = field(default_factory=dict)   # Pfad -> mtime_ns des gescheiterten Stands

    def _grund(self, text: str) -> None:
        if text != self._letzter_grund:
            self._letzter_grund = text
            self.log(f"~ ausgesetzt: {text}")

    def stale(self) -> tuple[list[Path], list[Path]]:
        """(bereit, noch_in_Bearbeitung): veränderte, schon gebaute Dokumente."""
        ready: list[Path] = []
        busy: list[Path] = []
        now = self.clock()
        for source in self.sources():
            try:
                source_mtime = source.stat().st_mtime_ns
                stamp = self.service.render_stamp(source)
                stamp_mtime = stamp.stat().st_mtime_ns
            except (OSError, ValueError):
                continue                  # nie gebaut: nicht Aufgabe des Hintergrunds
            if source_mtime <= stamp_mtime:
                continue                  # seit dem letzten Bau unverändert (billige Vorprüfung)
            if self._failed.get(source) == source_mtime:
                continue                  # genau dieser Stand ist schon gescheitert
            if self.service.pdf_is_current(source) is not False:
                continue                  # nur angefasst: Inhalt und Signatur gleich
            if now - source_mtime / 1e9 < self.ruhe:
                busy.append(source)
            else:
                ready.append(source)
        return ready, busy

    def step(self) -> tuple[str, Path | None]:
        """Ein Durchlauf. Rückgabe: (Status, Quelle) mit Status gebaut|fehler|bereit-nichts|ausgesetzt."""
        if system_busy(self.max_last):
            self._grund("Systemlast hoch")
            return "ausgesetzt", None
        if not render_lock_free(self.root):
            self._grund("anderer Render laeuft")
            return "ausgesetzt", None
        ready, _busy = self.stale()
        if not ready:
            return "nichts", None
        # Zuletzt Bearbeitetes zuerst: das ist am ehesten das, was man gleich braucht.
        source = max(ready, key=lambda path: path.stat().st_mtime_ns)
        mtime = source.stat().st_mtime_ns
        try:
            self.build(source)
        except Exception as error:  # noqa: BLE001 - Hintergrundläufer darf nie sterben
            if "während des Renderns geändert" in str(error):
                return "ausgesetzt", source        # wurde gerade bearbeitet: später erneut
            self._failed[source] = mtime
            self.log(f"! {source.relative_to(self.root)}: {str(error).splitlines()[0] if str(error) else error}")
            return "fehler", source
        self._failed.pop(source, None)
        return "gebaut", source
