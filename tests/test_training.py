"""Training: Übungen (gemeinsam), Sätze und Körpergewicht (privat je Nutzer), kcal-Schätzung, wger-Import,
Seiten, Freunde und Migration 6 → 7."""
from datetime import date, timedelta

import pytest
from starlette.testclient import TestClient

from kalorien.fach import fortschritt, freunde, tagebuch, training, verbrauch, wger
from kalorien.kern import db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.app import app

HEUTE = date(2026, 11, 11)


def _browser(name: str) -> TestClient:
    browser = TestClient(app, follow_redirects=False)
    assert browser.post("/anmelden", data={"name": name, "passwort": f"test-passwort-{name[0].lower()}"}).status_code == 303
    return browser


def _wger(nr, name_de="", name_en="Bench Press", kategorie=11, geraete=(1, 8), muskeln=(4,), lizenz="CC-BY-SA 4"):
    uebersetzungen = [{"language": 2, "name": name_en, "license_author": "jemand"}]
    if name_de:
        uebersetzungen.append({"language": 1, "name": name_de, "license_author": "wger.de"})
    return {"id": nr, "category": {"id": kategorie}, "equipment": [{"id": g} for g in geraete],
            "muscles": [{"id": m} for m in muskeln], "license": {"short_name": lizenz}, "translations": uebersetzungen}


# ---------- Fachlogik ----------

def test_uebung_anlegen_und_doppelt(conn, nutzer):
    anna, ben = nutzer
    u, schon = training.uebung_neu(conn, anna, "Bankdrücken")
    assert not schon
    assert training.uebung_neu(conn, ben, "  bankdrucken ") == (u, True)  # gibt es schon, für alle
    with pytest.raises(Fehler):
        training.uebung_neu(conn, anna, "   ")
    assert [x["name"] for x in training.uebungen_suchen(conn, ben, "bank")] == ["Bankdrücken"]


def test_saetze_sind_privat(conn, nutzer):
    anna, ben = nutzer
    u = training.uebung_anlegen(conn, anna, "Kniebeuge")
    s = training.satz_speichern(conn, anna, HEUTE, u, "80", "8")
    training.satz_speichern(conn, anna, HEUTE, u, "82,5", "6")
    assert [x["name"] for x in training.tag(conn, anna, HEUTE)] == ["Kniebeuge"]
    assert training.tag(conn, ben, HEUTE) == []
    # Ben kann Annas Satz weder ändern noch löschen
    with pytest.raises(Fehler):
        training.satz_speichern(conn, ben, HEUTE, u, "100", "1", satz_id=s)
    assert not training.satz_loeschen(conn, ben, s)
    assert training.satz(conn, ben, s) is None
    assert training.satz(conn, anna, s)["gewicht_kg"] == 80
    training.satz_speichern(conn, anna, HEUTE, u, "85", "5", satz_id=s)
    assert training.satz(conn, anna, s)["gewicht_kg"] == 85
    assert training.satz_loeschen(conn, anna, s)
    # Körpergewicht auch privat
    verbrauch.koerpergewicht_setzen(conn, anna, "80,4", HEUTE)
    assert verbrauch.koerpergewicht_am(conn, anna, HEUTE) == 80.4
    assert verbrauch.koerpergewicht_am(conn, ben, HEUTE) is None
    assert verbrauch.koerpergewicht_am(conn, anna, HEUTE - timedelta(days=1)) is None


def test_eingaben_pruefen(conn, nutzer):
    anna, _ = nutzer
    u = training.uebung_anlegen(conn, anna, "Klimmzüge", koerpergewicht=True)
    for kg, wdh in (("", "0"), ("abc", "5"), ("", "2,5"), ("600", "5"), ("", "")):
        with pytest.raises(Fehler):
            training.satz_speichern(conn, anna, HEUTE, u, kg, wdh)
    with pytest.raises(Fehler):
        training.satz_speichern(conn, anna, HEUTE, 999, "10", "5")
    with pytest.raises(Fehler):
        verbrauch.koerpergewicht_setzen(conn, anna, "12")
    s = training.satz_speichern(conn, anna, HEUTE, u, "", "12")  # ohne Gewicht = Körpergewicht
    assert training.satz_text(training.satz(conn, anna, s), True) == "× 12"
    s = training.satz_speichern(conn, anna, HEUTE, u, "10", "8")
    assert training.satz_text(training.satz(conn, anna, s), True) == "+10 kg × 8"
    assert training.satz_text({"gewicht_kg": 82.5, "wiederholungen": 6, "dauer_s": None, "seite": ""}) == "82,5 kg × 6"


