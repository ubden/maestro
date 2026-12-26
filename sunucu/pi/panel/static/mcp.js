// mcp.js — Maestro konsolu "MCP sunucuları" sayfası (2026-12-10). Maestro'nun cihazında tanımlı MCP sunucuları ve canlı durumları:
// hangi oturum yüklüyor (ana oturum / yardımcı MCP oturumu / tanımlı ama kapalı), kimlik türü ve giriş durumu, modelsiz yoklama
// sonucu ve gecikme, araç sayısı, son kullanım. Veri panelin GET /api/mcp/durum ucundan gelir (aynı kaynak; yoklama sunucu
// tarafında, gizli değer tarayıcıya gelmez). SALT OKUNUR: v1'de aç / kapat ve giriş akışı yok; giriş gereken sunucu için sahibinin
// cihazda yapacağı adımlar metin olarak gösterilir. Yeri (2026-12-10 akşamı): Ayarlar sayfasının "Bağlantılar" bölümüne GÖMÜLÜDÜR
// (index.html #ayMcp; ayrı pencere yok). #mcp ve #ayarlar/baglantilar adresleri o bölümü açar. Yoklama yalnız bölüm görünürken
// yapılır ("maestro-ayarlar" olayı). Stil: kutuphane.css (mc-*) + ayarlar.css (mc-gomulu). Bütün veri metni textContent ile basılır.

