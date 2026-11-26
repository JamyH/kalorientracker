"""Fotos der Mahlzeiten: speichern, ersetzen, löschen, Exif fällt weg, privat, Backup, Migration 3→4."""
from datetime import date

import pytest
from starlette.testclient import TestClient

from kalorien.fach import fotos, konten
from kalorien.kern import backup, config, db
from kalorien.kern.pruefen import Fehler
from kalorien.web.app import app

TAG = date(2026, 11, 11)


def _teil(marker: int, inhalt: bytes) -> bytes:
    """Ein JPEG-Abschnitt: FF, Marker, Länge (2 Byte, zählt sich selbst mit), Inhalt."""
    return bytes([0xFF, marker]) + (len(inhalt) + 2).to_bytes(2, "big") + inhalt


APP0 = _teil(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
EXIF = _teil(0xE1, b"Exif\x00\x00GPS-48.13,11.57")
KOMMENTAR = _teil(0xFE, b"hallo")
BILD = _teil(0xDA, b"\x01\x01\x00\x00?\x00") + b"\x12\x34" * 50 + b"\xff\xd9"


def jpeg(*zusatz: bytes) -> bytes:
    return b"\xff\xd8" + APP0 + b"".join(zusatz) + BILD


def test_exif_und_kommentar_fallen_weg():
    sauber = fotos.ohne_zusatz(jpeg(EXIF, KOMMENTAR))
    assert sauber == jpeg() and b"GPS" not in sauber and b"hallo" not in sauber
    for kaputt in (b"", b"GIF89a", b"\xff\xd8\xff\xe1\x00\xff", b"\xff\xd8" + b"\x00" * 10):
        with pytest.raises(Fehler):
            fotos.ohne_zusatz(kaputt)
    with pytest.raises(Fehler, match="zu groß"):
        fotos.ohne_zusatz(jpeg() + b"\x00" * fotos.MAX_BYTES)


def test_mehrere_fotos_je_mahlzeit_und_loeschen(conn, nutzer):
    anna, _ = nutzer
    erstes = fotos.speichern(conn, anna, TAG, "mittag", jpeg(EXIF))
    datei_erstes = fotos.datei(fotos.foto(conn, anna, erstes))
    assert datei_erstes.read_bytes() == jpeg() and datei_erstes.parent == config.foto_dir() / str(anna)
    zweites = fotos.speichern(conn, anna, TAG, "mittag", jpeg())  # gleiche Mahlzeit: kommt dazu
    assert zweites != erstes and datei_erstes.exists()
    tag = fotos.vom_tag(conn, anna, TAG)
    assert list(tag) == ["mittag"] and [z["id"] for z in tag["mittag"]] == [erstes, zweites]
    with pytest.raises(Fehler):
        fotos.speichern(conn, anna, TAG, "nachtisch", jpeg())
    assert fotos.loeschen(conn, anna, erstes) and not datei_erstes.exists()
    assert [z["id"] for z in fotos.vom_tag(conn, anna, TAG)["mittag"]] == [zweites]
    assert fotos.loeschen(conn, anna, zweites)
    assert fotos.vom_tag(conn, anna, TAG) == {} and not fotos.loeschen(conn, anna, zweites)


def test_hoechstens_sechs_je_mahlzeit(conn, nutzer):
    anna, _ = nutzer
    for _ in range(fotos.MAX_JE_MAHLZEIT):
        fotos.speichern(conn, anna, TAG, "abend", jpeg())
    with pytest.raises(Fehler, match="Höchstens"):
        fotos.speichern(conn, anna, TAG, "abend", jpeg())
    fotos.speichern(conn, anna, TAG, "snack", jpeg())  # andere Mahlzeit geht weiter


def test_der_andere_sieht_und_loescht_es_nicht(conn, nutzer):
    anna, ben = nutzer
    foto_id = fotos.speichern(conn, anna, TAG, "abend", jpeg())
    assert fotos.foto(conn, ben, foto_id) is None and fotos.vom_tag(conn, ben, TAG) == {}
    assert not fotos.loeschen(conn, ben, foto_id)
    assert fotos.foto(conn, anna, foto_id) is not None


def _browser(name, passwort):
    browser = TestClient(app, follow_redirects=False)
    assert browser.post("/anmelden", data={"name": name, "passwort": passwort}).status_code == 303
    return browser


@pytest.fixture
def anna_ben():
    with db.offen() as conn:
        konten.konto_anlegen(conn, konten.einladung_anlegen(conn), "Anna", "test-passwort-a")
        konten.konto_anlegen(conn, konten.einladung_anlegen(conn), "Ben", "test-passwort-b")
    return _browser("Anna", "test-passwort-a"), _browser("Ben", "test-passwort-b")


def _hochladen(browser, mahlzeit="fruehstueck", daten=None, blatt=True):
    return browser.post(
        "/foto", data={"d": "2026-11-11", "mahlzeit": mahlzeit},
        files={"bild": ("foto.jpg", daten if daten is not None else jpeg(EXIF), "image/jpeg")},
        headers={"x-blatt": "1"} if blatt else {},
    )


def test_ueber_die_seite(anna_ben):
    anna, ben = anna_ben
    seite = anna.get("/tag").text
    assert 'data-foto="fruehstueck"' in seite and "/foto.js?v=" in seite and 'class="mini"' not in seite
    antwort = _hochladen(anna)
    assert antwort.status_code == 200 and antwort.json()["weiter"].startswith("/tag?d=2026-11-11&m=")
    seite = anna.get("/tag").text
    assert 'class="mini" href="/foto/1/ansehen?d=2026-11-11"' in seite and 'data-foto="fruehstueck"' not in seite
    bild = anna.get("/foto/1")
    assert bild.status_code == 200 and bild.headers["content-type"] == "image/jpeg" and bild.content == jpeg()
    assert "private" in bild.headers["cache-control"]
    pop = anna.get("/foto/1/ansehen?d=2026-11-11&pop=1").text
    assert 'src="/foto/1"' in pop and 'data-foto="fruehstueck"' in pop and 'action="/foto/loeschen"' in pop
    assert "Weiteres Foto" in pop and 'class="anzahl"' not in seite
    assert anna.get("/foto/1/ansehen").status_code == 200  # ohne JS als eigene Seite

    # Ben: sieht es nicht, auch nicht bei den Freunden, und kann es nicht löschen
    assert ben.get("/foto/1").status_code == 404
    assert ben.get("/foto/1/ansehen?pop=1").status_code == 303
    assert "/foto/" not in ben.get("/freunde/1?pop=1").text
    assert "/foto/1" not in ben.get("/tag").text
    assert ben.post("/foto/loeschen", data={"id": "1", "d": "2026-11-11"}).headers["location"].startswith("/tag?d=2026-11-11&f=")
    assert anna.get("/foto/1").status_code == 200

    assert anna.post("/foto/loeschen", data={"id": "1", "d": "2026-11-11"}).headers["location"].endswith("m=Foto%20gel%C3%B6scht")
    assert anna.get("/foto/1").status_code == 404


def test_fehler_beim_hochladen(anna_ben):
    anna, _ = anna_ben
    antwort = _hochladen(anna, daten=b"GIF89a....")
    assert antwort.status_code == 400 and "kein Foto" in antwort.json()["fehler"]
    assert _hochladen(anna, mahlzeit="mitternacht").status_code == 400
    assert anna.post("/foto", data={"d": "2026-11-11", "mahlzeit": "abend"}, headers={"x-blatt": "1"}).status_code == 400
    ohne_js = _hochladen(anna, daten=b"kaputt", blatt=False)
    assert ohne_js.status_code == 303 and "&f=" in ohne_js.headers["location"]
    assert not list(config.foto_dir().rglob("*.jpg")) if config.foto_dir().exists() else True
    ohne_anmeldung = TestClient(app, follow_redirects=False)
    assert _hochladen(ohne_anmeldung).headers["location"] == "/anmelden"
    assert ohne_anmeldung.get("/foto/1").headers["location"] == "/anmelden"


def test_backup_kopiert_neue_fotos(conn, nutzer):
    anna, _ = nutzer
    fotos.speichern(conn, anna, TAG, "snack", jpeg())
    conn.commit()
    backup.sichern()
    kopien = list((config.backup_dir() / "fotos").rglob("*.jpg"))
    assert len(kopien) == 1 and kopien[0].read_bytes() == jpeg()
    assert backup.fotos_sichern() == 0  # schon da


def test_fotos_liegen_neben_ihrer_datenbank(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "wegwerf.sqlite"))
    monkeypatch.delenv("FOTO_DIR", raising=False)
    assert config.foto_dir() == tmp_path / "wegwerf-fotos"


