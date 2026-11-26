-- Schema Version 7. Änderungen nie hier nachtragen, sondern als Migration in db.py (und hier für frische DBs).
-- Zeitstempel: UTC-Text aus Python (zeit.stempel). Datum: ISO-Text (2026-11-15).

CREATE TABLE nutzer (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE COLLATE NOCASE,
    passwort_hash TEXT NOT NULL,
    ist_admin     INTEGER NOT NULL DEFAULT 0,
    erstellt      TEXT NOT NULL
);

-- Konto gibt es nur mit Einladung. Gespeichert wird nur der Hash des Codes.
CREATE TABLE einladungen (
    code_hash      TEXT PRIMARY KEY,
    erstellt_von   INTEGER REFERENCES nutzer(id),
    erstellt       TEXT NOT NULL,
    gueltig_bis    TEXT NOT NULL,
    eingeloest_von INTEGER REFERENCES nutzer(id)
);

CREATE TABLE sitzungen (
    token_hash  TEXT PRIMARY KEY,
    nutzer_id   INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    erstellt    TEXT NOT NULL,
    gueltig_bis TEXT NOT NULL
);

-- Passwort zurücksetzen (Schema 2): der Admin erzeugt einen Link für ein Konto. Nur Hash des Codes, gilt einmal.
CREATE TABLE ruecksetzungen (
    code_hash    TEXT PRIMARY KEY,
    nutzer_id    INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    erstellt_von INTEGER REFERENCES nutzer(id) ON DELETE SET NULL,
    erstellt     TEXT NOT NULL,
    gueltig_bis  TEXT NOT NULL,
    benutzt      TEXT
);
CREATE INDEX ix_ruecksetzungen_nutzer ON ruecksetzungen(nutzer_id);

CREATE TABLE anmelde_versuche (
    name TEXT NOT NULL COLLATE NOCASE,
    zeit TEXT NOT NULL
);

-- Lebensmittel sind für alle sichtbar (ein gemeinsamer Bestand), nutzer_id = wer es angelegt hat.
CREATE TABLE lebensmittel (
    id                INTEGER PRIMARY KEY,
    nutzer_id         INTEGER REFERENCES nutzer(id) ON DELETE SET NULL,
    name              TEXT NOT NULL,
    marke             TEXT NOT NULL DEFAULT '',
    suchname          TEXT NOT NULL,
    barcode           TEXT,
    kcal_100          REAL NOT NULL,
    eiweiss_100       REAL NOT NULL DEFAULT 0,
    kohlenhydrate_100 REAL NOT NULL DEFAULT 0,
    fett_100          REAL NOT NULL DEFAULT 0,
    portion_g         REAL,
    portion_name      TEXT NOT NULL DEFAULT '',  -- wie die Portion heißt (Schema 6), leer = „Portion“
    quelle            TEXT NOT NULL DEFAULT 'eigen',
    erstellt          TEXT NOT NULL,
    quelle_code       TEXT  -- Kennung in der Quelle (Schema 3), z. B. BLS-Code; macht den Import wiederholbar
);

-- Die Nährwerte stehen fertig gerechnet am Eintrag: ändert jemand später das Lebensmittel,
-- bleibt das Tagebuch von gestern, wie es war.
CREATE TABLE eintraege (
    id              INTEGER PRIMARY KEY,
    nutzer_id       INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum           TEXT NOT NULL,
    mahlzeit        TEXT NOT NULL CHECK (mahlzeit IN ('fruehstueck', 'mittag', 'abend', 'snack')),
    lebensmittel_id INTEGER REFERENCES lebensmittel(id) ON DELETE SET NULL,
    name            TEXT NOT NULL,
    menge_g         REAL NOT NULL,
    portionen       REAL,                      -- Anzahl, wenn in Portionen eingetragen (Schema 6), sonst leer
    portion_name    TEXT NOT NULL DEFAULT '',  -- Name der Portion beim Eintragen
    kcal            REAL NOT NULL,
    eiweiss         REAL NOT NULL DEFAULT 0,
    kohlenhydrate   REAL NOT NULL DEFAULT 0,
    fett            REAL NOT NULL DEFAULT 0,
    erstellt        TEXT NOT NULL
);

