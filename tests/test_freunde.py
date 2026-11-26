from datetime import date, timedelta

from starlette.testclient import TestClient

from kalorien.fach import freunde, konten, tagebuch
from kalorien.kern import db, zeit
from kalorien.web.app import app

HEUTE = date(2026, 11, 11)


def test_streak_zaehlt_tage_am_stueck():
    tage = {HEUTE - timedelta(days=i) for i in (0, 1, 2, 4)}
    assert freunde.streak(tage, HEUTE) == 3
    # heute noch leer: die Streak von gestern läuft weiter, reißt erst morgen
    assert freunde.streak(tage - {HEUTE}, HEUTE) == 2
    assert freunde.streak({HEUTE - timedelta(days=2)}, HEUTE) == 0
    assert freunde.streak(set(), HEUTE) == 0


def test_uebersicht(conn, nutzer):
    anna, ben = nutzer
    lm = tagebuch.lebensmittel_anlegen(conn, anna, "Apfel", "52")
    heute = zeit.heute()
    for i in range(3):
        tagebuch.eintragen(conn, ben, heute - timedelta(days=i), "snack", lm, 100)
    tagebuch.eintragen(conn, ben, heute + timedelta(days=1), "snack", lm, 100)  # Zukunft zählt nicht
    tagebuch.eintragen(conn, anna, heute - timedelta(days=1), "snack", lm, 200)
    tagebuch.ziel_setzen(conn, ben, 2000)

    liste = freunde.uebersicht(conn, anna, heute)
    assert [p["name"] for p in liste] == ["Anna", "Ben"]  # man selbst immer zuerst
    a, b = liste
    assert (a["ich"], a["eintraege"], a["streak"], a["ziel"]) == (True, 0, 1, None)
    assert (b["ich"], b["eintraege"], b["kcal"], b["streak"], b["ziel"]) == (False, 1, 52, 3, 2000)
    assert freunde.tag_von(conn, ben, heute)["streak"] == 3


def _browser(name: str) -> TestClient:
    browser = TestClient(app, follow_redirects=False)
    assert browser.post("/anmelden", data={"name": name, "passwort": f"test-passwort-{name[0].lower()}"}).status_code == 303
    return browser


def test_freunde_seite_nur_ansehen(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        lm = tagebuch.lebensmittel_anlegen(conn, anna_id, "Nudeln <i>", "350")
        tagebuch.eintragen(conn, anna_id, zeit.heute(), "mittag", lm, 200)
    anna, ben = _browser("Anna"), _browser("Ben")

    seite = ben.get("/freunde").text
    assert 'aria-current="page"' in seite and "Ben <small>(du)</small>" in seite
    assert f'href="/freunde/{anna_id}" data-pop' in seite and "<b>700</b> kcal" in seite
    assert "heute noch nichts" in seite  # Ben selbst

    pop = ben.get(f"/freunde/{anna_id}?pop=1").text
    assert "Anna · heute" in pop and "Nudeln &lt;i&gt;" in pop and "Mittagessen" in pop
    assert "loeschen" not in pop and "/lebensmittel/" not in pop  # nur ansehen
    assert "Anna · heute" in ben.get(f"/freunde/{anna_id}").text  # ohne JS: ganze Seite

    # ändern kann Ben bei Anna weiterhin nichts
    eintrag_id = anna.get("/tag").text.split('name="id" value="')[1].split('"')[0]
    ben.post("/eintrag/loeschen", data={"id": eintrag_id})
    assert "Nudeln" in anna.get("/tag").text

    assert ben.get(f"/freunde/{ben_id}").headers["location"] == "/tag"
    assert ben.get("/freunde/999").headers["location"].startswith("/freunde?f=")
    assert TestClient(app, follow_redirects=False).get("/freunde").headers["location"] == "/anmelden"


def test_allein_hinweis():
    with db.offen() as conn:
        konten.konto_anlegen(conn, konten.einladung_anlegen(conn), "Anna", "test-passwort-a")
    assert "Noch niemand sonst dabei" in _browser("Anna").get("/freunde").text
