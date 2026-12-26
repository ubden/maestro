// saglayici.js — Ayarlar → Bağlantılar → "Sağlayıcılar" (2026-12-10; Ubden Ortak 0.5.0): dış sağlayıcıların (OpenAI, ElevenLabs) anahtar
// durumu, özellikleri ve modelleri, aylık / günlük tavanı, bu ay ve bugünkü harcaması (özellik kırılımıyla), sınama ve ANAHTAR DÖNDÜRME.
// Veri panelin vekilinden gelir: GET /api/ortak/saglayici (aynı kaynak; anahtar DEĞERİ hiçbir yanıtta yoktur, yalnız son 4 karakter).
// Yazan uçlar sahibinin kapısındadır (X-Maestro-Posta: 1 + Cloudflare Access): POST /api/ortak/saglayici/<ad> (tavanlar), …/sina, …/anahtar.
// ANAHTAR: parola alanındaki değer YALNIZ bir kez, bu sayfadan panelin kapılı vekiline POST edilir; gönderilmeden önce alan boşaltılır;
// değer tarayıcı deposuna (localStorage / sessionStorage / IndexedDB), adres çubuğuna, günlüğe ya da Maestro'nun oturumuna yazılmaz, yanıtta
// geri gelmez. Servis anahtarı sağlayıcıda doğrular, şifreli saklar ve dağıtımla gelen değerin önüne koyar; Infisical'e servis YAZAMAZ
// (yanıt nereye yazılacağını söyler). Bütün veri metni textContent ile basılır.

