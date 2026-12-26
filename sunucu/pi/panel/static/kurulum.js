// kurulum.js — Ayarlar → Kurulum: bu kurulumun adresleri, bütünleşmeleri ve sınırları. İki sekme: Maestro (bu cihaz) ve Ortak (servis).
// Veri panelin vekilinden gelir (GET /api/ortak/ayar?kapsam=maestro|ortak): satır, şema + geçerli değer + kaynak bilgisidir. Yazan uçlar
// sahibinin kapısındadır (X-Maestro-Posta: 1 + kimlik katmanı): POST /api/ortak/ayar/<kapsam> {degerler, surum, neden}, …/sina {degerler};
// geçmiş GET …/gecmis?ad=. `null` = varsayılana dön (konsoldaki değer silinir; ops.env, ortam ya da varsayılan geçerli olur).
// GİZLİ DEĞER: parola alanından YALNIZ bir kez okunur, istekten ÖNCE alan boşaltılır; tarayıcı deposuna, adrese, günlüğe, öğe özniteliğine ve
// bu modülün durumuna yazılmaz, yanıtta geri gelmez (yalnız "var" ve son 4 karakter). Bütün veri metni textContent ile basılır.
// Modülü tembel.js yalnız bu bölüm açılınca yükler.

// ====================================================================================================== saf kısım (DOM yok)
export const KAPSAM_AD = { maestro: 'Maestro', ortak: 'Ortak' };
export const KAYNAK_AD = { konsol: 'Konsol', ops: 'ops.env', ortam: 'Ortam', varsayilan: 'Varsayılan' };
export const UYGULA_AD = { panel: 'Konsol yeniden başlayınca geçerli', slack: 'Slack köprüsü yeniden başlayınca geçerli', merkez: 'Ajan merkezi yeniden başlayınca geçerli', yeniden: 'Ortak yeniden başlayınca geçerli' };
export const ORTAK_GRUP = { s3: 'S3 depolama', nobet: 'Nöbet ve zamanlayıcı', zincir: 'Zincir ve bekçi', asistan: 'Asistan ve dikkat', onay: 'Onay ve kart süreleri', posta: 'Posta, ön büro, Slack, görev',
  beceri: 'Beceri, inceleme, altyapı', ses: 'Ses, müzik, görsel, video', icerik: 'İçerik, OCR, özet, yazı, tarama', surec: 'Süreç' };
export const OPS_NOTU = 'Bu cihazda /etc/maestro/ops.env içinden değişir';
export const S3_UYARI = 'Eski dosyalar taşınmaz. Yeni kimlik aynı kovayı görmelidir. Eski anahtarı en az bir saat sonra iptal et; o ana dek başlamış yüklemeler onu kullanıyor olabilir.';
const HAYIR = ['', '0', 'hayir', 'hayır', 'kapali', 'kapalı', 'false', 'off', 'no', 'yok'];

