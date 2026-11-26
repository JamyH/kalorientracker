// Blatt „Eintragen“ und Pop-up „Lebensmittel korrigieren“ auf der Tagesseite.
// Zwei Zustände: „suchen“ (Liste, Scanner, neu anlegen) und „gewählt“ (Lebensmittel steht fest, nur noch die Menge).
(function () {
  'use strict';
  const $ = (wahl) => document.querySelector(wahl);
  const blatt = $('#blatt'), kt = window.kt;
  if (!blatt || !kt) return;

  const form = $('#eintrag-form'), finden = $('#finden'), feld = $('#gewaehlt-feld');
  const suche = $('#suche'), treffer = $('#treffer'), gewaehlt = $('#gewaehlt'), neu = $('#neu');
  const lmId = $('#lm-id'), menge = $('#menge'), vorschau = $('#vorschau'), fehler = $('#blatt-fehler');
  const chips = $('#portionen'), zeile = suche.parentElement;
  const einheit = $('#einheit'), alsPortion = einheit.querySelector('[value=portion]'), inGramm = einheit.querySelector('[value=g]');
  const merken = $('#merken'), merkenAn = $('#merken-an');
  // inP = Menge steht in Portionen (eigener Merker: beim „change“ ist der Knopf schon umgestellt)
  let kcal100 = 0, warten = 0, lauf = 0, portionG = 0, portionName = 'Portion', inP = false;

  const zahl = (text) => parseFloat(String(text).replace(',', '.'));
  const komma = (g) => String(Math.round(g * 10) / 10).replace('.', ',');
  const BRUCH = { 0.25: '¼', 0.5: '½', 0.75: '¾' };
  const anzahl = (n) => {  // 1,5 → „1½“
    const ganz = Math.floor(n), rest = Math.round((n - ganz) * 100) / 100;
    return BRUCH[rest] ? (ganz || '') + BRUCH[rest] : komma(n);
  };
  const mehrzahl = (name) => {  // wie fach/portion.py (kurz): „Scheibe“ → „Scheiben“
    const klein = name.toLowerCase();
    const extra = { glas: 'Gläser', ei: 'Eier', kugel: 'Kugeln', tafel: 'Tafeln' };
    if (extra[klein]) return extra[klein];
    if (/(ung|ion)$/.test(klein)) return name + 'en';
    return klein.endsWith('e') ? name + 'n' : name;
  };
  const portionen = () => portionG > 0 && inP;
  const grammJetzt = () => (portionen() ? zahl(menge.value) * portionG : zahl(menge.value));

  const zeigeVorschau = () => {
    const g = grammJetzt();
    const je100 = lmId.value ? kcal100 : zahl($('#neu-kcal').value);  // beim Neu-Anlegen aus dem getippten Wert
    vorschau.replaceChildren();
    if (g > 0 && je100 >= 0) {
      const kcal = document.createElement('b');
      kcal.textContent = Math.round(je100 * g / 100).toLocaleString('de-DE') + ' kcal';
      vorschau.append(kcal);
      if (portionen()) {
        const klein = document.createElement('span');
        klein.textContent = komma(g) + ' g';
        vorschau.append(klein);
      }
    }
    const wert = zahl(menge.value);
    chips.querySelectorAll('button').forEach((c) => c.classList.toggle('an', zahl(c.dataset.wert) === wert));
    merken.hidden = !(lmId.value && !portionG && g > 0);
  };

  const hinweis = (text) => {
    fehler.textContent = text;
    fehler.hidden = !text;
  };

  // Knöpfe für die Menge: in Portionen ½ bis 3, sonst runde Gramm-Werte
  const zeigeChips = () => {
    const liste = portionen()
      ? [0.5, 1, 1.5, 2, 3].map((n) => [anzahl(n) + ' ' + (n > 1 ? mehrzahl(portionName) : portionName), n])
      : [50, 100, 150, 200, 250].map((g) => [g + ' g', g]);
    chips.replaceChildren(...liste.map(([text, wert]) => {
      const knopf = document.createElement('button');
      knopf.type = 'button';
      knopf.textContent = text;
      knopf.dataset.wert = komma(wert);
      return knopf;
    }));
  };

  // Einheit umschalten: die Menge bleibt dieselbe, nur anders ausgedrückt (2 Scheiben ⇄ 100 g)
  const setzeEinheit = (inPortionen, umrechnen = true) => {
    const g = grammJetzt();
    inP = inPortionen && portionG > 0;
    (inP ? alsPortion : inGramm).checked = true;
    if (umrechnen && g > 0) menge.value = portionen() ? komma(Math.round(g / portionG * 4) / 4 || 0.25) : komma(g);
    $('#menge-titel').textContent = portionen() ? 'Anzahl' : 'Menge in g';
    zeigeChips();
    zeigeVorschau();
  };

  // Portion des Lebensmittels (0 = keine): Umschalter nur dann zeigen
  const setzePortion = (g, name) => {
    portionG = g > 0 ? g : 0;
    portionName = name || 'Portion';
    $('#einheit-name').textContent = portionName;
    einheit.hidden = !portionG;
    if (!portionG) { inP = false; inGramm.checked = true; }
  };

  const zustand = (suchen) => {
    finden.hidden = !suchen;
    feld.hidden = suchen;
    blatt.classList.toggle('sucht', suchen);  // beim Suchen volle Höhe, damit das Blatt beim Tippen nicht springt
  };

  // Ein Lebensmittel ist gewählt (aus der Liste oder vom Barcode): merken, Menge vorschlagen
  const waehlen = (lm) => {
    const selbes = lmId.value === String(lm.id) && menge.value;  // nach dem Korrigieren: Menge stehen lassen
    lmId.value = lm.id;
    const link = $('#korrigieren');
    link.href = '/lebensmittel/' + lm.id + '?d=' + form.elements.d.value;
    link.hidden = false;
    kcal100 = parseFloat(lm.kcal);
    gewaehlt.textContent = lm.name + ' · ' + Math.round(kcal100) + ' kcal je 100 g';
    neu.open = false;
    $('#neu-name').value = '';
    $('#neu-barcode').value = '';
    const g = selbes ? grammJetzt() : 0;
    setzePortion(parseFloat(lm.portion) || 0, lm.portionName ?? lm.portion_name);
    merkenAn.checked = false;
    $('#merken-name').value = '';
    if (selbes) {  // nach dem Korrigieren: gleiche Menge (in Portionen, wenn es eine gibt)
      inP = false;
      menge.value = komma(g);
      setzeEinheit(portionG > 0);
    } else {
      menge.value = portionG ? '1' : '100';
      setzeEinheit(portionG > 0, false);
    }
    hinweis('');
    zustand(false);
    zeigeVorschau();
    if (document.activeElement === suche) suche.blur();  // Tastatur weg: „Eintragen“ ist sofort erreichbar
  };

  const abwaehlen = () => {
    lmId.value = '';
    kcal100 = 0;
    $('#korrigieren').hidden = true;
    menge.value = '';
    setzePortion(0);
    setzeEinheit(false);
    zustand(true);
    zeigeVorschau();
  };

  // Barcode (vom Scanner oder als Ziffern ins Suchfeld getippt) nachschlagen
  const barcode = async (code) => {
    hinweis('');
    zeile.classList.add('laedt');
    treffer.innerHTML = '<p class="klein">Suche Barcode ' + code + ' …</p>';
    gezeigt = null;
    let daten;
    try {
      daten = await (await fetch('/barcode?code=' + encodeURIComponent(code))).json();
    } catch (e) {
      daten = { fehler: 'Keine Verbindung. Bitte noch einmal versuchen.' };
    }
    zeile.classList.remove('laedt');
    treffer.innerHTML = '';
    if (daten.gefunden) { waehlen(daten); return; }
    if (daten.fehler) { hinweis(daten.fehler); return; }
    // unbekannt: gleich das Anlegen aufklappen, der Barcode wird mit gespeichert
    abwaehlen();
    neu.open = true;
    $('#neu-name').value = daten.name || '';
    $('#neu-barcode').value = daten.code;
    hinweis('Barcode noch unbekannt. Bitte einmal anlegen, dann klappt der Scan beim nächsten Mal.');
    $('#neu-name').focus();
  };
  window.ktBarcode = barcode;

  // Trefferliste: schon Gesuchtes steht sofort da (aus dem Zwischenspeicher), frisch geholt wird nur, wenn es
  // älter als 30 s ist. „Zuletzt gegessen“ (leere Suche) wird gleich nach dem Laden der Seite vorab geholt.
  let liste = kt.zwischen();
  let gezeigt = null;  // was gerade in der Liste steht (dann nicht noch einmal neu aufbauen)
  const zeigen = (html) => { if (html !== gezeigt) { treffer.innerHTML = html; gezeigt = html; } };
  const adresseFuer = (text) => '/suche?q=' + encodeURIComponent(text);
  const laden = async () => {
    if (/^\d{8,14}$/.test(suche.value.trim())) { barcode(suche.value.trim()); return; }
    const nr = ++lauf, adresse = adresseFuer(suche.value);
    const da = liste.alt(adresse);
    if (da !== null) zeigen(da);
    if (liste.frisch(adresse)) { zeile.classList.remove('laedt'); return; }
    zeile.classList.add('laedt');
    try {
      const html = await liste.holen(adresse);
      if (nr === lauf) zeigen(html);
    } catch (e) { /* abgebrochen oder ohne Netz: die Liste bleibt, wie sie ist */ }
    if (nr === lauf) zeile.classList.remove('laedt');
  };
  kt.spaeter(() => liste.holen(adresseFuer(''), true).catch(() => {}));

  // Marken-Produkte bei Open Food Facts: erst auf Knopfdruck (dort sind nur wenige Suchen je Minute erlaubt)
  const online = async (knopf) => {
    const nr = lauf;
    knopf.disabled = true;
    knopf.textContent = 'Suche bei Open Food Facts …';
    zeile.classList.add('laedt');
    let html;
    try {
      const antwort = await fetch('/suche/online?q=' + encodeURIComponent(suche.value));
      html = antwort.ok ? await antwort.text() : '<p class="klein">Das hat nicht geklappt.</p>';
    } catch (e) {
      html = '<p class="klein">Keine Verbindung. Bitte noch einmal versuchen.</p>';
    }
    if (nr !== lauf) return;  // inzwischen weitergetippt: die neue Liste gilt
    zeile.classList.remove('laedt');
    gezeigt = null;  // die Liste hat jetzt mehr als gespeichert: beim nächsten Laden wieder ganz aufbauen
    const stelle = document.createElement('div');
    stelle.innerHTML = html;
    knopf.replaceWith(...stelle.childNodes);
  };

  // Treffer antippen: aus unserer Liste direkt, von Open Food Facts über den Barcode (wird dabei für alle gespeichert)
  const nehmen = (wahl) => { if (wahl.dataset.code) barcode(wahl.dataset.code); else waehlen(wahl.dataset); };

  const oeffnen = async (mahlzeit) => {
    form.elements.mahlzeit.value = mahlzeit;
    hinweis('');
    if (!lmId.value) { zustand(true); if (!chips.children.length) zeigeChips(); }
    blatt.showModal();
    await laden();
    // Wer schon etwas gegessen hat, sieht „Zuletzt gegessen“ ohne Tastatur davor; sonst gleich tippen
    if (!treffer.querySelector('.treffer') && !lmId.value) suche.focus();
  };

  document.addEventListener('click', (ev) => {
    const plus = ev.target.closest('[data-plus]');
    if (plus) { oeffnen(plus.dataset.plus); return; }
    if (ev.target.closest('#andere')) { abwaehlen(); suche.focus(); suche.select(); return; }
    if (ev.target.closest('#neu summary') && neu.open) $('#neu-barcode').value = '';
    const chip = ev.target.closest('#portionen button');
    if (chip) { menge.value = chip.dataset.wert; zeigeVorschau(); return; }
    const knopf = ev.target.closest('[data-online]');
    if (knopf) { online(knopf); return; }
    const wahl = ev.target.closest('.treffer');
    if (wahl) nehmen(wahl);
  });

  suche.addEventListener('input', () => {
    clearTimeout(warten);
    if (liste.alt(adresseFuer(suche.value)) !== null) laden();  // schon einmal gesucht: ohne Warten
    else warten = setTimeout(laden, 150);
  });
  // Enter im Suchfeld nimmt den ersten Treffer (und schickt nicht das halbe Formular ab)
  suche.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Enter') return;
    ev.preventDefault();
    const erster = treffer.querySelector('.treffer');
    if (erster) nehmen(erster);
  });
  menge.addEventListener('input', zeigeVorschau);
  einheit.addEventListener('change', () => setzeEinheit(alsPortion.checked));
  $('#neu-kcal').addEventListener('input', zeigeVorschau);
  // Beim Neu-Anlegen: mit getippter Portion lässt sich gleich in Portionen eintragen
  const neuePortion = () => {
    if (lmId.value) return;
    const vorher = portionen();
    setzePortion(zahl($('#neu-portion').value) || 0, $('#neu-portion-name').value.trim());
    if (vorher && !portionG) setzeEinheit(false); else { zeigeChips(); zeigeVorschau(); }
  };
  $('#neu-portion').addEventListener('input', neuePortion);
  $('#neu-portion-name').addEventListener('input', neuePortion);
  $('#neu-name').addEventListener('input', () => { if (lmId.value) abwaehlen(); });
  // Aufklappen von „Neues Lebensmittel“: gleich zum Namen, die Felder nach oben holen
  neu.addEventListener('toggle', () => { if (neu.open) { neu.scrollIntoView({ block: 'start' }); if (!$('#neu-name').value) $('#neu-name').focus(); } });

  // --- Pop-up „Lebensmittel korrigieren“ (öffnen macht app.js): speichern ohne Seitenwechsel
  const pop = $('#pop');
  pop.addEventListener('submit', async (ev) => {
    const f = ev.target;
    if (!f.matches('form.korrektur')) return;  // andere Formulare im Pop-up (Foto löschen) gehen ganz normal ab
    ev.preventDefault();
    if (f.dataset.laeuft) return;
    const stelle = f.querySelector('.fehler');
    stelle.hidden = true;
    try {
      const antwort = await fetch(f.action, { method: 'POST', body: new FormData(f), headers: { 'X-Blatt': '1' } });
      const daten = await antwort.json();
      if (antwort.ok) {
        // mitten im Eintragen: Blatt offen lassen und mit den neuen Werten weitermachen
        liste = kt.zwischen();  // geänderte Werte: die Listen neu holen
        if (blatt.open) { pop.close(); waehlen(daten.lm); } else location.href = daten.weiter;
        return;
      }
      stelle.textContent = daten.fehler || 'Das hat nicht geklappt.';
    } catch (e) {
      stelle.textContent = 'Keine Verbindung. Bitte noch einmal versuchen.';
    }
    stelle.hidden = false;
    kt.laeuft(f, false);
  });

  // Neu angelegtes gibt es schon (mit anderen Werten): unter dem Hinweis zum Antippen anbieten, Menge bleibt
  const vorhandenAnbieten = (lm) => {
    const knopf = document.createElement('button');
    knopf.type = 'button';
    knopf.className = 'online-knopf';
    knopf.textContent = lm.name + ' nehmen · ' + Math.round(lm.kcal) + ' kcal je 100 g';
    knopf.addEventListener('click', () => {
      const g = grammJetzt();
      waehlen(lm);
      if (g > 0) { inP = false; menge.value = komma(g); setzeEinheit(portionG > 0); }
    });
    fehler.append(knopf);
  };

  // Absenden ohne Seitenwechsel: bei einem Fehler bleiben die Eingaben stehen
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (form.dataset.laeuft) return;
    hinweis('');
    try {
      const antwort = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Blatt': '1' } });
      const daten = await antwort.json();
      if (antwort.ok) { location.href = daten.weiter; return; }
      hinweis(daten.fehler || 'Das hat nicht geklappt.');
      if (daten.vorhanden) vorhandenAnbieten(daten.vorhanden);
    } catch (e) {
      hinweis('Keine Verbindung. Bitte noch einmal versuchen.');
    }
    kt.laeuft(form, false);
  });
})();
