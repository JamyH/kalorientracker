"""Typische Portionen für Lebensmittel ohne Portion (Richtwerte, z. B. Döner ≈ 400 g, Scheibe Brot ≈ 50 g).

Die Regeln passen auf die Suchform des Namens (`pruefen.suchform`: klein, ohne Umlaute, Bindestriche weg).
Die erste passende Regel gilt, deshalb stehen genaue Regeln vor allgemeinen; 0 g heißt „keine Portion“. Gesetzt wird nur, wo noch keine
Portion steht; wer es besser weiß, korrigiert es in der App (gilt dann für alle).
Werte: essbarer Anteil (Banane ohne Schale, Ei ohne Schale), Getränke in g ≈ ml.
"""
from __future__ import annotations

import re
import sqlite3

from kalorien.kern.pruefen import suchform

_OBST_GEMUESE = {  # nur „<Name> roh“: Stück in g
    "apfel": 150, "banane": 120, "birne": 160, "orange": 150, "mandarine": 60, "kiwi": 70, "pfirsich": 120,
    "nektarine": 130, "pflaume": 35, "aprikose": 40, "avocado": 150, "tomate": 80, "karotte mohre": 70,
    "zitrone": 80, "grapefruit": 250, "mango": 300,
}

REGELN: list[tuple[str, float, str]] = [
    # Imbiss und Gerichte
    (r"^doner\b", 400, "Stück"),
    (r"^falafel\b.*\bfladenbrot\b", 350, "Stück"),
    (r"^falafel\b", 20, "Stück"),  # ein Bällchen
    (r"^hamburger$", 110, "Stück"),
    (r"^cheeseburger\b", 120, "Stück"),
    (r"^(chicken|fisch|tofu|gyros|veggie|rind|hahnchen)?burger\b", 220, "Stück"),
    (r"^gyros\b", 200, "Portion"),
    (r"^pizzabaguette\b", 125, "Stück"),
    (r"^pizza\b", 400, "Stück"),
    (r"^currywurst mit pommes\b", 450, "Portion"),
    (r"^currywurst\b.*\bbrotchen\b", 300, "Portion"),
    (r"^currywurst\b", 250, "Portion"),
    (r"^pommes frites\b", 150, "Portion"),
    (r"^(bratwurst|wiener wurstchen|frikadellen?) mit (kartoffelsalat|pommes|bratkartoffeln)\b", 400, "Portion"),
    (r"^bratwurst mit brotchen\b", 180, "Stück"),
    (r"^wiener wurstchen mit brotchen\b", 160, "Stück"),
    (r"^frikadellen? mit brotchen\b", 170, "Stück"),
    (r"^bratwurst\b", 120, "Stück"),
    (r"^wiener wurstchen\b", 50, "Stück"),
    (r"^frikadellen?\b", 100, "Stück"),
    (r"schnitzel\b", 150, "Stück"),
    (r"^hahnchen ?brust ?filet\b", 150, "Stück"),
    (r"^lachs (roh|gegrillt|gedunstet|pochiert|tiefgefroren|gebraten)\b|^lachssteaks?\b", 125, "Stück"),
    (r"^(wrap|burrito)\b", 250, "Stück"),
    (r"^lasagne\b", 400, "Portion"),
    (r"^sushi (mit|vegan)\b", 30, "Stück"),
    (r"^spaghetti\b", 350, "Teller"),
    # Beilagen (gekocht)
    (r"^\w*teigwaren\b.*\bgekocht\b", 250, "Portion"),
    (r"^reis\b.*\bgekocht\b", 200, "Portion"),
    (r"^(kartoffel|kartoffeln)\b.*\bgekocht\b|^salzkartoffeln\b|^kartoffel (geschalt|ungeschalt) roh$", 100, "Stück"),
    # Brot und Gebäck
    (r"^\w*toastbrot\b", 25, "Scheibe"),
    (r"^toast\b", 150, "Stück"),
    (r"^\w*(knacke|knusper)brot\b", 10, "Scheibe"),
    (r"^(russisch ?brot|mandelbrot)\b", 0, ""),  # Gebäck, keine Scheibe
    (r"^\w*brotchen mit (mohn|sesam|quark|olsamen|kummel|kurbiskernen|sonnenblumenkernen|nussen|zwiebeln|"
     r"schinkenspeck|butter)\b", 60, "Stück"),
    (r"^\w*brotchen mit\b|^(matjes|fisch|backfisch|lachs|leberkase|fleischkase)brotchen\b", 150, "Stück"),
    (r"^\w*brotchen\b", 60, "Stück"),
    (r"^(?!\w*fladenbrot)\w*brot\b", 50, "Scheibe"),
    (r"^(laugen)?brezel\b|^breze\b", 80, "Stück"),
    (r"^croissant\b", 60, "Stück"),
    (r"^berliner pfannkuchen\b|^krapfen\b", 70, "Stück"),
    (r"^muffins?\b", 80, "Stück"),
    (r"^\w*(lebkuchen|pfefferkuchen|honigkuchen)\b", 40, "Stück"),
    (r"^flammkuchen\b", 350, "Stück"),
    (r"^reibekuchen\b", 250, "Portion"),
    (r"^\w*kuchen\b", 100, "Stück"),
    (r"^\w*torte\b", 120, "Stück"),
    # Eier
    (r"^(huhnerei|eier) (roh|gekocht|pochiert|gebacken)$", 55, "Stück"),
    (r"^spiegelei gebraten( in butter)?$", 55, "Stück"),
    (r"^ruhrei\b", 120, "Portion"),  # aus 2 Eiern
    # Milch, Käse, Wurst, Aufstrich
    (r"^(vollmilch|hvollmilch|hmilch|milch|fettarme milch|teilentrahmte milch|magermilch|buttermilch)\b", 200, "Glas"),
    (r"^(soja|hafer|mandel|reis)drink\b", 200, "Glas"),
    (r"^joghurt\b", 150, "Becher"),
    (r"^speisequark\b", 250, "Becher"),
    (r"^(gouda|emmentaler|edamer|tilsiter|butterkase|leerdammer|bergkase|maasdamer|gruyere)\b", 25, "Scheibe"),
    (r"^mozzarella\b", 125, "Kugel"),
    (r"^salami\b", 10, "Scheibe"),
    (r"^(\w*schinken|schwarzwalder schinken)\b(?!.*\b(mit|in)\b)", 20, "Scheibe"),
    (r"^(butter|susrahmbutter|sauerrahmbutter|margarine|halbfettmargarine)\b", 10, "Portion"),
    (r"^nussnougatcreme\b|^erdnussbutter\b", 15, "Portion"),
    (r"^honig\b", 10, "Teelöffel"),
    (r"^(konfiture|marmelade)\b", 20, "Portion"),
    # Frühstück
    (r"^(hafer|dinkel|einkorn) ?flocken$", 50, "Portion"),
    (r"^(musli|haferflocken)\b.*\bmit (milch|joghurt|sojadrink)\b", 250, "Schale"),
    (r"^muslimischung\b|^musli basismischung\b", 60, "Portion"),
    (r"^corn ?flakes\b", 30, "Portion"),
    # Getränke
    (r"^(colagetrank|limonade|orangenlimonade|zitronenlimonade)\b", 330, "Dose"),
    (r"^(pilsner bier|bier|weizenbier|exportbier|radler|kolsch|altbier|schwarzbier|bockbier)\b", 500, "Flasche"),
    (r"^(rotwein|weisswein|rosewein)\b", 200, "Glas"),
    (r"^(sekt|prosecco)\b", 100, "Glas"),
    (r"^(zitronen|limetten)saft\b|dicksaft\b|\bkonzentrat\b", 0, ""),  # nur zum Würzen oder Süßen
    (r"^\w*(saft|nektar)\b", 200, "Glas"),
    (r"^\w*schorle\b", 250, "Glas"),
    (r"^kaffee getrank\b", 150, "Tasse"),
    (r"^espresso getrank\b", 30, "Tasse"),
    (r"^cappuccino getrank\b", 200, "Tasse"),
    (r"^latte macchiato getrank\b", 300, "Glas"),
    # Süßes und Snacks
    (r"schokoladen ?riegel\b", 40, "Riegel"),
    (r"riegel\b", 25, "Riegel"),
    (r"^(milch|vollmilch|zartbitter|bitter)?schokolade\b", 100, "Tafel"),
    (r"^kartoffelchips\b", 30, "Handvoll"),
    (r"^(walnuss|haselnuss|mandel suss|cashewnuss|cashewkerne|pistazien?|erdnuss gerostet|paranuss|"
     r"macadamianuss|pekannuss)\b", 25, "Handvoll"),
    (r"^speiseeis\b.*\bwaffeltute\b", 120, "Stück"),
    (r"^(?!\w*reis\b)\w*eis\b", 50, "Kugel"),
    # Suppen
    (r"^\w*suppe\b", 300, "Teller"),
    (r"eintopf\b", 350, "Teller"),
    *[(rf"^{name} roh$", gramm, "Stück") for name, gramm in _OBST_GEMUESE.items()],
]
_MUSTER = [(re.compile(muster), gramm, name) for muster, gramm, name in REGELN]


def vorschlag(name: str) -> tuple[float, str] | None:
    """Typische Portion (Gramm, Name) zu einem Lebensmittel-Namen, oder None."""
    s = suchform(name)
    for muster, gramm, portion_name in _MUSTER:
        if muster.search(s):
            return (gramm, portion_name) if gramm else None
    return None


def einsetzen(conn: sqlite3.Connection) -> int:
    """Allen Lebensmitteln ohne Portion die typische geben, wo eine Regel passt. Ergebnis: wie viele."""
    neu = []
    for lm_id, name in conn.execute("SELECT id, name FROM lebensmittel WHERE portion_g IS NULL").fetchall():
        if (v := vorschlag(name)) is not None:
            neu.append((v[0], v[1], lm_id))
    conn.executemany("UPDATE lebensmittel SET portion_g = ?, portion_name = ? WHERE id = ? AND portion_g IS NULL", neu)
    return len(neu)
