// Foto zu einer Mahlzeit: Knöpfe mit data-foto (Mahlzeit) und data-d (Tag) öffnen Kamera oder Galerie
// (mit data-ziel geht es an diese Adresse statt an /foto, z. B. den Upload-Link vom Konnektor).
// Das Bild wird hier verkleinert (längste Seite 1280 px, JPEG; dabei fallen Exif und Ort weg),
// dann an /foto geschickt. Danach lädt die Seite neu und zeigt es im Kopf der Mahlzeit.
(function () {
  'use strict';
  const GROESSE = 1280;
  let feld = null, ziel = null;

  const melden = (text) => window.kt && window.kt.melden(text);

  const wahlFeld = () => {
    if (feld) return feld;
    feld = document.createElement('input');
    feld.type = 'file';
    feld.accept = 'image/*';
    feld.hidden = true;
    document.body.append(feld);
    feld.addEventListener('change', () => {
      const datei = feld.files && feld.files[0];
      feld.value = '';
      if (datei && ziel) senden(datei, ziel);
    });
    return feld;
  };

  document.addEventListener('click', (ev) => {
    const knopf = ev.target.closest('[data-foto]');
    if (!knopf) return;
    ev.preventDefault();
    // data-ziel: andere Adresse zum Hochladen (Upload-Link aus dem Claude-Konnektor), sonst /foto
    ziel = { mahlzeit: knopf.dataset.foto, d: knopf.dataset.d, url: knopf.dataset.ziel || '/foto' };
    const pop = knopf.closest('dialog');
    if (pop) pop.close();
    wahlFeld().click();
  });

  const lesen = async (datei) => {
    try { return await createImageBitmap(datei, { imageOrientation: 'from-image' }); }
    catch (e) { return createImageBitmap(datei); }
  };

  const verkleinern = async (datei) => {
    const bild = await lesen(datei);
    const faktor = Math.min(1, GROESSE / Math.max(bild.width, bild.height));
    const leinwand = document.createElement('canvas');
    leinwand.width = Math.round(bild.width * faktor);
    leinwand.height = Math.round(bild.height * faktor);
    leinwand.getContext('2d').drawImage(bild, 0, 0, leinwand.width, leinwand.height);
    if (bild.close) bild.close();
    return new Promise((ok, nein) => leinwand.toBlob((b) => (b ? ok(b) : nein(new Error('leer'))), 'image/jpeg', 0.82));
  };

  async function senden(datei, z) {
    melden('Foto wird gespeichert …');
    let klein;
    try { klein = await verkleinern(datei); } catch (e) {
      melden('Das Foto ließ sich nicht lesen. Bitte ein anderes nehmen.');
      return;
    }
    const daten = new FormData();
    daten.append('d', z.d);
    daten.append('mahlzeit', z.mahlzeit);
    daten.append('bild', klein, 'foto.jpg');
    let antwort = null;
    try {
      antwort = await fetch(z.url, { method: 'POST', body: daten, headers: { 'x-blatt': '1' } });
      const json = await antwort.json();
      if (json.weiter) {
        if (window.kt && window.kt.stelleMerken) window.kt.stelleMerken();
        location.href = json.weiter;
        return;
      }
      melden(json.fehler || 'Speichern ging nicht. Bitte noch einmal.');
    } catch (e) {
      // keine JSON-Antwort: meist abgemeldet (Weiterleitung zur Anmeldung) oder offline
      if (antwort && antwort.redirected) location.href = antwort.url;
      else melden('Speichern ging nicht. Bitte noch einmal.');
    }
  }
})();
