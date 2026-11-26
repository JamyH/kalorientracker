"""SQLite-Verbindung (WAL, Fremdschlüssel) und Migrationen über `PRAGMA user_version`.

Neue Schema-Version: SCHEMA_VERSION hochzählen, `_migration_N(conn)` schreiben und in MIGRATIONEN eintragen,
dazu `schema.sql` für frische Datenbanken anpassen. Vor dem Ausrollen ein Backup mit Zusatz (`kt backup --zusatz vor-…`).
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from kalorien.kern import config
from kalorien.kern.pruefen import suchname

SCHEMA_VERSION = 10
# Der Server beantwortet Anfragen in mehreren Threads: nach einem Update darf nur einer die Datenbank umbauen.
_UMBAU = threading.Lock()


def _migration_2(conn: sqlite3.Connection) -> None:
    """Tabelle für Links zum Passwort-Zurücksetzen."""
    conn.executescript(
        "CREATE TABLE ruecksetzungen (code_hash TEXT PRIMARY KEY, "
        "nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE, "
        "erstellt_von INTEGER REFERENCES nutzer(id) ON DELETE SET NULL, "
        "erstellt TEXT NOT NULL, gueltig_bis TEXT NOT NULL, benutzt TEXT); "
        "CREATE INDEX ix_ruecksetzungen_nutzer ON ruecksetzungen(nutzer_id);"
    )


def _migration_3(conn: sqlite3.Connection) -> None:
    """Kennung des Lebensmittels in seiner Quelle (BLS-Code), damit ein Import nichts doppelt anlegt."""
    conn.executescript(
        "ALTER TABLE lebensmittel ADD COLUMN quelle_code TEXT; "
        "CREATE UNIQUE INDEX ix_lebensmittel_quelle_code ON lebensmittel(quelle, quelle_code) "
        "WHERE quelle_code IS NOT NULL;"
    )
    # Suchform kennt jetzt keine Satzzeichen mehr (und „Hafer Flocken“ auch als „haferflocken“): neu berechnen
    for lm in conn.execute("SELECT id, name, marke FROM lebensmittel").fetchall():
        conn.execute("UPDATE lebensmittel SET suchname = ? WHERE id = ?", (suchname(lm[1], lm[2]), lm[0]))


def _migration_4(conn: sqlite3.Connection) -> None:
    """Fotos der Mahlzeiten (die Dateien selbst liegen im Ordner `config.foto_dir()`)."""
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS fotos (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE, datum TEXT NOT NULL, "
        "mahlzeit TEXT NOT NULL CHECK (mahlzeit IN ('fruehstueck', 'mittag', 'abend', 'snack')), "
        "datei TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL, erstellt TEXT NOT NULL, "
        "UNIQUE (nutzer_id, datum, mahlzeit));"
    )


def _migration_5(conn: sqlite3.Connection) -> None:
    """Geheimer Konnektor-Link für Claude, je Nutzer einer."""
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS claude_zugaenge (token_hash TEXT PRIMARY KEY, "
        "nutzer_id INTEGER NOT NULL UNIQUE REFERENCES nutzer(id) ON DELETE CASCADE, "
        "erstellt TEXT NOT NULL, zuletzt TEXT);"
    )


def _migration_6(conn: sqlite3.Connection) -> None:
    """Portionen mit Namen („Scheibe“) und Einträge in Portionen."""
    for tabelle, spalte, art in (("lebensmittel", "portion_name", "TEXT NOT NULL DEFAULT ''"),
                                 ("eintraege", "portionen", "REAL"),
                                 ("eintraege", "portion_name", "TEXT NOT NULL DEFAULT ''")):
        if spalte not in {z[1] for z in conn.execute(f"PRAGMA table_info({tabelle})")}:
            conn.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} {art}")


def _migration_7(conn: sqlite3.Connection) -> None:
    """Training im Gym: Übungen (gemeinsam), Sätze und Körpergewicht (je Nutzer)."""
    conn.executescript(TRAINING_SQL)


# Für frische Datenbanken steht dasselbe in `schema.sql`.
TRAINING_SQL = """
CREATE TABLE IF NOT EXISTS uebungen (
    id INTEGER PRIMARY KEY, nutzer_id INTEGER REFERENCES nutzer(id) ON DELETE SET NULL,
    name TEXT NOT NULL, suchname TEXT NOT NULL, kategorie TEXT NOT NULL DEFAULT '',
    muskeln TEXT NOT NULL DEFAULT '', geraet TEXT NOT NULL DEFAULT '', koerpergewicht INTEGER NOT NULL DEFAULT 0,
    quelle TEXT NOT NULL DEFAULT 'eigen', quelle_code TEXT, lizenz TEXT NOT NULL DEFAULT '',
    autor TEXT NOT NULL DEFAULT '', erstellt TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS ix_uebungen_quelle_code ON uebungen(quelle, quelle_code) WHERE quelle_code IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_uebungen_suchname ON uebungen(suchname);
CREATE TABLE IF NOT EXISTS saetze (
    id INTEGER PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum TEXT NOT NULL, uebung_id INTEGER REFERENCES uebungen(id) ON DELETE SET NULL, name TEXT NOT NULL,
    gewicht_kg REAL, wiederholungen INTEGER NOT NULL, erstellt TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_saetze_nutzer_datum ON saetze(nutzer_id, datum);
CREATE INDEX IF NOT EXISTS ix_saetze_uebung ON saetze(uebung_id, nutzer_id);
CREATE TABLE IF NOT EXISTS koerpergewicht (
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE, datum TEXT NOT NULL, kg REAL NOT NULL,
    PRIMARY KEY (nutzer_id, datum));
"""


def _migration_8(conn: sqlite3.Connection) -> None:
    """Training ausgebaut: Cardio-Übungen, Satz-Art/RIR/Seite/Dauer/Strecke, geplante Übungen je Tag (Reihenfolge,
    Supersätze), Start/Ende/Notiz je Training, Notiz und Pause je Übung, Vorlagen.

    `saetze` wird neu gebaut, weil `wiederholungen` bei Cardio leer sein darf (SQLite kann NOT NULL nicht entfernen)."""
    if "cardio" not in {z[1] for z in conn.execute("PRAGMA table_info(uebungen)")}:
        conn.execute("ALTER TABLE uebungen ADD COLUMN cardio INTEGER NOT NULL DEFAULT 0")
    conn.executescript(
        "ALTER TABLE saetze RENAME TO saetze_alt; "
        "DROP INDEX IF EXISTS ix_saetze_nutzer_datum; DROP INDEX IF EXISTS ix_saetze_uebung; " + SAETZE_SQL +
        "INSERT INTO saetze (id, nutzer_id, datum, uebung_id, name, gewicht_kg, wiederholungen, erstellt) "
        "SELECT id, nutzer_id, datum, uebung_id, name, gewicht_kg, wiederholungen, erstellt FROM saetze_alt; "
        "DROP TABLE saetze_alt;" + PLAN_SQL
    )
    # Bisherige Trainingstage: Übungen in der Reihenfolge ihres ersten Satzes
    conn.execute(
        "INSERT OR IGNORE INTO training_uebungen (nutzer_id, datum, uebung_id, pos) "
        "SELECT nutzer_id, datum, uebung_id, ROW_NUMBER() OVER (PARTITION BY nutzer_id, datum ORDER BY MIN(id)) "
        "FROM saetze WHERE uebung_id IS NOT NULL GROUP BY nutzer_id, datum, uebung_id"
    )


SAETZE_SQL = """
CREATE TABLE saetze (
    id INTEGER PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum TEXT NOT NULL, uebung_id INTEGER REFERENCES uebungen(id) ON DELETE SET NULL, name TEXT NOT NULL,
    gewicht_kg REAL, wiederholungen INTEGER, erstellt TEXT NOT NULL,
    art TEXT NOT NULL DEFAULT 'normal' CHECK (art IN ('normal', 'aufwaermen', 'drop', 'versagen')),
    rir INTEGER, seite TEXT NOT NULL DEFAULT '' CHECK (seite IN ('', 'links', 'rechts')),
    dauer_s INTEGER, strecke_m INTEGER, steigung_pct REAL);
CREATE INDEX ix_saetze_nutzer_datum ON saetze(nutzer_id, datum);
CREATE INDEX ix_saetze_uebung ON saetze(uebung_id, nutzer_id);
"""
# Für frische Datenbanken steht dasselbe in `schema.sql`.
PLAN_SQL = """
CREATE TABLE IF NOT EXISTS training_uebungen (
    id INTEGER PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum TEXT NOT NULL, uebung_id INTEGER NOT NULL REFERENCES uebungen(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL, ziel_saetze INTEGER, ziel_wdh INTEGER, supersatz INTEGER NOT NULL DEFAULT 0,
    UNIQUE (nutzer_id, datum, uebung_id));
CREATE TABLE IF NOT EXISTS trainings (
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE, datum TEXT NOT NULL,
    start TEXT, ende TEXT, notiz TEXT NOT NULL DEFAULT '', PRIMARY KEY (nutzer_id, datum));
CREATE TABLE IF NOT EXISTS meine_uebungen (
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    uebung_id INTEGER NOT NULL REFERENCES uebungen(id) ON DELETE CASCADE,
    notiz TEXT NOT NULL DEFAULT '', pause_s INTEGER, PRIMARY KEY (nutzer_id, uebung_id));
CREATE TABLE IF NOT EXISTS vorlagen (
    id INTEGER PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    name TEXT NOT NULL, erstellt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vorlage_uebungen (
    vorlage_id INTEGER NOT NULL REFERENCES vorlagen(id) ON DELETE CASCADE, pos INTEGER NOT NULL,
    uebung_id INTEGER NOT NULL REFERENCES uebungen(id) ON DELETE CASCADE, ziel_saetze INTEGER, ziel_wdh INTEGER,
    supersatz INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (vorlage_id, pos));
CREATE INDEX IF NOT EXISTS ix_training_uebungen_tag ON training_uebungen(nutzer_id, datum);
CREATE INDEX IF NOT EXISTS ix_vorlagen_nutzer ON vorlagen(nutzer_id);
"""


def _migration_9(conn: sqlite3.Connection) -> None:
    """Mehrere Fotos je Mahlzeit: die Regel „eins je Nutzer, Tag und Mahlzeit“ fällt weg. SQLite kann eine
    UNIQUE-Regel nicht einzeln löschen, also wird die Tabelle neu gebaut. Die ids bleiben, und auch der Zähler
    für neue ids läuft weiter (sonst bekäme ein neues Foto die id eines gelöschten, das noch im Browser liegt)."""
    zaehler = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'fotos'").fetchone()
    conn.executescript(
        "CREATE TABLE fotos_neu (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE, datum TEXT NOT NULL, "
        "mahlzeit TEXT NOT NULL CHECK (mahlzeit IN ('fruehstueck', 'mittag', 'abend', 'snack')), "
        "datei TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL, erstellt TEXT NOT NULL); "
        "INSERT INTO fotos_neu (id, nutzer_id, datum, mahlzeit, datei, bytes, erstellt) "
        "SELECT id, nutzer_id, datum, mahlzeit, datei, bytes, erstellt FROM fotos; "
        "DROP TABLE fotos; "
        "ALTER TABLE fotos_neu RENAME TO fotos; "
        "CREATE INDEX IF NOT EXISTS ix_fotos_tag ON fotos(nutzer_id, datum);"
    )
    if zaehler is not None:
        conn.execute("UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = 'fotos'", (zaehler[0],))
        conn.execute("INSERT INTO sqlite_sequence (name, seq) SELECT 'fotos', ? "
                     "WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'fotos')", (zaehler[0],))


def _migration_10(conn: sqlite3.Connection) -> None:
    """Cardio: Steigung in % je Satz (Laufband). Leer = 0 %, fließt in die kcal-Schätzung ein."""
    if "steigung_pct" not in {z[1] for z in conn.execute("PRAGMA table_info(saetze)")}:
        conn.execute("ALTER TABLE saetze ADD COLUMN steigung_pct REAL")


# Version -> Funktion, die eine DB von Version-1 auf Version hebt.
MIGRATIONEN: dict[int, object] = {2: _migration_2, 3: _migration_3, 4: _migration_4, 5: _migration_5,
                                 6: _migration_6, 7: _migration_7, 8: _migration_8, 9: _migration_9,
                                 10: _migration_10}


def verbinden(pfad: Path | str | None = None) -> sqlite3.Connection:
    pfad = Path(pfad) if pfad else config.db_pfad()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(pfad, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    initialisieren(conn)
    return conn


def initialisieren(conn: sqlite3.Connection) -> None:
    if conn.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
        return
    with _UMBAU:
        _umbauen(conn)


def _umbauen(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]  # neu lesen: ein anderer Thread war vielleicht schneller
    if version >= SCHEMA_VERSION:
        return
    if version == 0:
        schema = (config.PAKET_DIR / "kern" / "schema.sql").read_text(encoding="utf-8")
        conn.executescript(schema)
    else:
        for ziel in range(version + 1, SCHEMA_VERSION + 1):
            MIGRATIONEN[ziel](conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


@contextmanager
def offen(pfad: Path | str | None = None):
    """Verbindung für einen Arbeitsschritt: am Ende speichern, bei Fehler alles zurück."""
    conn = verbinden(pfad)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
