# Aufbau des Codes

Stand 15.11.2026. Python 3.12+, SQLite, Starlette + uvicorn. Ein Prozess (`kt server`) liefert alles.
Kein Build-Schritt, kein JS-Framework: Der Server baut fertiges HTML, `app.js` macht es nur bequemer.

## Ordner

| Ordner | Wofür |
|---|---|
| `kalorien/` | der ganze Code (Paket), Einstieg `cli.py` = Befehl `kt` |
| `tests/` | pytest, eine Datei je Schicht/Thema |
| `docs/` | `aufbau.md` (diese Datei) |
| `data/` | nur lokal, nicht im Git: Datenbank und Backups |

## Das Paket `kalorien/`

Abhängigkeiten laufen nur nach unten: `web` → `fach` → `kern`.

### `kern/` – Grundlagen
| Datei | Inhalt |
|---|---|
| `config.py` | `.env` lesen, Pfade (auch Foto-Ordner: neben der DB, `kalorien.sqlite` → `kalorien-fotos`), Port, Adresse von außen |
| `db.py` + `schema.sql` | Verbindung (WAL, Fremdschlüssel), `offen()` = speichern oder alles zurück, Migrationen über `PRAGMA user_version` (aktuell 8; nur ein Thread baut um) |
| `zeit.py` | „heute“ in deutscher Zeit, Zeitstempel (UTC-Text), Datum lesen/anzeigen |
| `pruefen.py` | `Fehler` (Text geht so an den Nutzer), Zahlen mit Komma, Suchform (ohne Umlaute und Satzzeichen, Bindestrich verbindet), `suchname` mit Extra-Wörtern vorn (`SUCHWOERTER`, „Hafer Flocken“ → „haferflocken“) |
| `xlsx.py` | Excel-Dateien zeilenweise lesen, nur Standardbibliothek (für den BLS-Import) |
| `backup.py` | Snapshot per SQLite-Backup-API, 7 Tage + erster Stand je Monat 12 Monate, Zusatz-Backups bleiben; neue Foto-Dateien nach `<backup>/fotos` (nur dazu, nie gelöscht) |

