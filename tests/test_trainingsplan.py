"""Training ausgebaut (Schema 8): mehrere Sätze auf einmal, Art/RIR/Seite, Cardio, Tagesplan (Reihenfolge,
geplante Sätze, Supersatz, tauschen, entfernen), Uhr, Notizen, Pause, Vorlagen, „wie letztes Mal“, Fortschritt
(1RM, Bestleistung, Vorschlag, Aufwärmen, Woche je Muskel), Seiten, Export, Konnektor und Migration 7 → 8.
Überall: der andere sieht und ändert nichts davon."""
from datetime import date, timedelta
from urllib.parse import unquote

import pytest
from starlette.testclient import TestClient

from kalorien.fach import claude_zugang, fortschritt, training, trainingsplan, verbrauch
from kalorien.kern import db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.app import app
from tests.test_claude import werkzeug

HEUTE = date(2026, 11, 11)
GESTERN = HEUTE - timedelta(days=1)


def _browser(name: str) -> TestClient:
    browser = TestClient(app, follow_redirects=False)
    assert browser.post("/anmelden", data={"name": name, "passwort": f"test-passwort-{name[0].lower()}"}).status_code == 303
    return browser


def _ziel(antwort) -> str:
    """Wohin weitergeleitet wird, mit lesbarer Meldung."""
    return unquote(antwort.headers["location"])


def _uebungen(conn):
    return (training.uebung_anlegen(conn, None, "Bankdrücken", kategorie="brust", geraet="Langhantel, Bank"),
            training.uebung_anlegen(conn, None, "Rudern", kategorie="ruecken", geraet="Kurzhantel"),
            training.uebung_anlegen(conn, None, "Klimmzüge", koerpergewicht=True, kategorie="ruecken"))


# ---------- Sätze ----------

def test_mehrere_saetze_art_rir_seite(conn, nutzer):
    anna, ben = nutzer
    bank, rudern, _ = _uebungen(conn)
    letzter = training.satz_speichern(conn, anna, HEUTE, bank, "80", "8", anzahl="3", rir="2")
    saetze = training.saetze_am(conn, anna, bank, HEUTE)
    assert len(saetze) == 3 and saetze[-1]["id"] == letzter and all(s["rir"] == 2 for s in saetze)
    w = training.satz(conn, anna, training.satz_speichern(conn, anna, HEUTE, bank, "40", "10", art="aufwaermen"))
    assert training.satz_lang(w) == "40 kg × 10 (Aufwärmen)"
    links = training.satz(conn, anna, training.satz_speichern(conn, anna, HEUTE, rudern, "20", "10", seite="links"))
    assert training.satz_text(links) == "L 20 kg × 10"
    for falsch in ({"art": "quatsch"}, {"seite": "oben"}, {"rir": "1,5"}, {"anzahl": "50"}, {"anzahl": "0"}):
        with pytest.raises(Fehler):
            training.satz_speichern(conn, anna, HEUTE, bank, "80", "8", **falsch)
    # Ändern übernimmt Art und RIR, Ben darf nichts
    training.satz_speichern(conn, anna, HEUTE, bank, "80", "8", letzter, art="versagen", rir="0")
    assert training.satz_zusatz(training.satz(conn, anna, letzter)) == "Bis zum Versagen · RIR 0"
    with pytest.raises(Fehler):
        training.satz_speichern(conn, ben, HEUTE, bank, "1", "1", letzter)
    assert training.tag(conn, ben, HEUTE) == []


