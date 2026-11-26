"""Training auf einen Blick: Wochenleiste, Serie in Wochen, Wochen im Vergleich, neue Bestleistungen, Vergleich mit
dem letzten Mal (je Satz und je Übung) und wie die Seite und das Pop-up das zeigen. Der andere sieht nichts davon."""
from datetime import date, timedelta

from kalorien.fach import training, trainingsplan, uebersicht
from kalorien.kern import db
from tests.test_trainingsplan import _browser, _uebungen

HEUTE = date(2026, 11, 11)  # Mittwoch
VOR_WOCHE = HEUTE - timedelta(days=7)


def test_woche_serie_und_wochen(conn, nutzer):
    anna, ben = nutzer
    bank, _, klimmzug = _uebungen(conn)
    assert uebersicht.serie(conn, anna, HEUTE) == (0, False)
    for tage_zurueck in (21, 14, 7):  # drei Wochen am Stück, diese Woche noch nicht
        training.satz_speichern(conn, anna, HEUTE - timedelta(days=tage_zurueck), bank, "60", "10")
    assert uebersicht.serie(conn, anna, HEUTE) == (3, False)
    training.satz_speichern(conn, anna, HEUTE, bank, "40", "10", art="aufwaermen")
    training.satz_speichern(conn, anna, HEUTE, bank, "80", "5", anzahl="2")
    training.satz_speichern(conn, anna, HEUTE, klimmzug, None, "8")
    assert uebersicht.serie(conn, anna, HEUTE) == (4, True)
    leiste = uebersicht.wochenleiste(conn, anna, HEUTE)
    assert [t["datum"].weekday() for t in leiste] == list(range(7))
    assert [t["trainiert"] for t in leiste] == [False, False, True, False, False, False, False]
    w = uebersicht.wochen(conn, anna, HEUTE, anzahl=4)
    assert [x["montag"] for x in w] == [date(2026, 10, 19), date(2026, 10, 26), date(2026, 11, 2), date(2026, 11, 9)]
    # diese Woche: Aufwärmen zählt nicht, Klimmzüge ohne Gewicht zählen als Satz, aber ohne Volumen
    assert w[-1] == {"montag": date(2026, 11, 9), "trainings": 1, "saetze": 3, "volumen": 800.0}
    # Ben hat nichts davon
    assert uebersicht.serie(conn, ben, HEUTE) == (0, False)
    assert not any(t["trainiert"] for t in uebersicht.wochenleiste(conn, ben, HEUTE))
    assert all(x["saetze"] == 0 for x in uebersicht.wochen(conn, ben, HEUTE))


def test_bestleistungen(conn, nutzer):
    anna, ben = nutzer
    bank, rudern, klimmzug = _uebungen(conn)
    training.satz_speichern(conn, anna, HEUTE - timedelta(days=60), bank, "70", "8")  # erster Satz: keine Bestleistung
    training.satz_speichern(conn, anna, VOR_WOCHE, bank, "75", "8")
    training.satz_speichern(conn, anna, HEUTE, bank, "80", "8")
    training.satz_speichern(conn, anna, HEUTE, bank, "100", "8", art="aufwaermen")  # zählt nicht
    training.satz_speichern(conn, anna, HEUTE, rudern, "30", "10")  # nur einmal gemacht
    training.satz_speichern(conn, anna, VOR_WOCHE, klimmzug, None, "6")
    training.satz_speichern(conn, anna, HEUTE, klimmzug, None, "9")
    rekorde = uebersicht.bestleistungen(conn, anna, HEUTE)
    assert [(r["name"], training.satz_text(r["satz"], r["koerpergewicht"])) for r in rekorde] == [
        ("Klimmzüge", "× 9"), ("Bankdrücken", "80 kg × 8")]  # je Übung nur die letzte, neueste zuerst
    assert round(rekorde[1]["e1rm"], 1) == 101.3 and rekorde[0]["e1rm"] is None
    # vor 4 Wochen ist vorbei: nur noch die heutigen zählen, wenn man ab heute + 30 schaut
    assert uebersicht.bestleistungen(conn, anna, HEUTE + timedelta(days=30)) == []
    assert uebersicht.bestleistungen(conn, ben, HEUTE) == []


