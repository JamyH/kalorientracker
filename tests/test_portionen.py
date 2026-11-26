"""Portionen: Namen und Text, typische Portionen, Eintragen in Portionen, „als Portion merken“, Korrigieren,
Anzeige, Konnektor, Umbau der Datenbank auf Schema 6."""
import pytest

from kalorien.fach import openfoodfacts, portion, standardportionen, tagebuch
from kalorien.kern import db, zeit
from kalorien.kern.pruefen import Fehler
from tests.test_claude import links, werkzeug  # noqa: F401  (Fixture)
from tests.test_web import _konto


def test_text_und_mehrzahl():
    assert portion.als_text(1, "Scheibe") == "1 Scheibe"
    assert portion.als_text(0.5, "Scheibe") == "½ Scheibe"
    assert portion.als_text(1.5, "Scheibe") == "1½ Scheiben"
    assert portion.als_text(2, "Stück") == "2 Stück"
    assert portion.als_text(3, "Glas") == "3 Gläser"
    assert portion.als_text(2, "") == "2 Portionen"
    assert portion.als_text(1.3, "Riegel") == "1,3 Riegel"
    assert portion.name_pruefen(" scheibe ") == "Scheibe"
    with pytest.raises(Fehler):
        portion.name_pruefen("x" * 21)


def test_name_aus_open_food_facts():
    assert portion.name_aus_angabe("1 Riegel (45 g)") == "Riegel"
    assert portion.name_aus_angabe("Stück (25g)") == "Stück"
    assert portion.name_aus_angabe("30 g") == ""
    assert portion.name_aus_angabe("2 Kekse (20 g)") == ""  # Grammzahl gilt für zwei
    assert portion.name_aus_angabe("1 g (1 g)") == ""
    assert portion.name_aus_angabe(None) == ""
    produkt = openfoodfacts.umwandeln({"product_name": "Snickers", "serving_quantity": "50",
                                       "serving_size": "1 Riegel (50 g)", "nutriments": {"energy-kcal_100g": 488}})
    assert (produkt["portion_g"], produkt["portion_name"]) == (50, "Riegel")


@pytest.mark.parametrize("name, erwartet", [
    ("Döner Kebab, Fladenbrot gefüllt mit Grillfleisch (Kalb/Rind), Rohkost und Sauce", (400, "Stück")),
    ("Weizenbrötchen", (60, "Stück")),
    ("Weizenbrötchen mit Sesam", (60, "Stück")),
    ("Baguette-Brötchen mit Tomate-Mozzarella", (150, "Stück")),
    ("Roggenmischbrot", (50, "Scheibe")),
    ("Roggenvollkornknäckebrot", (10, "Scheibe")),
    ("Weizentoastbrot/Buttertoastbrot", (25, "Scheibe")),
    ("Hühnerei gekocht", (55, "Stück")),
    ("Apfel roh", (150, "Stück")),
    ("Pizza Margherita (mit Tomatensauce, Mozzarella)", (400, "Stück")),
    ("Pilsner Bier", (500, "Flasche")),
    ("Apfelsaft", (200, "Glas")),
    ("Vanilleeis", (50, "Kugel")),
    ("Apfelmus", None),
    ("Apfel getrocknet", None),
    ("Reismehl", None),
    ("Milchreis gesüßt, mit Milch 3,5 % Fett", None),
    ("Zitronensaft", None),
    ("Limburger mind. 40 % Fett i. Tr.", None),
    ("Gaisburger Marsch", None),
])
def test_typische_portionen(name, erwartet):
    assert standardportionen.vorschlag(name) == erwartet


