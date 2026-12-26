// tv.js — TV kipi (Aşama 11, 2026-12-01): Fire TV uygulamasında gösterilen 10 ayak sayfası.
//
// Masa tünelinden açılır (uygulamanın yerel vekili → merkez /pwa/ajan/masa/* → panel). Konsolun ve masa penceresinin
// dosyalarına dokunmaz; yalnız app.js'i (reaktör çekirdeği, WebGL) modül olarak yükler ve window.maestroCekirdek ile sürer.
// WebGL yoksa (ya da çekirdek açılamazsa) çekirdeğin 2B (canvas) yedeği çizilir.
//
// Panelle sözleşme: WebSocket "ws?tv=1&sayfa=1" (sayfanın beyanı: bu bağlantı yalnız gösterir ve ekrandaki sayfadır; panel
// ayrıca ajanın tv_ekran yeteneğine bakar). Sayfa yalnız "masa_tts" (ses çalma aralığı) gönderir: masa_merhaba, kullanici,
// onay_yanit, kes, gorunur YOK (panel zaten yok sayar). Gelen: kullanici, delta, dusunuyor, bitti, ses (+ikili), onay,
// onay_sonuc, masa_posta, masa_ekran, masa_durum, masa_soylendi, oto, hata, ara_soz, kendiliginden, sifirlandi; 2026-12-02:
// masa_ses_ucu ("ses burada" göstergesi), masa_ses_kes (başka cihazda "dur" denildi), masa_gosterim / masa_gosterim_kapat
// (gösterim panosu).
// Ses: panel turun sesini yalnız ses ucu televizyonken yollar ("televizyona geç"; MAESTRO_TV_SES=hep eski "ek olarak"
// kipi); sayfa Web Audio ile çalar, çalma başı/sonu uygulamaya (ses odağı: diğer uygulamanın sesi kısılır) ve panele
// (mikrofon kapısı: öbür cihazların mikrofonu bu sesi Maestro'nun kendi sesi sayar) bildirilir.
// Uygulama köprüsü (window.MaestroTv, yalnız Fire TV uygulamasında): sesBasladi(), sesBitti(), durum(), sayfaDurumu(json);
// 2026-12-02 gece (etkin uç, uygulama 0.2.0): dinlemeDurumu() ve uygulamanın çağırdığı window.maestroTvDinleme({durum, metin,
// neden, neden_metni, ad, ben, acik}): televizyonun mikrofonu YERLİ kodla dinlenir (WebView getUserMedia bu televizyonda çalışmıyor); sayfa yalnız gösterir:
// "dinliyorum" rozeti, çekirdeğin dinleme durumu ve tanınan sözün canlı altyazısı ("SİZ …"). Panelin masa_etkin_uc'si dinlemenin
// nerede olduğunu söyler ("dinleme: Ana PC").
// Masaüstü tarayıcıda da açılır (geliştirme: 960x540 pencere); köprü yoksa yalnız yok sayılır.
// TV ikinci aşama (2026-12-02): Grafana panoları (tv-grafana.js; panelin "tv_pano" olayı, uygulamada ayrı yerli görünüm).
import { grafanaKur } from './tv-grafana.js';
// TV ikinci aşama: kumandayla gösterim panosu (tv-kumanda.js saf kurallar; DOM aşağıda "kumanda" bölümünde)
import { tvYonSec, tvYakinlik, tvYakinlikCss, tvKumandaBayraklari, tvIpucuMetni } from './tv-kumanda.js';
// TV ikinci aşama: Nöbetçi görünümü ve kamera göstergesi (tv-nobet.js; panelin "tv_nobet" olayı + uygulamanın maestroTvKamera'sı)
import { nobetKur, TV_GENEL, tvGenelAl } from './tv-nobet.js';

// TV-SAF-BAS (saf işlevler; tv_sayfa.test.mjs bu bölümü ayrıca yükler: tarayıcıya ve sayfa durumuna dokunmaz)
const TV_SOYLENEN_EN_COK = 320;                     // altyazıda tutulan son yanıt parçası (harf)
const TV_EKRAN_EN_COK = 4000;
// Tur bitince (ses bitince ya da yazılı turda yanıt bitince) altyazı TV_ALTYAZI_TAM_MS tam görünür, sonra solar (okunur ama
// geri planda), TV_ALTYAZI_TEMIZ_MS'de silinir (2026-12-02 sınaması K2: yazılı turda 12 sn'de tamamen görünmez oluyordu;
// belge "soluk, 45 sn sonra silinir" diyordu).
const TV_ALTYAZI_TAM_MS = 20000;
const TV_ALTYAZI_TEMIZ_MS = 45000;                   // turun bitişinden sayılır
const TV_BAYAT_MS = 180000;                          // bu kadar olay gelmezse "düşünüyor" ve altyazı bayat sayılır
const TV_KAPANIS = {
  4011: 'Bağlantı süresi doldu ya da izin kapandı; yeniden bağlanılıyor.',
  1001: 'Bağlantı yenileniyor.',
  1006: 'Merkeze ulaşılamadı; yeniden deneniyor.',
};
const TV_BILET_HATA = {
  masa_izin_yok: 'Maestro bu televizyona kapalı. Konsolda bu ajanın “Maestro’ya konuşma” (masa) iznini açın.',
  masa_yok: 'Merkezde masa tüneli kapalı.',
  masa_kapali: 'Bu cihazda masa kipi kapalı.',
  cevrimdisi: 'Uygulama merkeze bağlı değil.',
  kayitsiz: 'Televizyon eşleştirilmemiş.',
  iptal: 'Bu televizyonun kimliği merkezde iptal edilmiş; yeniden eşleştirin.',
  zaman_asimi: 'Merkez yanıt vermedi.',
  cok_fazla_istek: 'Çok sık bilet istendi; biraz bekleniyor.',
};