### `fach/` – Fachlogik (kennt kein HTML)
| Datei | Inhalt |
|---|---|
| `konten.py` | Einladungen, Passwort-Hash (scrypt), Anmelden mit Sperre (5 Fehlversuche → 15 min), Sitzungen (30 Tage), Passwort ändern (meldet andere Geräte ab), Rücksetz-Links (48 h, einmal, der neuere ersetzt den älteren) |
| `tagebuch.py` | Lebensmittel anlegen/suchen (auch per Barcode; Reihenfolge: selbst zuletzt gegessen, dann bei allen beliebt, dann wie gut der Name passt, dann kurz vor lang), eintragen (in Gramm oder Portionen), „als Portion merken“, `menge_text` („2 Scheiben · 100 g“), löschen, Tagesziel mit Verlauf, Tagessumme, Verlauf der letzten Tage |
| `freunde.py` | Nur lesen: Übersicht aller Konten (heute getrackt?, trainiert?, kcal, Ziel samt Training, Streak) und der heutige Tag eines anderen (mit Training). Streak = Tage am Stück mit Eintrag; ist heute noch leer, zählt sie ab gestern |
| `openfoodfacts.py` | Barcode prüfen, Produkt bei Open Food Facts holen (`holen`) oder nach Namen suchen (`suchen`, beide gehen ins Netz) und in unsere Felder umwandeln (`umwandeln`, ohne Netz) |
| `portion.py` | Name der Portion prüfen, Mehrzahl („Scheibe“ → „Scheiben“), Anzahl als Text („1½ Scheiben“), Name aus einer Angabe wie „1 Riegel (45 g)“ |
| `standardportionen.py` | Typische Portionen als Regeln auf den Namen (Döner ≈ 400 g, Scheibe Brot 50 g …); `vorschlag(name)` beim Anlegen, `einsetzen` = `kt portionen` für den Bestand |
| `doppelt.py` | Doppelte Lebensmittel erkennen (Name + Marke ohne Groß/klein, Umlaute, Satzzeichen, Wort-Reihenfolge, einfache Endungen); genutzt von `tagebuch.lebensmittel_neu` und beim Umbenennen |
| `fotos.py` | Fotos je Nutzer, Tag und Mahlzeit (bis zu 6, Schema 9): speichern, löschen, ansehen, nur eigene. Prüft JPEG und entfernt Exif/XMP und Kommentare (`ohne_zusatz`), höchstens 4 MB |
| `foto_link.py` | Upload-Adresse für `foto_hochladen` im Konnektor (Claude lädt aus seiner Code-Umgebung hoch): 30 min gültig, nur Hochladen, ein Konto/Tag/Mahlzeit; nichts in der DB, unterschrieben (HMAC) mit dem Hash des Konnektor-Links, gilt also nicht mehr, wenn der Konnektor neu/aus ist |
| `claude_zugang.py` | Konnektor-Link für Claude je Konto: anlegen (ersetzt den alten), abschalten, Stand, Konto zum Link (merkt „zuletzt“). Nur Hash gespeichert |
| `bls.py` | Grundbestand aus dem Bundeslebensmittelschlüssel einlesen (`kt bls-import <xlsx>`), legt nur Fehlendes an (BLS-Code in `quelle_code`) |
| `training.py` | Übungen (gemeinsam: anlegen, Doppelte, suchen wie Lebensmittel, Cardio-Grundbestand, `ist_langhantel`), Sätze je Nutzer (speichern auch mehrere auf einmal, mit Art/RIR/Seite oder Dauer/Strecke; ändern, löschen), Trainingstag in Reihenfolge, letztes Mal, `satz_text` „80 kg × 8“, „L 20 kg × 10“, „30 min · 5 km“ |
| `trainingsplan.py` | Übungen eines Tages (anhängen, geplante Sätze, verschieben, Supersatz, tauschen, entfernen, Gruppen, nächste im Supersatz), Training mit Start/Ende/Notiz (`uhr`), Notiz und Pause je Übung, Vorlagen, „wie letztes Mal“ |
| `fortschritt.py` | 1RM (Epley), Bestes bisher (`kennzahlen`, `bester_satz`, `rekord_text`), Verlauf fürs Diagramm, letzte Male, Volumen, Woche je Muskel, Vorschlag fürs Formular und fürs nächste Mal (doppelte Progression), Cardio-Vorschlag, Aufwärmsätze |
| `uebersicht.py` | Training auf einen Blick: Wochenleiste (Mo–So trainiert?), Serie in Wochen, die letzten Wochen (Trainings, Sätze, Volumen), neue Bestleistungen der letzten 4 Wochen, Vergleich mit dem letzten Mal je Satz (`je_satz`, `noch_offen`) und je Übung (`je_uebung`: „+2,5 kg“) |
| `verbrauch.py` | Körpergewicht mit Verlauf, kcal-Schätzung (Kraft 3,5 MET − Ruhe über die Dauer aus Start/Ende oder den Satz-Zeitpunkten, Cardio mit MET nach dem Namen) |
| `wger.py` | Grundbestand an Übungen von wger.de (`kt uebungen-import`): holen (Netz), umwandeln (deutsche Namen, Muskeln/Geräte übersetzt, ohne Cardio), importieren (nur Fehlendes, wger-Nummer in `quelle_code`) |

