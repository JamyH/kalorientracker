import pytest
from starlette.testclient import TestClient

from kalorien.fach import konten
from kalorien.kern import db
from kalorien.web.app import app
from kalorien.web.geruest import COOKIE


def _einladung() -> str:
    with db.offen() as conn:
        return konten.einladung_anlegen(conn)


def _konto(name: str, passwort: str) -> TestClient:
    """Eigener Browser je Person, über die Einladung angemeldet."""
    browser = TestClient(app, follow_redirects=False)
    antwort = browser.post(f"/einladung/{_einladung()}", data={"name": name, "passwort": passwort})
    assert antwort.status_code == 303 and antwort.headers["location"].startswith("/mehr")
    return browser


@pytest.fixture
def anna():
    return _konto("Anna", "test-passwort-a")


def test_ohne_anmeldung_kommt_man_nirgends_hin():
    browser = TestClient(app, follow_redirects=False)
    for pfad in ("/", "/tag", "/verlauf", "/mehr", "/suche?q=a"):
        antwort = browser.get(pfad)
        assert (antwort.status_code, antwort.headers["location"]) == (303, "/anmelden"), pfad
    assert browser.post("/eintrag", data={"menge_g": "50"}).headers["location"] == "/anmelden"
    assert browser.get("/anmelden").status_code == 200
    assert browser.get("/gesund").json()["ok"] is True


def test_app_symbol_und_manifest(anna):
    """„Zum Home-Bildschirm“: Manifest und Symbole kommen vom eigenen Server, auch ohne Anmeldung."""
    browser = TestClient(app, follow_redirects=False)
    manifest = browser.get("/manifest.webmanifest").json()
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/tag"
    for symbol in manifest["icons"]:
        assert browser.get(symbol["src"]).headers["content-type"] == "image/png"
    assert browser.get("/apple-touch-icon.png").status_code == 200
    seite = anna.get("/tag").text
    assert 'rel="manifest"' in seite and 'rel="apple-touch-icon"' in seite and "/blatt.js?v=" in seite
    assert '<svg class="ring"' in seite and 'name="mahlzeit" value="snack"' in seite


def test_vorladen_nur_angemeldet(anna):
    regeln = anna.get("/tag").headers["speculation-rules"].strip('"')
    antwort = anna.get(regeln)
    assert antwort.headers["content-type"] == "application/speculationrules+json"
    assert ".leiste a" in antwort.json()["prefetch"][0]["where"]["selector_matches"]
    assert "speculation-rules" not in TestClient(app).get("/anmelden").headers


def test_sicherheits_kopfzeilen_und_cookie(anna):
    antwort = anna.get("/tag")
    assert "default-src 'self'" in antwort.headers["content-security-policy"]
    assert antwort.headers["x-frame-options"] == "DENY"
    assert "style=" not in antwort.text and "onclick" not in antwort.text  # sonst blockt die Seite sich selbst
    browser = TestClient(app, follow_redirects=False)
    kopf = browser.post("/anmelden", data={"name": "Anna", "passwort": "test-passwort-a"}).headers["set-cookie"]
    assert COOKIE in kopf and "HttpOnly" in kopf and "SameSite=lax" in kopf


def test_falsche_anmeldung(anna):
    browser = TestClient(app, follow_redirects=False)
    antwort = browser.post("/anmelden", data={"name": "Anna", "passwort": "falsches-passwort"})
    assert antwort.status_code == 400 and "stimmt nicht" in antwort.text
    assert 'value="Anna"' in antwort.text  # Name bleibt im Formular stehen
    assert browser.get("/tag").status_code == 303


def test_abgelaufene_einladung_und_fehler_im_formular(anna):
    browser = TestClient(app, follow_redirects=False)
    assert "gilt nicht mehr" in browser.get("/einladung/gibtsnicht").text
    antwort = browser.post(f"/einladung/{_einladung()}", data={"name": "Ben", "passwort": "kurz"})
    assert antwort.status_code == 400 and "mindestens 8" in antwort.text and 'value="Ben"' in antwort.text


def test_fremde_herkunft_wird_abgelehnt(anna):
    antwort = anna.post("/ziel", data={"kcal": "2000"}, headers={"Origin": "https://boese.example"})
    assert antwort.status_code == 403
    assert anna.post("/ziel", data={"kcal": "2000"}, headers={"Origin": "http://testserver"}).status_code == 303