def test_migration_auf_schema_4(tmp_path):
    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.execute("DROP TABLE fotos")
        conn.execute("PRAGMA user_version = 3")
    with db.offen(pfad) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        conn.execute("SELECT id, nutzer_id, datum, mahlzeit, datei, bytes FROM fotos").fetchall()


def test_migration_auf_schema_9_behaelt_fotos_und_zaehler(tmp_path):
    """Alte Tabelle (eins je Mahlzeit) mit Fotos: nach dem Umbau sind sie noch da, ein zweites geht, und eine
    gelöschte id wird nicht neu vergeben."""
    pfad = tmp_path / "alt9.sqlite"
    with db.offen(pfad) as alt:
        alt.execute("INSERT INTO nutzer (id, name, passwort_hash, erstellt) VALUES (1, 'anna', 'x', '2026-11-01')")
        alt.executescript(
            "DROP TABLE fotos; CREATE TABLE fotos (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE, datum TEXT NOT NULL, "
            "mahlzeit TEXT NOT NULL, datei TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL, erstellt TEXT NOT NULL, "
            "UNIQUE (nutzer_id, datum, mahlzeit));"
            "INSERT INTO fotos VALUES (4, 1, '2026-11-11', 'mittag', '1/a.jpg', 10, '2026-11-11');"
            "INSERT INTO fotos VALUES (7, 1, '2026-11-11', 'abend', '1/b.jpg', 10, '2026-11-11');"
            "DELETE FROM fotos WHERE id = 7;"
            "PRAGMA user_version = 8;"
        )
    with db.offen(pfad) as neu:
        assert neu.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert [tuple(z) for z in neu.execute("SELECT id, mahlzeit FROM fotos")] == [(4, "mittag")]
        neue_id = fotos.speichern(neu, 1, TAG, "mittag", jpeg())
        assert neue_id == 8


