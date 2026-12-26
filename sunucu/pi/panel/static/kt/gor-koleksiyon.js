// gor-koleksiyon.js — Kütüphane koleksiyon sayfası (tembel modül; Ubden Ortak 0.5.0): içe alınmış arşivin / çok dosyalı yüklemenin
// üyeleri. Solda klasör ağacı, sağda üye ızgarası (tür çipleri, koleksiyon içinde arama, içerik / OCR durumu rozetleri); üstte içe alma
// durumu: toplam / işlenen / atlanan / hatalı / OCR bekleyen, ilerleme çubuğu, iptal (ve maliyet onayı). Üyeye tıklanınca belge tam
// görüntüleyicide açılır (geri düğmesi koleksiyona döner). Veri: GET /api/ortak/kutuphane/<id>/koleksiyon (aynı kaynak; içerik yok).
// İptal / onay sahibinin kapısındadır. Bütün metinler textContent ile basılır.
// v5 (2026-12-10): koleksiyon bir arşivin içe alınmasıyla oluştuysa üstte KAYNAK satırı (arşivi aç / özgün arşivi indir; arşivin kendi kartı ana ızgarada
// gizlidir); durum başlığı servisin `durum.hal` alanına göre yazılır (işleniyor | tamam | iptal | boş; üyesiz koleksiyon "işleniyor"da kalmaz); iptal
// düğmesine basılınca iş kapanana dek "iptal ediliyor…" gösterilir.
export function klasorler(uyeler) {                      // üyelerin yollarından klasör listesi: [{yol, ad, derinlik, sayi}] (alfabetik; '' = tümü)
  const s = new Map();
  for (const u of Array.isArray(uyeler) ? uyeler : []) {
    const p = String((u && u.yol) || '').split('/').slice(0, -1); let yol = '';
    for (let i = 0; i < p.length && i < 8; i++) { yol += (yol ? '/' : '') + p[i]; const k = s.get(yol) || { yol, ad: p[i], derinlik: i, sayi: 0 }; k.sayi++; s.set(yol, k); }
  }
  return [...s.values()].sort((a, b) => a.yol.localeCompare(b.yol, 'tr', { numeric: true }));
}
const DUZ = (x) => String(x || '').toLocaleLowerCase('tr');
export function suz(uyeler, f) {                         // {klasor, gorunum, q} → süzülmüş üyeler (klasör: o klasör ve altı)
  const q = DUZ(f && f.q).trim().split(/\s+/).filter(Boolean), kl = String((f && f.klasor) || ''), g = String((f && f.gorunum) || '');
  return (Array.isArray(uyeler) ? uyeler : []).filter((u) => u && (!kl || String(u.yol || '').startsWith(kl + '/')) && (!g || u.gorunum === g)
    && (!q.length || q.every((t) => DUZ(u.baslik + ' ' + u.yol).includes(t))));
}
export function turSayilari(uyeler) {                    // {görünüm: sayı} (çipler)
  const c = {}; for (const u of Array.isArray(uyeler) ? uyeler : []) if (u && u.gorunum) c[u.gorunum] = (c[u.gorunum] || 0) + 1;
  return c;
}
export function uyeRozeti(u) {                           // içerik / OCR durumu → {yazi, tur: 'tamam' | 'bekle' | 'hata' | ''}
  const i = (u && u.icerik) || {}, o = i.ocr || {};
  if (i.durum === 'hata' || i.ikiz === 'hata') return { yazi: i.durum === 'hata' ? 'metin hatası' : 'önizleme hatası', tur: 'hata' };
  if (i.durum === 'ocr-bekliyor' || o.bekleyen > 0) return { yazi: 'OCR bekliyor', tur: 'bekle' };
  if (i.ikiz === 'sirada' || i.ikiz === 'isleniyor') return { yazi: 'önizleme hazırlanıyor', tur: 'bekle' };
  if (!i.durum) return { yazi: 'sırada', tur: 'bekle' };
  if (o.gerek > 0) return { yazi: 'OCR ' + o.gerek + ' sayfa', tur: 'tamam' };
  return { yazi: i.durum === 'yok' ? 'metin yok' : '', tur: '' };
}