def test_vorschlag_letztes_mal_bestleistung(conn, nutzer):
    anna, ben = nutzer
    u = training.uebung_anlegen(conn, anna, "Bankdrücken")
    bank = training.uebung(conn, u)
    assert fortschritt.vorschlag(conn, anna, bank, HEUTE) == (None, 10, "")
    vorgestern = HEUTE - timedelta(days=2)
    training.satz_speichern(conn, anna, vorgestern, u, "70", "10")
    training.satz_speichern(conn, anna, vorgestern, u, "75", "8")
    training.satz_speichern(conn, ben, HEUTE - timedelta(days=1), u, "120", "3")  # Bens zählt nicht für Anna
    # letztes Mal mit dem höchsten Gewicht alle Wdh. geschafft: 2,5 kg mehr
    kg, wdh, grund = fortschritt.vorschlag(conn, anna, bank, HEUTE)
    assert (kg, wdh) == (77.5, 8) and "2,5 kg mehr" in grund
    tag, saetze = training.letztes_mal(conn, anna, u, HEUTE)
    assert tag == vorgestern and len(saetze) == 2
    beste = fortschritt.bester_satz(conn, anna, bank)
    assert (beste["gewicht_kg"], beste["wiederholungen"]) == (75, 8)  # 1RM ≈ 95 schlägt 70 × 10 ≈ 93,3
    vorher = fortschritt.kennzahlen(conn, anna, bank)
    neu = training.satz_speichern(conn, anna, HEUTE, u, "75", "9")
    assert fortschritt.rekord_text(bank, training.satz(conn, anna, neu), vorher).startswith("Neue Bestleistung: 1RM")
    assert fortschritt.vorschlag(conn, anna, bank, HEUTE) == (75, 9, "")  # wie der letzte Satz heute
    gleich = {"gewicht_kg": 75, "wiederholungen": 8, "art": "normal"}
    assert fortschritt.rekord_text(bank, gleich, fortschritt.kennzahlen(conn, anna, bank)) is None
    assert fortschritt.rekord_text(bank, {"gewicht_kg": 20, "wiederholungen": 5, "art": "normal"}, None) is None


def test_kcal_schaetzung(conn, nutzer):
    anna, _ = nutzer
    u = training.uebung_anlegen(conn, anna, "Kniebeuge")
    assert verbrauch.kcal_schaetzung(conn, anna, HEUTE) == 0
    training.satz_speichern(conn, anna, HEUTE, u, "80", "8")
    assert verbrauch.kcal_schaetzung(conn, anna, HEUTE) is None  # Körpergewicht fehlt
    verbrauch.koerpergewicht_setzen(conn, anna, "80", HEUTE)
    # ein Satz = 2,5 Minuten: 2,5 × 80 kg × 2,5/60 h
    assert verbrauch.kcal_schaetzung(conn, anna, HEUTE) == pytest.approx(2.5 * 80 * 2.5 / 60)
    assert verbrauch.kcal_tage(conn, anna, HEUTE - timedelta(days=3), HEUTE) == {
        HEUTE: pytest.approx(2.5 * 80 * 2.5 / 60)}


def test_dauer():
    assert verbrauch.dauer_min([]) == 0
    # alles auf einmal hinterher eingetragen: 2,5 Minuten je Satz
    assert verbrauch.dauer_min(["2026-11-11T17:00:00"] * 4) == 10
    # 3 Sätze im Abstand von 3 Minuten, dann eine Stunde Pause (zählt 10 Minuten), noch ein Satz
    zeiten = ["2026-11-11T17:00:00", "2026-11-11T17:03:00", "2026-11-11T17:06:00", "2026-11-11T18:06:00"]
    assert verbrauch.dauer_min(zeiten) == 3 + 3 + 10 + 2


# ---------- wger ----------

