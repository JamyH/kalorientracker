"""Eintrag ändern: Mahlzeit und Menge (Gramm oder Portionen), Schätzungen mit kcal, nur der eigene Eintrag,
Pop-up und Seite ohne JS, Konnektor."""
import pytest
from starlette.testclient import TestClient

from kalorien.fach import claude_zugang, konten, tagebuch
from kalorien.kern import db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.app import app


def _werkzeug(token, name, **args):
    antwort = TestClient(app).post(f"/mcp/{token}", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                         "params": {"name": name, "arguments": args}})
    assert antwort.status_code == 200, antwort.text
    ergebnis = antwort.json()["result"]
    return ergebnis, "\n".join(x.get("text", "") for x in ergebnis["content"])


@pytest.fixture
def brot(conn, nutzer):
    """Lebensmittel mit Portion: 250 kcal je 100 g, 1 Scheibe = 50 g."""
    lm = tagebuch.lebensmittel_anlegen(conn, nutzer[0], "Vollkornbrot", 250, 8, 40, 3, portion_g=50,
                                       portion_name="Scheibe")
    conn.commit()
    return lm


def test_menge_mahlzeit_und_portionen(conn, nutzer, brot):
    anna, ben = nutzer
    eid = tagebuch.eintragen(conn, anna, zeit.heute(), "fruehstueck", brot, menge_g=100)
    x = tagebuch.eintrag_aendern(conn, anna, eid, mahlzeit="abend", menge_g="150")
    assert (x["mahlzeit"], x["menge_g"], x["kcal"], x["eiweiss"], x["portionen"]) == ("abend", 150, 375, 12, None)
    x = tagebuch.eintrag_aendern(conn, anna, eid, portionen="3")
    assert (x["menge_g"], x["portionen"], x["portion_name"], x["kcal"]) == (150, 3, "Scheibe", 375)
    assert tagebuch.menge_text(x) == "3 Scheiben · 150 g"
    # Werte von damals bleiben: Lebensmittel später korrigiert, Menge ändern rechnet im Verhältnis
    tagebuch.lebensmittel_aendern(conn, anna, brot, zeit.heute().replace(day=1), "Vollkornbrot", "300", "8", "40", "3",
                                  "50", portion_name="Scheibe")
    x = tagebuch.eintrag_aendern(conn, anna, eid, menge_g="75")
    assert x["kcal"] == pytest.approx(187.5) and x["portionen"] is None
    # nur der eigene Eintrag, Eingaben geprüft
    with pytest.raises(Fehler):
        tagebuch.eintrag_aendern(conn, ben, eid, menge_g="10")
    for falsch in ({"menge_g": "0"}, {"mahlzeit": "nachts"}, {"portionen": "99"}):
        with pytest.raises(Fehler):
            tagebuch.eintrag_aendern(conn, anna, eid, **falsch)
    assert tagebuch.eintrag(conn, anna, eid)["menge_g"] == 75


def test_schaetzung_menge_und_kcal(conn, nutzer):
    anna, _ = nutzer
    eid = tagebuch.schaetzung_eintragen(conn, anna, zeit.heute(), "mittag", "Pizza", 300, 800, 30, 90, 30)
    x = tagebuch.eintrag_aendern(conn, anna, eid, menge_g="150", kcal="800")  # kcal unverändert mitgeschickt
    assert (x["kcal"], x["eiweiss"]) == (400, 15)
    x = tagebuch.eintrag_aendern(conn, anna, eid, kcal="450")
    assert (x["kcal"], x["menge_g"]) == (450, 150)
    with pytest.raises(Fehler):
        tagebuch.eintrag_aendern(conn, anna, eid, portionen="2")  # Schätzung hat keine Portion


@pytest.fixture
def browser():
    with db.offen() as conn:
        code = konten.einladung_anlegen(conn)
        code_ben = konten.einladung_anlegen(conn)
    anna = TestClient(app, follow_redirects=False)
    anna.post(f"/einladung/{code}", data={"name": "Anna", "passwort": "test-passwort-a"})
    anna.post("/eintrag", data={"d": "2026-11-11", "mahlzeit": "mittag", "neu_name": "Toast", "neu_kcal": "260",
                                "neu_portion": "30", "neu_portion_name": "Scheibe", "menge_g": "60"})
    ben = TestClient(app, follow_redirects=False)
    ben.post(f"/einladung/{code_ben}", data={"name": "Ben", "passwort": "test-passwort-b"})
    with db.offen() as conn:
        eid = conn.execute("SELECT id FROM eintraege").fetchone()[0]
    return anna, ben, eid


def test_popup_und_speichern(browser):
    anna, ben, eid = browser
    pop = anna.get(f"/eintrag/{eid}?d=2026-11-11&pop=1").text
    assert not pop.startswith("<!doctype") and f'action="/eintrag/{eid}"' in pop and 'value="mittag" checked' in pop
    assert "Scheiben" in pop and "Lebensmittel korrigieren" in pop and "style=" not in pop
    antwort = anna.post(f"/eintrag/{eid}", data={"d": "2026-11-11", "mahlzeit": "abend", "menge": "3",
                                                 "einheit": "portion"})
    assert antwort.status_code == 303 and antwort.headers["location"].startswith("/tag?d=2026-11-11")
    tag = anna.get("/tag?d=2026-11-11").text
    assert "3 Scheiben · 90 g" in tag and "234" in tag  # 90 g × 2,6 kcal
    fehler = anna.post(f"/eintrag/{eid}", data={"d": "2026-11-11", "mahlzeit": "abend", "menge": "abc"})
    assert fehler.status_code == 400 and "Eintrag ändern" in fehler.text
    # Ben kommt an Annas Eintrag nicht ran
    assert ben.get(f"/eintrag/{eid}?pop=1").status_code == 303
    assert ben.post(f"/eintrag/{eid}", data={"menge": "1000"}).status_code == 303
    assert "3 Scheiben · 90 g" in anna.get("/tag?d=2026-11-11").text


def test_konnektor(conn, nutzer):
    anna, ben = nutzer
    token_anna, token_ben = claude_zugang.anlegen(conn, anna), claude_zugang.anlegen(conn, ben)
    eid = tagebuch.schaetzung_eintragen(conn, anna, zeit.heute(), "abend", "Pizza", 300, 800)
    conn.commit()
    _, text = _werkzeug(token_anna, "eintrag_aendern", eintrag_id=eid, menge_g=150, mahlzeit="mittag")
    assert "400 kcal" in text and "Mittagessen" in text
    ergebnis, _ = _werkzeug(token_ben, "eintrag_aendern", eintrag_id=eid, menge_g=10)
    assert ergebnis["isError"] is True