// ====================================================================================================== saf kısım (DOM yok)
export const SAGLAYICI_AD = { openai: 'OpenAI', elevenlabs: 'ElevenLabs' };
export const OZELLIK_AD = { gomme: 'Gömme (anlam araması)', ocr: 'Görsel okuma (OCR)', gorsel: 'Görsel üretimi', ses: 'Ses üretimi', sina: 'Sınama', 'gomme-sorgu': 'Arama sorgusu gömmesi' };
export function usdYazi(v) {                             // 0.01085982 → "0,0109"; 12.5 → "12,50"; geçersiz → "0"
  const n = Number(v); if (!Number.isFinite(n) || n <= 0) return '0';
  return (n < 1 ? n.toFixed(4) : n.toFixed(2)).replace('.', ',');
}
export function oranYuzde(harcanan, tavan) {             // çubuk doluluğu 0..100 (tavan yoksa 0)
  const h = Number(harcanan), t = Number(tavan);
  return Number.isFinite(h) && Number.isFinite(t) && t > 0 ? Math.max(0, Math.min(100, Math.round(h / t * 1000) / 10)) : 0;
}
export function zamanYazi(iso) {                         // "10.12.2026 03:31" (ayarlı iş saat dilimi); geçersiz → ''
  const t = Date.parse(iso || ''); if (!Number.isFinite(t)) return '';
  const p = Object.fromEntries(new Intl.DateTimeFormat('tr-TR', { timeZone: globalThis.maestroGenel?.is, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return `${p.day}.${p.month}.${p.year} ${p.hour}:${p.minute}`;
}
export function anahtarYazi(a) {                         // anahtar durumu → {var, yazi}
  if (!a || !a.var) return { var: false, yazi: 'anahtar yok' };
  return { var: true, yazi: ['anahtar var', a.son4 ? '…' + a.son4 : '', a.kaynak === 'konsol' ? 'konsoldan döndürüldü' : a.kaynak === 'ortam' ? 'dağıtımla geldi (Infisical)' : '',
    a.dogrulama ? 'son doğrulama ' + zamanYazi(a.dogrulama) : 'henüz doğrulanmadı'].filter(Boolean).join(' · ') };
}
export function anahtarGecerli(deger) { const d = String(deger == null ? '' : deger).trim(); return d.length >= 20 && d.length <= 400 && /^[\x21-\x7e]+$/.test(d); }
export function tavanCoz(metin, ust) {                   // "20" | "12,5" → sayı; boş / geçersiz / aralık dışı → null
  const n = Number(String(metin == null ? '' : metin).trim().replace(',', '.'));
  return String(metin).trim() !== '' && Number.isFinite(n) && n >= 0 && n <= ust ? Math.round(n * 10000) / 10000 : null;
}
export function sinaNotu(ad) { return ad === 'openai' ? 'küçük bir gömme çağrısı yapar (yaklaşık 0,000001 USD); gerçek maliyet sonuçta yazılır' : 'ücretsiz bir abonelik sorgusu yapar'; }
export function durumCipi(s, esik) {                     // kartın genel durumu: {yazi, tur: 'tamam' | 'uyari' | 'kapali' | 'hata'}
  if (!s || !s.anahtar || !s.anahtar.var) return { yazi: 'anahtar yok', tur: 'hata' };
  if (!s.etkin) return { yazi: 'kapalı', tur: 'kapali' };
  const o = oranYuzde(s.harcama && s.harcama.ay_usd, s.sinir && s.sinir.aylik_usd), g = oranYuzde(s.harcama && s.harcama.bugun_usd, s.sinir && s.sinir.gunluk_usd), e = (Number(esik) || 0.8) * 100;
  if (o >= 100 || g >= 100) return { yazi: 'tavan doldu', tur: 'hata' };
  if (o >= e || g >= e) return { yazi: 'tavana yakın', tur: 'uyari' };
  return { yazi: 'açık', tur: 'tamam' };
}

// ====================================================================================================== sayfa (tarayıcı)
function kur() {
  const yuva = document.getElementById('ayMcp');
  if (!yuva || document.getElementById('aySaglayici')) return;
  const YAZ = { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' };
  function h(etiket, oz, ...cocuk) {
    const e = document.createElement(etiket);
    for (const [a, d] of Object.entries(oz || {})) {
      if (d == null || d === false) continue;
      if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f); else e.setAttribute(a, d === true ? '' : d);
    }
    for (const c of cocuk.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
    return e;
  }
  async function istek(yol, govde) {
    let r = null, j = {};
    try { r = await fetch(yol, { method: govde ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', headers: govde ? YAZ : {}, body: govde ? JSON.stringify(govde) : undefined }); j = await r.json().catch(() => ({})); }
    catch { return { tamam: false, http: 0, neden: 'Panele ulaşılamadı; bağlantıyı denetle.' }; }
    return r.ok && j.tamam !== false ? { ...j, tamam: true, http: r.status } : { ...j, tamam: false, http: r.status, neden: j.neden || ('HTTP ' + r.status) };
  }
  const kapi = (j, ne) => (j.http === 403 ? ne + ' yalnız sahibinin doğrulanmış oturumundan yapılır: ' + (j.neden || '') : (j.neden || 'yapılamadı'));
  const liste = h('div', { class: 'sg-liste' }), ust = h('div', { class: 'sg-ust' }, h('h4', null, 'Sağlayıcılar'),
    h('small', null, 'Dış servislerin anahtarı, tavanı ve harcaması. Tavanlar serttir: dolunca o sağlayıcıya çağrı yapılmaz.'));
  const kok = h('div', { class: 'sg', id: 'aySaglayici', 'data-ay-satir': true, 'data-ay-ara': 'sağlayıcı openai elevenlabs anahtar api key tavan harcama maliyet dolar gömme ocr ses sına döndür' }, ust, liste);
  yuva.after(kok);
  const S = { veri: null, acik: false, not: {} };          // not: {ad: {metin, tur}} (kartın altındaki son ileti)

  function cubuk(ad, harcanan, tavan) {
    const y = oranYuzde(harcanan, tavan);
    return h('div', { class: 'sg-cubuk-satir' }, h('span', null, ad), h('span', { class: 'sg-cubuk', role: 'img', 'aria-label': `${ad}: yüzde ${y}`, 'data-tur': y >= 100 ? 'hata' : y >= 80 ? 'uyari' : 'tamam' }, h('i', { style: `width:${y}%` })),
      h('b', null, tavan != null ? `${usdYazi(harcanan)} / ${usdYazi(tavan)} USD` : `${usdYazi(harcanan)} USD · tavan yok`));
  }
  function kart(s) {
    const ad = s.ad, a = anahtarYazi(s.anahtar), d = durumCipi(s, s.harcama && s.harcama.uyari_esigi), n = S.not[ad];
    const aylik = h('input', { type: 'text', inputmode: 'decimal', class: 'sg-girdi', value: s.sinir.aylik_usd != null ? String(s.sinir.aylik_usd).replace('.', ',') : '', 'aria-label': 'Aylık tavan (USD)', maxlength: '9' });
    const gunluk = h('input', { type: 'text', inputmode: 'decimal', class: 'sg-girdi', value: s.sinir.gunluk_usd != null ? String(s.sinir.gunluk_usd).replace('.', ',') : '', 'aria-label': 'Günlük tavan (USD)', maxlength: '9' });
    const not = h('p', { class: 'sg-not', role: 'status', hidden: !n, 'data-tur': n ? n.tur : null }, n ? n.metin : '');
    const bildir = (metin, tur) => { S.not[ad] = metin ? { metin, tur: tur || 'bilgi' } : null; not.textContent = metin || ''; not.dataset.tur = tur || 'bilgi'; not.hidden = !metin; };
    const calis = async (dugme, is) => { const eski = dugme.textContent; dugme.disabled = true; dugme.textContent = 'bekleyin…'; try { await is(); } finally { if (dugme.isConnected) { dugme.disabled = false; dugme.textContent = eski; } } };
    const kaydet = h('button', { type: 'button', class: 'sg-btn', on: { click: () => calis(kaydet, async () => {
      const g = { aylik_usd: tavanCoz(aylik.value, 5000), gunluk_usd: tavanCoz(gunluk.value, 1000) };
      if (g.aylik_usd == null || g.gunluk_usd == null) return bildir('Tavanlar sayı olmalı (aylık 0-5000, günlük 0-1000 USD).', 'hata');
      const j = await istek('/api/ortak/saglayici/' + ad, g);
      bildir(j.tamam ? 'Tavanlar kaydedildi.' : kapi(j, 'Tavan değişikliği'), j.tamam ? 'tamam' : 'hata'); if (j.tamam) yukle();
    }) } }, 'Tavanları kaydet');
    const sina = h('button', { type: 'button', class: 'sg-btn', title: 'Geçerli anahtarla ' + sinaNotu(ad), on: { click: () => calis(sina, async () => {
      const j = await istek(`/api/ortak/saglayici/${ad}/sina`, {});
      bildir(j.tamam ? `Çalışıyor: ${j.metin || ''}` + ` · maliyet ${usdYazi(j.usd)} USD · ${j.ms} ms` : kapi(j, 'Sınama'), j.tamam ? 'tamam' : 'hata'); if (j.tamam) yukle();
    }) } }, 'Sına');
    // ---- anahtar döndürme: değer alandan okunur, alan HEMEN boşaltılır, bir kez POST edilir; hiçbir yerde saklanmaz
    const alan = h('input', { type: 'password', class: 'sg-girdi sg-anahtar', autocomplete: 'new-password', spellcheck: 'false', autocapitalize: 'off', 'aria-label': SAGLAYICI_AD[ad] + ' yeni anahtarı', placeholder: 'Yeni anahtarı yapıştırın', maxlength: '400' });
    const dondur = h('button', { type: 'button', class: 'sg-btn sg-birincil', on: { click: () => calis(dondur, async () => {
      const deger = alan.value.trim(); alan.value = '';
      if (!anahtarGecerli(deger)) return bildir('Anahtar 20-400 karakter olmalı ve boşluk içermemeli.', 'hata');
      const j = await istek(`/api/ortak/saglayici/${ad}/anahtar`, { deger });
      bildir(j.tamam ? [`Anahtar doğrulandı ve değiştirildi (…${j.son4 || '????'}).`, j.dogrulama || '', j.infisical || ''].filter(Boolean).join(' ') : 'Anahtar DEĞİŞTİRİLMEDİ: ' + kapi(j, 'Anahtar değişikliği'), j.tamam ? 'tamam' : 'hata');
      if (j.tamam) yukle();
    }) } }, 'Doğrula ve değiştir');
    const kaldir = s.anahtar.kaynak === 'konsol' ? h('button', { type: 'button', class: 'sg-btn', on: { click: () => calis(kaldir, async () => {
      const j = await istek(`/api/ortak/saglayici/${ad}/anahtar`, { sil: true });
      bildir(j.tamam ? (j.metin || 'Saklanan anahtar kaldırıldı; dağıtımla gelen değer geçerli.') : kapi(j, 'Anahtar değişikliği'), j.tamam ? 'tamam' : 'hata'); if (j.tamam) yukle();
    }) } }, 'Saklanan anahtarı kaldır (dağıtım değerine dön)') : null;
    const yer = s.anahtar.infisical || '';               // anahtarın kasadaki yolu: servis bildirirse yazılır, sayfada varsayılanı yok
    const dondurB = h('details', { class: 'sg-anahtar-b' }, h('summary', null, 'Anahtarı döndür'),
      s.anahtar.dondurulebilir ? h('div', { class: 'sg-anahtar-govde' }, h('div', { class: 'sg-satir' }, alan, dondur), kaldir,
        h('small', null, `Değer yalnız bu istekte, bu sayfadan servise gider; tarayıcıda, panel günlüğünde ve Maestro'nun oturumunda tutulmaz, geri gösterilmez. Servis anahtarı sağlayıcıda doğrular, şifreli saklar ve dağıtımla gelen değerin önüne koyar. ${yer ? `Kalıcı olması için aynı değeri Infisical'e de yazın: ${yer} (servis Infisical'e yazamaz).` : 'Kalıcı olması için aynı değeri servisin dağıtım ayarına da yazın (servis oraya yazamaz).'}`))
        : h('div', { class: 'sg-anahtar-govde' }, h('small', null, 'Servis şu an konsoldan anahtar saklayamıyor (şifreleme sırrı tanımlı değil). Anahtarı ' + (yer ? 'Infisical\'de' : 'servisin dağıtım ayarında') + ' güncelleyip servisi yeniden dağıtın' + (yer ? ':' : '.')),
          yer ? h('code', { class: 'sg-komut' }, `Infisical: ${yer}`) : null));
    const ozellikler = s.ozellikler.length ? h('div', { class: 'sg-ozellikler' }, s.ozellikler.map((o) => h('span', { class: 'sg-ozellik', 'data-acik': String(o.acik), title: o.neden || null },
      (OZELLIK_AD[o.ad] || o.ad) + (o.model ? ' · ' + o.model : '') + (o.acik ? '' : ' · kapalı' + (o.neden ? ': ' + o.neden : '')))) ) : null;
    const kirilim = s.kullanim.length ? h('table', { class: 'sg-tablo' }, h('thead', null, h('tr', null, ['Özellik', 'Model', 'Çağrı', 'Bu ay (USD)', 'Bugün (USD)'].map((x, i) => h('th', { scope: 'col', class: i > 1 ? 'sg-sag' : null }, x)))),
      h('tbody', null, s.kullanim.slice(0, 8).map((k) => h('tr', null, h('td', null, OZELLIK_AD[k.ozellik] || k.ozellik), h('td', null, k.model || '—'), h('td', { class: 'sg-sag' }, String(k.cagri)), h('td', { class: 'sg-sag' }, usdYazi(k.usd)), h('td', { class: 'sg-sag' }, usdYazi(k.bugun_usd)))))) : h('small', { class: 'sg-bos' }, 'Bu ay kullanım yok.');
    const ses = s.ses ? h('div', { class: 'sg-ses' }, cubukSayi('Ses (bugün, karakter)', s.ses.bugun_karakter, s.ses.gunluk_sinir), cubukSayi('Efekt (bugün, sn)', s.ses.efekt_sn, s.ses.efekt_sinir_sn), cubukSayi('Müzik (bugün, sn)', s.ses.muzik_sn, s.ses.muzik_sinir_sn)) : null;
    return h('section', { class: 'sg-kart', 'data-ad': ad, 'aria-label': SAGLAYICI_AD[ad] || ad },
      h('div', { class: 'sg-bas' }, h('b', null, SAGLAYICI_AD[ad] || ad), h('span', { class: 'sg-cip', 'data-tur': d.tur }, d.yazi), h('span', { class: 'sg-anahtar-durum', 'data-var': String(a.var) }, a.yazi)),
      s.son_hata ? h('p', { class: 'sg-not', 'data-tur': 'hata' }, `Son hata (${zamanYazi(s.son_hata.zaman)}): ${s.son_hata.metin}`) : null,
      ozellikler,
      h('div', { class: 'sg-harcama' }, cubuk('Bu ay' + (s.harcama.ay ? ' (' + s.harcama.ay + ')' : ''), s.harcama.ay_usd, s.sinir.aylik_usd), cubuk('Bugün', s.harcama.bugun_usd, s.sinir.gunluk_usd)),
      ses, kirilim,
      h('div', { class: 'sg-satir sg-tavan' }, h('label', null, h('span', null, 'Aylık tavan (USD)'), aylik), h('label', null, h('span', null, 'Günlük tavan (USD)'), gunluk), kaydet, sina),
      h('small', { class: 'sg-aciklama' }, '"Sına" ' + sinaNotu(ad) + '.'),
      dondurB, not);
  }
  function cubukSayi(ad, deger, sinir) {
    const y = oranYuzde(deger, sinir);
    return h('div', { class: 'sg-cubuk-satir' }, h('span', null, ad), h('span', { class: 'sg-cubuk', role: 'img', 'aria-label': `${ad}: yüzde ${y}`, 'data-tur': y >= 100 ? 'hata' : y >= 80 ? 'uyari' : 'tamam' }, h('i', { style: `width:${y}%` })), h('b', null, `${deger} / ${sinir}`));
  }
  function ciz(hata) {
    if (hata) { liste.replaceChildren(h('p', { class: 'sg-not', 'data-tur': 'hata' }, hata), h('button', { type: 'button', class: 'sg-btn', on: { click: yukle } }, 'Yeniden dene')); return; }
    const acikDetay = new Set([...liste.querySelectorAll('details[open]')].map((d) => d.closest('.sg-kart') && d.closest('.sg-kart').dataset.ad));
    const yazilan = Object.fromEntries([...liste.querySelectorAll('.sg-kart')].map((k) => [k.dataset.ad, [...k.querySelectorAll('.sg-tavan input')].map((i) => i.value)]));
    liste.replaceChildren(...(S.veri.saglayicilar.length ? S.veri.saglayicilar.map(kart) : [h('small', { class: 'sg-bos' }, 'Tanımlı sağlayıcı yok.')]),
      ...(S.veri.fiyat_bakildi ? [h('small', { class: 'sg-aciklama' }, 'Harcama, servisin fiyat tablosundan hesaplanır (tablo tarihi ' + S.veri.fiyat_bakildi + '); sağlayıcının faturası esastır.')] : []));
    for (const k of liste.querySelectorAll('.sg-kart')) { if (acikDetay.has(k.dataset.ad)) k.querySelector('details').open = true; }
    void yazilan;
  }
  let no = 0;
  async function yukle() {
    const n = ++no;
    if (!S.veri) liste.replaceChildren(h('small', { class: 'sg-bos' }, 'yükleniyor…'));
    const j = await istek('/api/ortak/saglayici');
    if (n !== no) return;
    if (!j.tamam) { if (!S.veri) ciz(j.http === 404 ? 'Sağlayıcı ayarları için Ubden Ortak 0.5.0 gerekir; servis bu ucu henüz tanımıyor.' : (j.neden || 'Sağlayıcı durumu okunamadı.')); return; }
    S.veri = { saglayicilar: Array.isArray(j.saglayicilar) ? j.saglayicilar : [], fiyat_bakildi: j.fiyat_bakildi || '' };
    ciz();
  }
  window.addEventListener('maestro-ayarlar', (e) => { const d = e.detail || {}, acik = !!d.acik && (d.bolum === 'baglantilar' || d.bolum === '*'); if (acik && !S.acik) yukle(); S.acik = acik; });
  // Bölüm ilk kez görünür olduğunda da yüklenir (modül, Ayarlar açıldıktan SONRA yüklenmiş olabilir: açılış olayı kaçmıştır)
  if (typeof IntersectionObserver === 'function') new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting) && !S.veri) yukle(); }).observe(kok);
  window.maestroSaglayici = { yukle, durum: () => ({ yuklendi: !!S.veri, sayi: S.veri ? S.veri.saglayicilar.length : 0 }) };
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body) kur();
