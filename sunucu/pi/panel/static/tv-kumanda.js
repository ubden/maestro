// tv-kumanda.js — TV ikinci aşama (2026-12-02): kumandayla gösterim panosu (saf işlevler; DOM tv.js'te).
//
// Sahibinin isteği: "El yerine kumanda ile yakınlaştırma yapma ya da kapatma, eğer açık çok pencere varsa birisini tam ekran
// yapma, değiştirme vs." Tuşlar uygulamadan gelir (maestroTvTus: yukari, asagi, sol, sag, sec, geri, ileri_sar, geri_sar,
// oynat); uygulama yalnız sayfanın istediği tuşları yollar (kumandaDurumu bayrakları, tvKumandaBayraklari). Kurallar:
//   panoda      yön tuşları pencereler arasında seçim (belirgin çerçeve; yönde pencere yoksa sol/sağ sahne değiştirir),
//               Seç seçili pencereyi tam ekran yapar, Geri seçili pencereyi kapatır (iki basışla: "bir daha basın"; konsolda
//               da kapanır), ileri/geri sar sahne değiştirir, Oynat/Duraklat seçili video/sesi duraklatır
//   tam ekranda görsel: yukarı yakınlaştırır (yakınken yön tuşları kaydırır), ileri/geri sar yakınlaştırır/uzaklaştırır,
//               Geri önce yakınlığı sıfırlar sonra panoya döner; tablo/not: yön tuşları sayfa çevirir; video/ses: Oynat/Duraklat,
//               sol/sağ (ve sar tuşları) 10 sn geri/ileri; Seç panoya döner; sol/sağ (görselde yakın değilken) diğer pencereye geçer
//   gösterim yokken bu katman kapalıdır: Seç dinlemeyi başlatır/bırakır, Menü Tanı'yı açar (bugünkü gibi; uygulamada).
// Kumandadan onay verilmez: onay kartları bu katmanın dışında.

// TV-KUMANDA-SAF-BAS
export const TV_YAKIN_ADIM = [1, 1.5, 2.25, 3.4, 5];
export const TV_KAYMA_ADIM = 0.25;                    // yakınken bir basışta görünen alanın dörtte biri

// kutular: [{x, y, w, h}] (sahnedeki pencerelerin ekrandaki kutuları); i: seçili; yon: yukari|asagi|sol|sag → yeni dizin ya da -1.
export function tvYonSec(kutular, i, yon) {
  const k = Array.isArray(kutular) ? kutular : [];
  const a = k[i];
  if (!a) return k.length ? 0 : -1;
  const ax = a.x + a.w / 2, ay = a.y + a.h / 2;
  let en = -1, enSkor = Infinity;
  k.forEach((b, j) => {
    if (j === i || !b) return;
    const dx = b.x + b.w / 2 - ax, dy = b.y + b.h / 2 - ay;
    const ileri = yon === 'sag' ? dx : yon === 'sol' ? -dx : yon === 'asagi' ? dy : yon === 'yukari' ? -dy : 0;
    const yan = yon === 'sag' || yon === 'sol' ? Math.abs(dy) : Math.abs(dx);
    if (ileri <= 4) return;                           // bu yönde değil
    const skor = ileri + yan * 2;                     // yandaki sapma iki kat cezalı (ızgarada sezgisel komşu)
    if (skor < enSkor) { enSkor = skor; en = j; }
  });
  return en;
}

// Yakınlık durumu {z, x, y}: z ölçek (TV_YAKIN_ADIM), x/y görünen alanın merkezi [-1, 1] (0 orta). ad: yakin|uzak|sol|sag|yukari|asagi|sifir.
export function tvYakinlik(d, ad) {
  let { z = 1, x = 0, y = 0 } = d || {};
  const i = Math.max(0, TV_YAKIN_ADIM.indexOf(z));
  if (ad === 'yakin') z = TV_YAKIN_ADIM[Math.min(TV_YAKIN_ADIM.length - 1, i + 1)];
  else if (ad === 'uzak') z = TV_YAKIN_ADIM[Math.max(0, i - 1)];
  else if (ad === 'sifir') z = 1;
  else if (z > 1) {
    if (ad === 'sag') x += TV_KAYMA_ADIM; else if (ad === 'sol') x -= TV_KAYMA_ADIM;
    else if (ad === 'asagi') y += TV_KAYMA_ADIM; else if (ad === 'yukari') y -= TV_KAYMA_ADIM;
  }
  if (z === 1) { x = 0; y = 0; }
  const sinir = (v) => Math.max(-1, Math.min(1, Math.round(v * 100) / 100));
  return { z, x: sinir(x), y: sinir(y) };
}

// CSS dönüşümü: içerik ölçeklenir ve görünen merkez (x, y) kaydırılır; kenar dışına taşmaz.
export function tvYakinlikCss(d) {
  const { z = 1, x = 0, y = 0 } = d || {};
  if (z <= 1) return '';
  const pay = (50 * (z - 1)) / z;                     // öğenin kendi boyutunun yüzdesi
  return `scale(${z}) translate(${(-x * pay).toFixed(2)}%, ${(-y * pay).toFixed(2)}%)`;
}

// Uygulamaya bildirilecek bayraklar: hangi tuşlar sayfaya gider.
export function tvKumandaBayraklari(s) {
  const o = s || {};
  const aktif = !!(o.pano || o.grafana || o.nobet);
  return { aktif, geri: aktif, sec: !!(o.pano || o.grafana || o.nobet), oynat: !!(o.medya && !o.konusuyor) };
}

// Alt ipucu şeridinin metni (sakin, kısa): bağlama göre.
export function tvIpucuMetni(s) {
  const o = s || {};
  if (o.grafana) return '◀ ▶ panolar · Geri: kapat';
  if (o.nobet) return 'Geri: nöbet ekranını küçült · nöbet kipini kapatmak için sesle söyleyin';
  if (o.kapatOnay) return 'Kapatmak için Geri’ye bir daha basın · başka tuş: vazgeç';
  if (o.kapandi) return 'Kapattım; konsolda da kapandı.';
  if (!o.tam) {
    const p = ['◀ ▲ ▼ ▶ seç', 'Seç: tam ekran', 'Geri: kapat'];
    if (o.sahne > 1) p.splice(1, 0, '⏪ ⏩ sahne');
    return p.join(' · ');
  }
  if (o.tur === 'gorsel') return o.z > 1 ? '◀ ▲ ▼ ▶ kaydır · ⏪ uzaklaştır · ⏩ yakınlaştır · Geri: sıfırla' : '▲ / ⏩ yakınlaştır · ◀ ▶ pencereler · Seç/Geri: panoya dön';
  if (o.tur === 'video' || o.tur === 'ses') return '⏯ oynat/duraklat · ◀ ▶ 10 sn · Seç/Geri: panoya dön';
  if (o.sayfali) return '▲ ▼ ◀ ▶ sayfa çevir · Seç/Geri: panoya dön';
  return '◀ ▶ pencereler · Seç/Geri: panoya dön';
}
// TV-KUMANDA-SAF-SON