def test_typische_portion_beim_anlegen_und_nachtraeglich(conn, nutzer):
    anna, _ = nutzer
    doener = tagebuch.lebensmittel(conn, tagebuch.lebensmittel_anlegen(conn, anna, "Döner", 230))
    assert (doener["portion_g"], doener["portion_name"]) == (400, "Stück")
    eigene = tagebuch.lebensmittel(conn, tagebuch.lebensmittel_anlegen(conn, anna, "Döner XXL", 230, portion_g=600))
    assert (eigene["portion_g"], eigene["portion_name"]) == (600, "")  # eigene Angabe gewinnt
    # Bestand von vor Schema 6: `kt portionen` füllt nur Lücken
    conn.execute("UPDATE lebensmittel SET portion_g = NULL, portion_name = ''")
    conn.execute("UPDATE lebensmittel SET portion_g = 350 WHERE id = ?", (eigene["id"],))
    tagebuch.lebensmittel_anlegen(conn, anna, "Mondgestein", 1, portion_g="")
    assert standardportionen.einsetzen(conn) == 1  # nur der Döner: XXL hat eine, Mondgestein kennt keine Regel
    assert tagebuch.lebensmittel(conn, doener["id"])["portion_g"] == 400
    assert tagebuch.lebensmittel(conn, eigene["id"])["portion_g"] == 350


def test_eintragen_in_portionen(conn, nutzer):
    anna, ben = nutzer
    brot = tagebuch.lebensmittel_anlegen(conn, anna, "Roggenbrot", 220, portion_g=50, portion_name="Scheibe")
    eintrag = tagebuch.eintragen(conn, anna, zeit.heute(), "fruehstueck", brot, portionen="1,5")
    x = conn.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag,)).fetchone()
    assert (x["menge_g"], x["portionen"], x["portion_name"]) == (75, 1.5, "Scheibe")
    assert x["kcal"] == pytest.approx(165)
    assert tagebuch.menge_text(x) == "1½ Scheiben · 75 g"
    assert tagebuch.tag(conn, ben, zeit.heute())["summe"]["kcal"] == 0  # der andere sieht es nicht
    in_gramm = tagebuch.eintragen(conn, anna, zeit.heute(), "fruehstueck", brot, menge_g=80)
    assert tagebuch.menge_text(conn.execute("SELECT * FROM eintraege WHERE id = ?", (in_gramm,)).fetchone()) == "80 g"
    ohne = tagebuch.lebensmittel_anlegen(conn, anna, "Mondgestein", 1)
    for lm, anzahl in ((ohne, 1), (brot, 0), (brot, 51), (brot, "viel")):
        with pytest.raises(Fehler):
            tagebuch.eintragen(conn, anna, zeit.heute(), "snack", lm, portionen=anzahl)


def test_portion_merken_nur_wenn_noch_keine(conn, nutzer):
    anna, _ = nutzer
    lm = tagebuch.lebensmittel_anlegen(conn, anna, "Omas Auflauf", 150)
    assert tagebuch.portion_merken(conn, lm, "320", "teller")
    assert (tagebuch.lebensmittel(conn, lm)["portion_g"], tagebuch.lebensmittel(conn, lm)["portion_name"]) == (320, "Teller")
    assert not tagebuch.portion_merken(conn, lm, "100")  # vorhandene ändert man über „Korrigieren“
    assert tagebuch.lebensmittel(conn, lm)["portion_g"] == 320


def test_korrigieren_behaelt_anzahl_nur_am_eigenen_tag(conn, nutzer):
    anna, ben = nutzer
    brot = tagebuch.lebensmittel_anlegen(conn, anna, "Roggenbrot", 200, portion_g=50, portion_name="Scheibe")
    heute, gestern = zeit.heute(), zeit.heute().replace(day=10)
    a = tagebuch.eintragen(conn, anna, heute, "abend", brot, portionen=2)
    a_gestern = tagebuch.eintragen(conn, anna, gestern, "abend", brot, portionen=2)
    b = tagebuch.eintragen(conn, ben, heute, "abend", brot, portionen=2)
    tagebuch.lebensmittel_aendern(conn, anna, brot, heute, "Roggenbrot", 200, portion_g=40, portion_name="Scheibe dünn")
    zeile = lambda i: conn.execute("SELECT * FROM eintraege WHERE id = ?", (i,)).fetchone()  # noqa: E731
    assert (zeile(a)["menge_g"], zeile(a)["portionen"], zeile(a)["kcal"]) == (80, 2, pytest.approx(160))
    assert zeile(a)["portion_name"] == "Scheibe dünn"
    assert zeile(a_gestern)["menge_g"] == zeile(b)["menge_g"] == 100  # anderer Tag, anderer Mensch: bleibt
    # Portion gelöscht: die Gramm bleiben, aus „2 Scheiben“ wird „80 g“
    tagebuch.lebensmittel_aendern(conn, anna, brot, heute, "Roggenbrot", 200, portion_g="")
    assert (zeile(a)["menge_g"], zeile(a)["portionen"]) == (80, None)


