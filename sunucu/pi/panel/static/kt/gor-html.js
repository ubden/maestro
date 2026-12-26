// gor-html.js — Kütüphane "html" görünümü (tembel modül): HTML sayfa / tasarım ve site (zip), KORUMALI çerçevede.
// sandbox özniteliği sandboxSec ile seçilir: betik yalnız servisin betikli saydığı türde (ham tasarım, site zip); allow-same-origin
// HİÇ verilmez (sayfa konsolun çerezine, deposuna, DOM'una erişemez). Servisin CSP'si (sandbox, ağ kapalı) yanıtla birlikte gelir.
// Site (zip): çerçeve servisin kısa ömürlü, çerezsiz yetenek adresinden açılır (konsolun kaynağında yabancı betik çalışmaz);
// giriş sayfası `liste` dökümünden seçilir. Araçlar: cihaz genişliği (telefon / tablet / masaüstü), yeniden yükle, tam ekran.
export const CIHAZLAR = [{ id: 'tam', ad: 'Masaüstü', en: 0, boy: 0 }, { id: 'tablet', ad: 'Tablet', en: 820, boy: 1180 }, { id: 'telefon', ad: 'Telefon', en: 390, boy: 844 }];
const BELIRTEC = String.raw`a_[0-9a-f]{12,32}\.\d{1,5}\.[0-9a-f]{6,12}\.[A-Za-z0-9_-]{43}`;
// Site kökü: panelin çerezsiz vekili (göreli yol) ya da servisin ayrı kaynaktaki https adresi
const SITE_KOKU = new RegExp(String.raw`^(?:/api/ortak/kutuphane/site/|https://[A-Za-z0-9.-]{3,253}(?::\d{2,5})?(?:/[A-Za-z0-9._~-]{1,80}){0,6}/genel/site/)${BELIRTEC}/$`);
// Site kökü. Panel `url` verir (kendi çerezsiz vekili ya da servisin ayrı kaynağı). `url` yoksa ama servisin ham alanı (`belirtec`) geldiyse
// (panel / sayfa sürümü uyuşmazlığı) kök, doğrulanan belirteçten panelin vekil yoluna KURULUR; kalıba uymayan hiçbir adres çerçeveye verilmez.
export function siteKoku(site) {
  if (!site || typeof site !== 'object') return '';
  if (typeof site.url === 'string') return SITE_KOKU.test(site.url) && !/\/\.{1,2}\//.test(site.url) ? site.url : '';
  return typeof site.belirtec === 'string' && new RegExp('^' + BELIRTEC + '$').test(site.belirtec) ? '/api/ortak/kutuphane/site/' + site.belirtec + '/' : '';
}
export function siteNedeni(site, giris) {                // adres neden kurulamadı (ileti için); kurulabiliyorsa ''
  if (!site || typeof site !== 'object') return 'döküm yanıtında site bilgisi yok';
  if (!siteKoku(site)) return typeof site.url === 'string' ? 'site kökü beklenen kalıpta değil' : 'yanıtta site kökü (url) ve geçerli belirteç yok';
  const kok = String(site.kok || ''), tam = String(giris || site.giris || '');
  if (!tam) return 'giriş sayfası belirtilmemiş';
  if (!tam.startsWith(kok)) return 'giriş sayfası site kökünün dışında';
  return tam.slice(kok.length).split('/').some((b) => !b || b === '.' || b === '..' || /[\\\x00-\x1f]/.test(b)) ? 'giriş sayfasının yolu geçersiz' : '';
}
export function siteAdresi(site, giris) {                // doğrulanmış site kökü + kök altındaki göreli giriş → çerçeve adresi; uymuyorsa ''
  if (siteNedeni(site, giris)) return '';
  const kok = String(site.kok || ''), tam = String(giris || site.giris || '');
  return siteKoku(site) + tam.slice(kok.length).split('/').map(encodeURIComponent).join('/');
}
export function sayfalar(girisler, kok) {                // site içindeki HTML sayfaları (kök altı), giriş seçici için
  kok = String(kok || '');
  return (Array.isArray(girisler) ? girisler : []).map((g) => String((g && g.yol) || '')).filter((y) => y.startsWith(kok) && /\.html?$/i.test(y)).slice(0, 200);
}

