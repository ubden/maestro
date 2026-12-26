// Etkin konsolda çalıştırılır. Aynı ölçüm Chromium önizlemesinde ve Pi'de kullanılır.
(async (sureMs = 12000) => {
  const holo = maestroCekirdek.holo;
  const ilk = holo.olcum();
  const bas = performance.now();
  const kademeler = [{ms:0, kademe:ilk.kademe}];
  const uzunKareler = [];
  const kaynak = new URL('hologram.js', document.baseURI);
  function uzunKaydet(kareler) {
    for (const kare of kareler) {
      if (kare.startTime < bas || kare.duration <= 50) continue;
      const betikler = kare.scripts.filter(betik => {
        if (!betik.sourceURL) return false;
        const url = new URL(betik.sourceURL, document.baseURI);
        return url.origin === kaynak.origin && url.pathname === kaynak.pathname;
      });
      if (betikler.length) uzunKareler.push({
        ms:kare.startTime-bas, kareMs:kare.duration, hologramBetikleriMs:betikler.map(b => b.duration)
      });
    }
  }
  if (!PerformanceObserver.supportedEntryTypes.includes('long-animation-frame'))
    throw new Error('Chromium uzun kare atfını desteklemiyor.');
  const gozlem = new PerformanceObserver(liste => uzunKaydet(liste.getEntries()));
  gozlem.observe({type:'long-animation-frame'});
  function kademeKaydet(kademe, ms) {
    if (kademe !== kademeler.at(-1).kademe) kademeler.push({ms, kademe});
  }
  const zamanlayici = setInterval(() => kademeKaydet(holo.olcum().kademe, performance.now()-bas), 250);
  try {
    await new Promise(bitir => setTimeout(bitir, sureMs));
    const son = holo.olcum(), ms = performance.now()-bas;
    kademeKaydet(son.kademe, ms);
    uzunKaydet(gozlem.takeRecords());
    return {bicim:ilk.bicim, kip:ilk.kip, kalite:ilk.kalite, ms, kare:son.kare-ilk.kare,
      fps:1000*(son.kare-ilk.kare)/ms, kademeler, uzunKareler, ortalama:son.ortalama, p95:son.p95};
  } finally {
    clearInterval(zamanlayici);
    gozlem.disconnect();
  }
})
