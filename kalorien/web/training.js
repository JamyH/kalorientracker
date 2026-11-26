// Seite „Training“: Blatt „Übung hinzufügen“ (Suche, neu anlegen, auch zum Tauschen) und Pop-up einer Übung
// (Sätze eintragen, ändern, löschen, Aufwärmsätze, Scheiben-Rechner, Pläne). Das Pop-up bleibt nach dem Speichern
// offen, damit man Satz für Satz weitermachen kann; danach startet die Pausen-Uhr (pause.js) oder es geht im
// Supersatz mit der nächsten Übung weiter. Beim Schließen lädt die Seite neu (dann stimmt die Liste darunter).
(function () {
  'use strict';
  const $ = (wahl) => document.querySelector(wahl);
  const blatt = $('#uebung-blatt'), pop = $('#pop'), kt = window.kt;
  if (!blatt || !pop || !kt) return;

  const suche = $('#uebung-suche'), treffer = $('#uebung-treffer'), d = blatt.dataset.d;
  const titel = blatt.querySelector('[data-blatt-titel]'), neuForm = $('#uebung-neu-form');
  let warten = 0, lauf = 0, geaendert = false;
  const zahl = (text) => parseFloat(String(text).replace(',', '.'));
  const komma = (n) => String(Math.round(n * 100) / 100).replace('.', ',');

  // Wie im Blatt „Eintragen“: Bekanntes sofort, die Liste ohne Suchtext schon vorab geholt
  let liste = kt.zwischen();
  let gezeigt = null;
  const adresseFuer = (text) => '/training/suche?d=' + d + '&q=' + encodeURIComponent(text);
  const laden = async () => {
    const nr = ++lauf, adresse = adresseFuer(suche.value);
    const zeigen = (html) => { if (html !== gezeigt) { treffer.innerHTML = html; gezeigt = html; } };
    const da = liste.alt(adresse);
    if (da !== null) zeigen(da);
    if (liste.frisch(adresse)) return;
    suche.parentElement.classList.add('laedt');
    try {
      const html = await liste.holen(adresse);
      if (nr === lauf) zeigen(html);
    } catch (e) { /* abgebrochen oder ohne Netz: die Liste bleibt */ }
    if (nr === lauf) suche.parentElement.classList.remove('laedt');
  };
  kt.spaeter(() => liste.holen(adresseFuer(''), true).catch(() => {}));

  const senden = async (adresse, felder) => {
    const daten = new FormData();
    Object.entries(felder).forEach(([k, v]) => daten.set(k, v));
    const antwort = await fetch(adresse, { method: 'POST', body: daten, headers: { 'X-Blatt': '1' } });
    const json = await antwort.json();
    if (!antwort.ok) throw new Error(json.fehler || 'Das hat nicht geklappt.');
    return json;
  };

  // Übung gewählt: an den Tag hängen (oder die alte tauschen), Blatt zu, Pop-up der Übung auf
  const uebungWaehlen = async (link) => {
    const tauschen = blatt.dataset.tauschen;
    try {
      const daten = tauschen
        ? await senden('/training/plan/tauschen', { alt: tauschen, uebung_id: link.dataset.uebung, d })
        : await senden('/training/plan/neu', { uebung_id: link.dataset.uebung, d });
      geaendert = true;
      blatt.close();
      if (daten.meldung) kt.melden(daten.meldung);
      await kt.pop(daten.pop);
    } catch (e) {
      kt.melden(e.message === 'Failed to fetch' ? 'Keine Verbindung. Bitte noch einmal versuchen.' : e.message);
    }
  };

  const blattOeffnen = async (tauschen) => {
    if (tauschen) blatt.dataset.tauschen = tauschen; else delete blatt.dataset.tauschen;
    titel.textContent = tauschen ? 'Übung tauschen' : 'Übung hinzufügen';
    neuForm.elements.tauschen.value = tauschen || '';
    blatt.showModal();
    await laden();
    if (!treffer.querySelector('.treffer')) suche.focus();
  };
  if (!neuForm.elements.tauschen) {
    const feld = document.createElement('input');
    feld.type = 'hidden';
    feld.name = 'tauschen';
    neuForm.append(feld);
  }

  // --- Pop-up einer Übung
  const formular = () => pop.querySelector('.satz-form');
  const knopfText = () => {
    const form = formular();
    if (!form || form.elements.satz_id.value) return;
    const n = form.elements.anzahl ? Math.max(1, parseInt(form.elements.anzahl.value, 10) || 1) : 1;
    form.querySelector('[data-speichern]').textContent = n > 1 ? n + ' Sätze speichern' : 'Satz speichern';
  };
  const waehlen = (form, name, wert) => {
    const feld = form.querySelector('input[name="' + name + '"][value="' + (wert || '') + '"]');
    if (feld) feld.checked = true;
  };

  // Scheiben-Rechner (Langhantel 20 kg): was je Seite drauf muss
  const SCHEIBEN = [25, 20, 15, 10, 5, 2.5, 1.25];
  const scheibenZeigen = () => {
    const ziel = pop.querySelector('[data-scheiben][data-stange]'), form = formular();
    if (!ziel || !form) return;
    const kg = zahl(form.elements.gewicht.value), stange = Number(ziel.dataset.stange);
    if (!(kg > stange)) { ziel.hidden = kg !== stange; ziel.textContent = 'Nur die Stange'; return; }
    let rest = (kg - stange) / 2;
    const drauf = [];
    SCHEIBEN.forEach((s) => { while (rest >= s - 0.001) { drauf.push(s); rest -= s; } });
    ziel.hidden = false;
    ziel.textContent = 'Je Seite: ' + drauf.map(komma).join(' + ') + (rest > 0.01 ? ' (geht nicht ganz auf)' : '');
  };
  const neuerInhalt = () => { knopfText(); scheibenZeigen(); };
  new MutationObserver(neuerInhalt).observe(pop, { childList: true });

  // Antippen eines Satzes: Werte ins Formular, Knopf wird „Satz ändern“
  const bearbeiten = (zeile) => {
    const form = formular();
    if (!form) return;
    pop.querySelectorAll('li.an').forEach((li) => li.classList.remove('an'));
    zeile.classList.add('an');
    const w = zeile.dataset;
    form.elements.satz_id.value = w.satz;
    if (form.elements.gewicht) {
      form.elements.gewicht.value = w.kg;
      form.elements.wiederholungen.value = w.wdh;
      form.elements.rir.value = w.rir;
      form.elements.anzahl.value = '1';
      form.elements.anzahl.closest('label').hidden = true;
      waehlen(form, 'art', w.art);
      waehlen(form, 'seite', w.seite);
    } else {
      form.elements.dauer_min.value = w.min;
      form.elements.strecke_km.value = w.km;
      if (form.elements.steigung_pct) form.elements.steigung_pct.value = w.steigung;
    }
    form.querySelector('[data-speichern]').textContent = 'Satz ' + zeile.querySelector('.nr').textContent + ' ändern';
    form.querySelector('[data-satz-neu]').hidden = false;
    scheibenZeigen();
  };
  const neuerSatz = () => {
    const form = formular();
    pop.querySelectorAll('li.an').forEach((li) => li.classList.remove('an'));
    form.elements.satz_id.value = '';
    if (form.elements.anzahl) form.elements.anzahl.closest('label').hidden = false;
    form.querySelector('[data-satz-neu]').hidden = true;
    knopfText();
  };

  // Untergrenzen; Gewicht, Strecke und Reserve dürfen leer sein („−“ darunter = leer, Reserve 0 gibt es)
  const UNTEN = { wiederholungen: 1, anzahl: 1, dauer_min: 0.5 };
  const LEER_UNTER = { gewicht: 0, strecke_km: 0, steigung_pct: 0, rir: -1 };
  document.addEventListener('click', (ev) => {
    if (ev.target.closest('[data-uebung-blatt]')) { blattOeffnen(); return; }
    const tausch = ev.target.closest('#pop [data-tauschen]');
    if (tausch) { blattOeffnen(tausch.dataset.tauschen); return; }
    const wahl = ev.target.closest('#uebung-treffer a.treffer');
    if (wahl) { ev.preventDefault(); uebungWaehlen(wahl); return; }
    // − und + neben den Zahlen
    const schritt = ev.target.closest('#pop [data-schritt]');
    if (schritt) {
      const feld = schritt.parentElement.querySelector('input');
      const um = zahl(schritt.dataset.schritt), jetzt = zahl(feld.value) || 0;
      if (feld.name in LEER_UNTER) {
        if (feld.value.trim() === '' && um < 0) return;
        const neu = jetzt + um;
        feld.value = um < 0 && neu <= LEER_UNTER[feld.name] ? '' : komma(Math.max(0, neu));
      } else {
        feld.value = komma(Math.max(UNTEN[feld.name] || 0, jetzt + um));
      }
      neuerInhalt();
      return;
    }
    // Aufwärmsatz antippen: Gewicht, Wdh. und Art ins Formular
    const warm = ev.target.closest('#pop [data-aufwaermen]');
    if (warm) {
      const form = formular();
      form.elements.gewicht.value = warm.dataset.kg;
      form.elements.wiederholungen.value = warm.dataset.wdh;
      waehlen(form, 'art', 'aufwaermen');
      pop.querySelectorAll('[data-aufwaermen].an').forEach((b) => b.classList.remove('an'));
      warm.classList.add('an');
      neuerInhalt();
      return;
    }
    if (ev.target.closest('#pop [data-satz-neu]')) { neuerSatz(); return; }
    const zeile = ev.target.closest('#pop li[data-satz]');
    if (zeile && !ev.target.closest('form')) bearbeiten(zeile);
  });
  pop.addEventListener('input', (ev) => {
    if (ev.target.name === 'anzahl') knopfText();
    if (ev.target.name === 'gewicht') scheibenZeigen();
  });

  suche.addEventListener('input', () => {
    clearTimeout(warten);
    if (liste.alt(adresseFuer(suche.value)) !== null) laden();
    else warten = setTimeout(laden, 150);
  });
  suche.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Enter') return;
    ev.preventDefault();
    const erster = treffer.querySelector('.treffer');
    if (erster) uebungWaehlen(erster);
  });
  $('#uebung-neu').addEventListener('toggle', (ev) => {
    if (ev.target.open) ev.target.querySelector('input[name=name]').focus();
  });

  const absenden = async (form, stelle) => {
    if (stelle) stelle.hidden = true;
    try {
      const antwort = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Blatt': '1' } });
      const daten = await antwort.json();
      if (antwort.ok) return daten;
      if (stelle) { stelle.textContent = daten.fehler || 'Das hat nicht geklappt.'; stelle.hidden = false; }
      else kt.melden(daten.fehler || 'Das hat nicht geklappt.');
    } catch (e) {
      if (stelle) { stelle.textContent = 'Keine Verbindung. Bitte noch einmal versuchen.'; stelle.hidden = false; }
      else kt.melden('Keine Verbindung. Bitte noch einmal versuchen.');
    }
    kt.laeuft(form, false);
    return null;
  };

  // Neue Übung anlegen: danach gleich ihr Pop-up
  neuForm.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const form = ev.target;
    if (form.dataset.laeuft) return;
    const daten = await absenden(form, form.querySelector('.fehler'));
    if (!daten) return;
    kt.laeuft(form, false);
    form.reset();
    liste = kt.zwischen();  // die neue Übung soll gleich in der Liste stehen
    $('#uebung-neu').open = false;
    geaendert = true;
    blatt.close();
    kt.melden(daten.meldung);
    kt.pop(daten.pop);
  });

  // Alles im Pop-up: speichern und löschen ohne Seitenwechsel, das Pop-up bekommt den neuen Inhalt
  pop.addEventListener('submit', async (ev) => {
    const form = ev.target;
    if (!form.matches('[data-training]')) return;
    ev.preventDefault();
    if (form.dataset.laeuft) return;
    const satzForm = form.classList.contains('satz-form');
    const kasten = pop.querySelector('.training-pop');
    const uebung = kasten && kasten.dataset.uebung;
    if (satzForm && kt.pauseVorbereiten) kt.pauseVorbereiten();
    const daten = await absenden(form, form.querySelector('.fehler'));
    if (!daten) return;
    geaendert = true;
    if (daten.zu) { pop.close(); return; }
    pop.innerHTML = daten.html;
    if (daten.meldung) kt.melden(daten.meldung);
    if (daten.weiter) { kt.pop(daten.weiter); return; }
    if (daten.pause && kt.pause) kt.pause.start(daten.pause, uebung);
  });
  pop.addEventListener('close', () => {
    if (geaendert) location.reload();
  });
  blatt.addEventListener('close', () => { delete blatt.dataset.tauschen; });
})();
