// yukle.js — Kütüphane yükleme penceresi (tembel modül; "Yükle" düğmesi ya da dosya bırakılınca).
// Sürükle-bırak / dosya seçici; her dosya için başlık ve etiket; parçalı yükleme (panel: POST yukleme → PUT parca/<n> × n → POST bitir),
// ilerleme çubuğu, iptal, hata olursa kaldığı parçadan sürdürme (parçayı yinelemek zararsızdır; oturum serviste 24 saat yaşar).
// Hepsi sahibinin kapısındadır (X-Maestro-Posta: 1 + Cloudflare Access); dosyanın türünü servis İÇERİKTEN tanır, ad yalnız ipucudur.
// İstemci sınırı: dosya başına 1 GB (asıl sınırı servis bildirir: varsayılan 200 MB), bir seferde 200 dosya.
// Koleksiyon (Ubden Ortak 0.5.0): birden çok dosya tek bir koleksiyonda toplanabilir (5 ve üstünde varsayılan). İlk dosya koleksiyonu ADIYLA
// açar / bulur, servis kimliğini döndürür; sonraki dosyalar o kimliğe eklenir. Aynı içerik ikinci kez açılmaz ("zaten var"). Her dosyanın
// kendi ilerlemesi vardır; hata alan dosya tek başına yeniden denenir. Servis yüklemede maliyet tahmini DÖNMEZ (dosyalar içerik hattından
// tek tek geçer; harcama sağlayıcı tavanlarıyla sınırlıdır): dönerse (`tahmin`) başlamadan önce gösterilir.
export const AZAMI_BAYT = 1024 * 1024 * 1024, AZAMI_DOSYA = 200, KOLEKSIYON_ESIK = 5;
export function koleksiyonAdi(dosyalar, simdi) {          // öneri: ortak üst klasör adı; yoksa "Yükleme 10.12.2026 14:05"
  const kokler = new Set((dosyalar || []).map((f) => String((f && f.webkitRelativePath) || '').split('/')[0]).filter(Boolean));
  if (kokler.size === 1) return [...kokler][0].slice(0, 120);
  const t = new Date(simdi || Date.now()), iki = (x) => String(x).padStart(2, '0');
  return `Yükleme ${iki(t.getDate())}.${iki(t.getMonth() + 1)}.${t.getFullYear()} ${iki(t.getHours())}:${iki(t.getMinutes())}`;
}
export function koleksiyonYolu(f) {                       // koleksiyon içi göreli yol: klasör seçildiyse kök klasör atılır; değilse dosya adı
  const p = String((f && f.webkitRelativePath) || '').split('/').filter(Boolean);
  return (p.length > 1 ? p.slice(1).join('/') : String((f && f.name) || '')).replace(/\\/g, '/').slice(0, 580);
}
export function basliktanAd(ad) {                        // "Q4 rapor_son.pdf" → "Q4 rapor son"
  return String(ad || '').replace(/\.[A-Za-z0-9]{1,8}$/, '').replace(/[_\s]+/g, ' ').trim().slice(0, 200) || 'Adsız dosya';
}
export function etiketCoz(metin) {                       // "a, b ,, c" → ["a","b","c"] (en çok 12, her biri ≤ 40)
  return [...new Set(String(metin || '').split(/[,;\n]/).map((x) => x.replace(/\s+/g, ' ').trim().slice(0, 40)).filter(Boolean))].slice(0, 12);
}
export function iceAlmaYazi(v) {                         // Ortak 0.5.8 yükleme yanıtının `ice_alma` alanı → bildirim satırı parçası
  if (!v || !v.durum) return '';
  const ad = { tahmin: 'içe alma hazırlanıyor', 'onay-bekliyor': 'içe alma sahibinin onayını bekliyor', sirada: 'içe alınıyor', isleniyor: 'içe alınıyor', tamam: 'içe alındı', iptal: 'içe alma iptal', hata: 'içe alınamadı' }[v.durum] || 'içe alma';
  return v.is ? `${ad} (#${v.is})` : ad;
}
export function yuzde(gonderilen, toplam) { return toplam > 0 ? Math.max(0, Math.min(100, Math.floor(gonderilen / toplam * 100))) : 0; }

