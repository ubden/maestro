// gor-kart.js — Kütüphane "önizleme durumu" görünümü (tembel modül). Eskiden "Bu tür çevrimiçi açılamıyor" diyen çıkmaz karttı
// (sahibinin bildirimi, 2026-12-10); artık her durumda EYLEME dönük bir durum gösterir ve NEDENİNİ söyler:
//   üst düzey artefakt (ikizi olmayan .stp / .dxf / .cdr / .eps / .ai, tanınmayan tür):
//     hazırlanıyor (ikiz / dönüşüm sırada ya da işleniyor; kendiliğinden yenilenir) · "Önizleme oluştur" (servisin dönüştürme ucu, sahibinin
//     kapısından; çıktı yeni belge olarak açılır) · önizleme hazır (aç) · yakında (servis bu biçim için ikiz üretmiyor: neden yazılır)
//   arşiv içindeki giriş (c.ic + c.eylem): "İçe al ve aç" · içe alma sürüyor (ilerleme) · onay bekliyor (maliyet tahmini) · içe almada atlandı
// Her durumda dosya indirilebilir. Hiçbir dosya içeriği okunmaz ya da çalıştırılmaz; bütün metinler textContent ile basılır.
export function kartSatirlari(c) {                       // [[etiket, değer]] (boş değerler atılır)
  const d = c.ic ? {} : ((c.surum && c.surum.dosyalar && c.surum.dosyalar[0]) || {}), k = c.kart || {}, o = !c.ic && k.olcum && typeof k.olcum === 'object' ? k.olcum : {};
  const sayi = (n, ek) => (Number.isFinite(n) && n > 0 ? n.toLocaleString('tr-TR') + ' ' + ek : '');
  return [['Dosya', c.ic ? c.kaynak.ad : d.ad], ['Tür', c.ic ? '' : (k.tur_adi || '')], ['Biçim', String(c.kaynak.bicim || d.bicim || '').toUpperCase()], ['İçerik türü', c.ic ? '' : d.mime],
    ['Boyut', c.boyutYazi(c.kaynak.boyut || d.boyut)], ['Süre', c.sureYazi(d.sure)], ['Sayfa', sayi(d.sayfa, 'sayfa')], ['İçerik', sayi(o.giris_sayisi, 'dosya')], ['Geometri', sayi(o.ucgen_sayisi, 'üçgen') || sayi(o.kose_sayisi, 'köşe')],
    ['Ölçü', typeof c.olcuYazi === 'function' && (o.birim || o.en_mm) ? c.olcuYazi(o) : ''],
    ['Oluşturma', c.ic ? '' : c.tarihSaat(c.ayrinti && c.ayrinti.olusturma)], ['SHA-256', d.sha256]].filter((x) => x[1]);
}
const ASAMA2 = { harita: 'Harita görüntüleyicisi (GeoJSON, KML, GPX) sonraki aşamada eklenecek.', kitap: 'E-kitap okuyucu (EPUB) sonraki aşamada eklenecek.' };
// Arşiv girişinin eylem durumu → {baslik, metin, dugmeler: ['ice-al' | 'onayla' | 'iptal'], ilerleme?: 0..100}. e: {durum, neden, is?: iş özeti, tahmin?, hata?}
export function girisDurumu(e) {
  const d = (e && e.durum) || 'ice-al', neden = (e && e.neden) || '', is = (e && e.is) || null;
  if (d === 'hazirlaniyor') return { baslik: 'Önizleme hazırlanıyor', metin: ['Arşiv içe alınıyor' + (is && is.durum ? ' (' + is.durum + ')' : '') + '; bu dosyanın belgesi hazır olunca burada kendiliğinden açılır.', is ? is.sayim + '.' : '', (e && e.tahmin) || ''].filter(Boolean).join(' '),
    dugmeler: ['iptal'], ilerleme: is ? is.yuzde : 0 };
  if (d === 'onay') return { baslik: 'İçe alma onayınızı bekliyor', metin: [(e && e.tahmin) || 'Tahmini maliyet kalan aylık sınırı aşıyor.', 'Onaylarsanız arşivdeki dosyalar belgeye dönüştürülür ve bu dosya burada açılır.'].join(' '), dugmeler: ['onayla', 'iptal'] };
  if (d === 'ikiz-bekle') return { baslik: 'Önizleme hazırlanıyor', metin: 'Servis bu dosyanın önizleme ikizini üretiyor' + (e && e.tur ? ' (' + String(e.tur).toUpperCase() + ')' : '') + '; hazır olunca burada kendiliğinden açılır. Arşivin tamamını içe almak isterseniz aşağıdaki düğmeyi kullanın.',
    dugmeler: e && e.iceAl ? ['ice-al'] : [] };
  if (d === 'neden') return { baslik: 'Bu dosya çevrimiçi önizlenemiyor', metin: String(neden || 'Servis bu giriş için önizleme üretemedi').replace(/[.\s]+$/, '') + '. Dosyayı indirebilirsiniz.', dugmeler: e && e.iceAl ? ['ice-al'] : [] };
  if (d === 'takildi') return { baslik: 'İçe alma ilerlemiyor', metin: ['60 saniyedir ilerleme yok: iş sırada bekliyor olabilir (içe alma işçisi dakikada bir çalışır) ya da takılmıştır.', is ? is.sayim + '.' : '', 'Bekleyebilir, işi iptal edebilir ya da dosyayı indirebilirsiniz.'].filter(Boolean).join(' '),
    dugmeler: ['iptal'], ilerleme: is ? is.yuzde : 0 };
  if (d === 'uye-yok') return { baslik: 'Bu dosya içe alınmadı', metin: ['Arşiv içe alındı ama bu giriş için açılacak belge bulunamadı (aynı içerik başka bir belgede var, sistem / çalıştırılabilir dosya ya da desteklenmeyen tür).', is ? 'İş: ' + is.sayim + '.' : '', 'Dosyayı indirebilirsiniz.'].filter(Boolean).join(' '), dugmeler: [] };
  if (d === 'desteksiz') return { baslik: 'Bu dosya sunucuda hazırlanarak açılır', metin: neden + ' Servis toplu içe almayı henüz desteklemiyor (Ubden Ortak 0.5.0 gerekir); dosyayı indirebilirsiniz.', dugmeler: [] };
  return { baslik: 'Önizleme için arşivi içe alın', metin: neden + ' Arşiv içe alınınca her dosya kendi belgesi olur (önizleme ikizi, metin, OCR, hafıza kaydı) ve buradan açılır.', dugmeler: ['ice-al'] };
}

