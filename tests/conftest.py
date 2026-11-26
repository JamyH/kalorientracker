"""Jeder Test bekommt eine frische Datenbank und eine feste Uhr (Mi 11.11.2026, 07:00 deutscher Zeit, läuft weiter).

Deshalb in Tests und Code nie `date.today()` oder SQL-`date('now')`, sondern `zeit.heute()`.
"""
import subprocess
from pathlib import Path

import pytest
from freezegun import freeze_time

from kalorien.fach import konten, openfoodfacts, wger
from kalorien.kern import db


def _kein_netz(*args, **kwargs):
    raise AssertionError("Test wollte ins Internet (openfoodfacts.holen/suchen, wger.holen)")


@pytest.fixture(autouse=True)
def umgebung(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.sqlite"))
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    for name in ("KT_PUBLIC_URL", "KT_PORT", "FOTO_DIR"):  # nichts aus der .env der Arbeitskopie
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(openfoodfacts, "holen", _kein_netz)  # Tests gehen nie ins Internet
    monkeypatch.setattr(openfoodfacts, "suchen", _kein_netz)
    monkeypatch.setattr(wger, "holen", _kein_netz)
    with freeze_time("2026-11-11 06:00:00", tick=True):
        yield


@pytest.fixture
def conn():
    with db.offen() as verbindung:
        yield verbindung


@pytest.fixture
def nutzer(conn):
    """Zwei Konten: (anna, ben). Anna ist die Erste und damit Admin."""
    anna = konten.konto_anlegen(conn, konten.einladung_anlegen(conn), "Anna", "test-passwort-a")
    ben = konten.konto_anlegen(conn, konten.einladung_anlegen(conn), "Ben", "test-passwort-b")
    conn.commit()
    return anna, ben


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Nur in der Prüf-Kopie des Auto-Updates (Ordner „…-pruefung“): Fehlschläge als TESTFEHLER.txt neben
    STATUS.txt in die Ablage schreiben. Das update.log liegt nur auf Jamys PC; so sieht den Grund auch, wer über
    Nextcloud mitarbeitet. Grün löscht die Datei wieder. Geht dabei etwas schief, bleibt der Testlauf unberührt."""
    try:
        if not Path.cwd().name.endswith("-pruefung"):
            return
        ablage = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True,
                                timeout=10).stdout.strip()
        if not ablage or not Path(ablage).exists():
            return
        datei = Path(ablage).parent / "TESTFEHLER.txt"
        if exitstatus == 0:
            datei.unlink(missing_ok=True)
            return
        teile = []
        for art in ("failed", "error"):
            for bericht in terminalreporter.stats.get(art, []):
                text = str(getattr(bericht, "longrepr", "") or "").splitlines()
                teile.append(f"== {art}: {bericht.nodeid}\n" + "\n".join(text[-40:]))
        datei.write_text(("\n\n".join(teile) or f"pytest Exit {exitstatus}, keine Einzelheiten") + "\n",
                         encoding="utf-8")
    except Exception:  # noqa: BLE001 (darf den Testlauf nie stören)
        pass
