// ekart.js — Maestro eylem kartları (etkileşimli sohbet 2. aşama; 2026-12-14). Kart istemcisi: 2A iskelesi + 2B (secim, oneri,
// bekle çizicileri; yanıt isteği; ekle-güncelle ve uzlaştırma) + 2D (taslak). Bu dosya yalnız kart istemcisinindir.
// Sunucu olayları konsol.js'ten 'maestro-ekart' CustomEvent'iyle gelir (masa penceresinde hiç gelmez); detail:
//   {t: 'ekart', k, gecmis}          kartın oluşturulması (panel geçmişine yazılır; sayfa yenilenince geçmişle yeniden gelir)
//   {t: 'ekart', g: 1, k, gecmis}    durum güncellemesi (geçmişe yazılmaz)
//   {t: 'ekart_liste', kartlar, b}   yetkili liste (bağlanışta ve sıfırlamada); b: bu sekmenin bağlantı kimliği
// k: {id: 'K-12', an, tur, durum: acik|yanitlandi|gecti|sure_doldu|kapatildi|oturum|iptal, zaman, bitis, icerik, yanit: {s, zaman, kaynak} | null}
// Yanıt: POST /api/kart/yanit, başlık X-Maestro-Posta: 1 (posta Gönder'in kapısı), gövde {id, an, s: [sıra (1'den)], e: [görünen metin],
// b, sesli, tts_model?}. `e`: tıklanan seçeneklerin sahibine ÇİZİLEN metinleri (s ile aynı sırada; çizimin kullandığı kayıttan, DOM'dan
// değil); panel kayıttakiyle karşılaştırır, uymazsa 409 {durum: "uyusmuyor"} (kart açık kalır). Söz metnini yine panel kayıttan kurar.
// İyimser güncelleme yok: kartın durumu yalnız sunucunun `ekart` olayıyla (ya da 409 yanıtının bildirdiği durumla) değişir.
// Kart metni modelin (taslakta panelin POSTA kaydının) yazdığı veridir: yalnız textContent; bağlantı yalnız https (yeni sekmede, noopener
// noreferrer; alan adı görünür, ASCII dışı / punycode alan adında uyarı), görsel yalnız panelin gelen/<ad>.png|jpg|webp ucu.
// Sayfadaki başka bir betik `maestro-ekart` olayı üretebilir ya da window.maestroEkart'a çizici ekleyebilir: yerleşik türlerin çizicileri
// donmuştur (dış çizici yalnız bilinmeyen türde, kaydın kopyasıyla çağrılır), yanıt işlevi dışarı açılmaz, dışarı yalnız kopya verilir.
// Taslak kartında gönderen düğme YOKTUR: "Önizle ve gönder" yalnız posta penceresini öne alır (gönderim oradaki iki aşamalı Gönder);
// "Düzenle" yalnız giriş kutusunu doldurur, göndermez.
const MASA = typeof document !== 'undefined' && !!document.documentElement && document.documentElement.dataset.masa === '1';
const KIMLIK = /^K-[1-9][0-9]{0,8}$/;
export const TUR_AD = { secim: 'Maestro soruyor', oneri: 'Öneri', bekle: 'Bekliyorum', taslak: 'E-posta taslağı' };
export const DURUM_AD = { acik: 'Açık', yanitlandi: 'Yanıtlandı', gecti: 'Geçti', sure_doldu: 'Süresi doldu', kapatildi: 'Kapatıldı', oturum: 'Oturum kapandı',
  iptal: 'İptal edildi' };
// Kapanış nedenine göre durum satırı (role=status). kapandi: yetkili listede olmayan açık kart (panel yeniden başladı, kart düştü).
// iptal (2026-12-14): yanıtın sözü sıradayken Durdur ile iptal edildi; söz Maestro'ya gitmedi.
export const KAPANIS = { yanitlandi: 'Yanıtlandı', gecti: 'Sonraki sözünüzle kapandı', sure_doldu: 'Süresi doldu', kapatildi: 'Kapatıldı',
  oturum: 'Oturum yenilendi', kapandi: 'Kapandı', iptal: 'İptal edildi' };
export const POSTA_AD = { bekliyor: 'Onay bekliyor', gonderiliyor: 'Gönderiliyor…', isleniyor: 'Siliniyor…', gonderildi: 'Gönderildi',
  vazgecildi: 'Vazgeçildi', degisti: 'Taslak değişti', hata: 'Gönderilemedi', belirsiz: 'Sonuç belirsiz', kapandi: 'Önizleme kapandı' };
const POSTA_BITTI = { gonderildi: 'E-posta gönderildi', vazgecildi: 'Taslaktan vazgeçildi', kapandi: 'Önizleme kapandı' };
export const ILETI = {
  iletiliyor: 'Yanıt iletiliyor…', iletildi: 'İletildi', sirada: (n) => `İletildi; önünde ${n} iş var`,
  dogrulanmamis: 'Bu tarayıcı doğrulanmamış; yanıtı yazabilirsiniz', mesgul: 'Maestro meşgul; birazdan yeniden deneyin',
  ag: 'Bağlantı kurulamadı; yeniden deneyin', yok: 'Bu kart artık geçerli değil; yanıtı yazabilirsiniz',
  pencere: "Önizleme penceresi açık değil; Maestro'dan önizlemeyi yeniden yayınlamasını isteyin",
  taslakAcik: 'Gönderim yalnız önizleme penceresindeki Gönder ile.', uyusmuyor: 'Kart güncel değil; sayfayı yenileyin',
  alanUyari: '⚠ Alan adını denetleyin (ASCII dışı ya da punycode)',
};
export const DUZENLE_SOZ = 'Taslakta şunu değiştir: ';
const YANIT_UCU = '/api/kart/yanit';
const has = (o, a) => !!o && Object.prototype.hasOwnProperty.call(o, a);
const metin = (x) => (typeof x === 'string' ? x : x == null ? '' : String(x));
const icerikOf = (k) => (k && typeof k.icerik === 'object' && k.icerik ? k.icerik : {});
const dizi = (x, en) => (Array.isArray(x) ? x.slice(0, en) : []);
const kopya = (k) => { try { return JSON.parse(JSON.stringify(k)); } catch { return null; } };   // dışarı giden kayıt: iç kayda dokunulamaz

