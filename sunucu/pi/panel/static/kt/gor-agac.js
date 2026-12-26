// gor-agac.js — Kütüphane "agac" görünümü (tembel modül): arşiv (zip / tar) ve site (zip) dosya ağacı.
// Döküm servisten gelir (arşiv diske AÇILMAZ; panel yolları temizler). Klasörler açılıp kapanır, boyutlar görünür. Bir dosyaya tıklanınca
// giriş, üst düzey belgelerle AYNI görüntüleyicilerle sağda açılır (kutuphane.js girisPlani):
//   yerel    giriş baytlarından, biletle (yol bilete bağlı): PDF (tarayıcının görüntüleyicisi), görsel / SVG, video / ses (Range), metin / kod,
//            3B model, e-posta (.eml). HTML / JS / SVG girişleri ÇALIŞTIRILMAZ: kaynak metin ya da <img> olarak gösterilir.
//   üye      arşiv içe alındıysa (koleksiyon) girişin ÜYE belgesinden: Excel ızgarası, Word / PowerPoint → PDF ikizi, çizim ikizi; iç içe
//            arşiv kendi ağacıyla açılır (geri düğmesi bu arşive döner). "Belgeyi aç" üyeyi tam görüntüleyicide (sürümler, OCR, dönüştür) açar.
//   eylem    henüz açılamayan giriş çıkmaz değildir: "İçe al ve aç" (sahibinin kapısı; maliyet tahmini gösterilir), içe alma sürerken ilerleme,
//            onay bekliyorsa onay / iptal; her durumda tek giriş indirilebilir.
// "İçe al" (arşivin tamamını koleksiyona aç) ne zaman sunulur: servis destekliyorsa, süren iş yoksa ve arşiv henüz içe alınmamışsa; ya da son içe alma
// iptal edildi / hata verdi ve koleksiyonu BOŞ kaldıysa (yeniden denenebilir; üyesi olan koleksiyon yinelenen kopya üretmesin diye yeniden açılmaz).
// 2026-12-10 canlı bulgu: düğme yalnız önizleme ikiziyle açılan girişte görünüyordu; girişleri doğrudan açılan (txt, pdf, eml, görsel) arşiv konsoldan içe alınamıyordu.
export function iceAlSunulur(uyelik, isAcik) {
  const u = uyelik || {}; if (!u.destek || isAcik) return false;
  if (!u.koleksiyon) return true;
  return !!(u.is && (u.is.durum === 'iptal' || u.is.durum === 'hata') && !Object.keys(u.uyeler || {}).length);
}
export function acikKlasorler(kok, toplam) {             // başlangıçta açık klasör yolları: küçük arşivde hepsi, büyükte yalnız ilk düzey
  const s = new Set();
  const yuru = (d, derinlik) => { for (const c of d.cocuklar) if (c.klasor) { if (toplam <= 60 || derinlik === 0) s.add(c.yol); yuru(c, derinlik + 1); } };
  yuru(kok, 0);
  return s;
}