export const gizliMi = (a) => !!(a && (a.gizli || a.sinif === 'gizli' || a.tur === 'gizli'));
export const kilitliMi = (a) => !!(a && (a.sinif === 'cihaz' || a.sinif === 'gizli'));      // yalnız cihazdan değişir: konsolda alan yok
export const maskeliMi = (v) => !!v && typeof v === 'object';                                // {var, son4}: değer sunucudan hiç gelmez
export const baslik = (a) => { const s = String(a.ad || a.aciklama || a.anahtar || ''); return s.charAt(0).toLocaleUpperCase('tr') + s.slice(1); };
export function maskeYazi(v) { return !v || !v.var ? 'yok' : v.son4 ? `var · son 4 …${v.son4}` : 'var'; }
export function degerYazi(a, v) {                        // değerin okunur biçimi (satırda, onayda ve geçmişte)
  if (maskeliMi(v)) return maskeYazi(v);
  if (v == null) return 'varsayılan';
  if (v === '') return 'boş';
  if (a && a.tur === 'evet_hayir') return HAYIR.includes(String(v).trim().toLowerCase()) ? 'Kapalı' : 'Açık';
  const s = String(v); return s.length > 160 ? s.slice(0, 157) + '…' : s;
}
export const alanDegeri = (a) => (maskeliMi(a.deger) || a.deger == null ? '' : a.tur === 'evet_hayir' ? (HAYIR.includes(String(a.deger).trim().toLowerCase()) ? '0' : '1') : String(a.deger));
export function rozetler(a) {                            // [{yazi, tur}]: kaynak her zaman ilk
  const l = [{ yazi: KAYNAK_AD[a.kaynak] || 'Varsayılan', tur: a.kaynak === 'konsol' ? 'konsol' : 'kaynak' }];
  if (a.cozulemedi) l.push({ yazi: 'Saklanan değer çözülemedi', tur: 'hata' });
  if (a.bekliyor) l.push({ yazi: 'Yeniden başlatma bekliyor', tur: 'uyari' });
  else if (UYGULA_AD[a.uygula] && !kilitliMi(a)) l.push({ yazi: UYGULA_AD[a.uygula], tur: 'bilgi' });
  if (a.farkli) l.push({ yazi: 'Dağıtımdakinden farklı', tur: 'bilgi' });
  return l;
}
export function ipucu(a) {                               // alanın altındaki tek satır: sınır, seçenek, varsayılan
  const l = [], v = a.varsayilan, ust = a.ust != null, alt = a.alt != null;
  if (['sayi', 'ondalik', 'aralik'].includes(a.tur) && (alt || ust)) l.push(alt && ust ? `${a.alt} ile ${a.ust} arasında` : alt ? `en az ${a.alt}` : `en çok ${a.ust}`);
  if (a.tur === 'liste') l.push('virgülle ayırın' + (a.secenek && a.secenek.length ? '; olabilecekler: ' + a.secenek.join(', ') : ''));
  if (a.tur === 'json') l.push('JSON');
  if (!gizliMi(a)) l.push('varsayılan: ' + (v == null ? 'servisin kendi değeri' : degerYazi(a, v)));
  return l.join(' · ');
}
export function dilimMi(ad) { if (!/^[A-Za-z][A-Za-z0-9_+-]*(?:\/[A-Za-z0-9_+-]+){0,2}$/.test(ad)) return false; try { new Intl.DateTimeFormat('en', { timeZone: ad }); return true; } catch { return false; } }
// Gönderilmeden önceki ön denetim: {deger} | {neden}. Son sözü sunucu söyler; burada yalnız kesin yanlış olan durdurulur.
export function denetle(a, metin, kapsam) {
  const v = String(metin == null ? '' : metin).trim();
  if (/[\u0000-\u0008\u000b-\u001f\u007f]/.test(v) || (a.tur !== 'json' && /[\n\t]/.test(v))) return { neden: 'Satır sonu ya da denetim karakteri içeremez.' };
  if (a.tur === 'gizli') return v.length >= (a.alt || 1) && v.length <= (a.ust || 8192) && /^[\x21-\x7e]+$/.test(v) ? { deger: v } : { neden: `${a.alt || 1}-${a.ust || 8192} karakter olmalı ve boşluk içermemeli.` };
  if (!v) return (kapsam === 'maestro' && a.varsayilan) || ['sayi', 'ondalik', 'evet_hayir'].includes(a.tur) ? { neden: 'Boş olamaz. Kaldırmak için "Varsayılana dön"ü kullanın.' } : { deger: '' };
  if (a.tur === 'sayi' || a.tur === 'ondalik') {
    const s = v.replace(',', '.');
    if (!/^-?\d{1,12}(?:\.\d{1,6})?$/.test(s)) return { neden: 'Sayı olmalı.' };
    if (a.tur === 'sayi' && !a.ondalik && s.includes('.')) return { neden: 'Tam sayı olmalı.' };
    if ((a.alt != null && Number(s) < a.alt) || (a.ust != null && Number(s) > a.ust)) return { neden: a.alt != null && a.ust != null ? `${a.alt} ile ${a.ust} arasında olmalı.` : a.alt != null ? `En az ${a.alt} olmalı.` : `En çok ${a.ust} olmalı.` };
    return { deger: s };
  }
  if (a.tur === 'adres' && !/^https?:\/\/[^\s/?#@]+(?:[/][^\s?#@]*)?$/.test(v)) return { neden: 'http:// ya da https:// ile başlayan adres olmalı (kullanıcı adı ve sorgu olmadan).' };
  if (a.tur === 'saat_dilimi' && !dilimMi(v)) return { neden: 'Saat dilimi adı olmalı (ör. Europe/Lisbon).' };
  if (a.tur === 'json') { try { const j = JSON.parse(v); if (!j || typeof j !== 'object') throw 0; } catch { return { neden: 'Geçerli bir JSON nesnesi ya da listesi olmalı.' }; } return { deger: v.replace(/\s*[\r\n]+\s*/g, ' ') }; }
  return { deger: v };
}
export const ayniMi = (a, v) => { const e = alanDegeri(a); return !maskeliMi(a.deger) && a.deger != null && (v === e || (['sayi', 'ondalik'].includes(a.tur) && Number(v) === Number(e.replace(',', '.')))); };
export const sinanirMi = (kapsam, a) => !kilitliMi(a) && (kapsam === 'ortak' || a.tur === 'adres');
export function duz(s) { return String(s == null ? '' : s).toLocaleLowerCase('tr').replace(/ı/g, 'i').normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
export function suzer(a, grupAd, sorgu) {                // süzgeç: sözcüklerin hepsi ad, açıklama, anahtar ya da grup adında geçmeli
  const m = duz([a.ad, a.aciklama, a.anahtar, String(a.anahtar || '').replace(/_/g, ' '), grupAd].join(' ')); return duz(sorgu).split(/\s+/).filter(Boolean).every((s) => m.includes(s));
}
// Satırlar → ekrandaki sıra. Yalnız kapalı kümelere ait ayarlar altta, kümesinin nedeniyle toplanır; S3 beşlisi tek kart olur (Ortak).
export function yerlestir(veri, kapsam) {
  const ad = kapsam === 'ortak' ? { ...ORTAK_GRUP, ...(veri.gruplar || {}) } : (veri.gruplar || {}), kume = Array.isArray(veri.kumeler) ? veri.kumeler : [];
  const kapaliYer = new Map();
  for (const a of veri.ayarlar || []) { const k = kume.filter((x) => (x.ayar || []).includes(a.anahtar)); if (k.length && k.every((x) => !x.acik)) kapaliYer.set(a.anahtar, k[0].id); }
  const gruplar = new Map(Object.keys(ad).map((id) => [id, { id, ad: ad[id], ayarlar: [], s3: [] }]));
  for (const a of veri.ayarlar || []) {
    if (kapaliYer.has(a.anahtar)) continue;
    const id = a.grup || 'diger'; if (!gruplar.has(id)) gruplar.set(id, { id, ad: ad[id] || (id === 'diger' ? 'Diğer' : id), ayarlar: [], s3: [] });
    gruplar.get(id)[a.kume === 's3' && kapsam === 'ortak' ? 's3' : 'ayarlar'].push(a);
  }
  return { gruplar: [...gruplar.values()].filter((g) => g.ayarlar.length || g.s3.length),
    kapali: kume.filter((k) => !k.acik).map((k) => ({ id: k.id, ad: k.ad || k.id, neden: k.neden || 'bu kurulumda açık değil', ayarlar: (veri.ayarlar || []).filter((a) => kapaliYer.get(a.anahtar) === k.id) })) };
}
export function sureYazi(sn) { const n = sn == null ? NaN : Number(sn); if (!Number.isFinite(n) || n < 0) return ''; return n < 90 ? 'az önceki' : n < 5400 ? `${Math.round(n / 60)} dakika önceki` : n < 129600 ? `${Math.round(n / 3600)} saat önceki` : `${Math.round(n / 86400)} gün önceki`; }
export function kapsamDurumu(kapsam, j) {                // ekranın durumu: {salt, bant: {tur, yazi} | null, bos}
  if (kapsam === 'maestro') {
    if (j.kurulu === false) return { salt: true, bant: { tur: 'bilgi', yazi: 'Ayarlar bu cihazdaki ops.env dosyasından gelir. Konsoldan değiştirmek için Ortak bağlı olmalıdır.' }, bos: false };
    if (j.erisim === false) { const s = sureYazi(j.yas_sn); return { salt: true, bant: { tur: 'uyari', yazi: "Ortak'a ulaşılamıyor; " + (s ? `${s} kopya kullanılıyor.` : 'ops.env ve varsayılan değerler kullanılıyor.') + ' Ayarlar şu an yalnız okunur.' }, bos: false }; }
    return { salt: false, bant: j.uyari ? { tur: 'uyari', yazi: String(j.uyari) } : null, bos: false };
  }
  if (j.kurulu === false) return { salt: true, bant: { tur: 'bilgi', yazi: 'Bu kurulumda Ortak bağlı değil. Ortak bağlanınca servisin ayarları burada görünür.' }, bos: true };
  if (j.erisim === false) return { salt: true, bant: { tur: 'hata', yazi: "Ortak'a ulaşılamıyor. Servisin ayarları yalnız servis açıkken görünür ve değişir." }, bos: true };
  return { salt: false, bant: j.uyari ? { tur: 'uyari', yazi: String(j.uyari) } : null, bos: false };
}
export function hataYazi(j, ne) {                        // başarısız yanıt → sahibine tek cümle
  if (j.http === 403) return `${ne} yalnız sahibinin doğrulanmış oturumundan yapılır. ${j.neden || ''}`.trim();
  if (j.http === 404 && !j.neden) return 'Panelin ya da servisin kurulu sürümü bu ekranı desteklemiyor.';
  return j.neden || j.metin || 'Yapılamadı.';
}
export function cakismaYazi(a, eskiDeger) {              // 409'dan sonra, yenilenmiş satırla
  return JSON.stringify(a.deger) === JSON.stringify(eskiDeger) ? 'Bu arada başka bir ayar değişti; bu ayarın değeri aynı. Yeniden Kaydet deyin.'
    : `Bu ayar siz bakarken değişti. Şimdiki değer: ${degerYazi(a, a.deger)}. Yazdığınız metin duruyor; yine de onu istiyorsanız Kaydet deyin.`;
}
export function zamanYazi(iso) {                         // "10.12.2026 03:31" (ayarlı iş saat dilimi); geçersiz → ''
  const t = Date.parse(iso || ''); if (!Number.isFinite(t)) return '';
  return new Intl.DateTimeFormat('tr-TR', { timeZone: globalThis.maestroGenel?.is, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(t));
}
export function gecmisSatiri(a, k) {                     // geçmiş kaydı → {ne, alt, don}: don = dönülebilecek önceki değer (gizlide ve boşta yok)
  const son4 = (s) => (s ? '…' + s : 'yok'), g = gizliMi(a), eski = g ? son4(k.eski_son4) : degerYazi(a, k.eski), yeni = k.eylem === 'varsayilan' ? 'varsayılan' : g ? son4(k.yeni_son4) : degerYazi(a, k.yeni);
  return { ne: `${eski} → ${yeni}`, alt: [zamanYazi(k.zaman), k.kaynak, k.neden].filter(Boolean).join(' · '), don: !g && !kilitliMi(a) && typeof k.eski === 'string' && k.eski !== a.deger ? k.eski : null };
}

// ====================================================================================================== sayfa (tarayıcı)
function kur() {
  const yuva = document.getElementById('ayKurulum');
  if (!yuva || document.getElementById('kurulumKok')) return;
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
    try { r = await fetch(yol, { method: govde ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', headers: govde ? YAZ : {}, body: govde ? JSON.stringify(govde) : undefined }); j = (await r.json().catch(() => ({}))) || {}; }
    catch { return { tamam: false, http: 0, neden: 'Panele ulaşılamadı; bağlantıyı denetleyin.' }; }
    return r.ok && j.tamam !== false ? { ...j, tamam: true, http: r.status } : { ...j, tamam: false, http: r.status };
  }
  const UC = (kapsam, son) => '/api/ortak/ayar/' + kapsam + (son || '');
  // taslak ve not yalnız bellektedir; GİZLİ alanın değeri buraya hiç girmez
  const S = { kapsam: 'maestro', acik: false, suz: '', no: 0, K: Object.fromEntries(Object.keys(KAPSAM_AD).map((k) => [k, { veri: null, hata: '', bekliyor: false, taslak: new Map(), not: new Map(), oge: new Map(), grup: new Set(), duzen: '' }])) };

  // ---------- iskelet ----------
  const duyuru = h('p', { class: 'kr-duyuru', role: 'status', 'aria-live': 'polite' });
  const soyle = (metin) => { duyuru.textContent = metin; };
  const sekme = {}, pano = {};
  for (const [id, ad] of Object.entries(KAPSAM_AD)) {
    sekme[id] = h('button', { type: 'button', role: 'tab', id: 'kr-s-' + id, class: 'kr-sekme', 'aria-controls': 'kr-p-' + id, on: { click: () => sec(id) } }, ad);
    pano[id] = h('div', { role: 'tabpanel', id: 'kr-p-' + id, class: 'kr-pano', 'aria-labelledby': 'kr-s-' + id });
  }
  const sekmeler = h('div', { class: 'kr-sekmeler', role: 'tablist', 'aria-label': 'Kimin ayarları', on: { keydown: (e) => {
    const l = Object.keys(KAPSAM_AD), i = l.indexOf(S.kapsam), y = { ArrowRight: (i + 1) % l.length, ArrowLeft: (i + l.length - 1) % l.length, Home: 0, End: l.length - 1 }[e.key];
    if (y === undefined) return; e.preventDefault(); sec(l[y]); sekme[l[y]].focus();
  } } }, Object.values(sekme));
  const suz = h('input', { type: 'search', class: 'kr-girdi kr-suz', placeholder: 'Ayar ara', 'aria-label': 'Kurulum ayarlarında ara', autocomplete: 'off', spellcheck: 'false', on: { input: () => { S.suz = suz.value; suzgec(); } } });
  const kok = h('div', { class: 'kr', id: 'kurulumKok', 'data-ay-satir': true, 'data-ay-ara': 'kurulum ortak s3 kova bölge erişim anahtarı slack posta grafana zabbix github saat dilimi hitap adres ops.env varsayılan geçmiş' }, h('div', { class: 'kr-ust' }, sekmeler, suz), duyuru, Object.values(pano));
  yuva.replaceChildren(kok);

  // ---------- satır parçaları ----------
  const kilit = () => {
    const NS = 'http://www.w3.org/2000/svg', s = document.createElementNS(NS, 'svg'), y = document.createElementNS(NS, 'path');
    for (const [a, d] of Object.entries({ viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.8', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' })) s.setAttribute(a, d);
    y.setAttribute('d', 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3'); s.append(y); return s;
  };
  const rozetCiz = (a) => rozetler(a).map((r) => h('span', { class: 'kr-rozet', 'data-tur': r.tur }, r.yazi));
  const dugme = (yazi, is, ek) => h('button', { type: 'button', class: 'kr-btn' + (ek && ek.sinif ? ' ' + ek.sinif : ''), title: ek && ek.title, 'aria-expanded': ek && ek.genis, on: { click: is } }, yazi);
  function dilimListesi() {                              // saat dilimi önerileri: ilk odakta bir kez kurulur
    if (document.getElementById('kr-dilimler') || typeof Intl.supportedValuesOf !== 'function') return;
    kok.append(h('datalist', { id: 'kr-dilimler' }, Intl.supportedValuesOf('timeZone').map((d) => { const o = h('option'); o.value = d; return o; })));
  }
  function alanCiz(a, oz) {                              // türüne göre alan; değer hiçbir zaman öznitelikle değil `value` özelliğiyle verilir
    const v = alanDegeri(a);
    let e;
    if (gizliMi(a)) return h('input', { type: 'password', class: 'kr-girdi', autocomplete: 'new-password', spellcheck: 'false', autocapitalize: 'off', maxlength: String(a.ust || 8192), placeholder: 'Yeni değeri yapıştırın', ...oz });
    if (a.tur === 'evet_hayir' || a.tur === 'secim') {
      const l = a.tur === 'evet_hayir' ? [['1', 'Açık'], ['0', 'Kapalı']] : (a.secenek || []).map((s) => [s, s === '' ? 'boş' : s]);
      for (const d of [v, a.tur === 'secim' && a.varsayilan === '' ? '' : v]) if (!l.some(([x]) => x === d)) l.unshift([d, d === '' ? 'seçilmedi' : d]);
      e = h('select', { class: 'kr-girdi', ...oz }, l.map(([d, y]) => { const o = h('option', null, y); o.value = d; return o; }));
    } else if (a.tur === 'json' || v.length > 90) e = h('textarea', { class: 'kr-girdi', rows: '4', spellcheck: 'false', ...oz });
    else e = h('input', { type: 'text', class: 'kr-girdi', autocomplete: 'off', spellcheck: 'false', autocapitalize: 'off', inputmode: a.tur === 'sayi' && !a.ondalik ? 'numeric' : a.tur === 'sayi' || a.tur === 'ondalik' ? 'decimal' : a.tur === 'adres' ? 'url' : null,
      list: a.tur === 'saat_dilimi' ? 'kr-dilimler' : null, on: a.tur === 'saat_dilimi' ? { focus: dilimListesi } : null, ...oz });
    e.value = v;
    return e;
  }
  const notCiz = (n) => h('div', { class: 'kr-not', 'data-tur': n.tur, tabindex: '-1' }, h('span', null, n.metin),
    n.adimlar && n.adimlar.length ? h('ol', { class: 'kr-adimlar' }, n.adimlar.map((x) => h('li', { 'data-tamam': String(!!x.tamam) }, h('b', null, x.tamam ? 'Geçti' : 'Geçmedi'), ' ', x.ad, x.not ? h('small', null, x.not) : null))) : null);

  // Satır ve S3 kartının ortak gövdesi: not, onay satırı, meşgul kipi, istekler. `ayarlar`: satırın ayarları (S3'te beşi)
  function govde(kapsam, kimlik, ayarlar, kokOge) {
    const K = S.K[kapsam], notYeri = h('div', { class: 'kr-not-yeri' }), onayYeri = h('div', { class: 'kr-onay-yeri' });
    const B = {
      notYeri, onayYeri,
      bildir(metin, tur, adimlar) { const n = metin ? { metin, tur: tur || 'bilgi', adimlar } : null; if (n) K.not.set(kimlik, n); else K.not.delete(kimlik); const o = notYeri.contains(document.activeElement); notYeri.replaceChildren(...(n ? [notCiz(n)] : [])); if (o && n) notYeri.firstChild.focus(); if (n) soyle(`${kokOge.dataset.baslik}: ${metin}`); },
      mesgul(z) {                                        // odak kapanan düğmede kalmaz: nota geçer, satır yenilenince de notta sürer
        if (z && notYeri.firstChild && kokOge.contains(document.activeElement)) notYeri.firstChild.focus();
        if (z) kokOge.setAttribute('aria-busy', 'true'); else kokOge.removeAttribute('aria-busy');
        for (const e of kokOge.querySelectorAll('button, input, select, textarea')) e.disabled = !!z;
      },
      onay(metin, evet, is) {                            // ikinci onay satırı: odak "Vazgeç"te başlar, Esc vazgeçer
        const don = document.activeElement, kapat = () => { onayYeri.replaceChildren(); if (don && don.isConnected) don.focus(); };
        const vazgec = dugme('Vazgeç', kapat);
        onayYeri.replaceChildren(h('div', { class: 'kr-onay', role: 'group', 'aria-label': 'Onay', on: { keydown: (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); kapat(); } } } },
          h('span', null, metin), dugme(evet, () => { kapat(); is(); }, { sinif: 'kr-birincil' }), vazgec));
        soyle(metin); vazgec.focus();
      },
      async yaz(degerler) {
        const onceki = ayarlar.map((a) => a.deger), gizli = ayarlar.some((a) => gizliMi(a) && typeof degerler[a.anahtar] === 'string');
        B.bildir(kimlik === 's3' ? 'Yeni kimlik sınanıyor; bir dakika sürebilir…' : 'Kaydediliyor…'); B.mesgul(true);
        const j = await istek(UC(kapsam), { degerler, surum: K.veri ? K.veri.surum : 0, neden: '' });
        if (j.tamam) {
          for (const ad of Object.keys(degerler)) K.taslak.delete(ad);
          const degisti = !Array.isArray(j.degisen) || j.degisen.length > 0, bekle = [...new Set(ayarlar.filter((a) => a.anahtar in degerler).map((a) => UYGULA_AD[a.uygula]).filter(Boolean))];
          B.bildir([degisti ? 'Kaydedildi.' : 'Değer zaten aynıydı; bir şey değişmedi.', degisti && bekle.length ? bekle.join('; ') + '.' : '', j.infisical || ''].filter(Boolean).join(' '), 'tamam');
          if (kapsam === 'maestro' && degisti) window.dispatchEvent(new CustomEvent('maestro-ayar-degisti', { detail: { adlar: Object.keys(degerler) } }));
          await yukle(kapsam, true);
        } else if (j.http === 409) {
          await yukle(kapsam, true);
          const yeni = K.veri ? K.veri.ayarlar : [], i = ayarlar.findIndex((a, n) => { const y = yeni.find((x) => x.anahtar === a.anahtar); return y && JSON.stringify(y.deger) !== JSON.stringify(onceki[n]); }), a = yeni.find((x) => x.anahtar === ayarlar[Math.max(i, 0)].anahtar) || ayarlar[0];
          bildirAd(kapsam, kimlik, cakismaYazi(a, onceki[Math.max(i, 0)]) + (gizli ? ' Gizli değeri yeniden yapıştırın.' : ''), 'uyari');
        } else B.bildir('Kaydedilmedi. ' + hataYazi(j, 'Ayar değişikliği'), 'hata', j.adimlar);
        if (kokOge.isConnected) B.mesgul(false);
      },
      async sina(degerler, ek) {
        B.bildir(kimlik === 's3' ? 'Sınanıyor; bir dakika sürebilir…' : 'Sınanıyor…'); B.mesgul(true);
        const j = await istek(UC(kapsam, '/sina'), { degerler });
        if (kokOge.isConnected) B.mesgul(false);
        B.bildir(j.tamam ? [`Sınama geçti: ${j.metin || 'çalışıyor'}`, Number.isFinite(j.ms) ? `${j.ms} ms` : ''].filter(Boolean).join(' · ') + '.' + (ek || '') : 'Sınama geçmedi. ' + hataYazi(j, 'Sınama') + (ek || ''), j.tamam ? 'tamam' : 'hata', j.adimlar);
      },
    };
    const n = K.not.get(kimlik); if (n) notYeri.replaceChildren(notCiz(n));
    return B;
  }
  function bildirAd(kapsam, kimlik, metin, tur) {        // satır yenilenmiş olabilir: not, satırın ŞİMDİKİ öğesine yazılır
    const o = S.K[kapsam].oge.get(kimlik); if (o && o.B) o.B.bildir(metin, tur); else soyle(metin);
  }
  function gecmisDugmesi(kapsam, ayarlar, B, donIs) {    // satır içi liste; aynı düğme kapatır
    const yer = h('div', { class: 'kr-gecmis', hidden: true });
    const d = dugme('Geçmiş', async () => {
      if (!yer.hidden) { yer.hidden = true; d.setAttribute('aria-expanded', 'false'); return; }
      yer.hidden = false; d.setAttribute('aria-expanded', 'true'); yer.replaceChildren(h('small', null, 'yükleniyor…'));
      const l = await Promise.all(ayarlar.map((a) => istek(UC(kapsam, '/gecmis?ad=' + encodeURIComponent(a.anahtar)))));
      const bozuk = l.find((j) => !j.tamam); if (bozuk) { yer.replaceChildren(h('small', { 'data-tur': 'hata' }, 'Geçmiş okunamadı. ' + hataYazi(bozuk, 'Geçmiş'))); return; }
      const kayit = l.flatMap((j, i) => (j.kayitlar || []).map((k) => ({ k, a: ayarlar[i] }))).sort((x, y) => (Date.parse(y.k.zaman) || 0) - (Date.parse(x.k.zaman) || 0)).slice(0, 20);
      yer.replaceChildren(kayit.length ? h('ul', { 'aria-label': 'Değişiklik geçmişi' }, kayit.map(({ k, a }) => { const g = gecmisSatiri(a, k);
        return h('li', null, h('span', null, ayarlar.length > 1 ? h('b', null, baslik(a) + ': ') : null, g.ne, h('small', null, g.alt)),
          donIs && g.don !== null ? h('button', { type: 'button', class: 'kr-btn', 'aria-label': `Bu değere dön: ${degerYazi(a, g.don)}`, on: { click: () => donIs(g.don) } }, 'Bu değere dön') : null); })) : h('small', null, 'Bu ayar konsoldan hiç değişmemiş.'));
    }, { genis: 'false' });
    return { d, yer };
  }

  // ---------- olağan satır ----------
  function satirCiz(kapsam, a, salt) {
    const K = S.K[kapsam], ad = a.anahtar, kimlik = 'kr-' + kapsam + '-' + ad, oz = { id: kimlik, 'aria-labelledby': kimlik + '-ad', 'aria-describedby': kimlik + '-ac' };
    const kokOge = h('div', { class: 'kr-satir', role: 'group', 'aria-labelledby': kimlik + '-ad', 'data-ad': ad, 'data-baslik': baslik(a) });
    const ust = [h('div', { class: 'kr-bas' }, h('b', { id: kimlik + '-ad' }, baslik(a)), rozetCiz(a)), h('small', { class: 'kr-ac', id: kimlik + '-ac' }, a.ad && a.aciklama ? a.aciklama + ' ' : null, h('code', null, ad))];
    if (kilitliMi(a) || salt) {
      kokOge.append(...ust, h('div', { class: 'kr-kilit' }, kilit(), h('span', { class: 'kr-deger' }, sinifGizli(a) ? maskeYazi(maskeliMi(a.deger) ? a.deger : { var: !!a.deger }) : degerYazi(a, a.deger)), kilitliMi(a) ? h('small', null, OPS_NOTU) : null));
      return { el: kokOge, B: null };
    }
    const B = govde(kapsam, ad, [a], kokOge), gizli = gizliMi(a), alan = alanCiz(a, oz);
    const farkVar = () => (gizli ? alan.value !== '' : alan.value !== alanDegeri(a));
    const kaydet = dugme('Kaydet', () => dene(), { sinif: 'kr-birincil' }), birak = dugme('Vazgeç', () => { K.taslak.delete(ad); alan.value = alanDegeri(a); B.onayYeri.replaceChildren(); goster(); alan.focus(); });
    const goster = () => { kaydet.hidden = birak.hidden = !farkVar(); };
    const gonder = (deger) => { if (a.sinif === 'korumali') B.onay(`${degerYazi(a, a.deger)} → ${deger === null ? 'varsayılan' : degerYazi(a, deger)}. Kaydedilsin mi?`, 'Evet, kaydet', () => B.yaz({ [ad]: deger })); else B.yaz({ [ad]: deger }); };
    const oku = () => { const m = alan.value; if (gizli) { alan.value = ''; goster(); } return denetle(gizli ? { ...a, tur: 'gizli' } : a, m, kapsam); };      // gizli: önce alan boşalır, sonra denetim ve istek
    function dene() {
      const d = oku(); if (d.neden) { B.bildir(d.neden, 'hata'); alan.setAttribute('aria-invalid', 'true'); alan.focus(); return; }
      alan.removeAttribute('aria-invalid');
      if (!gizli && a.kaynak === 'konsol' && ayniMi(a, d.deger)) { K.taslak.delete(ad); alan.value = alanDegeri(a); goster(); B.bildir('Değer zaten bu.', 'bilgi'); return; }
      gonder(d.deger);
    }
    alan.addEventListener('input', () => { if (!gizli) { if (farkVar()) K.taslak.set(ad, alan.value); else K.taslak.delete(ad); } B.onayYeri.replaceChildren(); goster(); });
    if (alan.tagName !== 'TEXTAREA') alan.addEventListener('keydown', (e) => { if (e.key === 'Enter' && farkVar()) { e.preventDefault(); dene(); } });
    if (K.taslak.has(ad)) alan.value = K.taslak.get(ad);
    goster();
    const sina = sinanirMi(kapsam, a) ? dugme('Sına', () => { const d = oku(); if (d.neden) return B.bildir(d.neden, 'hata'); return B.sina({ [ad]: d.deger }, gizli ? ' Kaydetmek için değeri yeniden yapıştırın.' : ''); }, { title: 'Kaydetmeden dener' }) : null;
    const don = a.kaynak === 'konsol' ? dugme('Varsayılana dön', () => { if (gizli) alan.value = ''; gonder(null); }, { title: 'Konsoldaki değer silinir; ops.env, ortam ya da varsayılan geçerli olur' }) : null;
    const G = gecmisDugmesi(kapsam, [a], B, gizli ? null : gonder);
    kokOge.append(...ust, h('div', { class: 'kr-alan' }, alan, kaydet, birak), h('small', { class: 'kr-ipucu' }, gizli ? 'Şimdi: ' + maskeYazi(maskeliMi(a.deger) ? a.deger : null) + '. ' : null, ipucu(a)),
      B.onayYeri, B.notYeri, h('div', { class: 'kr-eylem' }, sina, don, G.d), G.yer);
    return { el: kokOge, B };
  }
  const sinifGizli = (a) => gizliMi(a) || maskeliMi(a.deger);

  // ---------- S3 beşlisi: tek kart, tek Kaydet (beşi birlikte sınanır ve yazılır) ----------
  function s3Ciz(kapsam, l, salt) {
    const K = S.K[kapsam], kokOge = h('div', { class: 'kr-satir kr-s3', role: 'group', 'aria-label': 'S3 depolama kimliği', 'data-ad': 's3', 'data-baslik': 'S3 depolama' }), B = salt ? null : govde(kapsam, 's3', l, kokOge), alan = {};
    const satirlar = l.map((a) => {
      const kimlik = 'kr-' + kapsam + '-' + a.anahtar, g = gizliMi(a);
      if (!salt) {
        alan[a.anahtar] = alanCiz(a, { id: kimlik, 'aria-describedby': kimlik + '-ac' });
        if (!g) { if (K.taslak.has(a.anahtar)) alan[a.anahtar].value = K.taslak.get(a.anahtar); alan[a.anahtar].addEventListener('input', () => K.taslak.set(a.anahtar, alan[a.anahtar].value)); }
      }
      return h('div', { class: 'kr-s3-alan' }, h('div', { class: 'kr-bas' }, h(salt ? 'b' : 'label', salt ? null : { for: kimlik }, baslik(a)), rozetCiz(a)), alan[a.anahtar] || h('span', { class: 'kr-deger' }, degerYazi(a, a.deger)),
        h('small', { class: 'kr-ac', id: kimlik + '-ac' }, g && !salt ? 'Şimdi: ' + maskeYazi(a.deger) + '. Boş bırakılırsa değişmez. ' : null, h('code', null, a.anahtar)));
    });
    kokOge.append(...satirlar);
    if (salt) return { el: kokOge, B: null };
    // Gizli alanlar okunur okunmaz boşalır; açık üçlü yerinde kalır. Dönen: {degerler, gizli} | null (neden bildirildi)
    const oku = () => {
      const ham = l.map((a) => { const m = alan[a.anahtar].value; if (gizliMi(a)) alan[a.anahtar].value = ''; return [a, m]; }), degerler = {}; let gizli = false;
      for (const [a, m] of ham) {
        if (gizliMi(a) && !m.trim()) continue;
        const d = denetle(gizliMi(a) ? { ...a, tur: 'gizli' } : a, m, kapsam), neden = d.neden || (d.deger === '' ? 'boş olamaz.' : '');
        if (neden) { B.bildir(`${baslik(a)}: ${neden}` + (ham.some(([x, y]) => gizliMi(x) && y) ? ' Gizli değerleri yeniden yapıştırın.' : ''), 'hata'); alan[a.anahtar].focus(); return null; }
        degerler[a.anahtar] = d.deger; gizli ||= gizliMi(a);
      }
      return { degerler, gizli };
    };
    const kaydet = dugme('Sına ve kaydet', () => { const o = oku(); if (!o) return; if (!o.gizli && l.every((a) => gizliMi(a) || ayniMi(a, o.degerler[a.anahtar]))) { B.bildir('Değişiklik yok.', 'bilgi'); return; } B.yaz(o.degerler); }, { sinif: 'kr-birincil' });
    const sina = dugme('Sına', () => { const o = oku(); if (o) B.sina(o.degerler, o.gizli ? ' Kaydetmek için gizli değerleri yeniden yapıştırın.' : ''); }, { title: 'Kaydetmeden dener: eski dosyaları okur, küçük bir dosya yazıp siler' });
    const don = l.some((a) => a.kaynak === 'konsol') ? dugme('Varsayılana dön', () => { for (const a of l) if (gizliMi(a)) alan[a.anahtar].value = ''; B.onay('S3 ayarlarının beşi de dağıtımdaki değerlere döner. Dönülsün mü?', 'Evet, dön', () => B.yaz(Object.fromEntries(l.map((a) => [a.anahtar, null])))); }) : null;
    const G = gecmisDugmesi(kapsam, l, B, null);
    kokOge.append(h('p', { class: 'kr-bant', 'data-tur': 'uyari' }, S3_UYARI), B.onayYeri, B.notYeri, h('div', { class: 'kr-eylem' }, kaydet, sina, don, G.d), G.yer);
    return { el: kokOge, B };
  }

  // ---------- pano ----------
  const imza = (l, salt) => JSON.stringify([l, salt]);
  function ogeKur(kapsam, kimlik, l, salt) {             // satır yalnız verisi değiştiyse yeniden çizilir: öbür satırlarda yazılan metin ve odak bozulmaz
    const K = S.K[kapsam], i = imza(l, salt), eski = K.oge.get(kimlik);
    if (eski && eski.imza === i) return eski;
    const yeni = kimlik === 's3' ? s3Ciz(kapsam, l, salt) : satirCiz(kapsam, l[0], salt), o = { ...yeni, imza: i, l };
    K.oge.set(kimlik, o);
    if (eski && eski.el.isConnected) {
      const odakli = eski.el.contains(document.activeElement); eski.el.replaceWith(o.el);
      if (odakli) { const n = o.el.querySelector('.kr-not') || o.el.querySelector('input, select, textarea, button'); if (n) n.focus(); }
    }
    return o;
  }
  function panoCiz(kapsam) {
    const K = S.K[kapsam], p = pano[kapsam];
    if (!K.veri) {
      K.duzen = ''; K.oge.clear();
      p.replaceChildren(K.hata ? h('div', { class: 'kr-bos' }, h('p', { class: 'kr-bant', 'data-tur': 'hata', role: 'alert' }, K.hata), dugme('Yeniden dene', () => yukle(kapsam))) : h('p', { class: 'kr-bos' }, 'yükleniyor…'));
      return;
    }
    const d = kapsamDurumu(kapsam, K.veri), y = yerlestir(K.veri, kapsam);
    const birimler = (g) => [...(g.s3 && g.s3.length ? [['s3', g.s3]] : []), ...g.ayarlar.map((a) => [a.anahtar, [a]])];
    const duzen = JSON.stringify([d, K.hata, y.gruplar.map((g) => [g.id, birimler(g).map(([k]) => k)]), y.kapali.map((g) => [g.id, g.neden, g.ayarlar.map((a) => a.anahtar)]), K.veri.sabit || []]);
    for (const g of [...y.gruplar, ...y.kapali]) for (const [k, l] of birimler(g)) ogeKur(kapsam, k, l, d.salt);
    if (duzen === K.duzen) return suzgec();
    K.duzen = duzen;
    const grupCiz = (id, ad, ic, sayi) => { const e = h('details', { class: 'kr-grup', 'data-grup': id, 'data-ad': ad, on: { toggle: () => { if (!S.suz.trim()) { if (e.open) K.grup.add(id); else K.grup.delete(id); } } } }, h('summary', null, h('span', null, ad), sayi ? h('small', null, String(sayi)) : null), ic); return e; };
    const bant = [d.bant ? h('div', { class: 'kr-bant', 'data-tur': d.bant.tur }, h('span', null, d.bant.yazi), d.salt && K.veri.kurulu !== false ? dugme('Yeniden dene', () => yukle(kapsam)) : null) : null,
      K.hata ? h('div', { class: 'kr-bant', 'data-tur': 'hata' }, h('span', null, 'Liste yenilenemedi, son okunan gösteriliyor. ' + K.hata), dugme('Yeniden dene', () => yukle(kapsam))) : null];
    const gruplar = d.bos ? [] : y.gruplar.map((g) => grupCiz(g.id, g.ad, birimler(g).map(([k]) => K.oge.get(k).el), birimler(g).length));
    const kapali = !d.bos && y.kapali.length ? grupCiz('_kapali', 'Kapalı bütünleşmeler', y.kapali.map((g) => h('section', { class: 'kr-kume', 'data-ad': g.ad }, h('h4', null, g.ad), h('p', { class: 'kr-kapali' }, 'Kapalı: ' + g.neden), g.ayarlar.map((a) => K.oge.get(a.anahtar).el))), y.kapali.length) : null;
    const sabit = !d.bos && (K.veri.sabit || []).length ? grupCiz('_sabit', 'Yalnız dağıtımla değişenler', K.veri.sabit.map((s) => h('section', { class: 'kr-kume', 'data-ad': s.gerekce }, h('h4', null, baslik({ ad: s.gerekce })), h('p', { class: 'kr-adlar' }, (s.adlar || []).map((x) => [h('code', null, x), ' ']).flat())))) : null;
    if (!K.acildi && gruplar.length) { K.acildi = true; K.grup.add(y.gruplar[0].id); }     // ilk açılışta ilk grup açık
    const odak = document.activeElement;
    p.replaceChildren(...[...bant, ...gruplar, kapali, sabit, h('p', { class: 'kr-bos kr-yok', hidden: true })].filter(Boolean));
    if (!d.bos && !y.gruplar.length && !kapali) p.append(h('p', { class: 'kr-bos' }, 'Gösterilecek ayar yok.'));
    suzgec();
    if (odak && odak !== document.activeElement && p.contains(odak)) odak.focus({ preventScroll: true });
  }
  function suzgec() {                                    // süzgeç yalnız gizler / açar; satırlar yeniden çizilmez
    const kapsam = S.kapsam, K = S.K[kapsam], p = pano[kapsam], ara = S.suz.trim(); if (!K.veri) return;
    let toplam = 0;
    for (const g of p.querySelectorAll('.kr-grup')) {
      let n = 0; const id = g.dataset.grup;
      const satirlar = (yer, ad) => { let m = 0; for (const e of yer.querySelectorAll('.kr-satir')) { const o = K.oge.get(e.dataset.ad), uyar = !ara || !!(o && o.l.some((a) => suzer(a, ad, ara))); e.hidden = !uyar; if (uyar) m++; } return m; };
      const kume = g.querySelectorAll('.kr-kume');
      if (!kume.length) n = satirlar(g, g.dataset.ad);
      for (const e of kume) { const ad = e.dataset.ad, m = satirlar(e, ad) || (ara && suzer({ ad: id === '_sabit' ? e.textContent : ad }, '', ara) ? 1 : 0); e.hidden = !!ara && !m; n += m; }
      g.hidden = !!ara && !n; toplam += n; g.open = ara ? n > 0 : K.grup.has(id);
    }
    const yok = p.querySelector('.kr-yok'); if (yok) { yok.hidden = !ara || toplam > 0; yok.textContent = yok.hidden ? '' : `“${ara}” için ayar bulunamadı.`; }
    if (ara) soyle(toplam ? `${toplam} ayar bulundu` : 'Ayar bulunamadı');
  }
  async function yukle(kapsam, sessiz) {
    const K = S.K[kapsam], n = K.no = (K.no || 0) + 1;
    if (!K.veri) { K.hata = ''; panoCiz(kapsam); }
    pano[kapsam].setAttribute('aria-busy', 'true');
    const j = await istek('/api/ortak/ayar?kapsam=' + kapsam);
    if (n !== K.no) return;
    pano[kapsam].removeAttribute('aria-busy');
    if (j.tamam) { K.hata = ''; K.veri = { ...j, ayarlar: Array.isArray(j.ayarlar) ? j.ayarlar.filter((a) => a && a.anahtar) : [] }; } else { K.hata = hataYazi(j, 'Kurulum ayarları'); if (!sessiz) soyle(K.hata); }
    panoCiz(kapsam);
  }
  function sec(kapsam) {
    S.kapsam = kapsam;
    for (const id of Object.keys(KAPSAM_AD)) { const z = id === kapsam; sekme[id].setAttribute('aria-selected', String(z)); sekme[id].tabIndex = z ? 0 : -1; pano[id].hidden = !z; }
    if (S.acik && !S.K[kapsam].veri) yukle(kapsam); else suzgec();
  }
  function ac() { if (S.acik) return; S.acik = true; yukle(S.kapsam); }
  function kapat() {                                     // pencere kapanınca parola alanlarında yazılı kalan silinir, eski notlar gider
    S.acik = false;
    for (const e of kok.querySelectorAll('input')) if (e.getAttribute('type') === 'password') e.value = '';
    for (const K of Object.values(S.K)) { K.not.clear(); for (const o of K.oge.values()) if (o.B) { o.B.notYeri.replaceChildren(); o.B.onayYeri.replaceChildren(); } }
  }
  sec('maestro');
  window.addEventListener('maestro-ayarlar', (e) => { const d = e.detail || {}; if (d.acik && (d.bolum === 'kurulum' || d.bolum === '*')) ac(); else if (S.acik) kapat(); });
  // Modül, bölüm açıldıktan SONRA yüklenmiş olabilir (açılış olayı kaçmıştır): görünür olunca da yüklenir
  if (typeof IntersectionObserver === 'function') new IntersectionObserver((l) => { if (l.some((x) => x.isIntersecting)) ac(); }).observe(kok);
  window.maestroKurulum = { yukle: () => yukle(S.kapsam), sec, durum: () => ({ kapsam: S.kapsam, yuklendi: !!S.K[S.kapsam].veri, hata: S.K[S.kapsam].hata }) };
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body && document.documentElement.dataset.masa !== '1') kur();
