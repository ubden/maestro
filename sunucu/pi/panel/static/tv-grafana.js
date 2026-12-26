// tv-grafana.js — TV ikinci aşama (2026-12-02): Grafana panoları televizyonda.
//
// Panel "tv_pano" olayıyla panoyu açar/kapatır/döndürür ({islem: ac|kapat, uid, ad, adres, liste, dondur_sn}). Pano Grafana'nın
// kendi sayfasıdır; panel onu /masa/tv/grafana/ altında ters vekille sunar (hizmet hesabının belirteci televizyona gitmez).
// Fire TV uygulamasında (köprü panoAc/panoKapat, 0.3.0+) pano AYRI bir yerli görünümde (ikinci WebView, köprüsüz) tam ekran
// açılır; masaüstünde (geliştirme, sahte panel) aynı adres tam ekran <iframe>'de. Kumanda (tv.js kumanda katmanı): sol/sağ
// panolar arası, Geri kapatır. Sayfa panoyu kumandayla kapatınca ya da dönerken değiştirince panele "tv_pano_durum" yollar.

// TV-GRAFANA-SAF-BAS (saf işlevler; tv_sayfa.test.mjs ayrıca yükler)
const TV_GRAFANA_ADRES_RE = /^masa\/tv\/grafana\/d\/[A-Za-z0-9_-]{1,40}(\?[A-Za-z0-9._~=&-]{0,240})?$/;
export function tvGrafanaAdresGecerli(a) { return typeof a === 'string' && TV_GRAFANA_ADRES_RE.test(a); }
export function tvGrafanaSiradaki(liste, uid, yon) {      // sol/sağ: listede bir önceki/sonraki pano (döngüsel)
  const l = (Array.isArray(liste) ? liste : []).filter((x) => x && typeof x.uid === 'string');
  if (!l.length) return null;
  const i = l.findIndex((x) => x.uid === uid);
  const j = i < 0 ? 0 : (i + (yon < 0 ? -1 : 1) + l.length) % l.length;
  return l[j];
}
export function tvGrafanaAdres(adres, uid) {             // aynı sorgu düzeniyle başka panonun adresi
  if (!tvGrafanaAdresGecerli(adres) || !/^[A-Za-z0-9_-]{1,40}$/.test(String(uid || ''))) return null;
  return adres.replace(/^(masa\/tv\/grafana\/d\/)[A-Za-z0-9_-]{1,40}/, '$1' + uid);
}
// TV-GRAFANA-SAF-SON

// api: { kopru(ad, ...a), gonder(o), $(id), ipucu(metin) }
export function grafanaKur(api) {
  const G = { acik: false, uid: '', ad: '', adres: '', liste: [], dondurT: 0, dondurSn: 0, olcek: 50 };
  const yerli = () => { try { return !!(window.MaestroTv && typeof window.MaestroTv.panoAc === 'function'); } catch { return false; } };
  function cerceve() {                                    // masaüstü yedeği: tam ekran iframe
    let c = api.$('grafanaCerceve');
    if (!c) {
      c = document.createElement('iframe'); c.id = 'grafanaCerceve'; c.title = 'Grafana';
      c.setAttribute('referrerpolicy', 'no-referrer');
      api.$('grafana').append(c);
    }
    return c;
  }
  function goster(adres) {
    if (yerli()) { api.kopru('panoAc', adres, G.ad + (G.liste.length > 1 ? '  ·  ◀ ▶ panolar  ·  Geri: kapat' : '  ·  Geri: kapat'), G.olcek); }
    else { cerceve().src = adres; }
    api.$('grafana').classList.add('var');
    document.body.classList.add('grafana-acik');
    api.$('grafanaAd').textContent = G.ad;
    api.$('grafanaIpucu').textContent = G.liste.length > 1 ? '◀ ▶ panolar · Geri: kapat' : 'Geri: kapat';
    api.$('grafana').classList.remove('soldu'); clearTimeout(G.solT);
    G.solT = setTimeout(() => api.$('grafana').classList.add('soldu'), 6000);
  }
  function ac(o, bildir) {
    if (!tvGrafanaAdresGecerli(o.adres)) return;
    G.acik = true; G.uid = String(o.uid || ''); G.ad = String(o.ad || G.uid); G.adres = o.adres;
    if (o.olcek > 0) G.olcek = Math.max(25, Math.min(100, Math.round(o.olcek)));
    if (Array.isArray(o.liste)) G.liste = o.liste.slice(0, 30);
    goster(o.adres);
    clearInterval(G.dondurT); G.dondurT = 0;
    if (o.dondur_sn > 0 && G.liste.length > 1) { G.dondurSn = o.dondur_sn; G.dondurT = setInterval(() => gec(1, false), o.dondur_sn * 1000); }
    if (bildir) api.gonder({ t: 'tv_pano_durum', acik: true, uid: G.uid });
  }
  function kapat(bildir) {
    if (!G.acik) return;
    G.acik = false; clearInterval(G.dondurT); G.dondurT = 0;
    if (yerli()) api.kopru('panoKapat'); else { const c = api.$('grafanaCerceve'); if (c) c.remove(); }
    api.$('grafana').classList.remove('var'); document.body.classList.remove('grafana-acik');
    if (bildir) api.gonder({ t: 'tv_pano_durum', acik: false });
  }
  function gec(yon, elle) {
    const s = tvGrafanaSiradaki(G.liste, G.uid, yon);
    if (!s || s.uid === G.uid) return;
    const adres = tvGrafanaAdresGecerli(s.adres) ? s.adres : tvGrafanaAdres(G.adres, s.uid);   // panelin panoya özel adresi
    if (!adres) return;
    if (elle && G.dondurT) { clearInterval(G.dondurT); G.dondurT = setInterval(() => gec(1, false), G.dondurSn * 1000); }
    ac({ uid: s.uid, ad: s.ad, adres, dondur_sn: 0 }, true);
    if (G.dondurSn && !G.dondurT) G.dondurT = setInterval(() => gec(1, false), G.dondurSn * 1000);
  }
  return {
    olay(o) {
      if (o.islem === 'ac') { G.dondurSn = o.dondur_sn || 0; ac(o, false); }
      else if (o.islem === 'kapat') kapat(false);
    },
    tus(ad) {                                             // kumanda: true → tuş tüketildi
      if (!G.acik) return false;
      if (ad === 'sol') { gec(-1, true); return true; }
      if (ad === 'sag') { gec(1, true); return true; }
      if (ad === 'geri') { kapat(true); return true; }
      if (ad === 'sec' || ad === 'yukari' || ad === 'asagi') { api.$('grafana').classList.remove('soldu'); clearTimeout(G.solT);
        G.solT = setTimeout(() => api.$('grafana').classList.add('soldu'), 4000); return true; }
      return false;
    },
    acik: () => G.acik,
    yerliCoktu() { if (G.acik) { kapat(true); api.ipucu('Grafana görünümü kapandı (bellek); yeniden açmayı deneyin.'); } },
  };
}
