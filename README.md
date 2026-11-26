# Kalorientracker

Kleine, selbst gehostete Kalorien- und Trainings-App fürs Handy, gebaut für eine Handvoll Leute
(Freunde und Familie). Python + SQLite + Starlette, kein JS-Framework, kein Build-Schritt.

- **Tagebuch:** Mahlzeiten eintragen (Gramm oder Portionen), Tagesziel als Ring, Verlauf, Körpergewicht
- **Lebensmittel für alle gemeinsam:** Grundbestand aus dem BLS 4.0, Barcode-Scanner und Suche über Open Food Facts,
  doppelte Einträge werden erkannt
- **Training:** Übungen (Grundbestand von wger.de), Sätze, Supersätze, Vorlagen, Pausen-Uhr, Bestleistungen,
  Fortschritt, grobe kcal-Schätzung
- **Freunde:** sehen, wer heute getrackt bzw. trainiert hat, samt Streak (nur ansehen)
- **Fotos je Mahlzeit** (privat) und ein **MCP-Konnektor** für Claude, um Kalorien aus Fotos schätzen zu lassen
- Konten nur per Einladung, Passwörter als scrypt-Hash, strenge Content-Security-Policy, nichts von fremden Servern

Die Oberfläche ist auf Deutsch.

## Loslegen

Voraussetzung: Python 3.12+ und [uv](https://docs.astral.sh/uv/).

```
uv sync
```

Eine `.env` im Projektordner anlegen (kommt nicht ins Git):

```
DB_PATH=data/kalorien.sqlite
BACKUP_DIR=data/backups
KT_PORT=8801
KT_PUBLIC_URL=http://127.0.0.1:8801
```

`KT_PUBLIC_URL` ist die Adresse, unter der die App von außen erreichbar ist. Beginnt sie mit `https://`, wird das
Sitzungs-Cookie nur noch über https geschickt. Der Server selbst hört nur auf `127.0.0.1`; für den Zugriff von außen
gehört ein Reverse-Proxy oder Tunnel mit https davor.

```
uv run kt server
```

Erstes Konto anlegen: `uv run kt einladung` gibt einen Link aus. Wer ihn einlöst, wird Admin (nur beim allerersten
Konto). Weitere Einladungen verschickt der Admin in der App unter „Mehr“.

## Weitere Befehle

| Befehl | Wofür |
|---|---|
| `kt bls-import <BLS-xlsx>` | Grundbestand an Lebensmitteln aus dem [BLS 4.0](https://blsdb.de) einlesen (Datei selbst herunterladen) |
| `kt portionen` | typische Portionen für den Bestand ergänzen |
| `kt uebungen-import` | Übungen von wger.de holen (`--nur-cardio` ohne Internet) |
| `kt zuruecksetzen <Name>` | Link zum Zurücksetzen eines Passworts (48 h, einmal gültig) |
| `kt backup` | Sicherung der Datenbank (`--zusatz <name>` wird nie automatisch gelöscht) |

## Tests

```
uv run pytest -q
uvx ruff check kalorien --select F
```

Die Tests gehen nie ins Internet und laufen mit fester Uhr.

## Aufbau

Siehe [`docs/aufbau.md`](docs/aufbau.md). Schichten: `web` → `fach` → `kern`.

## Datenquellen und Lizenzen

- Code: [GNU AGPL-3.0](LICENSE)
- Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut: CC BY 4.0 (nicht im Repo, wird importiert)
- Open Food Facts: ODbL
- wger.de: Übungen je nach Eintrag CC BY-SA 3.0/4.0 oder CC0 (die Lizenz steht an der Übung)
- `kalorien/web/fremd/zxing.min.js`: @zxing/library, Apache-2.0 (`zxing-LICENSE.txt`)

Die Nennungen stehen auch in der App unter „Mehr“.