### `web/` – Seiten
| Datei | Inhalt |
|---|---|
| `app.py` | Starlette-App: Routentabelle, Tagebuch- und Freunde-Routen, feste Dateien, `/gesund`, `/version`, `/vorladen.json` (Regeln fürs Vorladen der Menüpunkte, Kopfzeile setzt `geruest.html_seite`) |
| `geruest.py` | `seite()` (Anmeldung prüfen, im Thread ausführen, und zwar eine Seite nach der anderen außer Online-Abfragen, Formular annehmen), `html_seite`, `weiter` (Weiterleitung mit Toast), Cookie, Sicherheits-Kopfzeilen, `VERSION` |
| `konto.py` | Routen fürs Konto: Anmelden, Einladung, „Mehr“ (Ziel, Einladen), Passwort ändern, Rücksetz-Link erzeugen und einlösen |
| `seiten.py` | HTML aller Seiten: Rahmen mit Menü unten (Symbole), Anmelden, Einladung, Tag (Ring + Mahlzeiten), Pop-up „Lebensmittel korrigieren“, Verlauf, Mehr |
| `freunde.py` | HTML der Seite „Freunde“: Liste (man selbst oben, Haken = heute getrackt, Hantel = heute trainiert, Flamme = Streak, grau solange heute offen) und Pop-up mit dem heutigen Tag eines anderen samt Training (ohne Löschen/Korrigieren) |
| `training.py` | Routen der Seite „Training“: Tag, Suche, Übung anlegen, Pop-up einer Übung, Satz speichern/löschen (mit `X-Blatt` als JSON samt neuem Pop-up-Inhalt, Pause und nächster Übung im Supersatz), Körpergewicht, CSV-Export |
| `trainingsplan.py` | Routen fürs Geplante: aus dem Pop-up (anhängen, geplante Sätze, schieben, Supersatz, tauschen, entfernen, Notiz, Pause) und von der Seite (Start/Ende, Notiz, Vorlagen, wie letztes Mal) |
| `training_html.py` | HTML der Seite: Tag (Übungen in Gruppen/Supersätzen, Sätze als Marken samt offenen, Uhr, Stand mit Volumen), Übernehmen (Vorlage, wie letztes Mal), Woche je Muskel, Vorlagen, Notiz, Körpergewicht, Pausen-Uhr, Blatt „Übung hinzufügen“ |
| `training_uebersicht.py` | HTML für den Überblick: Wochenleiste, Kennzahlen der Einheit (Sätze, Volumen, Dauer, kcal), Marke „▲ +2,5 kg“, Abschnitt „Diese Woche“ (Serie, Muskeln, Säulen Volumen je Woche), neue Bestleistungen |
| `training_pop.py` | HTML des Pop-ups einer Übung: Plan, Sätze, Vorschlag, Aufwärmsätze, Formular (Gewicht, Wdh., Anzahl, RIR, Art, Seite; Cardio: Dauer, km), Aktionen, Fortschritt mit Diagramm, Notiz und Pause |
| `mcp_training.py` | Werkzeuge des Konnektors fürs Training (`training_ansehen`, `uebungen_suchen`, `uebung_verlauf`, `saetze_eintragen`, `satz_loeschen`) |
| `foto.py` | Routen und HTML für Fotos: hochladen, Bilddatei (nur eigene, sonst 404), Pop-up mit allen Fotos der Mahlzeit groß, je „Löschen“, dazu „Weiteres Foto“; Upload-Seite `/foto/link/<link>` ohne Anmeldung (nur ein Knopf, zeigt keine Fotos) |
| `mcp.py` | Konnektor für Claude (MCP über HTTP, JSON-RPC, ohne Stream und ohne Zusatz-Bibliothek): `/mcp/<token>`, Werkzeuge `tag_ansehen`, `foto_ansehen` (Bild als base64), `lebensmittel_suchen`, `eintragen`, `schaetzung_eintragen`, `eintrag_loeschen`, dazu die aus `mcp_training.py`; nur das Konto des Links |
| `blatt.py` | HTML des Blatts „Eintragen“: Mahlzeit als vier Knöpfe, Suche + Scan-Knopf, Liste, „neu anlegen“, fester Fuß mit Mengen-Knöpfen, Menge, „Eintragen“ |
| `bausteine.py` | `e()` (HTML-sicher), Zahlen anzeigen, Balken (`<progress>`), Tagesring (`ring`, SVG), Liniendiagramm (`kurve`), Säulen (`saeulen`, SVG), Symbole (`sym`, Inline-SVG) |
| `stil.css` | Aussehen, hell und dunkel über Variablen. Look „fein und ruhig“: keine Kästen, feine Linien, Akzent Grün |
| `app.js` | Für alle Seiten: Toast (`kt.melden`), zweimal Tippen beim Löschen, Doppel-Absenden sperren + Lade-Zeichen am Knopf (`kt.laeuft`), Scroll-Stelle nach dem Speichern wiederfinden, Pop-ups öffnen (`a[data-pop]` → `#pop`, Laden schon beim Aufsetzen des Fingers, auch `a[data-vorab]`) und schließen (Kreuz, daneben tippen), Menüpunkt sofort umschalten, Zwischenspeicher für Suchlisten (`kt.zwischen`, `kt.spaeter`), Link kopieren, sichtbare Höhe über der Tastatur (`--sicht`, `--tastatur`), Wischen zwischen Tagen, Versions-Check |
| `blatt.js` | Blatt „Eintragen“ und Pop-up: zwei Zustände (suchen / gewählt), Suche beim Tippen, Barcode nachschlagen (`window.ktBarcode`, auch bei 8–14 getippten Ziffern), Menge in Portionen oder Gramm (Umschalter rechnet um, Knöpfe ½–3 bzw. 50–250 g), „als Portion merken“, kcal-Vorschau, Absenden ohne Seitenwechsel |
| `icon.svg`, `icon-192.png`, `icon-512.png`, `apple-touch-icon.png` | App-Symbol (grüner Ring auf Dunkel). Das Manifest für „Zum Home-Bildschirm“ baut `app.py` (`/manifest.webmanifest`) |
| `training.js` | Seite „Training“: Blatt mit Suche (auch zum Tauschen), Übung wählen hängt sie an den Tag und öffnet ihr Pop-up (`kt.pop` aus `app.js`), −/+, Satz antippen = ändern, Aufwärmsatz antippen, Scheiben-Rechner, Knopf „3 Sätze speichern“, alles im Pop-up ohne Seitenwechsel (bleibt offen, startet die Pause oder springt im Supersatz weiter; beim Schließen lädt die Seite neu) |
| `pause.js` | Pausen-Uhr (`kt.pause.start`): über dem Menü bzw. oben im offenen Pop-up, −15/+15 (merkt die Zeit je Übung), Vibration und Ton, übersteht das Neuladen (Endzeit im `localStorage`); zählt die Trainings-Uhr weiter |
| `foto.js` | Kamera-Knopf (`data-foto` + `data-d`): Kamera oder Galerie, verkleinert im Browser auf 1280 px (JPEG, ohne Exif), schickt an `/foto` |
| `scan.js` | Barcode-Scanner im Blatt: Kamera, Lesen per `BarcodeDetector` (Android/Chrome) oder nachgeladenem ZXing (iPhone, Windows), übergibt die Nummer an `app.js` |
| `fremd/` | mitgelieferte Fremd-Software, siehe unten |

