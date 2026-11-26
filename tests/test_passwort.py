from datetime import timedelta

import pytest
from freezegun import freeze_time
from starlette.testclient import TestClient

from kalorien.fach import konten
from kalorien.kern import config, db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.app import app


def test_passwort_aendern_meldet_andere_geraete_ab(conn, nutzer):
    anna, ben = nutzer
    anderes_geraet = konten.anmelden(conn, "Anna", "test-passwort-a")
    ben_sitzung = konten.anmelden(conn, "Ben", "test-passwort-b")
    with pytest.raises(Fehler, match="bisherige"):
        konten.passwort_aendern(conn, anna, "falsch", "neues-passwort")
    with pytest.raises(Fehler, match="mindestens"):
        konten.passwort_aendern(conn, anna, "test-passwort-a", "kurz")
    neu = konten.passwort_aendern(conn, anna, "test-passwort-a", "neues-passwort")
    assert konten.sitzung(conn, neu)["name"] == "Anna"
    assert konten.sitzung(conn, anderes_geraet) is None
    assert konten.sitzung(conn, ben_sitzung)["name"] == "Ben"  # der andere bleibt angemeldet
    assert konten.anmelden(conn, "Anna", "neues-passwort")
    with pytest.raises(Fehler):
        konten.anmelden(conn, "Anna", "test-passwort-a")


def test_ruecksetz_link_gilt_einmal_und_nur_fuer_ein_konto(conn, nutzer):
    anna, ben = nutzer
    alt = konten.ruecksetzen_anlegen(conn, ben, anna)
    code = konten.ruecksetzen_anlegen(conn, ben, anna)
    assert konten.ruecksetzen_fuer(conn, alt) is None  # der neuere Link ersetzt den älteren
    assert konten.ruecksetzen_fuer(conn, code)["name"] == "Ben"
    assert code not in str([tuple(z) for z in conn.execute("SELECT * FROM ruecksetzungen")])  # nur der Hash
    with pytest.raises(Fehler, match="mindestens"):
        konten.zuruecksetzen(conn, code, "kurz")
    token = konten.zuruecksetzen(conn, code, "ben-neu-1234")
    assert konten.sitzung(conn, token)["name"] == "Ben"
    assert konten.anmelden(conn, "Ben", "ben-neu-1234")
    assert konten.anmelden(conn, "Anna", "test-passwort-a")  # Anna unberührt
    with pytest.raises(Fehler, match="gilt nicht mehr"):
        konten.zuruecksetzen(conn, code, "nochmal-1234")


def test_ruecksetz_link_laeuft_ab_und_hebt_sperre_auf(conn, nutzer):
    _, ben = nutzer
    for _ in range(konten.SPERRE_VERSUCHE):
        with pytest.raises(Fehler):
            konten.anmelden(conn, "Ben", "falsch-falsch")
    code = konten.ruecksetzen_anlegen(conn, ben)
    with freeze_time(zeit.jetzt() + timedelta(hours=konten.RUECKSETZEN_STUNDEN + 1)):
        assert konten.ruecksetzen_fuer(conn, code) is None
    konten.zuruecksetzen(conn, konten.ruecksetzen_anlegen(conn, ben), "ben-neu-1234")
    assert konten.anmelden(conn, "Ben", "ben-neu-1234")  # nicht mehr gesperrt


def test_migration_von_schema_1(tmp_path):
    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.execute("DROP TABLE ruecksetzungen")
        conn.execute("DROP TABLE fotos")  # Stand vor Schema 4
        conn.execute("DROP INDEX ix_lebensmittel_quelle_code")  # Stand vor Schema 3
        conn.execute("ALTER TABLE lebensmittel DROP COLUMN quelle_code")
        conn.execute("PRAGMA user_version = 1")
    with db.offen(pfad) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        conn.execute("SELECT code_hash, nutzer_id, benutzt FROM ruecksetzungen").fetchall()


def _browser(name: str, passwort: str) -> TestClient:
    browser = TestClient(app, follow_redirects=False)
    assert browser.post("/anmelden", data={"name": name, "passwort": passwort}).status_code == 303
    return browser


def test_ueber_die_seiten(nutzer):
    _, ben_id = nutzer
    anna, ben = _browser("Anna", "test-passwort-a"), _browser("Ben", "test-passwort-b")

    # Passwort ändern unter „Mehr“
    antwort = ben.post("/passwort", data={"alt": "falsch", "neu": "ben-neu-1234"})
    assert "/mehr?f=" in antwort.headers["location"]
    assert "Passwort ändern" in ben.get("/mehr").text
    antwort = ben.post("/passwort", data={"alt": "test-passwort-b", "neu": "ben-neu-1234"})
    assert "/mehr?m=" in antwort.headers["location"] and "set-cookie" in antwort.headers
    assert ben.get("/mehr").status_code == 200  # dieses Gerät bleibt angemeldet

    # Zurücksetzen: nur der Admin erzeugt Links
    assert "vergessen" not in ben.get("/mehr").text
    assert ben.post("/zuruecksetzen/neu", data={"nutzer_id": str(ben_id)}).status_code == 403
    assert "/mehr?f=" in anna.post("/zuruecksetzen/neu", data={"nutzer_id": "999"}).headers["location"]
    seite = anna.post("/zuruecksetzen/neu", data={"nutzer_id": str(ben_id)}).text
    assert "Link für <b>Ben</b>" in seite and "<details open>" in seite
    link = seite.split('id="ruecksetz-link" readonly value="')[1].split('"')[0]
    assert link.startswith(f"{config.public_url()}/zuruecksetzen/")
    pfad = link.removeprefix(config.public_url())

    fremder = TestClient(app, follow_redirects=False)
    assert "Für <b>Ben</b>" in fremder.get(pfad).text
    assert fremder.post(pfad, data={"neu": "kurz"}).status_code == 400
    antwort = fremder.post(pfad, data={"neu": "ben-neuer-5678"})
    assert antwort.headers["location"].startswith("/tag?m=")
    assert fremder.get("/tag").status_code == 200  # gleich angemeldet
    assert ben.get("/tag").status_code == 303  # alte Sitzung ist weg
    assert "gilt nicht mehr" in fremder.get(pfad).text
    assert "gilt nicht mehr" in TestClient(app).get("/zuruecksetzen/gibtsnicht").text
