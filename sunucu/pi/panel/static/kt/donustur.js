// donustur.js — Kütüphane yan panelindeki "Dönüştür" bölümü (tembel modül; Ubden Ortak 0.5.0 dönüştürme işçisi).
// Hedef biçimler ve hazır ayarlar SERVİSTEN gelir (GET /api/ortak/kutuphane/<id>/donusum); seçilince dönüşüm sahibinin kapısından sıraya
// alınır (POST …/donustur). Servisin planladığı rota (docx → pdf → jpg) yanıtla gelir ve gösterilir; iş bitince çıktı YENİ bir belge
// olarak açılır. Kuyruk durumu (sırada / işleniyor, işçi bağlı mı) ve bu belgenin son dönüşümleri görünür; açık iş iptal edilebilir.
// Kuru plan (Ortak 0.5.1 §9.5; 2026-12-10): hedefe tıklanınca ÖNCE iş açmayan plan istenir (`kuru: true`) ve rota + tahmini süre gösterilir;
// iş "Dönüştür" ile açılır, "Vazgeç" ile hiçbir şey olmaz. Servis planı tanımayıp işi açtıysa (eski sürüm) yanıt olağan iş olarak işlenir.
export const HAZIR_AD = { 'eposta-kucuk': 'E-posta için küçült', baski: 'Baskı kalitesi', web: 'Web için' };
export const ISLEM_AD = { gri: 'Gri tonlama', sikistir: 'Sıkıştır' };
export function hedefAdi(b, adlar) { const a = (adlar && adlar[b]) || String(b || '').toUpperCase(); return a; }
export function rotaYazi(is) { return is && Array.isArray(is.yol) && is.yol.length ? is.yol.map((x) => String(x).toUpperCase()).join(' → ') : ''; }
export function planYazi(p) {                             // kuru plan → "PNG → JPG (Pillow) · tahmini 2 sn (geçmiş 12 iş) · …"
  if (!p || typeof p !== 'object') return '';
  const sn = typeof p.tahmini_sn === 'number' && p.tahmini_sn >= 0 ? (p.tahmini_sn < 10 ? Math.round(p.tahmini_sn * 10) / 10 : Math.round(p.tahmini_sn)) : null;
  return [String(p.aciklama || '').slice(0, 200) || rotaYazi(p), sn == null ? '' : 'tahmini ' + String(sn).replace('.', ',') + ' sn' + (p.tahmin_kaynagi ? ' (' + String(p.tahmin_kaynagi).slice(0, 40) + ')' : ''),
    p.cok_cikti ? 'birden çok dosya üretir' : '', p.isci === false ? 'dönüştürme işçisi şu an bağlı değil: iş sırada bekler' : '', String(p.not || '').slice(0, 240)].filter(Boolean).join(' · ');
}
export function isSatiri(is) {                           // dönüşüm işi → {durum, yazi, acik, urun}
  const d = String((is && is.durum) || ''), ad = { sirada: 'sırada', isleniyor: 'dönüştürülüyor', tamam: 'hazır', hata: 'hata', iptal: 'iptal edildi' }[d] || d;
  const urun = is && Array.isArray(is.urunler) && is.urunler[0] && /^a_[0-9a-f]{16}$/.test(is.urunler[0].id || '') ? is.urunler[0].id : '';
  return { durum: d, acik: d === 'sirada' || d === 'isleniyor', urun, yazi: [rotaYazi(is), ad, d === 'hata' ? String(is.hata || '').slice(0, 160) : '', d === 'tamam' && is.urunler.length > 1 ? is.urunler.length + ' dosya' : ''].filter(Boolean).join(' · ') };
}

