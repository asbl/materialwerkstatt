from flask import Flask

from material_ui.umfragen import register_umfragen


def test_umfragen_ohne_programm(tmp_path):
    app = Flask(__name__)
    assert not register_umfragen(app, tmp_path)
    assert app.test_client().get("/umfragen/index.html").status_code == 404


def test_umfragen_nur_programmdateien(tmp_path):
    root = tmp_path / "auswertung-app"
    root.mkdir()
    for name in ("index.html", "editor.html", "app.js", "sitzung.json"):
        (root / name).write_text("Inhalt")
    (tmp_path / "privat.pdf").write_bytes(b"privat")
    (root / "original.pdf").symlink_to(tmp_path / "privat.pdf")
    app = Flask(__name__)
    assert register_umfragen(app, root)
    client = app.test_client()
    assert client.get("/umfragen/editor.html").data == b"Inhalt"
    assert client.post("/umfragen/index.html").status_code == 405
    for name in ("original.pdf", "sitzung.json", "%2e%2e/privat.pdf", "_eingang/5c.pdf"):
        assert client.get("/umfragen/" + name).status_code == 404
