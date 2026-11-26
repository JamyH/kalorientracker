"""Upload-Link vom Konnektor: Claude gibt einen Link, der Nutzer lädt damit selbst ein Foto hoch."""
from datetime import timedelta

from freezegun import freeze_time
from starlette.testclient import TestClient

from kalorien.fach import claude_zugang, foto_link, fotos
from kalorien.kern import db, zeit
from kalorien.web.app import app
from tests import test_claude
from tests.test_claude import werkzeug
from tests.test_fotos import EXIF, jpeg

links = test_claude.links  # Fixture von dort: Anna und Ben mit Konnektor-Link


def _link_aus(text: str) -> str:
    return text.split("/foto/link/")[1].split()[0].strip("\"")


def _hoch(link, browser=None, blatt=True):
    browser = browser or TestClient(app, follow_redirects=False)
    return browser.post(f"/foto/link/{link}", files={"bild": ("f.jpg", jpeg(EXIF), "image/jpeg")},
                        headers={"x-blatt": "1"} if blatt else {})


def test_link_vom_konnektor_laedt_hoch_ohne_anmeldung(links):
    _, text = werkzeug(links["anna"], "foto_hochladen", mahlzeit="abend")
    assert "http://127.0.0.1:8800/foto/link/" in text and "30 Minuten" in text
    link = _link_aus(text)
    browser = TestClient(app, follow_redirects=False)  # nicht angemeldet
    seite = browser.get(f"/foto/link/{link}")
    assert seite.status_code == 200 and "Foto für Abendessen" in seite.text and "Anna" in seite.text
    assert f'data-ziel="/foto/link/{link}"' in seite.text and 'data-foto="abend"' in seite.text
    assert "<img" not in seite.text  # nichts ansehen

    antwort = _hoch(link, browser)
    assert antwort.status_code == 200 and antwort.json()["weiter"].startswith(f"/foto/link/{link}?m=")
    assert _hoch(link, browser, blatt=False).status_code == 303  # ohne JS auch, und mehrmals
    anna, ben = links["ids"]
    with db.offen() as conn:
        assert len(fotos.vom_tag(conn, anna, zeit.heute())["abend"]) == 2
        assert fotos.vom_tag(conn, ben, zeit.heute()) == {}
    assert "Schon da: 2 Fotos" in browser.get(f"/foto/link/{link}").text
    _, text = werkzeug(links["anna"], "foto_ansehen", mahlzeit="abend")
    assert "Foto 2 von 2" in text


def test_link_gefaelscht_abgelaufen_oder_konnektor_aus(links):
    anna, ben = links["ids"]
    with db.offen() as conn:
        echt = foto_link.erstellen(conn, anna, zeit.heute(), "mittag")
        fremd = foto_link.erstellen(conn, ben, zeit.heute(), "mittag")
    inhalt, unterschrift = echt.split(".")
    gefaelscht = fremd.split(".")[0] + "." + unterschrift  # Bens Inhalt mit Annas Unterschrift
    for kaputt in (gefaelscht, "abc", "abc.def", inhalt + ".", ""):
        if kaputt:
            assert TestClient(app).get(f"/foto/link/{kaputt}").status_code == 410
        with db.offen() as conn:
            assert foto_link.pruefen(conn, kaputt) is None
    assert _hoch(gefaelscht).status_code == 400

    with freeze_time(zeit.jetzt() + timedelta(minutes=31)):
        assert TestClient(app).get(f"/foto/link/{echt}").status_code == 410
        assert _hoch(echt).status_code == 400
    assert TestClient(app).get(f"/foto/link/{echt}").status_code == 200

    with db.offen() as conn:  # neuer Konnektor-Link: alte Foto-Links gelten nicht mehr
        claude_zugang.anlegen(conn, anna)
    assert TestClient(app).get(f"/foto/link/{echt}").status_code == 410
    with db.offen() as conn:
        assert foto_link.pruefen(conn, fremd) is not None
        claude_zugang.abschalten(conn, ben)
        assert foto_link.pruefen(conn, fremd) is None


def test_skript_fuer_claudes_code_umgebung_ist_gueltiges_python(links):
    _, text = werkzeug(links["anna"], "foto_hochladen", mahlzeit="mittag")
    skript = text.split("\n\n")[1]
    compile(skript, "upload.py", "exec")
    assert skript.startswith("import glob") and f'ADRESSE = "http://127.0.0.1:8800/foto/link/{_link_aus(text)}"' in skript
    assert "\\r\\n" in skript and "/mnt/user-data/uploads" in skript


def test_link_nur_mit_mahlzeit_und_fremde_seite_abgelehnt(links):
    _, text = werkzeug(links["anna"], "foto_hochladen", mahlzeit="nachtisch")
    assert "Mahlzeit" in text
    _, text = werkzeug(links["anna"], "foto_hochladen", mahlzeit="snack")
    link = _link_aus(text)
    fremd = TestClient(app).post(f"/foto/link/{link}", files={"bild": ("f.jpg", jpeg(), "image/jpeg")},
                                 headers={"origin": "https://boese.example"})
    assert fremd.status_code == 403