export function ac(c) {
  const { h, kok } = c;
  let bitti = false, z = 0, veri = null, gidiyor = '', plan = null;   // plan: {govde, ad, yazi} (onay bekleyen kuru plan)
  const not = h('p', { class: 'kt-not', role: 'status', hidden: true });
  const bildir = (metin, hata) => { not.textContent = metin || ''; not.dataset.tur = hata ? 'hata' : 'bilgi'; not.hidden = !metin; };
  async function planla(govde, ad) {                      // hedefe tıklandı: önce iş AÇMAYAN plan (rota + tahmini süre)
    if (gidiyor) return;
    gidiyor = ad; plan = null; bildir(''); ciz();
    const j = await c.istek(`/api/ortak/kutuphane/${c.id}/donustur`, { ...govde, kuru: true });
    gidiyor = ''; if (bitti || !c.gecerli()) return;
    if (!j.tamam) { bildir(c.kapiNotu(j, 'Dönüştürme planı'), true); return ciz(); }
    if (j.kuru === true && j.plan) { plan = { govde, ad, yazi: planYazi(j.plan) || ad }; return ciz(); }
    return bittiIsle(j, ad);                               // servis planı tanımadı ve işi açtı: olağan iş yanıtı
  }
  async function gonder(govde, ad) {
    if (gidiyor) return;
    gidiyor = ad; plan = null; bildir(''); ciz();
    const j = await c.istek(`/api/ortak/kutuphane/${c.id}/donustur`, govde);
    gidiyor = ''; if (bitti || !c.gecerli()) return;
    if (!j.tamam) { bildir(c.kapiNotu(j, 'Dönüştürme'), true); return ciz(); }
    return bittiIsle(j, ad);
  }
  async function bittiIsle(j, ad) {
    if (c.kirlet) c.kirlet();
    const s = isSatiri(j.is);
    bildir(s.durum === 'tamam' ? 'Dönüştürüldü: ' + (rotaYazi(j.is) || ad) + '. Yeni belge aşağıdan açılır.' : 'Sıraya alındı: ' + (rotaYazi(j.is) || ad) + (j.is && j.is.not ? ' · ' + j.is.not : ''));
    await oku();
  }
  async function iptal(no, dugme) {
    dugme.disabled = true;
    const j = await c.istek(`/api/ortak/kutuphane/donusum/${no}/iptal`, {});
    if (!j.tamam) bildir(c.kapiNotu(j, 'İptal'), true);
    oku();
  }
  function ciz() {
    if (!veri) return;
    const cip = (ad, govde, ipucu) => h('button', { type: 'button', class: 'kt-hap', disabled: !!gidiyor, title: ipucu || null, on: { click: () => planla(govde, ad) } }, gidiyor === ad ? ad + '…' : ad);
    const grup = (baslik, l) => (l.length ? h('div', { class: 'kt-don-grup' }, h('small', null, baslik), h('div', { class: 'kt-don-cipler' }, l)) : null);
    const kaynak = hedefAdi(veri.bicim, c.BICIM_ADI);
    const hedefler = grup('Hedef biçim', veri.hedefler.map((b) => cip(hedefAdi(b, c.BICIM_ADI), { hedef: b }, `${kaynak} → ${hedefAdi(b, c.BICIM_ADI)} (rota servisçe planlanır; çıktı yeni belge olur)`)));
    const hazir = grup('Hazır ayar', veri.hazir_ayarlar.map((a) => cip(HAZIR_AD[a] || a, { hazir_ayar: a })));
    const pdf = grup('PDF işlemi', veri.pdf_islemleri.map((a) => cip(ISLEM_AD[a] || a, { islem: a })));
    const kuyruk = h('small', { class: 'kt-aciklama' }, [veri.isci ? 'dönüştürme işçisi bağlı' : 'dönüştürme işçisi şu an bağlı değil: işler sırada bekler', `kuyruk: ${veri.kuyruk.sirada} sırada, ${veri.kuyruk.isleniyor} işleniyor`].join(' · '));
    const isler = veri.isler.length ? h('ul', { class: 'kt-don-isler' }, veri.isler.slice(0, 6).map((i) => { const s = isSatiri(i);
      return h('li', { 'data-durum': s.durum }, h('span', null, s.yazi), s.urun ? h('button', { type: 'button', class: 'kt-hap', on: { click: () => c.ac(s.urun) } }, 'Aç') : null,
        s.acik ? h('button', { type: 'button', class: 'kt-hap', on: { click: (e) => iptal(i.is, e.currentTarget) } }, 'İptal') : null); })) : null;
    const bos = !veri.hedefler.length && !veri.hazir_ayarlar.length && !veri.pdf_islemleri.length;
    kok.replaceChildren(...[bos ? h('small', { class: 'kt-aciklama' }, `Servis ${kaynak || 'bu biçim'} için dönüştürme hedefi sunmuyor (yalnız indirilebilir).`) : h('small', { class: 'kt-aciklama' }, 'Çıktı bu belgeyi değiştirmez; Kütüphane\'ye yeni bir belge olarak eklenir.'),
      hedefler, hazir, pdf,
      plan ? h('div', { class: 'kt-don-plan', role: 'group', 'aria-label': 'Dönüştürme planı' }, h('small', { class: 'kt-aciklama' }, 'Plan (iş açılmadı): ' + plan.yazi),
        h('div', { class: 'kt-don-cipler' }, h('button', { type: 'button', class: 'kt-btn kt-birincil', disabled: !!gidiyor, on: { click: () => gonder(plan.govde, plan.ad) } }, 'Dönüştür: ' + plan.ad),
          h('button', { type: 'button', class: 'kt-btn', disabled: !!gidiyor, on: { click: () => { plan = null; ciz(); } } }, 'Vazgeç'))) : null,
      not, isler, bos ? null : kuyruk].filter(Boolean));
    clearTimeout(z);
    if (veri.isler.some((i) => isSatiri(i).acik) && !bitti) z = setTimeout(oku, 3000);
  }
  async function oku() {
    const j = await c.istek(`/api/ortak/kutuphane/${c.id}/donusum`);
    if (bitti || !c.gecerli()) return;
    if (!j.tamam) { kok.replaceChildren(h('small', { class: 'kt-aciklama' }, j.neden || 'Dönüştürme seçenekleri okunamadı.')); return; }
    veri = { bicim: j.bicim || '', hedefler: j.hedefler || [], hazir_ayarlar: j.hazir_ayarlar || [], pdf_islemleri: j.pdf_islemleri || [], isci: j.isci === true, kuyruk: j.kuyruk || { sirada: 0, isleniyor: 0 }, isler: j.isler || [] };
    ciz();
  }
  oku();
  return () => { bitti = true; clearTimeout(z); };
}
