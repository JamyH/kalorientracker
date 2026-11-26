from datetime import timedelta

import pytest
from freezegun import freeze_time

from kalorien.fach import konten
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler


def test_erstes_konto_ist_admin(conn, nutzer):
    zeilen = dict(conn.execute("SELECT name, ist_admin FROM nutzer").fetchall())
    assert zeilen == {"Anna": 1, "Ben": 0}


def test_einladung_gilt_nur_einmal(conn):
    code = konten.einladung_anlegen(conn)
    assert konten.einladung_gueltig(conn, code)
    konten.konto_anlegen(conn, code, "Anna", "test-passwort-a")
    assert not konten.einladung_gueltig(conn, code)
    with pytest.raises(Fehler):
        konten.konto_anlegen(conn, code, "Zweite", "test-passwort-z")


def test_einladung_laeuft_ab(conn):
    code = konten.einladung_anlegen(conn, tage=7)
    with freeze_time(zeit.jetzt() + timedelta(days=8)):
        assert not konten.einladung_gueltig(conn, code)


def test_konto_regeln(conn, nutzer):
    for name, passwort in (("anna", "test-passwort-x"), ("C", "test-passwort-c"), ("Clara", "kurz")):
        with pytest.raises(Fehler):
            konten.konto_anlegen(conn, konten.einladung_anlegen(conn), name, passwort)


def test_passwort_steht_nicht_im_klartext(conn, nutzer):
    gespeichert = conn.execute("SELECT passwort_hash FROM nutzer WHERE name = 'Anna'").fetchone()[0]
    assert "test-passwort-a" not in gespeichert
    assert konten.passwort_stimmt("test-passwort-a", gespeichert)
    assert not konten.passwort_stimmt("test-passwort-b", gespeichert)


def test_anmelden_und_sitzung(conn, nutzer):
    token = konten.anmelden(conn, "anna", "test-passwort-a")  # Groß/klein beim Namen egal
    assert konten.sitzung(conn, token)["name"] == "Anna"
    assert token not in [z[0] for z in conn.execute("SELECT token_hash FROM sitzungen")]
    assert konten.sitzung(conn, "falsch") is None
    with freeze_time(zeit.jetzt() + timedelta(days=konten.SITZUNG_TAGE + 1)):
        assert konten.sitzung(conn, token) is None


def test_abmelden(conn, nutzer):
    token = konten.anmelden(conn, "Anna", "test-passwort-a")
    konten.abmelden(conn, token)
    assert konten.sitzung(conn, token) is None


def test_sperre_nach_fehlversuchen(conn, nutzer):
    for _ in range(konten.SPERRE_VERSUCHE):
        with pytest.raises(Fehler, match="stimmt nicht"):
            konten.anmelden(conn, "Anna", "falsches-passwort")
    with pytest.raises(Fehler, match="Zu viele"):
        konten.anmelden(conn, "Anna", "test-passwort-a")
    assert konten.anmelden(conn, "Ben", "test-passwort-b")  # andere sind nicht gesperrt
    with freeze_time(zeit.jetzt() + timedelta(minutes=konten.SPERRE_MINUTEN + 1)):
        assert konten.anmelden(conn, "Anna", "test-passwort-a")