## Datenbank (Schema 9)

| Tabelle | Inhalt |
|---|---|
| `nutzer` | Name (Groß/klein egal), Passwort-Hash, Admin ja/nein |
| `einladungen`, `sitzungen` | nur Hash von Code/Token, mit Ablauf |
| `ruecksetzungen` | Links zum Passwort-Zurücksetzen (Schema 2): Hash des Codes, für welches Konto, Ablauf, `benutzt` |
| `anmelde_versuche` | Fehlversuche für die Sperre |
| `lebensmittel` | gemeinsam für alle; Werte je 100 g, Portion (`portion_g` + `portion_name`, Schema 6), `quelle` (`eigen`, `openfoodfacts` oder `bls`), `quelle_code` (BLS-Code, Schema 3), `barcode` (vom Scan, aus der Online-Suche oder beim Anlegen nach erfolglosem Scan), `suchname` (aus `pruefen.suchname`) |
| `eintraege` | je Nutzer, Tag, Mahlzeit; Nährwerte fertig gerechnet (Schnappschuss); `portionen` + `portion_name`, wenn in Portionen eingetragen (Schema 6) |
| `fotos` | je Nutzer, Tag, Mahlzeit bis zu 6 (Schema 4, ab Schema 9 mehrere; Index `ix_fotos_tag`); nur der Pfad, die Datei liegt im Foto-Ordner (`<nutzer_id>/<zufall>.jpg`). `id` mit AUTOINCREMENT, wird nie neu vergeben (der Browser hält `/foto/<id>` ewig) |
| `claude_zugaenge` | ein Konnektor-Link je Nutzer (Schema 5): Hash, erstellt, zuletzt benutzt |
| `ziele` | je Nutzer mit `ab_datum`; es gilt das letzte Ziel bis zum Tag |
| `uebungen` | gemeinsam für alle (Schema 7): Name, Suchname (mit Gerät), Kategorie, Muskeln, Gerät, `koerpergewicht`, `cardio` (Schema 8), `quelle` (`eigen` oder `wger`), `quelle_code`, `lizenz`, `autor` |
| `saetze` | je Nutzer, Tag und Übung: Gewicht (leer = Körpergewicht), Wiederholungen (bei Cardio leer), Zeitpunkt (für die Dauer); Name als Schnappschuss; ab Schema 8 `art` (normal/aufwaermen/drop/versagen), `rir`, `seite` (''/links/rechts), `dauer_s`, `strecke_m` |
| `training_uebungen` | je Nutzer und Tag die Übungen in Reihenfolge (`pos`), `ziel_saetze`, `ziel_wdh`, `supersatz` (mit der davor) (Schema 8) |
| `trainings` | je Nutzer und Tag: `start`, `ende`, `notiz` (Schema 8) |
| `meine_uebungen` | je Nutzer und Übung: `notiz`, `pause_s` (Schema 8) |
| `vorlagen`, `vorlage_uebungen` | eigene Vorlagen mit Übungen, geplanten Sätzen/Wdh., Supersatz (Schema 8) |
| `koerpergewicht` | je Nutzer mit Datum; es gilt der letzte Wert bis zum Tag (für die kcal-Schätzung) |