def test_cardio(conn, nutzer):
    anna, _ = nutzer
    assert training.cardio_grundbestand(conn) == len(training.CARDIO_GRUNDBESTAND)
    assert training.cardio_grundbestand(conn) == 0  # nur was fehlt
    band = training.uebungen_suchen(conn, anna, "laufband")[0]
    assert band["cardio"] and band["kategorie"] == "cardio"
    with pytest.raises(Fehler):
        training.satz_speichern(conn, anna, HEUTE, band["id"])  # Dauer fehlt
    s = training.satz(conn, anna, training.satz_speichern(conn, anna, HEUTE, band["id"], dauer_min="30", strecke_km="5,2"))
    assert training.satz_text(s) == "30 min · 5,2 km" and s["wiederholungen"] is None
    assert training.dauer_text(750) == "12:30 min" and training.dauer_text(3900) == "1:05 h"
    # kcal: Laufband mit Strecke → Tempo 10,4 km/h, ACSM Laufen: (3,5 + 0,2 × 173,3) / 3,5 = 10,9 MET, 80 kg, 30 min
    verbrauch.koerpergewicht_setzen(conn, anna, "80", HEUTE)
    assert verbrauch.kcal_schaetzung(conn, anna, HEUTE) == pytest.approx((38.1667 / 3.5 - 1) * 80 * 0.5, rel=1e-3)
    assert verbrauch.cardio_met("Laufband") == 9  # ohne Strecke nach dem Namen
    assert verbrauch.cardio_met("Rudergerät") == 7 and verbrauch.cardio_met("Irgendwas") == verbrauch.MET_CARDIO_SONST
    assert fortschritt.cardio_vorschlag(conn, anna, band, HEUTE + timedelta(days=1)) == (30, 5.2)
    vorher = fortschritt.kennzahlen(conn, anna, band)
    neu = training.satz(conn, anna, training.satz_speichern(conn, anna, HEUTE, band["id"], dauer_min="20", strecke_km="6"))
    assert fortschritt.rekord_text(band, neu, vorher) == "Neue Bestleistung: weiteste Strecke!"
    assert fortschritt.verlauf(conn, anna, band, HEUTE) == ("km", [(HEUTE, 11.2)])


# ---------- Tagesplan ----------

def test_tagesplan_reihenfolge_supersatz_tauschen(conn, nutzer):
    anna, ben = nutzer
    bank, rudern, klimmzug = _uebungen(conn)
    training.satz_speichern(conn, anna, GESTERN, bank, "80", "8", anzahl=4)
    # neu am Tag: geplant wie beim letzten Mal (4 × 8), sonst 3 Sätze
    assert trainingsplan.hinzufuegen(conn, anna, HEUTE, bank)
    assert not trainingsplan.hinzufuegen(conn, anna, HEUTE, bank)
    trainingsplan.hinzufuegen(conn, anna, HEUTE, rudern)
    tag = training.tag(conn, anna, HEUTE)
    assert [(u["name"], u["ziel_saetze"], u["ziel_wdh"]) for u in tag] == [("Bankdrücken", 4, 8), ("Rudern", 3, None)]
    assert training.tag(conn, ben, HEUTE) == []
    # erster Satz einer neuen Übung hängt sie hinten an
    training.satz_speichern(conn, anna, HEUTE, klimmzug, "", "10")
    assert [u["name"] for u in training.tag(conn, anna, HEUTE)] == ["Bankdrücken", "Rudern", "Klimmzüge"]
    assert trainingsplan.verschieben(conn, anna, HEUTE, klimmzug, -1)
    assert not trainingsplan.verschieben(conn, anna, HEUTE, bank, -1)
    assert [u["name"] for u in training.tag(conn, anna, HEUTE)] == ["Bankdrücken", "Klimmzüge", "Rudern"]
    trainingsplan.ziel_setzen(conn, anna, HEUTE, rudern, 2)
    with pytest.raises(Fehler):
        trainingsplan.ziel_setzen(conn, anna, HEUTE, rudern, 0)
    # Supersatz: Rudern im Wechsel mit Klimmzügen; die erste Übung kann keinen haben
    with pytest.raises(Fehler):
        trainingsplan.supersatz_umschalten(conn, anna, HEUTE, bank)
    assert trainingsplan.supersatz_umschalten(conn, anna, HEUTE, rudern)
    tag = training.tag(conn, anna, HEUTE)
    assert [[u["name"] for u in g] for g in trainingsplan.gruppen(tag)] == [["Bankdrücken"], ["Klimmzüge", "Rudern"]]
    assert trainingsplan.supersatz_weiter(tag, klimmzug) == rudern
    assert trainingsplan.supersatz_weiter(tag, bank) is None
    # Tauschen: die Sätze wandern mit; schon dabei = Fehler
    dips = training.uebung_anlegen(conn, None, "Dips", koerpergewicht=True)
    trainingsplan.tauschen(conn, anna, HEUTE, klimmzug, dips)
    assert training.saetze_am(conn, anna, dips, HEUTE)[0]["name"] == "Dips"
    with pytest.raises(Fehler):
        trainingsplan.tauschen(conn, anna, HEUTE, dips, rudern)
    with pytest.raises(Fehler):
        trainingsplan.tauschen(conn, ben, HEUTE, dips, klimmzug)  # Ben hat Dips heute gar nicht
    # Entfernen nimmt die Sätze dieses Tages mit, Ben kann Annas nicht entfernen
    assert trainingsplan.entfernen(conn, ben, HEUTE, dips) == 0
    assert trainingsplan.entfernen(conn, anna, HEUTE, dips) == 1
    assert [u["name"] for u in training.tag(conn, anna, HEUTE)] == ["Bankdrücken", "Rudern"]
    assert fortschritt.tag_zahlen(training.tag(conn, anna, HEUTE)) == {"uebungen": 2, "saetze": 0, "geplant": 6, "volumen": 0}


