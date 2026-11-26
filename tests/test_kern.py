from datetime import date

import pytest
from freezegun import freeze_time

from kalorien.kern import backup, config, db, zeit
from kalorien.kern.pruefen import Fehler, suchform, zahl


def test_frische_db_hat_schema_version(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_zahl_mit_komma_und_grenzen():
    assert zahl("1,5", "Menge") == 1.5
    assert zahl("", "Fett", leer=None) is None
    for falsch in ("", "abc", "-1", "nan", "inf"):
        with pytest.raises(Fehler):
            zahl(falsch, "Menge")


def test_suchform_ohne_umlaute():
    assert suchform("Käse Brötchen Soße") == "kase brotchen sosse"


def test_datum_text():
    heute = date(2026, 11, 11)
    assert zeit.datum_text(heute, heute) == "Heute"
    assert zeit.datum_text(date(2026, 11, 10), heute) == "Gestern"
    assert zeit.datum_text(date(2026, 11, 7), heute) == "Sa 7.11."
    assert zeit.heute() == heute


def test_backup_laesst_sich_oeffnen(conn):
    conn.commit()
    datei = backup.sichern("vor-test")
    assert datei.name.endswith("-vor-test.sqlite")
    with db.offen(datei) as kopie:
        assert kopie.execute("SELECT COUNT(*) FROM nutzer").fetchone()[0] == 0


def test_backup_rotation():
    ordner = config.backup_dir()
    ordner.mkdir(parents=True)
    namen = [
        "kalorien-20251001-030000.sqlite",  # über 12 Monate alt: weg
        "kalorien-20260901-030000.sqlite",  # erster im September: bleibt
        "kalorien-20260915-030000.sqlite",  # weg
        "kalorien-20261101-030000.sqlite",  # erster im November: bleibt
        "kalorien-20261102-030000.sqlite",  # älter als 7 Tage: weg
        "kalorien-20261108-030000.sqlite",  # letzte 7 Tage: bleibt
        "kalorien-20261110-030000.sqlite",  # neuester: bleibt
        "kalorien-20261102-040000-vor-umbau.sqlite",  # mit Zusatz: bleibt immer
    ]
    for name in namen:
        (ordner / name).write_bytes(b"x")
    with freeze_time("2026-11-11 06:00:00"):
        weg = {d.name for d in backup.aufraeumen()}
    assert weg == {namen[0], namen[2], namen[4]}
    assert len(list(ordner.iterdir())) == 5
