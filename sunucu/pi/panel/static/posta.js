// Maestro posta onayı: maestro-mail taslaklarının önizlemesi ve Gönder / Vazgeç.
// Önizleme (Kimden, Kime, Bilgi, Konu, ekler, uyarılar, gövde) sunucuda süzülmüş HTML'dir ve betiksiz, yalıtılmış bir
// çerçevede gösterilir: sandbox="" (betik, form, açılır pencere, üst sayfaya erişim yok) + içerik güvenlik ilkesi
// (hiçbir kaynak yüklenmez). Eylem çubuğu çerçevenin DIŞINDADIR; çerçevedeki içerik düğmelere dokunamaz.
// Sunucu olayları konsol.js'ten 'maestro-posta' olayıyla gelir: posta_ac | posta_durum | posta_kapat | posta_liste.
// Gönder / Vazgeç yalnız /api/posta/onay ucuna gider; sunucu Cloudflare Access belirtecini ve sahibin e-postasını doğrular.
const el = (ad, sinif, metin) => { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin != null) e.textContent = metin; return e; };
const dar = () => matchMedia('(max-width: 720px)').matches;
const ILK_BEKLEME = 1500, YENI_BEKLEME = 2500;   // pencere açılınca / içerik değişince düğmeler bu süre kapalı: okumadan basılmasın
const SILAH_SURE = 8000, SILAH_EN_AZ = 600;     // ikinci tıklama: en geç 8 sn içinde, en erken 0,6 sn sonra (çift tıklama sayılmaz)
const DURUM_AD = { bekliyor: 'Onay bekliyor', gonderiliyor: 'Gönderiliyor…', isleniyor: 'Siliniyor…', gonderildi: 'Gönderildi', vazgecildi: 'Vazgeçildi',
  degisti: 'Taslak değişti', hata: 'Gönderilemedi', belirsiz: 'Sonuç belirsiz' };
const IPUCU = { bekliyor: "Değiştirmek için Maestro'ya neyin değişeceğini söyleyin; yeni hâli bu pencerede görünür.",
  gonderiliyor: 'Gönderiliyor; bu pencereyi kapatmayın.', isleniyor: 'Taslak siliniyor…', gonderildi: 'İleti gönderildi. Pencereyi kapatabilirsiniz.',
  vazgecildi: 'Taslak silindi; hiçbir şey gönderilmedi.', degisti: 'Gösterilen hâl artık güncel değil; hiçbir şey gönderilmedi. Yeni önizlemeye bakın.',
  hata: 'Hiçbir şey gönderilmedi. Yeniden denemek için Maestro\'dan önizlemeyi yeniden yayınlamasını isteyin.',
  belirsiz: "Gönderilenler klasörünü denetleyin; ardından Maestro'dan önizlemeyi yeniden yayınlamasını isteyin." };
const CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'";