## Seiten und Adressen

`/anmelden`, `/einladung/<code>`, `/tag?d=JJJJ-MM-TT`, `/training?d=`, `/training/uebung/<id>?d=` (mit `&pop=1` fürs Pop-up), `/verlauf`, `/freunde`, `/freunde/<id>` (mit `?pop=1` nur der Inhalt fürs Pop-up), `/mehr`; Formulare gehen an `/eintrag`,
`/eintrag/loeschen`, `/training/satz`, `/training/satz/loeschen`, `/training/uebung/neu`, `/training/plan/{neu,ziel,schieben,supersatz,tauschen,entfernen}`, `/training/uebung/{notiz,pause}`, `/training/{start,ende,notiz,wiederholen}`, `/training/vorlage` (+ `/start`, `/loeschen`), `/koerpergewicht`, `/foto` (hochladen), `/foto/loeschen`, `/claude/neu`, `/claude/aus`, `/ziel`, `/einladung/neu`, `/abmelden`, `/passwort`, `/zuruecksetzen/neu`; Rücksetz-Link `/zuruecksetzen/<code>`; `/training/suche?q=` liefert die Übungen fürs Blatt, `/training/export.csv` alle eigenen Sätze, `/suche?q=` liefert nur die Trefferliste fürs Blatt (mit Knopf für die Online-Suche), `/suche/online?q=` die Treffer von Open Food Facts (noch nicht gespeichert), `/barcode?code=` das Lebensmittel zum Barcode (JSON). `/mcp/<token>` = Konnektor für Claude (nur POST, ohne Cookie, der Link ist der Schlüssel). `/foto/link/<link>` = Upload-Seite vom Konnektor (GET Seite, POST Foto, ohne Anmeldung). `/foto/<id>` = Bilddatei, `/foto/<id>/ansehen?d=` = alle Fotos der Mahlzeit groß (mit `&pop=1` fürs Pop-up). `/lebensmittel/<id>?d=` = korrigieren (mit `&pop=1` nur das Formular fürs Pop-up).
Nach dem Speichern leitet der Server zurück, `?m=` (gut) bzw. `?f=` (Fehler) erscheint als Toast.
Feste Dateien (`stil.css`, `*.js`, Symbole, `/manifest.webmanifest`) stehen in `app.py` in `_DATEIEN`; jede bekommt
dort automatisch ihre Route. Sie werden mit `?v=<Version>` eingebunden und dürfen deshalb ewig zwischengespeichert werden.

## Datenquellen

