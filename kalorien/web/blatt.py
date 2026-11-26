"""HTML des Blatts „Eintragen“ (Pop-up von unten auf der Tagesseite). Das Verhalten steht in `app.js`."""
from __future__ import annotations

from datetime import date

from kalorien.fach.tagebuch import MAHLZEITEN
from kalorien.web.bausteine import sym

# Kurze Namen, damit alle vier Mahlzeiten als Knöpfe in eine Zeile passen
KURZ = {"mittag": "Mittag", "abend": "Abend"}


def blatt(d: date) -> str:
    """Oben Mahlzeit und Suche, in der Mitte die Liste (nur sie scrollt), unten fest Menge und „Eintragen“.

    Der Fuß erscheint erst, wenn ein Lebensmittel gewählt ist oder neu angelegt wird (`stil.css`). Hat das
    Lebensmittel eine Portion, geht die Menge als Anzahl („2 Scheiben“, Umschalter Portion/g); sonst in Gramm,
    mit „Diese Menge als Portion merken“.
    Die Menge ist deshalb kein Pflichtfeld im HTML (ein verstecktes Pflichtfeld blockiert das Absenden
    ohne sichtbare Meldung); der Server prüft sie.
    """
    mahlzeiten = "".join(
        f'<label><input type="radio" name="mahlzeit" value="{s}"{" checked" if i == 0 else ""}>'
        f"<span>{KURZ.get(s, n)}</span></label>"
        for i, (s, n) in enumerate(MAHLZEITEN)
    )
    return f"""<dialog id="blatt" class="blatt">
<form method="post" action="/eintrag" id="eintrag-form">
<div class="blatt-kopf"><h2>Eintragen</h2><button type="button" class="zu" data-zu aria-label="Schließen">{sym('x')}</button></div>
<input type="hidden" name="d" value="{d}">
<input type="hidden" name="lebensmittel_id" id="lm-id">
<div class="wahl" id="mahlzeit" role="radiogroup" aria-label="Mahlzeit">{mahlzeiten}</div>
<div id="finden" class="finden">
<div class="such-zeile">
<input type="search" id="suche" autocomplete="off" enterkeyhint="search" placeholder="Lebensmittel suchen" aria-label="Lebensmittel suchen">
<button type="button" id="scan-knopf" class="scan-knopf" aria-label="Barcode scannen" hidden>{sym('barcode')}</button>
</div>
<div id="scan" class="scan" hidden>
<video id="scan-bild" playsinline muted autoplay></video>
<div class="scan-fuss"><span id="scan-meldung"></span><button type="button" id="scan-stopp">Abbrechen</button></div>
</div>
<div id="treffer" class="treffer-liste"></div>
<details id="neu"><summary>Neues Lebensmittel anlegen</summary>
<input type="hidden" name="neu_barcode" id="neu-barcode">
<label>Name <input name="neu_name" id="neu-name" maxlength="80"></label>
<div class="reihe">
<label>kcal je 100 g <input name="neu_kcal" id="neu-kcal" inputmode="decimal"></label>
<label>Portion in g <input name="neu_portion" id="neu-portion" inputmode="decimal" placeholder="freiwillig"></label>
<label>Portion heißt <input name="neu_portion_name" id="neu-portion-name" maxlength="20" placeholder="Stück"></label>
</div>
<div class="reihe">
<label>Eiweiß g <input name="neu_eiweiss" inputmode="decimal"></label>
<label>Kohlenh. g <input name="neu_kohlenhydrate" inputmode="decimal"></label>
<label>Fett g <input name="neu_fett" inputmode="decimal"></label>
</div>
</details>
</div>
<div id="gewaehlt-feld" class="gewaehlt-feld" hidden>
<div class="gewaehlt"><p id="gewaehlt"></p>
<button type="button" id="andere" class="zu" aria-label="Anderes Lebensmittel wählen">{sym('x')}</button></div>
<a id="korrigieren" class="korrigieren" href="#" data-pop hidden>Werte stimmen nicht? Korrigieren</a>
</div>
<p id="blatt-fehler" class="fehler" role="alert" hidden></p>
<div class="blatt-fuss">
<div id="portionen" class="chips" aria-label="Menge wählen"></div>
<div class="menge-zeile">
<label><span id="menge-titel">Menge in g</span> <input name="menge" id="menge" inputmode="decimal" enterkeyhint="done"></label>
<div id="einheit" class="wahl einheit" role="radiogroup" aria-label="Einheit" hidden>
<label><input type="radio" name="einheit" value="portion"><span id="einheit-name">Portion</span></label>
<label><input type="radio" name="einheit" value="g" checked><span>g</span></label>
</div>
<p id="vorschau" class="vorschau" aria-live="polite"></p>
</div>
<div id="merken" class="merken" hidden>
<label class="haken"><input type="checkbox" name="portion_merken" value="1" id="merken-an"> Diese Menge als Portion merken</label>
<input name="portion_name" id="merken-name" maxlength="20" placeholder="heißt z. B. Scheibe" aria-label="Name der Portion">
</div>
<button class="haupt" type="submit">Eintragen</button>
</div>
</form>
</dialog>"""
