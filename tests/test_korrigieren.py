from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from kalorien.fach import konten, tagebuch
from kalorien.kern import db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.app import app


@pytest.fixture
def salz(conn, nutzer):
    """Falsch erfasstes Lebensmittel, wie es von einem Scan kommen kann."""
    return tagebuch.lebensmittel_anlegen(conn, nutzer[0], "Pommes Würzsalz", 65, 1, 10, 2, marke="Kania",
                                         barcode="4006381333931", quelle="openfoodfacts")


def test_korrigieren_rechnet_nur_eigene_eintraege_des_tages_neu(conn, nutzer, salz):
    anna, ben = nutzer
    heute, gestern = zeit.heute(), zeit.heute() - timedelta(days=1)
    tagebuch.eintragen(conn, anna, heute, "mittag", salz, 200)
    tagebuch.eintragen(conn, anna, gestern, "mittag", salz, 200)
    tagebuch.eintragen(conn, ben, heute, "mittag", salz, 200)

    lm = tagebuch.lebensmittel_aendern(conn, anna, salz, heute, "Gewürzsalz", "120", "2,5", "20", "3", "5", marke="")
    assert (lm["name"], lm["marke"], lm["kcal_100"], lm["portion_g"], lm["barcode"]) == ("Gewürzsalz", "", 120, 5, "4006381333931")

    eintrag = tagebuch.tag(conn, anna, heute)["mahlzeiten"]["mittag"][0]
    assert (eintrag["name"], eintrag["kcal"], eintrag["eiweiss"]) == ("Gewürzsalz", 240, 5)
    assert tagebuch.tag(conn, anna, gestern)["summe"]["kcal"] == 130  # anderer Tag bleibt
    assert tagebuch.tag(conn, ben, heute)["summe"]["kcal"] == 130  # andere Person bleibt
    # neue Einträge und die Suche nehmen die neuen Werte, auch bei den anderen
    tagebuch.eintragen(conn, ben, heute, "abend", salz, 100)
    assert tagebuch.tag(conn, ben, heute)["mahlzeiten"]["abend"][0]["kcal"] == 120
    assert [x["name"] for x in tagebuch.lebensmittel_suchen(conn, ben, "gewurz")] == ["Gewürzsalz"]
    assert tagebuch.lebensmittel_suchen(conn, ben, "pommes") == []


def test_korrigieren_prueft_eingaben(conn, nutzer, salz):
    for name, kcal in (("", "100"), ("Salz", "abc"), ("Salz", "5000")):
        with pytest.raises(Fehler):
            tagebuch.lebensmittel_aendern(conn, nutzer[0], salz, zeit.heute(), name, kcal)
    with pytest.raises(Fehler):
        tagebuch.lebensmittel_aendern(conn, nutzer[0], 9999, zeit.heute(), "Salz", "100")
    assert tagebuch.lebensmittel(conn, salz)["kcal_100"] == 65


@pytest.fixture
def anna():
    with db.offen() as conn:
        code = konten.einladung_anlegen(conn)
    browser = TestClient(app, follow_redirects=False)
    browser.post(f"/einladung/{code}", data={"name": "Anna", "passwort": "test-passwort-a"})
    browser.post("/eintrag", data={"d": "2026-11-11", "mahlzeit": "mittag", "neu_name": "Würzsalz <i>", "neu_kcal": "65",
                                   "menge_g": "200"})
    return browser


def test_seite_und_popup(anna):
    seite = anna.get("/tag").text
    assert 'href="/eintrag/' in seite and "data-pop" in seite and 'id="pop"' in seite and 'id="korrigieren"' in seite
    pop = anna.get("/lebensmittel/1?d=2026-11-11&pop=1").text
    assert not pop.startswith("<!doctype") and 'action="/lebensmittel/1"' in pop and 'value="65"' in pop
    assert 'value="Würzsalz &lt;i&gt;"' in pop and "data-zu" in pop
    ganz = anna.get("/lebensmittel/1?d=2026-11-11").text
    assert ganz.startswith("<!doctype") and "Zurück" in ganz and "data-zu" not in ganz


def test_korrigieren_im_blatt_und_ohne_js(anna):
    daten = {"d": "2026-11-11", "name": "Gewürzsalz", "marke": "Kania", "kcal": "120", "portion": "5"}
    antwort = anna.post("/lebensmittel/1", data=daten, headers={"X-Blatt": "1"})
    assert antwort.json() == {"lm": {"id": 1, "name": "Gewürzsalz (Kania)", "kcal": 120, "portion": 5, "portion_name": ""},
                              "weiter": "/tag?d=2026-11-11&m=Korrigiert"}
    seite = anna.get("/tag").text
    assert "Gewürzsalz (Kania)" in seite and "<b>240</b>" in seite
    # ohne JS: normales Formular, zurück zum Tag
    daten["kcal"] = "100"
    assert anna.post("/lebensmittel/1", data=daten).headers["location"] == "/tag?d=2026-11-11&m=Korrigiert"
    assert "<b>200</b>" in anna.get("/tag").text


def test_fehler_und_grenzen(anna):
    falsch = {"d": "2026-11-11", "name": "Salz", "kcal": "viel"}
    antwort = anna.post("/lebensmittel/1", data=falsch, headers={"X-Blatt": "1"})
    assert antwort.status_code == 400 and "keine Zahl" in antwort.json()["fehler"]
    ohne_js = anna.post("/lebensmittel/1", data=falsch)
    assert ohne_js.status_code == 400 and 'value="viel"' in ohne_js.text and "keine Zahl" in ohne_js.text
    assert 'value="65"' in anna.get("/lebensmittel/1?pop=1").text  # nichts geändert
    assert "gibt%20es%20nicht" in anna.get("/lebensmittel/999").headers["location"]
    assert anna.get("/lebensmittel/abc").status_code == 404
    fremd = TestClient(app, follow_redirects=False)
    assert fremd.get("/lebensmittel/1").headers["location"] == "/anmelden"
    assert fremd.post("/lebensmittel/1", data=falsch).headers["location"] == "/anmelden"