-- Fotos der Mahlzeiten (Schema 4, seit Schema 9 mehrere je Mahlzeit). Die Datei liegt im Ordner `config.foto_dir()`,
-- hier steht nur ihr Pfad darin (`<nutzer_id>/<zufall>.jpg`). Privat: nur der Nutzer selbst sieht es.
CREATE TABLE fotos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,  -- nie wieder vergeben: /foto/<id> darf ewig im Browser bleiben
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum     TEXT NOT NULL,
    mahlzeit  TEXT NOT NULL CHECK (mahlzeit IN ('fruehstueck', 'mittag', 'abend', 'snack')),
    datei     TEXT NOT NULL UNIQUE,
    bytes     INTEGER NOT NULL,
    erstellt  TEXT NOT NULL
);
CREATE INDEX ix_fotos_tag ON fotos(nutzer_id, datum);

-- Zugang für Claude (Schema 5): ein geheimer Konnektor-Link je Nutzer (`/mcp/<token>`), gespeichert nur als Hash.
-- Ein neuer Link ersetzt den alten; Passwort ändern/zurücksetzen schaltet ihn ab.
CREATE TABLE claude_zugaenge (
    token_hash TEXT PRIMARY KEY,
    nutzer_id  INTEGER NOT NULL UNIQUE REFERENCES nutzer(id) ON DELETE CASCADE,
    erstellt   TEXT NOT NULL,
    zuletzt    TEXT
);

-- Ziele mit Verlauf: es gilt das letzte Ziel mit ab_datum <= Tag.
CREATE TABLE ziele (
    nutzer_id     INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    ab_datum      TEXT NOT NULL,
    kcal          REAL NOT NULL,
    eiweiss       REAL,
    kohlenhydrate REAL,
    fett          REAL,
    PRIMARY KEY (nutzer_id, ab_datum)
);