export async function ac(c) {
  const { h, simge, kok } = c;
  let bitti = false, z = 0, veri = null, iptalNo = 0; const F = { klasor: '', gorunum: '', q: '' };
  kok.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, 'koleksiyon okunuyor…')));
  const durum = h('div', { class: 'kt-kol-durum', role: 'status' }), agac = h('div', { class: 'kt-agac-liste kt-kol-agac', role: 'tree', 'aria-label': 'Klasörler' });
  const ara = h('input', { type: 'search', class: 'kt-ara', placeholder: 'Koleksiyonda ara', 'aria-label': 'Koleksiyonda ara', autocomplete: 'off', maxlength: '120' });
  const cipler = h('div', { class: 'kt-cipler', role: 'toolbar', 'aria-label': 'Türe göre süz' }), izgara = h('div', { class: 'kt-izgara kt-kol-izgara', role: 'list' }), sayac = h('span', { class: 'kt-arac-bilgi' });
  const sol = h('div', { class: 'kt-agac-sol kt-kol-sol' }, agac);
  const sag = h('div', { class: 'kt-kol-sag' }, h('div', { class: 'kt-arac kt-arac-ust' }, h('label', { class: 'kt-ara-kutu' }, simge('ara'), ara), sayac), cipler, izgara);
  const kutu = h('div', { class: 'kt-kol' }, durum, h('div', { class: 'kt-kol-govde' }, sol, sag));

  async function isIslem(no, ne, dugme) {
    dugme.disabled = true;
    if (ne === 'iptal') { iptalNo = no; durumCiz(); }
    const j = await c.istek(`/api/ortak/kutuphane/ice-alma/${no}/${ne}`, {});
    if (!j.tamam) { if (ne === 'iptal') iptalNo = 0; c.not(c.kapiNotu(j, ne === 'onayla' ? 'Onay' : 'İptal'), true); }
    else if (c.kirlet) c.kirlet();                       // listeye dönünce kartlar yeniden okunur (iptal: koleksiyon arşive gidebilir, zip yeniden görünür)
    oku();
  }
  const BASLIK = { 'iptal-ediliyor': 'İçe alma iptal ediliyor…', isleniyor: 'İçerik işleniyor', tamam: 'İçe alındı ve dizinde', iptal: 'İçe alma iptal edildi', bos: 'Koleksiyon boş', hata: 'İçe alma hatası' };
  function kaynakCiz() {                                   // kaynak arşiv: aç (döküm ağacı) / özgün dosyayı indir
    const ka = c.kaynakArsiv ? c.kaynakArsiv(veri) : null;
    if (!ka) return null;
    return h('div', { class: 'kt-kol-kaynak' }, simge('arsiv'), h('span', { class: 'kt-kol-kaynak-ad', title: ka.ad }, 'Kaynak: ', h('b', null, ka.ad), ka.boyut ? ' · ' + ka.boyut : '', ka.arsivde ? ' · arşivde' : ''),
      h('span', { class: 'kt-dugmeler' }, h('button', { type: 'button', class: 'kt-btn', title: 'Arşivin dosya dökümünü aç', on: { click: () => c.uyeAc(ka.id) } }, 'Arşivi aç'),
        h('button', { type: 'button', class: 'kt-btn', title: 'Özgün arşiv dosyasını indir' + (ka.boyut ? ' (' + ka.boyut + ')' : ''), on: { click: (e) => c.kaynakIndir(ka, e.currentTarget) } }, simge('indir'), "Özgün arşivi indir")));
  }
  function durumCiz() {
    const d = veri.durum || {}, is = (veri.isler || [])[0] || null, o = c.isOzeti(is), n = (v) => (Number.isFinite(v) ? v : 0);
    const hl = c.kolHali ? c.kolHali(is, d, !!is && iptalNo === is.is) : { hal: d.bitti === true ? 'tamam' : 'isleniyor', acik: !!(o && o.acik), yuzde: o && o.acik ? o.yuzde : n(d.yuzde), yazi: o ? o.durum : '' };
    const ediliyor = hl.hal === 'iptal-ediliyor', suruyor = hl.acik || hl.hal === 'isleniyor';
    const satir = [`${n(d.uye)} dosya`, `dizinde ${n(d.dizinde)}`, n(d.pasaj) ? `${n(d.pasaj)} pasaj` : '', n(d.ocr_bekleyen) ? `OCR bekleyen ${n(d.ocr_bekleyen)}` : '', n(d.ocr_sayfa) ? `OCR ${n(d.ocr_sayfa)} sayfa` : '',
      n(d.metinsiz) ? `metinsiz ${n(d.metinsiz)}` : '', n(d.hatali) ? `hatalı ${n(d.hatali)}` : ''].filter(Boolean).join(' · ');
    const dugme = (ad, ne, birincil, kapali) => h('button', { type: 'button', class: 'kt-btn' + (birincil ? ' kt-birincil' : ''), disabled: kapali || null, on: { click: (e) => isIslem(is.is, ne, e.currentTarget) } }, ad);
    durum.dataset.durum = suruyor ? 'suruyor' : (hl.hal === 'tamam' ? 'tamam' : hl.hal || 'tamam');
    const aciklama = hl.hal === 'iptal' ? (n(d.uye) ? 'İçe alma yarıda kesildi; o ana dek işlenen dosyalar koleksiyonda duruyor.' : 'İçe alma iptal edildiği için bu koleksiyona dosya alınmadı. Kaynak arşiv duruyor; yeniden içe alabilirsiniz.')
      : hl.hal === 'bos' ? 'Bu koleksiyonda dosya yok ve süren bir içe alma da yok. "Dosya ekle" ile doldurabilirsiniz.' : '';
    durum.replaceChildren(...[h('div', { class: 'kt-kol-durum-ust' }, h('b', null, hl.acik && !ediliyor ? 'İçe alma: ' + hl.yazi : BASLIK[hl.hal] || 'Koleksiyon'), h('span', null, satir),
      h('span', { class: 'kt-dugmeler' }, hl.acik && !ediliyor && o.onay ? dugme('Onayla', 'onayla', true) : null, hl.acik ? dugme(ediliyor ? 'İptal ediliyor…' : 'İçe almayı iptal et', 'iptal', false, ediliyor) : null,
        c.yukle ? h('button', { type: 'button', class: 'kt-btn', title: 'Bu koleksiyona dosya ekle (aynı içerik ikinci kez eklenmez)', on: { click: () => c.yukle({ id: veri.id, baslik: veri.baslik }) } }, simge('yukle'), 'Dosya ekle') : null)),
      kaynakCiz(),
      suruyor ? h('progress', { max: '100', value: ediliyor ? null : String(hl.yuzde), 'aria-label': ediliyor ? 'İçe alma iptal ediliyor' : 'İlerleme' }) : null,
      aciklama ? h('small', null, aciklama) : null,
      o && (o.acik || o.hata) ? h('small', null, [o.sayim, o.hata].filter(Boolean).join(' · ')) : (is && o ? h('small', null, 'son içe alma (' + o.durum + '): ' + o.sayim) : null),
      o && o.onay && !ediliyor && c.tahminYazi(is.tahmin) ? h('small', { class: 'kt-kol-tahmin' }, c.tahminYazi(is.tahmin) + ' · tahmin kalan aylık sınırı aşıyor: onayınız gerekir') : null].filter(Boolean));
  }
  function agacCiz() {
    const l = klasorler(veri.uyeler), sec = (yol) => { F.klasor = yol; agacCiz(); izgaraCiz(); };
    const satir = (k) => h('button', { type: 'button', class: 'kt-agac-satir kt-agac-klasor', role: 'treeitem', 'aria-selected': String(F.klasor === k.yol), style: `--kt-girinti:${k.derinlik}`, title: k.yol || 'Tüm dosyalar', on: { click: () => sec(k.yol) } },
      h('span', { class: 'kt-agac-ok' }), simge('klasor'), h('span', { class: 'kt-agac-ad' }, k.ad), h('small', null, String(k.sayi)));
    agac.replaceChildren(satir({ yol: '', ad: 'Tüm dosyalar', derinlik: 0, sayi: veri.uyeler.length }), ...l.map((k) => satir({ ...k, derinlik: k.derinlik + 1 })));
    sol.hidden = l.length === 0;
  }
  function izgaraCiz() {
    const klasorde = suz(veri.uyeler, { klasor: F.klasor }), sayilar = turSayilari(klasorde), l = suz(veri.uyeler, F);
    const cip = (deger, ad, sayi) => h('button', { type: 'button', class: 'kt-cip', 'aria-pressed': String(F.gorunum === deger), 'data-tur': deger ? (c.GORUNUM[deger] || c.GORUNUM.kart).renk : null,
      on: { click: () => { F.gorunum = F.gorunum === deger ? '' : deger; izgaraCiz(); } } }, deger ? simge((c.GORUNUM[deger] || c.GORUNUM.kart).simge) : null, ad, sayi != null ? h('small', null, String(sayi)) : null);
    const turler = Object.keys(c.GORUNUM).filter((g) => sayilar[g]);
    cipler.hidden = turler.length < 2 && !F.gorunum;
    cipler.replaceChildren(cip('', 'Tümü', null), ...turler.map((g) => cip(g, c.GORUNUM[g].ad, sayilar[g])));
    sayac.textContent = l.length === veri.uyeler.length ? l.length + ' dosya' : l.length + ' / ' + veri.uyeler.length + ' dosya';
    if (!l.length) { izgara.replaceChildren(h('div', { class: 'kt-bos' }, h('p', { class: 'kt-bos-baslik' }, veri.uyeler.length ? 'Bu süzgece uyan dosya yok' : 'Koleksiyonda henüz dosya yok'),
      h('p', null, veri.uyeler.length ? 'Aramayı, klasörü ya da türü değiştirin.' : 'İçe alma sürüyorsa dosyalar işlendikçe burada görünür.'))); return; }
    izgara.replaceChildren(...l.slice(0, 600).map((u) => {
      const g = c.GORUNUM[u.gorunum] ? u.gorunum : 'kart', kayit = c.GORUNUM[g], r = uyeRozeti(u), ad = String(u.yol || u.baslik).split('/').pop();
      const oniz = h('span', { class: 'kt-oniz', 'data-gor': g }, simge(kayit.simge, 'kt-oniz-simge'));
      if (g === 'pdf' || g === 'gorsel' || g === 'tablo') { const im = document.createElement('img'); im.alt = ''; im.loading = 'lazy'; im.decoding = 'async'; im.addEventListener('error', () => im.remove()); im.src = `/api/ortak/kutuphane/${u.id}/onizleme?surum=1`; oniz.append(im); }
      oniz.append(h('span', { class: 'kt-tur' }, simge(kayit.simge), (c.BICIM_ADI && c.BICIM_ADI[u.bicim]) || String(u.bicim || kayit.ad).toUpperCase()));
      if (r.yazi) oniz.append(h('span', { class: 'kt-arsiv-rozet kt-kol-rozet', 'data-durum': r.tur }, r.yazi));
      const klasor = String(u.yol || '').split('/').slice(0, -1).join('/');
      return h('button', { type: 'button', class: 'kt-kart', role: 'listitem', 'data-tur': kayit.renk, 'data-id': u.id, title: u.yol || u.baslik, on: { click: () => c.uyeAc(u.id) } }, oniz,
        h('span', { class: 'kt-kart-govde' }, h('span', { class: 'kt-kart-baslik' }, ad || u.baslik), h('span', { class: 'kt-kart-alt' }, [klasor && klasor !== F.klasor ? klasor : '', u.sayfa ? u.sayfa + ' sayfa' : ''].filter(Boolean).join(' · ') || ' ')));
    }));
  }
  async function oku() {
    clearTimeout(z);
    const j = await c.istek(`/api/ortak/kutuphane/${c.id}/koleksiyon`);
    if (bitti || !c.gecerli()) return;
    if (!j.tamam) { if (!veri) c.ileti(j.http === 404 ? 'Koleksiyon açılamadı' : 'Koleksiyon okunamadı', j.neden || ''); return; }
    const ilk = !veri, once = veri ? veri.uyeler.length + ':' + JSON.stringify(veri.uyeler.map((u) => [u.id, u.icerik && u.icerik.durum, u.icerik && u.icerik.ikiz])) : '';
    veri = { ...j, uyeler: Array.isArray(j.uyeler) ? j.uyeler : [], isler: Array.isArray(j.isler) ? j.isler : [] };
    if (ilk) kok.replaceChildren(kutu);
    durumCiz();
    if (ilk || once !== veri.uyeler.length + ':' + JSON.stringify(veri.uyeler.map((u) => [u.id, u.icerik && u.icerik.durum, u.icerik && u.icerik.ikiz]))) { agacCiz(); izgaraCiz(); }
    const o = c.isOzeti(veri.isler[0]);
    if (!(o && o.acik)) iptalNo = 0;
    const hl = c.kolHali ? c.kolHali(veri.isler[0] || null, veri.durum || {}, false) : null;      // boş / iptal edilmiş koleksiyon yoklanmaz (eskiden sonsuza dek "işleniyor" + 8 sn'de bir istek)
    if ((o && o.acik) || (hl ? hl.hal === 'isleniyor' : !(veri.durum && veri.durum.bitti))) z = setTimeout(oku, (o && o.acik) ? (iptalNo ? 1500 : 3000) : 8000);
  }
  let araZ = 0;
  ara.addEventListener('input', () => { clearTimeout(araZ); araZ = setTimeout(() => { F.q = ara.value; izgaraCiz(); }, 160); });
  await oku();
  return () => { bitti = true; clearTimeout(z); clearTimeout(araZ); };
}
