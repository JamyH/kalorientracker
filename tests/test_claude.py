"""Konnektor für Claude (MCP): Link je Konto, Protokoll, Werkzeuge, nur das eigene Tagebuch."""
import base64

import pytest
from starlette.testclient import TestClient

from kalorien.fach import claude_zugang, fotos, konten, tagebuch
from kalorien.kern import db, zeit
from kalorien.web.app import app
from tests.test_fotos import jpeg


@pytest.fixture
def links():
    """Anna und Ben mit je einem Konnektor-Link, dazu ein Lebensmittel und ein Foto von Annas Mittagessen."""
    with db.offen() as conn:
        anna = konten.konto_anlegen(conn, konten.einladung_anlegen(conn), "Anna", "test-passwort-a")
        ben = konten.konto_anlegen(conn, konten.einladung_anlegen(conn), "Ben", "test-passwort-b")
        tagebuch.lebensmittel_anlegen(conn, anna, "Reis gekocht", 130, 2.7, 28, 0.3)
        fotos.speichern(conn, anna, zeit.heute(), "mittag", jpeg())
        return {"anna": claude_zugang.anlegen(conn, anna), "ben": claude_zugang.anlegen(conn, ben), "ids": (anna, ben)}


def rpc(token, methode, params=None, nr=1):
    antwort = TestClient(app).post(f"/mcp/{token}", json={"jsonrpc": "2.0", "id": nr, "method": methode, "params": params or {}})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def werkzeug(token, werkzeug_name, **args):
    ergebnis = rpc(token, "tools/call", {"name": werkzeug_name, "arguments": args})["result"]
    return ergebnis, "\n".join(x.get("text", "") for x in ergebnis["content"])