def test_wger_umwandeln():
    u = wger.umwandeln(_wger(1, "Bankdrücken LH"))
    assert u == {"code": "1", "name": "Bankdrücken LH", "kategorie": "brust", "muskeln": "Brust",
                 "geraet": "Langhantel, Bank", "koerpergewicht": False, "lizenz": "CC-BY-SA 4", "autor": "wger.de"}
    englisch = wger.umwandeln(_wger(2, name_en="leg curls (Custom)", geraete=(), kategorie=9))
    assert englisch["name"] == "Leg curls" and englisch["autor"] == "jemand" and englisch["kategorie"] == "beine"
    assert wger.umwandeln(_wger(3, "Klimmzüge", geraete=(6,), kategorie=12))["koerpergewicht"]
    assert wger.umwandeln(_wger(4, "Laufen", kategorie=15)) is None  # Cardio vorerst nicht
    assert wger.umwandeln({"id": 5, "translations": [{"language": 4, "name": "Press de banca"}]}) is None
    assert wger.umwandeln({"translations": []}) is None


def test_wger_importieren_wiederholbar(conn, nutzer):
    anna, _ = nutzer
    training.uebung_anlegen(conn, anna, "Kniebeuge")
    daten = [_wger(1, "Bankdrücken"), _wger(2, "Kniebeuge"), _wger(3, name_en="Deadlift"), _wger(4, "bankdrucken")]
    assert wger.importieren(conn, daten) == (2, 0, 2)  # Kniebeuge gab es schon, „bankdrucken“ = doppelt
    assert wger.importieren(conn, daten) == (0, 2, 2)
    zeile = conn.execute("SELECT * FROM uebungen WHERE quelle = 'wger' AND quelle_code = '1'").fetchone()
    assert (zeile["name"], zeile["lizenz"], zeile["nutzer_id"]) == ("Bankdrücken", "CC-BY-SA 4", None)


def test_wger_holen_ist_in_tests_gesperrt():
    with pytest.raises(AssertionError):
        wger.holen()


# ---------- Seiten ----------

def test_training_seite_ablauf(nutzer):
    anna_id, _ = nutzer
    with db.offen() as conn:
        u = training.uebung_anlegen(conn, None, "Bankdrücken <b>", kategorie="brust", geraet="Langhantel")
    anna = _browser("Anna")
    seite = anna.get("/training").text
    assert "Noch kein Training" in seite and 'href="/training"' in seite and "/training.js?v=" in seite
    assert 'aria-current="page"' in seite and "Übung hinzufügen" in seite

    # Suche liefert Treffer mit Link aufs Pop-up
    assert f'href="/training/uebung/{u}?d=2026-11-11"' in anna.get("/training/suche?q=bank&d=2026-11-11").text
    assert anna.get("/training/suche").text == ""  # noch nichts gemacht, niemand sonst

    pop = anna.get(f"/training/uebung/{u}?d=2026-11-11&pop=1").text
    assert "Bankdrücken &lt;b&gt;" in pop and "Noch kein Satz" in pop and 'name="wiederholungen" inputmode="numeric" value="10"' in pop

    # Satz speichern aus dem Pop-up (JSON, Pop-up bleibt offen)
    antwort = anna.post("/training/satz", data={"uebung_id": u, "d": "2026-11-11", "gewicht": "80", "wiederholungen": "8"},
                        headers={"X-Blatt": "1"})
    assert antwort.status_code == 200 and antwort.json()["meldung"] == "Satz gespeichert"
    assert "80 kg × 8" in antwort.json()["html"] and 'value="80"' in antwort.json()["html"]
    antwort = anna.post("/training/satz", data={"uebung_id": u, "d": "2026-11-11", "gewicht": "85", "wiederholungen": "8"},
                        headers={"X-Blatt": "1"})
    assert antwort.json()["meldung"] == "Neue Bestleistung: 1RM ≈ 107,7 kg!"
    fehler = anna.post("/training/satz", data={"uebung_id": u, "d": "2026-11-11", "gewicht": "x", "wiederholungen": "8"},
                       headers={"X-Blatt": "1"})
    assert fehler.status_code == 400 and "keine Zahl" in fehler.json()["fehler"]

    # ohne JS: normales Formular mit Weiterleitung
    antwort = anna.post("/training/satz", data={"uebung_id": u, "d": "2026-11-11", "gewicht": "85", "wiederholungen": "6"})
    assert antwort.status_code == 303 and antwort.headers["location"].startswith(f"/training/uebung/{u}?d=2026-11-11&m=")

    seite = anna.get("/training").text
    assert "3 Sätze" in seite and "85 kg × 6" in seite and "fehlt dein Körpergewicht" in seite
    assert "style=" not in seite and "onclick" not in seite
    assert "Zuletzt gemacht" in anna.get("/training/suche").text

    # Körpergewicht: danach gibt es eine Schätzung, die auf der Tagesseite vom Gegessenen abgezogen wird
    assert anna.post("/koerpergewicht", data={"kg": "80", "d": "2026-11-11"}).status_code == 303
    assert "kcal verbrannt" in anna.get("/training").text
    anna.post("/ziel", data={"kcal": "2000"})
    tag = anna.get("/tag").text
    # 3 Sätze × 2,5 min × 80 kg × 2,5 MET = 25; nichts gegessen → netto 0, Ziel bleibt 2.000, 2.000 übrig
    assert "0 gegessen − 25 kcal Training" in tag and "<b>0</b> von 2.000 kcal" in tag


