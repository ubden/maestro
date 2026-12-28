// Bas konuş (2026-12-28; telefon ve tablet): mikrofon yalnız düğme basılıyken açıktır. Bırakınca söz yazıya çevrilir ve gönderilir;
// parmak yukarı kayarsa iptal olur; sistem araya girerse (arama, uygulama değişimi) söz kaybolmaz, yazı kutusuna konur.
// Sürekli dinleme zincirinden (konsol.js SES: ses algılayıcı, uyandırma sözü, uyku, takip penceresi) bağımsızdır: ses algılayıcı
// (birkaç MB) yüklenmez, her basış kendi mikrofon akışını ve kendi tanıma bağlantısını açar, bitince ikisini de kapatır.
// Bağlantı kurulana dek ses bellekte bekler ve kopan bağlantı baştan gönderilir: ilk hece ve zayıf ağda söz yitmez.

// BAS-KONUS-SAF-BAS (tarayıcıya bağımlı değil; node'da sınanır)
export const BK = {
  KISA_MS: 350,          // bundan kısa basış konuşma değildir: ipucu gösterilir
  IPTAL_PX: 72,          // parmak bu kadar yukarı kayınca bırakmak iptal eder
  ENCOK_MS: 120000,      // tek basışın üst sınırı; dolunca söz gönderilir
  KUYRUK_MS: 220,        // bırakınca mikrofon bu kadar daha açık kalır: son hece kesilmesin
  SON_MS: 6000,          // son döküm en çok bu kadar beklenir (yeni kısmi döküm süreyi yeniler); gelmezse eldeki yazı kutusuna konur
  PARCA: 1600,           // tanımaya giden parça: 100 ms (16 kHz)
  BEKLE: [300, 1000, 2500, 2500, 2500],   // kopan tanıma bağlantısı bu aralarla yeniden kurulur (ms); söz bellekte bekler
  RESUME_MS: 1500,       // iOS ses bağlamını uyandırmayı yanıtsız bırakabilir: bundan uzun beklenmez
};
// Mikrofonun hızından 16 kHz'e: aralıktaki örneklerin ortalaması. Durum çağrılar arasında taşınır (kesirli oranlarda kayma olmaz).
export function indirgeyici(hiz, hedef = 16000) {
  const oran = hiz / hedef;
  let top = 0, say = 0, yer = 0;
  return (f) => {
    const cikti = new Int16Array(Math.ceil((f.length + 1) / oran) + 1);
    let n = 0;
    for (let i = 0; i < f.length; i++) {
      top += f[i]; say++; yer++;
      if (yer < oran) continue;
      const v = Math.max(-1, Math.min(1, top / say)), o = v < 0 ? v * 32768 : v * 32767;
      while (yer >= oran) { cikti[n++] = o; yer -= oran; }   // yavaş mikrofonda (8 kHz) örnek yinelenir
      top = 0; say = 0;
    }
    return cikti.subarray(0, n);
  };
}
// Düğme bırakıldı: ne yapılacak. kare: mikrofondan ses geldi mi; kesildi: parmağı kullanıcı değil sistem kaldırdı.
export function birakKarari({ sure, kare, iptal, kesildi }) {
  if (iptal) return 'iptal';
  if (!kare) return sure < BK.KISA_MS ? 'kisa' : 'hazir';   // izin penceresi açıldı ya da mikrofon geç geldi: şimdi hazır
  if (sure < BK.KISA_MS) return 'kisa';
  return kesildi ? 'yaz' : 'gonder';
}
export function metinBirlestir(kesin, ara) { return [...kesin, ara].map((x) => String(x || '').trim()).filter(Boolean).join(' '); }
export function sureYazi(ms) { const s = Math.floor(ms / 1000); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
// BAS-KONUS-SAF-SON

const ISLEMCI = "registerProcessor('bas-konus',class extends AudioWorkletProcessor{process(g){const k=g[0]&&g[0][0];if(k)this.port.postMessage(k.slice());return true}})";
const ADRES = (token) => 'wss://api.elevenlabs.io/v1/speech-to-text/realtime?' + new URLSearchParams({ model_id: 'scribe_v3_live', token, audio_format: 'pcm_16000', language_code: 'tr', commit_strategy: 'manual' });
const b64 = (i16) => { const u = new Uint8Array(i16.buffer, i16.byteOffset, i16.byteLength); let x = ''; for (let i = 0; i < u.length; i += 8192) x += String.fromCharCode.apply(null, u.subarray(i, i + 8192)); return btoa(x); };

// d: { dugme, panel, acik(), engel(), basla(), basili(), bitti(), token(), mikId(), gonder(metin, bas, bit), yaziyaKoy(metin) }
export function basKonusKur(d) {
  const ic = (ad) => d.panel.querySelector('[data-bk="' + ad + '"]');
  const e = { durum: ic('durum'), sure: ic('sure'), metin: ic('metin'), ipucu: ic('ipucu') }, etiket = d.dugme.querySelector('.mik-yazi');
  const bosYazi = etiket ? etiket.textContent : '';
  let etkin = null, son = null, ipucuT = null, kayit = null, geciken = '';

  // ---------- görünüm ----------
  function goster(S, ad) {
    if (S !== son) return;                        // yeni basış başladıysa eskisi ekrana karışmaz
    clearTimeout(ipucuT);
    d.panel.hidden = !ad; d.panel.dataset.durum = ad || ''; d.dugme.dataset.bk = ad || '';
    d.dugme.setAttribute('aria-pressed', etkin === S ? 'true' : 'false');
    if (etiket) etiket.textContent = { hazirlik: 'Mikrofon açılıyor', dinliyor: 'Dinliyorum, bırakınca gider', iptal: 'Bırakın: iptal', yaziyor: 'Yazıya çevriliyor' }[ad] || bosYazi;
    if (!ad) return;
    e.durum.textContent = { hazirlik: 'Mikrofon açılıyor', dinliyor: 'Dinliyorum', iptal: 'İptal edilecek', yaziyor: 'Yazıya çevriliyor' }[ad];
    e.ipucu.textContent = { hazirlik: 'Bir an, hazır olunca titreşir', dinliyor: 'Bırakınca gönderilir · iptal için yukarı kaydırın', iptal: 'Göndermek için parmağınızı geri indirin', yaziyor: '' }[ad];
    dokum(S);
  }
  function dokum(S) { if (S === son) { e.metin.textContent = metinBirlestir(S.kesin, S.ara); e.sure.textContent = sureYazi((S.bit || performance.now()) - S.bas); } }
  function ipucu(metin, ms = 3200) {
    if (etkin || (son && !son.bitti)) { geciken = 'Önceki söz: ' + metin; return; }   // yeni söz sürüyor: uyarı o bitince görünür
    const ek = geciken; geciken = '';
    if (ek) ms = Math.max(ms, 6000);
    clearTimeout(ipucuT); son = null;
    d.panel.dataset.durum = 'ipucu'; d.panel.hidden = false; d.dugme.dataset.bk = ''; d.dugme.setAttribute('aria-pressed', 'false');
    if (etiket) etiket.textContent = bosYazi;
    e.durum.textContent = metin; e.sure.textContent = ''; e.metin.textContent = ''; e.ipucu.textContent = ek;
    ipucuT = setTimeout(() => { d.panel.hidden = true; }, ms);
  }
  function gecikenGoster() { if (geciken && !etkin && !(son && !son.bitti)) { const m = geciken; geciken = ''; ipucu(m, 6000); } }
  const titret = (ms) => { try { navigator.vibrate && navigator.vibrate(ms); } catch {} };

  // ---------- mikrofon ----------
  function kare(S, f, hiz) {
    if (S.mikKapali) return;
    if (!S.kare) { S.kare = true; if (etkin === S) { titret(18); goster(S, S.iptal ? 'iptal' : 'dinliyor'); } }
    if (S.hiz !== hiz) { S.hiz = hiz; S.indir = indirgeyici(hiz); }
    let top = 0; for (let i = 0; i < f.length; i += 4) top += f[i] * f[i];
    S.seviye = Math.max(S.seviye, Math.min(1, Math.sqrt(top / (f.length / 4 || 1)) * 9));
    for (const o of S.indir(f)) {
      S.tampon[S.dolu++] = o;
      if (S.dolu < BK.PARCA) continue;
      S.parcalar.push(S.tampon); S.tampon = new Int16Array(BK.PARCA); S.dolu = 0;
      if (S === son) d.dugme.style.setProperty('--bk-sev', S.seviye.toFixed(2));
      S.tepe = Math.max(S.tepe, S.seviye); S.seviye = 0;
      akit(S);
    }
  }
  async function mikAc(S) {
    const temel = { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true }, id = d.mikId();
    if (navigator.audioSession) { try { navigator.audioSession.type = 'play-and-record'; } catch {} }
    if (!navigator.mediaDevices?.getUserMedia) throw Object.assign(new Error('bu tarayıcı mikrofonu açamıyor'), { name: 'Yok' });
    let akim;
    try { akim = await navigator.mediaDevices.getUserMedia({ audio: id ? { ...temel, deviceId: { exact: id } } : temel }); }
    catch (h) { if (!id || h.name === 'NotAllowedError') throw h; akim = await navigator.mediaDevices.getUserMedia({ audio: temel }); }   // seçili aygıt çıkarılmış
    S.akim = akim;
    if (S.mikKapali) { mikKapat(S); if (S.karar === 'hazir') ipucu('Mikrofon hazır. Basılı tutup konuşun', 4500); return; }
    const iz = akim.getAudioTracks()[0];
    if (window.MediaStreamTrackProcessor) {        // Chrome: ses bağlamı gerekmez, sayfaya ilk dokunuş bu basış olsa da ses akar
      const okur = new window.MediaStreamTrackProcessor({ track: iz }).readable.getReader();
      (async () => {
        for (;;) {
          const { value: v, done } = await okur.read();
          if (done) return;
          const f = new Float32Array(v.numberOfFrames), hiz = v.sampleRate;
          v.copyTo(f, { planeIndex: 0, format: 'f32-planar' }); v.close();
          kare(S, f, hiz);
        }
      })().catch((h) => { if (!S.mikKapali) hata(S, h.message); });
      return;
    }
    if (!kayit) { const ctx = new (window.AudioContext || window.webkitAudioContext)(); kayit = { ctx, hazir: ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([ISLEMCI], { type: 'text/javascript' }))) }; }
    const { ctx, hazir } = kayit;
    try { await hazir; await Promise.race([ctx.resume(), new Promise((t) => setTimeout(t, BK.RESUME_MS))]); } catch (h) { kayit = null; throw h; }
    if (S.mikKapali) { if (!etkin) ctx.suspend().catch(() => {}); return; }
    const kaynak = ctx.createMediaStreamSource(akim), dugum = new AudioWorkletNode(ctx, 'bas-konus'), sessiz = ctx.createGain();
    sessiz.gain.value = 0; kaynak.connect(dugum).connect(sessiz).connect(ctx.destination);
    dugum.port.onmessage = (o) => kare(S, o.data, ctx.sampleRate);
    S.coz = () => { dugum.port.onmessage = null; kaynak.disconnect(); dugum.disconnect(); sessiz.disconnect(); if (!etkin || etkin === S) ctx.suspend().catch(() => {}); };
  }
  function mikKapat(S) {
    S.mikKapali = true;
    try { S.coz && S.coz(); } catch {}
    S.coz = null;
    if (S.akim) S.akim.getTracks().forEach((t) => t.stop());
    S.akim = null;
    if (S === son) d.dugme.style.removeProperty('--bk-sev');
    if (navigator.audioSession && (!etkin || etkin === S)) { try { navigator.audioSession.type = 'playback'; } catch {} }   // yanıt kulaklıktan değil hoparlörden
  }

  // ---------- konuşma tanıma ----------
  function akit(S) {
    const w = S.ws;
    if (!w || w.readyState !== 1) return;
    const yolla = (ses, kesinle) => w.send(JSON.stringify({ message_type: 'input_audio_chunk', audio_base_64: b64(ses), commit: kesinle, sample_rate: 16000 }));
    while (S.giden < S.parcalar.length) yolla(S.parcalar[S.giden++], false);
    if (S.kapandi && S.kesinleyen !== w) { S.kesinleyen = w; yolla(new Int16Array(BK.PARCA), true); }
  }
  async function baglan(S) {
    if (S.bitti) return;
    const no = ++S.baglanti;
    try {
      const token = await d.token();
      if (S.bitti || no !== S.baglanti) return;
      const w = S.ws = new WebSocket(ADRES(token));
      w.onopen = () => { S.giden = S.kesinParca; akit(S); };
      w.onmessage = (o) => { try { olay(S, w, JSON.parse(o.data)); } catch (h) { console.error(h); } };
      w.onclose = () => { if (S.ws === w && !S.bitti) yeniden(S, 'bağlantı koptu'); };
    } catch (h) { if (no === S.baglanti) yeniden(S, h.message); }
  }
  function wsKapat(S) { const w = S.ws; S.ws = null; try { w && w.close(); } catch {} }
  function yeniden(S, neden) {
    if (S.bitti) return;
    wsKapat(S);
    if (S.deneme >= BK.BEKLE.length) return hata(S, neden);
    if (S.ara) S.eskiAra = S.ara;                  // yeniden kurulamazsa duyulan kısım yazı kutusuna gider
    S.ara = ''; S.baglanT = setTimeout(() => baglan(S), BK.BEKLE[S.deneme++]);
  }
  function olay(S, w, m) {
    if (S.bitti || S.ws !== w) return;
    const tur = m.message_type || '';
    if (tur === 'partial_transcript') { S.ara = m.text || ''; if (S.kapandi) sonBekle(S); else S.deneme = 0; dokum(S); }   // bırakınca deneme sayısı sınırlıdır: sürekli hata veren servis sözü askıda bırakmaz
    else if (tur === 'committed_transcript') {     // uzun basışta servis ara ara kendisi de kesinleştirir: hepsi birikir
      S.kesin.push(m.text || ''); S.ara = S.eskiAra = ''; S.deneme = 0; S.kesinParca = S.giden; dokum(S);
      if (S.kesinleyen === w) sonuc(S);
    } else if (/error/i.test(tur) || m.error) {
      const metin = m.error || m.message || tur;
      if (S.kapandi && /insufficient_audio|commit_throttled/i.test(tur)) return sonuc(S);   // kesinleştirilecek ses kalmamış: eldekiyle bitir
      yeniden(S, metin);
    }
  }
  function kapat(S) { S.bitti = true; clearTimeout(S.sonT); clearTimeout(S.baglanT); clearInterval(S.saat); clearTimeout(S.kisaT); mikKapat(S); wsKapat(S); if (etkin === S) etkin = null; S.parcalar = []; }
  function hata(S, neden) {
    if (S.bitti) return;
    const metin = metinBirlestir(S.kesin, S.ara || S.eskiAra);
    kapat(S); d.bitti();
    if (metin) d.yaziyaKoy(metin);
    ipucu(metin ? 'Tanıma kesildi; duyduğum kısım yazı kutusunda' : 'Konuşma tanınamadı: ' + neden, 5000);
  }
  // Son döküm gelmedi: eldeki söz yarım olabilir, kendiliğinden gönderilmez ("Ali'ye teklifi gönder…" diye başlayan cümlenin sonu eksikse iş yanlış yapılır).
  function sonBekle(S) {
    clearTimeout(S.sonT);
    S.sonT = setTimeout(() => { if (S.karar === 'gonder') { S.karar = 'yaz'; S.gec = true; } sonuc(S); }, BK.SON_MS);
  }
  async function sonuc(S) {
    if (S.bitti) return;
    if (S.karar === 'gonder' && (S.ara || S.eskiAra)) S.karar = 'yaz';   // kesinleşmemiş döküm yarım olabilir: komut olarak gitmez
    const metin = metinBirlestir(S.kesin, S.ara || S.eskiAra), tepe = S.tepe, buydu = S === son;
    kapat(S);
    if (!metin) { d.bitti(); ipucu(S.gec ? 'Bağlantı yavaş; sözünüz yazıya çevrilemedi' : tepe > 0.0001 ? 'Sözünüzü anlayamadım, bir daha söyler misiniz?' : 'Mikrofondan ses gelmedi'); return; }
    if (S.karar === 'yaz') { d.bitti(); d.yaziyaKoy(metin); ipucu(S.gec ? 'Bağlantı yavaş; duyduğum kısım yazı kutusunda' : 'Söz yarım kaldı; yazı kutusuna koydum', 5000); return; }
    if (buydu) goster(S, '');
    if (await d.gonder(metin, S.bas, S.bit)) { titret(10); return gecikenGoster(); }
    d.bitti(); d.yaziyaKoy(metin); ipucu('Gönderilemedi; sözünüz yazı kutusunda');
  }

  // ---------- basma ve bırakma ----------
  function bas(y) {
    if (etkin || !d.acik()) return;
    const engel = d.engel();
    if (engel) return ipucu(engel);
    const S = etkin = son = { bas: performance.now(), bit: 0, y, iptal: false, karar: '', kare: false, hiz: 0, indir: null, tampon: new Int16Array(BK.PARCA), dolu: 0, parcalar: [], giden: 0,
      kesinParca: 0, seviye: 0, tepe: 0, kesin: [], ara: '', eskiAra: '', gec: false, basildi: false, ws: null, baglanti: 0, deneme: 0, kapandi: false, kesinleyen: null, mikKapali: false, bitti: false, akim: null, coz: null };
    d.basla();
    goster(S, 'hazirlik');
    S.kisaT = setTimeout(() => { if (etkin === S) { S.basildi = true; d.basili(); } }, BK.KISA_MS);
    S.saat = setInterval(() => { dokum(S); if (performance.now() - S.bas > BK.ENCOK_MS) birak(false); }, 250);
    baglan(S);
    mikAc(S).catch((h) => {
      if (S.bitti && S.karar !== 'hazir') return;
      kapat(S); d.bitti();
      ipucu(h.name === 'NotAllowedError' ? 'Mikrofon izni yok: tarayıcının site ayarlarından izin verin' : h.name === 'NotFoundError' ? 'Mikrofon bulunamadı' : 'Mikrofon açılamadı: ' + h.message, 6000);
    });
  }
  function kaydir(y) {
    const S = etkin;
    if (!S || S.y == null) return;
    const iptal = S.y - y > BK.IPTAL_PX;
    if (iptal !== S.iptal) { S.iptal = iptal; titret(8); goster(S, iptal ? 'iptal' : S.kare ? 'dinliyor' : 'hazirlik'); }
  }
  function birak(kesildi) {
    const S = etkin;
    if (!S) return;
    etkin = null; S.bit = performance.now(); clearInterval(S.saat); clearTimeout(S.kisaT);
    S.karar = birakKarari({ sure: S.bit - S.bas, kare: S.kare, iptal: S.iptal, kesildi });
    if (S.karar === 'gonder' && !S.basildi) d.basili();   // zamanlayıcı bırakmadan geç kaldı: söz etkin uçtan gitsin
    if (S.karar === 'gonder' || S.karar === 'yaz') {
      goster(S, 'yaziyor');
      setTimeout(() => {
        if (S.bitti) return;
        if (S.dolu) S.parcalar.push(S.tampon.slice(0, S.dolu));
        mikKapat(S); S.kapandi = true; akit(S);
        sonBekle(S);
      }, kesildi ? 0 : BK.KUYRUK_MS);
      return;
    }
    if (S.karar === 'hazir') {                    // izin penceresi: yanıtı bekle, sonra kapat (izin alındıysa söyle); akış geldiyse hemen kapanır
      const geldi = !!S.akim;
      kapat(S); d.bitti();
      return ipucu(geldi ? 'Mikrofon hazır. Basılı tutup konuşun' : 'Mikrofon açılıyor; izin sorulursa onaylayın', 4500);
    }
    kapat(S); d.bitti();
    ipucu(S.karar === 'iptal' ? 'İptal edildi' : 'Konuşurken basılı tutun, bitince bırakın');
  }

  const b = d.dugme;
  b.addEventListener('touchstart', (o) => { if (d.acik()) o.preventDefault(); }, { passive: false });   // uzun basma menüsü, metin seçimi ve klavyenin kapanması yok
  b.addEventListener('mousedown', (o) => { if (d.acik()) o.preventDefault(); });
  b.addEventListener('contextmenu', (o) => { if (d.acik()) o.preventDefault(); });
  b.addEventListener('pointerdown', (o) => {
    if (!d.acik() || etkin || o.button > 0) return;
    try { b.setPointerCapture(o.pointerId); } catch {}
    b.dataset.parmak = String(o.pointerId); bas(o.clientY);
  });
  const benim = (o) => b.dataset.parmak === String(o.pointerId);
  b.addEventListener('pointermove', (o) => { if (benim(o)) kaydir(o.clientY); });
  b.addEventListener('pointerup', (o) => { if (benim(o)) { delete b.dataset.parmak; birak(false); } });
  b.addEventListener('pointercancel', (o) => { if (benim(o)) { delete b.dataset.parmak; birak(true); } });
  b.addEventListener('keydown', (o) => { if (d.acik() && (o.key === ' ' || o.key === 'Enter')) { o.preventDefault(); if (!o.repeat) bas(null); } });
  b.addEventListener('keyup', (o) => { if (d.acik() && (o.key === ' ' || o.key === 'Enter')) { o.preventDefault(); birak(false); } });
  b.addEventListener('blur', () => { if (etkin && etkin.y == null) birak(true); });
  // Ekran okuyucu basılı tutamaz: parmaksız tıklama başlatır, ikincisi bitirir. Betikle tıklama (click()) mikrofon açmaz.
  b.addEventListener('click', (o) => { if (d.acik() && o.isTrusted && o.detail === 0) { if (etkin) birak(false); else bas(null); } });
  document.addEventListener('visibilitychange', () => { if (document.hidden) birak(true); });
  addEventListener('pagehide', () => birak(true));
  return { ipucu, basili: () => !!etkin, suruyor: () => !!(son && !son.bitti), vazgec: () => { if (etkin) { etkin.iptal = true; birak(false); } } };
}