def test_uhr_notiz_und_kcal_mit_start_ende(conn, nutzer):
    anna, ben = nutzer
    bank, _, _ = _uebungen(conn)
    with pytest.raises(Fehler):
        trainingsplan.starten(conn, anna, GESTERN)
    with pytest.raises(Fehler):
        trainingsplan.beenden(conn, anna, HEUTE)
    training.satz_speichern(conn, anna, HEUTE, bank, "60", "10")  # der erste Satz startet die Uhr
    assert trainingsplan.uhr(conn, anna, HEUTE)["laeuft"]
    assert not trainingsplan.uhr(conn, ben, HEUTE)["laeuft"]
    trainingsplan.beenden(conn, anna, HEUTE)
    # eine Stunde Training: 2,5 × 80 kg × 1 h = 200 kcal (statt 2,5 min für einen Satz)
    conn.execute("UPDATE trainings SET start = '2026-11-11T16:00:00', ende = '2026-11-11T17:00:00' WHERE nutzer_id = ?", (anna,))
    verbrauch.koerpergewicht_setzen(conn, anna, "80", HEUTE)
    assert verbrauch.kcal_schaetzung(conn, anna, HEUTE) == pytest.approx(200)
    assert trainingsplan.uhr(conn, anna, HEUTE) == {"laeuft": False, "start": "2026-11-11T16:00:00", "minuten": 60}
    trainingsplan.starten(conn, anna, HEUTE)  # „Weiter“ nach dem Beenden
    assert trainingsplan.einheit(conn, anna, HEUTE)["ende"] is None
    trainingsplan.notiz_setzen(conn, anna, HEUTE, "  Schulter zwickt  ")
    assert trainingsplan.einheit(conn, anna, HEUTE)["notiz"] == "Schulter zwickt"
    assert trainingsplan.einheit(conn, ben, HEUTE) is None
    # Notiz und Pause je Übung, privat
    trainingsplan.notiz_merken(conn, anna, bank, "Griff eng")
    assert trainingsplan.pause_merken(conn, anna, bank, "120") == 120
    with pytest.raises(Fehler):
        trainingsplan.pause_merken(conn, anna, bank, "5")
    assert trainingsplan.meine(conn, anna, bank) == {"notiz": "Griff eng", "pause_s": 120}
    assert trainingsplan.meine(conn, ben, bank) == {"notiz": "", "pause_s": trainingsplan.STANDARD_PAUSE_S}