| Quelle | Wofür | Lizenz | Was wird geschickt |
|---|---|---|---|
| Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut, `blsdb.de/download` | Grundbestand: 7.140 Lebensmittel mit deutschen Namen, kcal (ENERCC), Eiweiß (PROT625), Kohlenhydrate (CHO), Fett (FAT) je 100 g | CC BY 4.0 (Nennung unter „Mehr“) | nichts: einmal heruntergeladen (`data\quellen\bls\`, nicht im Git), mit `kt bls-import` eingelesen |
| Open Food Facts Suche (`search.openfoodfacts.org`) | Marken-Produkte nach Namen, erst auf Knopfdruck (dort nur wenige Suchen je Minute) | ODbL | nur der Suchtext, vom Server aus, gleiche Kennung |
| Claude (Anthropic), nur wenn ein Nutzer selbst den Konnektor-Link bei sich einträgt | Kalorien aus dem Foto schätzen | – | Claude holt sich über `/mcp/<token>` Tagebuch und Fotos dieses einen Nutzers; die App selbst schickt nichts |
| wger.de (`wger.de/api/v2/exerciseinfo`) | Grundbestand an Übungen (rund 900, deutsche Namen wo vorhanden) | je Übung CC BY-SA 3.0/4.0 oder CC0, steht an der Übung (Nennung unter „Mehr“) | nichts über Nutzer: einmal mit `kt uebungen-import` vom Server geholt, Kennung wie bei Open Food Facts |
| Open Food Facts (`world.openfoodfacts.org`, API v2) | Name, Marke, Nährwerte je 100 g, Portion zu einem Barcode | ODbL (Nennung steht unter „Mehr“) | nur die Barcode-Nummer, vom Server aus, Kennung `Kalorientracker/0.1 (privat)` |

Jeder Barcode wird nur einmal geholt und dann als Lebensmittel gespeichert (`quelle = openfoodfacts`). Ein Treffer der
Online-Suche wird erst gespeichert, wenn ihn jemand antippt (das Blatt holt ihn dann über `/barcode`); ab da ist er für alle da.
Der Browser selbst lädt nichts von fremden Servern (auch keine Schriften oder Skripte).

## Mitgelieferte Fremd-Software (`kalorien/web/fremd/`)

| Datei | Was | Lizenz |
|---|---|---|
| `zxing.min.js` | @zxing/library 0.23.0 (aus npm, UMD-Fassung): liest Strichcodes, wo der Browser es nicht selbst kann | Apache-2.0 (`zxing-LICENSE.txt`) |

## Tests (`tests/`)

`conftest.py`: frische DB je Test, feste Uhr Mi 11.11.2026 (freezegun, läuft weiter), zwei Konten als Fixture.
`test_kern` (DB, Eingaben, Backup-Rotation), `test_konten`, `test_tagebuch`, `test_web` (ganze Abläufe über die
Seiten, Trennung der Nutzer, Sicherheits-Kopfzeilen, fremde Herkunft, Manifest + Symbole), `test_barcode` (Umwandeln, einmal holen und
merken, unbekannt, Netzfehler), `test_korrigieren` (nur eigener Tag wird neu gerechnet, Pop-up, Fehler), `test_freunde` (Streak, Übersicht, nur ansehen, nicht ändern), `test_passwort` (ändern, Rücksetz-Link, Ablauf, Migration 1→3), `test_lebensmittel` (Excel lesen, BLS-Import wiederholbar, Suchreihenfolge, Migration 2→3, Online-Suche speichert erst beim Wählen und dann für alle), `test_fotos` (Exif weg, mehrere je Mahlzeit, höchstens 6, löschen, privat auch bei den Freunden, Backup, Migration 3→4 und 8→9 mit Zähler, gleichzeitiger Umbau), `test_portionen` (Text, typische Portionen, Eintragen in Portionen, merken, Korrigieren, Blatt, Freunde, Konnektor, Migration 5→6), `test_training` (Übungen gemeinsam und doppelt, Sätze privat, Eingaben, Vorschlag/letztes Mal/Bestleistung, kcal und Dauer, wger umwandeln und importieren, Seiten mit und ohne JS, Freunde, Verlauf, Migration 6→7), `test_trainingsplan` (mehrere Sätze, Art/RIR/Seite, Cardio, Tagesplan, Supersatz, Tauschen, Uhr und kcal mit Start/Ende, Notiz/Pause, Vorlagen, wie letztes Mal, 1RM, Vorschlag, Aufwärmen, Woche je Muskel, Seiten, Export, Konnektor, Freunde, Migration 7→8; überall „der andere sieht/ändert nichts“), `test_uebersicht` (Wochenleiste, Serie, Wochen, Bestleistungen, Vergleich je Satz/Übung, Seite und Pop-up, Verlauf mit Säulen, der andere sieht nichts), `test_foto_link` (Link vom Konnektor, ohne Anmeldung hochladen, gefälscht/abgelaufen/Konnektor neu oder aus, fremde Seite), `test_claude` (Protokoll, Werkzeuge, Foto als Bild, Schätzung nicht im Bestand, nur eigenes Tagebuch, Link ersetzen/abschalten/Passwort, Migration 4→5). Der echte Abruf ist in allen Tests gesperrt (`conftest._kein_netz`, auch `wger.holen`).
