"""Datum und Uhrzeit. „Heute“ immer von hier holen (deutsche Zeit), nie `date.today()` verstreut im Code
und nie `date('now')` in SQL: nur so greift die feste Uhr der Tests."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Berlin")
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def jetzt() -> datetime:
    return datetime.now(ZONE)


def heute() -> date:
    return jetzt().date()


def stempel(plus: timedelta | None = None) -> str:
    """Zeitstempel für die Datenbank: UTC als Text, lässt sich als Text vergleichen."""
    zeitpunkt = datetime.now(timezone.utc) + (plus or timedelta())
    return zeitpunkt.strftime("%Y-%m-%dT%H:%M:%S")


def datum_lesen(text: str | None, ersatz: date) -> date:
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return ersatz


def datum_text(d: date, bezug: date | None = None) -> str:
    """„Heute“, „Gestern“, „Morgen“ oder „Mi 11.11.“"""
    if bezug is not None:
        namen = {0: "Heute", -1: "Gestern", 1: "Morgen"}
        if (d - bezug).days in namen:
            return namen[(d - bezug).days]
    return f"{WOCHENTAGE[d.weekday()]} {d.day}.{d.month}."
