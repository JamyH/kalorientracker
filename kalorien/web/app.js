// Browser-Code. Die Seite geht auch ohne (Formulare sind echte Formulare), hiermit wird sie bequemer.
// Das Blatt „Eintragen“ hat seinen eigenen Code in blatt.js.
(function () {
  'use strict';
  const $ = (wahl) => document.querySelector(wahl);
  const kt = window.kt = {};
  // Vorab aufgebaute Seiten (Chrome, siehe /vorladen.json): erst etwas tun, wenn man sie wirklich öffnet
  const sobaldSichtbar = (fn) => {
    if (document.prerendering) document.addEventListener('prerenderingchange', fn, { once: true });
    else fn();
  };

  // --- Meldung (Toast): nach 4 s weg, und aus der Adresse nehmen (sonst kommt sie beim Neuladen wieder)
  const weg = (toast) => setTimeout(() => toast.remove(), 4000);
  const toast = $('.toast');
  if (toast) {
    sobaldSichtbar(() => {
      weg(toast);
      const adresse = new URL(location.href);
      adresse.searchParams.delete('m');
      adresse.searchParams.delete('f');
      history.replaceState(null, '', adresse);
    });
  }
  // `ort`: in einem offenen Pop-up muss die Meldung hinein, sonst liegt sie unter dem Pop-up
  kt.melden = (text, ort = document.querySelector('dialog[open]') || document.body) => {
    document.querySelectorAll('.toast').forEach((alt) => alt.remove());
    const neu = document.createElement('div');
    neu.className = 'toast';
    neu.setAttribute('role', 'status');
    neu.textContent = text;
    ort.prepend(neu);
    weg(neu);
  };

  // --- Zweimal tippen bei heiklen Knöpfen (Löschen); woanders hintippen nimmt es zurück
  let bereit = null;
  document.addEventListener('click', (ev) => {
    const knopf = ev.target.closest('[data-sicher]');
    if (bereit && bereit.knopf !== knopf) {
      bereit.knopf.replaceChildren(...bereit.inhalt);
      bereit.knopf.classList.remove('sicher');
      delete bereit.knopf.dataset.bereit;
      bereit = null;
    }
    if (!knopf || knopf.dataset.bereit) return;
    ev.preventDefault();
    bereit = { knopf, inhalt: [...knopf.childNodes] };
    knopf.dataset.bereit = '1';
    knopf.textContent = knopf.dataset.sicher;
    knopf.classList.add('sicher');
  });

  // --- Formulare nicht doppelt absenden, der Knopf zeigt, dass es läuft
  kt.laeuft = (form, an) => {
    const knopf = form.querySelector('button[type=submit], button:not([type])');
    if (an) form.dataset.laeuft = '1'; else delete form.dataset.laeuft;
    if (knopf) knopf.classList.toggle('laeuft', an);
  };
  document.addEventListener('submit', (ev) => {
    const form = ev.target;
    if (form.dataset.laeuft) { ev.preventDefault(); return; }
    kt.laeuft(form, true);
    setTimeout(() => kt.laeuft(form, false), 5000);
    kt.stelleMerken();
  });
  // „Zurück“ holt die Seite aus dem Zwischenspeicher: dort darf kein Knopf mehr „läuft“ zeigen
  window.addEventListener('pageshow', () => document.querySelectorAll('form[data-laeuft]').forEach((f) => kt.laeuft(f, false)));

  // --- Nach Eintragen/Löschen an derselben Stelle weiterlesen (die Seite lädt dabei neu)
  const tagFeld = $('#eintrag-form input[name=d]');
  kt.stelleMerken = () => {
    if (!tagFeld) return;
    try { sessionStorage.setItem('kt-stelle', JSON.stringify({ d: tagFeld.value, y: window.scrollY })); } catch (e) { /* egal */ }
  };
  sobaldSichtbar(() => {
    try {
      const stelle = JSON.parse(sessionStorage.getItem('kt-stelle') || 'null');
      sessionStorage.removeItem('kt-stelle');
      if (stelle && tagFeld && stelle.d === tagFeld.value) window.scrollTo(0, stelle.y);
    } catch (e) { /* egal */ }
  });

  // --- Menü unten: sofort umschalten, auch wenn die neue Seite übers Netz noch einen Moment braucht
  document.addEventListener('click', (ev) => {
    const punkt = ev.target.closest('.leiste a');
    if (!punkt || punkt.classList.contains('aktiv') || ev.defaultPrevented || ev.metaKey || ev.ctrlKey) return;
    document.querySelectorAll('.leiste a.aktiv').forEach((a) => a.classList.remove('aktiv'));
    punkt.classList.add('aktiv');
  });
  // Mit „Zurück“ kommt die Seite aus dem Zwischenspeicher: dort wieder den richtigen Punkt zeigen
  window.addEventListener('pageshow', (ev) => {
    if (!ev.persisted) return;
    document.querySelectorAll('.leiste a').forEach((a) => a.classList.toggle('aktiv', a.hasAttribute('aria-current')));
  });

  // --- Zwischenspeicher für nachgeladene Listen (Suche im Blatt): Bekanntes steht sofort da, frisch geholt
  // wird im Hintergrund. Eine neue Anfrage bricht die alte ab (spart am Handy Netz und Wartezeit).
  kt.zwischen = (frischMs = 30000) => {
    const speicher = new Map();
    let abbruch = null;
    return {
      alt: (adresse) => (speicher.has(adresse) ? speicher.get(adresse).html : null),
      frisch: (adresse) => speicher.has(adresse) && Date.now() - speicher.get(adresse).zeit < frischMs,
      holen: async (adresse, vorab = false) => {
        const strg = new AbortController();
        if (!vorab) { if (abbruch) abbruch.abort(); abbruch = strg; }
        const antwort = await fetch(adresse, { signal: strg.signal });
        if (!antwort.ok) throw new Error('Status ' + antwort.status);
        const html = await antwort.text();
        speicher.set(adresse, { html, zeit: Date.now() });
        return html;
      },
    };
  };
  // Erst wenn der Browser nichts anderes zu tun hat (die Seite soll zuerst fertig sein)
  kt.spaeter = (fn) => sobaldSichtbar(() => (window.requestIdleCallback || setTimeout)(fn, { timeout: 2000 }));

  // --- Einladungs-Link: beim Antippen ganz markieren, Knopf „Kopieren“
  document.addEventListener('focusin', (ev) => {
    if (ev.target.matches('[data-markieren]')) ev.target.select();
  });
  document.querySelectorAll('[data-kopieren]').forEach((knopf) => {
    if (!navigator.clipboard) return;
    knopf.hidden = false;
    knopf.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(document.getElementById(knopf.dataset.kopieren).value);
        kt.melden('Link kopiert');
      } catch (e) { kt.melden('Kopieren ging nicht. Bitte den Link antippen und selbst kopieren.'); }
    });
  });

  // --- Pop-up: Links mit data-pop holen nur den Inhalt und zeigen ihn als Blatt (ohne JS: eigene Seite)
  const popHolen = async (adresse) => {
    const antwort = await fetch(adresse + (adresse.includes('?') ? '&' : '?') + 'pop=1');
    if (!antwort.ok || antwort.redirected) throw new Error('nicht da');
    return antwort.text();
  };
  // Schon beim Aufsetzen des Fingers losladen: bis der Tipp fertig ist, ist der Inhalt oft schon da
  let vorab = null;
  document.addEventListener('pointerdown', (ev) => {
    const link = ev.target.closest('a[data-pop], a[data-vorab]');
    if (!link || !$('#pop') || (vorab && vorab.adresse === link.href)) return;
    vorab = { adresse: link.href, inhalt: popHolen(link.href), zeit: Date.now() };
    vorab.inhalt.catch(() => {});  // ein Fehler zählt erst beim Öffnen
  }, { passive: true });
  kt.pop = async (adresse) => {
    const pop = $('#pop');
    const passt = vorab && vorab.adresse === adresse && Date.now() - vorab.zeit < 10000;
    const inhalt = passt ? vorab.inhalt : popHolen(adresse);
    vorab = null;
    try {
      pop.innerHTML = await inhalt;
      if (!pop.open) pop.showModal();
    } catch (e) {
      location.href = adresse;
    }
  };
  document.addEventListener('click', (ev) => {
    const link = ev.target.closest('a[data-pop]');
    if (!link || !$('#pop')) return;
    ev.preventDefault();
    kt.pop(link.href);
  });
  // Kreuz im Blatt und Antippen neben dem Blatt schließen es
  document.addEventListener('click', (ev) => {
    const zu = ev.target.closest('[data-zu]');
    if (zu) zu.closest('dialog').close();
    else if (ev.target.matches('dialog.blatt')) ev.target.close();
  });

  // --- Sichtbare Höhe (über der Bildschirmtastatur) als CSS-Variable, damit das Blatt nie verdeckt wird
  const sicht = window.visualViewport;
  // Höchstens einmal je Bild und nur bei echter Änderung: jedes Setzen lässt den Browser die ganze Seite
  // neu durchrechnen, und beim Scrollen (Adressleiste ein/aus) kommen die Meldungen sehr oft.
  if (sicht) {
    let geplant = false, zuletzt = '';
    const messen = () => {
      geplant = false;
      const hoch = Math.round(sicht.height);
      const tastatur = Math.max(0, Math.round(window.innerHeight - sicht.height - sicht.offsetTop));
      if (hoch + '/' + tastatur === zuletzt) return;
      zuletzt = hoch + '/' + tastatur;
      const stil = document.documentElement.style;
      stil.setProperty('--sicht', hoch + 'px');
      stil.setProperty('--tastatur', tastatur + 'px');
    };
    const bald = () => { if (!geplant) { geplant = true; requestAnimationFrame(messen); } };
    sicht.addEventListener('resize', bald, { passive: true });
    sicht.addEventListener('scroll', bald, { passive: true });
    messen();
  }

  // --- Wischen zwischen den Tagen (nach rechts = Tag zurück)
  const zurueck = $('#tag-zurueck'), vor = $('#tag-vor');
  if (zurueck && vor) {
    let start = null;
    document.addEventListener('touchstart', (ev) => {
      const t = ev.touches[0];
      const rand = t.clientX < 24 || t.clientX > window.innerWidth - 24;  // dort wischt das Handy selbst (zurück)
      start = ev.touches.length === 1 && !rand && !document.querySelector('dialog[open]') && !ev.target.closest('input, .chips')
        ? { x: t.clientX, y: t.clientY, zeit: Date.now() } : null;
    }, { passive: true });
    document.addEventListener('touchend', (ev) => {
      if (!start) return;
      const t = ev.changedTouches[0], dx = t.clientX - start.x, dy = t.clientY - start.y;
      const schnell = Date.now() - start.zeit < 600;
      start = null;
      if (schnell && Math.abs(dx) > 70 && Math.abs(dy) < 45) location.href = (dx > 0 ? zurueck : vor).href;
    }, { passive: true });
  }

  // --- Neue Version auf dem Server: Seite lädt von selbst neu (nicht, während man etwas eingibt)
  const meine = document.body.dataset.version;
  const pruefen = async () => {
    if (document.hidden || document.querySelector('dialog[open]')) return;
    const feld = document.activeElement;
    if (feld && /^(INPUT|SELECT|TEXTAREA)$/.test(feld.tagName)) return;
    try {
      const antwort = await fetch('/version', { cache: 'no-store' });
      if (antwort.ok && (await antwort.text()) !== meine) location.reload();
    } catch (e) { /* offline: später wieder */ }
  };
  setInterval(pruefen, 60000);
  document.addEventListener('visibilitychange', pruefen);
})();
