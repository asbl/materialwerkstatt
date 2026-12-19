"""Excalideck online: Present-Bundle + Deck-Artefakt als Ordner fürs Klassenpaket.

Die QMD bleibt die Publishing-Einheit: `slides.ensure()` stellt das Deck-Artefakt
unter build/artefakte/ bereit (baut bei Bedarf, signaturbasiert aktuell). Dazu kommt
die gebaute Present-App (dist, vite base './' — relativ verschiebbar). Beides liegt
als Ordner unter build/folien/<rel>/ bereit; die Manifest-URL zeigt mit
?deck=deck.excalidraw auf das Deck neben der index.html. „Speichern“ in der App
lädt die Szene herunter (Standalone-Verhalten), es gibt keine Server-API.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory


def excalideck_bundle(root, source, slides, present_dist) -> Path:
    """Present-Bundle + Deck unter build/folien/<rel>/ bereitstellen.

    `slides` ist der SlidesService (Deck-Build und Aktualität), `present_dist` das
    gebaute Present-App-Verzeichnis. Rückgabe: Pfad der index.html im Build-Ordner.
    Bei fehlendem Present-Build oder nicht folienfähiger QMD wird ValueError geworfen.
    """
    root, source = Path(root).resolve(), Path(source).resolve()
    rel = source.relative_to(root)
    dist = Path(present_dist)
    if not (dist / "index.html").is_file():
        raise ValueError("Present-App nicht gebaut — bitte `inv deck-present-build` ausführen.")
    deck, _ = slides.ensure(source)
    dest_dir = root / "build" / "folien" / rel.with_suffix("")
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest_dir.parent) as tmp:
        staged = Path(tmp) / dest_dir.name
        shutil.copytree(dist, staged)
        shutil.copy2(deck, staged / "deck.excalidraw")
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        staged.rename(dest_dir)
    return dest_dir / "index.html"
