from datetime import timedelta

import pytest

from kalorien.fach import tagebuch
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler


@pytest.fixture
def hafer(conn, nutzer):
    return tagebuch.lebensmittel_anlegen(conn, nutzer[0], "Haferflocken", "370", "13,5", "59", "7", "50", marke="Kölln")


def test_eintrag_rechnet_naehrwerte(conn, nutzer, hafer):
    anna, _ = nutzer
    tagebuch.eintragen(conn, anna, zeit.heute(), "fruehstueck", hafer, "50")
    tag = tagebuch.tag(conn, anna, zeit.heute())
    eintrag = tag["mahlzeiten"]["fruehstueck"][0]
    assert eintrag["name"] == "Haferflocken (Kölln)"
    assert eintrag["kcal"] == pytest.approx(185)
    assert tag["summe"]["eiweiss"] == pytest.approx(6.75)
    assert tag["ziel"] is None


def test_alter_eintrag_bleibt_wenn_lebensmittel_sich_aendert(conn, nutzer, hafer):
    anna, _ = nutzer
    tagebuch.eintragen(conn, anna, zeit.heute(), "fruehstueck", hafer, 100)
    conn.execute("UPDATE lebensmittel SET kcal_100 = 999 WHERE id = ?", (hafer,))
    assert tagebuch.tag(conn, anna, zeit.heute())["summe"]["kcal"] == pytest.approx(370)
    conn.execute("DELETE FROM lebensmittel WHERE id = ?", (hafer,))
    assert tagebuch.tag(conn, anna, zeit.heute())["summe"]["kcal"] == pytest.approx(370)


def test_jeder_sieht_nur_sein_tagebuch(conn, nutzer, hafer):
    anna, ben = nutzer
    eintrag = tagebuch.eintragen(conn, anna, zeit.heute(), "snack", hafer, 30)
    assert tagebuch.tag(conn, ben, zeit.heute())["summe"]["kcal"] == 0
    assert not tagebuch.eintrag_loeschen(conn, ben, eintrag)
    assert tagebuch.eintrag_loeschen(conn, anna, eintrag)
    assert tagebuch.tag(conn, anna, zeit.heute())["summe"]["kcal"] == 0


def test_falsche_eingaben(conn, nutzer, hafer):
    anna, _ = nutzer
    for mahlzeit, lm, menge in (("nachts", hafer, 50), ("snack", 9999, 50), ("snack", hafer, "0"), ("snack", hafer, "")):
        with pytest.raises(Fehler):
            tagebuch.eintragen(conn, anna, zeit.heute(), mahlzeit, lm, menge)
    with pytest.raises(Fehler):
        tagebuch.lebensmittel_anlegen(conn, anna, "Luft", "5000")
    with pytest.raises(Fehler):
        tagebuch.lebensmittel_anlegen(conn, anna, "", "100")


def test_suche(conn, nutzer, hafer):
    anna, ben = nutzer
    kaese = tagebuch.lebensmittel_anlegen(conn, ben, "Käse Gouda", 356)
    tagebuch.lebensmittel_anlegen(conn, ben, "100%_Saft", 45)
    namen = lambda q, wer=anna: [x["name"] for x in tagebuch.lebensmittel_suchen(conn, wer, q)]  # noqa: E731
    assert namen("kase") == ["Käse Gouda"]
    assert namen("GOUDA käse") == ["Käse Gouda"]
    assert namen("kölln hafer") == ["Haferflocken"]  # Marke zählt mit, Lebensmittel von anderen auch
    assert namen("100%_saft") == ["100%_Saft"]
    assert namen("%") == namen("_") == []  # Satzzeichen zählen nicht, also kein Suchtext (und kein Platzhalter)
    assert namen("gibtsnicht") == []
    # ohne Suchtext: nur selbst Gegessenes, das Letzte zuerst
    assert namen("") == []
    tagebuch.eintragen(conn, anna, zeit.heute(), "abend", kaese, 30)
    assert namen("") == ["Käse Gouda"]
    assert namen("", ben) == []
    assert namen("a")[0] == "Käse Gouda"


def test_ziel_mit_verlauf(conn, nutzer):
    anna, ben = nutzer
    heute = zeit.heute()
    tagebuch.ziel_setzen(conn, anna, "2000", ab=heute - timedelta(days=10))
    tagebuch.ziel_setzen(conn, anna, "2.200,5".replace(".", ""), "120", ab=heute)
    tagebuch.ziel_setzen(conn, anna, 2300, 130, ab=heute)  # am selben Tag noch einmal: ersetzt
    assert tagebuch.ziel_am(conn, anna, heute - timedelta(days=11)) is None
    assert tagebuch.ziel_am(conn, anna, heute - timedelta(days=1))["kcal"] == 2000
    ziel = tagebuch.ziel_am(conn, anna, heute + timedelta(days=5))
    assert (ziel["kcal"], ziel["eiweiss"], ziel["fett"]) == (2300, 130, None)
    assert tagebuch.ziel_am(conn, ben, heute) is None
    with pytest.raises(Fehler):
        tagebuch.ziel_setzen(conn, anna, "100")


def test_verlauf(conn, nutzer, hafer):
    anna, _ = nutzer
    heute = zeit.heute()
    tagebuch.ziel_setzen(conn, anna, 2000, ab=heute - timedelta(days=1))
    tagebuch.eintragen(conn, anna, heute, "mittag", hafer, 100)
    tagebuch.eintragen(conn, anna, heute, "abend", hafer, 100)
    tagebuch.eintragen(conn, anna, heute - timedelta(days=2), "abend", hafer, 50)
    tage = tagebuch.verlauf(conn, anna, heute, tage=3)
    assert [t["datum"] for t in tage] == [heute, heute - timedelta(days=1), heute - timedelta(days=2)]
    assert [round(t["kcal"]) for t in tage] == [740, 0, 185]
    assert [t["ziel"] for t in tage] == [2000, 2000, None]
