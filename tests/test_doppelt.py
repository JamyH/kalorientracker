"""Doppelte Lebensmittel: erkennen beim Anlegen, bei Online-Treffern und beim Umbenennen."""
import pytest
from starlette.testclient import TestClient

from kalorien.fach import doppelt, konten, openfoodfacts, tagebuch
from kalorien.kern import db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.app import app


def test_schluessel_ignoriert_schreibweise():
    assert doppelt.schluessel("Apfel") == doppelt.schluessel(" apfel ") == doppelt.schluessel("Äpfel")
    assert doppelt.schluessel("Banane") == doppelt.schluessel("Bananen")
    assert doppelt.schluessel("Apfel, grün") == doppelt.schluessel("grüne Äpfel")
    assert doppelt.schluessel("H-Milch 3,5 %") == doppelt.schluessel("HMilch 3.5%")
    assert doppelt.schluessel("Apfel") != doppelt.schluessel("Apfel roh")
    assert doppelt.schluessel("Skyr", "Arla") != doppelt.schluessel("Skyr")


def test_aehnliche_kcal_nimmt_vorhandenes(conn, nutzer):
    anna, ben = nutzer
    apfel = tagebuch.lebensmittel_anlegen(conn, anna, "Apfel", 52)
    assert tagebuch.lebensmittel_neu(conn, ben, "apfel", "54") == (apfel, True)
    assert tagebuch.lebensmittel_neu(conn, ben, "Äpfel", "50") == (apfel, True)
    assert conn.execute("SELECT COUNT(*) FROM lebensmittel").fetchone()[0] == 1
    # anderer Name: wird neu angelegt
    roh, schon = tagebuch.lebensmittel_neu(conn, ben, "Apfel roh", "52")
    assert roh != apfel and not schon


def test_ganz_andere_kcal_ist_ein_fehler_mit_dem_vorhandenen(conn, nutzer):
    anna, _ = nutzer
    apfel = tagebuch.lebensmittel_anlegen(conn, anna, "Apfel", 52)
    with pytest.raises(tagebuch.Doppelt) as f:
        tagebuch.lebensmittel_neu(conn, anna, "APFEL", "250")
    assert f.value.lm["id"] == apfel and "gibt es schon" in str(f.value)
    with pytest.raises(tagebuch.Doppelt):  # ohne kcal genauso: erst das Vorhandene zeigen
        tagebuch.lebensmittel_neu(conn, anna, "Apfel", "")


def test_barcode_nach_scan_wird_beim_vorhandenen_gemerkt(conn, nutzer):
    anna, _ = nutzer
    marmelade = tagebuch.lebensmittel_anlegen(conn, anna, "Omas Marmelade", 250)
    assert tagebuch.lebensmittel_neu(conn, anna, "omas marmelade", 248, barcode="40000417") == (marmelade, True)
    assert tagebuch.lebensmittel_mit_barcode(conn, "40000417")["id"] == marmelade
    # gleicher Barcode, anderer Name: der Barcode entscheidet
    assert tagebuch.lebensmittel_neu(conn, anna, "Marmelade", 300, barcode="40000417") == (marmelade, True)


def test_umbenennen_auf_vorhandenen_namen_geht_nicht(conn, nutzer):
    anna, _ = nutzer
    tagebuch.lebensmittel_anlegen(conn, anna, "Apfel", 52)
    birne = tagebuch.lebensmittel_anlegen(conn, anna, "Birne", 55)
    with pytest.raises(Fehler, match="gibt es schon"):
        tagebuch.lebensmittel_aendern(conn, anna, birne, None, "Äpfel", 55)
    # eigener Name, nur anders geschrieben, oder nur andere Werte: erlaubt
    assert tagebuch.lebensmittel_aendern(conn, anna, birne, zeit.heute(), "birnen", 57)["kcal_100"] == 57


def test_alte_doppelte_bleiben_korrigierbar(conn, nutzer):
    """Gleich gekürzte BLS-Namen sind verschiedene Lebensmittel: Werte ändern muss gehen."""
    anna, _ = nutzer
    tagebuch.lebensmittel_anlegen(conn, None, "Joghurt fettarm, mit Fruchtzubereitung…", 90, quelle="bls", quelle_code="A1")
    zwei = tagebuch.lebensmittel_anlegen(conn, None, "Joghurt fettarm, mit Fruchtzubereitung…", 95, quelle="bls",
                                         quelle_code="A2")
    assert tagebuch.lebensmittel_aendern(conn, anna, zwei, zeit.heute(), "Joghurt fettarm, mit Fruchtzubereitung…", 96)


@pytest.fixture
def anna():
    with db.offen() as conn:
        code = konten.einladung_anlegen(conn)
    browser = TestClient(app, follow_redirects=False)
    browser.post(f"/einladung/{code}", data={"name": "Anna", "passwort": "test-passwort-a"})
    return browser


def _anlegen(browser, name, kcal, menge="100"):
    return browser.post("/eintrag", data={"d": "2026-11-11", "mahlzeit": "snack", "neu_name": name, "neu_kcal": kcal,
                                          "menge_g": menge}, headers={"X-Blatt": "1"})


def test_blatt_legt_apfel_nur_einmal_an(anna):
    assert _anlegen(anna, "Apfel", "52").status_code == 200
    zweites = _anlegen(anna, "apfel", "53")
    assert zweites.json() == {"weiter": "/tag?d=2026-11-11&m=Eingetragen%20%28gab%20es%20schon%29"}
    assert anna.get("/suche?q=apfel").text.count('class="treffer"') == 1
    assert anna.get("/tag?d=2026-11-11").text.count("<b>Apfel</b>") == 2  # beide Einträge stehen im Tagebuch

    falsch = _anlegen(anna, "Apfel", "500")
    assert falsch.status_code == 400
    daten = falsch.json()
    assert "gibt es schon" in daten["fehler"] and daten["vorhanden"]["name"] == "Apfel" and daten["vorhanden"]["kcal"] == 52
    assert anna.get("/suche?q=apfel").text.count('class="treffer"') == 1


def test_online_treffer_mit_gleichem_namen_wird_nicht_doppelt(anna, monkeypatch):
    produkt = {"name": "Skyr natur", "marke": "Arla", "kcal_100": 63.0, "eiweiss_100": 11.0,
               "kohlenhydrate_100": 4.0, "fett_100": 0.2, "portion_g": None}
    monkeypatch.setattr(openfoodfacts, "holen", lambda code: dict(produkt))
    erst = anna.get("/barcode?code=4337185761638").json()
    zweit = anna.get("/barcode?code=4337185761645").json()  # gleiches Produkt, andere Packungsgröße
    assert erst["id"] == zweit["id"]
    produkt["kcal_100"] = 120.0  # gleicher Name, ganz andere Werte: eigenes Produkt
    assert anna.get("/barcode?code=4337185761652").json()["id"] != erst["id"]