export async function ac(c) {
  const { h, simge, kok } = c;
  let bitti = false, icKapat = null, secNo = 0, secili = '';
  kok.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, 'arşiv dökümü okunuyor…')));
  const j = await c.istek(`/api/ortak/kutuphane/${c.id}/liste`, c.surum.surum ? { surum: c.surum.surum } : {});
  if (!c.gecerli()) return null;
  if (!j.tamam) { c.ileti(j.http === 403 ? 'Arşiv içeriği yalnız sahibinin doğrulanmış oturumunda açılır' : 'Arşiv dökümü alınamadı', j.http === 404 ? 'Arşiv görüntüleyici için Ubden Ortak 0.4.10 gerekir; dosyayı indirebilirsiniz.' : c.kapiNotu(j, 'Arşiv')); return null; }
  const agac = c.agacKur(j.girisler), acik = acikKlasorler(agac, j.girisler.length);
  const liste = h('div', { class: 'kt-agac-liste', role: 'tree', 'aria-label': 'Arşiv içeriği' });
  const govde = h('div', { class: 'kt-agac-govde' }), yol = h('span', { class: 'kt-agac-yol' }), indirD = h('button', { type: 'button', class: 'kt-btn', hidden: true }, simge('indir'), 'Bu dosyayı indir');
  const geriD = h('button', { type: 'button', class: 'kt-geri kt-agac-geri', 'aria-label': 'Dosya listesine dön', on: { click: () => kutu.classList.remove('kt-agac-acik') } }, simge('geri'));
  const uyeD = h('button', { type: 'button', class: 'kt-btn', hidden: true }, simge('belge'), 'Belgeyi aç');
  const kolSatir = h('small', { class: 'kt-agac-kol', role: 'status' }, '\u00a0');      // yeri baştan ayrılır: durum yazısı gelince ağaç aşağı KAYMAZ (yanlış dosyaya tıklanmasın)
  const iceAlD = h('button', { type: 'button', class: 'kt-btn', hidden: true, title: 'Arşivin tamamını koleksiyona aç: her dosya kendi belgesi olur (metin, OCR, hafıza kaydı)' }, 'İçe al');
  const pano = h('div', { class: 'kt-agac-pano' }, h('div', { class: 'kt-agac-bas' }, geriD, yol, uyeD, iceAlD, indirD), govde);
  const ozet = [j.giris_sayisi != null ? j.giris_sayisi + ' dosya' : '', j.toplam_boyut ? c.boyutYazi(j.toplam_boyut) + ' (açılmış)' : '', (j.bicim || '').toUpperCase()].filter(Boolean).join(' · ');
  const kutu = h('div', { class: 'kt-agac' }, h('div', { class: 'kt-agac-sol' }, h('div', { class: 'kt-agac-ozet' }, h('b', null, ozet || 'Arşiv'), j.not ? h('small', null, j.not) : null, kolSatir), liste), pano);
  kok.replaceChildren(kutu);
  const bos = (baslik, metin) => govde.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-ileti-baslik' }, baslik), metin ? h('p', null, metin) : null));
  bos(j.girisler.length ? 'Bir dosya seçin' : 'Arşivin dökümü yok', j.girisler.length ? (j.tek_giris_acilir ? 'Soldan seçilen dosya burada, kendi görüntüleyicisiyle açılır (PDF, tablo, belge, e-posta, görsel, video…); betik içeren dosyalar çalıştırılmaz, kaynak olarak gösterilir.' : 'Bu arşiv türünde dosyalar tek tek açılamıyor; arşivi indirip açın.') : (j.not || ''));

  function satir(d, derinlik) {
    if (d.klasor) {
      const ac_ = acik.has(d.yol);
      const b = h('button', { type: 'button', class: 'kt-agac-satir kt-agac-klasor', role: 'treeitem', 'aria-expanded': String(ac_), style: `--kt-girinti:${derinlik}`, title: d.yol,
        on: { click: () => { if (acik.has(d.yol)) acik.delete(d.yol); else acik.add(d.yol); ciz(); } } }, simge('ok', 'kt-agac-ok'), simge('klasor'), h('span', { class: 'kt-agac-ad' }, d.ad), h('small', null, `${d.sayi} · ${c.boyutYazi(d.boyut)}`));
      return ac_ ? [b, ...d.cocuklar.flatMap((x) => satir(x, derinlik + 1))] : [b];
    }
    const g = c.girisSimgesi ? c.girisSimgesi(d.ad) : c.uzantiGorunum(d.ad);
    return [h('button', { type: 'button', class: 'kt-agac-satir', role: 'treeitem', 'aria-selected': String(d.yol === secili), 'data-tur': c.GORUNUM[g].renk, style: `--kt-girinti:${derinlik}`, title: d.yol,
      on: { click: () => sec(d) } }, h('span', { class: 'kt-agac-ok' }), simge(c.GORUNUM[g].simge), h('span', { class: 'kt-agac-ad' }, d.ad), d.sifreli ? h('small', null, 'şifreli') : h('small', null, c.boyutYazi(d.boyut)))];
  }
  function ciz() { const kaydir = liste.scrollTop; liste.replaceChildren(...agac.cocuklar.flatMap((x) => satir(x, 0))); liste.scrollTop = kaydir; }
  ciz();

  function icBirak() { const k = icKapat; icKapat = null; if (typeof k === 'function') { try { k(); } catch { /* */ } } }
  async function girisIndir(d) {
    const b = await c.bilet('dosya', null, { yol: d.yol, indir: true });
    if (!b.tamam) { c.not(c.kapiNotu(b, 'İndirme'), true); return; }
    const a = h('a', { href: b.url, download: d.ad, rel: 'noopener', hidden: true }); document.body.append(a); a.click(); a.remove();
  }
  // ---- üyelik: arşiv içe alındıysa girişlerin ÜYE belgeleri (Excel ızgarası, Word → PDF ikizi, iç içe arşiv, çizim ikizi oradan açılır)
  let uyelik = { destek: true, is: null, koleksiyon: null, uyeler: {} }, uyelikZ = 0, seciliD = null, seciliTur = '', eylemHata = '', ilerlemeAni = Date.now(), ilerlemeImza = '', takildiGosterildi = false;
  // Ortak 0.5.1: döküm giriş başına görüntüleyici, üye (içe alınmışsa ya da aynı içerik zaten bir belgedeyse) ve önizleme ikizi durumunu verir
  let girisBilgi = new Map((Array.isArray(j.girisler) ? j.girisler : []).map((g) => [g.yol, g]));
  async function dokumTazele() {                          // içe alma bitince üyeler dökümde görünür
    const y = await c.istek(`/api/ortak/kutuphane/${c.id}/liste`, c.surum.surum ? { surum: c.surum.surum } : {});
    if (!bitti && y.tamam && Array.isArray(y.girisler)) girisBilgi = new Map(y.girisler.map((g) => [g.yol, g]));
  }
  const uyeBul = (d) => { const u = uyelik.uyeler[d.yol], g = girisBilgi.get(d.yol) || {}; return u || (g.uye ? { id: g.uye, gorunum: g.gorunum || null, alt: g.alt || '', baslik: '' } : null); };
  const TAKILMA_MS = 60000;
  const isAcik = () => !!(uyelik.is && ['tahmin', 'onay-bekliyor', 'sirada', 'isleniyor'].includes(uyelik.is.durum));
  async function uyelikOku() {
    const u = await c.istek(`/api/ortak/kutuphane/${c.id}/uyelik`, {});
    if (bitti) return;
    if (u.tamam) uyelik = { destek: u.destek !== false, is: u.is || null, koleksiyon: u.koleksiyon || null, uyeler: u.uyeler && typeof u.uyeler === 'object' ? u.uyeler : {} };
    else if (u.http === 404) uyelik.destek = false;
    kolCiz();
  }
  function kolCiz() {
    const k = uyelik.koleksiyon, o = c.isOzeti ? c.isOzeti(uyelik.is) : null;
    kolSatir.replaceChildren(...(k ? [h('span', null, o && o.acik ? 'İçe alınıyor: ' : 'İçe alındı: '), h('button', { type: 'button', class: 'kt-bag', title: 'Koleksiyonu aç', on: { click: () => c.uyeAc(k.id) } }, k.baslik || 'koleksiyon'),
      o && o.acik ? h('progress', { max: '100', value: String(o.yuzde) }) : null].filter(Boolean) : ['\u00a0']));
    const imza = JSON.stringify([uyelik.is && uyelik.is.durum, uyelik.is && uyelik.is.sayim]);
    if (imza !== ilerlemeImza) { ilerlemeImza = imza; ilerlemeAni = Date.now(); takildiGosterildi = false; }
  }
  function uyelikYokla() {
    clearTimeout(uyelikZ);
    if (bitti || !isAcik()) return;
    uyelikZ = setTimeout(async () => {
      const once = JSON.stringify([uyelik.is && uyelik.is.durum, uyelik.is && uyelik.is.sayim, seciliD && uyeBul(seciliD)]);
      await uyelikOku(); if (bitti) return;
      if (!isAcik()) { await dokumTazele(); if (bitti) return; }                 // iş bitti: "yinelenen" girişlerin var olan belgeleri de dökümden gelir
      const takildi = isAcik() && Date.now() - ilerlemeAni > TAKILMA_MS && !takildiGosterildi;
      if (takildi) takildiGosterildi = true;
      if (seciliD && seciliTur === 'eylem' && (takildi || once !== JSON.stringify([uyelik.is && uyelik.is.durum, uyelik.is && uyelik.is.sayim, uyeBul(seciliD)]))) sec(seciliD);   // yalnız bekleyen durum yeniden çizilir (oynayan video kesilmez)
      uyelikYokla();
    }, 3000);
  }
  async function eylemYap(ne) {                            // İçe al ve aç / onayla / iptal: hepsi sahibinin kapısından
    eylemHata = '';
    const j = ne === 'ice-al' ? await c.istek(`/api/ortak/kutuphane/${c.id}/ice-al`, {}) : await c.istek(`/api/ortak/kutuphane/ice-alma/${uyelik.is.is}/${ne}`, {});
    if (bitti) return;
    if (!j.tamam) eylemHata = c.kapiNotu(j, ne === 'iptal' ? 'İptal' : 'İçe alma');
    else { if (j.is) uyelik.is = j.is; if (c.kirlet) c.kirlet(); ilerlemeAni = Date.now(); takildiGosterildi = false; }
    await uyelikOku(); if (bitti) return;
    if (!isAcik()) { await dokumTazele(); if (bitti) return; }
    if (seciliD) sec(seciliD);
    uyelikYokla();
  }
  const uyelikSozu = uyelikOku().then(uyelikYokla);

  async function sec(d) {
    const no = ++secNo; icBirak(); secili = d.yol; seciliD = d; seciliTur = ''; ciz();
    yol.textContent = d.yol; kutu.classList.add('kt-agac-acik');
    indirD.hidden = !j.tek_giris_acilir; indirD.onclick = () => girisIndir(d); uyeD.hidden = true; iceAlD.hidden = true;
    if (!j.tek_giris_acilir && !Object.keys(uyelik.uyeler).length) return bos('Bu arşiv türünde dosyalar tek tek açılamıyor', 'Arşivin tamamını sağdaki "İndir" bölümünden indirebilirsiniz.');
    if (d.sifreli) return bos('Dosya parola korumalı', 'Şifreli girişler konsolda açılamaz; arşivi indirip parolasıyla açın.');
    if (!c.yolGecerli(d.yol)) return bos('Dosya yolu geçersiz', '');
    govde.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, 'dosya açılıyor…')));
    await uyelikSozu;
    if (no !== secNo || bitti) return;
    const uye = uyeBul(d), u = d.ad.includes('.') ? d.ad.slice(d.ad.lastIndexOf('.') + 1).toLowerCase() : '', gb = girisBilgi.get(d.yol) || {};
    let plan = c.girisPlani(d.ad, uye, uyelik.is);
    // Önizleme ikizi (0.5.1): üyesi olmayan, tarayıcının doğrudan açamadığı giriş (çizim, ofis belgesi, tablo) arşiv İÇE ALINMADAN servisin ürettiği ikizle açılır
    const ikizli = !uye && gb.onizleme && j.giris_ikiz === true && (plan.tur === 'eylem' || plan.pdfImza === true) && !(gb.onizleme.durum === 'hazir' && !gb.onizleme.ikiz && plan.tur !== 'eylem');
    if (plan.tur === 'eylem' && isAcik() && Date.now() - ilerlemeAni > TAKILMA_MS) plan.durum = 'takildi';
    if (plan.tur === 'yerel' && !j.tek_giris_acilir) plan = uye ? { tur: 'uye', gorunum: uye.gorunum || 'kart', uye: uye.id, sinif: '' } : { tur: 'eylem', durum: 'ice-al', sinif: '', uye: '', neden: 'Bu arşiv türünde (tar / 7z) dosyalar tek tek okunamıyor.' };
    if (plan.tur === 'eylem' && !uyelik.destek) plan.durum = 'desteksiz';
    if (plan.uye) { uyeD.hidden = false; uyeD.title = 'Koleksiyon üyesi olarak aç: ' + ((uye && uye.baslik) || d.ad) + ' (sürümler, hafıza özeti, OCR, dönüştürme)'; uyeD.onclick = () => c.uyeAc(plan.uye); }
    const gecerli = () => no === secNo && !bitti && c.gecerli();
    const ic = h('div', { class: 'kt-gor-kok kt-ic', 'data-gor': plan.gorunum || 'kart' });
    govde.replaceChildren(ic);
    const girisUrl = async () => { const b = await c.bilet('dosya', null, { yol: d.yol }); if (!b.tamam) throw new Error(c.kapiNotu(b, 'İçerik')); return b.url; };
    const baglam = (g, ek) => ({ ...c, kok: ic, ic: true, gor: { id: g, ad: (c.GORUNUM[g] || c.GORUNUM.kart).ad, bicim: u }, onizleme: '', gecerli: () => gecerli() && ic.isConnected, kardesler: () => [], indir: () => girisIndir(d),
      kaynak: { ad: d.ad, bicim: u, mime: '', boyut: d.boyut, sure: 0, dil: c.dilBul(d.ad), yol: d.yol, url: girisUrl },
      ileti: (baslik, metin) => ic.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-ileti-baslik' }, baslik), metin ? h('p', null, metin) : null)), ...(ek || {}) });
    const eylem = async (p) => {
      seciliTur = 'eylem';
      const m = await c.modul('gor-kart'); if (!gecerli()) return null;
      return m.ac(baglam('kart', { eylem: { durum: p.durum, neden: p.neden || '', tur: p.ikizTur || '', iceAl: !p.iceAlYok && iceAlSunulur(uyelik, isAcik()), is: c.isOzeti(uyelik.is), tahmin: c.tahminYazi(uyelik.is && uyelik.is.tahmin), hata: eylemHata, yap: eylemYap } }));
    };
    const iceAlSun = () => { if (iceAlSunulur(uyelik, isAcik())) { iceAlD.hidden = false; iceAlD.onclick = () => { iceAlD.disabled = true; eylemYap('ice-al').finally(() => { iceAlD.disabled = false; }); }; } };
    const ikizUrl = async () => { const b = await c.bilet('dosya', null, { yol: d.yol, ikiz: true }); if (!b.tamam) throw new Error(c.kapiNotu(b, 'Önizleme')); return b.url; };
    const ikizGoster = async (tur) => {                     // hazır ikizi biçimine uyan görüntüleyiciyle aç (glb → 3B, svg / webp → görsel, pdf → PDF)
      seciliTur = 'yerel';
      iceAlSun();
      if (tur === 'pdf') { if (!c.pdfVar) { bos('Bu tarayıcıda PDF görüntüleyici yok', 'Dosyayı "Bu dosyayı indir" ile indirip açabilirsiniz.'); return null; } return c.pdfAc(ic, { url: ikizUrl, baslik: d.ad }, gecerli); }
      const g = tur === 'glb' ? 'model3d' : 'gorsel', m = await c.modul(c.GORUNUM[g].modul);
      if (!gecerli()) return null;
      ic.dataset.gor = g;
      const b = baglam(g, { zemin: tur === 'svg' ? 'beyaz' : '' });
      return m.ac({ ...b, gor: { ...b.gor, bicim: tur, vektor: tur === 'svg' }, kaynak: { ...b.kaynak, ad: d.ad.replace(/\.[^.]+$/, '') + '.' + tur, bicim: tur, url: ikizUrl } });
    };
    const ikizAc = async () => {                            // ikizi iste / bekle (en çok ~60 sn), sonra göster; üretilemiyorsa nedeni + içe al / indir
      let o = gb.onizleme, tur = o.tur || { model3d: 'glb', gorsel: 'svg', pdf: 'pdf' }[gb.gorunum] || '';
      for (let i = 0; o.durum !== 'hazir'; i++) {
        if (o.durum === 'yok' && o.istenebilir !== true && i === 0) return eylem({ durum: 'neden', neden: o.neden || '', iceAlYok: true });   // servis üretemiyor (DWG, çalıştırılabilir…): içe almak da açmaz
        if (i === 0) await eylem({ durum: 'ikiz-bekle', ikizTur: tur });
        if (i >= 4) return eylem({ durum: 'neden', neden: 'Önizleme ikizi bir dakikada hazır olmadı (dönüştürme işçisi meşgul ya da bağlı değil); biraz sonra yeniden deneyin.' });
        const r = await c.istek(`/api/ortak/kutuphane/${c.id}/giris-ikiz`, { yol: d.yol });
        if (!gecerli()) return null;
        if (!r.tamam) return eylem({ durum: 'neden', neden: c.kapiNotu(r, 'Önizleme') });
        if (r.uye) { girisBilgi.set(d.yol, { ...gb, uye: r.uye, gorunum: r.gorunum || gb.gorunum }); return c.uyeGom(ic, r.uye, gecerli); }
        o = r.onizleme || { durum: 'yok' }; tur = o.tur || tur;
        if (o.durum === 'yok' && i > 0) return eylem({ durum: 'neden', neden: o.neden || 'Servis bu giriş için önizleme üretemedi.' });
        girisBilgi.set(d.yol, { ...gb, onizleme: o });
      }
      if (!o.ikiz) {                                        // servis girişin KENDİSİNİ açılabilir sayıyor: giriş biletinden, görünümüne uyan görüntüleyiciyle
        seciliTur = 'yerel';
        if (gb.gorunum === 'pdf') return c.pdfVar ? c.pdfAc(ic, { url: girisUrl, baslik: d.ad }, gecerli) : (bos('Bu tarayıcıda PDF görüntüleyici yok', 'Dosyayı indirip açabilirsiniz.'), null);
        const g = c.GORUNUM[gb.gorunum] && gb.gorunum !== 'tablo' && gb.gorunum !== 'agac' ? gb.gorunum : 'kart', m = await c.modul(c.GORUNUM[g].modul);
        return gecerli() ? m.ac(baglam(g, g === 'kart' ? { eylem: { durum: 'ice-al', neden: plan.neden || '', iceAl: true, is: null, tahmin: '', hata: '', yap: eylemYap } } : null)) : null;
      }
      return ikizGoster(tur);
    };
    let k = null;
    try {
      if (plan.tur === 'uye' && (plan.gorunum === 'agac' || (uye && uye.alt === 'koleksiyon'))) { c.uyeAc(plan.uye); return; }     // iç içe arşiv: kendi ağacıyla açılır (geri düğmesi bu arşive döner)
      if (plan.tur === 'uye') { seciliTur = 'uye'; k = await c.uyeGom(ic, plan.uye, gecerli); }
      else if (ikizli && !isAcik()) k = await ikizAc();
      else if (plan.tur === 'eylem') k = await eylem(plan);
      else if (plan.gorunum === 'pdf') {
        seciliTur = 'yerel'; iceAlSun();
        if (!c.pdfVar && plan.uye) k = await c.uyeGom(ic, plan.uye, gecerli);
        else if (!c.pdfVar) bos('Bu tarayıcıda PDF görüntüleyici yok', 'PDF dosyasını "Bu dosyayı indir" ile indirip telefonun PDF okuyucusunda açabilirsiniz.');
        else {
          k = await c.pdfAc(ic, { url: girisUrl, imza: plan.pdfImza === true, baslik: d.ad }, gecerli);
          if (k === false && gecerli()) k = await eylem({ ...c.girisPlani('x.cdr', null, uyelik.is), neden: 'Bu Illustrator dosyası PDF uyumlu kaydedilmemiş (ilk baytları %PDF değil); sunucuda PDF ikizine dönüştürülerek açılır.' });
        }
      } else {
        seciliTur = 'yerel'; iceAlSun();
        const m = await c.modul((c.GORUNUM[plan.gorunum] || c.GORUNUM.kart).modul);
        if (!gecerli()) return;
        k = await m.ac(baglam(plan.gorunum));
      }
    } catch (e) { if (gecerli()) bos('Dosya görüntülenemedi', String((e && e.message) || e).slice(0, 300)); }
    if (no === secNo && !bitti) icKapat = k || null; else if (typeof k === 'function') { try { k(); } catch { /* */ } }
  }
  return () => { bitti = true; secNo++; clearTimeout(uyelikZ); icBirak(); };
}