def test_ziel_eintragen_ansehen_loeschen(anna):
    anna.post("/ziel", data={"kcal": "2000", "eiweiss": "120"})
    # neues Lebensmittel gleich mit eintragen (so macht es das Blatt)
    antwort = anna.post(
        "/eintrag",
        data={"d": "2026-11-11", "mahlzeit": "fruehstueck", "neu_name": "Haferflocken <b>", "neu_kcal": "370",
              "neu_eiweiss": "13,5", "menge_g": "50"},
        headers={"X-Blatt": "1"},
    )
    assert antwort.json() == {"weiter": "/tag?d=2026-11-11&m=Eingetragen"}
    seite = anna.get("/tag?d=2026-11-11&m=Eingetragen").text
    assert "<b>185</b> von 2.000 kcal" in seite and "<b>1.815</b><span>übrig</span>" in seite
    assert "Haferflocken &lt;b&gt;" in seite and "Haferflocken <b>" not in seite
    assert 'class="toast"' in seite
    assert "Heute" in seite

    # über die Suche wiederfinden und noch einmal eintragen, diesmal ohne JS
    treffer = anna.get("/suche?q=hafer").text
    assert 'data-kcal="370"' in treffer
    lm_id = treffer.split('data-id="')[1].split('"')[0]
    antwort = anna.post("/eintrag", data={"d": "2026-11-10", "mahlzeit": "abend", "lebensmittel_id": lm_id, "menge_g": "100"})
    assert antwort.headers["location"] == "/tag?d=2026-11-10&m=Eingetragen"
    assert "Gestern" in anna.get("/tag?d=2026-11-10").text
    verlauf = anna.get("/verlauf").text
    assert "<b>185</b> / 2.000" in verlauf and "<b>370</b>" in verlauf

    eintrag_id = seite.split('name="id" value="')[1].split('"')[0]
    assert "Gel%C3%B6scht" in anna.post("/eintrag/loeschen", data={"id": eintrag_id, "d": "2026-11-11"}).headers["location"]
    assert "<b>0</b> von 2.000 kcal" in anna.get("/tag").text


def test_fehler_im_blatt_legt_nichts_an(anna):
    daten = {"mahlzeit": "snack", "neu_name": "Apfel", "neu_kcal": "52", "menge_g": ""}
    antwort = anna.post("/eintrag", data=daten, headers={"X-Blatt": "1"})
    assert antwort.status_code == 400 and antwort.json() == {"fehler": "Menge fehlt."}
    assert "nichts gefunden" in anna.get("/suche?q=apfel").text  # Lebensmittel wurde wieder zurückgenommen
    assert anna.get("/suche?q=").text == ""  # noch nichts gegessen: keine Liste, kein „Nichts gefunden“
    assert anna.post("/eintrag", data={"mahlzeit": "snack", "menge_g": "5"}, headers={"X-Blatt": "1"}).status_code == 400


def test_zwei_personen_getrennt_und_einladen_nur_admin(anna):
    ben = _konto("Ben", "test-passwort-b")
    anna.post("/eintrag", data={"mahlzeit": "mittag", "neu_name": "Nudeln", "neu_kcal": "350", "menge_g": "200"})
    assert "Nudeln" in anna.get("/tag").text
    assert "Nudeln" not in ben.get("/tag").text
    assert "Nudeln" in ben.get("/suche?q=nudel").text  # Lebensmittel sind gemeinsam

    assert "Einladungs-Link erstellen" in anna.get("/mehr").text
    assert "Einladungs-Link erstellen" not in ben.get("/mehr").text
    assert ben.post("/einladung/neu").status_code == 403
    seite = anna.post("/einladung/neu").text
    link = seite.split('readonly value="')[1].split('"')[0]
    assert link.startswith("http://127.0.0.1:8800/einladung/")
    assert "Konto anlegen" in TestClient(app).get(link.replace("http://127.0.0.1:8800", "")).text


def test_abmelden(anna):
    assert anna.post("/abmelden").headers["location"] == "/anmelden"
    assert anna.get("/tag").status_code == 303


def test_seiten_laufen_nacheinander_ausser_online_abfragen():
    """Seiten werden eine nach der anderen gebaut (gleichzeitig bremsen sie sich am Handy aus). Was im Internet
    nachfragt, darf daneben laufen, sonst hielte eine langsame Antwort von außen alle auf."""
    import threading
    import time

    from kalorien.web import geruest

    def messen(nacheinander: bool) -> int:
        jetzt, hoechstens, schutz = 0, 0, threading.Lock()

        def fn(request, conn, nutzer, form):
            nonlocal jetzt, hoechstens
            with schutz:
                jetzt += 1
                hoechstens = max(hoechstens, jetzt)
            time.sleep(0.05)
            with schutz:
                jetzt -= 1

        class Anfrage:
            cookies: dict = {}

        aufruf = (lambda *a: geruest.der_reihe_nach(geruest._ausfuehren, *a)) if nacheinander else geruest._ausfuehren
        threads = [threading.Thread(target=aufruf, args=(fn, True, Anfrage(), {})) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return hoechstens

    assert messen(nacheinander=True) == 1
    assert messen(nacheinander=False) > 1


def test_menue_behaelt_den_gewaehlten_tag(anna):
    """Auf einem früheren Tag führen alle Menüpunkte unten dorthin zurück, statt auf heute zu springen."""
    for pfad in ("/tag", "/training", "/verlauf", "/freunde", "/mehr"):
        seite = anna.get(f"{pfad}?d=2026-11-08").text
        for ziel in ("/tag", "/training", "/verlauf", "/freunde", "/mehr"):
            assert f'href="{ziel}?d=2026-11-08"' in seite, (pfad, ziel)
    # heute, ohne Datum oder Unsinn: Menüpunkte ohne Datum
    for pfad in ("/tag?d=2026-11-11", "/training", "/verlauf?d=quatsch"):
        leiste = anna.get(pfad).text.split('class="leiste"', 1)[1]
        assert 'href="/tag"' in leiste and 'href="/training"' in leiste and "?d=" not in leiste, pfad
