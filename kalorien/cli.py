"""Befehl `kt`: Server starten, Einladung oder Passwort-Link erzeugen, Backup machen, Lebensmittel einlesen,
typische Portionen setzen, Übungen von wger.de holen."""
from __future__ import annotations

import argparse

from kalorien.kern import config


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="kt", description="Kalorientracker")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    server = befehle.add_parser("server", help="Web-Server starten")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=None)
    einladung = befehle.add_parser("einladung", help="Einladungs-Link erzeugen (das erste Konto wird Admin)")
    einladung.add_argument("--tage", type=int, default=7)
    zurueck = befehle.add_parser("zuruecksetzen", help="Link zum Passwort-Zurücksetzen für ein Konto (gilt 48 h)")
    zurueck.add_argument("name")
    backup = befehle.add_parser("backup", help="Datenbank sichern")
    backup.add_argument("--zusatz", default="", help="z. B. vor-schema-2 (solche Backups werden nie gelöscht)")
    bls = befehle.add_parser("bls-import", help="Lebensmittel aus dem BLS 4.0 einlesen (nur was noch fehlt)")
    bls.add_argument("datei", help="BLS_4_0_Daten_2025_DE.xlsx aus dem ZIP von blsdb.de/download")
    befehle.add_parser("portionen", help="Lebensmitteln ohne Portion die typische geben (z. B. Döner ≈ 400 g)")
    imp = befehle.add_parser("uebungen-import", help="Cardio-Grundbestand anlegen und Übungen von wger.de holen "
                             "(nur was noch fehlt)")
    imp.add_argument("--nur-cardio", action="store_true", help="nur den Cardio-Grundbestand, ohne Internet")
    args = parser.parse_args(argv)

    if args.befehl == "server":
        import uvicorn

        uvicorn.run("kalorien.web.app:app", host=args.host, port=args.port or config.port())
    elif args.befehl == "einladung":
        from kalorien.fach import konten
        from kalorien.kern import db

        with db.offen() as conn:
            code = konten.einladung_anlegen(conn, tage=args.tage)
        print(f"{config.public_url()}/einladung/{code}")
    elif args.befehl == "zuruecksetzen":
        from kalorien.fach import konten
        from kalorien.kern import db

        with db.offen() as conn:
            person = conn.execute("SELECT id FROM nutzer WHERE name = ?", (args.name.strip(),)).fetchone()
            if person is None:
                raise SystemExit(f"Kein Konto mit dem Namen {args.name!r}.")
            code = konten.ruecksetzen_anlegen(conn, person["id"])
        print(f"{config.public_url()}/zuruecksetzen/{code}")
    elif args.befehl == "bls-import":
        from kalorien.fach import bls as bls_quelle
        from kalorien.kern import db

        with db.offen() as conn:
            neu, schon = bls_quelle.importieren(conn, args.datei)
        print(f"{neu} Lebensmittel neu angelegt, {schon} waren schon da.")
    elif args.befehl == "portionen":
        from kalorien.fach import standardportionen
        from kalorien.kern import db

        with db.offen() as conn:
            print(f"{standardportionen.einsetzen(conn)} Lebensmittel haben jetzt eine typische Portion.")
    elif args.befehl == "uebungen-import":
        from kalorien.fach import training, wger
        from kalorien.kern import db

        with db.offen() as conn:
            print(f"{training.cardio_grundbestand(conn)} Cardio-Übungen neu angelegt.")
        if args.nur_cardio:
            return
        eintraege = wger.holen()  # erst alles holen, dann schreiben: die Datenbank ist beim Abruf nicht gesperrt
        with db.offen() as conn:
            neu, schon, doppelt = wger.importieren(conn, eintraege)
        print(f"{neu} Übungen neu angelegt, {schon} waren schon da, {doppelt} doppelte übersprungen.")
    elif args.befehl == "backup":
        from kalorien.kern import backup as sicherung

        print(sicherung.sichern(args.zusatz))


if __name__ == "__main__":
    main()
