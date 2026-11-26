"""Gemeinsamer Lebensmittel-Bestand: BLS-Import, Excel lesen, Suche mit Reihenfolge, Online-Suche bei Open Food Facts."""
import zipfile
from xml.sax.saxutils import escape

import pytest
from starlette.testclient import TestClient

from kalorien.fach import bls, konten, openfoodfacts, tagebuch
from kalorien.kern import db, xlsx, zeit
from kalorien.web.app import app

KOPF = ["BLS Code", "Lebensmittelbezeichnung", "Food name", "ENERCJ Energie (Kilojoule) [kJ/100g]",
        "ENERCC Energie (Kilokalorien) [kcal/100g]", "ENERCC Datenherkunft", "PROT625 Protein (Nx6,25) [g/100g]",
        "FAT Fett [g/100g]", "CHO Kohlenhydrate, verfügbar [g/100g]", "CHORL Cholesterin [mg/100g]"]


def _spalte(i: int) -> str:
    name = ""
    i += 1
    while i:
        i, rest = divmod(i - 1, 26)
        name = chr(65 + rest) + name
    return name


def _xlsx(pfad, zeilen):
    """Kleine echte .xlsx: Texte über sharedStrings, Zahlen als Zahl, leere Zellen fehlen ganz."""
    texte, xml_zeilen = [], []
    for r, zeile in enumerate(zeilen, 1):
        zellen = []
        for c, wert in enumerate(zeile):
            ref = f"{_spalte(c)}{r}"
            if wert is None or wert == "":
                continue
            if isinstance(wert, (int, float)):
                zellen.append(f'<c r="{ref}"><v>{wert}</v></c>')
            else:
                texte.append(wert)
                zellen.append(f'<c r="{ref}" t="s"><v>{len(texte) - 1}</v></c>')
        xml_zeilen.append(f'<row r="{r}">{"".join(zellen)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(pfad, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(f"<si><t>{escape(t)}</t></si>" for t in texte) + "</sst>")
        zf.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(xml_zeilen)}</sheetData></worksheet>')
    return pfad


@pytest.fixture
def bls_datei(tmp_path):
    lang = "Auflauf aus Eier-Frischteigwaren mit Pilzsauce von Bechamelsauce und Gouda, überbacken im Ofen mit Kräutern"
    return _xlsx(tmp_path / "bls.xlsx", [
        KOPF,
        ["F110100", "Apfel roh", "Apple raw", 243, 58, "Formelberechnung", 0.3, "TR", 12.4, 0],
        ["E111100", "Hühnerei roh", "Hen egg raw", 573, 137, "Formelberechnung", 12.9, 9.7, 0.7, 396],
        ["C133000", "Hafer Flocken", "Oat flakes", 1517, 362, "Formelberechnung", 13.5, 7, 58.7, 0],
        ["X000001", "Ohne Energie", "No energy", "", "", "", 1, 1, 1, 0],
        ["X000002", lang, "Long", 600, 143.4, "Formelberechnung", 6.04, 7.96, 10.94, 20],
    ])


def test_xlsx_liest_texte_zahlen_und_luecken(tmp_path):
    pfad = _xlsx(tmp_path / "t.xlsx", [["a", "", 3], ["", "ü & <b>", 1.5]])
    assert list(xlsx.zeilen(pfad)) == [["a", "", "3"], ["", "ü & <b>", "1.5"]]


def test_bls_import_legt_nur_fehlendes_an(conn, nutzer, bls_datei):
    assert bls.importieren(conn, bls_datei) == (4, 0)  # „Ohne Energie“ fehlt (keine kcal)
    apfel = conn.execute("SELECT * FROM lebensmittel WHERE quelle_code = 'F110100'").fetchone()
    assert (apfel["name"], apfel["kcal_100"], apfel["fett_100"], apfel["quelle"], apfel["nutzer_id"]) == \
        ("Apfel roh", 58, 0, "bls", None)  # „TR“ = Spuren = 0
    lang = conn.execute("SELECT * FROM lebensmittel WHERE quelle_code = 'X000002'").fetchone()
    assert len(lang["name"]) <= 80 and lang["name"].endswith("…")
    assert (lang["kcal_100"], lang["eiweiss_100"]) == (143, 6.0)
    # jemand korrigiert den Apfel, dann zweiter Import: nichts doppelt, die Korrektur bleibt
    tagebuch.lebensmittel_aendern(conn, nutzer[0], apfel["id"], zeit.heute(), "Apfel roh", 52)
    assert bls.importieren(conn, bls_datei) == (0, 4)
    assert conn.execute("SELECT kcal_100 FROM lebensmittel WHERE id = ?", (apfel["id"],)).fetchone()[0] == 52


def test_bls_falsche_datei(tmp_path):
    with pytest.raises(ValueError, match="ENERCC"):
        list(bls.einlesen(_xlsx(tmp_path / "x.xlsx", [["BLS Code", "Name"], ["A", "B"]])))


