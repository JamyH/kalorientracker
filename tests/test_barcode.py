import pytest
from starlette.testclient import TestClient

from kalorien.fach import konten, openfoodfacts
from kalorien.kern import db
from kalorien.web.app import app

NUTELLA = {
    "product_name": "Nutella", "product_name_de": "Nutella", "brands": "Ferrero, Nutella", "serving_quantity": "15",
    "nutriments": {"energy-kcal_100g": 539, "energy_100g": 2252, "proteins_100g": 6.3, "carbohydrates_100g": 57.5,
                   "fat_100g": 30.9},
}


@pytest.fixture
def anna():
    with db.offen() as conn:
        code = konten.einladung_anlegen(conn)
    browser = TestClient(app, follow_redirects=False)
    browser.post(f"/einladung/{code}", data={"name": "Anna", "passwort": "test-passwort-a"})
    return browser


def _quelle(monkeypatch, antwort):
    """Ersetzt den Abruf bei Open Food Facts und zählt die Aufrufe."""
    aufrufe = []

    def holen(code):
        aufrufe.append(code)
        if isinstance(antwort, Exception):
            raise antwort
        return antwort

    monkeypatch.setattr(openfoodfacts, "holen", holen)
    return aufrufe


def test_barcode_pruefen():
    assert openfoodfacts.barcode_pruefen(" 3017620422003 ") == "3017620422003"
    assert openfoodfacts.barcode_pruefen("4000 4170 2500 5") == "4000417025005"
    for falsch in ("", None, "1234567", "123456789012345", "30176abc22003", "../etc"):
        assert openfoodfacts.barcode_pruefen(falsch) is None


def test_umwandeln():
    p = openfoodfacts.umwandeln(NUTELLA)
    assert (p["name"], p["marke"], p["kcal_100"], p["fett_100"], p["portion_g"]) == ("Nutella", "Ferrero", 539, 30.9, 15)
    # nur Kilojoule angegeben -> umrechnen
    assert openfoodfacts.umwandeln({"nutriments": {"energy_100g": 418.4}})["kcal_100"] == pytest.approx(100)
    # Lücken und Unsinn
    leer = openfoodfacts.umwandeln({"product_name": "  Irgendwas  ", "nutriments": {"proteins_100g": "abc", "fat_100g": 250}})
    assert (leer["name"], leer["kcal_100"], leer["eiweiss_100"], leer["fett_100"], leer["portion_g"]) == ("Irgendwas", None, 0, 0, None)
    assert openfoodfacts.umwandeln({"nutriments": {"energy-kcal_100g": 5000}})["kcal_100"] is None
    assert openfoodfacts.umwandeln({})["name"] == ""


def test_scan_holt_einmal_und_merkt_sich(anna, monkeypatch):
    aufrufe = _quelle(monkeypatch, openfoodfacts.umwandeln(NUTELLA))
    erste = anna.get("/barcode?code=3017620422003").json()
    assert erste == {"gefunden": True, "id": erste["id"], "name": "Nutella (Ferrero)", "kcal": 539, "portion": 15,
                     "portion_name": ""}
    assert anna.get("/barcode?code=3017620422003").json()["id"] == erste["id"]
    assert aufrufe == ["3017620422003"]  # zweites Mal aus der eigenen Datenbank
    with db.offen() as conn:
        zeile = conn.execute("SELECT quelle, barcode FROM lebensmittel").fetchall()
    assert [tuple(z) for z in zeile] == [("openfoodfacts", "3017620422003")]
    # und es lässt sich damit eintragen
    antwort = anna.post("/eintrag", data={"mahlzeit": "snack", "lebensmittel_id": str(erste["id"]), "menge_g": "15"})
    assert antwort.status_code == 303 and "Nutella (Ferrero)" in anna.get("/tag").text


def test_unbekannter_barcode_wird_beim_anlegen_gemerkt(anna, monkeypatch):
    aufrufe = _quelle(monkeypatch, None)
    assert anna.get("/barcode?code=4000000000006").json() == {"gefunden": False, "code": "4000000000006", "name": ""}
    anna.post("/eintrag", data={"mahlzeit": "snack", "neu_name": "Omas Marmelade", "neu_kcal": "250",
                                "neu_barcode": "4000000000006", "menge_g": "20"})
    assert anna.get("/barcode?code=4000000000006").json()["name"] == "Omas Marmelade"
    assert len(aufrufe) == 1


def test_produkt_ohne_kalorien_gilt_als_unbekannt(anna, monkeypatch):
    _quelle(monkeypatch, openfoodfacts.umwandeln({"product_name": "Wasser ohne Angaben"}))
    assert anna.get("/barcode?code=40000000").json() == {"gefunden": False, "code": "40000000", "name": "Wasser ohne Angaben"}
    with db.offen() as conn:
        assert conn.execute("SELECT COUNT(*) FROM lebensmittel").fetchone()[0] == 0


def test_fehlerfaelle(anna, monkeypatch):
    aufrufe = _quelle(monkeypatch, TimeoutError("zu langsam"))
    antwort = anna.get("/barcode?code=3017620422003")
    assert antwort.status_code == 502 and "antwortet gerade nicht" in antwort.json()["fehler"]
    assert anna.get("/barcode?code=abc").status_code == 400
    assert anna.get("/barcode").status_code == 400
    assert len(aufrufe) == 1
    assert TestClient(app, follow_redirects=False).get("/barcode?code=3017620422003").status_code == 303  # nur angemeldet


def test_seite_hat_scanner_und_quellenhinweis(anna):
    seite = anna.get("/tag").text
    assert 'id="scan-knopf"' in seite and "/scan.js?v=" in seite and 'name="neu_barcode"' in seite
    assert "Open Food Facts" in anna.get("/mehr").text
    assert "camera=(self)" in anna.get("/tag").headers["permissions-policy"]
    for pfad in ("/scan.js", "/zxing.min.js"):
        assert anna.get(pfad).headers["content-type"].startswith("text/javascript")
