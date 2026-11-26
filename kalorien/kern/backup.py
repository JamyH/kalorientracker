"""Backups über die SQLite-Backup-API (geht im laufenden Betrieb).

Behalten wird: alles der letzten 7 Tage, der erste Stand jedes Monats 12 Monate lang, immer der neueste.
Dateien mit Zusatz (`kalorien-…-vor-xyz.sqlite`) löscht die Rotation nie.

Fotos der Mahlzeiten liegen als Dateien neben der Datenbank. Sie werden bei jedem Backup in den Unterordner
`fotos` kopiert, aber nur die neuen (jedes Foto hat einen eigenen Namen und ändert sich nie). Dort wird nichts
gelöscht, auch nicht, wenn jemand ein Foto in der App löscht.
"""
from __future__ import annotations

import re
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from kalorien.kern import config, zeit

TAGE_BEHALTEN = 7
MONATE_BEHALTEN = 12
_NAME = re.compile(r"^kalorien-(\d{8})-(\d{6})\.sqlite$")


def sichern(zusatz: str = "") -> Path:
    ordner = config.backup_dir()
    ordner.mkdir(parents=True, exist_ok=True)
    zusatz = re.sub(r"[^A-Za-z0-9_-]", "", zusatz)
    name = f"kalorien-{zeit.jetzt():%Y%m%d-%H%M%S}" + (f"-{zusatz}" if zusatz else "") + ".sqlite"
    ziel = ordner / name
    quelle = sqlite3.connect(config.db_pfad())
    kopie = sqlite3.connect(ziel)
    try:
        quelle.backup(kopie)
    finally:
        kopie.close()
        quelle.close()
    aufraeumen()
    fotos_sichern()
    return ziel


def fotos_sichern() -> int:
    """Kopiert neue Foto-Dateien nach `<backup>/fotos`. Gibt die Anzahl der neu kopierten zurück."""
    quelle, ziel = config.foto_dir(), config.backup_dir() / "fotos"
    if not quelle.is_dir():
        return 0
    neu = 0
    for datei in quelle.rglob("*.jpg"):
        kopie = ziel / datei.relative_to(quelle)
        if not kopie.exists():
            kopie.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(datei, kopie)
            neu += 1
    return neu


def aufraeumen() -> list[Path]:
    """Löscht alte Backups nach der Regel oben, gibt die gelöschten Dateien zurück."""
    ordner = config.backup_dir()
    dateien = []
    for datei in ordner.glob("kalorien-*.sqlite"):
        treffer = _NAME.match(datei.name)
        if treffer:
            dateien.append((datetime.strptime(treffer[1] + treffer[2], "%Y%m%d%H%M%S"), datei))
    dateien.sort()
    if not dateien:
        return []
    jetzt = zeit.jetzt().replace(tzinfo=None)
    behalten = {dateien[-1][1]}
    erster_im_monat: dict[str, Path] = {}
    for wann, datei in dateien:
        if jetzt - wann <= timedelta(days=TAGE_BEHALTEN):
            behalten.add(datei)
        erster_im_monat.setdefault(f"{wann:%Y%m}", datei)
    for monat, datei in erster_im_monat.items():
        alter = (jetzt.year - int(monat[:4])) * 12 + jetzt.month - int(monat[4:])
        if alter <= MONATE_BEHALTEN:
            behalten.add(datei)
    weg = [datei for _, datei in dateien if datei not in behalten]
    for datei in weg:
        datei.unlink()
    return weg
