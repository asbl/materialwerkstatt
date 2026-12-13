import pytest

from course_sync.moodle_workflows import _normalize_verification_text, _same_h5p_content


def test_player_comparison_allows_moodle_filtering_but_keeps_code_changes():
    local = {
        "advancedOptions": {"skulptCdnUrl": "", "showConsole": True},
        "editorSettings": {"options": {"sourceFiles": [], "enableSoundUploads": False}, "startingCode": 'print("Hallo")'},
        "contents": [{"options": {"defaultImages": [], "showEditor": False}, "code": 'print("Beispiel")'}],
        "pyodideOptions": {"packages": [], "pyodideCdnUrl": ""},
    }
    remote = {
        "advancedOptions": {"showConsole": True},
        "editorSettings": {"options": {"enableSoundUploads": False}, "startingCode": "print(&quot;Hallo&quot;)"},
        "contents": [{"options": {"showEditor": False}, "code": "print(&quot;Beispiel&quot;)"}],
    }
    assert _same_h5p_content(local, remote)
    remote["editorSettings"]["startingCode"] = "print(&quot;Anderer Startcode&quot;)"
    assert not _same_h5p_content(local, remote)


@pytest.mark.parametrize("signal, rendered", [
    ("Schreibe die Klasse  Mitarbeiter  als Unterklasse von  Person .",
     "Schreibe die Klasse Mitarbeiter als Unterklasse von Person."),
    ("Schreibe drei Unterklassen von  Charakter :",
     "Schreibe drei Unterklassen von Charakter:"),
    ("### Der Konstruktor `__init__`", "Der Konstruktor __init__"),
    ("Test: Konstruktor mit `super()`", "Test: Konstruktor mit super()"),
    ("Eine lange\n   Aufgabenstellung", "Eine lange Aufgabenstellung"),
])
def test_verification_matches_formatted_source_to_rendered_text(signal, rendered):
    assert _normalize_verification_text(signal) == _normalize_verification_text(rendered)


def test_verification_keeps_different_content_distinct():
    assert _normalize_verification_text("Schreibe die Klasse Mitarbeiter.") not in (
        _normalize_verification_text("Schreibe die Klasse Person.")
    )
