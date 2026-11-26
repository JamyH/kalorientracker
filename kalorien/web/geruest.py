"""Gerüst für alle Routen: Anmeldung per Cookie prüfen, im Thread ausführen, Formulare annehmen,
Antworten bauen (Seite, Weiterleitung mit Toast, Cookie) und Sicherheits-Kopfzeilen."""
from __future__ import annotations

import hashlib
import subprocess
import threading
from urllib.parse import quote, urlparse

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders, UploadFile
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from kalorien.fach import konten
from kalorien.kern import config, db, zeit
from kalorien.web import seiten

COOKIE = "kt_sitzung"
DATEI_MAX = 5_000_000  # mehr wird von einer hochgeladenen Datei nicht gelesen (Fotos prüft `fach/fotos.py` genauer)
KOPFZEILEN = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
}


def _version() -> str:
    """Hash über den ganzen Code: ändert er sich (Deploy + Neustart), lädt die Seite von selbst neu."""
    h = hashlib.sha256()
    for datei in sorted(config.PAKET_DIR.rglob("*")):
        if datei.suffix in (".py", ".css", ".js", ".sql", ".svg", ".png"):
            h.update(datei.read_bytes())
    return h.hexdigest()[:12]


VERSION = _version()


def _stand() -> str:
    """Welcher Code läuft: Commit, Datum, Titel (aus Git im Programmordner). Ohne Git nur der Code-Hash."""
    try:
        aus = subprocess.run(["git", "-C", str(config.PAKET_DIR.parent), "log", "-1", "--format=%h|%cd|%s",
                              "--date=format:%d.%m.%Y %H:%M"], capture_output=True, text=True, timeout=5)
        commit, datum, titel = aus.stdout.strip().split("|", 2)
        return f"{commit} vom {datum} – {titel}"
    except (OSError, ValueError, subprocess.SubprocessError):
        return f"Code {VERSION}"


STAND = _stand()

# Seiten werden eine nach der anderen gebaut, nicht gleichzeitig: Python rechnet ohnehin nur in einem Thread zur
# Zeit, und viele kleine Datenbank-Schritte in mehreren Threads bremsen sich gegenseitig aus. Am Handy (Lasttest
# 23.11.2026) brauchten 16 gleichzeitige Aufrufe so bis zu 21 s statt gut 1 s. Ausnahme: was im Internet nachfragt
# (`nacheinander=False`), damit eine langsame Antwort von außen nicht alle anderen aufhält.
_REIHE = threading.Lock()


def der_reihe_nach(fn, *args):
    """Führt `fn(*args)` aus, wenn keine andere Seite gerade gebaut wird (im Thread aufrufen, nie im Event-Loop)."""
    with _REIHE:
        return fn(*args)


def seite(fn, offen: bool = False, nacheinander: bool = True):
    """Macht aus `fn(request, conn, nutzer, form)` eine Route. Ohne `offen` nur für Angemeldete.
    Im Formular sind Texte `str`, hochgeladene Dateien `bytes`. `nacheinander=False` nur für Seiten, die im
    Internet nachfragen (siehe `_REIHE`)."""

    async def endpunkt(request: Request) -> Response:
        form: dict[str, str | bytes] = {}
        if request.method == "POST":
            if not _herkunft_passt(request):
                return PlainTextResponse("Anfrage von fremder Seite abgelehnt.", 403)
            async with request.form() as daten:
                for name, wert in daten.items():
                    form[name] = await wert.read(DATEI_MAX + 1) if isinstance(wert, UploadFile) else str(wert)
        if nacheinander:
            return await run_in_threadpool(der_reihe_nach, _ausfuehren, fn, offen, request, form)
        return await run_in_threadpool(_ausfuehren, fn, offen, request, form)

    return endpunkt


def _ausfuehren(fn, offen: bool, request: Request, form: dict[str, str]) -> Response:
    with db.offen() as conn:
        nutzer = konten.sitzung(conn, request.cookies.get(COOKIE))
        if nutzer is None and not offen:
            return RedirectResponse("/anmelden", 303)
        return fn(request, conn, nutzer, form)


def _herkunft_passt(request: Request) -> bool:
    """Formulare nur von der eigenen Seite (Schutz gegen untergeschobene Anfragen)."""
    herkunft = request.headers.get("origin")
    return not herkunft or urlparse(herkunft).netloc == request.headers.get("host")


def html_seite(request: Request, titel: str, inhalt: str, nutzer=None, aktiv: str = "", status: int = 200) -> HTMLResponse:
    q = request.query_params
    # Angemeldet: der Browser lädt die Menüpunkte und Nachbartage schon vorab (Regeln in `/vorladen.json`).
    # Als Kopfzeile, weil die Seite kein Inline-Skript erlaubt. Browser ohne Unterstützung übergehen sie.
    kopf = {"Speculation-Rules": f'"/vorladen.json?v={VERSION}"'} if nutzer is not None else None
    return HTMLResponse(
        seiten.rahmen(titel, inhalt, VERSION, nutzer, aktiv, meldung=q.get("m", ""), fehler=q.get("f", ""),
                      tag=gewaehlter_tag(request)),
        status_code=status, headers=kopf,
    )


def gewaehlter_tag(request: Request) -> str:
    """Der Tag aus `?d=` (ISO), wenn gültig und nicht heute, sonst "" (dann zeigen die Menüpunkte auf heute)."""
    d = zeit.datum_lesen(request.query_params.get("d"), None)
    return d.isoformat() if d is not None and d != zeit.heute() else ""


def weiter(pfad: str, meldung: str = "", fehler: str = "") -> RedirectResponse:
    """Nach dem Speichern zurück zur Seite, die Meldung erscheint dort oben als Toast."""
    if meldung or fehler:
        trenner = "&" if "?" in pfad else "?"
        pfad += f"{trenner}{'f' if fehler else 'm'}={quote(fehler or meldung)}"
    return RedirectResponse(pfad, 303)


def cookie_setzen(antwort: Response, token: str) -> Response:
    antwort.set_cookie(
        COOKIE, token, max_age=konten.SITZUNG_TAGE * 86400, httponly=True, samesite="lax",
        secure=config.cookie_sicher(), path="/",
    )
    return antwort


class Kopfzeilen:
    """Sicherheits-Kopfzeilen an jede Antwort."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def senden(nachricht):
            if nachricht["type"] == "http.response.start":
                kopf = MutableHeaders(scope=nachricht)
                for name, wert in KOPFZEILEN.items():
                    kopf.setdefault(name, wert)
            await send(nachricht)

        await self.app(scope, receive, senden)