def test_vorlagen_und_wie_letztes_mal(conn, nutzer):
    anna, ben = nutzer
    bank, rudern, _ = _uebungen(conn)
    with pytest.raises(Fehler):
        trainingsplan.vorlage_speichern(conn, anna, GESTERN, "Leer")
    training.satz_speichern(conn, anna, GESTERN, bank, "40", "10", art="aufwaermen")
    training.satz_speichern(conn, anna, GESTERN, bank, "80", "8", anzahl=3)
    trainingsplan.hinzufuegen(conn, anna, GESTERN, rudern, ziel_saetze=4, ziel_wdh=12)
    vorlage, ersetzt = trainingsplan.vorlage_speichern(conn, anna, GESTERN, "Push")
    assert not ersetzt
    assert trainingsplan.vorlage_speichern(conn, anna, GESTERN, "push") == (vorlage, True)
    assert trainingsplan.vorlagen(conn, anna) == [{"id": vorlage, "name": "push", "uebungen": ["Bankdrücken", "Rudern"]}]
    assert trainingsplan.vorlagen(conn, ben) == []
    with pytest.raises(Fehler):
        trainingsplan.vorlage_starten(conn, ben, vorlage, HEUTE)
    assert not trainingsplan.vorlage_loeschen(conn, ben, vorlage)
    assert trainingsplan.vorlage_starten(conn, anna, vorlage, HEUTE) == 2
    assert trainingsplan.vorlage_starten(conn, anna, vorlage, HEUTE) == 0
    # 3 Arbeitssätze à 8 (das Aufwärmen zählt nicht), Rudern wie geplant
    assert [(u["ziel_saetze"], u["ziel_wdh"]) for u in training.tag(conn, anna, HEUTE)] == [(3, 8), (4, 12)]
    assert trainingsplan.letztes_training(conn, anna, HEUTE) == GESTERN
    assert trainingsplan.letztes_training(conn, ben, HEUTE) is None
    morgen = HEUTE + timedelta(days=1)
    assert trainingsplan.wiederholen(conn, anna, GESTERN, morgen) == 2
    assert trainingsplan.wiederholen(conn, ben, GESTERN, morgen) == 0  # Annas Tag ist für Ben leer
    assert trainingsplan.vorlage_loeschen(conn, anna, vorlage)


# ---------- Fortschritt ----------

def test_e1rm_aufwaermen_vorschlag(conn, nutzer):
    anna, _ = nutzer
    bank_id, _, klimmzug_id = _uebungen(conn)
    bank, klimmzug = training.uebung(conn, bank_id), training.uebung(conn, klimmzug_id)
    assert fortschritt.e1rm(100, 1) == 100 and fortschritt.e1rm(100, 5) == pytest.approx(116.67, 0.01)
    assert fortschritt.e1rm(None, 5) is None
    assert fortschritt.aufwaermen(100, True) == [(20, 10), (40, 5), (60, 3), (80, 2)]
    assert fortschritt.aufwaermen(50, True) == [(20, 10), (30, 3), (40, 2)]
    assert fortschritt.aufwaermen(30, True) == [] and fortschritt.aufwaermen(40, False) == [(20, 8), (30, 4)]
    assert training.ist_langhantel(bank) and not training.ist_langhantel(klimmzug)
    # nicht alle geschafft → gleiches Gewicht
    training.satz_speichern(conn, anna, GESTERN, bank_id, "80", "8")
    training.satz_speichern(conn, anna, GESTERN, bank_id, "80", "6")
    kg, wdh, grund = fortschritt.naechstes_mal(conn, anna, bank, HEUTE)
    assert (kg, wdh) == (80, 8) and "nicht alle" in grund
    # geschafft, aber RIR 0 → gleich; mit Plan-Ziel 6 geschafft → mehr
    assert fortschritt.naechstes_mal(conn, anna, bank, HEUTE, ziel_wdh=6)[0] == 82.5
    training.satz_speichern(conn, anna, GESTERN, bank_id, "80", "8", training.saetze_am(conn, anna, bank_id, GESTERN)[1]["id"],
                            rir="0")
    assert "knapp" in fortschritt.naechstes_mal(conn, anna, bank, HEUTE)[2]
    # Körpergewicht: eine Wiederholung mehr
    training.satz_speichern(conn, anna, GESTERN, klimmzug_id, "", "8")
    assert fortschritt.naechstes_mal(conn, anna, klimmzug, HEUTE)[:2] == (None, 9)
    # Aufwärmen heute ändert den Vorschlag nicht, ist keine Bestleistung
    vorher = fortschritt.kennzahlen(conn, anna, bank)
    w = training.satz(conn, anna, training.satz_speichern(conn, anna, HEUTE, bank_id, "200", "10", art="aufwaermen"))
    assert fortschritt.rekord_text(bank, w, vorher) is None
    assert fortschritt.vorschlag(conn, anna, bank, HEUTE)[0] == 80
    assert fortschritt.bester_satz(conn, anna, bank)["gewicht_kg"] == 80
    einheit, punkte = fortschritt.verlauf(conn, anna, bank, HEUTE)
    assert einheit == "kg (1RM)" and punkte == [(GESTERN, round(80 * (1 + 8 / 30), 1))]


