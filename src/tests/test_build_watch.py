from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from material_core import build_watch  # noqa: E402


class FakeService:
    def __init__(self, current=False):
        self.current = current

    def render_stamp(self, source):
        return source.with_suffix(".stamp")

    def pdf_is_current(self, source):
        return self.current


def _setup(tmp_path, stamp_age, source_age):
    source = tmp_path / "unterricht" / "ab.qmd"
    source.parent.mkdir(parents=True)
    source.write_text("x")
    stamp = source.with_suffix(".stamp")
    stamp.write_text("{}")
    import time
    now = time.time()
    os.utime(stamp, (now - stamp_age, now - stamp_age))
    os.utime(source, (now - source_age, now - source_age))
    return source


def _watcher(tmp_path, built, **kw):
    return build_watch.Watcher(tmp_path, FakeService(), lambda: build_watch.iter_sources(tmp_path),
                               built.append, max_last=1e9, **kw)


def test_geaenderte_quelle_wird_nach_ruhe_gebaut(tmp_path):
    source = _setup(tmp_path, stamp_age=100, source_age=50)
    built = []
    assert _watcher(tmp_path, built, ruhe=20).step() == ("gebaut", source)
    assert built == [source]


def test_frische_aenderung_wird_entprellt(tmp_path):
    _setup(tmp_path, stamp_age=100, source_age=2)
    built = []
    assert _watcher(tmp_path, built, ruhe=20).step() == ("nichts", None)
    assert built == []


def test_ungebaute_oder_unveraenderte_quelle_wird_ignoriert(tmp_path):
    _setup(tmp_path, stamp_age=10, source_age=100)
    built = []
    assert _watcher(tmp_path, built).step() == ("nichts", None)


def test_gescheiterter_stand_wird_nicht_wiederholt(tmp_path):
    source = _setup(tmp_path, stamp_age=100, source_age=50)

    def boom(_path):
        raise ValueError("kaputt")

    watcher = build_watch.Watcher(tmp_path, FakeService(), lambda: [source], boom, max_last=1e9, ruhe=1,
                                  log=lambda *_: None)
    assert watcher.step()[0] == "fehler"
    assert watcher.step()[0] == "nichts"


def test_aenderung_waehrend_bau_setzt_nur_aus(tmp_path):
    source = _setup(tmp_path, stamp_age=100, source_age=50)

    def race(_path):
        raise ValueError("Die Quelldatei wurde während des Renderns geändert.")

    watcher = build_watch.Watcher(tmp_path, FakeService(), lambda: [source], race, max_last=1e9, ruhe=1)
    assert watcher.step()[0] == "ausgesetzt"
    assert watcher.step()[0] == "ausgesetzt"


def test_hohe_last_setzt_aus(tmp_path, monkeypatch):
    _setup(tmp_path, stamp_age=100, source_age=50)
    monkeypatch.setattr(build_watch, "system_busy", lambda _max: True)
    built = []
    assert _watcher(tmp_path, built, ruhe=1).step() == ("ausgesetzt", None)
    assert built == []


def test_build_und_versteckte_ordner_werden_nicht_gescannt(tmp_path):
    for rel in ("unterricht/a/x.qmd", "unterricht/build/y.qmd", "unterricht/.cache/z.qmd", "unterricht/a/material-ui-render-1.qmd"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    assert [p.name for p in build_watch.iter_sources(tmp_path)] == ["x.qmd"]
