// ayarlar.js — Maestro konsolu "Ayarlar" sayfası (2026-12-10). Eski tek sütunlu ayar penceresinin yerini alır: solda bölümler,
// sağda seçili bölümün formu, üstte ayarlarda arama; telefonda bölüm listesi → ayrıntı (geri düğmesiyle). Adresler: #ayarlar
// (son bölüm; telefonda liste) ve #ayarlar/<bölüm>. İşaretleme index.html'dedir (dialog#ayarlar, section[data-bolum]); bu dosya
// YALNIZ gezinmeyi kurar: ayarların kendi bağları, kimlikleri, uçları ve sahip kapıları değişmedi (konsol.js: ses, model,
// bildirim, sıfırlama; yedek.js: API yedeği; mcp.js: Bağlantılar bölümüne gömülü MCP sunucuları; duzen.js: görünüm).
// Açılış / kapanış "maestro-ayarlar" olayıyla duyurulur ({acik, bolum}); konsol.js verileri o olayda tazeler.

// ====================================================================================================== saf kısım (DOM yok)
// AYAR-SAF-BAS (node'da sınanır: sunucu/posta/ayarlar_sayfa.test.mjs)
// Bölüm kaydı. `ayarlar`: o bölümde bulunması gereken denetim kimlikleri (index.html ile sınanır; eski pencerenin bütün
// ayarları burada bir bölüme bağlıdır). `anahtar`: aramada bölümü buldurur.
export const BOLUMLER = [
  { id: 'genel', ad: 'Genel', ozet: 'Uygulama, görünüm, sohbet', anahtar: 'uygulama yükle kur ana ekran görünüm düzen okuma genişlik yan sütun ray sohbet sıfırla temizle etiket ajan görev @',
    ayarlar: ['aYukle', 'aOkuma', 'aSolDar', 'aGenSifirla', 'aEtiket', 'sifirla'] },
  { id: 'ses', ad: 'Ses ve dinleme', ozet: 'Sesli yanıt, mikrofon, uyanma', anahtar: 'ses konuşma mikrofon dinleme uyandırma alkış seslendirme tts elevenlabs kota hassasiyet bekleme',
    ayarlar: ['sesliYanit', 'aTts', 'aSes', 'aKota', 'aOturum', 'aBasKonus', 'aMik', 'aBekleme', 'aSurekli', 'aUyan', 'aYerel', 'aIsaret', 'aAlkis', 'aAlkisH'] },
  { id: 'model', ad: 'Model ve API yedeği', ozet: 'Sohbet modeli, kullanım, API yedeği', anahtar: 'model claude opus sonnet haiku kullanım sınır abonelik api yedek anahtar tavan eşik dolar anthropic',
    ayarlar: ['aModel', 'aKullanim', 'aYedek', 'aYedekAcik', 'aYedekGunluk', 'aYedekAylik', 'aYedekKaydet', 'aYedekDon', 'aYedekSina', 'aYedekYokla'] },
  { id: 'izinler', ad: 'İzinler ve onaylar', ozet: 'İzin modu, otomatik onay, kurallar', anahtar: 'izin onay otomatik oto yetki kural yol güvenlik chatwoot', ayarlar: ['aIzin', 'aOto'] },
  { id: 'baglantilar', ad: 'Bağlantılar', ozet: 'MCP sunucuları', anahtar: 'mcp sunucu bağlantı araç entegrasyon giriş yoklama', ayarlar: ['ayMcp'] },
  { id: 'bildirimler', ad: 'Bildirimler', ozet: 'Bu cihaza bildirim', anahtar: 'bildirim push uyarı deneme', ayarlar: ['aBildirim', 'aBildirimDene'] },
  { id: 'cihazlar', ad: 'Cihazlar', ozet: 'Ana PC, televizyon, SENSEI, terminal', anahtar: 'cihaz ajan pc bilgisayar televizyon tv sensei terminal kumanda eşleştirme', ayarlar: [] },
  { id: 'kurulum', ad: 'Kurulum', ozet: 'Adresler, bütünleşmeler, sınırlar', anahtar: 'kurulum ayar adres s3 kova ortak slack posta grafana saat dilimi hitap', ayarlar: ['ayKurulum'] },
  { id: 'hakkinda', ad: 'Hakkında', ozet: 'Sürüm ve yapı', anahtar: 'sürüm versiyon yapı yenile güncelle ubden hakkında', ayarlar: ['aSurum', 'aKurulu', 'aYapi', 'aYenile'] },
];
export const VARSAYILAN_BOLUM = 'genel';
export const bolumBul = (id) => BOLUMLER.find((b) => b.id === id) || null;
export function ayarinBolumu(kimlik) { const b = BOLUMLER.find((x) => x.ayarlar.includes(kimlik)); return b ? b.id : null; }

