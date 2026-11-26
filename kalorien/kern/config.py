"""Einstellungen aus der Umgebung bzw. der Datei `.env` im Projektordner.

Pfade werden bei jedem Aufruf frisch gelesen, damit Tests sie umstellen können.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJEKT_DIR = Path(__file__).resolve().parents[2]
PAKET_DIR = Path(__file__).resolve().parents[1]
WEB_DIR = PAKET_DIR / "web"


def _env_laden() -> None:
    datei = PROJEKT_DIR / ".env"
    if not datei.exists():
        return
    for zeile in datei.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        name, wert = zeile.split("=", 1)
        os.environ.setdefault(name.strip(), wert.strip().strip('"').strip("'"))


_env_laden()


def db_pfad() -> Path:
    return Path(os.environ.get("DB_PATH") or PROJEKT_DIR / "data" / "kalorien.sqlite")


def foto_dir() -> Path:
    """Fotos der Mahlzeiten: ein Ordner neben der Datenbank, der zu ihr gehört (`kalorien.sqlite` → `kalorien-fotos`),
    damit eine Wegwerf-Datenbank zum Ausprobieren nie die echten Fotos anfasst."""
    db = db_pfad()
    return Path(os.environ.get("FOTO_DIR") or db.parent / f"{db.stem}-fotos")


def backup_dir() -> Path:
    return Path(os.environ.get("BACKUP_DIR") or PROJEKT_DIR / "data" / "backups")


def port() -> int:
    return int(os.environ.get("KT_PORT") or 8800)


def public_url() -> str:
    """Adresse, unter der die App von außen erreichbar ist (für Einladungs-Links)."""
    return (os.environ.get("KT_PUBLIC_URL") or f"http://127.0.0.1:{port()}").rstrip("/")


def cookie_sicher() -> bool:
    """Sitzungs-Cookie nur über https schicken, sobald die App über https läuft."""
    return public_url().startswith("https://")