const stil = document.createElement('style');
stil.textContent = `
.pm{position:fixed;z-index:700;display:flex;flex-direction:column;width:min(780px,calc(100vw - 24px));height:min(80dvh,760px);min-width:300px;min-height:260px;
  max-width:calc(100vw - 12px);max-height:calc(100dvh - 12px);background:var(--yuzey-1);border:1px solid var(--uyari-orta);border-radius:var(--r-4);
  box-shadow:var(--golge);color:var(--metin);font:var(--fs-3)/1.5 var(--yazi-govde);resize:both;overflow:hidden;animation:pmBelir 180ms var(--egri)}
.pm.bitti{border-color:var(--cizgi-2)}
.pm[data-durum=gonderildi]{border-color:color-mix(in srgb,var(--iyi) 55%,transparent)}
.pm[data-durum=hata],.pm[data-durum=belirsiz]{border-color:var(--hata-orta)}
.pm.tam{left:6px!important;top:6px!important;width:calc(100vw - 12px)!important;height:calc(100dvh - 12px)!important;resize:none}
@keyframes pmBelir{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.pm-bas{display:flex;align-items:center;gap:var(--a-2);padding:6px 6px 6px var(--a-3);border-bottom:1px solid var(--cizgi);cursor:grab;user-select:none;touch-action:none;flex:none;background:var(--yuzey-0)}
.pm-bas:active{cursor:grabbing}
.pm-tur{font:600 var(--fs-1) var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--uyari);flex:none}
.pm.bitti .pm-tur{color:var(--metin-2)}
.pm-ad{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font:600 var(--fs-4)/1.3 var(--yazi-baslik)}
.pm-bas button{flex:none;width:var(--dokunma);height:var(--dokunma);margin:0;border:1px solid transparent;background:none;color:var(--metin-2);font:15px/1 var(--yazi-govde);cursor:pointer;border-radius:var(--r-1)}
.pm-bas button:hover{color:var(--metin);background:var(--yuzey-3)}
.pm-bas button.kapat:hover{color:var(--hata);border-color:var(--hata-orta)}
.pm-not{flex:none;padding:var(--a-2) var(--a-3);border-bottom:1px solid var(--cizgi);font-size:var(--fs-2);color:var(--uyari);background:var(--uyari-zayif);overflow-wrap:anywhere}
.pm[data-durum=gonderildi] .pm-not{color:var(--iyi);background:var(--iyi-zayif)}
.pm[data-durum=vazgecildi] .pm-not{color:var(--metin-2);background:transparent}
.pm[data-durum=hata] .pm-not,.pm[data-durum=belirsiz] .pm-not{color:var(--hata);background:var(--hata-zayif)}
.pm-govde{flex:1;min-height:0;background:var(--yuzey-2)}
.pm-cerceve{width:100%;height:100%;border:0;display:block;background:var(--yuzey-2)}
.pm-cubuk{flex:none;display:flex;flex-wrap:wrap;align-items:center;gap:var(--a-2) var(--a-3);padding:var(--a-2) var(--a-3);border-top:1px solid var(--cizgi);background:var(--yuzey-1)}
.pm-durum{display:flex;align-items:center;gap:var(--a-2);flex:none;font:600 var(--fs-1) var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--uyari)}
.pm-durum i{width:7px;height:7px;border-radius:50%;background:currentColor;flex:none}
.pm[data-durum=gonderiliyor] .pm-durum,.pm[data-durum=isleniyor] .pm-durum{color:var(--vurgu)}
.pm[data-durum=gonderildi] .pm-durum{color:var(--iyi)}
.pm[data-durum=vazgecildi] .pm-durum,.pm[data-durum=degisti] .pm-durum{color:var(--metin-2)}
.pm[data-durum=hata] .pm-durum,.pm[data-durum=belirsiz] .pm-durum{color:var(--hata)}
.pm-ipucu{flex:1;min-width:180px;font-size:var(--fs-2);color:var(--metin-2)}
.pm-dugmeler{display:flex;gap:var(--a-2);margin-left:auto;flex:none}
.pm-dugmeler button{min-height:var(--dokunma);padding:0 var(--a-4);font:600 var(--fs-3)/1 var(--yazi-ust);cursor:pointer;border-radius:var(--r-2);white-space:nowrap;
  transition:background var(--sure) var(--egri),border-color var(--sure) var(--egri)}
.pm-gonder{background:var(--vurgu);border:1px solid var(--vurgu);color:var(--vurgu-ustu)}
.pm-gonder.silahli{background:var(--uyari);border-color:var(--uyari);color:var(--zemin)}
.pm-vazgec{background:transparent;border:1px solid var(--hata-orta);color:var(--hata)}
.pm-vazgec.silahli{background:var(--hata-zayif)}
.pm-dugmeler button:disabled{opacity:.4;cursor:default}
@media (max-width:760px){
  .pm{left:6px!important;right:6px;top:auto!important;bottom:calc(6px + env(safe-area-inset-bottom));width:auto!important;height:min(84dvh,720px)!important;resize:none}
  .pm.tam{top:calc(6px + env(safe-area-inset-top))!important;height:calc(100dvh - 12px - env(safe-area-inset-top) - env(safe-area-inset-bottom))!important}
  .pm-bas button{width:40px;height:40px;font-size:18px}
  .pm-dugmeler{order:2;flex:1 1 100%;margin-left:0}
  .pm-dugmeler button{flex:1;min-height:46px;padding:0 var(--a-2)}
  .pm-ipucu{order:3;flex-basis:100%;min-width:0}
}
@media (prefers-reduced-motion:reduce){.pm{animation:none}}
`;
document.head.append(stil);