def test_satz_loeschen_und_aendern_ueber_seite(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        u = training.uebung_anlegen(conn, None, "Kreuzheben")
        s = training.satz_speichern(conn, anna_id, zeit.heute(), u, "100", "5")
    anna, ben = _browser("Anna"), _browser("Ben")
    # Ben kann Annas Satz nicht löschen oder ändern
    assert ben.post("/training/satz/loeschen", data={"id": s}, headers={"X-Blatt": "1"}).status_code == 400
    antwort = ben.post("/training/satz", data={"uebung_id": u, "satz_id": s, "gewicht": "1", "wiederholungen": "1"},
                       headers={"X-Blatt": "1"})
    assert antwort.status_code == 400
    assert "100 kg × 5" in anna.get("/training").text
    antwort = anna.post("/training/satz", data={"uebung_id": u, "satz_id": s, "gewicht": "100", "wiederholungen": "6"},
                        headers={"X-Blatt": "1"})
    assert antwort.json()["meldung"] == "Geändert" and "100 kg × 6" in antwort.json()["html"]
    antwort = anna.post("/training/satz/loeschen", data={"id": s}, headers={"X-Blatt": "1"})
    assert antwort.json()["meldung"] == "Gelöscht" and "Noch kein Satz" in antwort.json()["html"]
    assert anna.post("/training/satz/loeschen", data={"id": s}).headers["location"].startswith("/training?")


def test_neue_uebung_ueber_seite(nutzer):
    anna, ben = _browser("Anna"), _browser("Ben")
    antwort = anna.post("/training/uebung/neu", data={"name": "Hip Thrust", "koerpergewicht": "1", "d": "2026-11-11"},
                        headers={"X-Blatt": "1"})
    assert antwort.json()["meldung"] == "Übung angelegt" and antwort.json()["pop"].startswith("/training/uebung/")
    antwort = ben.post("/training/uebung/neu", data={"name": "hip thrust", "d": "2026-11-11"}, headers={"X-Blatt": "1"})
    assert antwort.json()["meldung"] == "Die Übung gab es schon"
    assert anna.post("/training/uebung/neu", data={"name": ""}, headers={"X-Blatt": "1"}).status_code == 400
    assert ben.get("/training/uebung/999").headers["location"].startswith("/training?d=")


def test_freunde_sehen_training(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        u = training.uebung_anlegen(conn, None, "Klimmzüge", koerpergewicht=True)
        training.satz_speichern(conn, anna_id, zeit.heute(), u, "", "10")
        liste = freunde.uebersicht(conn, ben_id, zeit.heute())
    assert [p["saetze"] for p in liste] == [0, 1]  # Ben selbst zuerst
    ben = _browser("Ben")
    assert "heute trainiert" in ben.get("/freunde").text
    pop = ben.get(f"/freunde/{anna_id}?pop=1").text
    assert "Klimmzüge" in pop and "× 10" in pop and "/training/satz" not in pop  # nur ansehen


def test_verlauf_ziel_mit_training(nutzer):
    anna_id, _ = nutzer
    with db.offen() as conn:
        u = training.uebung_anlegen(conn, None, "Kniebeuge")
        lm = tagebuch.lebensmittel_anlegen(conn, anna_id, "Reis", "350")
        tagebuch.eintragen(conn, anna_id, zeit.heute(), "mittag", lm, 100)
        tagebuch.ziel_setzen(conn, anna_id, 2000)
        verbrauch.koerpergewicht_setzen(conn, anna_id, "96")
        for _ in range(2):
            training.satz_speichern(conn, anna_id, zeit.heute(), u, "60", "10")
    # 2 Sätze = 5 min × 96 kg × 2,5 MET = 20 kcal
    seite = _browser("Anna").get("/verlauf").text
    # netto wie MyFitnessPal/Yazio: 350 gegessen − 20 Sport = 330 gegen das feste Ziel 2.000
    assert "<b>330</b> / 2.000 kcal" in seite and '350 gegessen <span class="sport">− 20 Sport</span>' in seite
    assert "<b>330</b> kcal netto im Schnitt" in seite  # Säulen und Schnitt ebenfalls netto


def test_migration_auf_schema_7(tmp_path):
    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.executescript("DROP TABLE saetze; DROP TABLE uebungen; DROP TABLE koerpergewicht;")
        conn.execute("PRAGMA user_version = 6")
    with db.offen(pfad) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert conn.execute("SELECT COUNT(*) FROM uebungen").fetchone()[0] == 0
        assert {"gewicht_kg", "wiederholungen"} <= {z[1] for z in conn.execute("PRAGMA table_info(saetze)")}



def test_gewicht_verlauf_trend(conn, nutzer):
    """Gewicht je Tag mit Verlauf; Trend erst ab einer Woche, aus Wochenschnitten. Der andere sieht nichts davon."""
    anna, ben = nutzer
    verbrauch.koerpergewicht_setzen(conn, anna, "73,0", HEUTE - timedelta(days=10))
    assert verbrauch.gewicht_trend(verbrauch.koerpergewicht_verlauf(conn, anna, HEUTE - timedelta(days=10))) is None
    verbrauch.koerpergewicht_setzen(conn, anna, "72,6", HEUTE - timedelta(days=9))
    verbrauch.koerpergewicht_setzen(conn, anna, "72,2", HEUTE - timedelta(days=1))
    verbrauch.koerpergewicht_setzen(conn, anna, "72,1", HEUTE)
    punkte = verbrauch.koerpergewicht_verlauf(conn, anna, HEUTE)
    assert punkte[0] == (HEUTE - timedelta(days=10), 73.0) and punkte[-1] == (HEUTE, 72.1)
    # letzte 7 Tage: (72,2 + 72,1) / 2 ≈ 72,15; erste 7 Tage: (73,0 + 72,6) / 2 = 72,8
    trend = verbrauch.gewicht_trend(punkte)
    assert trend["schnitt"] == pytest.approx(72.15, abs=0.1) and trend["diff"] == pytest.approx(-0.65, abs=0.1)
    assert verbrauch.koerpergewicht_verlauf(conn, ben, HEUTE) == []


def test_gewicht_im_verlauf_eintragen(nutzer):
    anna = _browser("Anna")
    assert "Noch nichts eingetragen" in anna.get("/verlauf").text
    antwort = anna.post("/koerpergewicht", data={"kg": "72,1", "d": HEUTE.isoformat(), "zurueck": "verlauf"})
    assert antwort.status_code == 303 and antwort.headers["location"].startswith("/verlauf")
    seite = anna.get("/verlauf").text
    assert "Heute: 72,1 kg" in seite and "style=" not in seite
    assert "Heute noch nicht gewogen" in _browser("Ben").get("/verlauf").text


def test_gewicht_auf_der_tagesseite_und_stand(nutzer):
    """Tagesseite: Gewicht des Tages zeigen und eintragen, zurück zum Tag. Mehr: welcher Code-Stand läuft."""
    anna = _browser("Anna")
    tag = anna.get("/tag").text
    assert "Heute noch nicht gewogen" in tag and 'name="zurueck" value="tag"' in tag
    gestern = (HEUTE - timedelta(days=1)).isoformat()
    antwort = anna.post("/koerpergewicht", data={"kg": "72,4", "d": gestern, "zurueck": "tag"})
    assert antwort.status_code == 303 and antwort.headers["location"].startswith(f"/tag?d={gestern}")
    assert "<b>72,4 kg</b>" in anna.get(f"/tag?d={gestern}").text
    heute = anna.get("/tag").text  # heute nicht gewogen, der Wert von gestern steht als Vorschlag im Feld
    assert "Heute noch nicht gewogen" in heute and 'value="72,4"' in heute
    assert "tag-gewicht" not in anna.get(f"/tag?d={(HEUTE + timedelta(days=1)).isoformat()}").text  # keine Zukunft
    assert "Stand: " in anna.get("/mehr").text