def test_woche_je_muskel(conn, nutzer):
    anna, ben = nutzer
    bank, rudern, _ = _uebungen(conn)
    montag = HEUTE - timedelta(days=HEUTE.weekday())
    training.satz_speichern(conn, anna, montag, bank, "80", "8", anzahl=3)
    training.satz_speichern(conn, anna, montag, bank, "40", "10", art="aufwaermen")  # zählt nicht
    training.satz_speichern(conn, anna, HEUTE, rudern, "20", "10", seite="links")
    training.satz_speichern(conn, anna, HEUTE, rudern, "20", "10", seite="rechts")
    training.satz_speichern(conn, anna, montag - timedelta(days=1), bank, "80", "8")  # letzte Woche
    start, zeilen = fortschritt.woche_muskeln(conn, anna, HEUTE)
    assert start == montag and dict(zeilen)["Brust"] == 3 and dict(zeilen)["Rücken"] == 1 and dict(zeilen)["Beine"] == 0
    assert sum(n for _, n in fortschritt.woche_muskeln(conn, ben, HEUTE)[1]) == 0


# ---------- Seiten ----------

def test_seiten_plan_pop_und_satz(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        bank, rudern, _ = _uebungen(conn)
    anna, ben = _browser("Anna"), _browser("Ben")
    tag = "2026-11-11"
    assert anna.post("/training/plan/neu", data={"uebung_id": bank, "d": tag}, headers={"X-Blatt": "1"}).json() == {
        "pop": f"/training/uebung/{bank}?d={tag}"}
    pop = anna.get(f"/training/uebung/{bank}?d={tag}&pop=1").text
    assert "Geplant: <b>3</b> Sätze" in pop and 'data-stange="20"' in pop and 'name="anzahl"' in pop
    assert "Wie viele Sätze" in pop and 'name="rir"' in pop and "Aufwärmen" in pop and "style=" not in pop
    # 3 Sätze auf einmal, danach läuft die Pause (90 s)
    antwort = anna.post("/training/satz", data={"uebung_id": bank, "d": tag, "gewicht": "60", "wiederholungen": "10",
                                                "anzahl": "3"}, headers={"X-Blatt": "1"}).json()
    assert antwort["meldung"] == "3 Sätze gespeichert" and antwort["pause"] == 90 and antwort["weiter"] is None
    seite = anna.get(f"/training?d={tag}").text
    assert "3 Sätze" in seite and "<b>1,8 t</b><span>Volumen</span>" in seite and "Training läuft" in seite
    assert "style=" not in seite and 'data-seit="' in seite and 'value="3" max="3"' in seite  # Kennzahlen + Balken
    assert "Diese Woche" in seite and "<b>3</b> Sätze" in seite and "/pause.js?v=" in seite
    assert 'class="gezeigt trainiert heute"' in seite  # Wochenleiste: Mi 11.11. mit Punkt
    # Geplante Sätze ändern und Supersatz: nach dem Satz geht es mit der anderen Übung weiter, ohne Pause
    anna.post("/training/plan/neu", data={"uebung_id": rudern, "d": tag}, headers={"X-Blatt": "1"})
    assert "Geplant: <b>4</b>" in anna.post("/training/plan/ziel", data={"uebung_id": bank, "d": tag, "saetze": "4"},
                                            headers={"X-Blatt": "1"}).json()["html"]
    assert anna.post("/training/plan/supersatz", data={"uebung_id": rudern, "d": tag},
                     headers={"X-Blatt": "1"}).json()["meldung"] == "Supersatz mit der Übung davor"
    antwort = anna.post("/training/satz", data={"uebung_id": bank, "d": tag, "gewicht": "60", "wiederholungen": "10"},
                        headers={"X-Blatt": "1"}).json()
    assert antwort["weiter"] == f"/training/uebung/{rudern}?d={tag}" and antwort["pause"] is None
    assert "Supersatz" in anna.get(f"/training?d={tag}").text
    # Pause merken (still, von der Pausen-Uhr), Notiz
    assert anna.post("/training/uebung/pause", data={"uebung_id": bank, "sekunden": "150", "still": "1"},
                     headers={"X-Blatt": "1"}).json() == {"pause": 150}
    html = anna.post("/training/uebung/notiz", data={"uebung_id": bank, "d": tag, "notiz": "Griff <eng>"},
                     headers={"X-Blatt": "1"}).json()["html"]
    assert "Griff &lt;eng&gt;" in html and "2:30" in html
    # Ben sieht und ändert nichts davon
    assert "Noch kein Training" in ben.get(f"/training?d={tag}").text
    assert "Griff" not in ben.get(f"/training/uebung/{bank}?d={tag}&pop=1").text
    assert ben.post("/training/plan/entfernen", data={"uebung_id": bank, "d": tag}, headers={"X-Blatt": "1"}).json()["zu"]
    assert "4 Sätze" in anna.get(f"/training?d={tag}").text
    # Entfernen (mit Sätzen), Schieben ohne Ziel
    assert anna.post("/training/plan/schieben", data={"uebung_id": bank, "d": tag, "richtung": "-1"},
                     headers={"X-Blatt": "1"}).json()["meldung"] == "Schon ganz vorn"
    assert anna.post("/training/plan/entfernen", data={"uebung_id": bank, "d": tag},
                     headers={"X-Blatt": "1"}).json()["meldung"] == "Entfernt (mit 4 Sätzen)"


def test_seiten_vorlage_uhr_export(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        bank, _, _ = _uebungen(conn)
        training.satz_speichern(conn, anna_id, GESTERN, bank, "80", "8", anzahl=2)
        training.satz_speichern(conn, ben_id, GESTERN, bank, "333", "1")
    anna, ben = _browser("Anna"), _browser("Ben")
    gestern = GESTERN.isoformat()
    assert "m=Vorlage gespeichert" in _ziel(anna.post("/training/vorlage", data={"d": gestern, "name": "Push"}))
    leer = anna.get("/training").text
    assert "Übernehmen" in leer and "Wie Gestern" in leer and ">Push</button>" in leer
    with db.offen() as conn:
        vorlage = trainingsplan.vorlagen(conn, anna_id)[0]["id"]
    assert "Vorlage" not in ben.get("/training").text.split("Übung hinzufügen")[0]
    assert "f=Die Vorlage gibt es nicht mehr" in _ziel(ben.post("/training/vorlage/start", data={"id": vorlage, "d": HEUTE}))
    assert "m=1 Übung übernommen" in _ziel(anna.post("/training/vorlage/start", data={"id": vorlage, "d": HEUTE}))
    assert "2</b> / 2" not in anna.get("/training").text and "× 8" in anna.get("/training").text
    # Uhr: starten, beenden
    assert "m=Training läuft" in _ziel(anna.post("/training/start", data={"d": HEUTE}))
    assert "Training läuft" in anna.get("/training").text
    anna.post("/training/ende", data={"d": HEUTE})
    assert "Training beendet" in anna.get("/training").text and "<b>0 min</b><span>Dauer</span>" in anna.get("/training").text
    assert "f=Starten geht nur heute" in _ziel(anna.post("/training/start", data={"d": gestern}))
    anna.post("/training/notiz", data={"d": HEUTE, "notiz": "Gut geschlafen"})
    assert "Notiz: Gut geschlafen" in anna.get("/training").text
    # Export: nur die eigenen Sätze
    csv = anna.get("/training/export.csv")
    assert csv.headers["content-type"].startswith("text/csv") and csv.text.startswith("﻿Datum;Übung")
    assert csv.text.count("Bankdrücken") == 2 and "333" not in csv.text


def test_konnektor_training(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        bank, _, _ = _uebungen(conn)
        token_anna, token_ben = claude_zugang.anlegen(conn, anna_id), claude_zugang.anlegen(conn, ben_id)
    ergebnis, text = werkzeug(token_anna, "uebungen_suchen", suche="bank")
    assert f"[{bank}] Bankdrücken" in text
    ergebnis, text = werkzeug(token_anna, "saetze_eintragen", uebung_id=bank, gewicht_kg=80, wiederholungen=8, anzahl=3)
    assert not ergebnis["isError"] and "3 × Bankdrücken 80 kg × 8" in text
    _, text = werkzeug(token_anna, "training_ansehen")
    assert text.count("80 kg × 8") == 3 and "Brust 3" in text
    _, text = werkzeug(token_ben, "training_ansehen")
    assert "Noch kein Training" in text
    with db.offen() as conn:
        satz_id = training.saetze_am(conn, anna_id, bank, zeit.heute())[0]["id"]
    assert werkzeug(token_ben, "satz_loeschen", satz_id=satz_id)[0]["isError"]
    assert werkzeug(token_anna, "uebung_verlauf", uebung_id=bank)[1].startswith("Bankdrücken:\nBestleistung: 80 kg × 8")
    assert werkzeug(token_anna, "saetze_eintragen", uebung_id=999, wiederholungen=5)[0]["isError"]


def test_migration_auf_schema_8(tmp_path):
    """Eine Datenbank im Stand von Schema 7 (alte Sätze-Tabelle, keine Plan-Tabellen) wird umgebaut, ohne dass ein
    Satz verloren geht; die Übungen der alten Tage stehen in der Reihenfolge ihres ersten Satzes im Plan."""
    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.executescript(
            "DROP TABLE training_uebungen; DROP TABLE trainings; DROP TABLE meine_uebungen; DROP TABLE vorlage_uebungen; "
            "DROP TABLE vorlagen; DROP TABLE saetze; ALTER TABLE uebungen DROP COLUMN cardio; "
            "CREATE TABLE saetze (id INTEGER PRIMARY KEY, nutzer_id INTEGER NOT NULL, datum TEXT NOT NULL, "
            "uebung_id INTEGER, name TEXT NOT NULL, gewicht_kg REAL, wiederholungen INTEGER NOT NULL, erstellt TEXT NOT NULL);"
            "INSERT INTO nutzer (id, name, passwort_hash, ist_admin, erstellt) VALUES (1, 'Anna', 'x', 1, '2026-01-01');"
            "INSERT INTO uebungen (id, name, suchname, erstellt) VALUES (1, 'Bank', 'bank', 'x'), (2, 'Rudern', 'rudern', 'x');"
            "INSERT INTO saetze VALUES (1, 1, '2026-11-10', 2, 'Rudern', 20, 10, 'a'), (2, 1, '2026-11-10', 1, 'Bank', 80, 8, 'b'),"
            "(3, 1, '2026-11-10', 2, 'Rudern', 20, 10, 'c');"
        )
        conn.execute("PRAGMA user_version = 7")
    with db.offen(pfad) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        tag = training.tag(conn, 1, date(2026, 11, 10))
        assert [(u["name"], len(u["saetze"])) for u in tag] == [("Rudern", 2), ("Bank", 1)]
        assert tag[0]["saetze"][0]["art"] == "normal" and conn.execute("SELECT cardio FROM uebungen").fetchone()[0] == 0


def test_seiten_cardio_seite_und_freunde(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        training.cardio_grundbestand(conn)
        band = training.uebungen_suchen(conn, anna_id, "laufband")[0]["id"]
        _, rudern, _ = _uebungen(conn)
    anna, ben = _browser("Anna"), _browser("Ben")
    tag = HEUTE.isoformat()
    pop = anna.get(f"/training/uebung/{band}?d={tag}&pop=1").text
    assert 'name="dauer_min"' in pop and 'name="gewicht"' not in pop and "data-pause" not in pop
    antwort = anna.post("/training/satz", data={"uebung_id": band, "d": tag, "dauer_min": "25", "strecke_km": "4"},
                        headers={"X-Blatt": "1"}).json()
    assert antwort["pause"] is None and "25 min · 4 km" in antwort["html"]
    # einseitig: nach „links“ ist „rechts“ schon gewählt
    html = anna.post("/training/satz", data={"uebung_id": rudern, "d": tag, "gewicht": "20", "wiederholungen": "10",
                                             "seite": "links"}, headers={"X-Blatt": "1"}).json()["html"]
    assert 'value="rechts" checked' in html and '<details class="satz-mehr" open>' in html and "L 20 kg × 10" in html
    # Neue Cardio-Übung über das Blatt, gleich am Tag
    neu = anna.post("/training/uebung/neu", data={"name": "Rollerblades", "art": "cardio", "d": tag}, headers={"X-Blatt": "1"})
    assert neu.json()["meldung"] == "Übung angelegt"
    assert "Rollerblades" in anna.get(f"/training?d={tag}").text
    # Freunde sehen es (nur ansehen)
    freund = ben.get(f"/freunde/{anna_id}?pop=1").text
    assert "25 min · 4 km" in freund and "L 20 kg × 10" in freund and "/training/satz" not in freund


def test_cardio_steigung_und_tempo(conn, nutzer):
    """Laufband mit 5 km/h ist Gehen: kcal aus Tempo und Steigung (ACSM), nicht pauschal 9 MET fürs Laufen."""
    anna, ben = nutzer
    training.cardio_grundbestand(conn)
    band = training.uebungen_suchen(conn, anna, "laufband")[0]
    verbrauch.koerpergewicht_setzen(conn, anna, "72", HEUTE)
    satz_id = training.satz_speichern(conn, anna, HEUTE, band["id"], dauer_min="45", strecke_km="3,75")
    # 83,3 m/min, 0 %: (3,5 + 8,33) / 3,5 = 3,38 MET → (3,38 − 1) × 72 × 0,75 ≈ 129 kcal (vorher 432)
    assert verbrauch.kcal_schaetzung(conn, anna, HEUTE) == pytest.approx(128.57, abs=0.1)
    training.satz_speichern(conn, anna, HEUTE, band["id"], dauer_min="45", strecke_km="3,75", satz_id=satz_id,
                            steigung_pct="5")
    s = training.satz(conn, anna, satz_id)
    assert s["steigung_pct"] == 5 and training.satz_text(s) == "45 min · 3,75 km · 5 %"
    # 5 %: + 1,8 × 83,3 × 0,05 = 7,5 → 5,52 MET → ≈ 244 kcal
    assert verbrauch.kcal_schaetzung(conn, anna, HEUTE) == pytest.approx(244.29, abs=0.1)
    assert fortschritt.steigung_vorschlag(conn, anna, band, HEUTE + timedelta(days=1)) == 5
    assert verbrauch.kcal_schaetzung(conn, ben, HEUTE) == 0  # der andere hat kein Training
    with pytest.raises(Fehler):
        training.satz_speichern(conn, anna, HEUTE, band["id"], dauer_min="10", steigung_pct="99")
    # Rad mit Strecke bleibt beim Namen (Tempo-Formel nur zu Fuß)
    assert verbrauch.cardio_met("Fahrrad", 20000, 60) == 7
    assert verbrauch.tempo_met(80, 0) == pytest.approx((3.5 + 8) / 3.5)