const acik = new Map();          // tid -> pencere kaydı
let zSira = 700, basamak = 0;

// Çerçeve ayrı bir belgedir; index.html :root değişkenleri ulaşmaz: zemin --yuzey-2'nin değeri (#0E1124) burada elle yazılı.
function sarmala(html) {         // çerçevenin belgesi: süzülmüş önizleme + kaynak yükletmeyen ilke; bağlantılar açılmaz (açılır pencere izni yok)
  return `<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}">`
    + `<meta name="referrer" content="no-referrer"><base target="_blank"><style>html{color-scheme:dark}html,body{margin:0;background:#0E1124}body{padding:12px}</style>`
    + `</head><body>${html}</body></html>`;
}
function odakla(k) { k.kok.style.zIndex = ++zSira; }

function kur(p) {
  const kok = el('section', 'pm'); kok.setAttribute('role', 'dialog');
  const bas = el('div', 'pm-bas'), tur = el('span', 'pm-tur', 'posta onayı'), ad = el('span', 'pm-ad');
  const buyut = el('button', null, '▢'), kapatD = el('button', 'kapat', '✕');
  buyut.type = kapatD.type = 'button'; buyut.title = 'Büyüt / küçült'; kapatD.title = 'Kapat (taslak durur, Slack\'teki onay geçerli kalır)';
  bas.append(tur, ad, buyut, kapatD);
  const not = el('div', 'pm-not'); not.hidden = true; not.setAttribute('role', 'status');
  const govde = el('div', 'pm-govde'), cerceve = el('iframe', 'pm-cerceve');
  cerceve.setAttribute('sandbox', ''); cerceve.referrerPolicy = 'no-referrer'; cerceve.title = 'E-posta önizlemesi'; cerceve.loading = 'eager';
  govde.append(cerceve);
  const cubuk = el('div', 'pm-cubuk'), durum = el('div', 'pm-durum'), durumYazi = el('span'), ipucu = el('div', 'pm-ipucu');
  durum.setAttribute('aria-live', 'polite'); durum.append(el('i'), durumYazi);
  const dugmeler = el('div', 'pm-dugmeler'), vazgec = el('button', 'pm-vazgec', 'Vazgeç'), gonder = el('button', 'pm-gonder', 'Gönder');
  vazgec.type = gonder.type = 'button'; vazgec.title = 'Taslağı sil; hiçbir şey gönderilmez'; gonder.title = 'Gösterilen hâliyle gönder';
  dugmeler.append(vazgec, gonder); cubuk.append(durum, dugmeler, ipucu);
  kok.append(bas, not, govde, cubuk);
  const k = { kok, ad, not, cerceve, durumYazi, ipucu, gonder, vazgec, p, silah: null, silahT: 0, silahZ: 0, kilitT: Date.now() + ILK_BEKLEME, kilitZ: 0, istekte: false };
  const w = Math.min(780, innerWidth - 24), h = Math.min(innerHeight * 0.8, 760), kay = (basamak++ % 5) * 28;
  kok.style.left = Math.max(8, Math.min(innerWidth - w - 8, (innerWidth - w) / 2 + kay - 40)) + 'px';
  kok.style.top = Math.max(8, Math.min(innerHeight - h - 8, (innerHeight - h) / 2 + kay - 50)) + 'px';
  buyut.addEventListener('click', () => kok.classList.toggle('tam'));
  bas.addEventListener('dblclick', (e) => { if (e.target.tagName !== 'BUTTON') kok.classList.toggle('tam'); });
  kapatD.addEventListener('click', () => kapat(k.p.tid, true));
  kok.addEventListener('pointerdown', () => odakla(k), true);
  bas.addEventListener('pointerdown', (e) => {                         // sürükleme (dar ekranda alttan açılan sabit pencere)
    if (e.target.tagName === 'BUTTON' || kok.classList.contains('tam') || dar()) return;
    const r = kok.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top; bas.setPointerCapture(e.pointerId);
    const kaydir = (o) => { kok.style.left = Math.min(Math.max(90 - r.width, o.clientX - dx), innerWidth - 90) + 'px'; kok.style.top = Math.min(Math.max(4, o.clientY - dy), innerHeight - 36) + 'px'; };
    const birak = () => { bas.removeEventListener('pointermove', kaydir); bas.removeEventListener('pointerup', birak); bas.removeEventListener('pointercancel', birak); };
    bas.addEventListener('pointermove', kaydir); bas.addEventListener('pointerup', birak); bas.addEventListener('pointercancel', birak);
  });
  gonder.addEventListener('click', () => {
    if (gonder.disabled) return;
    if (k.p.uyari_sayisi > 0 && k.silah !== 'gonder') { silahla(k, 'gonder'); return; }
    if (k.silah === 'gonder' && Date.now() - k.silahT < SILAH_EN_AZ) return;
    istek(k, 'gonder');
  });
  vazgec.addEventListener('click', () => {
    if (vazgec.disabled) return;
    if (k.silah !== 'vazgec') { silahla(k, 'vazgec'); return; }
    if (Date.now() - k.silahT < SILAH_EN_AZ) return;
    istek(k, 'vazgec');
  });
  document.body.append(kok);
  return k;
}