-- Training (Schema 7, erweitert in 8). Übungen sind für alle gemeinsam (wie die Lebensmittel), Grundbestand von
-- wger.de (`quelle = 'wger'`, Lizenz und Autor je Übung) und Cardio-Grundbestand (`quelle = 'eigen'`, ohne Konto).
-- `koerpergewicht` = Übung ohne Gewicht (Klimmzug), Zusatzgewicht geht. `cardio` = Dauer und Strecke statt kg × Wdh.
CREATE TABLE uebungen (
    id             INTEGER PRIMARY KEY,
    nutzer_id      INTEGER REFERENCES nutzer(id) ON DELETE SET NULL,
    name           TEXT NOT NULL,
    suchname       TEXT NOT NULL,
    kategorie      TEXT NOT NULL DEFAULT '',  -- brust, ruecken, schultern, arme, beine, waden, bauch, cardio
    muskeln        TEXT NOT NULL DEFAULT '',  -- deutsche Namen, mit Komma
    geraet         TEXT NOT NULL DEFAULT '',
    koerpergewicht INTEGER NOT NULL DEFAULT 0,
    quelle         TEXT NOT NULL DEFAULT 'eigen',
    quelle_code    TEXT,
    lizenz         TEXT NOT NULL DEFAULT '',
    autor          TEXT NOT NULL DEFAULT '',
    erstellt       TEXT NOT NULL,
    cardio         INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX ix_uebungen_quelle_code ON uebungen(quelle, quelle_code) WHERE quelle_code IS NOT NULL;
CREATE INDEX ix_uebungen_suchname ON uebungen(suchname);

-- Ein Satz je Zeile, je Nutzer und Tag. Der Name steht als Schnappschuss dabei. `gewicht_kg` leer = Körpergewicht.
-- Kraft: Gewicht × Wiederholungen, dazu Art (Aufwärmen zählt nicht als Bestleistung), RIR (Wiederholungen in
-- Reserve, freiwillig) und Seite (links/rechts bei einarmigen Übungen). Cardio: `dauer_s`, `strecke_m` und
-- `steigung_pct` (Laufband, leer = 0 %).
CREATE TABLE saetze (
    id             INTEGER PRIMARY KEY,
    nutzer_id      INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum          TEXT NOT NULL,
    uebung_id      INTEGER REFERENCES uebungen(id) ON DELETE SET NULL,
    name           TEXT NOT NULL,
    gewicht_kg     REAL,
    wiederholungen INTEGER,
    erstellt       TEXT NOT NULL,
    art            TEXT NOT NULL DEFAULT 'normal' CHECK (art IN ('normal', 'aufwaermen', 'drop', 'versagen')),
    rir            INTEGER,
    seite          TEXT NOT NULL DEFAULT '' CHECK (seite IN ('', 'links', 'rechts')),
    dauer_s        INTEGER,
    strecke_m      INTEGER,
    steigung_pct   REAL
);
CREATE INDEX ix_saetze_nutzer_datum ON saetze(nutzer_id, datum);
CREATE INDEX ix_saetze_uebung ON saetze(uebung_id, nutzer_id);

-- Körpergewicht mit Verlauf (für die kcal-Schätzung beim Training): es gilt der letzte Wert bis zum Tag.
CREATE TABLE koerpergewicht (
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum     TEXT NOT NULL,
    kg        REAL NOT NULL,
    PRIMARY KEY (nutzer_id, datum)
);

-- Training-Plan (Schema 8), alles je Nutzer und privat.
-- Die Übungen eines Trainingstags in ihrer Reihenfolge, auch ohne Satz (aus einer Vorlage geplant).
-- `ziel_saetze`/`ziel_wdh` = geplant, `supersatz` = 1: im Wechsel mit der Übung davor.
CREATE TABLE training_uebungen (
    id          INTEGER PRIMARY KEY,
    nutzer_id   INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum       TEXT NOT NULL,
    uebung_id   INTEGER NOT NULL REFERENCES uebungen(id) ON DELETE CASCADE,
    pos         INTEGER NOT NULL,
    ziel_saetze INTEGER,
    ziel_wdh    INTEGER,
    supersatz   INTEGER NOT NULL DEFAULT 0,
    UNIQUE (nutzer_id, datum, uebung_id)
);
-- Ein Training je Tag: Start und Ende (für Dauer und kcal) und eine Notiz.
CREATE TABLE trainings (
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    datum     TEXT NOT NULL,
    start     TEXT,
    ende      TEXT,
    notiz     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (nutzer_id, datum)
);
-- Was jemand sich zu einer Übung merkt: Notiz („Sitz Stufe 4“) und Pausenzeit.
CREATE TABLE meine_uebungen (
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    uebung_id INTEGER NOT NULL REFERENCES uebungen(id) ON DELETE CASCADE,
    notiz     TEXT NOT NULL DEFAULT '',
    pause_s   INTEGER,
    PRIMARY KEY (nutzer_id, uebung_id)
);
-- Vorlagen („Push-Tag“): Übungen mit geplanten Sätzen und Wiederholungen.
CREATE TABLE vorlagen (
    id        INTEGER PRIMARY KEY,
    nutzer_id INTEGER NOT NULL REFERENCES nutzer(id) ON DELETE CASCADE,
    name      TEXT NOT NULL,
    erstellt  TEXT NOT NULL
);
CREATE TABLE vorlage_uebungen (
    vorlage_id  INTEGER NOT NULL REFERENCES vorlagen(id) ON DELETE CASCADE,
    pos         INTEGER NOT NULL,
    uebung_id   INTEGER NOT NULL REFERENCES uebungen(id) ON DELETE CASCADE,
    ziel_saetze INTEGER,
    ziel_wdh    INTEGER,
    supersatz   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (vorlage_id, pos)
);
CREATE INDEX ix_training_uebungen_tag ON training_uebungen(nutzer_id, datum);
CREATE INDEX ix_vorlagen_nutzer ON vorlagen(nutzer_id);

CREATE INDEX ix_eintraege_nutzer_datum ON eintraege(nutzer_id, datum);
CREATE INDEX ix_eintraege_lebensmittel ON eintraege(lebensmittel_id, nutzer_id);
CREATE INDEX ix_lebensmittel_suchname ON lebensmittel(suchname);
CREATE INDEX ix_lebensmittel_barcode ON lebensmittel(barcode);
CREATE UNIQUE INDEX ix_lebensmittel_quelle_code ON lebensmittel(quelle, quelle_code) WHERE quelle_code IS NOT NULL;
CREATE INDEX ix_sitzungen_nutzer ON sitzungen(nutzer_id);
CREATE INDEX ix_anmelde_versuche ON anmelde_versuche(name, zeit);
