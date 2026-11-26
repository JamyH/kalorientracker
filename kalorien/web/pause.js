// Pausen-Uhr nach jedem Satz (startet training.js über kt.pause.start) und die laufende Trainings-Uhr.
// Die Uhr steht über dem Menü bzw. oben im offenen Pop-up, übersteht das Neuladen der Seite (Endzeit im
// Browser gemerkt) und meldet sich am Ende mit Vibration und Ton. Bei gesperrtem Handy kann eine Web-App
// das nicht sicher: dann sieht man es beim Entsperren.
(function () {
  'use strict';
  const kt = window.kt, leiste = document.getElementById('pause');
  if (!kt) return;

  // --- Trainings-Uhr („Läuft seit 0:42“): einmal je halbe Minute weiterzählen
  const uhren = document.querySelectorAll('time.uhr[data-seit]');
  const uhrText = (min) => (min >= 60 ? Math.floor(min / 60) + ':' + String(min % 60).padStart(2, '0') + ' h' : min + ' min');
  const uhrenStellen = () => uhren.forEach((t) => {
    const seit = Date.parse(t.dataset.seit);
    if (!Number.isNaN(seit)) t.textContent = uhrText(Math.max(0, Math.floor((Date.now() - seit) / 60000)));
  });
  if (uhren.length) setInterval(uhrenStellen, 30000);

  if (!leiste) return;
  const SCHLUESSEL = 'kt-pause';
  const rest = leiste.querySelector('[data-pause-rest]'), balken = leiste.querySelector('progress');
  let stand = null, takt = 0, ton = null, merkenSpaeter = 0;

  const lesen = () => { try { return JSON.parse(localStorage.getItem(SCHLUESSEL) || 'null'); } catch (e) { return null; } };
  const merken = () => {
    try {
      if (stand) localStorage.setItem(SCHLUESSEL, JSON.stringify(stand)); else localStorage.removeItem(SCHLUESSEL);
    } catch (e) { /* privates Fenster: die Uhr läuft trotzdem, nur nicht übers Neuladen */ }
  };
  const zeit = (s) => Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');

  // Im offenen Pop-up muss die Uhr hinein, sonst liegt sie unter dem Pop-up
  const platz = () => {
    const ort = document.querySelector('dialog[open]') || document.body;
    if (leiste.parentElement !== ort) ort.prepend(leiste);
    leiste.classList.toggle('im-blatt', ort !== document.body);
  };

  // Ton geht am Handy nur, wenn er beim Antippen vorbereitet wurde
  kt.pauseVorbereiten = () => {
    try {
      const Ton = window.AudioContext || window.webkitAudioContext;
      if (!ton && Ton) ton = new Ton();
      if (ton && ton.state === 'suspended') ton.resume();
    } catch (e) { /* ohne Ton */ }
  };
  const piep = () => {
    if (!ton) return;
    try {
      [0, 0.28, 0.56].forEach((nach) => {
        const osz = ton.createOscillator(), laut = ton.createGain(), t = ton.currentTime + nach;
        osz.frequency.value = 880;
        laut.gain.setValueAtTime(0.0001, t);
        laut.gain.exponentialRampToValueAtTime(0.3, t + 0.02);
        laut.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
        osz.connect(laut).connect(ton.destination);
        osz.start(t);
        osz.stop(t + 0.2);
      });
    } catch (e) { /* egal */ }
  };

  const stop = () => {
    clearInterval(takt);
    stand = null;
    merken();
    leiste.hidden = true;
    leiste.classList.remove('fertig');
  };
  const ticken = () => {
    if (!stand) return;
    platz();
    const s = Math.max(0, Math.ceil((stand.ende - Date.now()) / 1000));
    balken.max = stand.dauer;
    balken.value = stand.dauer - s;
    if (s > 0) { rest.textContent = zeit(s); return; }
    if (!stand.fertig) {
      stand.fertig = true;
      merken();
      leiste.classList.add('fertig');
      rest.textContent = 'Weiter!';
      if (navigator.vibrate) navigator.vibrate([250, 120, 250]);
      piep();
    }
    if (Date.now() - stand.ende > 8000) stop();
  };
  const laufen = () => {
    leiste.hidden = false;
    clearInterval(takt);
    takt = setInterval(ticken, 250);
    ticken();
  };

  kt.pause = {
    start: (sekunden, uebungId) => {
      stand = { ende: Date.now() + sekunden * 1000, dauer: sekunden, uebung: uebungId, fertig: false };
      merken();
      laufen();
    },
  };

  // −15 / +15 ändern die laufende Pause und merken sie als Pause dieser Übung
  leiste.addEventListener('click', (ev) => {
    if (ev.target.closest('[data-pause-fertig]')) { stop(); return; }
    const um = ev.target.closest('[data-pause-um]');
    if (!um || !stand) return;
    const sekunden = Number(um.dataset.pauseUm);
    const neu = Math.min(900, Math.max(15, stand.dauer + sekunden));
    stand.ende += (neu - stand.dauer) * 1000;
    stand.dauer = neu;
    stand.fertig = false;
    leiste.classList.remove('fertig');
    merken();
    ticken();
    clearTimeout(merkenSpaeter);
    const uebung = stand.uebung;
    merkenSpaeter = setTimeout(() => {
      const daten = new FormData();
      daten.set('uebung_id', uebung);
      daten.set('sekunden', neu);
      daten.set('still', '1');
      fetch('/training/uebung/pause', { method: 'POST', body: daten, headers: { 'X-Blatt': '1' } }).catch(() => {});
    }, 1200);
  });

  // Nach dem Neuladen (Pop-up zu) weiterlaufen lassen
  const alt = lesen();
  if (alt && alt.ende > Date.now() - 8000) { stand = alt; laufen(); }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) ticken(); });
})();