// ---------------------------------------------------------------------------------------------------- saf yardımcılar
// https bağlantısı (md.js guvenliAdres'in https kolu; sunucunun bekle --adres kuralıyla uyumlu): yoksa ''.
export function httpsAdres(u) {
  const s = metin(u);
  if (!s || s.length > 500 || /[\s<>"'`\\\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]/.test(s)) return '';
  return /^https:\/\/[^/?#@\\]+([/?#]|$)/i.test(s) ? s : '';
}
// bekle görseli: yalnız gelen/<ad>.png|jpg|jpeg|webp (sunucunun GORSEL_RE'si), yol kaçışı yok → '/gelen/<ad>' ya da ''.
export function gelenGorsel(y) {
  const s = metin(y);
  return /^gelen\/[A-Za-z0-9_-][A-Za-z0-9._-]{0,119}\.(?:png|jpe?g|webp)$/.test(s) && !s.includes('..') ? '/' + s : '';
}
// taslak kaynağı: https ya da artefakt:a_<16 onaltılı> → {tur, adres, id?} ya da null.
export function kaynakAdres(u) {
  const s = metin(u);
  const m = /^artefakt:(a_[0-9a-f]{16})$/.exec(s);
  if (m) return { tur: 'artefakt', adres: '#kutuphane/' + m[1], id: m[1] };
  const h = httpsAdres(s);
  return h ? { tur: 'uzak', adres: h } : null;
}
// https adresinin sunucu adı (küçük harf, kapısız) ve şüphe: ASCII dışı harf ya da punycode (xn--) etiketi → uyarı gösterilir.
export function alanAdi(adres) {
  const m = /^https:\/\/([^/?#@\\]+)/i.exec(metin(adres));
  if (!m) return { ad: '', supheli: false };
  const ad = m[1].replace(/:\d*$/, '').toLowerCase();
  return { ad, supheli: /[^\x00-\x7f]/.test(ad) || /(^|\.)xn--/.test(ad) };
}
// Kartın sahibine çizilen seçenek / çip / düğme metinleri (sıra 1'den: [n - 1]). Çizim de yanıtın `e` alanı da BUNDAN alınır.
export function gorunenler(k) {
  const c = icerikOf(k), tur = k && k.tur;
  if (tur === 'secim') return dizi(c.secenekler, 8).map((o) => metin(o && o.e));
  if (tur === 'oneri') return dizi(c.cipler, 4).map(metin);
  if (tur === 'taslak') return dizi(c.cipler, 6).map(metin);
  if (tur === 'bekle') return [metin(c.tamam) || 'Tamamladım', 'Vazgeç'];
  return [];
}
export function kalanMetni(bitis, simdi = Date.now() / 1000) {
  if (typeof bitis !== 'number' || !Number.isFinite(bitis)) return '';
  const s = Math.floor(bitis - simdi);
  if (s <= 0) return 'süresi doluyor';
  if (s < 60) return "1 dk'dan az kaldı";
  const dk = Math.floor(s / 60);
  if (dk < 60) return `${dk} dk kaldı`;
  const sa = Math.floor(dk / 60), d = dk % 60;
  return d ? `${sa} sa ${d} dk kaldı` : `${sa} sa kaldı`;
}
const secilenler = (k) => new Set(k && k.yanit && Array.isArray(k.yanit.s) ? k.yanit.s.filter((x) => Number.isInteger(x)) : []);

// Saf: kartın çizilecek metinleri (genel kart; bilinmeyen tür ve eksik alan sayfayı bozmaz).
export function kartSatirlari(k) {
  const c = icerikOf(k);
  const tur = metin(k && k.tur);
  const durum = metin(k && k.durum);
  let ogeler = [];
  if (Array.isArray(c.secenekler)) ogeler = c.secenekler.slice(0, 8).map((x, i) => ({ metin: metin(x && x.e), aciklama: metin(x && x.a), oner: c.oner === i + 1 }));
  else if (Array.isArray(c.cipler)) ogeler = c.cipler.slice(0, 8).map((x) => ({ metin: metin(x), aciklama: '', oner: false }));
  else if (tur === 'bekle') ogeler = [{ metin: metin(c.tamam) || 'Tamamladım', aciklama: '', oner: false }, { metin: 'Vazgeç', aciklama: '', oner: false }];
  const s = [...secilenler(k)];
  let secilen = s.map((i) => (ogeler[i - 1] || {}).metin).filter(Boolean);
  if (tur === 'bekle' && s.length) secilen = [s[0] === 1 ? 'Tamamlandı' : 'Vazgeçildi'];
  return {
    tur, baslik: has(TUR_AD, tur) ? TUR_AD[tur] : 'Kart', kimlik: metin(k && k.id), soru: metin(c.soru || c.baslik), not: metin(c.not),
    ogeler: ogeler.map((o, i) => ({ ...o, secili: s.includes(i + 1) })), durum, durumYazi: has(DURUM_AD, durum) ? DURUM_AD[durum] : (durum || 'Bilinmiyor'),
    secilen,
  };
}

// ---------------------------------------------------------------------------------------------------- çizim yardımcıları
// Yerleşik türlerin çizicileri (YERLESIK, aşağıda; donmuş): (k, kok, x) => …; kökü baştan kurar. x: kartın istemci durumu (istekte,
// iletildi, ileti…). CIZICI: dışarıdan (window.maestroEkart.CIZICI) eklenen çiziciler; YALNIZ bilinmeyen türde, kaydın kopyasıyla
// (k, kok) çağrılır; yerleşik türün yerini alamaz, yanıt işlevine erişemez.
export const CIZICI = {};
const el = (ad, sinif, yazi) => { const e = document.createElement(ad); if (sinif) e.className = sinif; if (yazi != null) e.textContent = yazi; return e; };
function kilitle(b, kilitli) { b.disabled = !!kilitli; b.setAttribute('aria-disabled', kilitli ? 'true' : 'false'); }
function dugme(yazi, sinif, odak, fn) {
  const b = el('button', sinif, yazi);
  b.type = 'button';
  b.dataset.odak = odak;
  b.addEventListener('click', (e) => { if (b.disabled || b.getAttribute('aria-disabled') === 'true') return; fn(e); });
  return b;
}
const kilitli = (k, x) => k.durum !== 'acik' || x.istekte || x.iletildi || x.yok;

export function genelKart(k, kok) {
  const s = kartSatirlari(k);
  kok.textContent = '';
  const bas = el('div', 'ekart-bas');
  bas.append(el('span', 'ekart-tur', s.baslik), el('span', 'ekart-kimlik', s.kimlik), el('span', 'ekart-durum', s.durumYazi));
  kok.append(bas);
  if (s.soru) kok.append(el('div', 'ekart-soru', s.soru));
  if (s.not) kok.append(el('div', 'ekart-not', s.not));
  if (s.ogeler.length) {
    const l = el('ul', 'ekart-ogeler');
    s.ogeler.forEach((o, i) => {
      const li = el('li', 'ekart-oge' + (o.secili ? ' secili' : '') + (o.oner ? ' oner' : ''));
      li.dataset.sira = String(i + 1);
      li.append(document.createTextNode(o.metin));
      if (o.aciklama) li.append(el('span', 'ekart-aciklama', o.aciklama));
      l.append(li);
    });
    kok.append(l);
  }
  if (s.durum === 'acik') kok.append(el('div', 'ekart-ipucu', 'Yanıtı yazarak verebilirsiniz.'));
  else if (s.secilen.length) kok.append(el('div', 'ekart-ipucu', 'Seçim: ' + s.secilen.join('; ')));
}

function basCiz(kok, k, tur, x) {
  const b = el('div', 'ekart-bas');
  x.kalan = el('span', 'ekart-kalan');
  x.kalan.textContent = k.durum === 'acik' ? kalanMetni(k.bitis) : '';
  b.append(el('span', 'ekart-tur', tur), el('span', 'ekart-kimlik', metin(k.id)), x.kalan);
  kok.append(b);
}
// Durum satırı: kartın kalıcı düğümü (role=status; yeniden çizimde aynı düğüm, okuyucu değişikliği duyurur).
function durumSatiri(kok, x, yazi, hata) {
  if (!x.durumDugum) {
    x.durumDugum = el('div', 'ekart-durum');
    x.durumDugum.setAttribute('role', 'status');
    x.durumDugum.setAttribute('aria-live', 'polite');
  }
  const d = x.durumDugum;
  d.className = 'ekart-durum' + (hata ? ' hata' : '');
  d.textContent = yazi || '';
  kok.append(d);
}
// Açık kartın istemci iletisi ya da kapanmış kartın nedeni.
function durumYazisi(k, x, kapali) {
  if (x.ileti) return x.ileti;
  if (k.durum === 'acik') return x.istekte ? ILETI.iletiliyor : x.iletildi ? (x.sira ? ILETI.sirada(x.sira) : ILETI.iletildi) : '';
  return kapali || KAPANIS[k.durum] || metin(k.durum) || 'Bilinmiyor';
}
function secenekGovdesi(o, oner, secili) {
  const l = [];
  if (secili) { const i = el('span', 'ekart-isaret', '✓'); i.setAttribute('aria-hidden', 'true'); l.push(i); }
  l.push(el('span', 'ekart-etiket', o.e));
  if (o.a) l.push(el('span', 'ekart-aciklama', o.a));
  if (oner) l.push(el('span', 'ekart-oner-yazi', 'Önerilen'));
  return l;
}
// https bağlantısı (yeni sekmede, noopener noreferrer): alan adı görünür; ASCII dışı / punycode alan adında uyarı. [düğümler] ya da [].
function baglanti(adres, sinif, onYazi) {
  const h = httpsAdres(adres);
  if (!h) return [];
  const { ad, supheli } = alanAdi(h);
  const yol = h.replace(/^https:\/\/[^/?#@\\]+/i, '');
  const a = el('a', sinif);
  if (onYazi) a.append(el('span', 'ekart-on', onYazi));
  a.append(el('span', 'ekart-alan', ad), el('span', 'ekart-yol', yol.length > 80 ? yol.slice(0, 79) + '…' : yol));
  a.href = h;
  a.title = h;
  a.setAttribute('target', '_blank');
  a.setAttribute('rel', 'noopener noreferrer');
  a.setAttribute('referrerpolicy', 'no-referrer');
  if (!supheli) return [a];
  const u = el('span', 'ekart-uyari', ILETI.alanUyari);
  u.setAttribute('role', 'note');
  return [a, u];
}

// ---------------------------------------------------------------------------------------------------- tür çizicileri (yerleşik)
const secimCiz = (k, kok, x) => {
  const c = icerikOf(k), acik = k.durum === 'acik', sec = secilenler(k), kilit = kilitli(k, x), coklu = c.coklu === true;
  const oner = Number.isInteger(c.oner) ? c.oner : 0, g = gorunenler(k);
  kok.textContent = '';
  basCiz(kok, k, TUR_AD.secim, x);
  kok.append(el('div', 'ekart-soru', metin(c.soru)));
  const l = el('div', 'ekart-secenekler');
  l.setAttribute('role', 'group');
  l.setAttribute('aria-label', 'Seçenekler');
  const secenekler = dizi(c.secenekler, 8).map((o, i) => ({ e: g[i], a: metin(o && o.a) }));
  let gonder = null;
  secenekler.forEach((o, i) => {
    const n = i + 1, secili = acik ? (coklu && x.secili.has(n)) : sec.has(n);
    const sinif = 'ekart-secenek' + (oner === n ? ' oner' : '') + (!acik && sec.has(n) ? ' secili' : '') + (!acik && !sec.has(n) ? ' soluk' : '');
    if (coklu) {                                   // işaret kutuları + Gönder (seçim yalnız Gönder'le gider)
      const lab = el('label', sinif);
      const kutu = el('input', 'ekart-kutu');
      kutu.type = 'checkbox';
      kutu.checked = secili;
      kutu.dataset.sira = String(n);
      kutu.dataset.odak = 's' + n;
      kilitle(kutu, kilit);
      kutu.addEventListener('change', () => {
        if (kutu.disabled) return;
        if (kutu.checked) x.secili.add(n); else x.secili.delete(n);
        if (gonder) kilitle(gonder, kilitli(x.k, x) || !x.secili.size);
      });
      lab.append(kutu, ...secenekGovdesi(o, oner === n, false));
      l.append(lab);
    } else {
      const b = dugme(null, sinif, 's' + n, () => yanitla(k.id, [n]));
      b.dataset.sira = String(n);
      b.setAttribute('aria-pressed', secili ? 'true' : 'false');
      b.append(...secenekGovdesi(o, oner === n, secili));
      kilitle(b, kilit);
      l.append(b);
    }
  });
  kok.append(l);
  if (coklu && acik) {
    gonder = dugme('Gönder', 'ekart-gonder', 'gonder', () => yanitla(k.id, [...x.secili].sort((a, b) => a - b)));
    kilitle(gonder, kilit || !x.secili.size);
    const d = el('div', 'ekart-dugmeler');
    d.append(gonder);
    kok.append(d);
  }
  durumSatiri(kok, x, durumYazisi(k, x), x.iletiHata);
};

const oneriCiz = (k, kok, x) => {
  const c = icerikOf(k), acik = k.durum === 'acik', sec = secilenler(k), kilit = kilitli(k, x);
  kok.textContent = '';
  basCiz(kok, k, TUR_AD.oneri, x);
  if (KIMLIK.test(metin(c.bag))) kok.append(el('div', 'ekart-not', metin(c.bag) + ' ile ilgili'));
  const l = el('div', 'ekart-cipler');
  l.setAttribute('role', 'group');
  l.setAttribute('aria-label', 'Öneriler');
  gorunenler(k).forEach((m, i) => {
    const n = i + 1, s = sec.has(n);
    const b = dugme(null, 'ekart-cip' + (s ? ' secili' : '') + (!acik && !s ? ' soluk' : ''), 'c' + n, () => yanitla(k.id, [n]));
    b.dataset.sira = String(n);
    b.setAttribute('aria-pressed', s ? 'true' : 'false');
    b.append(...secenekGovdesi({ e: metin(m), a: '' }, false, s));
    kilitle(b, kilit);
    l.append(b);
  });
  kok.append(l);
  durumSatiri(kok, x, durumYazisi(k, x), x.iletiHata);
};

const bekleCiz = (k, kok, x) => {
  const c = icerikOf(k), acik = k.durum === 'acik', sec = secilenler(k), kilit = kilitli(k, x), g = gorunenler(k);
  kok.textContent = '';
  basCiz(kok, k, TUR_AD.bekle, x);
  kok.append(el('div', 'ekart-soru', metin(c.baslik)));
  if (c.not) kok.append(el('div', 'ekart-not', metin(c.not)));
  const bag = baglanti(c.adres, 'ekart-baglanti');
  if (bag.length) { const s = el('div', 'ekart-bag'); s.append(...bag); kok.append(s); }
  const gorsel = gelenGorsel(c.gorsel);
  if (gorsel) {                                    // küçük görsel; tıklayınca büyür / küçülür (yerinde)
    const b = el('button', 'ekart-gorsel' + (x.buyuk ? ' buyuk' : ''));
    b.type = 'button';
    b.dataset.odak = 'gorsel';
    b.setAttribute('aria-pressed', x.buyuk ? 'true' : 'false');
    b.setAttribute('aria-label', 'Görseli büyüt');
    const g = el('img');
    g.src = gorsel;
    g.alt = 'Ekran görüntüsü';
    g.loading = 'lazy';
    g.decoding = 'async';
    b.append(g);
    b.addEventListener('click', () => {
      x.buyuk = !x.buyuk;
      b.className = 'ekart-gorsel' + (x.buyuk ? ' buyuk' : '');
      b.setAttribute('aria-pressed', x.buyuk ? 'true' : 'false');
    });
    kok.append(b);
  }
  const d = el('div', 'ekart-dugmeler');
  [[1, g[0], 'ekart-tamam'], [2, g[1], 'ekart-vazgec']].forEach(([n, yazi, sinif]) => {
    const s = sec.has(n);
    const b = dugme(null, sinif + (s ? ' secili' : '') + (!acik && !s ? ' soluk' : ''), 'b' + n, () => yanitla(k.id, [n]));
    b.dataset.sira = String(n);
    b.setAttribute('aria-pressed', s ? 'true' : 'false');
    b.append(...secenekGovdesi({ e: yazi, a: '' }, false, s));
    kilitle(b, kilit);
    d.append(b);
  });
  kok.append(d);
  const kapali = k.durum === 'yanitlandi' && sec.size ? (sec.has(1) ? 'Tamamlandı' : 'Vazgeçildi') : '';
  durumSatiri(kok, x, durumYazisi(k, x, kapali), x.iletiHata);
};

// 2D: e-posta taslağı. İçerik (alıcı, konu, kısa gövde, uyarı, durum) panelin POSTA kaydından gelir; gönderen düğme yok.
const taslakCiz = (k, kok, x) => {
  const c = icerikOf(k), acik = k.durum === 'acik', sec = secilenler(k), cipler = gorunenler(k);
  const pd = metin(c.posta_durum), bitti = has(POSTA_BITTI, pd), canli = (acik || k.durum === 'yanitlandi') && !bitti;
  const tid = /^t_[0-9a-f]{10}$/.test(metin(c.tid)) ? c.tid : '';
  kok.textContent = '';
  basCiz(kok, k, TUR_AD.taslak, x);
  kok.append(el('div', 'ekart-soru', metin(c.konu) || '(konu yok)'));
  const kaynak = kaynakAdres(c.kaynak);
  if (c.gerekce || kaynak) {
    const g = el('div', 'ekart-not');
    if (c.gerekce) g.append(el('span', 'ekart-gerekce', metin(c.gerekce)));
    if (kaynak && kaynak.tur === 'uzak') g.append(...baglanti(kaynak.adres, 'ekart-kaynak', 'Kaynak: '));
    else if (kaynak) {
      const a = el('a', 'ekart-kaynak', 'Kaynak: Kütüphane');
      a.href = kaynak.adres;
      a.addEventListener('click', (e) => {           // Kütüphane görüntüleyicisi yerinde (md.js artefaktAc ile aynı yol)
        const kt = globalThis.maestroKutuphane;
        if (kt && typeof kt.ac === 'function') { e.preventDefault(); kt.ac(kaynak.id); }
      });
      g.append(a);
    }
    kok.append(g);
  }
  const alan = el('dl', 'ekart-alanlar');
  const satir = (ad, deger) => { if (deger) alan.append(el('dt', null, ad), el('dd', null, deger)); };
  const kime = dizi(c.kime, 10).map(metin).filter(Boolean), bilgi = dizi(c.bilgi, 10).map(metin).filter(Boolean);
  satir('Alıcı', kime.join(', ') || '(yok)');
  satir('Bilgi', bilgi.join(', '));
  const fazla = (Number.isInteger(c.alici_sayisi) ? c.alici_sayisi : 0) - kime.length - bilgi.length;
  if (fazla > 0) satir('Ayrıca', `${fazla} alıcı daha (önizlemede)`);
  satir('Konu', metin(c.konu) || '(konu yok)');
  kok.append(alan);
  if (c.govde_kisa) kok.append(el('div', 'ekart-govde', metin(c.govde_kisa)));
  const uyari = pd === 'bekliyor' && Number.isInteger(c.uyari_sayisi) && c.uyari_sayisi > 0 ? c.uyari_sayisi : 0;   // posta.js gibi
  const pdurum = el('div', 'ekart-posta-durum', (POSTA_AD[pd] || pd || 'Bilinmiyor') + (uyari ? ` · ${uyari} uyarı` : ''));
  pdurum.dataset.durum = pd;
  kok.append(pdurum);
  const d = el('div', 'ekart-dugmeler');
  const onizle = dugme('Önizle ve gönder', 'ekart-onizle', 'onizle', () => {
    let tamam = false;
    try {
      const p = typeof window !== 'undefined' ? window.maestroPosta : null;   // posta.js (yalnız pencereyi öne alır)
      tamam = !!(tid && p && typeof p.odakla === 'function' && p.odakla(tid) === true);
    } catch { tamam = false; }
    x.ileti = tamam ? '' : ILETI.pencere;
    x.iletiHata = !tamam;
    ciz(x);
  });
  onizle.title = 'Posta penceresini öne alır; gönderim oradaki Gönder ile';
  const duzelt = dugme('Düzenle', 'ekart-duzenle', 'duzenle', () => { duzenle(); });
  duzelt.title = 'Giriş kutusuna yazar; göndermez';
  kilitle(onizle, !canli || !tid);
  kilitle(duzelt, !canli);
  d.append(onizle, duzelt);
  kok.append(d);
  const l = el('div', 'ekart-cipler');
  l.setAttribute('role', 'group');
  l.setAttribute('aria-label', 'Taslak için öneriler');
  const kilit = kilitli(k, x) || pd !== 'bekliyor';
  cipler.forEach((m, i) => {
    const n = i + 1, s = sec.has(n);
    const b = dugme(null, 'ekart-cip' + (s ? ' secili' : '') + (!acik && !s ? ' soluk' : ''), 'c' + n, () => yanitla(k.id, [n]));
    b.dataset.sira = String(n);
    b.setAttribute('aria-pressed', s ? 'true' : 'false');
    b.append(...secenekGovdesi({ e: metin(m), a: '' }, false, s));
    kilitle(b, kilit);
    l.append(b);
  });
  kok.append(l);
  let kapali = '';
  if (bitti && k.durum !== 'acik') kapali = POSTA_BITTI[pd];
  else if (k.durum === 'yanitlandi') {
    const cip = cipler[[...sec][0] - 1];
    kapali = cip ? `Öneri iletildi: ${cip}` : KAPANIS.yanitlandi;
  }
  const yazi = durumYazisi(k, x, kapali) || (acik && pd === 'bekliyor' ? ILETI.taslakAcik : '');
  durumSatiri(kok, x, yazi, x.iletiHata);
};

const YERLESIK = Object.freeze({ secim: secimCiz, oneri: oneriCiz, bekle: bekleCiz, taslak: taslakCiz });

// ---------------------------------------------------------------------------------------------------- giriş kutusu (Düzenle)
// Giriş kutusuna hazır söz koyar ve odaklar; GÖNDERMEZ. Kutuda yazı varsa silinmez, başına eklenir.
export function duzenle(soz = DUZENLE_SOZ) {
  const y = document.getElementById('yazi');
  if (!y) return false;
  const v = typeof y.value === 'string' ? y.value : '';
  if (!v.trim()) y.value = soz;
  else if (!v.startsWith(soz)) y.value = soz + v;
  try { y.dispatchEvent(new Event('input', { bubbles: true })); } catch { /* olay yoksa yalnız değer */ }
  try { y.focus(); } catch { /* odaklanamadı */ }
  try { const n = y.value.length; y.setSelectionRange(n, n); } catch { /* imleç yok */ }
  return true;
}

// ---------------------------------------------------------------------------------------------------- yanıt isteği
const kartlar = new Map();       // kimlik -> { k, an, kok, istekte, iletildi, sira, yok, ileti, iletiHata, secili, buyuk, kalan, durumDugum }
let bid = '';

function sesliAcik() { const e = document.getElementById('sesliYanit'); return !!(e && e.checked === true); }
function ttsModel() { const e = document.getElementById('aTts'); const v = e && typeof e.value === 'string' ? e.value : ''; return /^[A-Za-z0-9_.-]{1,64}$/.test(v) ? v : ''; }

// Sahibin tıklaması → panel. Yalnız açık, istekte olmayan karta; iki tıklamada tek istek. Durumu sunucu değiştirir. Dışarı açılmaz
// (window.maestroEkart'ta ve modülün dışa aktarımlarında yok): yalnız yerleşik çizicilerin düğmeleri çağırır.
async function yanitla(id, s) {
  const x = kartlar.get(id);
  if (!x || kilitli(x.k, x)) return { gitti: false, durum: 0 };
  if (!Array.isArray(s) || !s.length || s.length > 8 || !s.every((n) => Number.isInteger(n) && n >= 1 && n <= 8)) return { gitti: false, durum: 0 };
  const g = gorunenler(x.k), e = s.map((n) => g[n - 1]);   // çizilen metin (çizimin kaydı x.k); panel kayıttakiyle karşılaştırır
  if (e.some((t) => typeof t !== 'string' || !t)) return { gitti: false, durum: 0 };
  x.istekte = true;
  x.ileti = '';
  x.iletiHata = false;
  ciz(x);
  const govde = { id: x.k.id, an: x.an, s: s.slice(), e, b: bid, sesli: sesliAcik() };
  const tts = govde.sesli ? ttsModel() : '';
  if (tts) govde.tts_model = tts;
  let r = null, j = {};
  try {
    r = await fetch(YANIT_UCU, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' }, body: JSON.stringify(govde) });
    j = await r.json().catch(() => ({}));
  } catch { r = null; }
  x.istekte = false;
  sonucIsle(x, r, j && typeof j === 'object' ? j : {});
  if (kartlar.get(id) === x) ciz(x);
  return { gitti: !!(r && r.ok), durum: r ? r.status : 0 };
}

function sonucIsle(x, r, j) {
  x.iletiHata = true;
  if (!r) { x.ileti = ILETI.ag; return; }
  if (r.ok) {
    x.iletiHata = false;
    x.ileti = '';
    x.iletildi = x.k.durum === 'acik';             // sunucunun güncellemesi henüz gelmediyse: kilitli bekler
    x.sira = Number.isInteger(j.sirada) && j.sirada > 0 ? j.sirada : 0;
    return;
  }
  if (r.status === 403) x.ileti = ILETI.dogrulanmamis;
  else if (r.status === 429) x.ileti = ILETI.mesgul;
  else if (r.status === 404) { x.ileti = ILETI.yok; x.yok = true; }
  else if (r.status === 409 && j.durum === 'uyusmuyor') x.ileti = ILETI.uyusmuyor;   // çizilen metin kayıtla uyuşmuyor: kart açık kalır
  else if (r.status === 409 && typeof j.durum === 'string' && has(KAPANIS, j.durum) && j.durum !== 'kapandi') {
    x.k = { ...x.k, durum: j.durum };              // kartın güncel durumu (sunucunun yanıtı; ör. öbür sekmede yanıtlandı)
    x.ileti = '';
    x.iletiHata = false;
  } else x.ileti = metin(j.neden) ? 'Yanıt alınmadı: ' + metin(j.neden).slice(0, 200) : `Yanıt alınmadı (HTTP ${r.status})`;
}

// ---------------------------------------------------------------------------------------------------- ekle, güncelle, uzlaştır
function odakAnahtari(kok) {
  const a = typeof document !== 'undefined' ? document.activeElement : null;
  if (!a || !a.dataset || !a.dataset.odak) return '';
  for (let d = a; d; d = d.parentNode) if (d === kok) return a.dataset.odak;
  return '';
}
function bul(kok, fn) {
  for (const c of kok.children || []) { if (fn(c)) return c; const d = bul(c, fn); if (d) return d; }
  return null;
}

function ciz(x) {
  const k = x.k;
  x.kok.dataset.id = metin(k.id); x.kok.dataset.tur = metin(k.tur); x.kok.dataset.durum = metin(k.durum);
  const c = icerikOf(k);
  x.kok.setAttribute('aria-label', (has(TUR_AD, k.tur) ? TUR_AD[k.tur] : 'Kart') + ': ' + metin(c.soru || c.baslik || c.konu).slice(0, 120));
  const odak = odakAnahtari(x.kok);
  x.kalan = null;
  try {
    if (has(YERLESIK, k.tur)) YERLESIK[k.tur](k, x.kok, x);
    else if (has(CIZICI, k.tur) && typeof CIZICI[k.tur] === 'function') CIZICI[k.tur](kopya(k), x.kok);   // dış çizici: kaydın kopyası
    else genelKart(k, x.kok);
  } catch { x.kalan = null; genelKart(k, x.kok); }
  if (odak) { const h = bul(x.kok, (d) => d.dataset && d.dataset.odak === odak); if (h && typeof h.focus === 'function') try { h.focus(); } catch { /* yok */ } }
  saatAyarla();
}

function gecerli(k) { return !!k && typeof k === 'object' && KIMLIK.test(metin(k.id)) && typeof k.an === 'string' && typeof k.tur === 'string'; }
function kayit(k) {
  const x = { k, an: k.an, kok: el('div', 'ekart'), istekte: false, iletildi: false, sira: 0, yok: false, ileti: '', iletiHata: false,
    secili: new Set(), buyuk: false, kalan: null, durumDugum: null };
  x.kok.setAttribute('role', 'group');
  return x;
}

// Kart akışta varsa yerinde güncellenir; yoksa (yeni kart ya da geçmişten düşmüş açık kart) akışın sonuna eklenir. Akışta olmayan
// kapanmış kart (uzlaştırma, güncelleme) çizilmez.
function koy(k, uzlastir, gecmis) {
  if (!gecerli(k)) return;
  const akis = document.getElementById('akis');
  const x = kartlar.get(k.id);
  if (x && x.an === k.an && x.kok.isConnected) {
    if (x.k.durum !== k.durum) { x.ileti = ''; x.iletiHata = false; x.iletildi = false; x.sira = 0; x.yok = false; x.secili.clear(); }
    x.k = k;
    ciz(x);
    return;
  }
  if (!akis || (uzlastir && k.durum !== 'acik')) return;
  const y = kayit(k);
  kartlar.set(k.id, y);
  ciz(y);
  akis.append(y.kok);
  if (!gecmis && akis.dataset.gecmisOkunuyor !== '1') akis.scrollTop = akis.scrollHeight;
  if (kartlar.size > 200) for (const [id, z] of kartlar) if (!z.kok.isConnected) kartlar.delete(id);
}

// Yetkili liste: listedeki her kart koy'dan geçer; akışta açık görünüp listede olmayan kart "Kapandı" olur.
function uzlastir(l) {
  if (!Array.isArray(l)) return;
  const gorulen = new Set();
  for (const k of l) if (gecerli(k)) { gorulen.add(k.id + '/' + k.an); koy(k, true, true); }
  for (const x of kartlar.values()) {
    if (x.k.durum === 'acik' && x.kok.isConnected && !gorulen.has(x.k.id + '/' + x.an)) {
      x.k = { ...x.k, durum: 'kapandi' };
      x.ileti = ''; x.iletiHata = false; x.iletildi = false;
      ciz(x);
    }
  }
}

export function isle(o) {
  if (!o || typeof o !== 'object') return;
  if (o.t === 'ekart_liste') {
    if (typeof o.b === 'string' && /^([0-9a-f]{12})?$/.test(o.b)) bid = o.b;
    uzlastir(o.kartlar);
  } else if (o.t === 'ekart') koy(o.k, !!o.g, !!o.gecmis);
}

// Kalan süre: açık kart varken dakikada iki kez metin güncellenir (yalnız gösterge; kartı sunucu kapatır).
let saat = null;
function saatAyarla() {
  let acik = false;
  for (const x of kartlar.values()) if (x.k.durum === 'acik' && x.kok.isConnected) { acik = true; break; }
  if (acik && !saat && typeof setInterval === 'function') {
    saat = setInterval(() => { for (const x of kartlar.values()) if (x.kalan) x.kalan.textContent = x.k.durum === 'acik' ? kalanMetni(x.k.bitis) : ''; saatAyarla(); }, 30000);
    if (saat && typeof saat.unref === 'function') saat.unref();
  } else if (!acik && saat) { clearInterval(saat); saat = null; }
}

if (!MASA && typeof document !== 'undefined') {
  const stil = document.createElement('style');
  stil.textContent = `
.ekart{align-self:stretch;border:1px solid var(--cizgi-2);border-left:3px solid var(--vurgu);border-radius:var(--r-3);background:var(--yuzey-2);padding:var(--a-4);margin:0;color:var(--metin);font:var(--fs-3)/1.5 var(--yazi-govde);max-width:100%;overflow-wrap:anywhere}
.ekart[data-durum]:not([data-durum=acik]){border-color:var(--cizgi-2);border-left-color:var(--cizgi-2)}
.ekart-bas{display:flex;align-items:center;flex-wrap:wrap;gap:var(--a-2);margin-bottom:var(--a-1)}
.ekart-tur{font:600 var(--fs-3) var(--yazi-ust);color:var(--vurgu)}
.ekart[data-durum]:not([data-durum=acik]) .ekart-tur{color:var(--metin-2)}
.ekart-kimlik{font-size:var(--fs-1);color:var(--metin-3)}
.ekart-durum{margin-left:auto;font-size:var(--fs-1);color:var(--metin-2)}
.ekart-kalan{margin-left:auto;font-size:var(--fs-1);color:var(--metin-3)}
.ekart-soru{font-weight:600}
.ekart-not{color:var(--metin-2);font-size:var(--fs-2);display:flex;flex-wrap:wrap;gap:var(--a-2);align-items:baseline}
.ekart-ogeler{list-style:none;margin:var(--a-2) 0 0;padding:0;display:flex;flex-wrap:wrap;gap:var(--a-2)}
.ekart-oge{border:1px solid var(--cizgi-2);border-radius:var(--r-1);padding:2px var(--a-2)}
.ekart-oge.oner{border-color:var(--vurgu-orta)}
.ekart-oge.secili{border-color:var(--vurgu);background:var(--vurgu-zayif)}
.ekart-aciklama{display:block;font-size:var(--fs-1);color:var(--metin-3);font-weight:400}
.ekart-ipucu{margin-top:var(--a-2);font-size:var(--fs-2);color:var(--metin-2)}
.ekart-secenekler,.ekart-cipler,.ekart-dugmeler{display:flex;flex-wrap:wrap;gap:var(--a-2);margin-top:var(--a-2)}
.ekart-secenekler{flex-direction:column}
.ekart button{font:inherit;color:var(--metin);cursor:pointer;min-height:var(--dokunma);border-radius:var(--r-2);border:1px solid var(--cizgi-2);
  background:var(--yuzey-1);padding:var(--a-1) var(--a-3);text-align:left;transition:background var(--sure) var(--egri),border-color var(--sure) var(--egri)}
.ekart button:hover:not(:disabled){background:var(--yuzey-3);border-color:var(--vurgu-orta)}
.ekart button:focus-visible,.ekart a:focus-visible,.ekart input:focus-visible{outline:2px solid var(--vurgu);outline-offset:2px}
.ekart button:disabled{cursor:default}
.ekart-secenek{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 var(--a-2);border:1px solid var(--cizgi-2);border-radius:var(--r-2);padding:var(--a-1) var(--a-3);min-height:var(--dokunma)}
label.ekart-secenek{cursor:pointer;background:var(--yuzey-1)}
.ekart-secenek .ekart-aciklama{flex-basis:100%}
.ekart-secenek.oner,.ekart-cip.oner{border-color:var(--vurgu-orta)}
.ekart-oner-yazi{font:600 var(--fs-1) var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--vurgu)}
.ekart .secili{border-color:var(--vurgu);background:var(--vurgu-zayif)}
.ekart .soluk{opacity:.5}
.ekart-isaret{color:var(--vurgu);font-weight:700}
.ekart-cip{border-radius:999px!important}
.ekart-gonder,.ekart-tamam{border-color:var(--vurgu)!important}
.ekart-baglanti,.ekart-kaynak{color:var(--vurgu);font-size:var(--fs-2);word-break:break-all}
.ekart-bag{display:flex;flex-wrap:wrap;align-items:baseline;gap:var(--a-2);margin-top:var(--a-1)}
.ekart-alan{font-weight:700}
.ekart-yol{color:var(--metin-3)}
.ekart-uyari{font-size:var(--fs-1);color:var(--hata)}
.ekart-gorsel{display:block;padding:0!important;margin-top:var(--a-2);max-width:240px;overflow:hidden}
.ekart-gorsel img{display:block;max-width:100%;height:auto}
.ekart-gorsel.buyuk{max-width:100%}
.ekart-alanlar{display:grid;grid-template-columns:auto 1fr;gap:2px var(--a-3);margin:var(--a-2) 0 0;font-size:var(--fs-2)}
.ekart-alanlar dt{color:var(--metin-3)}
.ekart-alanlar dd{margin:0}
.ekart-govde{margin-top:var(--a-2);padding:var(--a-2);border-left:2px solid var(--cizgi-2);color:var(--metin-2);font-size:var(--fs-2);white-space:pre-wrap;max-height:9em;overflow:auto}
.ekart-posta-durum{margin-top:var(--a-2);font:600 var(--fs-1) var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--uyari)}
.ekart-posta-durum[data-durum=gonderildi]{color:var(--iyi)}
.ekart-posta-durum[data-durum=hata],.ekart-posta-durum[data-durum=belirsiz]{color:var(--hata)}
.ekart-durum.hata{color:var(--hata)}
.ekart > .ekart-durum{display:block;margin:var(--a-2) 0 0;font-size:var(--fs-2)}
.ekart > .ekart-durum:empty{display:none}
@media (max-width:720px){
  .ekart{padding:var(--a-2)}
  .ekart-cipler button,.ekart-dugmeler button{flex:1 1 auto;min-height:44px}
  .ekart-secenek{min-height:44px}
  .ekart-gorsel{max-width:100%}
}
`;
  document.head.append(stil);
  window.addEventListener('maestro-ekart', (e) => { try { isle(e.detail); } catch (h) { console.warn('ekart:', h); } });
}

// Sözleşme (2A): bilinmeyen türlerin çizicileri CIZICI'ye eklenebilir (yerleşik türler donmuş); bid yanıt isteğinin `b` alanıdır. Kartlar
// dışarı yalnız kopya olarak verilir; yanıt işlevi dışarı açılmaz.
if (typeof window !== 'undefined') {
  window.maestroEkart = Object.freeze({ CIZICI, kartlar: () => [...kartlar.values()].map((x) => kopya(x.k)),
    al: (id) => { const x = kartlar.get(id); return x ? kopya(x.k) : null; }, bid: () => bid });
}
