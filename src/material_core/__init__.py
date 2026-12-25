"""Kompatibilitätsnamespace für die ausgelagerte Rendering-Engine.

Die Implementierungen liegen im eigenen Paket `material_renderer`. Dieser Namespace
bleibt damit bestehende `material_core`-Importe der Materialwerkstatt funktionsfähig.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import workspace as _workspace

# Wie bisher gehört der Vorlagenbestand zum ausgewählten Inhaltsarbeitsbereich,
# nicht zum Installationsort des Python-Pakets.
os.environ.setdefault("MATERIAL_RENDERER_SUPPORT", str(_workspace.root() / "src" / "support"))
os.environ.setdefault("MATERIAL_RENDERER_DESIGNS", str(Path(__file__).resolve().with_name("template-designs.json")))
