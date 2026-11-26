"""Routen rund ums Konto: Anmelden, Einladung, Seite „Mehr“ (Ziel, Einladen, Passwort ändern/zurücksetzen)."""
from __future__ import annotations

from starlette.responses import PlainTextResponse, RedirectResponse

from kalorien.fach import claude_zugang, konten, tagebuch
from kalorien.kern import config, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web import seiten
from kalorien.web.geruest import COOKIE, STAND, cookie_setzen, html_seite, weiter


def start(request, conn, nutzer, form):
    return RedirectResponse("/tag" if nutzer else "/anmelden", 303)


def anmelden(request, conn, nutzer, form):
    if request.method == "GET":
        if nutzer:
            return RedirectResponse("/tag", 303)
        return html_seite(request, "Anmelden", seiten.anmelden())
    try:
        token = konten.anmelden(conn, form.get("name", ""), form.get("passwort", ""))
    except Fehler as f:
        return html_seite(request, "Anmelden", seiten.anmelden(str(f), form.get("name", "")), status=400)
    return cookie_setzen(RedirectResponse("/tag", 303), token)


def abmelden(request, conn, nutzer, form):
    konten.abmelden(conn, request.cookies.get(COOKIE))
    antwort = RedirectResponse("/anmelden", 303)
    antwort.delete_cookie(COOKIE, path="/")
    return antwort


def einladung(request, conn, nutzer, form):
    code = request.path_params["code"]
    if request.method == "GET":
        return html_seite(request, "Einladung", seiten.einladung(code, konten.einladung_gueltig(conn, code)))
    try:
        nutzer_id = konten.konto_anlegen(conn, code, form.get("name", ""), form.get("passwort", ""))
    except Fehler as f:
        gueltig = konten.einladung_gueltig(conn, code)
        return html_seite(request, "Einladung", seiten.einladung(code, gueltig, str(f), form.get("name", "")), status=400)
    token = konten.sitzung_anlegen(conn, nutzer_id)
    return cookie_setzen(weiter("/mehr", "Willkommen! Leg als Erstes dein Tagesziel fest."), token)


def _mehr(request, conn, nutzer, claude_link: str = "", **links):
    ziel = tagebuch.ziel_am(conn, nutzer["id"], zeit.heute())
    personen = konten.alle(conn) if nutzer["ist_admin"] else []
    claude = {"stand": claude_zugang.stand(conn, nutzer["id"]), "link": claude_link}
    return html_seite(request, "Mehr", seiten.mehr(nutzer, ziel, personen, claude=claude, stand=STAND, **links), nutzer, "mehr")


def mehr(request, conn, nutzer, form):
    return _mehr(request, conn, nutzer)


def einladung_neu(request, conn, nutzer, form):
    if not nutzer["ist_admin"]:
        return PlainTextResponse("Nur für den Admin.", 403)
    code = konten.einladung_anlegen(conn, nutzer["id"])
    return _mehr(request, conn, nutzer, einladungs_link=f"{config.public_url()}/einladung/{code}")


def claude_neu(request, conn, nutzer, form):
    """Konnektor-Link für Claude erzeugen (ersetzt einen alten). Wird nur jetzt einmal gezeigt."""
    token = claude_zugang.anlegen(conn, nutzer["id"])
    return _mehr(request, conn, nutzer, claude_link=f"{config.public_url()}/mcp/{token}")


def claude_aus(request, conn, nutzer, form):
    weg = claude_zugang.abschalten(conn, nutzer["id"])
    return weiter("/mehr", "Claude abgeschaltet" if weg else "War schon aus")


def ziel(request, conn, nutzer, form):
    try:
        tagebuch.ziel_setzen(
            conn, nutzer["id"], form.get("kcal"), form.get("eiweiss"), form.get("kohlenhydrate"), form.get("fett")
        )
    except Fehler as f:
        return weiter("/mehr", fehler=str(f))
    return weiter("/tag", "Ziel gespeichert")


# ---------- Passwort ----------

def passwort(request, conn, nutzer, form):
    """Eigenes Passwort ändern. Andere Geräte werden abgemeldet, dieses bleibt angemeldet."""
    try:
        token = konten.passwort_aendern(conn, nutzer["id"], form.get("alt", ""), form.get("neu", ""))
    except Fehler as f:
        return weiter("/mehr", fehler=str(f))
    return cookie_setzen(weiter("/mehr", "Passwort geändert"), token)


def ruecksetzen_neu(request, conn, nutzer, form):
    """Admin: Link zum Zurücksetzen für ein Konto erzeugen."""
    if not nutzer["ist_admin"]:
        return PlainTextResponse("Nur für den Admin.", 403)
    try:
        person_id = int(form.get("nutzer_id", ""))
        code = konten.ruecksetzen_anlegen(conn, person_id, nutzer["id"])
    except (ValueError, Fehler):
        return weiter("/mehr", fehler="Bitte ein Konto wählen.")
    name = next(p["name"] for p in konten.alle(conn) if p["id"] == person_id)
    return _mehr(request, conn, nutzer, ruecksetz=(name, f"{config.public_url()}/zuruecksetzen/{code}"))


def zuruecksetzen(request, conn, nutzer, form):
    """Seite hinter dem Link: neues Passwort festlegen, danach gleich angemeldet."""
    code = request.path_params["code"]
    person = konten.ruecksetzen_fuer(conn, code)
    if request.method == "GET" or person is None:
        return html_seite(request, "Passwort", seiten.zuruecksetzen(code, person))
    try:
        token = konten.zuruecksetzen(conn, code, form.get("neu", ""))
    except Fehler as f:
        return html_seite(request, "Passwort", seiten.zuruecksetzen(code, person, str(f)), status=400)
    return cookie_setzen(weiter("/tag", "Neues Passwort gespeichert"), token)