// "#ayarlar" → {bolum: null}; "#ayarlar/ses" → {bolum: 'ses'}; tanınmayan bölüm → {bolum: null}; ayarlarla ilgisiz adres → null
export function rotaCoz(hash) {
  const m = /^#ayarlar(?:\/([a-z-]{1,24}))?\/?$/.exec(String(hash || ''));
  if (!m) return null;
  return { bolum: m[1] && bolumBul(m[1]) ? m[1] : null };
}
export function rotaYaz(bolum) { return bolum && bolumBul(bolum) ? '#ayarlar/' + bolum : '#ayarlar'; }

// Arama için düzleştirme: küçük harf, Türkçe harfler sade karşılığına, noktalama boşluğa.
const HARF = { 'ı': 'i', 'İ': 'i', 'I': 'i', 'ş': 's', 'Ş': 's', 'ğ': 'g', 'Ğ': 'g', 'ü': 'u', 'Ü': 'u', 'ö': 'o', 'Ö': 'o', 'ç': 'c', 'Ç': 'c', 'â': 'a', 'î': 'i', 'û': 'u' };
export function duz(s) {
  return String(s == null ? '' : s).replace(/[ıİIşŞğĞüÜöÖçÇâîû]/g, (c) => HARF[c]).toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
}
// dizin: [{bolum, id, metin}] (id: satırın sıra kimliği). Dönüş: {bos, satirlar: Set(id), bolumler: {id: sayı}, toplam}.
// Sorgunun bütün sözcükleri satır metninde geçmeli (önek eşleşmesi yeter). Hiçbir satırı tek başına eşleşmeyen bir bölümün adı /
// özeti / anahtar sözcükleri sorguyu karşılıyorsa o bölümün bütün satırları gelir ("mcp" → Bağlantılar, "cihaz" → Cihazlar).
export function araSonuc(dizin, sorgu) {
  const sozcukler = duz(sorgu).split(' ').filter(Boolean);
  const sonuc = { bos: !sozcukler.length, satirlar: new Set(), bolumler: {}, toplam: 0 };
  if (sonuc.bos) return sonuc;
  const uyar = (metin) => { const m = ' ' + duz(metin); return sozcukler.every((s) => m.includes(' ' + s)); };
  const kayitlar = (Array.isArray(dizin) ? dizin : []).filter((k) => k && bolumBul(k.bolum));
  const ekle = (k) => { sonuc.satirlar.add(k.id); sonuc.bolumler[k.bolum] = (sonuc.bolumler[k.bolum] || 0) + 1; sonuc.toplam++; };
  for (const k of kayitlar) if (uyar(k.metin)) ekle(k);
  for (const b of BOLUMLER) {
    if (b.id in sonuc.bolumler || !uyar(`${b.ad} ${b.ozet} ${b.anahtar}`)) continue;
    sonuc.bolumler[b.id] = 0;                                  // satırı olmayan bölüm (gömülü içerik) yine görünür
    for (const k of kayitlar) if (k.bolum === b.id) ekle(k);
  }
  return sonuc;
}
// Gezintide ok tuşları: yeni sıra numarası (uçlarda sarar) ya da -1 (tuş bizim değil).
export function gezintiTusu(tus, i, n) {
  if (!(n > 0)) return -1;
  if (tus === 'ArrowDown') return (i + 1) % n;
  if (tus === 'ArrowUp') return (i - 1 + n) % n;
  if (tus === 'Home') return 0;
  if (tus === 'End') return n - 1;
  return -1;
}
// Panelin bildirdiği kurulu sürüm: {surum, commit, tarih} → {ad, not}; alan yoksa ya da biçimsizse null (satır gizli kalır).
export function kuruluSurum(s) {
  const ad = s && typeof s === 'object' && typeof s.surum === 'string' ? s.surum.trim().slice(0, 40) : '';
  if (!ad) return null;
  const commit = typeof s.commit === 'string' ? s.commit.trim().slice(0, 12) : '';
  const t = /^(\d{4})-(\d{2})-(\d{2})/.exec(typeof s.tarih === 'string' ? s.tarih : '');
  return { ad, not: [commit && 'commit ' + commit, t && `${t[3]}.${t[2]}.${t[1]}`].filter(Boolean).join(' · ') };
}
// AYAR-SAF-SON