function silahla(k, ne) {
  silahCoz(k);
  k.silah = ne; k.silahT = Date.now();
  const b = ne === 'gonder' ? k.gonder : k.vazgec;
  b.classList.add('silahli'); b.textContent = ne === 'gonder' ? 'Uyarılara rağmen gönder' : 'Silinsin mi? Tekrar basın';
  k.silahZ = setTimeout(() => silahCoz(k), SILAH_SURE);
}
function silahCoz(k) {
  clearTimeout(k.silahZ); k.silah = null;
  k.gonder.classList.remove('silahli'); k.vazgec.classList.remove('silahli');
  k.gonder.textContent = 'Gönder'; k.vazgec.textContent = 'Vazgeç';
}

function guncelle(k) {
  const p = k.p, d = p.durum || 'bekliyor', bekliyor = d === 'bekliyor';
  k.kok.dataset.durum = d; k.kok.classList.toggle('bitti', !bekliyor && d !== 'gonderiliyor' && d !== 'isleniyor');
  k.durumYazi.textContent = (DURUM_AD[d] || d) + (bekliyor && p.uyari_sayisi ? ` · ${p.uyari_sayisi} uyarı` : '');
  k.not.textContent = p.not || ''; k.not.hidden = !p.not;
  k.ipucu.textContent = IPUCU[d] || '';
  const kalan = k.kilitT - Date.now();
  k.gonder.disabled = k.vazgec.disabled = !bekliyor || k.istekte || kalan > 0;
  if (!bekliyor) silahCoz(k);
  clearTimeout(k.kilitZ);
  if (bekliyor && kalan > 0) k.kilitZ = setTimeout(() => guncelle(k), kalan + 30);
}