export async function ac(c) {
  const { h, simge, kok } = c;
  const g = c.ic ? 'kart' : c.gorunumBul(c.kart), kayit = c.GORUNUM[g] || c.GORUNUM.kart;
  let bitti = false, z = 0, secenek = null, gidiyor = false, hata = '';
  const oniz = c.onizleme ? h('img', { class: 'kt-ileti-oniz', alt: 'Önizleme', src: c.onizleme }) : h('span', { class: 'kt-kunye-simge', 'aria-hidden': 'true' }, simge(kayit.simge));
  if (oniz.tagName === 'IMG') oniz.addEventListener('error', () => oniz.replaceWith(h('span', { class: 'kt-kunye-simge', 'aria-hidden': 'true' }, simge(kayit.simge))));
  const sha = (v) => h('code', { class: 'kt-sha', title: v }, v);
  const baslik = h('p', { class: 'kt-ileti-baslik' }), not = h('p', { class: 'kt-kunye-not' }), cubuk = h('progress', { class: 'kt-kunye-cubuk', max: '100', hidden: true, 'aria-label': 'İlerleme' });
  const ek = h('p', { class: 'kt-not', role: 'status', hidden: true }), dugmeler = h('div', { class: 'kt-dugmeler' });
  kok.replaceChildren(h('div', { class: 'kt-kunye' }, oniz, baslik, not, cubuk, ek,
    !c.ic && c.kart.uyari ? h('p', { class: 'kt-not', 'data-tur': 'uyari' }, String(c.kart.uyari).slice(0, 300)) : null,
    h('dl', { class: 'kt-kunye-liste' }, kartSatirlari(c).flatMap(([ad, deger]) => [h('dt', null, ad), h('dd', null, ad === 'SHA-256' ? sha(String(deger)) : String(deger))])), dugmeler));
  const bildir = (metin, tur) => { ek.textContent = metin || ''; ek.dataset.tur = tur || 'bilgi'; ek.hidden = !metin; };
  const dugme = (ad, is, birincil, kapali, ipucu) => h('button', { type: 'button', class: 'kt-btn' + (birincil ? ' kt-birincil' : ''), disabled: kapali || gidiyor, title: ipucu || null, on: { click: is } }, ad);
  const indirD = (birincil) => h('button', { type: 'button', class: 'kt-btn' + (birincil ? ' kt-birincil' : ''), on: { click: () => c.indir() } }, simge('indir'), 'İndir');
  if (c.ekNot) bildir(c.ekNot, 'uyari');

  // ---------- arşiv içindeki giriş: içe alma eylemleri (işi arşiv görüntüleyicisi yürütür) ----------
  if (c.ic) {
    const e = c.eylem || {}, d = girisDurumu(e);
    baslik.textContent = d.baslik; not.textContent = d.metin;
    if (d.ilerleme != null) { cubuk.hidden = false; cubuk.value = d.ilerleme; }
    if (e.hata) bildir(e.hata, 'hata');
    const cagir = (ne) => async (olay) => { const b = olay.currentTarget; b.disabled = true; try { await e.yap(ne); } finally { if (b.isConnected) b.disabled = false; } };
    dugmeler.replaceChildren(...[d.dugmeler.includes('ice-al') && e.yap ? dugme('İçe al ve aç', cagir('ice-al'), true) : null, d.dugmeler.includes('onayla') && e.yap ? dugme('Onayla ve içe al', cagir('onayla'), true) : null,
      d.dugmeler.includes('iptal') && e.yap ? dugme('İçe almayı iptal et', cagir('iptal')) : null, indirD(!d.dugmeler.length)].filter(Boolean));
    return null;
  }

  // ---------- üst düzey artefakt: ikiz / dönüştürme durumu ----------
  if (ASAMA2[g]) { baslik.textContent = kayit.ad + ' bu sürümde konsolda açılamıyor'; not.textContent = ASAMA2[g]; dugmeler.replaceChildren(indirD(true)); return null; }
  const imza = (k) => JSON.stringify([k.ikizler || [], (k.icerik || {}).ikiz || '', k.gorunum || '', (k.onizleme || {}).durum || '']);
  const ilkIkiz = imza(c.kart);
  const BOS = 'Belgenin ilk sayfası boş (tek renk) çiziliyor: dosyanın PDF bölümü görünür içerik taşımıyor olabilir (PDF uyumlu kaydedilmiş Illustrator dosyalarında sık görülür). Başka bir biçime dönüştürerek önizleme oluşturmayı deneyebilirsiniz; dosyanın çizimi PDF bölümünde hiç yoksa dönüştürülen kopya da boş çıkar (o durumda dosyayı indirip kendi programında açın).';
  async function ikizIste(tur) {                           // Ortak 0.5.1: önizleme ikizi (yeni belge açılmaz); hazır olunca belge yeniden açılır
    gidiyor = true; hata = ''; ciz();
    const j = await c.istek(`/api/ortak/kutuphane/${c.id}/ikiz`, tur ? { tur } : {});
    gidiyor = false; if (bitti || !c.gecerli()) return;
    if (!j.tamam) { hata = c.kapiNotu(j, 'Önizleme oluşturma'); return ciz(); }
    if (j.onizleme && j.onizleme.durum === 'hazir') return c.tazele();
    if (j.onizleme && j.onizleme.durum === 'yok') { hata = j.onizleme.neden || j.metin || 'Önizleme üretilemedi.'; return ciz(); }
    c.kart.onizleme = j.onizleme; ciz();
  }
  async function olustur(hedef) {
    gidiyor = true; hata = ''; ciz();
    const j = await c.istek(`/api/ortak/kutuphane/${c.id}/donustur`, { hedef });
    gidiyor = false; if (bitti || !c.gecerli()) return;
    if (!j.tamam) { hata = c.kapiNotu(j, 'Önizleme oluşturma'); return ciz(); }
    if (c.kirlet) c.kirlet();
    const urun = j.is && j.is.durum === 'tamam' && Array.isArray(j.is.urunler) && j.is.urunler[0] ? j.is.urunler[0].id : '';
    if (urun) return c.uyeAc(urun);
    await oku();
  }
  function ciz() {
    let d = c.hazirlaDurumu(c.kart, secenek);
    if (c.bos) {                                           // PDF boş çiziliyor: başka biçime dönüştürerek önizleme (pdf hedefi işe yaramaz)
      const hedef = secenek && secenek.tamam !== false ? ['svg', 'png', 'jpg', 'webp'].find((x) => (secenek.hedefler || []).includes(x)) || '' : '';
      d = d.durum === 'hazirlaniyor' || d.durum === 'urun' ? { ...d, baslik: d.durum === 'urun' ? 'Dönüştürülmüş önizleme hazır' : d.baslik } : { durum: !secenek ? 'bekle' : hedef ? 'olustur' : 'yakinda', hedef, baslik: 'Önizleme boş göründü',
        metin: BOS + (secenek && !hedef ? ' Servis bu dosya için başka bir önizleme biçimi sunmuyor.' : '') };
    }
    baslik.textContent = d.baslik; not.textContent = d.metin;
    cubuk.hidden = d.durum !== 'hazirlaniyor' && !gidiyor; if (!cubuk.hidden) cubuk.removeAttribute('value');
    if (hata) bildir(hata, 'hata'); else if (!c.ekNot) bildir('');
    const l = [];
    if (d.durum === 'urun') l.push(dugme('Önizlemeyi aç', () => c.uyeAc(d.urun), true));
    else if (d.durum === 'olustur' && d.ikiz) l.push(dugme(gidiyor ? 'üretiliyor…' : 'Önizleme oluştur' + (d.hedef ? ' (' + d.hedef.toUpperCase() + ')' : ''), () => ikizIste(d.hedef), true));
    else if ((d.durum === 'olustur' || d.durum === 'hata') && d.hedef) l.push(dugme(gidiyor ? 'oluşturuluyor…' : (d.durum === 'hata' ? 'Yeniden dene' : 'Önizleme oluştur') + ' (' + d.hedef.toUpperCase() + ')', () => olustur(d.hedef), true));
    else if (d.durum === 'yakinda') l.push(dugme('Önizleme oluştur · yakında', () => {}, false, true, d.metin));
    if (c.bos) l.push(dugme('Yine de PDF olarak aç', () => c.bos.yineAc()));
    l.push(indirD(!l.length || d.durum === 'yakinda'));
    dugmeler.replaceChildren(...l);
    clearTimeout(z);
    if (d.durum === 'hazirlaniyor' && !bitti) z = setTimeout(yokla, 4000);
  }
  async function oku() {
    const j = await c.istek(`/api/ortak/kutuphane/${c.id}/donusum`);
    if (bitti || !c.gecerli()) return;
    secenek = j.tamam ? j : { tamam: false, neden: j.neden || 'servis yanıt vermedi', isler: [] };
    ciz();
  }
  async function yokla() {                                 // ikiz geldi mi (kart değişti mi) → belgeyi yeniden aç; gelmediyse dönüşüm kuyruğuna yeniden bak
    const k = await c.istek(`/api/ortak/kutuphane/${c.id}/kart`);
    if (bitti || !c.gecerli()) return;
    if (k.tamam && k.kart && imza(k.kart) !== ilkIkiz) { c.tazele(); return; }
    await oku();
  }
  ciz();
  oku();
  return () => { bitti = true; clearTimeout(z); };
}
