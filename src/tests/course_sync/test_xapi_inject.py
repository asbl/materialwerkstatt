"""Tests für den xAPI-lite-Inject in statische H5P-Player (Online-Material-Server)."""

import json

from course_sync.classes.xapi_inject import MARKER, SESSION_KEY, inject_xapi_lrs, xapi_lrs_script
from course_sync.site_export import StaticSiteExporter

PLAYER_PAGE = (
    '<html><body>'
    '<script src="https://cdn.jsdelivr.net/npm/h5p-standalone@3.8.2/dist/main.bundle.js"></script>'
    "</body></html>"
)


def test_script_reads_code_from_session_storage_and_sets_lrs():
    script = xapi_lrs_script("/xapi/statements")
    assert MARKER in script
    assert f'sessionStorage.getItem({json.dumps(SESSION_KEY)})' in script
    assert 'endpoint: "/xapi/statements"' in script
    assert 'btoa(code + ":xapi")' in script


def test_inject_sits_before_standalone_bootstrap_and_is_idempotent():
    once = inject_xapi_lrs(PLAYER_PAGE, "/xapi/statements")
    assert once.count(MARKER) == 1
    assert once.index(MARKER) < once.index("main.bundle.js")
    assert inject_xapi_lrs(once, "/xapi/statements") == once


def test_inject_without_endpoint_keeps_text_unchanged():
    assert inject_xapi_lrs(PLAYER_PAGE, "") == PLAYER_PAGE
    with_marker = inject_xapi_lrs(PLAYER_PAGE, "/xapi/statements")
    assert inject_xapi_lrs(with_marker, "/other-endpoint") == with_marker


def test_inject_fallback_before_body_and_escapes_endpoint():
    page = "<html><body></body></html>"
    out = inject_xapi_lrs(page, '/xapi/"statements"')
    assert out.index(MARKER) < out.index("</body>")
    assert json.dumps('/xapi/"statements"') in out


def test_static_h5p_player_gets_inject_only_with_endpoint(tmp_path):
    exporter = StaticSiteExporter(application=None)
    player = tmp_path / "player" / "index.html"
    exporter._write_static_h5p_player(
        player, title="Aufgabe", content_dir=tmp_path / "content", package_href="../paket.h5p"
    )
    assert MARKER not in player.read_text(encoding="utf-8")
    exporter._write_static_h5p_player(
        player, title="Aufgabe", content_dir=tmp_path / "content", package_href="../paket.h5p",
        xapi_endpoint="/xapi/statements",
    )
    text = player.read_text(encoding="utf-8")
    assert text.count(MARKER) == 1
    assert text.index(MARKER) < text.index("main.bundle.js")
    assert 'endpoint: "/xapi/statements"' in text