function tvWsAdresi(taban) {                        // taban: sayfanın taban adresi (önekli kök); ws?tv=1 (yalnız gösterir beyanı)
  const u = new URL('ws?tv=1&sayfa=1', taban);       // sayfa=1 (2026-12-02): ekrandaki sayfa (yerli arka plan ses istemcisi değil)
  u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:';
  return u.href;
}
// Yanıt sonu öneri satırları (etkileşimli sohbet 4. aşama; konsolda çip): altyazıda ham ```oneri çiti görünmez, kapanmamışsa sona dek
// atılır (md.js oneriSil'in eşi; md.js burada içe alınmaz: TV sayfasının durağan içe aktarımı yalnız /masa/ altındandır).
function tvOneriSil(m) {
  const s = String(m || '').split('\n'), l = [];
  for (let i = 0; i < s.length; i++) {
    const c = /^\s*(`{3,})\s*([^\s`]*)/.exec(s[i]);
    if (!c || !/^[oö]ner[iıî]$/.test(c[2].toLocaleLowerCase('tr'))) { l.push(s[i]); continue; }
    const kapa = new RegExp('^\\s*`{' + c[1].length + ',}\\s*$');
    while (i + 1 < s.length && !kapa.test(s[i + 1])) i++;
    i++;
  }
  return l.join('\n');
}
function tvEkranMetni(s) {                         // [[EKRAN]] etiketleri gösterilmez (konsol.js ekranMetni ile aynı kural)
  return String(s || '').replace(/\[\[\s*\/?\s*EKRAN\s*\]\]/gi, '\n').replace(/\[\[[^\]\n]{0,8}$/, '').replace(/\n{3,}/g, '\n\n').trim();
}
// Altyazı: yanıtın son enCok harfi. 2026-12-02 sınaması (K1): kesim cümle ortasından başlıyor, sayıyı bölüyordu ("sekiz
// virgül dokuz gigabayt" → "…dokuz gigabayt dolu"). Başlangıç sırasıyla: kesimden sonraki ilk cümle başı, yoksa yan cümle
// sınırı (virgül, noktalı virgül, iki nokta, tire; rakamlar arasındaki virgül değil), yoksa sözcük sınırı; sözcük sınırı bir
// sayı öbeğinin ortasına düşerse öbeğin başına geri gidilir (birkaç harf fazla olabilir: kutu en yeni satırları gösterir).
const TV_SAYI_SOZ = /^(?:\d[\d.,:%]*|%\d+|sıfır|bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz|kırk|elli|altmış|yetmiş|seksen|doksan|yüz|bin|milyon|milyar|virgül|nokta|buçuk|yüzde)$/i;
function tvSonParca(metin, enCok = TV_SOYLENEN_EN_COK) {
  const s = String(metin || '').replace(/\s+/g, ' ').trim();
  if (s.length <= enCok) return s;
  const bas = s.length - enCok, k = s.slice(bas);
  const ara = (re, sinir) => { re.lastIndex = 0; let m; while ((m = re.exec(k))) { if (m.index > sinir) break; return m.index + m[0].length; } return -1; };
  let i = ara(/[.!?…]["'”’)]*\s+(?=\S)/g, enCok * 0.6);
  if (i < 0) i = ara(/(?:[;:]|,(?!\d)|\s[–—-])\s+(?=\S)/g, enCok * 0.5);
  if (i >= 0) return '…' + k.slice(i);
  let j = s.lastIndexOf(' ', bas);                 // sözcük sınırı (kesimden önceki boşluk: sözcük bütün kalır)
  const sozcuk = (p) => { const e = s.indexOf(' ', p + 1); return s.slice(p + 1, e < 0 ? s.length : e).replace(/[.,;:!?…]+$/, ''); };
  while (j > 0 && TV_SAYI_SOZ.test(sozcuk(j))) {    // sayı öbeğinin ortası: öbeğin başına geri git
    const o = s.lastIndexOf(' ', j - 1);
    if (o < 0 || !TV_SAYI_SOZ.test(sozcuk(o))) break;
    j = o;
  }
  return '…' + s.slice(j + 1);
}
// Altyazının kutuya sığdırılması (2026-12-02 ikinci sınama, K1/Y8: "GB, yani yaklaşık yüzde 20,3…", "yüzden oraya…"). Kök
// neden: kutu (#soylenen) en yeni satırları alta yaslar ve taşan ÜST satırları görsel olarak keser; metin 320 harften kısa
// olduğu için tvSonParca hiç kesmiyordu ve kesim satır sınırına (cümle ortası, sayıyla birimi arası) düşüyordu; taşma da
// (yukarı doğru, scrollHeight'e girmez) algılanmıyordu. Artık metnin başlangıcı, kutuya SIĞAN en çok metni gösteren adaydır:
// önce cümle başı, yoksa yan cümle başı, yoksa sözcük başı; sözcük başı sayı ile birimini (8,9 GB · yüzde 16 · 58,2 derece ·
// saat 03.41 · üç kırk bir) ayırmaz. Ölçüm sayfada (sigar), seçim burada (saf).
const TV_BIRIM = /^(?:%|°c?|gb|mb|tb|kb|gib|mib|ms|sn|dk|tl|₺|€|\$|w|v|mbps|gbps|rpm|gigabayt\S*|megabayt\S*|terabayt\S*|kilobayt\S*|bayt\S*|derece\S*|saniye\S*|dakika\S*|saat\S*|lira\S*|dolar\S*|avro\S*|euro\S*|gün\S*|hafta\S*|ay|ayı|aylık|yıl\S*|kat\S*|adet\S*|kişi\S*|satır\S*|sütun\S*|parça\S*|kez|sürüm\S*|watt\S*|volt\S*)$/i;
function tvSayiMi(k) { return TV_SAYI_SOZ.test(String(k).replace(/[.,;:!?…'’"]+$/, '').replace(/^[“"(]+/, '')); }
function tvBirimMi(k) { return TV_BIRIM.test(String(k).replace(/['’]\S*$/, '').replace(/[.,;:!?…"”)]+$/, '')); }
function tvAltyaziBaslangiclari(s) {               // {cumle, yan, sozcuk}: artan konumlar (0 hariç)
  const cumle = [], yan = [], sozcuk = [];
  for (const m of s.matchAll(/[.!?…]["'”’)]*\s+(?=\S)/g)) cumle.push(m.index + m[0].length);
  for (const m of s.matchAll(/(?:[;:]|,(?!\d)|\s[–—-])\s+(?=\S)/g)) yan.push(m.index + m[0].length);
  const k = []; for (const m of s.matchAll(/\S+/g)) k.push([m.index, m[0]]);
  for (let i = 1; i < k.length; i++) {
    const once = k[i - 1][1].replace(/[“"(]+/g, ''), simdi = k[i][1];
    const onceSayi = tvSayiMi(once) || /\d[.,;:!?…'’"]*$/.test(once);
    if (/[.!?…]["'”’)]*$/.test(once)) { sozcuk.push(k[i][0]); continue; }   // cümle sonu: sayı da olsa sınırdır
    if (onceSayi && (tvSayiMi(simdi) || tvBirimMi(simdi))) continue;        // 8,9 | GB · elli sekiz | virgül · üç | kırk
    if (/^(?:yüzde|saat|%)$/i.test(once.replace(/[,;:]$/, '')) && tvSayiMi(simdi)) continue;   // yüzde | 16 · saat | 03.41
    if (/^(?:virgül|buçuk|nokta)$/i.test(simdi)) continue;
    sozcuk.push(k[i][0]);
  }
  return { cumle, yan, sozcuk };
}
function tvSigdir(s, sigar) {                      // sigar(metin) → kutuya sığıyor mu. En çok metni gösteren en iyi sınırlı başlangıç
  if (!s || sigar(s)) return s;
  const a = tvAltyaziBaslangiclari(s);
  for (const l of [a.cumle, a.yan, a.sozcuk]) {
    if (!l.length || !sigar('…' + s.slice(l[l.length - 1]))) continue;   // bu düzeyin en kısası da sığmıyor
    let alt = 0, ust = l.length - 1;               // sığma tekdüze: sonraki başlangıç daha kısa metin verir
    while (alt < ust) { const o = (alt + ust) >> 1; if (sigar('…' + s.slice(l[o]))) ust = o; else alt = o + 1; }
    return '…' + s.slice(l[alt]);
  }
  return '…' + s.slice(a.sozcuk.length ? a.sozcuk[a.sozcuk.length - 1] : Math.max(0, s.length - 40));
}
function tvKart(o) {                               // onay / masa_posta olayından salt okunur kart (metin; HTML yok)
  if (!o || typeof o.id !== 'string' || !o.id) return null;
  if (o.t === 'masa_posta') {
    if (o.durum && o.durum !== 'bekliyor') return null;
    const kime = [].concat(o.kime || [], o.bilgi || []).filter((x) => typeof x === 'string').slice(0, 4);
    return { id: o.id, tur: 'posta', ust: 'Posta onayı bekliyor', baslik: String(o.konu || '(konusuz)').slice(0, 160),
      aciklama: kime.length ? 'Alıcı: ' + kime.join(', ') + (o.kime && o.kime.length > 4 ? ' …' : '') : '',
      komut: o.govde ? String(o.govde).slice(0, 220) : '', kalan: null };
  }
  if (o.t !== 'onay' || o.oto) return null;
  const her = o.masa && o.masa.tur === 'her_zaman';
  return { id: o.id, tur: o.posta ? 'posta' : 'kart', ust: her ? 'Konsoldan onaylanır' : 'Onay bekliyor',
    baslik: String(o.arac || 'İş').slice(0, 80), aciklama: String(o.aciklama || '').slice(0, 200),
    komut: String(o.komut || '').slice(0, 300), kalan: Number.isFinite(+o.kalan) ? Math.max(0, Math.round(+o.kalan)) : null };
}
function tvSonucMetni(o) {                         // onay_sonuc: kart kapanırken kısa not
  const k = String((o && o.karar) || '');
  if (k === 'izin' || k === 'onay' || k === 'kabul') return { metin: 'Onaylandı', ret: false };
  if (k === 'ret' || k === 'red') return { metin: 'Reddedildi', ret: true };
  if (k === 'zaman_asimi') return { metin: 'Süresi doldu', ret: true };
  return { metin: 'Kapandı', ret: false };
}
function tvSure(sn) {
  sn = Math.max(0, Math.round(+sn || 0));
  return Math.floor(sn / 60) + ':' + String(sn % 60).padStart(2, '0');
}
function tvKapanisMetni(kod, biletHata) {
  if (biletHata && TV_BILET_HATA[biletHata]) return TV_BILET_HATA[biletHata];
  return TV_KAPANIS[kod] || 'Bağlantı koptu; yeniden bağlanılıyor.';
}
function tvBekleme(deneme) {                       // 1 sn'den 30 sn'ye üstel, ±%20
  const s = Math.min(30000, 1000 * 2 ** Math.min(deneme, 5));
  return Math.round(s * (0.8 + Math.random() * 0.4));
}
// Gösterim panosu (2026-12-02): panelin masa_gosterim öğeleri (tv_kipi.gosterim_ogesi). Dosya yalnız panelin verdiği belirteçli
// göreli adresten (başka hiçbir adres yüklenmez); metin yalnız textContent ile çizilir.
const TV_MEDYA_RE = /^masa\/tv\/medya\/[A-Za-z0-9_-]{16,64}$/;
// Panoda en çok bu kadar öğe (panelin tv_kipi.GOSTERIM_EN_COK'u: konsolun açık pencere sınırı; 2026-12-02 gece). Panel kümenin
// tamamını ve yerleşimini yollar (masa_gosterim tam:true); sahnede en çok 4 öğe, fazlası sahnelere bölünüp sırayla döner.
const TV_PANO_EN_COK = 12;
const TV_DUZEN_SAYI = { tek: 1, yan_yana: 2, ana_iki: 3, uc_sutun: 3, izgara_2x2: 4 };
const TV_DUZEN_AD = { tek: 'tam sahne', yan_yana: 'yan yana', ana_iki: 'bir büyük, iki küçük', uc_sutun: 'üç sütun', izgara_2x2: '2×2' };
// Tablo sınırları panelin tv_kipi.TABLO_*'suyla aynı; aşan içerik sayılır ("tamamı konsolda" notu yalnız gerçekten kırpılınca).
const TV_TABLO_SINIR = { sutun: 8, satir: 30, baslik: 80, hucre: 240 };
const TV_METIN_EN_COK = 6000;
const TV_IZGARA_EN_COK = 2;                        // bir sahnede yan yana en çok bu kadar durağan öğe (10 ayakta okunaklı kalsın)
const TV_TUR_AD = { gorsel: 'Görsel', video: 'Video', ses: 'Ses', tablo: 'Tablo', grafik: 'Grafik', formul: 'Formül', metin: 'Not', yok: 'Gösterilemiyor' };
// Sahne geçişi ve oynatılmış medyadan sonra panonun gizlenmesi (ms). Durağan gösterim sayfada kendiliğinden kapanmaz (2026-12-02
// gece): televizyon konsolun açık pencerelerini yansıtır; kapanışı panel yollar (konsolda kapatma, "kapat", MAESTRO_TV_GOSTERIM_DK).
const TV_PANO_SURE = { medya_sonrasi: 60 * 1000, gecis: 20 * 1000 };
const tvMetinAl = (x, n) => String(x ?? '').slice(0, n);
const tvKisalt = (x, n) => { const s = String(x ?? ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; };   // kısalırsa "…" görünür
function tvMedyaMi(o) { return !!o && (o.tur === 'video' || o.tur === 'ses'); }
function tvOgeSuz(o) {                             // gelen öğe → çizilebilir öğe ya da null; bilinmeyen tür ve geçersiz adres "yok" olur
  if (!o || typeof o !== 'object' || typeof o.id !== 'string' || !o.id) return null;
  const b = { id: o.id.slice(0, 24), tur: String(o.tur || ''), baslik: tvKisalt(o.baslik, 120), not: tvKisalt(o.not, 200) };
  const yok = (neden, asil) => ({ ...b, tur: 'yok', asil: asil || b.tur, neden });
  if (b.tur === 'gorsel' || b.tur === 'video' || b.tur === 'ses') {
    return TV_MEDYA_RE.test(String(o.kaynak || '')) ? { ...b, kaynak: o.kaynak, mime: tvMetinAl(o.mime, 40) } : yok('Dosya adresi geçersiz.');
  }
  if (b.tur === 'tablo') {                         // kırpılan her başlık/hücre sayılır (kirpik; panelin saydıklarına eklenir)
    const L = TV_TABLO_SINIR, hamSut = Array.isArray(o.sutunlar) ? o.sutunlar : [], hamSat = Array.isArray(o.satirlar) ? o.satirlar : [];
    let kirpik = Number.isFinite(+o.kirpik) && +o.kirpik > 0 ? Math.floor(+o.kirpik) : 0;
    const al = (x, n) => { const s = String(x ?? ''); if (s.length > n) kirpik++; return s.slice(0, n); };
    const sut = hamSut.slice(0, L.sutun).map((x) => al(x, L.baslik));
    const sat = hamSat.slice(0, L.satir).map((r) => (Array.isArray(r) ? r : []).slice(0, L.sutun).map((h) => al(h, L.hucre)));
    const sayi = (v, alt) => (Number.isFinite(+v) ? Math.max(+v, alt) : alt);
    return { ...b, sutunlar: sut, satirlar: sat, toplam: sayi(o.toplam, hamSat.length), sutun_toplam: sayi(o.sutun_toplam, hamSut.length), kirpik };
  }
  if (b.tur === 'grafik') {
    const seriler = (Array.isArray(o.seriler) ? o.seriler : []).slice(0, 6).map((s) => ({ ad: tvMetinAl(s && s.ad, 40), veri: (Array.isArray(s && s.veri) ? s.veri : []).slice(0, 60).map((v) => (Number.isFinite(+v) ? +v : 0)) }));
    if (!seriler.length || !seriler[0].veri.length) return yok('Grafik verisi boş.');
    return { ...b, grafik: ['cubuk', 'cizgi', 'alan', 'pasta', 'halka'].includes(o.grafik) ? o.grafik : 'cubuk',
      etiketler: (Array.isArray(o.etiketler) ? o.etiketler : []).slice(0, 60).map((e) => tvMetinAl(e, 24)), seriler, birim: tvMetinAl(o.birim, 12) };
  }
  if (b.tur === 'formul') return { ...b, formuller: (Array.isArray(o.formuller) ? o.formuller : []).slice(0, 6).map((f) => ({ latex: tvMetinAl(f && f.latex, 400), mathml: tvMetinAl(f && f.mathml, 6000) })) };
  if (b.tur === 'metin') return { ...b, metin: tvMetinAl(o.metin, TV_METIN_EN_COK), kirpik: !!o.kirpik || String(o.metin ?? '').length > TV_METIN_EN_COK };
  if (b.tur === 'yok') return { ...b, asil: tvMetinAl(o.asil, 12), neden: tvMetinAl(o.neden, 200) || 'Bu içerik televizyonda gösterilemiyor.' };
  return yok('Bu içerik türü televizyonda gösterilemiyor.');
}
function tvPanoBirlestir(eski, yeni, enCok = TV_PANO_EN_COK) {   // yeni öğeler eklenir (aynı kimlik yerinde güncellenir), en eskisi düşer
  const l = eski.slice();
  for (const o of yeni) { const i = l.findIndex((x) => x.id === o.id); if (i >= 0) l[i] = o; else l.push(o); }
  return l.slice(-enCok);
}
function tvGenisMi(o) {                           // yarım ekrana sığmayacak öğe kendi sahnesini alır (geniş/uzun tablo, uzun not, kalabalık grafik)
  if (!o) return false;
  if (o.tur === 'tablo' && Array.isArray(o.sutunlar) && Array.isArray(o.satirlar)) {   // kaba genişlik tahmini (16 px Inter ~8 px/harf; uzun hücre üç satıra sarılır)
    const g = o.sutunlar.reduce((t, s, j) => t + 20 + 8 * Math.max(String(s).length / 2, ...o.satirlar.map((r) => Math.min(String((r || [])[j] ?? '').length / 3, 26))), 0);
    return g > 400 || o.satirlar.length > 8;
  }
  if (o.tur === 'metin') return String(o.metin || '').length > 700;
  if (o.tur === 'grafik' && Array.isArray(o.seriler) && o.seriler.length) return o.seriler.length > 3 || ((o.grafik === 'pasta' || o.grafik === 'halka') && o.seriler[0].veri.length > 8);
  return false;
}
function tvPanoDuzeni(ogeler) {                   // yedek düzen (panel yerleşim yollamadıysa): video ve ses tek başına, durağanlar en çok 2'si yan yana
  const s = []; let iz = null;
  for (const o of ogeler) {
    if (tvMedyaMi(o)) { s.push({ tur: 'medya', ogeler: [o] }); iz = null; continue; }
    if (tvGenisMi(o)) { s.push({ tur: 'izgara', ogeler: [o] }); iz = null; continue; }
    if (!iz || iz.ogeler.length >= TV_IZGARA_EN_COK) { iz = { tur: 'izgara', ogeler: [] }; s.push(iz); }
    iz.ogeler.push(o);
  }
  return s;
}
function tvDuzenSec(n) { return n >= 4 ? 'izgara_2x2' : n === 3 ? 'ana_iki' : n === 2 ? 'yan_yana' : 'tek'; }
// Panelin yerleşimi (tv_kipi.gosterim_yerlesimi: {ad, sahneler: [{duzen, ogeler: [kimlik], tek_basina}]}) → çizilecek sahneler
// [{tur: medya|izgara, duzen, ogeler: [öğe], tekBasina}]. Bilinmeyen kimlik atlanır, sayısı tutmayan düzen öğe sayısından seçilir,
// medya her zaman kendi sahnesinde; yerleşimde olmayan öğe yedek düzenle sona eklenir (hiçbir öğe sessizce kaybolmaz).
function tvYerlesimCoz(ogeler, yerlesim) {
  const kim = new Map(ogeler.map((o) => [o.id, o])), kullanilan = new Set(), s = [];
  const ekle = (l, tekBasina) => {
    const dur = l.filter((o) => !tvMedyaMi(o));
    if (dur.length) s.push({ tur: 'izgara', duzen: tvDuzenSec(dur.length), ogeler: dur, tekBasina: !!tekBasina && dur.length === 1 });
    for (const o of l.filter(tvMedyaMi)) s.push({ tur: 'medya', duzen: 'tek', ogeler: [o], tekBasina: true });
  };
  for (const h of (yerlesim && Array.isArray(yerlesim.sahneler) ? yerlesim.sahneler : [])) {
    const l = (h && Array.isArray(h.ogeler) ? h.ogeler : []).map((k) => kim.get(k)).filter((o) => o && !kullanilan.has(o.id)).slice(0, 4);
    if (!l.length) continue;
    l.forEach((o) => kullanilan.add(o.id));
    const once = s.length;
    ekle(l, h.tek_basina);
    if (s.length === once + 1 && s[once].tur === 'izgara' && TV_DUZEN_SAYI[h.duzen] === l.length) s[once].duzen = h.duzen;
  }
  const kalan = ogeler.filter((o) => !kullanilan.has(o.id));
  for (const x of kalan.length ? tvPanoDuzeni(kalan) : []) ekle(x.ogeler, x.ogeler.length === 1 && tvGenisMi(x.ogeler[0]));
  return s;
}
function tvOynananlariAyikla(sahneler, oynadi) {    // bir kez oynamış video/ses sahnesi döngüye girmez (aynı kaynakla yeniden gelse de)
  return sahneler.filter((s) => !(s.tur === 'medya' && oynadi.has(s.ogeler[0].id) && oynadi.get(s.ogeler[0].id) === (s.ogeler[0].kaynak || '')));
}
function tvSahneAnahtari(s) { return s ? s.duzen + ':' + JSON.stringify(s.ogeler) : ''; }   // aynı sahne yeniden çizilmez (sayfası sürer)
// Alt şerit (sahneler sırayla dönerken): "1/3 · Tablo: Haftalık program" ya da "2–3/3 · yan yana" ve bütün öğelerin küçük başlıkları
// (görünenler vurgulu): kullanıcı başka pencereler de olduğunu bilir. ogeler: görünen öğeler, açılış sırasıyla.
function tvSeritEtiketi(ogeler, sahne) {
  const no = sahne.ogeler.map((o) => ogeler.indexOf(o) + 1).filter((n) => n > 0).sort((a, b) => a - b);
  const ard = no.length > 1 && no[no.length - 1] - no[0] === no.length - 1;
  const sira = no.length === 1 ? String(no[0]) : ard ? no[0] + '–' + no[no.length - 1] : no.join(', ');
  const ad = (o) => (TV_TUR_AD[o.tur] || '') + (o.baslik ? ': ' + tvKisalt(o.baslik, 34) : '');
  const acik = new Set(sahne.ogeler);
  return { sol: sira + '/' + ogeler.length + ' · ' + (sahne.ogeler.length === 1 ? ad(sahne.ogeler[0]) : TV_DUZEN_AD[sahne.duzen] || ''),
    cipler: ogeler.map((o, i) => ({ id: o.id, no: i + 1, tur: TV_TUR_AD[o.tur] || '', metin: tvKisalt(o.baslik || TV_TUR_AD[o.tur] || '', 26), acik: acik.has(o) })) };
}
// Sürüm satırı (2026-12-02 gece, sahibi: "versiyon numarası görünsün"): uygulamanın sürümü köprünün durum()'undan (gizli değer yok),
// sayfanın sürümü yüklendiği içerik özetinden (panelin maestro-surum'u; masa_surum ile karşılaştırılır).
function tvSurumSatiri(durum, sayfa) {
  const d = durum || {}, s = String(d.surum || '').replace(/^tv-/, '');
  return [s ? 'Maestro TV ' + s + (d.deneme_imzasi ? ' (deneme)' : '') : '', sayfa ? 'sayfa ' + String(sayfa).slice(0, 7) : ''].filter(Boolean).join(' · ');
}
function tvGrafikOlcek(seriler) {                  // y ekseni: alt, üst, adım (konsolun pencere.js'iyle aynı yuvarlama)
  const tum = seriler.flatMap((x) => x.veri).filter(Number.isFinite), enB = Math.max(0, ...tum), enK = Math.min(0, ...tum);
  const a = (enB - enK || 1) / 5, us = Math.pow(10, Math.floor(Math.log10(a))), n = a / us;
  const adim = (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * us;
  return { alt: Math.floor(enK / adim) * adim, ust: Math.ceil(enB / adim) * adim || adim, adim };
}
function tvKisaSayi(v) {
  const a = Math.abs(v);
  if (a >= 1e9) return (v / 1e9).toFixed(1).replace(/\.0$/, '') + ' Mr';
  if (a >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, '') + ' Mn';
  if (a >= 1e4) return (v / 1e3).toFixed(0) + ' B';
  return Number.isInteger(v) ? String(v) : (Math.round(v * 100) / 100).toLocaleString('tr-TR');
}
function tvMetinBloklari(metin) {                   // not (Markdown alt kümesi) → bloklar: h1-h3, p, ul/ol (öğeler), kod, alinti
  const s = String(metin || '').replace(/\r/g, '').split('\n'), b = [];
  for (let i = 0; i < s.length;) {
    const x = s[i];
    if (/^```/.test(x)) { const k = []; i++; while (i < s.length && !/^```/.test(s[i])) k.push(s[i++]); i++; b.push({ tur: 'kod', metin: k.join('\n') }); continue; }
    const h = x.match(/^(#{1,3})\s+(.*)$/); if (h) { b.push({ tur: 'h' + h[1].length, metin: h[2] }); i++; continue; }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(x)) {
      const sira = /^\s*\d+[.)]\s+/.test(x), l = [];
      while (i < s.length && /^\s*([-*•]|\d+[.)])\s+/.test(s[i])) l.push(s[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ''));
      b.push({ tur: sira ? 'ol' : 'ul', ogeler: l }); continue;
    }
    if (/^>\s?/.test(x)) { const p = []; while (i < s.length && /^>\s?/.test(s[i])) p.push(s[i++].replace(/^>\s?/, '')); b.push({ tur: 'alinti', metin: p.join(' ') }); continue; }
    if (!x.trim()) { i++; continue; }
    const p = []; while (i < s.length && s[i].trim() && !/^(#{1,3}\s|```|>\s?|\s*([-*•]|\d+[.)])\s+)/.test(s[i])) p.push(s[i++]);
    b.push({ tur: 'p', metin: p.join(' ') });
  }
  const sade = (m) => m.replace(/\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|`([^`]+)`|\[([^\]]+)\]\([^)\s]+\)/g, (z, a, c, d, e) => a || c || d || e);
  return b.map((x) => (x.metin !== undefined ? { ...x, metin: sade(x.metin) } : x.ogeler ? { ...x, ogeler: x.ogeler.map(sade) } : x));
}

// ---------- tablo ve metin yerleşimi (2026-12-02; gerçek cihazda görüldü: 4 sütunlu tablo sağdan kesiliyor, hücreler
// "…" ile kısalıyor, son satır alt kenarda soluyordu). Kural: hiçbir şey ekrandan taşmaz ve sessizce kaybolmaz. Sütun
// genişlikleri içeriğe ve ekrana göre paylaştırılır, hücre en çok 3 (başlık 2) satıra sarılır; sığmıyorsa yazı kademeli küçülür
// (en küçük 14 px: 10 ayakta okunaklılık sınırı), yine sığmıyorsa tablo sayfalara bölünür (sütun grupları: ilk sütun her
// sayfada yinelenir; satır grupları) ve sayfalar kendiliğinden döner. Ölçü dışarıdan gelir: olc(metin, kalin) → 100 px yazıdaki
// genişlik (tarayıcıda tuval; sınamada sahte). Yazı ölçüsüyle doğrusal ölçeklendiği için her hücre bir kez ölçülür.
const TV_TABLO = { yazilar: [20, 19, 18, 17, 16, 15, 14], baslikFark: 3, aralik: 1.25, govdeSatir: 3, baslikSatir: 2,
  dolguX: 10, dolguY: 5, cizgi: 1, pay: 0.97, sayfaSeridi: 30, anahtarOran: 0.34 };
const TV_METIN = { yazilar: [21, 20, 19, 18, 17, 16, 15], aralik: 1.45 };
// Bir sayfanın ekranda kalma süresi: taban + okuma payı (tablo: hücre başına, not: harf başına), alt ve üst sınırla.
const TV_SAYFA_MS = { taban: 5000, hucre: 450, harf: 40, en_az: 10000, en_cok: 45000 };

function tvSayisalSutunlar(t) {                     // yalnız sayı (ve birim) taşıyan sütunlar sağa yaslanır, sarılmaz
  const sayiMi = (x) => /^\s*[-+]?[\d.,]+\s*(%|₺|TL|€|\$|GB|MB|ms|sn)?\s*$/i.test(String(x)) && /\d/.test(String(x));
  return t.sutunlar.map((_, i) => t.satirlar.length > 0 && t.satirlar.every((r) => r[i] == null || r[i] === '' || sayiMi(r[i])));
}
function tvSatirSayisi(metin, gen, olc, kalin) {     // sözcük kaydırma (white-space:normal + overflow-wrap:anywhere): kaç satır
  let n = 0;
  const b = olc(' ', kalin), g = Math.max(1, gen);
  for (const satir of String(metin ?? '').split('\n')) {
    n++;
    let x = 0;
    for (const k of satir.split(/\s+/).filter(Boolean)) {
      const w = olc(k, kalin);
      if (w > g) {                                   // tek sözcük satırdan uzun: harf harf bölünür
        if (x > 0) n++;
        const p = Math.ceil(w / g); n += p - 1; x = w - (p - 1) * g;
      } else if (x === 0) x = w;
      else if (x + b + w <= g) x += b + w;
      else { n++; x = w; }
    }
  }
  return Math.max(1, n);
}
function tvTekSatir(metin, olc, kalin) {             // sarılmadan en geniş satır
  return Math.max(0, ...String(metin ?? '').split('\n').map((s) => olc(s.replace(/\s+/g, ' ').trim(), kalin)));
}
function tvEnAzGenislik(metin, satir, olc, kalin) {  // en çok `satir` satıra sığan en dar genişlik (ikili arama)
  const tam = tvTekSatir(metin, olc, kalin);
  let alt = Math.max(0, ...String(metin ?? '').split(/\s+/).filter(Boolean).map((k) => olc(k, kalin)));
  if (alt >= tam || tvSatirSayisi(metin, alt, olc, kalin) <= satir) return Math.min(alt, tam) || tam;
  let ust = tam;
  for (let i = 0; i < 16 && ust - alt > 0.5; i++) { const o = (alt + ust) / 2; if (tvSatirSayisi(metin, o, olc, kalin) <= satir) ust = o; else alt = o; }
  return ust;
}
// Hücre ölçüleri (100 px yazıda, bir kez): g[L-1] = en çok L satıra sığan en dar genişlik (g[0] tek satır). Sayısal sütun sarılmaz.
function tvHucreOlculeri(t, olc, a = TV_TABLO) {
  const say = tvSayisalSutunlar(t);
  const bir = (m, kalin, satir) => {
    m = String(m ?? '');
    const g = [tvTekSatir(m, olc, kalin)];
    for (let L = 2; L <= satir; L++) g.push(Math.min(g[L - 2], tvEnAzGenislik(m, L, olc, kalin)));
    return { m, g };
  };
  return { sayisal: say, bas: t.sutunlar.map((x) => bir(x, true, a.baslikSatir)),
    gov: t.satirlar.map((r) => t.sutunlar.map((_, j) => bir(r[j], false, say[j] ? 1 : a.govdeSatir))) };
}
// f px yazıda satır kümeleri (başlık + gövde): her biri hücreleri, ölçeği (k), satır yüksekliği (px) ve kalınlığıyla
function tvSatirKumeleri(h, f, a = TV_TABLO) {
  const fb = f - a.baslikFark;
  return [{ hucre: h.bas, k: fb / 100, lh: fb * a.aralik, kalin: true }, ...h.gov.map((r) => ({ hucre: r, k: f / 100, lh: f * a.aralik, kalin: false }))];
}
const tvPx = (g100, k, a = TV_TABLO) => (g100 * k) / a.pay + 2 * a.dolguX;   // 100 px ölçüsü → f px yazıda sütun genişliği (dolgu dahil)
function tvHucreSatiri(c, w, k, kalin, olc, a = TV_TABLO) {   // hücre w genişlikte kaç satır (kırılma noktalarından; dar kalırsa hesapla)
  for (let L = 0; L < c.g.length; L++) if (w + 0.01 >= tvPx(c.g[L], k, a)) return L + 1;
  return tvSatirSayisi(c.m, ((w - 2 * a.dolguX) * a.pay) / k, olc, kalin);
}
function tvSutunOlculeri(kumeler, sutunlar, a = TV_TABLO) {   // her sütunun doğal (tek satır) ve en az (satır sınırıyla) genişliği
  return sutunlar.map((j) => {
    let d = 0, e = 0;
    for (const r of kumeler) { const c = r.hucre[j]; d = Math.max(d, tvPx(c.g[0], r.k, a)); e = Math.max(e, tvPx(c.g[c.g.length - 1], r.k, a)); }
    return { d, e };
  });
}
// Genişlik dağıtımı: en az genişliklerden başlar, artan payı tablonun toplam yüksekliğini en çok azaltan sütuna verir (her sütunun
// hücre kırılma noktaları adaydır; eşitlikte satır toplamı da sayılır ki iki sütunun birlikte daraltması gereken satır kazanılsın),
// kalan payı doğal genişliğe göre paylaştırır. En az genişlikler bile sığmıyorsa null.
function tvGenislikDagit(kumeler, sutunlar, W, olc, a = TV_TABLO) {
  const o = tvSutunOlculeri(kumeler, sutunlar, a), n = sutunlar.length;
  const A = o.reduce((t, x) => t + x.e, 0), D = o.reduce((t, x) => t + x.d, 0);
  if (A > W + 0.01) return null;
  if (D <= W) return o.map((x) => x.d + (W - D) / n);
  const w = o.map((x) => x.e);
  let bos = W - A;
  const L = kumeler.map((r) => sutunlar.map((j, x) => tvHucreSatiri(r.hucre[j], w[x], r.k, r.kalin, olc, a)));
  const adaylar = sutunlar.map((j) => [...new Set(kumeler.flatMap((r) => r.hucre[j].g.map((g) => tvPx(g, r.k, a))))].sort((p, q) => p - q));
  for (let tur = 0; tur < 4 * n + 8; tur++) {
    const ust = L.map((l) => { let m1 = 0, s1 = 0, m2 = 0; for (const v of l) { if (v > m1) { m2 = m1; m1 = v; s1 = 1; } else if (v === m1) s1++; else if (v > m2) m2 = v; } return [m1, s1, m2]; });
    let en = null;
    for (let x = 0; x < n; x++) {
      for (const p of adaylar[x]) {
        if (p <= w[x] + 0.01) continue;
        if (p - w[x] > bos + 0.01) break;
        let kazanc = 0, ikincil = 0;
        kumeler.forEach((r, i) => {
          const yeni = tvHucreSatiri(r.hucre[sutunlar[x]], p, r.k, r.kalin, olc, a), eski = L[i][x];
          if (yeni >= eski) return;
          ikincil += (eski - yeni) * r.lh;
          const [m1, s1, m2] = ust[i], digeri = eski === m1 && s1 === 1 ? m2 : m1;
          kazanc += (m1 - Math.max(yeni, digeri)) * r.lh;
        });
        const puan = (kazanc + 0.15 * ikincil) / (p - w[x]);
        if (puan > 0 && (!en || puan > en.puan)) en = { x, p, puan };
      }
    }
    if (!en) break;
    bos -= en.p - w[en.x]; w[en.x] = en.p;
    kumeler.forEach((r, i) => { L[i][en.x] = tvHucreSatiri(r.hucre[sutunlar[en.x]], en.p, r.k, r.kalin, olc, a); });
  }
  const fark = o.reduce((t, x, i) => t + Math.max(0, x.d - w[i]), 0);
  return w.map((v, i) => v + (fark > 0 ? (bos * Math.max(0, o[i].d - v)) / fark : bos / n));
}
function tvSutunGruplari(o, W, bw) {               // sütunlar sığmıyor: gruplar (bw: her grupta yinelenen ilk sütunun genişliği; null: yok)
  const bas = bw == null ? [] : [0], l = [];
  const gen = (g) => g.reduce((t, x) => t + (x === 0 && bw != null ? bw : o[x].e), 0);
  let g = bas.slice();
  for (let j = bas.length; j < o.length; j++) {
    if (g.length > bas.length && gen(g) + o[j].e > W) { l.push(g); g = bas.slice(); }
    g.push(j);
  }
  l.push(g);
  if (l.length > 1) {                                // aynı grup sayısıyla dengeli dağılım (6+1 yerine 4+3), sığıyorsa
    const d = []; let j = bas.length;
    for (let i = 0; i < l.length; i++) { const n = Math.ceil((o.length - j) / (l.length - i)); d.push([...bas, ...Array.from({ length: n }, (_, x) => j + x)]); j += n; }
    if (d.every((x) => x.length === bas.length + 1 || gen(x) <= W)) return d;
  }
  return l;
}
function tvSatirGruplari(yuk, Hb) {                  // satır yükseklikleri → sayfa başına satırlar (dengeli; en az bir satır)
  if (!yuk.length) return [[]];
  const l = []; let g = [], h = 0;
  yuk.forEach((y, i) => { if (g.length && h + y > Hb) { l.push(g); g = []; h = 0; } g.push(i); h += y; });
  l.push(g);
  if (l.length > 1) {
    const d = []; let i = 0;
    for (let x = 0; x < l.length; x++) { const n = Math.ceil((yuk.length - i) / (l.length - x)); d.push(Array.from({ length: n }, (_, z) => i + z)); i += n; }
    if (d.every((s) => s.length === 1 || s.reduce((t, z) => t + yuk[z], 0) <= Hb)) return d;
  }
  return l;
}
// f px yazıda sütun grupları, genişlikleri ve satır yükseklikleri (yükseklikten bağımsız; plan içinde önbelleğe alınır)
function tvTabloOlcu(h, W, f, olc, a = TV_TABLO) {
  const kumeler = tvSatirKumeleri(h, f, a), hepsi = h.bas.map((_, j) => j), o = tvSutunOlculeri(kumeler, hepsi, a);
  // son çare: orantılı daralt (satır sınırı aşılır, hiçbir şey kesilmez)
  const sik = (s, w) => { const oo = s.map((j) => o[j]), A = oo.reduce((t, x) => t + x.e, 0); return oo.map((x) => (x.e * w) / A); };
  // Sütun grupları: ilk sütun (satırın adı: Gün, Sunucu...) her grupta yinelenir ki satırlar karışmasın; çok genişse ekranın
  // en çok üçte birini alır (hücresi 3 satırdan uzun sarılır, kesilmez).
  const bw = hepsi.length > 1 ? Math.min(o[0].e, W * a.anahtarOran) : null;
  const dagit = (s) => tvGenislikDagit(kumeler, s, W, olc, a)
    || (bw != null && s.length > 1 && s[0] === 0 ? [bw, ...(tvGenislikDagit(kumeler, s.slice(1), W - bw, olc, a) || sik(s.slice(1), W - bw))] : sik(s, W));
  const tum = tvGenislikDagit(kumeler, hepsi, W, olc, a);
  const gruplar = tum ? [{ s: hepsi, g: tum }] : tvSutunGruplari(o, W, bw).map((s) => ({ s, g: dagit(s) }));
  for (const gr of gruplar) {
    gr.yuk = kumeler.map((r) => {
      let sat = 1;
      gr.s.forEach((j, x) => { sat = Math.max(sat, tvHucreSatiri(r.hucre[j], gr.g[x], r.k, r.kalin, olc, a)); });
      return Math.ceil(sat * r.lh + 2 * a.dolguY + a.cizgi);
    });
  }
  return gruplar;
}
function tvTabloDene(gruplar, H, f, a = TV_TABLO) {  // H yükseklikte sayfalar
  const sayfalar = [];
  gruplar.forEach((gr, grup) => {
    for (const satirlar of tvSatirGruplari(gr.yuk.slice(1), H - gr.yuk[0])) sayfalar.push({ grup, sutunlar: gr.s, genislik: gr.g, satirlar });
  });
  return { yazi: f, baslikYazi: f - a.baslikFark, sayfalar, sutunGrubu: gruplar.length };
}
function tvTabloPlani(t, W, H, olc, a = TV_TABLO) {  // önce tek sayfa (büyükten küçüğe yazı); olmazsa en az sayfa sayısını veren en büyük yazı
  const h = tvHucreOlculeri(t, olc, a), y = a.yazilar, onb = new Map();
  const dene = (f, Hk) => { if (!onb.has(f)) onb.set(f, tvTabloOlcu(h, W, f, olc, a)); return tvTabloDene(onb.get(f), Hk, f, a); };
  for (const f of y) { const p = dene(f, H); if (p.sayfalar.length === 1) return p; }
  const Hs = H - a.sayfaSeridi, en = dene(y[y.length - 1], Hs);
  for (const f of y) { const p = dene(f, Hs); if (p.sayfalar.length <= en.sayfalar.length) return p; }
  return en;
}
function tvSayfaSuresi(hucre, harf = 0) {          // sayfadaki hücre ve harf sayısından okuma süresi (ms)
  const s = TV_SAYFA_MS;
  return Math.round(Math.max(s.en_az, Math.min(s.en_cok, s.taban + s.hucre * hucre + s.harf * harf)));
}
// Dinleme rozeti (etkin uç, 2026-12-02 gece): panelin masa_etkin_uc'si (u) ve uygulamanın yerli dinleme durumu (d) → {d, yazi}.
// d: "dinliyor" | "duyuyor" (konuşma algılandı) | "bekliyor" (uç bizde ama mikrofon henüz açılmadı / izin yok) | "baska" | "kapali";
// gizli: etkin uç ayarı kapalı ya da eski uygulama (dinleme yok) ve dinleme kimsede değil.
// Uygulamanın nedeni (DinlemeKosulu): okunaklı metni uygulama da yollar (neden_metni); yoksa bu kısa adlar.
const TV_DINLEME_NEDEN = { izin_yok: 'mikrofon izni yok', izin_kapali: 'dinleme izni kapalı', arka_plan: 'arka planda',
  ekran_kapali: 'ekran kapalı', kaynak_yok: 'mikrofon açılamadı', kapali_ayar: 'ses kapalı', etkin_uc_kapali: 'kapalı',
  panel_yok: 'panele bağlanılıyor', tani: 'mikrofon denemesi sürüyor' };
// 0.4.0 (2026-12-03 gece): televizyonun mikrofonu KUMANDANIN mikrofon tuşu (bas-konuş). Maestro TV öndeyken mikrofon hep hazır;
// tuşa basınca televizyon dinlemeyi alır. Durumlar (uygulamadan): hazir | duyuyor (tuş basılı; duzey dBFS) | anliyor |
// gonderildi | kapali (neden). Seç artık dinlemeyi açıp kapatmaz (yalnız izin yoksa izin ister).
function tvDinlemeRozeti(u, d) {
  if (!u || !u.acik) return null;
  const durum = d && typeof d.durum === 'string' ? d.durum : '';
  if (durum === 'duyuyor') return { d: 'duyuyor', yazi: 'dinliyorum', duzey: tvDuzeyOrani(d.duzey) };
  if (durum === 'anliyor') return { d: 'duyuyor', yazi: 'anlıyorum' };
  if (d && durum === 'kapali' && d.neden && TV_DINLEME_NEDEN[d.neden]) {
    return { d: 'kapali', yazi: 'dinleyemiyorum: ' + TV_DINLEME_NEDEN[d.neden], ipucu: d.neden === 'izin_yok' ? 'Seç: izin ver' : '' };
  }
  const hazir = ['hazir', 'gonderildi', 'bekliyor', 'dinliyor', 'aciliyor'].includes(durum);
  if (u.ben) return hazir ? { d: 'dinliyor', yazi: 'kumandayla konuşun', ipucu: 'mikrofon tuşunu basılı tutun' } : { d: 'bekliyor', yazi: 'mikrofon açılıyor' };
  if (!u.uc) return d ? { d: 'kapali', yazi: 'dinleme kapalı', ipucu: hazir ? 'mikrofon tuşuyla konuşun' : '' } : null;
  const yer = u.tur === 'konsol' ? 'konsol' : (String(u.ad || '') || 'başka cihaz');
  return { d: 'baska', yazi: 'dinleme: ' + yer, ipucu: hazir ? 'mikrofon tuşuyla buraya' : '' };
}
// Basılıyken düzey (dBFS) → 0..1 (-60 boş, -10 dolu)
function tvDuzeyOrani(db) { return typeof db === 'number' ? Math.max(0, Math.min(1, (db + 60) / 50)) : 0; }
// Sohbet etiketi (2026-12-03 gece): sözün geldiği yer ("Salon TV ekranı · kumanda", "konsol · yazıyla", "Slack")
function tvGirisYazi(g) { return !g ? '' : g.tur === 'slack' ? 'Slack' : (g.yer || '') + (g.ek ? ' · ' + g.ek : '') + (g.tur === 'yazi' ? ' · yazıyla' : ''); }
// Uygulamanın mikrofonu kayıtta mı (Fire OS'un sağ üstteki mikrofon simgesi görünür): yalnız bu televizyon etkin uçken ve uygulama
// mikrofonu açtığını söylediğinde.
function tvMikrofonAcik(u, d) {
  // 0.4.0: kayıt Maestro TV öndeyken hep açık (etkin uç olmasa da; ses yalnız tuş basılıyken gelir)
  return !!(u && u.acik && d && ['hazir', 'aciliyor', 'bekliyor', 'duyuyor', 'anliyor', 'gonderildi', 'dinliyor'].includes(d.durum));
}
// TV-SAF-SON

const $ = (id) => document.getElementById(id);
const K = (window.maestroCekirdek = window.maestroCekirdek || { mod: 'bos', seviye: 0, onay: 0 });
const KOPRU = window.MaestroTv || null;            // Fire TV uygulamasının köprüsü (masaüstünde yok)
const T = { ws: null, deneme: 0, acildi: false, yanit: '', mesgul: false, kartlar: new Map(), bekleyenSes: null,
  ad: '', soyT: 0, ekranT: 0, kip: '', webgl: null, kare: 0, sonDurum: '' };

function kopru(ad, ...a) { try { return KOPRU && typeof KOPRU[ad] === 'function' ? KOPRU[ad](...a) : undefined; } catch { return undefined; } }
function panele(o) { if (T.ws && T.ws.readyState === 1) { try { T.ws.send(JSON.stringify(o)); } catch {} } }   // yalnız izinli dar iletiler
// TV ikinci aşama: Grafana panosu (açıkken kumandanın sol/sağ/Geri tuşları ona gider)
const GR = grafanaKur({ kopru, gonder: (o) => { panele(o); kumandaBildir(); }, $: (id) => document.getElementById(id),
  ipucu: (m) => { uyari(m); setTimeout(() => uyari(''), 6000); } });
// Kumanda durumu uygulamaya (0.3.0+): sayfa hangi tuşları istiyor (Seç, Geri, yönler); eski uygulamada yok sayılır.
let KUMANDA_SON = '';
function kumandaBildir() {
  const s = JSON.stringify(tvKumandaBayraklari({ pano: panoAcikMi(), grafana: GR.acik(), nobet: NOBET.acik(),
    medya: !!P.medya && panoAcikMi(), konusuyor: !!calan }));
  if (s !== KUMANDA_SON) { KUMANDA_SON = s; kopru('kumandaDurumu', s); }
}
const NOBET = nobetKur({ $: (id) => document.getElementById(id), kumandaBildir: () => kumandaBildir(), basSigdir: () => basSigdir(),
  uyari: (m) => { uyari(m); clearTimeout(T.nobetUyariT); T.nobetUyariT = setTimeout(() => uyari(''), 5000); } });
window.maestroTvKamera = (j) => NOBET.kamera(j);      // uygulama çağırır: kamera durumu (gösterge; görüntü yok)
window.maestroTvNobetKare = (d) => NOBET.kare(d);     // uygulama çağırır: nöbet önizlemesi (cihazdaki küçük kare; panele gitmez)
window.maestroTvPano = (o) => { if (o && o.durum === 'coktu') GR.yerliCoktu(); kumandaBildir(); };   // uygulama çağırır (yerli görünüm)
let partiYuk = null;
function partiOlay(o) { (partiYuk = partiYuk || import('./parti.js')).then(() => window.dispatchEvent(new CustomEvent('maestro-parti', { detail: o }))).catch(() => { partiYuk = null; }); }
function cekirdekOlay(tur) { window.dispatchEvent(new CustomEvent('maestro-cekirdek', { detail: { tur } })); }

// ---------- saat ----------
function saatYaz() {
  const s = new Date();
  $('saat').firstChild.data = s.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: TV_GENEL.saat });
  $('tarih').textContent = s.toLocaleDateString('tr-TR', { weekday: 'long', day: 'numeric', month: 'long', timeZone: TV_GENEL.saat });
}
function genelAl(o, yerelden) {                      // saat dilimi ve ana bilgisayarın adı; son değer sayfa yeniden açılınca ilk iletiye dek kullanılır
  tvGenelAl(o); saatYaz();
  if (!yerelden) { try { localStorage.setItem('maestro.genel', JSON.stringify({ saat_dilimi: TV_GENEL.saat, ana_pc: TV_GENEL.ana_pc })); } catch (e) { /* depo kapalı */ } }
}
try { genelAl(JSON.parse(localStorage.getItem('maestro.genel') || 'null'), true); } catch (e) { saatYaz(); }
setInterval(saatYaz, 10000);

// ---------- durum, altyazı, uyarı ----------
function durum(d, yazi) {
  const e = $('durum');
  if (e.dataset.d !== d) e.dataset.d = d;
  if ($('durumYazi').textContent !== yazi) { $('durumYazi').textContent = yazi; basSigdir(); }
}
function basSigdir() {                             // üst şerit sığmazsa sırayla kısalır (2026-12-02 gece); saat her zaman tam
  const h = document.querySelector('header'), ad = $('cihazAdi'), tam = T.adTam || 'televizyon';
  // sığmak: hiçbir öğe taşmaz VE saat şeridin iç kenarını (dinlerken mikrofon payı dahil) aşmaz (taşan içerik pay alanına
  // girerse scrollWidth bunu göstermez)
  const sigar = () => {
    const sag = h.getBoundingClientRect().right - (parseFloat(getComputedStyle(h).paddingRight) || 0);
    return h.scrollWidth <= h.clientWidth + 1 && $('saat').getBoundingClientRect().right <= sag + 1;
  };
  h.classList.remove('sikisik', 'dar', 'cok-sikisik');
  ad.hidden = false; if (ad.textContent !== tam) ad.textContent = tam;
  if (sigar()) return;
  h.classList.add('sikisik');                       // 1. dinleme ipucu ("mikrofon tuşuyla buraya") düşer
  if (sigar()) return;
  for (let n = tam.length - 1; n >= 6; n--) {        // 2. cihaz adı görünür "…" ile kısalır (sessiz kesme yok), sonra gizlenir
    ad.textContent = tam.slice(0, n).trimEnd() + '…';
    if (sigar()) return;
  }
  ad.hidden = true;
  if (sigar()) return;
  h.classList.add('dar');                           // 3. "ses burada" yazısı düşer, hoparlör simgesi kalır
  if (sigar()) return;
  h.classList.add('cok-sikisik');                   // 4. son çare: "MAESTRO" daralır (durum ve saat her zaman tam)
}
addEventListener('resize', () => basSigdir());
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => basSigdir()).catch(() => {});
function durumYenile() {
  if (!T.acildi) return durum('kopuk', 'bağlanıyor');
  if (T.kartlar.size) return durum('onay', 'onay bekliyor');
  if (calan) return durum('konusuyor', 'konuşuyor');
  if (T.mesgul) return durum('dusunuyor', 'düşünüyor');
  return durum('bagli', 'hazır');
}
function uyari(metin, kotu) {
  const e = $('uyari');
  e.textContent = metin || '';
  e.classList.toggle('var', !!metin);
  e.classList.toggle('kotu', !!kotu);
}
function duyulan(m, etiket) {                       // etiket (2026-12-03 gece): sözün geldiği yer ("Salon TV ekranı · kumanda")
  const e = $('duyulan');
  e.textContent = m ? tvSonParca(m, 160) : '';
  if (m && etiket) { const s = document.createElement('small'); s.className = 'kaynak'; s.textContent = etiket; e.append(s); }
  e.classList.toggle('var', !!m);
}
function soylenen(m, sinif) {
  const e = $('soylenen');
  clearTimeout(T.soyT); clearTimeout(T.temizT);
  e.className = sinif || '';
  T.altyazi = m ? String(m).replace(/\s+/g, ' ').trim() : '';
  const gecen = performance.now() - (T.altyaziAn || 0);
  clearTimeout(T.altyaziT);
  if (!T.altyazi || gecen >= TV_ALTYAZI_SIGDIR_MS) altyaziSigdir();   // akış sırasında en çok ~7 kez/sn ölçülür
  else T.altyaziT = setTimeout(altyaziSigdir, TV_ALTYAZI_SIGDIR_MS - gecen);
}
const TV_ALTYAZI_SIGDIR_MS = 140;
function altyaziSigdir() {                         // K1/Y8: kutuya sığan, cümle/yan cümle başından, sayı+birimi bölmeden
  T.altyaziAn = performance.now();
  const e = $('soylenen'), t = $('soylenenMetin'), s = T.altyazi || '';
  const enCok = parseFloat(getComputedStyle(e).maxHeight) || e.clientHeight;
  const sigar = (x) => { t.textContent = x; return t.getBoundingClientRect().height <= enCok + 1; };
  t.textContent = s ? tvSigdir(s.length > 900 ? tvSonParca(s, 900) : s, sigar) : '';
  e.classList.toggle('tasma', t.getBoundingClientRect().height > enCok + 1);   // yalnız tek sözcük bile sığmazsa
}
function soluklastir(ms = TV_ALTYAZI_TAM_MS) {      // tur bitince: ms tam görünür, sonra solar; bitişten TV_ALTYAZI_TEMIZ_MS'de silinir
  clearTimeout(T.soyT); clearTimeout(T.temizT);
  T.soyT = setTimeout(() => {
    if (calan || T.mesgul) return;
    $('soylenen').classList.add('soluk'); duyulan('');
    T.temizT = setTimeout(() => { if (!calan && !T.mesgul) soylenen(''); }, Math.max(0, TV_ALTYAZI_TEMIZ_MS - ms));
  }, ms);
}
// Bekleyen kartların yetkili listesi (kart_esitle; panel her kart olayında, bağlanınca ve 20 sn'de bir yollar): listede
// olmayan kart kalkar, durum "hazır"a döner. Uzun süre olay gelmediyse (kaybolan "bitti") bayat düşünüyor/altyazı da temizlenir.
// Sürüm (2026-12-02 ikinci sınama, Y3): sayfa yüklendiği sürümü HTML'den bilir; panel farklı bir özet yollarsa sayfa uygun
// anda kendini yeniler: ses çalmıyorken, tur sürmüyorken, kart ve gösterim yokken (yoksa 5 sn sonra yeniden bakar).
const TV_SURUM = (document.querySelector('meta[name="maestro-surum"]') || {}).content || '';
function surumYaz() {                            // köşedeki sürüm satırı: uygulama (köprü) ve sayfa (içerik özeti)
  let d = null;
  try { d = JSON.parse(kopru('durum') || 'null'); } catch {}
  const e = $('surum');
  e.textContent = '';
  for (const p of tvSurumSatiri(d, TV_SURUM).split(' · ').filter(Boolean)) e.append(el('span', null, p));   // iki kısa satır
  basSigdir();
}
function surumDenetle(o) {
  if (!TV_SURUM || !o || typeof o.tv !== 'string' || !o.tv || o.tv === TV_SURUM) return;
  T.yenile = true;
  yenileDene();
}
function yenileDene() {
  clearTimeout(T.yenileT);
  if (!T.yenile) return;
  if (calan || kuyruk.length || T.mesgul || T.kartlar.size || document.body.classList.contains('pano-acik')) {
    T.yenileT = setTimeout(yenileDene, 5000);
    return;
  }
  location.reload();
}
function kartEsitle(l) {
  const ids = new Set((Array.isArray(l) ? l : []).map(String));
  for (const id of [...T.kartlar.keys()]) if (!ids.has(id)) kartKapat(id, null);
  if (!calan && T.sonOlay && Date.now() - T.sonOlay > TV_BAYAT_MS) {
    T.mesgul = false; T.sonOlay = 0; soylenen(''); duyulan(''); if (K.mod !== 'bos') K.mod = 'bos';
  }
  durumYenile();
}
function ekran(m) {
  const metin = tvEkranMetni(m).slice(0, TV_EKRAN_EN_COK);
  $('ekranMetin').textContent = metin;
  $('ekran').classList.toggle('var', !!metin);
  yanGuncelle();
  clearTimeout(T.ekranT);
  if (metin) T.ekranT = setTimeout(() => ekran(''), 10 * 60 * 1000);   // on dakika sonra kendiliğinden kapanır
}
function ekranSigdir() {                           // [[EKRAN]] bloğu taşarsa yazı küçülür; yine sığmazsa "devamı konsolda" görünür
  const e = $('ekran'), m = $('ekranMetin');
  if (!e.classList.contains('var')) return;
  let tasma = true;
  for (const px of [19, 17, 16, 15, 14]) { m.style.fontSize = px + 'px'; if (e.scrollHeight <= e.clientHeight + 1) { tasma = false; break; } }
  $('ekranDevam').hidden = !tasma;
}

function yanGuncelle() {                           // sağ sütun: onay kartı ya da ekran bloğu varken
  $('orta').classList.toggle('yanli', $('kartlar').children.length > 0 || $('ekran').classList.contains('var'));
  ekranSigdir();
}

// ---------- onay kartları (salt okunur) ----------
function kartCiz(k) {
  const el = document.createElement('div');
  el.className = 'kart' + (k.tur === 'posta' ? ' posta' : '');
  const ust = document.createElement('div'); ust.className = 'ust';
  const us = document.createElement('span'); us.textContent = k.ust;
  const em = document.createElement('em');
  ust.append(us, em);
  const h = document.createElement('h3'); h.textContent = k.baslik;
  el.append(ust, h);
  if (k.aciklama) { const p = document.createElement('p'); p.textContent = k.aciklama; el.append(p); }
  if (k.komut) { const pre = document.createElement('pre'); pre.textContent = k.komut; el.append(pre); }
  const not = document.createElement('div'); not.className = 'not';
  not.textContent = 'Televizyondan onay verilmez · konsol, Slack ya da ' + TV_GENEL.ana_pc;
  el.append(not);
  return { el, em, not, bitis: k.kalan != null ? Date.now() + k.kalan * 1000 : 0 };
}
function kartEkle(o) {
  const k = tvKart(o);
  if (!k) return;
  const eski = T.kartlar.get(k.id);
  if (eski) eski.el.remove();
  const g = kartCiz(k);
  T.kartlar.set(k.id, g);
  $('kartlar').prepend(g.el);
  while ($('kartlar').children.length > 2) $('kartlar').lastChild.remove();
  yanGuncelle();
  K.onay = T.kartlar.size;
  cekirdekOlay('onay');
  durumYenile();
}
function kartKapat(id, sonuc) {
  const g = T.kartlar.get(id);
  if (!g) return;
  T.kartlar.delete(id);
  K.onay = T.kartlar.size;
  g.el.classList.add('bitti');
  if (sonuc) { g.not.textContent = sonuc.metin; g.not.className = 'not sonuc' + (sonuc.ret ? ' ret' : ''); }
  setTimeout(() => { g.el.remove(); yanGuncelle(); }, 4000);
  durumYenile();
}
setInterval(() => {
  for (const g of T.kartlar.values()) if (g.bitis) g.em.textContent = tvSure((g.bitis - Date.now()) / 1000);
}, 1000);

// ---------- ses (Web Audio; konsol.js'teki zincirin sade hâli) ----------
let ac = null, analiz = null, calan = null, kuyruk = [];
const frek = new Uint8Array(128);
function sesBaglami() {
  if (!ac) {
    const S = window.AudioContext || window.webkitAudioContext;
    if (!S) return null;
    ac = new S();
    analiz = ac.createAnalyser(); analiz.fftSize = 256; analiz.connect(ac.destination);
  }
  if (ac.state === 'suspended') ac.resume().catch(() => {});
  return ac;
}
async function sesEkle(buf) {
  const a = sesBaglami();
  if (!a) return;
  try {
    const ses = await a.decodeAudioData(buf);
    kuyruk.push(ses);
    if (!calan) sesCal();
  } catch (e) { uyari('Ses çözülemedi: ' + (e && e.message ? e.message : e), true); setTimeout(() => uyari(''), 6000); }
  if (a.state === 'suspended') uyari('Sesi açmak için kumandada Seç tuşuna basın.');
}
function sesCal() {
  const ses = kuyruk.shift();
  if (!ses) {
    if (calan) { calan = null; tts('bitti'); panoKis(false); kumandaBildir(); }
    K.seviye = 0;
    if (!T.mesgul) { K.mod = 'bos'; soluklastir(); }
    durumYenile();
    return;
  }
  if (!calan) { tts('basladi'); panoKis(true); }
  calan = ac.createBufferSource(); calan.buffer = ses; calan.connect(analiz);
  kumandaBildir();
  calan.onended = sesCal;
  K.mod = 'konusuyor';
  calan.start();
  durumYenile();
}
function sesiKes() {
  kuyruk = [];
  if (calan) { calan.onended = null; try { calan.stop(); } catch {} calan = null; tts('bitti'); panoKis(false); }
  K.seviye = 0; durumYenile();
}
function tts(olay) {                                // çalma aralığı: uygulamaya (ses odağı) ve panele (kayıt)
  kopru(olay === 'basladi' ? 'sesBasladi' : 'sesBitti');
  if (T.ws && T.ws.readyState === 1) T.ws.send(JSON.stringify({ t: 'masa_tts', olay, an: performance.now() }));
}
(function olc() {
  if (calan && analiz) { analiz.getByteFrequencyData(frek); let s = 0; for (let i = 2; i < 48; i++) s += frek[i]; K.seviye = Math.min(1, s / 46 / 150); }
  requestAnimationFrame(olc);
})();
addEventListener('keydown', (e) => {                // kumanda: Seç ses bağlamını açar (jest), Oynat/Duraklat sesi keser
  // TV ikinci aşama: 0.3.0+ uygulama kumanda katmanının tuşlarını kendisi yollar (maestroTvTus); eski uygulamada ve masaüstünde
  // (geliştirme) yön tuşları, Enter, Escape/Backspace ve medya tuşları buradan kumanda katmanına gider.
  if (!kopru('kumandaSurumu')) {
    const ad = { ArrowUp: 'yukari', ArrowDown: 'asagi', ArrowLeft: 'sol', ArrowRight: 'sag', Escape: 'geri', Backspace: 'geri',
      MediaFastForward: 'ileri_sar', MediaRewind: 'geri_sar', '.': 'ileri_sar', ',': 'geri_sar', p: 'oynat' }[e.key];
    const secer = (e.key === 'Enter' || e.keyCode === 23) && (panoAcikMi() || GR.acik() || NOBET.acik());
    if (ad || secer) {
      if (ad === 'oynat' && !(P.medya && panoAcikMi() && !calan)) return;
      e.preventDefault(); window.maestroTvTus(secer ? 'sec' : ad); return;
    }
  }
  if (e.key === 'Enter' || e.key === ' ' || e.keyCode === 23) { sesBaglami(); if (ac && ac.state !== 'suspended') uyari(''); }
  if (e.key === 'MediaPlayPause' || e.key === 'MediaStop') sesiKes();
});
window.maestroTvTus = (ad) => {                      // uygulama çağırır
  sesBaglami();                                       // her tuş bir jesttir: ses bağlamı açılır
  if (GR.tus(ad)) { kumandaBildir(); return; }        // TV ikinci aşama: açık Grafana panosu
  if (NOBET.tus(ad)) { kumandaBildir(); return; }     // Nöbetçi görünümü
  if (panoAcikMi() && panoTus(ad)) { kumandaBildir(); return; }   // gösterim panosu (kumanda katmanı)
  if (ad === 'sec') { uyari(''); } else if (ad === 'dur') sesiKes();
};

// ---------- gösterim panosu (2026-12-02): görsel, video, ses, grafik, tablo, formül, not ----------
// 2026-12-02 gece (gerçek kullanım: iki üç pencere açılınca yalnız tek tablo tam ekran kalıyordu): pano, konsolda açık gösterimlerin
// televizyona giden KÜMESİNİ yansıtır. Panel her değişiklikte kümenin tamamını ve yerleşimini yollar (masa_gosterim tam:true): 1 öğe
// tam sahne, 2 yan yana, 3 bir büyük + iki küçük ya da üç sütun, 4 2x2; tek başına sahne isteyen (video, ses, geniş tablo, uzun not,
// kalabalık grafik) ve 4'ten fazlası sahnelere bölünüp sırayla döner, altta "1/3 · Tablo: …" ve öbür pencerelerin başlıkları.
// Video ve ses bir kez oynar (oynarken yeni pencere gelirse bitince ona geçilir). Kumanda gerekmez. Yeni tur panoyu KAPATMAZ
// (konsolda da pencereler kapanmaz); kapanış panelden: konsolda pencereyi kapatmak, "kapat"/"tamam", süre. Maestro konuşurken
// oynayan video/ses kısılır. Gösterilemeyen içerik okunaklı kartla ("televizyonda gösterilemiyor, konsola bakın").
const P = { ogeler: [], yerlesim: null, sahneler: [], sira: -1, sonraki: null, gecisT: 0, kapatT: 0, medya: null, olcT: 0, nesil: 0,
  temizle: [], yenidenOlc: new Set(), oynadi: new Map(), anahtar: '', sure: 0 };
const NS = 'http://www.w3.org/2000/svg';
const el = (ad, sinif, metin) => { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin != null) e.textContent = metin; return e; };
const svg = (ad, oz = {}) => { const e = document.createElementNS(NS, ad); for (const k in oz) e.setAttribute(k, oz[k]); return e; };
const GRAFIK_RENK = ['#00D4FF', '#7C3AED', '#10B981', '#F59E0B', '#F472B6', '#60A5FA'];

function panoGuncelle(o) {                          // masa_gosterim: panelin kümesi (tam) ya da eski panelden gelen öğeler (eklenir)
  const gelen = (Array.isArray(o.ogeler) ? o.ogeler : []).map(tvOgeSuz).filter(Boolean);
  if (o.tam) { P.ogeler = gelen.slice(-TV_PANO_EN_COK); P.yerlesim = o.yerlesim || null; }
  else { if (!gelen.length) return; P.ogeler = tvPanoBirlestir(P.ogeler, gelen, TV_PANO_EN_COK); P.yerlesim = null; }
  for (const k of [...P.oynadi.keys()]) if (!P.ogeler.some((x) => x.id === k)) P.oynadi.delete(k);
  panoYerlestir(Array.isArray(o.odak) ? o.odak.map(String) : o.tam ? [] : gelen.map((x) => x.id));
}
function panoYerlestir(odak) {                      // sahneleri yeniden kurar; yeni öğenin sahnesine geçer, oynayan video kesilmez
  const eski = P.sahneler[P.sira], eskiAnahtar = P.anahtar;
  P.sahneler = tvOynananlariAyikla(tvYerlesimCoz(P.ogeler, P.yerlesim), P.oynadi);
  clearTimeout(P.kapatT);
  if (!P.sahneler.length) { panoBosalt(); return; }
  const odakS = P.sahneler.find((s) => s.ogeler.some((x) => odak.includes(x.id))) || null;
  if (P.medya && eski && eski.tur === 'medya' && !P.medya.ended) {
    const i = P.sahneler.findIndex((s) => s.tur === 'medya' && s.ogeler[0].id === eski.ogeler[0].id);
    if (i >= 0) { P.sira = i; P.sonraki = odakS && odakS !== P.sahneler[i] ? odakS : P.sonraki; panoSeritCiz(); return; }
  }
  let i = odakS ? P.sahneler.indexOf(odakS) : P.sahneler.findIndex((s) => tvSahneAnahtari(s) === eskiAnahtar);
  if (i < 0) i = Math.min(Math.max(0, P.sira), P.sahneler.length - 1);
  if (tvSahneAnahtari(P.sahneler[i]) === eskiAnahtar && $('pano').classList.contains('var')) {   // aynı sahne: sayfası sürer
    P.sira = i; panoSeritCiz(); panoZamanla(); return;
  }
  panoSahne(i);
}
function panoKapat(id) {                           // panelin kapanışı: tek öğe (eski panel) ya da hepsi
  if (id) {
    if (!P.ogeler.some((o) => o.id === id)) return;   // bu öğe gösterilmiyor: oynayan video yeniden başlamasın
    P.ogeler = P.ogeler.filter((o) => o.id !== id);
    return panoYerlestir([]);
  }
  P.ogeler = []; P.yerlesim = null; P.sahneler = []; P.sonraki = null; P.oynadi.clear();
  panoBosalt();
}
function panoBosalt() {                            // panoyu ekrandan kaldırır (küme panelde durur)
  medyaBirak(); sahneTemizle(); clearTimeout(P.gecisT); clearTimeout(P.kapatT); P.sira = -1; P.nesil++; P.anahtar = '';
  KM.tam = null; KM.kapatId = ''; KM.d = { z: 1, x: 0, y: 0 }; ipucuGizle(); setTimeout(kumandaBildir, 0);
  $('pano').classList.remove('var', 'coklu', 'serit-var'); $('panoGovde').textContent = ''; document.body.classList.remove('pano-acik');
  if (T.altyazi) altyaziSigdir();
  $('orta').classList.remove('pano-var'); yanGuncelle();
}
function medyaBirak() {
  clearInterval(P.olcT);
  if (P.medya) { try { P.medya.pause(); P.medya.removeAttribute('src'); P.medya.load(); } catch {} P.medya = null; }
}
function sahneTemizle() {                         // önceki sahnenin sayfa zamanlayıcıları ve boyut gözlemcileri
  for (const f of P.temizle.splice(0)) { try { f(); } catch {} }
  P.yenidenOlc.clear();
}
function uzunlukSinifi(e, metin, sinirlar) {       // uzun başlık/not kesilmesin: uzunluğa göre küçülür, satıra sarılır
  e.classList.toggle('uzun', metin.length > sinirlar[0]);
  e.classList.toggle('cok-uzun', metin.length > sinirlar[1]);
}
function panoSahne(i) {
  const s = P.sahneler[i];
  if (!s) return panoBosalt();
  KM.tam = null; KM.d = { z: 1, x: 0, y: 0 };
  if (i !== P.sira) KM.secili = 0;
  panoSahneCiz(s, i);
  P.anahtar = tvSahneAnahtari(s);
}
function panoSahneCiz(s, i) {                       // s: sahne (ya da kumandanın tam ekranı: tek öğelik sahne)
  medyaBirak(); sahneTemizle(); clearTimeout(P.gecisT); clearTimeout(P.kapatT);
  P.sira = i; P.sure = 0;
  const nesil = ++P.nesil, tek = s.ogeler.length === 1, ilk = s.ogeler[0];
  $('pano').classList.toggle('coklu', !tek);       // çok öğe: üst başlık yok, her hücrenin kendi başlığı var
  $('panoTur').textContent = tek ? TV_TUR_AD[ilk.tur] || '' : '';
  const baslik = tek ? (ilk.baslik || TV_TUR_AD[ilk.tur] || '') : '';
  $('panoBaslik').textContent = baslik; uzunlukSinifi($('panoBaslik'), baslik, [48, 80]);
  const g = $('panoGovde');
  g.textContent = ''; g.className = 'pano-govde n' + s.ogeler.length + ' d-' + s.duzen;
  const boy = (x) => (s.duzen === 'ana_iki' ? (x === 0 ? 'buyuk' : 'kucuk') : s.duzen === 'izgara_2x2' ? 'kucuk' : s.duzen === 'uc_sutun' ? 'dar' : '');
  const kutular = s.ogeler.map((o, x) => ogeCiz(o, tek, boy(x)));
  g.append(...kutular);
  KM.kutular = kutular; KM.ogeler = s.ogeler;
  secimCiz();
  panoSeritCiz();
  $('pano').classList.add('var'); document.body.classList.add('pano-acik'); $('orta').classList.add('pano-var');
  if (T.altyazi) altyaziSigdir();
  yanGuncelle();
  requestAnimationFrame(async () => {             // ölçüye göre çizilenler (grafik, tablo, not, formül); sayfalılar süresini bildirir
    await Promise.all(kutular.map((k) => (k._sonra ? Promise.resolve().then(k._sonra).catch((e) => console.error(e)) : null)));
    if (nesil !== P.nesil) return;
    P.sure = Math.max(TV_PANO_SURE.gecis, ...kutular.map((k) => k._sure || 0));   // sayfalı öğe bütün sayfaları gösterilince
    panoZamanla();
  });
  setTimeout(kumandaBildir, 0);
}
function panoZamanla() {                           // durağan sahnenin süresi dolunca sıradaki sahne (medya sahnesi bitince geçer)
  clearTimeout(P.gecisT);
  const s = P.sahneler[P.sira];
  // kumandayla oynanırken (tam ekran ya da son 60 sn'de tuş) sahne kendiliğinden değişmez
  const bekle = KM.tam ? 30000 : Math.max(0, KM.son + TV_KUMANDA_BEKLE_MS - Date.now());
  if (bekle > 0 && s && P.sahneler.length > 1) { P.gecisT = setTimeout(panoZamanla, bekle); return; }
  if (s && s.tur === 'izgara' && P.sahneler.length > 1) P.gecisT = setTimeout(panoIleri, P.sure || TV_PANO_SURE.gecis);
}
function panoIleri() {
  const hedef = P.sonraki && P.sahneler.includes(P.sonraki) ? P.sonraki : P.sahneler[(P.sira + 1) % P.sahneler.length];
  P.sonraki = null;
  const i = P.sahneler.indexOf(hedef);
  if (i >= 0) panoSahne(i);
}
function medyaBitti(nesil) {                       // video/ses bitti: bir daha oynamaz; sıradaki sahne, yoksa bir dakika sonra pano gizlenir
  if (nesil !== P.nesil) return;
  clearInterval(P.olcT);
  const s = P.sahneler[P.sira];
  if (s && s.tur === 'medya') P.oynadi.set(s.ogeler[0].id, s.ogeler[0].kaynak || '');
  const hedef = P.sonraki && P.sahneler.includes(P.sonraki) ? P.sonraki : P.sahneler[(P.sira + 1) % P.sahneler.length];
  P.sonraki = null;
  P.sahneler = tvOynananlariAyikla(P.sahneler, P.oynadi);
  if (!P.sahneler.length) { clearTimeout(P.kapatT); P.kapatT = setTimeout(panoBosalt, TV_PANO_SURE.medya_sonrasi); return; }
  const i = P.sahneler.indexOf(hedef);
  panoSahne(i >= 0 ? i : 0);
}
function panoSeritCiz() {                          // alt şerit: yalnız sahneler sırayla dönerken
  const s = P.sahneler[P.sira], var_ = !!s && P.sahneler.length > 1;
  $('pano').classList.toggle('serit-var', var_);
  const c = $('panoCipler');
  c.textContent = '';
  if (!var_) { $('panoSeritSol').textContent = ''; return; }
  const gorunen = P.ogeler.filter((o) => P.sahneler.some((x) => x.ogeler.includes(o)));
  const e = tvSeritEtiketi(gorunen, s);
  $('panoSeritSol').textContent = e.sol;
  for (const x of e.cipler) { const b = el('span', 'ps-cip' + (x.acik ? ' acik' : '')); b.append(el('i', null, x.tur), x.metin); c.append(b); }
  requestAnimationFrame(() => {                    // sığmayan başlıklar "+n" olur (sessizce kaybolmaz); görünenler hep kalır
    let gizli = 0, daha = null;
    const tasar = () => [...c.children].reduce((t, x) => t + x.offsetWidth + 8, -8) > c.clientWidth + 1;   // sağa yaslı: taşma solda
    while (tasar()) {
      const l = [...c.children].filter((x) => !x.classList.contains('acik') && x !== daha);
      if (!l.length) break;
      l[l.length - 1].remove(); gizli++;
      if (!daha) { daha = el('span', 'ps-cip ps-daha'); c.append(daha); }
      daha.textContent = '+' + gizli;
    }
  });
}
function ogeCiz(o, tek, boy) {
  const k = el('div', 'oge' + (tvMedyaMi(o) ? ' medya' : '') + (o.tur === 'yok' ? ' yok' : '') + (boy ? ' ' + boy : ''));
  if (!tek) {
    const u = el('div', 'oge-ust'), b = el('b', null, o.baslik || TV_TUR_AD[o.tur] || '');
    uzunlukSinifi(b, o.baslik || '', boy === 'kucuk' || boy === 'dar' ? [32, 56] : [44, 70]); u.append(el('span', null, TV_TUR_AD[o.tur] || ''), b); k.append(u);
  }
  const ic = el('div', 'oge-icerik');
  k.append(ic);
  let ek = '';
  try { ek = (CIZ[o.tur] || cizYok)(ic, o, k, tek) || ''; } catch (e) { ic.textContent = ''; cizYok(ic, { ...o, neden: 'İçerik çizilemedi.' }, k); }
  const not = o.tur === 'yok' ? '' : [o.not, ek].filter(Boolean).join(' · ');
  if (not) { const n = el('div', 'oge-not', not); uzunlukSinifi(n, not, tek ? [150, 220] : [70, 140]); k.append(n); }
  return k;
}
function cizYok(ic, o, k) {
  if (k) k.classList.add('yok');
  const c = el('div', 'yok-kart'), s = svg('svg', { viewBox: '0 0 24 24', width: 56, height: 56, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6, 'stroke-linecap': 'round' });
  s.append(svg('rect', { x: 3, y: 5, width: 18, height: 12, rx: 1.5 }), svg('path', { d: 'M8 20h8' }), svg('path', { d: 'M4 4l16 16' }));
  c.append(s, el('b', null, 'Televizyonda gösterilemiyor'), el('p', null, o.neden || 'Bu içerik televizyonda gösterilemiyor.'), el('small', null, 'Konsolda açık.'));
  ic.append(c);
}
function cizGorsel(ic, o, k) {
  const img = el('img'); img.alt = o.baslik || 'görsel'; img.decoding = 'async';
  img.onerror = () => { ic.textContent = ''; cizYok(ic, { neden: 'Görsel yüklenemedi.' }, k); };
  img.src = o.kaynak; ic.append(img);
}
function medyaKur(ic, o, k, m, nesil) {
  P.medya = m;
  m.autoplay = true; m.preload = 'auto'; m.playsInline = true; m.setAttribute('playsinline', '');
  m.volume = calan ? 0.25 : 1;                      // Maestro konuşuyorsa kısık başlar
  const cubuk = el('div', 'ilerleme'), dolgu = el('i'), sure = el('div', 'sure');
  cubuk.append(dolgu);
  m.onended = () => medyaBitti(nesil);
  m.onerror = () => { if (P.medya === m) { P.medya = null; ic.textContent = ''; cizYok(ic, { neden: o.tur === 'ses' ? 'Ses dosyası televizyonda çalınamadı.' : 'Video televizyonda oynatılamadı.' }, k); medyaBitti(nesil); } };
  clearInterval(P.olcT);
  P.olcT = setInterval(() => {
    if (!m.duration || !Number.isFinite(m.duration)) return;
    dolgu.style.width = Math.min(100, (m.currentTime / m.duration) * 100).toFixed(1) + '%';
    sure.textContent = tvSure(m.currentTime) + ' / ' + tvSure(m.duration);
  }, 500);
  m.src = o.kaynak;
  const p = m.play && m.play(); if (p && p.catch) p.catch(() => {});
  return { cubuk, sure };
}
function cizVideo(ic, o, k) {
  const v = el('video'); ic.append(v);
  const { cubuk, sure } = medyaKur(ic, o, k, v, P.nesil);
  ic.append(cubuk, sure);
}
function cizSes(ic, o, k) {
  const c = el('div', 'ses-kart'), d = el('div', 'dalga');
  for (let i = 0; i < 18; i++) d.append(el('i'));
  const a = el('audio'); c.append(d, el('b', null, o.baslik || 'Ses'), a);
  ic.append(c);
  const { cubuk, sure } = medyaKur(ic, o, k, a, P.nesil);
  c.append(cubuk); ic.append(sure);
  const cubuklar = [...d.children];
  const t0 = performance.now();
  (function dalga() {                              // gerçek düzey değil: çalarken yumuşak bir dalga (Web Audio'ya bağlanmaz)
    if (P.medya !== a) return;
    const t = (performance.now() - t0) / 1000, cal = !a.paused;
    cubuklar.forEach((x, i) => { x.style.height = (cal ? 22 + 70 * Math.abs(Math.sin(t * 2.3 + i * 0.55)) * (0.6 + 0.4 * Math.sin(t + i)) : 14) + '%'; });
    requestAnimationFrame(dalga);
  })();
}
// ---------- ölçü, sayfa şeridi ve sayfa döndürme (tablo ve not; 2026-12-02) ----------
let OLC = null, YAZI_HAZIR = null;
function olcucu() {                                // 100 px yazıda metin genişliği (tuval; tablonun Inter yazısıyla)
  if (OLC) return OLC;
  const c = document.createElement('canvas').getContext('2d'), bel = new Map();
  OLC = (m, kalin) => {
    const a = (kalin ? 'k' : 'n') + m;
    let w = bel.get(a);
    if (w === undefined) {
      c.font = (kalin ? '600' : '400') + ' 100px Inter, system-ui, sans-serif'; w = c.measureText(m).width;
      if (bel.size > 30000) bel.clear();
      bel.set(a, w);
    }
    return w;
  };
  return OLC;
}
function yazilarHazir() {                          // Inter (Türkçe harfleriyle) yüklenmeden ölçülmez; en çok 2 sn beklenir
  if (!YAZI_HAZIR) {
    const f = document.fonts;
    YAZI_HAZIR = Promise.race([
      Promise.all(['400 20px Inter', '600 20px Inter'].map((x) => (f && f.load ? f.load(x, 'Aa ğüşıöç ĞÜŞİÖÇ') : null))).catch(() => {}),
      new Promise((r) => setTimeout(r, 2000))]);
  }
  return YAZI_HAZIR;
}
if (document.fonts && document.fonts.addEventListener) {   // yazı sonradan yüklendi: ölçüler değişti, görünen tablo ve not yeniden yerleşir
  document.fonts.addEventListener('loadingdone', () => { OLC = null; for (const f of [...P.yenidenOlc]) f(); });
}
function sayfaSeridi(kap) {                        // "2 / 3" göstergesi (noktalar + yazı); tek sayfada gizli
  const s = el('div', 'sayfa-serit'), n = el('span', 'noktalar'), y = el('span', 'yazi');
  s.append(n, y); s.hidden = true; kap.append(s);
  return (i, top, ek) => {
    s.hidden = top <= 1;
    if (s.hidden) return;
    n.textContent = '';
    if (top <= 12) for (let x = 0; x < top; x++) n.append(el('i', x === i ? 'acik' : null));
    y.textContent = (i + 1) + ' / ' + top + (ek ? ' · ' + ek : '');
  };
}
// Ortak yerleştirici: plan(W, H) yerleşimi hesaplar, goster(i) i. sayfayı çizer ve taşma olursa false döner (bütçe %5 daralır,
// yeniden planlanır; en çok 4 kez). Sayfalar süreleriyle döner; boyut değişince (yanına onay kartı geldi) ve yazı yüklenince
// yeniden yerleşir. Döner: tek döngünün süresi (k._sure; sahne geçişi bütün sayfalar gösterilince olur).
function sayfaliYerlestir(kap, k, plan, goster, sureler) {
  const D = { n: 0, i: 0, t: 0, butce: 1, deneme: 0, w: 0, h: 0 };
  const adim = () => {
    clearTimeout(D.t);
    if (!kap.isConnected) return;
    if (goster(D.i) === false && D.deneme < 4) { D.deneme++; D.butce *= 0.95; return yerlestir(); }
    // kumandayla sayfa çevrildiyse kendiliğinden dönme bir süre bekler (TV ikinci aşama)
    const elle = Math.max(0, (D.elle || 0) - Date.now());
    if (D.n > 1) D.t = setTimeout(() => { D.i = (D.i + 1) % D.n; adim(); }, elle || sureler()[D.i] || TV_SAYFA_MS.en_az);
  };
  if (k) k._sayfa = { sayi: () => D.n, simdi: () => D.i,             // kumanda: sayfa çevirme
    git: (yon) => { if (D.n <= 1) return false; D.i = (D.i + yon + D.n) % D.n; D.elle = Date.now() + TV_KUMANDA_BEKLE_MS; adim(); return true; } };
  const yerlestir = () => {
    if (!kap.isConnected) return 0;
    D.w = kap.clientWidth; D.h = kap.clientHeight;
    D.n = plan(Math.floor(D.w * D.butce), Math.floor(D.h * D.butce));
    D.i = Math.min(D.i, Math.max(0, D.n - 1));
    adim();
    const s = sureler();
    return D.n > 1 ? s.reduce((a, b) => a + b, 0) : 0;
  };
  let bekleT = 0;
  const ro = window.ResizeObserver ? new ResizeObserver(() => {
    if (Math.abs(kap.clientWidth - D.w) < 4 && Math.abs(kap.clientHeight - D.h) < 4) return;
    clearTimeout(bekleT); bekleT = setTimeout(() => { D.butce = 1; D.deneme = 0; yerlestir(); }, 150);
  }) : null;
  const yeniden = () => { D.deneme = 0; yerlestir(); };
  P.yenidenOlc.add(yeniden);
  P.temizle.push(() => { clearTimeout(D.t); clearTimeout(bekleT); if (ro) ro.disconnect(); P.yenidenOlc.delete(yeniden); });
  const sure = yerlestir();
  if (ro) ro.observe(kap);
  if (k) k._sure = sure;
  return sure;
}
function cizTablo(ic, o, k) {                     // sütunlar içeriğe göre, hücreler sarılır, gerekirse küçülür ve sayfalanır (tvTabloPlani)
  const kap = el('div', 'tablo-kap'), alan = el('div', 'tablo-alan'), t = { sutunlar: o.sutunlar, satirlar: o.satirlar };
  kap.append(alan); ic.append(kap); ic.style.alignItems = 'stretch';
  const serit = sayfaSeridi(kap), sayisal = tvSayisalSutunlar(t);
  let pl = null;
  const plan = (W, H) => { pl = tvTabloPlani(t, W, H, olcucu()); return pl.sayfalar.length; };
  const sureler = () => (pl ? pl.sayfalar.map((s) => tvSayfaSuresi(s.satirlar.length * s.sutunlar.length)) : []);
  const goster = (i) => {
    const s = pl.sayfalar[i], tb = el('table', 'tv'), cg = el('colgroup'), bas = el('thead'), tr = el('tr'), gov = el('tbody');
    const anahtar = pl.sutunGrubu > 1 && s.sutunlar[0] === 0;
    tb.style.fontSize = pl.yazi + 'px'; tb.style.setProperty('--tb', pl.baslikYazi + 'px');
    tb.style.width = s.genislik.reduce((a, b) => a + Math.floor(b * 10) / 10, 0) + 'px';
    s.sutunlar.forEach((j, x) => {
      const c = el('col'); c.style.width = Math.floor(s.genislik[x] * 10) / 10 + 'px'; cg.append(c);
      tr.append(el('th', [sayisal[j] && 'sayi', anahtar && x === 0 && 'anahtar'].filter(Boolean).join(' ') || null, o.sutunlar[j]));
    });
    bas.append(tr);
    for (const r of s.satirlar) {
      const satir = el('tr', r % 2 ? 'cift' : null);
      s.sutunlar.forEach((j, x) => satir.append(el('td', [sayisal[j] && 'sayi', anahtar && x === 0 && 'anahtar'].filter(Boolean).join(' ') || null,
        o.satirlar[r][j] == null ? '' : String(o.satirlar[r][j]))));
      gov.append(satir);
    }
    tb.append(cg, bas, gov);
    alan.textContent = ''; alan.append(tb);
    const ek = [];
    if (pl.sutunGrubu > 1) ek.push('sütunlar ' + (s.grup + 1) + '/' + pl.sutunGrubu);
    if (s.satirlar.length && s.satirlar.length < o.satirlar.length) ek.push('satır ' + (s.satirlar[0] + 1) + '–' + (s.satirlar[s.satirlar.length - 1] + 1) + ' / ' + o.satirlar.length);
    serit(i, pl.sayfalar.length, ek.join(' · '));
    return tb.offsetWidth <= alan.clientWidth + 1 && alan.scrollHeight <= alan.clientHeight + 1;
  };
  const basla = async () => { await yazilarHazir(); sayfaliYerlestir(kap, k, plan, goster, sureler); };
  if (k) k._sonra = basla; else basla();
  const ek = [];                                   // yalnız gerçekten kırpılan içerik varsa ("tamamı konsolda")
  if (o.toplam > o.satirlar.length) ek.push('ilk ' + o.satirlar.length + ' / ' + o.toplam + ' satır');
  if (o.sutun_toplam > o.sutunlar.length) ek.push('ilk ' + o.sutunlar.length + ' / ' + o.sutun_toplam + ' sütun');
  if (o.kirpik > 0) ek.push(o.kirpik + ' hücre kısaltıldı');
  return ek.length ? ek.join(', ') + '; tamamı konsolda' : '';
}
function cizGrafik(ic, o, k) {                     // ölçü bilinince çizilir (k._sonra): 1 birim = 1 CSS pikseli, yazı her boyda okunaklı
  const kap = el('div', 'grafik-kap'), s = svg('svg', { preserveAspectRatio: 'xMidYMid meet' });
  const seriler = o.seriler.map((x, i) => ({ ...x, renk: GRAFIK_RENK[i % GRAFIK_RENK.length] }));
  kap.append(s);
  if (seriler.length > 1 || o.birim) {
    const go = el('div', 'gosterge');
    for (const se of seriler.length > 1 ? seriler : []) { const x = el('span'), i = el('i'); i.style.background = se.renk; x.append(i, se.ad); go.append(x); }
    if (o.birim && o.grafik !== 'pasta' && o.grafik !== 'halka') go.append(el('span', null, 'birim: ' + o.birim));
    if (go.childNodes.length) kap.append(go);
  }
  ic.append(kap);
  const ciz = () => {                              // boyut değişince (yanına onay kartı gelince) yeniden çizilir, ölçekle küçülmez
    // küçük hücrede (2x2, bir büyük + iki küçük) gerçek ölçüyle çizilir: alt sınır ölçüden büyükse "meet" çizimi küçültüp ortalıyordu
    const r = s.getBoundingClientRect(), W = Math.max(200, Math.round(r.width || 640)), H = Math.max(90, Math.round(r.height || 300));
    if (Math.abs(W - (s._w || 0)) < 4 && Math.abs(H - (s._h || 0)) < 4) return;
    s._w = W; s._h = H; s.textContent = '';
    s.setAttribute('viewBox', `0 0 ${W} ${H}`);
    grafikCiz(s, o, seriler, W, H);
  };
  const basla = () => {
    const go = kap.querySelector('.gosterge');    // çok seri: gösterge grafiğin üçte birinden fazlasını kaplamasın (küçülür, sarılır; kesilmez)
    if (go && go.offsetHeight > kap.clientHeight * 0.3) go.classList.add('sik');
    ciz();
    if (window.ResizeObserver) { const ro = new ResizeObserver(() => ciz()); ro.observe(s); P.temizle.push(() => ro.disconnect()); }
  };
  if (k) k._sonra = basla; else basla();
}
function grafikCiz(s, o, seriler, W, H) {
  const yazi = (x, y, t, oz = {}) => { const e = svg('text', { x, y, fill: '#A9B1CC', 'font-size': 14, 'font-family': 'Inter, system-ui, sans-serif', ...oz }); e.textContent = t; s.append(e); return e; };
  const birim = o.birim ? ' ' + o.birim : '', et = o.etiketler;
  const olc = olcucu(), gw = (t, px) => (olc(t, false) * px) / 100;
  const sigdir = (t, px, gen) => {                 // yazı genişliğe sığmazsa görünür "…" ile kısalır (sessizce kesilmez; tuvalle ölçülür)
    if (gw(t, px) <= gen) return t;
    let m = t;
    while (m.length > 1 && gw(m + '…', px) > gen) m = m.slice(0, -1);
    return m.trimEnd() + '…';
  };
  if (o.grafik === 'pasta' || o.grafik === 'halka') {
    const r = Math.min(H / 2 - 8, W * 0.22), cx = r + 12, cy = H / 2, lx = cx + r + 28, lw = W - lx - 6;
    // Gösterge sığana dek küçülür ve iki sütuna geçer; yine sığmayan en küçük dilimler "Diğer (n)" olur (pasta da aynı dilimlerle çizilir)
    let fs = 16, sut = 1, sat = 0, sigan = 0;
    for (const [f, s2] of [[16, 1], [14, 1], [13, 1], [14, 2], [12, 2]]) {
      if (s2 === 2 && lw < 300) continue;
      fs = f; sut = s2; sat = Math.round(f * 1.75); sigan = Math.max(1, Math.floor((H - 12) / sat)) * s2;
      if (seriler[0].veri.length <= sigan) break;
    }
    let dilim = seriler[0].veri.map((v, i) => ({ ad: String(et[i] ?? i + 1), v, renk: GRAFIK_RENK[i % GRAFIK_RENK.length] }));
    if (dilim.length > sigan) {
      const sirali = dilim.slice().sort((a, b) => b.v - a.v), kalan = sirali.slice(sigan - 1);
      dilim = dilim.filter((x) => !kalan.includes(x)).concat([{ ad: 'Diğer (' + kalan.length + ')', v: kalan.reduce((a, x) => a + x.v, 0), renk: '#68708F' }]);
    }
    const top = dilim.reduce((a, x) => a + Math.max(0, x.v), 0) || 1, sw = lw / sut;
    let a0 = -Math.PI / 2;
    dilim.forEach((x, i) => {
      const a1 = a0 + (Math.max(0, x.v) / top) * Math.PI * 2;
      const d = dilim.length === 1 ? `M ${cx - r} ${cy} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0`
        : `M ${cx} ${cy} L ${cx + r * Math.cos(a0)} ${cy + r * Math.sin(a0)} A ${r} ${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${cx + r * Math.cos(a1)} ${cy + r * Math.sin(a1)} Z`;
      s.append(svg('path', { d, fill: x.renk, stroke: '#0D1122', 'stroke-width': 2 }));
      const satirNo = i % Math.ceil(dilim.length / sut), sx = lx + Math.floor(i / Math.ceil(dilim.length / sut)) * sw, ly = 8 + sat * (satirNo + 0.75);
      const deger = `  ${tvKisaSayi(x.v)}${birim}  %${Math.round((x.v / top) * 100)}`;
      s.append(svg('rect', { x: sx, y: ly - fs * 0.8, width: fs * 0.85, height: fs * 0.85, fill: x.renk, rx: 3 }));
      yazi(sx + fs * 1.35, ly, sigdir(x.ad, fs, sw - fs * 1.35 - gw(deger, fs) - 10) + deger, { fill: '#EEF2FB', 'font-size': fs });
      a0 = a1;
    });
    if (o.grafik === 'halka') s.append(svg('circle', { cx, cy, r: r * 0.52, fill: '#0D1122' }));
    return;
  }
  const { alt, ust, adim } = tvGrafikOlcek(seriler), sol = 52, sag = W - 10, tepe = 22, taban = H - 26;
  const Y = (v) => taban - ((v - alt) / (ust - alt || 1)) * (taban - tepe), n = Math.max(1, et.length || seriler[0].veri.length), bw = (sag - sol) / n;
  // küçük hücrede eksen yazıları üst üste binmesin: aralık 20 px'ten azsa yazı birer atlanır (çizgiler kalır)
  const yAtla = Math.max(1, Math.ceil(20 / Math.max(1, Math.abs(Y(alt) - Y(alt + adim)))));
  for (let v = alt, x = 0; v <= ust + adim / 2; v += adim, x++) { s.append(svg('line', { x1: sol, x2: sag, y1: Y(v), y2: Y(v), stroke: 'rgba(0,212,255,.14)' })); if (x % yAtla === 0) yazi(sol - 8, Y(v) + 5, tvKisaSayi(Math.round(v * 1e6) / 1e6), { 'text-anchor': 'end' }); }
  const atla = Math.ceil(n / Math.max(3, Math.floor((sag - sol) / 64)));
  et.forEach((e, i) => { if (i % atla === 0) yazi(sol + bw * (i + 0.5), taban + 19, sigdir(String(e), 14, bw * atla - 6), { 'text-anchor': 'middle' }); });
  if (o.grafik === 'cizgi' || o.grafik === 'alan') {
    const sonlar = [];                             // serilerin son değer yazıları: üst üste binmesin diye sonra, aralıklı yerleşir
    for (const se of seriler) {
      const nok = se.veri.map((v, i) => [sol + bw * (i + 0.5), Y(v)]);
      if (o.grafik === 'alan') s.append(svg('path', { d: `M ${nok[0][0]} ${Y(Math.max(alt, 0))} ` + nok.map((q) => `L ${q[0]} ${q[1]}`).join(' ') + ` L ${nok[nok.length - 1][0]} ${Y(Math.max(alt, 0))} Z`, fill: se.renk, opacity: 0.18 }));
      s.append(svg('path', { d: nok.map((q, i) => (i ? 'L' : 'M') + ` ${q[0]} ${q[1]}`).join(' '), fill: 'none', stroke: se.renk, 'stroke-width': 3, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
      if (n <= 24) nok.forEach((q) => s.append(svg('circle', { cx: q[0], cy: q[1], r: 4, fill: se.renk })));
      if (n <= 12) { const son = nok[nok.length - 1]; sonlar.push({ x: son[0], y: son[1] + 5, t: tvKisaSayi(se.veri[se.veri.length - 1]), renk: se.renk }); }
    }
    sonlar.sort((p, q) => p.y - q.y);
    for (let i = 1; i < sonlar.length; i++) sonlar[i].y = Math.max(sonlar[i].y, sonlar[i - 1].y + 16);
    const tasma = sonlar.length ? sonlar[sonlar.length - 1].y - (taban - 2) : 0;
    for (const l of sonlar) {                      // son noktanın sağında yer varsa sağına, yoksa soluna (serinin renginde)
      const sagda = sag + 8 - l.x >= 12 + gw(l.t, 14);
      yazi(sagda ? l.x + 9 : l.x - 9, Math.max(14, tasma > 0 ? l.y - tasma : l.y), l.t, { 'text-anchor': sagda ? 'start' : 'end', fill: sonlar.length > 1 ? l.renk : '#EEF2FB', 'font-size': 14 });
    }
  } else {
    const gw = bw * 0.68, tekG = gw / seriler.length;
    seriler.forEach((se, si) => se.veri.forEach((v, i) => {
      const x = sol + bw * i + (bw - gw) / 2 + tekG * si, y = Math.min(Y(v), Y(0)), h = Math.max(1, Math.abs(Y(v) - Y(0)));
      s.append(svg('rect', { x, y, width: Math.max(1, tekG - 3), height: h, fill: se.renk, rx: 3 }));
      if (n * seriler.length <= 12 && tekG >= 28) yazi(x + (tekG - 3) / 2, y - 7, tvKisaSayi(v), { 'text-anchor': 'middle', fill: '#EEF2FB', 'font-size': 15 });
    }));
  }
  s.append(svg('line', { x1: sol, x2: sag, y1: Y(Math.max(alt, 0)), y2: Y(Math.max(alt, 0)), stroke: 'rgba(238,242,251,.35)' }));
}
// Formül süzgeci (pencere.js ve tv.js'te AYNI metin; sınama: pencere_arac.test.mjs). latex2mathml \text{} içindeki HTML'i çözüp ham
// yazabiliyor. Bu yüzden belgedeki HER öğe MathML ad alanında, HER öznitelik bu listede olmalı; `form` yalnız <mo>'da anlamlıdır (HTML
// form bağı değil). Uymayan formül hiç çizilmez, ham LaTeX olarak yazılır.
const MATHML_AD = 'http://www.w3.org/1998/Math/MathML';
const MATHML_OZ = new Set(('xmlns display displaystyle scriptlevel mathvariant mathcolor mathbackground mathsize stretchy symmetric fence separator ' +
  'form lspace rspace minsize maxsize movablelimits accent accentunder linethickness columnalign rowalign columnspacing rowspacing columnlines ' +
  'rowlines notation width height depth voffset linebreak largeop side').split(' '));
function mathmlUygun(ogeler) {                          // ogeler: ayrıştırılan belgedeki bütün öğeler (html, head, body dışında)
  return ogeler.length > 0 && ogeler[0].localName === 'math' && ogeler.every((d) => d.namespaceURI === MATHML_AD &&
    [...d.attributes].every((a) => MATHML_OZ.has(a.name) && (a.name !== 'form' || (d.localName === 'mo' && /^(?:prefix|infix|postfix)$/.test(a.value)))));
}
function mathmlDugum(metin) {                           // temiz <math> öğesi ya da null (ham LaTeX yazılır)
  const belge = new DOMParser().parseFromString(String(metin || ''), 'text/html'), kabuk = [belge.documentElement, belge.head, belge.body];
  const ogeler = [...belge.querySelectorAll('*')].filter((d) => !kabuk.includes(d));
  if (!mathmlUygun(ogeler)) return null;
  const m = document.importNode(ogeler[0], true); m.setAttribute('display', 'block');
  return m;
}
function cizFormul(ic, o, k) {
  const kap = el('div', 'formul-kap');
  for (const f of o.formuller) {
    const m = f.mathml ? mathmlDugum(f.mathml) : null;
    if (m) kap.append(m);
    if (f.latex) kap.append(el('div', 'ham', f.latex));
    else if (!m) kap.append(el('div', 'ham', '(boş formül)'));
  }
  ic.append(kap);
  const sigdir = () => {                         // uzun formül taşmasın: yazı kademeli küçülür, en sonda bütünüyle ölçeklenir
    const W = ic.clientWidth - 32, H = ic.clientHeight - 24;
    kap.style.transform = '';
    for (const px of k && k.closest('.n1') ? [34, 30, 26, 22, 19, 16] : [28, 24, 21, 18, 16]) {
      kap.style.setProperty('--fm', px + 'px');
      if (kap.scrollWidth <= W + 1 && kap.scrollHeight <= H + 1) return;
    }
    const o2 = Math.min(W / kap.scrollWidth, H / kap.scrollHeight);
    if (o2 < 1) kap.style.transform = 'scale(' + Math.max(0.4, o2).toFixed(3) + ')';
  };
  if (k) k._sonra = sigdir; else sigdir();
}
function cizMetin(ic, o, k) {                     // not: sığmazsa yazı küçülür (15 px'e dek), yine sığmazsa sayfalanır
  // Sayfalama tarayıcının sütun akışıyla (column-width = sayfa genişliği, sabit yükseklik): paragraf satır düzeyinde bölünür,
  // başlık sayfa sonunda yalnız kalmaz (break-after: avoid); sayfa i, akış i sayfa genişliği sola kaydırılarak gösterilir.
  const kap = el('div', 'metin-kap'), alan = el('div', 'metin-tv'), akis = el('div', 'metin-akis'), ARA = 48;
  for (const b of tvMetinBloklari(o.metin)) {
    if (b.tur === 'ul' || b.tur === 'ol') { const l = el(b.tur); for (const x of b.ogeler) l.append(el('li', null, x)); akis.append(l); }
    else if (b.tur === 'kod') { const p = el('pre'); p.textContent = b.metin; akis.append(p); }
    else akis.append(el(b.tur === 'alinti' ? 'blockquote' : b.tur, null, b.metin));
  }
  alan.append(akis); kap.append(alan); ic.append(kap); ic.style.alignItems = 'stretch';
  const serit = sayfaSeridi(kap), Y = TV_METIN.yazilar, harf = String(o.metin || '').length;
  let n = 1, gen = 0;
  const say = (f, W, H) => {
    Object.assign(akis.style, { fontSize: f + 'px', width: W + 'px', height: H + 'px', columnWidth: W + 'px', transform: '' });
    return Math.max(1, Math.round((akis.scrollWidth + ARA) / (W + ARA)));
  };
  const plan = (W, H) => {
    serit(0, 1); gen = W;
    for (const f of Y) if (say(f, W, H) === 1) return (n = 1);
    const Hs = H - TV_TABLO.sayfaSeridi, en = say(Y[Y.length - 1], W, Hs);
    for (const f of Y) if ((n = say(f, W, Hs)) <= en) return n;
    return n;
  };
  const sureler = () => Array.from({ length: n }, () => tvSayfaSuresi(0, harf / n));
  const goster = (i) => { akis.style.transform = i ? 'translateX(' + -i * (gen + ARA) + 'px)' : ''; serit(i, n); return true; };
  const basla = async () => { await yazilarHazir(); sayfaliYerlestir(kap, k, plan, goster, sureler); };
  if (k) k._sonra = basla; else basla();
  return o.kirpik ? 'metnin devamı konsolda' : '';
}
const CIZ = { yok: cizYok, gorsel: cizGorsel, video: cizVideo, ses: cizSes, tablo: cizTablo, grafik: cizGrafik, formul: cizFormul, metin: cizMetin };

// ---------- kumanda (TV ikinci aşama, 2026-12-02): seçim, tam ekran, yakınlaştırma, sayfa çevirme, kapatma ----------
const TV_KUMANDA_BEKLE_MS = 60000;                  // son tuştan sonra sahneler/sayfalar bu kadar kendiliğinden dönmez
const KM = { secili: 0, tam: null, d: { z: 1, x: 0, y: 0 }, kutular: [], ogeler: [], son: 0, etkilesim: false, kapatId: '', kapatT: 0,
  cerceveT: 0, ipucuT: 0 };
function panoAcikMi() { return $('pano').classList.contains('var') && !GR.acik(); }
function secimCiz() {                               // seçili pencerenin belirgin çerçevesi (yalnız kumanda kullanılınca)
  KM.secili = Math.min(KM.secili, Math.max(0, KM.kutular.length - 1));
  KM.kutular.forEach((k, i) => k.classList.toggle('secili', KM.etkilesim && !KM.tam && KM.kutular.length > 1 && i === KM.secili));
  KM.kutular.forEach((k, i) => k.classList.toggle('kapatilacak', !!KM.kapatId && i === KM.secili));
}
function ipucuGoster() {
  const o = KM.tam || KM.ogeler[KM.secili] || {};
  const k = KM.kutular[0];
  $('kumandaIpucu').textContent = tvIpucuMetni({ tam: !!KM.tam, tur: o.tur, z: KM.d.z, sayfali: !!(k && k._sayfa && k._sayfa.sayi() > 1),
    sahne: P.sahneler.length, kapatOnay: !!KM.kapatId });
  $('kumandaIpucu').classList.add('var'); clearTimeout(KM.ipucuT);
  KM.ipucuT = setTimeout(() => $('kumandaIpucu').classList.remove('var'), 5000);
}
function ipucuGizle() { clearTimeout(KM.ipucuT); $('kumandaIpucu').classList.remove('var'); }
function etkilesim() {
  KM.son = Date.now(); KM.etkilesim = true; clearTimeout(KM.cerceveT);
  KM.cerceveT = setTimeout(() => { KM.etkilesim = false; secimCiz(); }, 20000);   // 20 sn dokunulmazsa çerçeve söner (seçim kalır)
}
function yakinlikUygula() {
  const k = KM.kutular[0], img = k && k.querySelector('.oge-icerik img');
  if (img) { img.style.transform = tvYakinlikCss(KM.d); img.style.transition = 'transform .35s ease'; img.parentElement.style.overflow = 'hidden'; }
}
function tamEkran(o) {                              // seçili pencere tam ekran (tek öğelik sahne; medya tek başına zaten tamdır)
  if (!o) return;
  KM.d = { z: 1, x: 0, y: 0 };
  if (KM.ogeler.length === 1) { KM.tam = o; secimCiz(); return; }
  panoSahneCiz({ duzen: 'tek', ogeler: [o], tur: tvMedyaMi(o) ? 'medya' : 'izgara' }, P.sira);
  KM.tam = o; P.anahtar = 'tam:' + o.id;
}
function tamdanCik() {
  const id = KM.tam && KM.tam.id;
  const s = P.sahneler[P.sira];
  KM.tam = null; KM.d = { z: 1, x: 0, y: 0 };
  if (s && s.ogeler.length === 1 && s.ogeler[0].id === id) { yakinlikUygula(); secimCiz(); return; }   // tek öğe: yeniden çizilmez
  if (s) { panoSahneCiz(s, P.sira); P.anahtar = tvSahneAnahtari(s); KM.secili = Math.max(0, s.ogeler.findIndex((x) => x.id === id)); secimCiz(); }
}
function sahneDegistir(yon) {
  if (P.sahneler.length < 2) return false;
  KM.secili = 0;
  panoSahne((P.sira + yon + P.sahneler.length) % P.sahneler.length);
  return true;
}
function medyaTus(ad) {
  const m = P.medya;
  if (!m) return false;
  if (ad === 'oynat') { if (m.paused) { const p = m.play(); if (p && p.catch) p.catch(() => {}); } else m.pause(); return true; }
  const fark = ad === 'sag' || ad === 'ileri_sar' ? 10 : ad === 'sol' || ad === 'geri_sar' ? -10 : 0;
  if (fark && Number.isFinite(m.duration)) { m.currentTime = Math.max(0, Math.min(m.duration - 0.5, m.currentTime + fark)); return true; }
  return false;
}
function komsuTam(yon) {                            // tam ekranda sol/sağ: kümedeki bir sonraki/önceki pencere tam ekran
  const l = P.ogeler, i = l.findIndex((x) => KM.tam && x.id === KM.tam.id);
  if (l.length < 2 || i < 0) return;
  const o = l[(i + yon + l.length) % l.length];
  const si = P.sahneler.findIndex((s) => s.ogeler.some((x) => x.id === o.id));
  if (si >= 0) P.sira = si;
  KM.ogeler = []; tamEkran(o);
}
function panoTus(ad) {                              // true: tuş kullanıldı
  etkilesim();
  if (ad !== 'geri') { KM.kapatId = ''; clearTimeout(KM.kapatT); }
  const o = KM.tam;
  if (o) {                                          // tam ekran
    const k = KM.kutular[0];
    if (ad === 'sec') { tamdanCik(); ipucuGoster(); return true; }
    if (ad === 'geri') { if (KM.d.z > 1) { KM.d = tvYakinlik(KM.d, 'sifir'); yakinlikUygula(); } else tamdanCik(); ipucuGoster(); return true; }
    if (o.tur === 'gorsel') {
      if (ad === 'ileri_sar' || (ad === 'yukari' && KM.d.z === 1)) KM.d = tvYakinlik(KM.d, 'yakin');
      else if (ad === 'geri_sar') KM.d = tvYakinlik(KM.d, 'uzak');
      else if (KM.d.z > 1) KM.d = tvYakinlik(KM.d, ad);
      else if (ad === 'sol' || ad === 'sag') { komsuTam(ad === 'sag' ? 1 : -1); ipucuGoster(); return true; }
      yakinlikUygula(); ipucuGoster(); return true;
    }
    if (o.tur === 'video' || o.tur === 'ses') { medyaTus(ad); ipucuGoster(); return true; }
    if (k && k._sayfa && k._sayfa.sayi() > 1 && ['yukari', 'asagi', 'sol', 'sag', 'ileri_sar', 'geri_sar'].includes(ad)) {
      k._sayfa.git(ad === 'asagi' || ad === 'sag' || ad === 'ileri_sar' ? 1 : -1); ipucuGoster(); return true;
    }
    if (ad === 'sol' || ad === 'sag') { komsuTam(ad === 'sag' ? 1 : -1); ipucuGoster(); return true; }
    ipucuGoster(); return true;
  }
  const secili = KM.ogeler[KM.secili];             // pano görünümü
  if (ad === 'sec') { tamEkran(secili); ipucuGoster(); return true; }
  if (ad === 'geri') {
    if (!secili) return false;
    if (KM.kapatId !== secili.id) {                 // ilk basış: uyarı; 3 sn içinde ikinci basış kapatır (yanlışlıkla kapanmasın)
      KM.kapatId = secili.id; clearTimeout(KM.kapatT);
      KM.kapatT = setTimeout(() => { KM.kapatId = ''; secimCiz(); }, 3000);
      secimCiz(); ipucuGoster(); return true;
    }
    KM.kapatId = ''; clearTimeout(KM.kapatT);
    panele({ t: 'tv_pencere_kapat', id: secili.id });   // konsolda da kapanır; panel yeni kümeyi yollar
    if (KM.kutular[KM.secili]) KM.kutular[KM.secili].classList.add('kapaniyor');
    $('kumandaIpucu').textContent = tvIpucuMetni({ kapandi: true });
    $('kumandaIpucu').classList.add('var'); clearTimeout(KM.ipucuT);
    KM.ipucuT = setTimeout(() => $('kumandaIpucu').classList.remove('var'), 2500);
    return true;
  }
  if (ad === 'ileri_sar' || ad === 'geri_sar') { sahneDegistir(ad === 'ileri_sar' ? 1 : -1); ipucuGoster(); return true; }
  if (ad === 'oynat') return medyaTus(ad);
  if (['yukari', 'asagi', 'sol', 'sag'].includes(ad)) {
    const kutular = KM.kutular.map((x) => { const r = x.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; });
    const j = tvYonSec(kutular, KM.secili, ad);
    if (j >= 0) KM.secili = j;
    else if ((ad === 'sol' || ad === 'sag') && sahneDegistir(ad === 'sag' ? 1 : -1)) { ipucuGoster(); return true; }
    else if (KM.ogeler.length === 1 && tvMedyaMi(KM.ogeler[0])) medyaTus(ad);
    secimCiz(); ipucuGoster(); return true;
  }
  return false;
}
function panoKis(kis) { if (P.medya) { try { P.medya.volume = kis ? 0.25 : 1; } catch {} } }   // Maestro konuşurken video/ses kısılır
// Altyazı yalnız televizyon konuşmanın tarafıyken çıkar (2026-12-07, patronun kararı): ses ucu ya da dinleme buradaysa. Konuşma
// konsolda / Ana PC'de sürerken televizyon yalnız çekirdeğin durumunu yansıtır; söz ve yanıt metni yazılmaz.
function tvKonusmaBurada() { return !$('sesBurada').hidden || !!(D.uc && D.uc.ben); }
function sesUcuGoster(o) { $('sesBurada').hidden = !(o && o.hedef === 'televizyon'); basSigdir(); }
// ---------- dinleme (etkin uç, 2026-12-02 gece): panelin etkin ucu + uygulamanın yerli dinleme durumu ----------
const D = { uc: null, yerli: null, canliT: 0 };
function dinlemeGoster() {
  const r = tvDinlemeRozeti(D.uc, D.yerli), e = $('dinleme');
  e.hidden = !r;
  if (r) {
    e.dataset.d = r.d;
    if ($('dinlemeYazi').textContent !== r.yazi) $('dinlemeYazi').textContent = r.yazi;
    if ($('dinlemeIpucu').textContent !== (r.ipucu || '')) $('dinlemeIpucu').textContent = r.ipucu || '';
    e.style.setProperty('--duzey', String(r.duzey || 0));     // basılıyken düzey çubuğu
  }
  // Fire OS mikrofon kayıttayken sağ üstte kendi simgesini gösterir: saat için yer açılır
  const mik = tvMikrofonAcik(D.uc, D.yerli);
  if (document.body.classList.contains('mik-acik') !== mik) document.body.classList.toggle('mik-acik', mik);
  // çekirdek: dinlerken "dinliyor/duyuyor" (konuşurken ve düşünürken o durumlar önceliklidir)
  if (!calan && !T.mesgul && r && D.uc && D.uc.ben) K.mod = r.d === 'duyuyor' ? 'duyuyor' : 'bos';   // bas-konuş: yalnız basılıyken
  else if (!calan && !T.mesgul && (K.mod === 'dinliyor' || K.mod === 'duyuyor')) K.mod = 'bos';
  basSigdir();
}
window.maestroTvDinleme = (o) => {                   // uygulama çağırır (yerli dinleme): durum ve canlı döküm
  if (!o || typeof o !== 'object') return;
  const neden = String(o.neden || '');
  D.yerli = { durum: String(o.durum || ''), neden, neden_metni: String(o.neden_metni || ''), duzey: typeof o.duzey === 'number' ? o.duzey : null };
  // parti modu (2026-12-07): kumandanın mikrofon tuşuna basılınca müzik ve ekolayzer hemen kapanır (söz müzikle karışmasın)
  if (o.durum === 'duyuyor' || o.durum === 'anliyor') window.dispatchEvent(new CustomEvent('maestro-parti', { detail: { acik: false, neden: 'kumanda' } }));
  const m = typeof o.metin === 'string' ? o.metin.replace(/\s+/g, ' ').trim() : '';
  if (m && (o.durum === 'duyuyor' || o.durum === 'anliyor')) {     // canlı altyazı: "SİZ …" (tur başlayınca panelin sözü yazılır)
    duyulan(m); clearTimeout(D.canliT); D.canliT = setTimeout(() => { if (!T.mesgul) duyulan(''); }, 8000);
  }
  if (/^(not|red):/.test(neden)) {                   // uygulamanın kısa notu (panelin reddi, söz gönderilemedi…)
    uyari(String(o.neden_metni || neden.slice(4)).slice(0, 160), neden.startsWith('red:'));
    clearTimeout(D.uyariT); D.uyariT = setTimeout(() => uyari(''), 6000);
  }
  dinlemeGoster();
};

// ---------- olaylar ----------
function olay(o) {
  if (o.genel) genelAl(o.genel);
  if (o.t !== 'kart_esitle' && o.t !== 'masa_kapi') T.sonOlay = Date.now();
  switch (o.t) {
    case 'gecmis': T.mesgul = !!o.mesgul; break;
    case 'masa_surum': surumDenetle(o); break;   // panel güncellendi: uygun anda yenilen (Y3)
    case 'kart_esitle': kartEsitle(o.kartlar); break;   // panelin bekleyen kart listesi (2026-12-02 gece): listede olmayan kalkar
    case 'masa_durum': T.ad = String(o.ad || ''); T.adTam = T.ad || 'televizyon'; basSigdir(); break;
    case 'kullanici':
      T.yanit = ''; T.mesgul = true; ekran('');   // yeni tur gösterimi kapatmaz (2026-12-02 gece: konsoldaki pencereler gibi)
      if (tvKonusmaBurada()) duyulan(o.metin, tvGirisYazi(o.giris)); else duyulan('');
      soylenen(''); K.mod = 'dusunuyor'; cekirdekOlay('soz');
      break;
    case 'masa_ses_ucu': sesUcuGoster(o); break;
    case 'masa_etkin_uc': D.uc = o; dinlemeGoster(); break;   // dinleme nerede (etkin uç, 2026-12-02 gece)
    case 'parti': partiOlay(o); break;              // parti modu (2026-12-07): müzik + ekolayzer (parti.js)
    case 'masa_ses_kes': sesiKes(); break;          // başka cihazda "dur" denildi (mikrofon kapısı, 2026-12-02)
    case 'masa_gosterim': panoGuncelle(o); break;   // kümenin tamamı ve yerleşimi (tam:true)
    case 'masa_gosterim_kapat': panoKapat(o.hepsi ? null : String(o.id || '')); break;
    case 'tv_pano': GR.olay(o); kumandaBildir(); break;   // TV ikinci aşama: Grafana panosu (aç/kapat/döndür)
    case 'tv_nobet':                                  // TV ikinci aşama: nöbet kipi (Nöbetçi görünümü; açık Grafana panosu kapanır)
      if (o.durum && o.durum !== 'kapali' && GR.acik()) GR.tus('geri');
      NOBET.olay(o); break;
    case 'tv_nobet_kare': NOBET.piKare(o.kare); break;   // kamera Pi'deyken köşe önizlemesi panelden gelir (2026-12-06)
    case 'kendiliginden': T.yanit = ''; T.mesgul = true; K.mod = 'dusunuyor'; break;
    case 'dusunuyor': T.mesgul = true; if (!calan) K.mod = 'dusunuyor'; break;
    case 'delta': {
      const ilk = !T.yanit.trim() && String(o.metin || '').trim();
      T.yanit = (T.yanit + String(o.metin || '')).slice(-4000);
      if (tvKonusmaBurada()) soylenen(tvOneriSil(T.yanit), o.karakter === 'sensei' ? 'sensei' : '');
      if (ilk) cekirdekOlay('yanit');
      break;
    }
    case 'ara_soz': if (tvKonusmaBurada()) soylenen(o.metin); break;
    case 'masa_soylendi': if (o.metin && tvKonusmaBurada()) soylenen(o.metin); break;
    case 'bitti':
      T.mesgul = false; cekirdekOlay(o.hata ? 'hata' : 'tamam');
      if (!calan && !kuyruk.length) { K.mod = 'bos'; soluklastir(); }
      break;
    case 'hata': soylenen(o.metin, 'hata'); cekirdekOlay('hata'); break;
    case 'ses': T.bekleyenSes = o; break;
    case 'onay': case 'masa_posta':
      if (o.t === 'masa_posta' && o.id && o.durum && o.durum !== 'bekliyor') kartKapat(o.id, { metin: o.durum === 'gonderildi' ? 'Gönderildi' : 'Kapandı', ret: false });
      else kartEkle(o);
      break;
    case 'onay_sonuc': kartKapat(o.id, tvSonucMetni(o)); break;
    case 'masa_ekran': ekran(o.metin); break;
    case 'oto': window.dispatchEvent(new CustomEvent('tema', { detail: o.acik ? 'kirmizi' : 'mavi' }));
      document.documentElement.dataset.tema = o.acik ? 'kirmizi' : 'mavi'; break;
    case 'sifirlandi': T.yanit = ''; soylenen(''); duyulan(''); ekran(''); break;   // gösterim konsoldaki gibi açık kalır
  }
  durumYenile();
}

function baglan() {
  let s;
  try { s = T.ws = new WebSocket(tvWsAdresi(document.baseURI)); } catch (e) { return yenidenBaglan(1006); }
  s.binaryType = 'arraybuffer';
  // bağlanınca "ses burada" göstergesi varsayılan olarak gizli: panel o anki ses ucunu hemen yollar (2026-12-02 sınaması H1)
  s.onopen = () => { T.acildi = true; T.deneme = 0; uyari(''); sesUcuGoster(null); durumYenile(); };
  s.onmessage = (e) => {
    if (typeof e.data !== 'string') { if (T.bekleyenSes) { T.bekleyenSes = null; sesEkle(e.data); } return; }
    try { olay(JSON.parse(e.data)); } catch (err) { console.error(err); }
  };
  s.onclose = (e) => { if (T.ws === s) { T.ws = null; T.acildi = false; durumYenile(); yenidenBaglan(e.code); } };
}
function yenidenBaglan(kod) {
  let biletHata = '';
  const d = kopru('durum');
  if (d) { try { biletHata = JSON.parse(d).bilet_hata || ''; } catch {} }
  if (T.deneme >= 1 || biletHata) uyari(tvKapanisMetni(kod, biletHata), !!biletHata);
  setTimeout(baglan, tvBekleme(T.deneme++));
}

// ---------- çekirdek: WebGL varsa app.js (three.js), yoksa 2B yedek ----------
function webglBilgisi() {
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl2') || c.getContext('webgl') || c.getContext('experimental-webgl');
    if (!gl) return { var: false };
    const d = gl.getExtension('WEBGL_debug_renderer_info');
    const b = { var: true, surum: String(gl.getParameter(gl.VERSION) || ''), cizici: String(d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER) || '') };
    const k = gl.getExtension('WEBGL_lose_context'); if (k) k.loseContext();
    return b;
  } catch (e) { return { var: false, hata: String(e && e.message || e).slice(0, 120) }; }
}
function cekirdek2B() {                             // WebGL yok: aynı durumları canvas ile (halkalar, nefes, ses düzeyi)
  const kap = $('sahne'), c = document.createElement('canvas'), g = c.getContext('2d');
  kap.prepend(c);
  const RENK = { bos: [0, 212, 255], dusunuyor: [124, 58, 237], konusuyor: [0, 212, 255], onay: [245, 158, 11], kopuk: [217, 119, 122] };
  let t0 = performance.now(), parlak = 0.4, renk = [0, 212, 255];
  function boyut() { const o = Math.min(devicePixelRatio || 1, 1.5); c.width = kap.clientWidth * o; c.height = kap.clientHeight * o; }
  new ResizeObserver(boyut).observe(kap); boyut();
  (function ciz(simdi) {
    requestAnimationFrame(ciz);
    const t = (simdi - t0) / 1000, w = c.width, h = c.height, cx = w / 2, cy = h / 2, R = Math.min(w, h) * 0.3;
    const k = !T.acildi ? 'kopuk' : K.onay > 0 && K.mod !== 'konusuyor' ? 'onay' : RENK[K.mod] ? K.mod : 'bos';
    const hedef = RENK[k];
    renk = renk.map((x, i) => x + (hedef[i] - x) * 0.06);
    const hiz = k === 'dusunuyor' ? 2.4 : k === 'konusuyor' ? 1.2 : 0.4;
    parlak += ((k === 'kopuk' ? 0.15 : 0.45 + K.seviye * 0.55 + (k === 'dusunuyor' ? 0.2 : 0)) - parlak) * 0.08;
    const [r, gg, b] = renk.map(Math.round), rgba = (a) => `rgba(${r},${gg},${b},${a})`;
    g.clearRect(0, 0, w, h);
    const nefes = 1 + Math.sin(t * (k === 'bos' ? 1.1 : 2.2)) * 0.04 + K.seviye * 0.18;
    const hale = g.createRadialGradient(cx, cy, 0, cx, cy, R * 1.9 * nefes);
    hale.addColorStop(0, rgba(0.55 * parlak)); hale.addColorStop(0.35, rgba(0.18 * parlak)); hale.addColorStop(1, rgba(0));
    g.fillStyle = hale; g.beginPath(); g.arc(cx, cy, R * 1.9 * nefes, 0, Math.PI * 2); g.fill();
    for (let i = 0; i < 3; i++) {                   // dönen yay halkaları
      const rr = R * (0.72 + i * 0.22) * nefes, bas = t * hiz * (i % 2 ? -1 : 1) * (0.6 + i * 0.25);
      g.strokeStyle = rgba(0.35 + parlak * 0.4 - i * 0.08); g.lineWidth = Math.max(1.5, R * 0.025 * (3 - i)); g.lineCap = 'round';
      for (let p = 0; p < 3; p++) { g.beginPath(); g.arc(cx, cy, rr, bas + p * 2.094, bas + p * 2.094 + 1.2 + i * 0.3); g.stroke(); }
    }
    const ic = g.createRadialGradient(cx, cy, 0, cx, cy, R * 0.5 * nefes);
    ic.addColorStop(0, 'rgba(255,255,255,' + (0.75 * parlak + 0.2) + ')'); ic.addColorStop(0.4, rgba(0.8 * parlak + 0.1)); ic.addColorStop(1, rgba(0));
    g.fillStyle = ic; g.beginPath(); g.arc(cx, cy, R * 0.5 * nefes, 0, Math.PI * 2); g.fill();
  })(performance.now());
}
async function cekirdekKur() {
  T.webgl = webglBilgisi();
  const zorla2B = /[?&]cekirdek=2b\b/i.test(location.search);
  if (T.webgl.var && !zorla2B) {
    try { await import('../app.js'); T.kip = '3B'; return; } catch (e) { T.webgl.hata = String(e && e.message || e).slice(0, 160); }
  }
  T.kip = '2B'; cekirdek2B();
}

// ---------- sayfa durumu: kare hızı ve yetenekler uygulamaya (merkezde bilgi.android.sayfa olarak okunur) ----------
function kareOlc(ms) {
  return new Promise((bitti) => {
    let n = 0; const bas = performance.now();
    (function say(s) { n++; if (s - bas < ms) requestAnimationFrame(say); else bitti(Math.round((n * 1000 / (s - bas)) * 10) / 10); })(bas);
  });
}
async function durumBildir() {
  T.kare = await kareOlc(5000);
  const d = { kip: T.kip, webgl: T.webgl, kare: T.kare, kalite: K.kalite || null, ses: ac ? ac.state : 'yok',
    ws: T.acildi, ekran: [innerWidth, innerHeight, devicePixelRatio], ua: navigator.userAgent.slice(0, 240), zaman: new Date().toISOString() };
  const s = JSON.stringify(d);
  if (s !== T.sonDurum) { T.sonDurum = s; kopru('sayfaDurumu', s); }
}

try { const d = JSON.parse(kopru('dinlemeDurumu') || 'null'); if (d) window.maestroTvDinleme(d); } catch {}   // eski uygulamada yok
try { const d = JSON.parse(kopru('kameraDurumu') || 'null'); if (d) NOBET.kamera(d); } catch {}             // 0.3.0+
surumYaz();
cekirdekKur().finally(() => { baglan(); setTimeout(durumBildir, 8000); setInterval(durumBildir, 15 * 60 * 1000); });
