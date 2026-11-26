# Kalorientracker

[English](README.md) · **Deutsch**

Kleine, selbst gehostete Kalorien- und Trainings-App fürs Handy, gebaut für eine Handvoll Leute (Freunde und Familie).
Python + SQLite + Starlette. Kein JS-Framework, kein Build-Schritt, nichts wird von fremden Servern geladen.

<p align="center">
  <img src="docs/bilder/tag.png" width="250" alt="Tag: Kalorien-Ring, Nährwerte und Mahlzeiten">
  <img src="docs/bilder/eintragen.png" width="250" alt="Eintragen in Portionen oder Gramm">
  <img src="docs/bilder/training.png" width="250" alt="Training des Tages mit Supersatz und Fortschritt">
</p>
<p align="center">
  <img src="docs/bilder/uebung.png" width="250" alt="Übung: Sätze, letztes Mal, Bestleistung">
  <img src="docs/bilder/verlauf.png" width="250" alt="Verlauf der letzten 14 Tage">
  <img src="docs/bilder/freunde.png" width="250" alt="Freunde: wer heute getrackt hat, Streaks">
</p>

<details>
<summary>Dunkel</summary>
<p align="center">
  <img src="docs/bilder/tag-dark.png" width="250" alt="Tag im dunklen Modus">
  <img src="docs/bilder/training-dark.png" width="250" alt="Training im dunklen Modus">
  <img src="docs/bilder/uebung-dark.png" width="250" alt="Übung im dunklen Modus">
</p>
</details>

*Die Bilder zeigen erfundene Demo-Daten.*

## Was die App kann

**Tagebuch**
- Tagesziel als Ring, Eiweiß / Kohlenhydrate / Fett, vier Mahlzeiten am Tag
- Menge in Gramm oder Portionen („1 Scheibe“, „½ Schale“), typische Portionen werden vorgeschlagen (Döner ≈ 400 g)
- Einträge ändern oder verschieben, Verlauf mit Säulen und Schnitt (netto), Körpergewicht
- Fotos je Mahlzeit (privat, Exif-Daten werden entfernt)

**Gemeinsame Lebensmittel**
- Grundbestand aus dem **Bundeslebensmittelschlüssel (BLS) 4.0** (rund 7.000 Lebensmittel)
- **Barcode-Scanner** (`BarcodeDetector` im Browser, ZXing fürs iPhone) und Suche über **Open Food Facts**
- Was einer anlegt, scannt oder auswählt, haben alle; Doppelte werden erkannt

**Training**
- Übungen von **wger.de** (rund 900) plus Cardio, Sätze mit Gewicht × Wdh., RIR, Aufwärm-/Drop-/Versagen-Sätze
- Geplante Sätze, Supersätze, Tauschen, Vorlagen, „wie letztes Mal“, Pausen-Uhr mit Vibration und Ton
- Vergleich mit dem letzten Mal, Bestleistungen, 1RM, Diagramm, Volumen je Muskel und Woche, Scheiben-Rechner,
  Vorschlag fürs nächste Mal, CSV-Export
- Grobe kcal-Schätzung fürs Training, kommt zum Tagesziel dazu

**Freunde**
- Sehen, wer heute getrackt und trainiert hat, was es gab und wie lange die Streak läuft (nur ansehen)

**Claude-Konnektor (MCP)**
- Jeder kann sich unter „Mehr“ einen eigenen Link erzeugen und in Claude als Konnektor eintragen. Claude kann dann
  das eigene Tagebuch lesen, Fotos ansehen, Kalorien schätzen und Essen oder Sätze eintragen. Nur für dieses Konto.

**Fühlt sich an wie eine App**
- Zum Home-Bildschirm hinzufügen, hell und dunkel, Wischen zwischen Tagen, Seiten werden vorgeladen

## Sicherheit und Datenschutz

- Konten nur per Einladung (das allererste Konto wird Admin)
- Passwörter als scrypt-Hash; nach 5 Fehlversuchen 15 Minuten gesperrt; Sitzungen 30 Tage, Passwort ändern meldet
  andere Geräte ab; Links zum Zurücksetzen gelten 48 Stunden und nur einmal
- Strenge Content-Security-Policy (kein Inline-Skript, kein Inline-Stil), Herkunftsprüfung bei Formularen, alle
  Eingaben werden escaped
- Jeder ändert nur seine eigenen Daten; Tests prüfen jeweils „der andere sieht/ändert es nicht“
- Der Browser fragt nie fremde Server an. Nur der Server spricht mit Open Food Facts / wger und schickt dabei nur
  Barcode oder Suchtext, nie etwas über den Nutzer
- Backups mit `kt backup` (hält 7 Tage + je Monat eins für 12 Monate, Fotos inklusive); täglich per cron oder
  Windows-Aufgabenplanung laufen lassen

Ein Hobby-Projekt für eine kleine Gruppe, die sich kennt. Wer es ins Internet stellt: nur über HTTPS (Reverse-Proxy
oder Tunnel) und aktuell halten.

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

`KT_PUBLIC_URL` ist die Adresse, unter der die App erreichbar ist. Beginnt sie mit `https://`, wird das
Sitzungs-Cookie nur noch über https geschickt. Der Server selbst hört nur auf `127.0.0.1`.

```
uv run kt server
```

Erstes Konto anlegen: `uv run kt einladung` gibt einen Link aus. Wer ihn einlöst, wird Admin (nur beim allerersten
Konto). Weitere Einladungen verschickt der Admin in der App unter „Mehr“.

## Befehle

| Befehl | Wofür |
|---|---|
| `kt server` | Web-Server starten |
| `kt einladung` | Einladungs-Link ausgeben |
| `kt bls-import <BLS-xlsx>` | Lebensmittel aus dem [BLS 4.0](https://blsdb.de) einlesen (Datei selbst herunterladen) |
| `kt portionen` | typische Portionen für den Bestand ergänzen |
| `kt uebungen-import` | Übungen von wger.de holen (`--nur-cardio` ohne Internet) |
| `kt zuruecksetzen <Name>` | Link zum Zurücksetzen eines Passworts (48 h, einmal gültig) |
| `kt backup` | Datenbank sichern (`--zusatz <name>` wird nie automatisch gelöscht) |

Aufruf jeweils mit `uv run kt …`.

## Tests

```
uv run pytest -q
uvx ruff check kalorien --select F
```

Die Tests gehen nie ins Internet und laufen mit fester Uhr.

## Aufbau

Schichten: `web` → `fach` (Fachlogik) → `kern` (Datenbank, Einstellungen, Zeit). Einzelheiten:
[`docs/aufbau.md`](docs/aufbau.md).

## Datenquellen und Lizenzen

- Code: [GNU AGPL-3.0](LICENSE)
- Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut: CC BY 4.0 (nicht im Repo, wird importiert)
- Open Food Facts: ODbL
- wger.de: Übungen je nach Eintrag CC BY-SA 3.0/4.0 oder CC0 (die Lizenz steht an der Übung)
- `kalorien/web/fremd/zxing.min.js`: @zxing/library, Apache-2.0 (`zxing-LICENSE.txt`)

Die Nennungen stehen auch in der App unter „Mehr“.