function ac(p) {
  if (!p || !/^t_[0-9a-f]{10}$/.test(p.tid || '')) return;
  let k = acik.get(p.tid);
  const yeni = !k;
  if (yeni) { k = kur(p); acik.set(p.tid, k); }
  const icerikYeni = yeni || k.p.surum !== p.surum || k.p.html !== p.html;
  if (!yeni && k.p.ozet !== p.ozet) { k.kilitT = Date.now() + YENI_BEKLEME; silahCoz(k); }   // yeni hâl okunmadan gönderilmesin
  k.p = p;
  k.ad.textContent = p.konu || '(konu yok)';
  k.kok.setAttribute('aria-label', 'E-posta onayı: ' + (p.konu || 'konu yok'));
  if (icerikYeni) k.cerceve.srcdoc = sarmala(String(p.html || ''));
  guncelle(k); odakla(k);
}

function kapat(tid, bildir = false) {
  const k = acik.get(tid); if (!k) return;
  clearTimeout(k.kilitZ); clearTimeout(k.silahZ); k.kok.remove(); acik.delete(tid);
  if (bildir) fetch('/api/posta/kapat', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tid }) }).catch(() => {});
}

async function istek(k, islem) {
  const surum = k.p.surum, tid = k.p.tid;
  silahCoz(k); k.istekte = true;
  k.p = { ...k.p, durum: islem === 'gonder' ? 'gonderiliyor' : 'isleniyor', not: '' }; guncelle(k);
  let r = null, j = {};
  try {
    r = await fetch('/api/posta/onay', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' }, body: JSON.stringify({ tid, ozet: k.p.ozet, islem }) });
    j = await r.json().catch(() => ({}));
  } catch { j = { neden: 'bağlantı koptu; sonuç gelince burada görünür' }; }
  k.istekte = false;
  if (acik.get(tid) !== k || k.p.surum !== surum) return;            // bu arada yeni önizleme geldi: o geçerli
  if (r && r.ok) k.p = { ...k.p, durum: j.durum || 'hata', not: j.not || '' };
  else if (j.durum && DURUM_AD[j.durum]) k.p = { ...k.p, durum: j.durum, not: j.neden || '' };
  else if (k.p.durum === 'gonderiliyor' || k.p.durum === 'isleniyor') k.p = { ...k.p, durum: r ? 'bekliyor' : k.p.durum, not: 'İşlem yapılmadı: ' + (j.neden || ('HTTP ' + (r ? r.status : '?'))) };
  guncelle(k);
}

window.addEventListener('maestro-posta', (e) => {
  const o = e.detail || {};
  if (o.t === 'posta_ac') ac(o.p);
  else if (o.t === 'posta_durum') { const k = acik.get(o.tid); if (k) { k.p = { ...k.p, durum: o.durum, not: o.not || '' }; guncelle(k); } }
  else if (o.t === 'posta_kapat') kapat(o.tid, false);
  else if (o.t === 'posta_liste') {
    const gelen = new Set((o.liste || []).map((p) => p.tid));
    for (const tid of [...acik.keys()]) if (!gelen.has(tid)) kapat(tid, false);
    for (const p of o.liste || []) ac(p);
  }
});
addEventListener('resize', () => {
  for (const k of acik.values()) if (!k.kok.classList.contains('tam') && !dar()) {
    const r = k.kok.getBoundingClientRect();
    k.kok.style.left = Math.min(Math.max(6 - r.width + 90, r.left), innerWidth - 90) + 'px';
    k.kok.style.top = Math.min(Math.max(6, r.top), innerHeight - 40) + 'px';
  }
});

window.maestroPosta = { liste: () => [...acik.values()].map((k) => ({ tid: k.p.tid, durum: k.p.durum, konu: k.p.konu })),
  odakla: (tid) => { const k = acik.get(tid); if (!k) return false; odakla(k); return true; } };   // taslak kartı (ekart.js, 2D): açık pencereyi öne alır; göndermez
