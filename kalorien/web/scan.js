// Barcode-Scanner im Blatt „Eintragen“: Kamera öffnen, Strichcode lesen, an app.js übergeben (window.ktBarcode).
// Android/Chrome liest selbst (BarcodeDetector). Wo das fehlt (iPhone, Windows), wird die mitgelieferte
// Bibliothek ZXing nachgeladen (liegt auf unserem Server, nichts kommt von fremden Seiten).
// Gelesen wird in einer eigenen Schleife: Bild für Bild der Ausschnitt, den man im Kästchen sieht
// (ZXing hängt sich so nicht selbst ans Video, das lief am iPhone nicht). Die Kamera geht nur über https.
(function () {
  'use strict';
  const knopf = document.querySelector('#scan-knopf');
  const blatt = document.querySelector('#blatt');
  if (!knopf || !blatt) return;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;  // Knopf bleibt versteckt
  knopf.hidden = false;

  const feld = document.querySelector('#scan');
  const bild = document.querySelector('#scan-bild');
  const meldung = document.querySelector('#scan-meldung');
  const FORMATE = ['ean_13', 'ean_8', 'upc_a', 'upc_e'];
  const leinwand = document.createElement('canvas');
  const pinsel = leinwand.getContext('2d', { willReadFrequently: true });
  let strom = null, takt = 0, fertig = false, sitzung = 0;

  const stopp = () => {
    sitzung++;  // eine noch laufende Leserunde merkt daran, dass sie aufhören soll
    clearTimeout(takt);
    takt = 0;
    if (strom) { strom.getTracks().forEach((spur) => spur.stop()); strom = null; }
    bild.srcObject = null;
    feld.hidden = true;
    knopf.hidden = false;
  };

  const zeigeFehler = (text) => {
    const stelle = document.querySelector('#blatt-fehler');
    stelle.textContent = text;
    stelle.hidden = false;
  };

  const gelesen = (code) => {
    if (fertig || !/^\d{8,14}$/.test(code)) return false;
    fertig = true;
    if (navigator.vibrate) navigator.vibrate(60);
    stopp();
    window.ktBarcode(code);
    return true;
  };

  // Das Video ist im Kästchen beschnitten (object-fit: cover). Gelesen wird genau das Sichtbare,
  // ab und zu das ganze Bild, auf höchstens `groesse` Pixel verkleinert.
  const ausschnitt = (ganz, groesse) => {
    const vb = bild.videoWidth, vh = bild.videoHeight;
    let sx = 0, sy = 0, sb = vb, sh = vh;
    if (!ganz && bild.clientWidth && bild.clientHeight) {
      const seite = bild.clientWidth / bild.clientHeight;
      if (vb / vh > seite) { sb = vh * seite; sx = (vb - sb) / 2; } else { sh = vb / seite; sy = (vh - sh) / 2; }
    }
    const mass = Math.min(1, groesse / Math.max(sb, sh));
    leinwand.width = Math.round(sb * mass);
    leinwand.height = Math.round(sh * mass);
    pinsel.drawImage(bild, sx, sy, sb, sh, 0, 0, leinwand.width, leinwand.height);
    return leinwand;
  };

  const zxingLaden = () => new Promise((gut, schlecht) => {
    if (window.ZXing) { gut(); return; }
    const skript = document.createElement('script');
    skript.src = '/zxing.min.js?v=' + document.body.dataset.version;
    skript.onload = gut;
    skript.onerror = () => schlecht(new Error('laden'));
    document.head.appendChild(skript);
  });

  // Gibt eine Funktion zurück: bekommt `hole(groesse)` für ein Bild, liefert die Ziffern (oder null)
  const leserEingebaut = async () => {
    if (!('BarcodeDetector' in window)) return null;
    try {
      const kann = await window.BarcodeDetector.getSupportedFormats();
      if (!kann.includes('ean_13')) return null;
      const detektor = new window.BarcodeDetector({ formats: FORMATE.filter((f) => kann.includes(f)) });
      return async (hole) => {
        const codes = await detektor.detect(hole(1280));
        return codes.length ? codes[0].rawValue : null;
      };
    } catch (e) {
      return null;
    }
  };

  const leserZxing = async () => {
    await zxingLaden();
    const Z = window.ZXing;
    const hinweise = new Map([
      [Z.DecodeHintType.POSSIBLE_FORMATS, [Z.BarcodeFormat.EAN_13, Z.BarcodeFormat.EAN_8, Z.BarcodeFormat.UPC_A, Z.BarcodeFormat.UPC_E]],
      [Z.DecodeHintType.TRY_HARDER, true],  // mehr Zeilen absuchen, auch gedreht
    ]);
    const leser = new Z.MultiFormatReader();
    const versuch = (quelle) => {
      try {
        const karte = new Z.BinaryBitmap(new Z.HybridBinarizer(new Z.HTMLCanvasElementLuminanceSource(quelle)));
        return leser.decode(karte, hinweise).getText();
      } catch (e) {
        return null;  // in diesem Bild nichts gefunden
      }
    };
    // ZXing verträgt Unschärfe schlecht; verkleinert klappt es mit unscharfen Handybildern deutlich öfter
    return async (hole) => versuch(hole(1280)) || versuch(hole(640));
  };

  const schleife = (lesen) => {
    const meine = sitzung, beginn = Date.now();
    // Bei unscharfem Bild liest ZXing manchmal eine falsche Nummer, auch mehrmals. Genommen wird eine Nummer
    // erst nach dem dritten Mal und nur, wenn andere Nummern höchstens halb so oft kamen.
    const gesehen = new Map();
    const sicher = (code) => {
      const mal = (gesehen.get(code) || 0) + 1;
      gesehen.set(code, mal);
      let andere = 0;
      gesehen.forEach((n, c) => { if (c !== code) andere += n; });
      return mal >= 3 && andere * 2 <= mal;
    };
    let runde = 0;
    const schritt = async () => {
      if (meine !== sitzung || fertig) return;
      if (bild.readyState >= 2 && bild.videoWidth) {
        runde++;
        let code = null;
        const ganz = runde % 4 === 0;
        try { code = await lesen((groesse) => ausschnitt(ganz, groesse)); } catch (e) { /* Bild noch nicht bereit */ }
        if (meine !== sitzung) return;
        if (code && sicher(code) && gelesen(code)) return;
        if (Date.now() - beginn > 7000) meldung.textContent = 'Etwas weiter weg halten (ca. 20 cm), bis es scharf ist';
      }
      takt = setTimeout(schritt, 120);
    };
    schritt();
  };

  knopf.addEventListener('click', async () => {
    fertig = false;
    meldung.textContent = 'Kamera startet …';
    feld.hidden = false;
    knopf.hidden = true;
    try {
      // Ohne Größenwunsch liefern viele Handys nur 640×480, da sind Strichcodes zu unscharf
      strom = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
    } catch (e) {
      stopp();
      zeigeFehler(e && e.name === 'NotAllowedError'
        ? 'Kamera nicht erlaubt. Bitte im Browser für diese Seite freigeben.'
        : 'Keine Kamera gefunden. Die Nummer unter dem Strichcode ins Suchfeld tippen geht auch.');
      return;
    }
    const spur = strom.getVideoTracks()[0];
    try {  // Dauer-Fokus, wo das Handy es anbietet (Android); das iPhone macht es von selbst
      const kann = spur.getCapabilities ? spur.getCapabilities() : {};
      if (kann.focusMode && kann.focusMode.includes('continuous')) await spur.applyConstraints({ advanced: [{ focusMode: 'continuous' }] });
    } catch (e) { /* dann eben ohne */ }
    bild.srcObject = strom;
    try { await bild.play(); } catch (e) { /* startet mit autoplay von selbst */ }
    meldung.textContent = 'Strichcode auf die Linie halten';
    try {
      const lesen = (await leserEingebaut()) || (await leserZxing());
      if (strom) schleife(lesen);
    } catch (e) {
      stopp();
      zeigeFehler('Der Scanner ließ sich nicht starten. Die Nummer unter dem Strichcode ins Suchfeld tippen geht auch.');
    }
  });

  document.querySelector('#scan-stopp').addEventListener('click', stopp);
  blatt.addEventListener('close', stopp);
  document.addEventListener('visibilitychange', () => { if (document.hidden && strom) stopp(); });
})();