export async function ac(c) {
  const { h, simge, kok } = c;
  let bitti = false, site = null, giris = '', cihaz = 'tam';
  const sandbox = c.sandboxSec({ tur: c.kart.tur, alt: c.gor.site ? 'site-zip' : '', betikli: c.gor.betikli === true });
  const cerceve = () => { const f = document.createElement('iframe'); f.className = 'kt-cerceve kt-kagit'; f.title = (c.kart.baslik || 'Sayfa') + ' · ' + (c.gor.ad || 'Sayfa');
    f.referrerPolicy = 'no-referrer'; f.setAttribute('sandbox', sandbox); f.setAttribute('allow', ''); f.setAttribute('loading', 'eager'); return f; };
  const govde = h('div', { class: 'kt-html-cihaz', 'data-cihaz': 'tam' }), alan = h('div', { class: 'kt-html-alan' }, govde);
  const girisSec = h('select', { class: 'kt-secim', 'aria-label': 'Giriş sayfası', hidden: true });
  const cihazlar = h('div', { class: 'kt-sekmeler kt-cihazlar', role: 'radiogroup', 'aria-label': 'Cihaz genişliği' }, CIHAZLAR.map((d) =>
    h('button', { type: 'button', role: 'radio', 'aria-checked': String(d.id === 'tam'), 'aria-selected': String(d.id === 'tam'), 'data-cihaz': d.id, title: d.en ? `${d.en} × ${d.boy}` : 'Alanın tamamı', on: { click: () => cihazSec(d.id) } }, d.ad)));
  const koruma = h('span', { class: 'kt-arac-bilgi', title: 'Sayfa korumalı çerçevede açılır: konsolun oturumuna ve verisine erişemez, ağa çıkamaz.' }, sandbox.includes('allow-scripts') ? 'korumalı · betik açık' : 'korumalı · betik kapalı');
  const yenile = h('button', { type: 'button', class: 'kt-hap', title: 'Yeniden yükle', on: { click: () => yukle() } }, 'Yenile');
  const tam = h('button', { type: 'button', class: 'kt-hap', title: 'Tam ekran', on: { click: () => { if (document.fullscreenElement) document.exitFullscreen(); else if (alan.requestFullscreen) alan.requestFullscreen().catch(() => {}); } } }, 'Tam ekran');
  kok.replaceChildren(h('div', { class: 'kt-arac kt-arac-ust' }, cihazlar, girisSec, yenile, tam, koruma), alan);
  function cihazSec(id) {
    const d = CIHAZLAR.find((x) => x.id === id) || CIHAZLAR[0]; cihaz = d.id; govde.dataset.cihaz = d.id;
    govde.style.width = d.en ? d.en + 'px' : ''; govde.style.height = d.en ? d.boy + 'px' : '';
    for (const b of cihazlar.children) { const s = String(b.dataset.cihaz === d.id); b.setAttribute('aria-checked', s); b.setAttribute('aria-selected', s); }
  }
  const mesaj = (baslik, metin) => govde.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-ileti-baslik' }, baslik), metin ? h('p', null, metin) : null));
  async function yukle() {
    govde.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, 'sayfa açılıyor…')));
    let adres = '';
    if (c.gor.site) {                                      // her yüklemede taze döküm: yetenek adresi kısa ömürlüdür
      const j = await c.istek(`/api/ortak/kutuphane/${c.id}/liste`, c.surum.surum ? { surum: c.surum.surum } : {});
      if (bitti || !c.gecerli()) return;
      if (!j.tamam) return mesaj(j.http === 403 ? 'Site yalnız sahibinin doğrulanmış oturumunda açılır' : 'Site açılamadı', j.http === 404 ? 'Site önizlemesi için Ubden Ortak 0.4.10 gerekir.' : c.kapiNotu(j, 'Site'));
      site = j.site;
      if (!site) return mesaj('Bu arşiv site olarak açılamıyor', 'Giriş sayfası (index.html) bulunamadı. "Dosyalar" sekmesinden içeriğine bakabilirsiniz.');
      const l = sayfalar(j.girisler, site.kok);
      if (!giris || !l.includes(giris)) giris = site.giris;
      girisSec.hidden = l.length < 2;
      girisSec.replaceChildren(...l.map((y) => h('option', { value: y, selected: y === giris }, y.slice(String(site.kok || '').length))));
      adres = siteAdresi(site, giris);
      if (!adres) return mesaj('Site adresi doğrulanamadı', 'Site açılmadı: ' + siteNedeni(site, giris) + '. Sayfa eski sürümde kalmış olabilir: sayfayı yenileyip yeniden deneyin; dosyalara "Dosyalar" sekmesinden bakabilirsiniz.');
      // Çerçeve korumalı olduğu için içindeki hatayı göremeyiz: giriş sayfası önce çerezsiz bir istekle yoklanır (boş çerçeve yerine neden gösterilir).
      // Servis ARŞİVDEKİ belgenin sitesini sunmaz (belirteç verse de 404 döner).
      let durum = 200;
      try { durum = (await fetch(adres, { method: 'GET', credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer' })).status; } catch { durum = 200; }
      if (bitti || !c.gecerli()) return;
      if (durum !== 200) return mesaj(c.kart.durum === 'arsiv' ? 'Bu site arşivde' : 'Site sayfası açılamadı',
        c.kart.durum === 'arsiv' ? 'Arşive alınmış belgenin sitesi servis tarafından sunulmaz. Sağdaki "Arşivden geri al" ile geri alınca site burada açılır; dosyalarına "Dosyalar" sekmesinden bakabilirsiniz.'
          : durum === 404 ? 'Giriş sayfası sunulamadı (bağlantının süresi dolmuş ya da dosya yok). "Yenile" ile yeniden deneyin.' : 'Giriş sayfası sunulamadı (HTTP ' + durum + ').');
    } else {
      try { adres = await c.kaynak.url(); } catch (e) { if (!bitti) mesaj('Sayfa açılamadı', String(e.message || e)); return; }
      if (bitti || !c.gecerli()) return;
    }
    const f = cerceve(); f.src = adres; govde.replaceChildren(f);
  }
  girisSec.addEventListener('change', () => { giris = girisSec.value; yukle(); });
  if (c.dar) cihazlar.hidden = true;
  await yukle();
  return () => { bitti = true; if (document.fullscreenElement === alan) document.exitFullscreen().catch(() => {}); govde.replaceChildren(); };
}