def test_vergleich_mit_dem_letzten_mal(conn, nutzer):
    anna, _ = nutzer
    bank, _, klimmzug = _uebungen(conn)
    for kg in ("80", "80", "77,5"):
        training.satz_speichern(conn, anna, VOR_WOCHE, bank, kg, "8")
    training.satz_speichern(conn, anna, HEUTE, bank, "40", "10", art="aufwaermen")
    training.satz_speichern(conn, anna, HEUTE, bank, "82,5", "8")
    training.satz_speichern(conn, anna, HEUTE, bank, "80", "6")
    heute = training.saetze_am(conn, anna, bank, HEUTE)
    frueher = training.saetze_am(conn, anna, bank, VOR_WOCHE)
    paare = uebersicht.je_satz(heute, frueher, False, False)
    assert [(training.satz_text(f) if f else None, r) for f, r in paare] == [
        (None, 0), ("80 kg × 8", 1), ("80 kg × 8", -1)]  # Aufwärmen ohne Vergleich
    assert [training.satz_text(s) for s in uebersicht.noch_offen(heute, frueher)] == ["77,5 kg × 8"]
    assert uebersicht.je_uebung(heute, frueher, False, False) == ("+2,5 kg", 1)
    # schwerer, aber viel weniger Wdh.: dann zählt das 1RM
    schwer = [{"art": "normal", "gewicht_kg": 90.0, "wiederholungen": 2, "dauer_s": None, "strecke_m": None}]
    text, r = uebersicht.je_uebung(schwer, frueher, False, False)
    assert r == -1 and text.startswith("1RM −")
    # Körpergewicht: mehr Wdh.
    training.satz_speichern(conn, anna, VOR_WOCHE, klimmzug, None, "6")
    training.satz_speichern(conn, anna, HEUTE, klimmzug, None, "8")
    assert uebersicht.je_uebung(training.saetze_am(conn, anna, klimmzug, HEUTE),
                                training.saetze_am(conn, anna, klimmzug, VOR_WOCHE), True, False) == ("+2 Wdh.", 1)
    assert uebersicht.je_uebung([], frueher, False, False) is None


def test_seite_und_pop_zeigen_den_ueberblick(nutzer):
    anna_id, ben_id = nutzer
    with db.offen() as conn:
        bank, _, _ = _uebungen(conn)
        training.satz_speichern(conn, anna_id, VOR_WOCHE, bank, "80", "8", anzahl="2")
        trainingsplan.hinzufuegen(conn, anna_id, HEUTE, bank)  # geplant wie letztes Mal: 2 Sätze
        training.satz_speichern(conn, anna_id, HEUTE, bank, "82,5", "8")
    anna, ben = _browser("Anna"), _browser("Ben")
    seite = anna.get("/training?d=2026-11-11").text
    assert 'class="wochenleiste"' in seite and 'class="kennzahlen"' in seite and "style=" not in seite
    assert 'class="satz rekord"' in seite and 'class="delta auf"' in seite and "▲ +2,5 kg" in seite
    assert "Neue Bestleistungen" in seite and "82,5 kg × 8 · 1RM ≈ 104,5 kg" in seite
    assert 'class="saeulen"' in seite and "<b>2</b> Wochen" in seite  # Serie: letzte und diese Woche
    pop = anna.get(f"/training/uebung/{bank}?d=2026-11-11&pop=1").text
    assert 'class="satz-kopf"' in pop and "Mi 4.11." in pop and 'class="auf"' in pop
    assert pop.count('class="vorher"') == 2  # heutiger Satz + der noch offene geplante
    assert "Fortschritt <span>· 104,5 kg (1RM)" in pop and 'class="punkt best"' in pop
    # Ben sieht nichts von Anna
    fremd = ben.get("/training?d=2026-11-11").text
    assert "Neue Bestleistungen" not in fremd and "rekord" not in fremd and 'class="trainiert' not in fremd
    assert 'class="vorher"' not in ben.get(f"/training/uebung/{bank}?d=2026-11-11&pop=1").text


def test_verlauf_mit_saeulen(nutzer):
    anna_id, _ = nutzer
    from kalorien.fach import tagebuch
    anna = _browser("Anna")
    assert 'class="saeulen"' not in anna.get("/verlauf").text  # ohne Einträge kein Diagramm
    with db.offen() as conn:
        lm = tagebuch.lebensmittel_anlegen(conn, anna_id, "Apfel", 52)
        tagebuch.eintragen(conn, anna_id, HEUTE, "mittag", lm, "200")
        tagebuch.eintragen(conn, anna_id, HEUTE - timedelta(days=1), "mittag", lm, "100")
    seite = anna.get("/verlauf").text
    assert 'class="saeulen"' in seite and 'class="saeule an"' in seite and ">104</text>" in seite
    assert "style=" not in seite
