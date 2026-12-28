"""Förderpläne aus einer Diagnose im geschützten Bereich erzeugen."""
from pathlib import Path

from invoke import task

from material_core import foerderplanung, workspace

ROOT = workspace.root()


@task(name="erzeugen")
def erzeugen(ctx, datei, pdf=False):
    """Förderplan-QMD (und mit --pdf auch PDF) unter foerderempfehlungen/foerderplaene/ erzeugen."""
    data = foerderplanung.lade(Path(datei), ROOT)
    ziele = foerderplanung.schreibe(data, ROOT, pdf=pdf)
    for art, pfad in ziele.items():
        print(f"{art}: {pfad}")
    return ziele