// ====================================================================================================== sayfa (tarayıcı)
const SIMGE = {
  genel: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
  ses: '<path d="M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  model: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
  izinler: '<path d="M12 3l7 3v5.5c0 4.3-2.9 7.7-7 9.5-4.1-1.8-7-5.2-7-9.5V6z"/><path d="M9 12l2 2 4-4.5"/>',
  baglantilar: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  bildirimler: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
  cihazlar: '<rect x="3" y="5" width="13" height="9" rx="1.5"/><path d="M6.5 18h6M9.5 14v4"/><rect x="17.5" y="9" width="4" height="9" rx="1"/>',
  kurulum: '<rect x="4" y="4" width="16" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="16" height="6.5" rx="1.5"/><path d="M8 7.2h.01M8 16.8h.01M12 7.2h4M12 16.8h4"/>',
  hakkinda: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
};

function kur() {
  const $ = (id) => document.getElementById(id);
  const pencere = $('ayarlar'), sayfa = $('aySayfa'), gezinti = $('ayGezinti'), icerik = $('ayIcerik'), ara = $('ayAra'), bos = $('ayBos'), baslik = $('ayarBaslik');
  if (!pencere || !sayfa || !gezinti || !icerik) return;
  const sakla = (k, v) => { try { if (v !== undefined) localStorage.setItem(k, v); return localStorage.getItem(k); } catch { return null; } };
  const telefon = () => window.matchMedia('(max-width:760px)').matches;
  const kayitli = sakla('maestro.ayar.bolum');
  const S = { bolum: bolumBul(kayitli) ? kayitli : VARSAYILAN_BOLUM, sorgu: '', dizin: [], satirlar: [], otoT: 0 };
  const bolumEl = (id) => icerik.querySelector('.ay-bolum[data-bolum="' + id + '"]');

  // ---------- gezinti ----------
  const sekmeler = BOLUMLER.map((b) => {
    const d = document.createElement('button'); d.type = 'button'; d.className = 'ay-sekme'; d.id = 'ayg-' + b.id; d.dataset.bolum = b.id;
    d.setAttribute('role', 'tab'); d.setAttribute('aria-controls', 'ay-' + b.id); d.setAttribute('aria-selected', 'false'); d.tabIndex = -1;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    for (const [k, v] of Object.entries({ viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.7', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' })) svg.setAttribute(k, v);
    svg.innerHTML = SIMGE[b.id] || '';        // sabit simge yolları (veri değil)
    const ad = document.createElement('span'); ad.textContent = b.ad;
    const ozet = document.createElement('small'), ozetYaz = () => { ozet.textContent = b.ozet.replace('Ana PC', (window.maestroGenel || {}).ana_pc || 'Ana PC'); };
    ozetYaz(); if (b.ozet.includes('Ana PC')) window.addEventListener('maestro-genel', ozetYaz);
    const say = document.createElement('span'); say.className = 'ay-say'; say.setAttribute('aria-hidden', 'true');
    d.append(svg, ad, say, ozet);
    d.addEventListener('click', () => sec(b.id, { odak: telefon() }));
    gezinti.append(d);
    return d;
  });
  gezinti.addEventListener('keydown', (e) => {
    const i = sekmeler.indexOf(document.activeElement), y = gezintiTusu(e.key, i, sekmeler.length);
    if (i < 0 || y < 0) return;
    e.preventDefault(); sekmeler[y].focus();
    if (!telefon()) sec(sekmeler[y].dataset.bolum, { odak: false });        // masaüstünde ok tuşu bölümü de değiştirir
  });

  // ---------- arama dizini: her bölümün üst düzey satırları ----------
  function dizinKur() {
    S.dizin = []; S.satirlar = [];
    for (const b of BOLUMLER) {
      const kok = bolumEl(b.id); if (!kok) continue;
      for (const el of kok.querySelectorAll('.satir, [data-ay-satir]')) {
        if (el.parentElement && el.parentElement.closest('.satir')) continue;       // iç içe satır (API yedeği anahtarı) üst satırla birlikte
        const id = S.satirlar.length, ek = el.nextElementSibling && el.nextElementSibling.matches('button.kucuk.tam') ? el.nextElementSibling : null;
        S.satirlar.push({ el, ek, bolum: b.id });
        S.dizin.push({ bolum: b.id, id, metin: el.textContent + ' ' + (ek ? ek.textContent : '') + ' ' + (el.dataset.ayAra || '') });
      }
    }
  }

  // ---------- görünüm ----------
  function goster() {
    const r = araSonuc(S.dizin, S.sorgu), ariyor = !r.bos;
    if (ariyor) sayfa.dataset.ara = '1'; else delete sayfa.dataset.ara;
    S.satirlar.forEach((k, i) => {                                 // dizindeki kimlik = satırın sırası
      const gizle = ariyor && !r.satirlar.has(i);
      if (gizle) k.el.dataset.ayGizli = '1'; else delete k.el.dataset.ayGizli;
      if (k.ek) { if (gizle) k.ek.dataset.ayGizli = '1'; else delete k.ek.dataset.ayGizli; }
    });
    for (const b of BOLUMLER) {
      const kok = bolumEl(b.id), sekme = sekmeler.find((x) => x.dataset.bolum === b.id); if (!kok) continue;
      const acik = ariyor ? b.id in r.bolumler : b.id === S.bolum;
      if (acik) kok.dataset.acik = '1'; else delete kok.dataset.acik;
      for (const g of kok.querySelectorAll('.ay-grup')) {          // grup başlığı: altındaki bütün satırlar gizliyse o da gizlenir
        let gorunen = false;
        for (let e = g.nextElementSibling; e && !e.classList.contains('ay-grup'); e = e.nextElementSibling) if (!e.dataset.ayGizli) { gorunen = true; break; }
        if (gorunen) delete g.dataset.ayGizli; else g.dataset.ayGizli = '1';
      }
      const secili = !ariyor && b.id === S.bolum;
      sekme.setAttribute('aria-selected', String(secili)); sekme.tabIndex = secili || (ariyor && b.id === BOLUMLER[0].id) ? 0 : -1;
      sekme.querySelector('.ay-say').textContent = ariyor && r.bolumler[b.id] ? String(r.bolumler[b.id]) : '';
      if (ariyor && !(b.id in r.bolumler)) sekme.dataset.bos = '1'; else delete sekme.dataset.bos;
    }
    const yok = ariyor && !Object.keys(r.bolumler).length;
    bos.hidden = !yok; bos.textContent = yok ? '“' + S.sorgu.trim() + '” için ayar bulunamadı.' : '';
    if (ariyor && telefon()) sayfa.dataset.gorunum = 'bolum';
  }
  function duyur(acik) { window.dispatchEvent(new CustomEvent('maestro-ayarlar', { detail: { acik, bolum: acik && !S.sorgu && sayfa.dataset.gorunum !== 'liste' ? S.bolum : acik && S.sorgu ? '*' : null } })); }
  function rotaGuncelle(liste) {
    if (!pencere.open) return;
    const y = liste ? '#ayarlar' : rotaYaz(S.bolum);
    if (location.hash !== y) history.replaceState(null, '', location.pathname + location.search + y);
  }
  function sec(id, secenek) {
    const o = secenek || {};
    if (!bolumBul(id)) id = VARSAYILAN_BOLUM;
    S.bolum = id; sakla('maestro.ayar.bolum', id);
    if (S.sorgu) { S.sorgu = ''; ara.value = ''; }
    sayfa.dataset.gorunum = 'bolum';
    goster(); icerik.scrollTop = 0; rotaGuncelle(false); duyur(true); esitle();
    if (o.odak) { const kok = bolumEl(id); try { (telefon() ? $('ayGeri') : kok).focus({ preventScroll: true }); } catch { /* */ } }
  }
  // Kurulu sürüm /api/durum yanıtındaki `surum` alanından gelir (app.js 'maestro-durum' olayı); alan yoksa ya da null ise satır gizli.
  window.addEventListener('maestro-durum', (e) => {
    const k = kuruluSurum(e.detail && e.detail.surum);
    $('aKuruluSatir').hidden = !k;
    if (k) { $('aKurulu').textContent = k.ad; $('aKuruluNot').textContent = k.not; }
  });
  function listeyeDon() {
    S.sorgu = ''; ara.value = ''; sayfa.dataset.gorunum = 'liste'; goster(); rotaGuncelle(true); duyur(true);
    const s = sekmeler.find((x) => x.dataset.bolum === S.bolum); if (s) try { s.focus({ preventScroll: true }); } catch { /* */ }
  }
  function ac(bolum) {
    const ilk = !pencere.open;
    if (ilk) { dizinKur(); pencere.showModal(); }
    if (bolum && bolumBul(bolum)) sec(bolum, { odak: false });
    else if (ilk) { S.sorgu = ''; ara.value = ''; sayfa.dataset.gorunum = telefon() ? 'liste' : 'bolum'; goster(); rotaGuncelle(telefon()); duyur(true); esitle(); }
    if (ilk) { try { baslik.focus({ preventScroll: true }); } catch { /* */ } clearInterval(S.otoT); S.otoT = setInterval(esitle, 1500); }
  }
  function kapat() { if (pencere.open) pencere.close(); }
  pencere.addEventListener('close', () => {
    clearInterval(S.otoT); S.sorgu = ''; ara.value = ''; goster(); duyur(false);
    if (rotaCoz(location.hash)) history.replaceState(null, '', location.pathname + location.search);
  });
  pencere.addEventListener('cancel', (e) => { if (ara.value) { e.preventDefault(); ara.value = ''; S.sorgu = ''; goster(); duyur(true); } });   // Esc: önce aramayı temizler
  $('ayarAc').addEventListener('click', () => ac());
  $('ayarKapat').addEventListener('click', kapat);
  $('ayGeri').addEventListener('click', listeyeDon);
  ara.addEventListener('input', () => { S.sorgu = ara.value; goster(); icerik.scrollTop = 0; duyur(true); });
  pencere.addEventListener('keydown', (e) => {
    const t = e.target, yazilir = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable);
    if ((e.key === '/' && !yazilir && !e.ctrlKey && !e.metaKey && !e.altKey) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) { e.preventDefault(); if (telefon()) sayfa.dataset.gorunum = 'liste'; ara.focus(); ara.select(); }
  });
  // Başka pencereye götüren bağlantılar (Onaylar, Ajanlar): önce ayarlar kapanır, sonra adres değişir (pencereler üst üste binmez).
  pencere.addEventListener('click', (e) => { const a = e.target.closest && e.target.closest('a[data-ay-git]'); if (a) kapat(); });
  window.addEventListener('hashchange', () => { const r = rotaCoz(location.hash); if (r) ac(r.bolum || undefined); });
  window.matchMedia('(max-width:760px)').addEventListener('change', () => { if (pencere.open) { if (!telefon()) sayfa.dataset.gorunum = 'bolum'; goster(); } });

  // ---------- başka yerde duran durumların ayna satırları (davranış asıl denetimde kalır) ----------
  const oto = $('aOto'), asilOto = $('otoOnay'), okuma = $('aOkuma'), solDar = $('aSolDar');
  function esitle() {
    if (oto && asilOto) { oto.checked = asilOto.checked; oto.disabled = asilOto.disabled; }
    const d = window.maestroDuzen ? window.maestroDuzen.durum() : null;
    if (d) {
      if (okuma) okuma.checked = d.okuma;
      if (solDar) solDar.checked = d.solDar;
      const g = $('aGenD'); if (g) g.textContent = d.kip === 'telefon' ? 'telefonda tek sütun' : d.genislik + ' px' + (d.ozel ? '' : ' · varsayılan');
      const b = $('aGenSifirla'); if (b) b.disabled = !d.ozel;
    } else for (const e of [okuma, solDar, $('aGenSifirla')]) if (e) e.disabled = true;
    const s = $('surumYazi'), yeni = $('surumYeni'), meta = document.querySelector('meta[name="maestro-surum"]');
    if ($('aSurum')) $('aSurum').textContent = (s && s.textContent) || 'Maestro';
    if ($('aSurumNot')) $('aSurumNot').textContent = (s && s.title) || '';
    if ($('aYapi')) $('aYapi').textContent = (meta && meta.content) || '–';
    if ($('aYenileNot')) $('aYenileNot').textContent = yeni && !yeni.hidden ? 'Panel güncellendi: yeni sürüm hazır, sayfa yenilenince açılır.' : 'Panel güncellendiyse yeni sürüm sayfa yenilenince açılır.';
  }
  // Otomatik onay: karar konsol.js'teki asıl anahtardan geçer (doğrulanmış bağlantı şartı ve sunucu reddi orada işlenir).
  if (oto && asilOto) oto.addEventListener('change', () => { asilOto.checked = oto.checked; asilOto.dispatchEvent(new Event('change', { bubbles: true })); setTimeout(esitle, 0); setTimeout(esitle, 600); });
  if (okuma) okuma.addEventListener('change', () => { if (window.maestroDuzen) window.maestroDuzen.okuma(okuma.checked); });
  if (solDar) solDar.addEventListener('change', () => { if (window.maestroDuzen) window.maestroDuzen.solDar(solDar.checked); });
  if ($('aGenSifirla')) $('aGenSifirla').addEventListener('click', () => { if (window.maestroDuzen) window.maestroDuzen.sifirla(); });
  if ($('aYenile')) $('aYenile').addEventListener('click', () => location.reload());
  window.addEventListener('maestro-duzen', () => { if (pencere.open) esitle(); });
  window.addEventListener('tema', () => { if (pencere.open) esitle(); });

  dizinKur(); goster(); sayfa.dataset.hazir = '1';
  window.maestroAyarlar = { ac, kapat, sec, durum: () => ({ acik: pencere.open, bolum: S.bolum, sorgu: S.sorgu, gorunum: sayfa.dataset.gorunum }) };
  const r = rotaCoz(location.hash);
  if (r) ac(r.bolum || undefined);
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body && document.documentElement.dataset.masa !== '1') kur();