let acikPencere = null;
export function ac(c) {
  const { h, simge } = c;
  if (acikPencere && acikPencere.isConnected) { acikPencere.ekle(c.dosyalar); return; }
  const K = '/api/ortak/kutuphane/yukleme', isler = [];
  let calisiyor = false, kolId = '', kolElle = false;
  const kolKutu = h('input', { type: 'checkbox', id: 'ktYukleKol' }), kolAd = h('input', { type: 'text', class: 'kt-girdi', maxlength: '120', 'aria-label': 'Koleksiyon adı', placeholder: 'Koleksiyon adı' });
  const kolSatir = h('div', { class: 'kt-yukle-kol', hidden: true }, h('label', { for: 'ktYukleKol' }, kolKutu, h('span', null, 'Bir koleksiyonda topla')), kolAd,
    h('small', { class: 'kt-aciklama' }, 'Dosyalar tek bir koleksiyon kartı altında durur; her biri kendi belgesidir (önizleme, metin, OCR). Aynı içerik ikinci kez eklenmez.'));
  const kolAc = h('button', { type: 'button', class: 'kt-btn', hidden: true }, 'Koleksiyonu aç');
  if (c.koleksiyon && /^a_[0-9a-f]{16}$/.test(c.koleksiyon.id || '')) { kolId = c.koleksiyon.id; kolAd.value = String(c.koleksiyon.baslik || '').slice(0, 120); kolKutu.checked = true; }   // var olan koleksiyona ekleme
  const topluMu = () => kolKutu.checked && (isler.length > 1 || !!kolId);
  function kolCiz() {
    kolSatir.hidden = isler.length < 2 && !kolId;
    if (!kolElle && !kolId) kolKutu.checked = isler.length >= KOLEKSIYON_ESIK;
    if (!kolAd.value.trim()) kolAd.value = koleksiyonAdi(isler.map((i) => i.dosya));
    kolAd.disabled = !kolKutu.checked || !!kolId; kolKutu.disabled = !!kolId || calisiyor;
    liste.classList.toggle('kt-toplu', topluMu());
  }
  kolKutu.addEventListener('change', () => { kolElle = true; kolCiz(); });
  const secici = h('input', { type: 'file', multiple: true, hidden: true });
  const birak = h('button', { type: 'button', class: 'kt-yukle-alan', on: { click: () => secici.click() } }, simge('yukle'), h('b', null, 'Dosyaları buraya bırakın ya da seçin'),
    h('span', null, 'Video, ses, görsel, PDF, ofis, zip / site, 3B model, kod… Tür içerikten tanınır.'));
  const liste = h('div', { class: 'kt-yukle-liste' });
  const durum = h('p', { class: 'kt-not', role: 'status', hidden: true });
  const baslat = h('button', { type: 'button', class: 'kt-btn kt-birincil', disabled: true }, 'Yükle');
  const kapatD = h('button', { type: 'button', class: 'kt-btn' }, 'Kapat');
  const d = h('dialog', { class: 'kt-yukle', 'aria-labelledby': 'ktYukleBaslik' },
    h('div', { class: 'kt-yukle-ic' }, h('div', { class: 'kt-yukle-ust' }, h('h3', { id: 'ktYukleBaslik' }, 'Kütüphaneye yükle'), h('button', { type: 'button', class: 'kt-kapat', 'aria-label': 'Kapat', on: { click: () => kapat() } }, '×')),
      birak, secici, kolSatir, liste, durum, h('div', { class: 'kt-yukle-alt' }, h('small', { class: 'kt-aciklama' }, 'Yükleme yalnız sahibinin doğrulanmış oturumundan yapılır. Dosyalar çalıştırılmaz; arşivler açılmadan listelenir.'), kolAc, kapatD, baslat)));
  const bildir = (metin, hata) => { durum.textContent = metin || ''; durum.dataset.tur = hata ? 'hata' : 'bilgi'; durum.hidden = !metin; };
  const acikIs = () => isler.some((i) => i.durum === 'bekliyor' || i.durum === 'hata');

  function satirCiz(i) {
    const baslik = h('input', { type: 'text', class: 'kt-girdi', maxlength: '200', value: i.baslik, 'aria-label': 'Başlık', placeholder: 'Başlık' });
    const etiket = h('input', { type: 'text', class: 'kt-girdi', maxlength: '300', value: i.etiket, 'aria-label': 'Etiketler (virgülle)', placeholder: 'Etiketler (virgülle): rapor, 2026' });
    baslik.addEventListener('input', () => { i.baslik = baslik.value; }); etiket.addEventListener('input', () => { i.etiket = etiket.value; });
    i.cubuk = h('progress', { max: '100', value: '0', 'aria-label': 'İlerleme' });
    i.yazi = h('small', { class: 'kt-yukle-durum' }, c.boyutYazi(i.dosya.size));
    i.dugme = h('button', { type: 'button', class: 'kt-hap' }, 'Kaldır');
    i.dugme.addEventListener('click', () => isDugmesi(i));
    i.alanlar = [baslik, etiket];
    i.satir = h('div', { class: 'kt-yukle-satir', 'data-durum': i.durum }, h('div', { class: 'kt-yukle-ad' }, simge('belge'), h('b', { title: i.dosya.name }, i.dosya.name), i.dugme), h('div', { class: 'kt-yukle-alanlar' }, baslik, etiket), i.cubuk, i.yazi);
    return i.satir;
  }
  function isGuncelle(i, durum_, yazi) {
    i.durum = durum_; i.satir.dataset.durum = durum_; if (yazi != null) i.yazi.textContent = yazi;
    for (const a of i.alanlar) a.disabled = durum_ !== 'bekliyor' && durum_ !== 'hata';
    i.dugme.textContent = { bekliyor: 'Kaldır', yukleniyor: 'İptal', hata: 'Yeniden dene', bitti: 'Aç', iptal: 'Kaldır' }[durum_] || 'Kaldır';
    baslat.disabled = calisiyor || !acikIs(); baslat.textContent = isler.some((x) => x.durum === 'hata') && !isler.some((x) => x.durum === 'bekliyor') ? 'Sürdür' : 'Yükle';
  }
  async function isDugmesi(i) {
    if (i.durum === 'bitti') { kapat(); if (i.id) c.ac(i.id); return; }
    if (i.durum === 'yukleniyor') { i.iptal = true; if (i.denetim) i.denetim.abort(); return; }
    if (i.durum === 'hata') { if (calisiyor) return; calisiyor = true; baslat.disabled = true; await yukle(i); calisiyor = false; baslat.disabled = !acikIs(); kolCiz(); return; }   // yalnız bu dosya yeniden denenir
    if (i.yukleme) fetch(`${K}/${i.yukleme}`, { method: 'DELETE', credentials: 'same-origin', headers: { 'X-Maestro-Posta': '1' } }).catch(() => {});   // yarım oturum serviste kalmasın
    isler.splice(isler.indexOf(i), 1); i.satir.remove(); baslat.disabled = calisiyor || !acikIs(); kolCiz();
  }
  function ekle(dosyalar) {
    let atlanan = 0;
    for (const f of dosyalar || []) {
      if (!(f instanceof File) || isler.length >= AZAMI_DOSYA) { atlanan++; continue; }
      if (!f.size || f.size > AZAMI_BAYT) { atlanan++; bildir(`"${f.name}" ${f.size ? '1 GB sınırını aşıyor' : 'boş'}; eklenmedi.`, true); continue; }
      const i = { dosya: f, baslik: basliktanAd(f.name), etiket: '', durum: 'bekliyor', yukleme: '', sonraki: 0, plan: null, id: '' };
      isler.push(i); liste.append(satirCiz(i));
    }
    if (atlanan && isler.length >= AZAMI_DOSYA) bildir(`Bir seferde en çok ${AZAMI_DOSYA} dosya yüklenir.`, true);
    baslat.disabled = calisiyor || !acikIs(); kolCiz();
  }
  async function parcaGonder(i, p) {                      // tek parça; ağ hatasında 3 kez dener (parçayı yinelemek zararsız)
    for (let deneme = 0; ; deneme++) {
      i.denetim = new AbortController();
      try {
        const r = await fetch(`${K}/${i.yukleme}/parca/${p.no}`, { method: 'PUT', credentials: 'same-origin', cache: 'no-store', signal: i.denetim.signal,
          headers: { 'X-Maestro-Posta': '1', 'Content-Type': 'application/octet-stream' }, body: i.dosya.slice(p.bas, p.son) });
        const j = await r.json().catch(() => ({}));
        if (r.ok && j.tamam !== false) return { tamam: true };
        if (r.status < 500 && r.status !== 429) return { tamam: false, http: r.status, neden: j.neden || 'HTTP ' + r.status };
      } catch (e) { if (i.iptal) return { tamam: false, iptal: true }; }
      if (deneme >= 2) return { tamam: false, neden: 'Bağlantı kesildi; "Sürdür" ile kaldığı yerden devam edebilirsiniz.' };
      await new Promise((t) => setTimeout(t, 800 * (deneme + 1)));
    }
  }
  async function yukle(i) {
    i.iptal = false; isGuncelle(i, 'yukleniyor', 'hazırlanıyor…');
    if (!i.yukleme) {
      const toplu = topluMu() || !!kolId;
      const j = await c.istek(K, { ad: i.dosya.name, boyut: i.dosya.size, baslik: i.baslik.trim() || basliktanAd(i.dosya.name), etiketler: etiketCoz(i.etiket),
        ...(toplu ? { koleksiyon: kolId || kolAd.value.trim() || koleksiyonAdi(isler.map((x) => x.dosya)), yol: koleksiyonYolu(i.dosya) } : {}) });
      if (!j.tamam) return isGuncelle(i, 'hata', j.http === 403 ? 'Yükleme yalnız sahibinin doğrulanmış oturumundan yapılır: ' + (j.neden || '') : (j.http === 404 && j.ayrinti ? j.ayrinti : (j.neden || 'Yükleme başlatılamadı.')));
      i.yukleme = j.yukleme; i.plan = c.parcalar(i.dosya.size, j.parca_boyu); i.sonraki = 0;
    }
    for (; i.sonraki < i.plan.length; i.sonraki++) {
      const p = i.plan[i.sonraki];
      i.cubuk.value = yuzde(p.bas, i.dosya.size); i.yazi.textContent = `${c.boyutYazi(p.bas)} / ${c.boyutYazi(i.dosya.size)} · parça ${p.no} / ${i.plan.length}`;
      const s = await parcaGonder(i, p);
      if (s.iptal) { fetch(`${K}/${i.yukleme}`, { method: 'DELETE', credentials: 'same-origin', headers: { 'X-Maestro-Posta': '1' } }).catch(() => {}); i.yukleme = ''; i.cubuk.value = 0; return isGuncelle(i, 'iptal', 'iptal edildi'); }
      if (!s.tamam) { if (s.http === 404) { i.yukleme = ''; i.sonraki = 0; } return isGuncelle(i, 'hata', s.neden || 'Parça yüklenemedi.'); }
    }
    i.cubuk.value = 100; i.yazi.textContent = 'kaydediliyor (tür tanınıyor)…';
    const b = await c.istek(`${K}/${i.yukleme}/bitir`, {});
    if (!b.tamam) { if (b.http === 404) { i.yukleme = ''; i.sonraki = 0; } return isGuncelle(i, 'hata', b.neden || 'Dosya kaydedilemedi.'); }
    i.id = b.id; i.yukleme = '';
    if (b.koleksiyon && !kolId) { kolId = b.koleksiyon; kolCiz(); }
    i.iceAlma = b.ice_alma && b.ice_alma.durum ? b.ice_alma : null;   // Ortak 0.5.8: arşiv kendiliğinden içe alınır
    isGuncelle(i, 'bitti', [b.yinelenen ? 'zaten var (yeni belge açılmadı)' : 'yüklendi', b.gorunum ? (c.GORUNUM && c.GORUNUM[b.gorunum] ? c.GORUNUM[b.gorunum].ad : b.gorunum) : '', iceAlmaYazi(i.iceAlma), b.uyari || ''].filter(Boolean).join(' · '));
    c.bitti({ ...b, toplu: !!kolId });
  }
  async function hepsi() {
    if (calisiyor) return;
    calisiyor = true; baslat.disabled = true; bildir('');
    for (const i of isler.slice()) if (i.durum === 'bekliyor' || i.durum === 'hata') await yukle(i);
    calisiyor = false; baslat.disabled = !acikIs();
    const biten = isler.filter((i) => i.durum === 'bitti').length, hatali = isler.filter((i) => i.durum === 'hata').length;
    const arsiv = isler.filter((i) => i.durum === 'bitti' && i.iceAlma).length;
    bildir(hatali ? `${biten} dosya yüklendi, ${hatali} dosyada hata var: satırındaki "Yeniden dene" ile yalnız o dosyayı yineleyebilirsiniz.` : biten ? (kolId ? `${biten} dosya koleksiyona eklendi; içerik (metin, OCR, etiket, özet) arka planda işleniyor.` : `${biten} dosya yüklendi ve Kütüphane'de görünüyor; içerik (metin, OCR, etiket, özet) arka planda işleniyor.`) + (arsiv ? ` ${arsiv} arşiv kendiliğinden içe alınıyor.` : '') : '', hatali > 0);
    if (kolId) { kolAc.hidden = false; kolAc.onclick = () => { const k = kolId; kapat(); c.ac(k); }; if (c.yenile) c.yenile(); }
    kolCiz();
  }
  function kapat() {
    if (calisiyor && !confirm('Yükleme sürüyor. Kapatılırsa süren yükleme iptal edilir. Kapatılsın mı?')) return;
    for (const i of isler) { if (i.durum === 'yukleniyor') { i.iptal = true; if (i.denetim) i.denetim.abort(); } else if (i.yukleme) fetch(`${K}/${i.yukleme}`, { method: 'DELETE', credentials: 'same-origin', headers: { 'X-Maestro-Posta': '1' } }).catch(() => {}); }
    d.close(); d.remove(); acikPencere = null;
  }
  secici.addEventListener('change', () => { ekle(secici.files); secici.value = ''; });
  baslat.addEventListener('click', hepsi); kapatD.addEventListener('click', kapat);
  d.addEventListener('cancel', (e) => { e.preventDefault(); kapat(); });
  d.addEventListener('dragover', (e) => { e.preventDefault(); e.stopPropagation(); birak.classList.add('kt-ustunde'); });
  d.addEventListener('dragleave', () => birak.classList.remove('kt-ustunde'));
  d.addEventListener('drop', (e) => { e.preventDefault(); e.stopPropagation(); birak.classList.remove('kt-ustunde'); if (e.dataTransfer && e.dataTransfer.files) ekle(e.dataTransfer.files); });
  d.ekle = ekle; acikPencere = d; kolCiz();
  (c.pencere && c.pencere.isConnected ? c.pencere : document.body).append(d);
  d.showModal();
  ekle(c.dosyalar);
}