def test_ueber_das_blatt():
    anna = _konto("Anna", "test-passwort-a")
    blatt = {"X-Blatt": "1"}
    neu = anna.post("/eintrag", headers=blatt, data={
        "mahlzeit": "mittag", "neu_name": "Linsen-Dal", "neu_kcal": "120", "neu_portion": "350",
        "neu_portion_name": "schale", "menge": "2", "einheit": "portion"})
    assert neu.status_code == 200, neu.text
    seite = anna.get("/tag").text
    assert "2 Schalen · 700 g" in seite and "840" in seite
    treffer = anna.get("/suche?q=linsen").text
    assert 'data-portion="350" data-portion-name="Schale"' in treffer
    # ohne Portion: Menge in Gramm und gleich als Portion merken
    lm = anna.post("/eintrag", headers=blatt, data={"mahlzeit": "abend", "neu_name": "Omas Auflauf", "neu_kcal": "150",
                                                    "menge": "320"})
    assert lm.status_code == 200
    with db.offen() as conn:
        lm_id = conn.execute("SELECT id FROM lebensmittel WHERE name = 'Omas Auflauf'").fetchone()[0]
    antwort = anna.post("/eintrag", headers=blatt, data={"mahlzeit": "abend", "lebensmittel_id": lm_id, "menge": "300",
                                                         "einheit": "g", "portion_merken": "1", "portion_name": "Teller"})
    assert antwort.status_code == 200
    assert "1 Teller · 300 g" in anna.get("/tag").text
    # in Portionen, obwohl es keine gibt: Fehler statt falscher Zahl
    with db.offen() as conn:
        mond = tagebuch.lebensmittel_anlegen(conn, None, "Mondgestein", 1)
    fehler = anna.post("/eintrag", headers=blatt, data={"mahlzeit": "snack", "lebensmittel_id": mond, "menge": "1",
                                                        "einheit": "portion"})
    assert fehler.status_code == 400 and "keine Portion" in fehler.json()["fehler"]


def test_freunde_sehen_die_portion():
    anna = _konto("Anna", "test-passwort-a")
    ben = _konto("Ben", "test-passwort-b")
    anna.post("/eintrag", data={"mahlzeit": "mittag", "neu_name": "Döner", "neu_kcal": "230", "menge": "1",
                                "einheit": "portion"})
    with db.offen() as conn:
        anna_id = conn.execute("SELECT id FROM nutzer WHERE name = 'Anna'").fetchone()[0]
    assert "1 Stück · 400 g" in ben.get(f"/freunde/{anna_id}").text


def test_konnektor_in_portionen(links):  # noqa: F811
    a = links["anna"]
    _, text = werkzeug(a, "lebensmittel_suchen", suche="reis gekocht")
    assert "Portion: 1 Portion = 200 g" in text
    lm_id = int(text.split("[")[1].split("]")[0])
    _, text = werkzeug(a, "eintragen", mahlzeit="mittag", lebensmittel_id=lm_id, portionen=1.5)
    assert "1½ Portionen · 300 g, 390 kcal" in text
    _, text = werkzeug(a, "tag_ansehen")
    assert "1½ Portionen · 300 g" in text


def test_migration_auf_schema_6(tmp_path):
    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.executescript(
            "ALTER TABLE lebensmittel DROP COLUMN portion_name; ALTER TABLE eintraege DROP COLUMN portionen; "
            "ALTER TABLE eintraege DROP COLUMN portion_name;")
        conn.execute("PRAGMA user_version = 5")
    with db.offen(pfad) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        conn.execute("SELECT portion_name FROM lebensmittel").fetchall()
        conn.execute("SELECT portionen, portion_name FROM eintraege").fetchall()