def test_umbau_nur_einmal_auch_bei_gleichzeitigen_anfragen(tmp_path):
    """Nach einem Update kommen oft mehrere Anfragen auf einmal (vorher: eine bekam Fehler 500)."""
    from concurrent.futures import ThreadPoolExecutor

    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.execute("DROP TABLE fotos")
        conn.execute("PRAGMA user_version = 3")

    def oeffnen(_):
        with db.offen(pfad) as conn:
            return conn.execute("PRAGMA user_version").fetchone()[0]

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(oeffnen, range(8))) == {db.SCHEMA_VERSION}


def test_migration_auf_schema_10_steigung(tmp_path):
    """Version 9 → 10: `saetze` bekommt `steigung_pct`, bestehende Sätze bleiben (leer = 0 %)."""
    pfad = tmp_path / "alt.sqlite"
    conn = db.verbinden(pfad)
    conn.execute("INSERT INTO nutzer (name, passwort_hash, erstellt) VALUES ('a', 'x', '2026-11-01T00:00:00')")
    nid = conn.execute("SELECT id FROM nutzer").fetchone()[0]
    conn.executescript("ALTER TABLE saetze DROP COLUMN steigung_pct; PRAGMA user_version = 9;")
    conn.execute("INSERT INTO saetze (nutzer_id, datum, name, erstellt, dauer_s, strecke_m) "
                 "VALUES (?, '2026-11-01', 'Laufband', '2026-11-01T10:00:00', 1800, 3000)", (nid,))
    conn.commit()
    conn.close()
    neu = db.verbinden(pfad)
    assert neu.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    zeile = neu.execute("SELECT strecke_m, steigung_pct FROM saetze").fetchone()
    assert zeile["strecke_m"] == 3000 and zeile["steigung_pct"] is None
    neu.close()