def test_suche_findet_bls_namen_unter_gaengigen_woertern(conn, nutzer, bls_datei):
    bls.importieren(conn, bls_datei)
    tagebuch.lebensmittel_anlegen(conn, None, "Eierlikör", 280)
    namen = lambda q: [x["name"] for x in tagebuch.lebensmittel_suchen(conn, nutzer[0], q)]  # noqa: E731
    assert namen("ei")[0] == "Hühnerei roh"  # Suchwort „ei“, steht vor „Eierlikör“
    assert namen("haferflocken") == ["Hafer Flocken"]  # zusammengeschrieben gefunden


def test_suche_reihenfolge(conn, nutzer):
    anna, ben = nutzer
    for name in ("Buttermilch", "Milchreis", "Apfelreis mit Milch", "Milch fettarm, frisch, 1,5 % Fett"):
        tagebuch.lebensmittel_anlegen(conn, None, name, 60)
    namen = lambda q, wer=anna: [x["name"] for x in tagebuch.lebensmittel_suchen(conn, wer, q)]  # noqa: E731
    # erstes Wort genau > fängt damit an > eigenes Wort > steckt drin
    assert namen("milch") == ["Milch fettarm, frisch, 1,5 % Fett", "Milchreis", "Apfelreis mit Milch", "Buttermilch"]
    # was alle zusammen oft essen, rückt nach oben (für jeden)
    butter = conn.execute("SELECT id FROM lebensmittel WHERE name = 'Buttermilch'").fetchone()[0]
    tagebuch.eintragen(conn, ben, zeit.heute(), "snack", butter, 200)
    assert namen("milch")[0] == "Buttermilch"
    # selbst Gegessenes steht ganz oben
    reis = conn.execute("SELECT id FROM lebensmittel WHERE name = 'Milchreis'").fetchone()[0]
    tagebuch.eintragen(conn, anna, zeit.heute(), "snack", reis, 200)
    assert namen("milch")[:2] == ["Milchreis", "Buttermilch"]
    assert namen("milch", ben)[0] == "Buttermilch"  # bei Ben zählt Annas Milchreis nur als „beliebt“


def test_migration_auf_schema_3_rechnet_suchnamen_neu(tmp_path):
    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.execute("DROP TABLE fotos")  # Stand vor Schema 4
        conn.execute("DROP INDEX ix_lebensmittel_quelle_code")
        conn.execute("ALTER TABLE lebensmittel DROP COLUMN quelle_code")
        conn.execute("INSERT INTO lebensmittel (name, marke, suchname, kcal_100, erstellt) "
                     "VALUES ('H-Milch, Bio', 'Berchtesgadener Land', 'h-milch, bio berchtesgadener land', 66, 'x')")
        conn.execute("PRAGMA user_version = 2")
    with db.offen(pfad) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert conn.execute("SELECT suchname, quelle_code FROM lebensmittel").fetchone()[:] == \
            ("hmilch bio berchtesgadener land", None)


# ---------- Online-Suche bei Open Food Facts ----------

SKYR = {"code": "4337185761638", "name": "Skyr natur", "marke": "K-Classic", "kcal_100": 64.0, "eiweiss_100": 11.0,
        "kohlenhydrate_100": 4.0, "fett_100": 0.2, "portion_g": None}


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


def test_umwandeln_marken_als_liste():
    assert openfoodfacts.umwandeln({"product_name": "Skyr", "brands": ["K-Classic", "Kaufland"]})["marke"] == "K-Classic"


def test_online_suche_und_auswahl_speichert_fuer_alle(anna_ben, monkeypatch):
    anna, ben = anna_ben
    gesucht = []
    monkeypatch.setattr(openfoodfacts, "suchen", lambda q: gesucht.append(q) or [SKYR])
    monkeypatch.setattr(openfoodfacts, "holen", lambda code: {k: v for k, v in SKYR.items() if k != "code"})

    assert "data-online" in anna.get("/suche?q=skyr").text  # Knopf erscheint erst mit Suchtext
    assert "data-online" not in anna.get("/suche?q=").text
    assert anna.get("/suche/online?q=s").text == "" and gesucht == []  # zu kurz: gar nicht erst fragen
    liste = anna.get("/suche/online?q=skyr natur").text
    assert gesucht == ["skyr natur"] and 'data-code="4337185761638"' in liste and "K-Classic" in liste
    # noch nichts gespeichert, bis jemand es wählt
    assert "Skyr" not in ben.get("/suche?q=skyr").text

    gewaehlt = anna.get("/barcode?code=4337185761638").json()  # so übernimmt das Blatt einen Online-Treffer
    assert gewaehlt["gefunden"] and gewaehlt["name"] == "Skyr natur (K-Classic)"
    assert "Skyr natur" in ben.get("/suche?q=skyr").text  # jetzt für alle da
    assert 'data-code="4337185761638"' not in anna.get("/suche/online?q=skyr").text  # nicht doppelt anbieten


def test_online_suche_ohne_netz(anna_ben, monkeypatch):
    anna, _ = anna_ben

    def kaputt(q):
        raise OSError("weg")

    monkeypatch.setattr(openfoodfacts, "suchen", kaputt)
    antwort = anna.get("/suche/online?q=skyr")
    assert antwort.status_code == 200 and "antwortet gerade nicht" in antwort.text