// ====================================================================================================== saf kısım (DOM yok)
export function rotaMi(hash) { return /^#mcp\/?$/.test(String(hash || '')); }
export function sureYazi(iso, simdi) {                  // "az önce" | "12 dk önce" | "3 sa önce" | "4 gün önce"; yoksa ''
  const t = Date.parse(iso || ''); if (!Number.isFinite(t)) return '';
  const dk = Math.max(0, Math.floor((simdi - t) / 60000));
  return dk < 1 ? 'az önce' : dk < 60 ? dk + ' dk önce' : dk < 1440 ? Math.floor(dk / 60) + ' sa önce' : Math.floor(dk / 1440) + ' gün önce';
}
const say = (v) => (Number.isInteger(v) && v > 0 ? v : 0);
export function ozetHaplari(o) {                        // başlıktaki sayaçlar (sıfır olan durum gösterilmez; toplam hep var)
  o = o || {};
  return [{ duzey: '', ad: 'tanımlı', sayi: say(o.toplam) }, { duzey: 'iyi', ad: 'hazır', sayi: say(o.iyi) }, { duzey: 'bilgi', ad: 'doğrulanmadı', sayi: say(o.bilgi) },
    { duzey: 'uyari', ad: 'dikkat', sayi: say(o.uyari) }, { duzey: 'kotu', ad: 'sorunlu', sayi: say(o.kotu) }, { duzey: 'kapali', ad: 'kapalı', sayi: say(o.kapali) }]
    .filter((x, i) => i === 0 || x.sayi > 0);
}
export function ozetYazi(o) { return ozetHaplari(o).map((x) => `${x.sayi} ${x.ad}`).join(' · '); }
const TUR_ADI = { http: 'HTTP', sse: 'SSE', stdio: 'yerel süreç' }, KAPSAM_ADI = { proje: 'proje', yerel: 'yerel kapsam' };
export function satirModeli(s, simdi) {                 // servis kaydı → tablo satırı (hepsi düz metin)
  s = s && typeof s === 'object' ? s : {};
  const d = s.durum || {}, k = s.kimlik || {}, y = s.yoklama || {}, a = s.arac, sb = s.son_baslangic, uzak = s.tur === 'http' || s.tur === 'sse';
  const rozetler = [{ ad: TUR_ADI[s.tur] || String(s.tur || '?'), tur: '' }];
  if (KAPSAM_ADI[s.kapsam]) rozetler.push({ ad: KAPSAM_ADI[s.kapsam], tur: '' });
  if (s.kuralda === false) rozetler.push({ ad: 'kuralda yok', tur: 'uyari', ipucu: 'Yardımcı oturumun kural metninde bu sunucunun adı geçmiyor; Maestro onu kendiliğinden kullanmayabilir.' });
  const kapali = d.duzey === 'kapali';
  const yoklama = kapali ? '—' : [y.yazi || '—', Number.isInteger(y.ms) ? y.ms + ' ms' : '', y.sonuc === 'hata' && y.http ? 'HTTP ' + y.http : ''].filter(Boolean).join(' · ');
  const yoklamaAlt = kapali ? '' : [uzak && y.sonuc && y.sonuc !== 'yapilmadi' && y.sonuc !== 'gecersiz' && !y.yardimci_hata ? (y.kimlikli ? 'kimlikli yoklama' : 'kimliksiz yoklama') : '', y.neden || '',
    Number.isInteger(y.yas) && y.sonuc !== 'yapilmadi' ? (y.yas < 5 ? 'şimdi' : y.yas + ' sn önce') : ''].filter(Boolean).join(' · ');
  return { ad: String(s.ad || '?'), duzey: ['iyi', 'bilgi', 'uyari', 'kotu', 'kapali'].includes(d.duzey) ? d.duzey : 'uyari', durumYazi: String(d.yazi || ''), rozetler,
    hedef: String(s.hedef || ''), ortam: Array.isArray(s.ortam) && s.ortam.length ? 'ortam: ' + s.ortam.slice(0, 6).join(', ') : '',
    kimlik: String(k.yazi || '—'), girisGerekli: k.giris === 'gerekli' || /giriş gerekli/.test(String(d.yazi || '')),
    yoklama, yoklamaAlt, arac: a && Number.isInteger(a.sayi) ? String(a.sayi) : '—', aracAlt: a && Number.isInteger(a.sayi) ? String(a.kaynak || '') : '',
    son: sureYazi(s.son_kullanim, simdi) || '—', sonAlt: sb ? `son açılış: ${sb.yazi || sb.durum}${sureYazi(sb.zaman, simdi) ? ' · ' + sureYazi(sb.zaman, simdi) : ''}` : (kapali ? '' : 'açılış kaydı yok') };
}
export function girisGerekenler(gruplar) {              // giriş bekleyen sunucu adları (yardım kutusu için)
  const l = [];
  for (const g of Array.isArray(gruplar) ? gruplar : []) for (const s of (g && Array.isArray(g.sunucular) ? g.sunucular : [])) if (satirModeli(s, 0).girisGerekli && s.durum && s.durum.duzey !== 'kapali') l.push(String(s.ad));
  return l;
}
export function ayarNotu(j) {                           // bölüm başlığının altındaki kısa özet
  if (!j || !j.tamam) return 'Maestro\'nun bağlı olduğu araç sunucuları ve durumları';
  const o = j.ozet || {};
  return [`${say(o.toplam)} sunucu`, say(o.iyi) ? `${o.iyi} hazır` : '', say(o.uyari) ? `${o.uyari} dikkat` : '', say(o.kotu) ? `${o.kotu} sorunlu` : ''].filter(Boolean).join(' · ');
}

// ====================================================================================================== sayfa (tarayıcı)
function kur() {
  const MASA = document.documentElement.dataset.masa === '1';
  function h(etiket, oz, ...cocuk) {
    const e = document.createElement(etiket);
    for (const [a, d] of Object.entries(oz || {})) {
      if (d == null || d === false) continue;
      if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f);
      else e.setAttribute(a, d === true ? '' : d);
    }
    for (const c of cocuk.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
    return e;
  }
  const D = { v: null, hata: '', yukleniyor: false, no: 0, zamanlayici: 0, gorunur: false };
  const yuva = document.getElementById('ayMcp');
  const E = {};
  E.ozet = h('div', { class: 'mc-ozet', role: 'group', 'aria-label': 'Durum özeti' });
  E.not = h('small', { id: 'aMcpNot', class: 'kt-gizli' }, ayarNotu(null));
  E.yenile = h('button', { type: 'button', class: 'kt-btn', id: 'mcpYenile', title: 'Sunucuları şimdi yeniden yoklar (en sık 10 saniyede bir)', on: { click: () => oku(true) } }, 'Yeniden yokla');
  E.bantYazi = h('span');
  E.bant = h('div', { class: 'kt-bant', role: 'status', hidden: true }, E.bantYazi, h('button', { type: 'button', on: { click: () => oku(false) } }, 'Yeniden dene'));
  E.ic = h('div', { class: 'mc-ic' });
  E.duyuru = h('div', { class: 'kt-gizli', role: 'status', 'aria-live': 'polite' });
  const kok = h('div', { class: 'mc-gomulu' }, h('div', { class: 'mc-gomulu-ust' }, E.ozet, E.not, E.yenile), E.bant, E.ic, E.duyuru);
  const acik = () => D.gorunur;

  const hucre = (etiket, ana, alt, bos) => h('div', { class: bos ? 'mc-bos-h' : null }, h('span', { class: 'mc-etiket' }, etiket), ana, alt ? h('small', null, alt) : null);   // mc-bos-h: dar ekranda gizlenir
  function sunucuDugum(s, simdi) {
    const m = satirModeli(s, simdi);
    return h('div', { class: 'mc-sunucu', role: 'row', 'data-ad': m.ad },
      h('div', { class: 'mc-ad-h' }, h('div', { class: 'mc-ad', 'data-duzey': m.duzey }, h('i', { class: 'mc-nokta', 'aria-hidden': 'true' }), h('b', null, m.ad)),
        h('small', { class: 'mc-durum-yazi', 'data-duzey': m.duzey }, m.durumYazi), h('div', null, m.rozetler.map((r) => h('span', { class: 'mc-rozet', 'data-tur': r.tur || null, title: r.ipucu || null }, r.ad)))),
      hucre('Hedef', h('span', { class: 'mc-hedef' }, m.hedef), m.ortam), hucre('Kimlik', m.kimlik), hucre('Yoklama', m.yoklama, m.yoklamaAlt),
      hucre('Araç', h('span', { class: 'mc-sayi' }, m.arac), m.aracAlt, m.arac === '—'), hucre('Son kullanım', m.son, m.sonAlt, m.son === '—' && !/son açılış/.test(m.sonAlt)));
  }
  function ciz() {
    const j = D.v, simdi = Date.now();
    E.bant.hidden = !D.hata; E.bantYazi.textContent = D.hata;
    E.yenile.disabled = D.yukleniyor; E.yenile.textContent = D.yukleniyor ? 'yoklanıyor…' : 'Yeniden yokla';
    if (!j) { E.ozet.replaceChildren(); E.ic.replaceChildren(D.hata ? '' : h('p', { class: 'kt-yukleniyor' }, 'Sunucular yoklanıyor; ilk yoklama birkaç saniye sürer…')); return; }
    E.ozet.replaceChildren(...ozetHaplari(j.ozet).map((x) => h('span', { class: 'mc-hap', 'data-duzey': x.duzey || null }, x.duzey && x.duzey !== 'kapali' ? h('i', { class: 'mc-nokta' }) : null, h('b', null, x.sayi), x.ad)));
    const parcalar = [], giris = girisGerekenler(j.gruplar);
    if (giris.length) parcalar.push(h('div', { class: 'mc-yardim', role: 'note' }, h('b', null, `Giriş gereken sunucu: ${giris.join(', ')}`), String(j.giris_yardimi || '')));
    for (const g of Array.isArray(j.gruplar) ? j.gruplar : []) {
      const l = Array.isArray(g.sunucular) ? g.sunucular : [];
      parcalar.push(h('section', { class: 'mc-grup', 'data-grup': g.id }, h('h3', null, g.ad, h('span', null, l.length ? l.length + ' sunucu' : 'yok')), g.not ? h('p', null, g.not) : null,
        h('div', { class: 'mc-tablo', role: 'table', 'aria-label': g.ad },
          l.length ? h('div', { class: 'mc-bas', role: 'row' }, ['Sunucu', 'Hedef', 'Kimlik', 'Yoklama', 'Araç', 'Son kullanım'].map((x) => h('span', { role: 'columnheader' }, x))) : null,
          l.length ? l.map((s) => sunucuDugum(s, simdi)) : h('div', { class: 'mc-bos' }, g.id === 'ana' ? 'Ana oturumda MCP sunucusu yok.' : g.id === 'kapali' ? 'Kapatılmış ya da onay bekleyen sunucu yok.' : 'Tanımlı sunucu yok.'))));
    }
    const o = j.okundu || {};
    parcalar.push(h('p', { class: 'mc-dipnot' }, [
      j.yoklama_zamani ? `Son yoklama: ${sureYazi(j.yoklama_zamani, simdi)} (sonuç ${j.omur ? j.omur.yoklama : 60} sn, araç sayısı ${j.omur ? Math.round(j.omur.arac / 60) : 10} dk bellekte tutulur).` : '',
      j.son_yardimci ? `Yardımcı oturum en son ${sureYazi(j.son_yardimci, simdi)} açıldı.` : 'Yardımcı oturumun açılış kaydı henüz yok (panel yeniden başladıktan sonra ilk MCP işinde oluşur): yerel süreçlerin bağlandığı ancak o zaman doğrulanır.',
      j.hesap_baglayicilari ? '' : 'claude.ai hesap bağlayıcıları bu cihazda yüklenmez (Maestro uzun ömürlü anahtarla giriş yapar); yalnız cihazda tanımlı sunucular kullanılır.',
      o.yapilandirma === false ? 'UYARI: Claude Code yapılandırması okunamadı.' : '', o.giris_kayitlari === false ? 'UYARI: giriş kayıtları okunamadı.' : '',
      'Sayfa salt okunurdur; sunucu ekleme, kapatma ve giriş cihazda yapılır.'].filter(Boolean).join(' ')));
    E.ic.replaceChildren(...parcalar);
  }
  async function oku(taze) {
    if (D.yukleniyor) return;
    const no = ++D.no; D.yukleniyor = true; ciz();
    let j = null;
    try { const r = await fetch('/api/mcp/durum' + (taze ? '?taze=1' : ''), { credentials: 'same-origin', cache: 'no-store' }); j = await r.json(); if (!r.ok) j = { ...j, tamam: false }; } catch { j = null; }
    if (no !== D.no) return;
    D.yukleniyor = false;
    if (j && j.tamam) { D.v = j; D.hata = ''; ayarSatiri(j); if (taze) E.duyuru.textContent = 'Yoklama bitti: ' + ozetYazi(j.ozet); }
    else D.hata = (j && j.neden) || 'MCP durumu alınamadı; panele ulaşılamıyor olabilir.';
    ciz();
  }
  function ayarSatiri(j) { E.not.textContent = ayarNotu(j); }
  // Bölüm göründü / gizlendi: görünürken hemen ve dakikada bir yoklanır; gizlenince süren yanıt yok sayılır.
  function gorunum(g) {
    if (g === D.gorunur) return;
    D.gorunur = g; clearInterval(D.zamanlayici);
    if (g) { D.zamanlayici = setInterval(() => { if (acik() && !document.hidden) oku(false); }, 60000); oku(false); }
    else { D.no++; D.yukleniyor = false; }
  }
  async function ac() {                                 // #mcp ya da dışarıdan çağrı: Ayarlar → Bağlantılar
    if (window.maestroAyarlar) window.maestroAyarlar.ac('baglantilar');
    else { const d = document.getElementById('ayarlar'); if (d && !d.open) d.showModal(); gorunum(true); if (yuva) yuva.scrollIntoView({ block: 'start' }); }
  }
  if (!MASA && yuva) {
    yuva.replaceChildren(kok);
    window.addEventListener('maestro-ayarlar', (e) => { const d = e.detail || {}; gorunum(!!d.acik && (d.bolum === 'baglantilar' || d.bolum === '*')); });
    const ayarlar = document.getElementById('ayarlar');
    if (ayarlar) ayarlar.addEventListener('close', () => gorunum(false));
    window.addEventListener('hashchange', () => { if (rotaMi(location.hash)) ac(); });
    const d = window.maestroAyarlar && window.maestroAyarlar.durum();
    if (rotaMi(location.hash)) ac(); else if (d && d.acik && d.bolum === 'baglantilar' && d.gorunum !== 'liste') gorunum(true);
  }
  window.maestroMcp = { ac, durum: () => ({ acik: acik(), yuklendi: !!D.v, hata: D.hata, ozet: D.v ? D.v.ozet : null }) };
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body) kur();