def test_verbinden_und_werkzeuge(links):
    start = rpc(links["anna"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                              "clientInfo": {"name": "claude-ai", "version": "1"}})["result"]
    assert start["protocolVersion"] == "2025-06-18" and "tools" in start["capabilities"] and "Anna" in start["instructions"]
    benachrichtigung = TestClient(app).post(f"/mcp/{links['anna']}", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert benachrichtigung.status_code == 202
    namen = {w["name"] for w in rpc(links["anna"], "tools/list")["result"]["tools"]}
    assert namen == {"tag_ansehen", "foto_ansehen", "foto_hochladen", "lebensmittel_suchen", "eintragen", "schaetzung_eintragen", "eintrag_loeschen", "eintrag_aendern",
                     "training_ansehen", "uebungen_suchen", "uebung_verlauf", "saetze_eintragen", "satz_loeschen",
                     "gewicht_eintragen", "gewicht_verlauf"}
    assert rpc(links["anna"], "ping")["result"] == {}
    assert rpc(links["anna"], "gibts/nicht")["error"]["code"] == -32601


def test_foto_ansehen_schaetzen_eintragen(links):
    a = links["anna"]
    _, text = werkzeug(a, "tag_ansehen")
    assert "Mittagessen (mittag) · Foto vorhanden" in text and "heute ist 11.11.2026" in text
    ergebnis, _ = werkzeug(a, "foto_ansehen", mahlzeit="mittag")
    bild = next(x for x in ergebnis["content"] if x["type"] == "image")
    assert bild["mimeType"] == "image/jpeg" and base64.b64decode(bild["data"]) == jpeg()
    _, text = werkzeug(a, "foto_ansehen", mahlzeit="abend")
    assert "Kein Foto" in text

    _, text = werkzeug(a, "lebensmittel_suchen", suche="reis")
    lm_id = int(text.split("[")[1].split("]")[0])
    _, text = werkzeug(a, "eintragen", mahlzeit="mittag", lebensmittel_id=lm_id, menge_g=200)
    assert "Reis gekocht, 200 g, 260 kcal" in text
    _, text = werkzeug(a, "schaetzung_eintragen", mahlzeit="mittag", name="Hähnchen-Curry", menge_g=250, kcal=410,
                       eiweiss_g=30, fett_g=22)
    assert "Hähnchen-Curry (geschätzt), 250 g, 410 kcal" in text
    with db.offen() as conn:
        tag = tagebuch.tag(conn, links["ids"][0], zeit.heute())
        assert tag["summe"]["kcal"] == pytest.approx(670)
        assert conn.execute("SELECT COUNT(*) FROM lebensmittel WHERE name LIKE '%Curry%'").fetchone()[0] == 0  # nicht im Bestand
    eintrag_id = int(text.split("[")[1].split("]")[0])
    _, text = werkzeug(a, "eintrag_loeschen", eintrag_id=eintrag_id)
    assert "gelöscht" in text


def test_fehler_kommen_als_text_zurueck(links):
    a = links["anna"]
    for name, args in (("eintragen", {"mahlzeit": "mittag", "lebensmittel_id": 999, "menge_g": 10}),
                       ("schaetzung_eintragen", {"mahlzeit": "nachts", "name": "x", "menge_g": 1, "kcal": 1}),
                       ("tag_ansehen", {"datum": "gestern"}),
                       ("eintrag_loeschen", {"eintrag_id": 12345})):
        ergebnis, text = werkzeug(a, name, **args)
        assert ergebnis["isError"] is True and text, name


def test_nur_das_eigene_tagebuch(links):
    b = links["ben"]
    _, text = werkzeug(b, "foto_ansehen", mahlzeit="mittag")
    assert "Kein Foto" in text
    _, text = werkzeug(links["anna"], "schaetzung_eintragen", mahlzeit="abend", name="Pizza", menge_g=300, kcal=800)
    annas_eintrag = int(text.split("[")[1].split("]")[0])
    ergebnis, _ = werkzeug(b, "eintrag_loeschen", eintrag_id=annas_eintrag)
    assert ergebnis["isError"] is True
    _, text = werkzeug(b, "tag_ansehen")
    assert "Pizza" not in text
    _, text = werkzeug(links["anna"], "tag_ansehen")
    assert "Pizza (geschätzt)" in text


def test_link_ungueltig_neu_und_abgeschaltet(links):
    browser = TestClient(app)
    nachricht = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert browser.post("/mcp/falsch", json=nachricht).status_code == 404
    assert browser.get(f"/mcp/{links['anna']}").status_code == 405
    assert browser.post(f"/mcp/{links['anna']}", content=b"{kaputt").status_code == 400
    anna, ben = links["ids"]
    with db.offen() as conn:
        neu = claude_zugang.anlegen(conn, anna)  # alter Link gilt nicht mehr
    assert browser.post(f"/mcp/{links['anna']}", json=nachricht).status_code == 404
    assert browser.post(f"/mcp/{neu}", json=nachricht).status_code == 200
    with db.offen() as conn:
        assert claude_zugang.stand(conn, anna)["zuletzt"] is not None
        konten.passwort_aendern(conn, anna, "test-passwort-a", "ganz-neu-123")  # schaltet Claude auch ab
    assert browser.post(f"/mcp/{neu}", json=nachricht).status_code == 404
    assert browser.post(f"/mcp/{links['ben']}", json=nachricht).status_code == 200


def test_seite_mehr(links):
    browser = TestClient(app, follow_redirects=False)
    assert browser.post("/anmelden", data={"name": "Anna", "passwort": "test-passwort-a"}).status_code == 303
    assert "Eingerichtet am" in browser.get("/mehr").text  # Fixture hat schon einen Link angelegt
    seite = browser.post("/claude/neu").text
    assert "http://127.0.0.1:8800/mcp/" in seite and "Konnektoren" in seite
    link = seite.split('id="claude-link" readonly value="')[1].split('"')[0]
    assert TestClient(app).post(link.replace("http://127.0.0.1:8800", ""), json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 200
    assert browser.post("/claude/aus").headers["location"].startswith("/mehr?m=")
    assert "Konnektor-Link erstellen" in browser.get("/mehr").text
    assert TestClient(app, follow_redirects=False).post("/claude/neu").headers["location"] == "/anmelden"


def test_migration_auf_schema_5(tmp_path):
    pfad = tmp_path / "alt.sqlite"
    with db.offen(pfad) as conn:
        conn.execute("DROP TABLE claude_zugaenge")
        conn.execute("PRAGMA user_version = 4")
    with db.offen(pfad) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        conn.execute("SELECT token_hash, nutzer_id, erstellt, zuletzt FROM claude_zugaenge").fetchall()


def test_gewicht_ueber_konnektor(links):
    _, text = werkzeug(links["anna"], "gewicht_eintragen", kg=72.1)
    assert text.startswith("Eingetragen: 72,1 kg")
    _, text = werkzeug(links["anna"], "gewicht_verlauf")
    assert "72,1 kg" in text and "ab einer Woche" in text
    _, text = werkzeug(links["ben"], "gewicht_verlauf")
    assert "Noch kein Gewicht" in text
    ergebnis, _ = werkzeug(links["anna"], "gewicht_eintragen", kg=5)
    assert ergebnis["isError"] is True
