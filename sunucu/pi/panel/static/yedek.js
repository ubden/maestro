// yedek.js — API yedeği (2026-12-10): konsol başlığındaki "API'den çalışıyor" rozeti ve Ayarlar penceresindeki "API yedeği"
// bölümü. Abonelik sınırı dolunca Maestro kurulumun Anthropic API anahtarıyla sürer (yalnız acil durum; panel.py / api_yedek.py).
// Veri: WebSocket'teki {t:'yedek'} olayı (konsol.js 'maestro-yedek' olarak iletir) ve GET api/yedek. Durumu değiştiren istekler
// (ayar, "şimdi aboneliğe dön", "API yedeğini sına") ajan yazma uçlarıyla aynı kapıdan geçer (X-Maestro-Posta: 1 + Cloudflare
// Access belirteci). API anahtarı bu sayfadan GİRİLMEZ ve sayfaya hiç gelmez: bölüm yalnız anahtarın Infisical'de olup olmadığını
// ve sahibinin kendi bilgisayarında çalıştıracağı komutu gösterir.

// YD-SAF-BAS (tarayıcıya ve sayfa durumuna dokunmayan bölüm; sunucu/posta/yedek_sayfa.test.mjs bunu sınar)
function paraYazi(x) {                                  // 1.5 → "1,50 $"
  const n = Number(x);
  return (Number.isFinite(n) ? n : 0).toFixed(2).replace('.', ',') + ' $';
}
function saatYazi(an) {                                 // unix sn → "13.12 16:00" (iş saat dilimi); yoksa ''
  const n = Number(an);
  if (!Number.isFinite(n) || n <= 0) return '';
  const p = Object.fromEntries(new Intl.DateTimeFormat('tr-TR', { timeZone: globalThis.maestroGenel?.is, day: '2-digit', month: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date(n * 1000)).map((x) => [x.type, x.value]));
  return `${p.day}.${p.month} ${p.hour}:${p.minute}`;
}
function rozetYazi(d) {                                 // API kipinde rozet metni; abonelikte ''
  if (!d || d.mod !== 'api') return '';
  const donus = saatYazi(d.donus);
  return `API'den çalışıyor · bugün ${paraYazi(d.bugun)} · ay ${paraYazi(d.ay)}` + (donus ? ` · dönüş ${donus}` : '');
}
function rozetSinifi(d) {                               // tavana yaklaşınca kırmızı
  const tavan = Number(d && d.ayar && d.ayar.aylik_tavan) || 0;
  return tavan > 0 && Number(d.ay) >= 0.8 * tavan ? 'kotu' : '';
}
const ANAHTAR_YAZI = { var: 'API anahtarı kayıtlı (Infisical). Değeri burada gösterilmez.', yok: 'API anahtarı henüz kayıtlı değil: yedek uykuda.',
  okunamadi: 'API anahtarı okunamadı (Infisical\'e ulaşılamadı ya da değer anahtar biçiminde değil).' };
function anahtarYazi(durum) { return ANAHTAR_YAZI[durum] || 'API anahtarı henüz yoklanmadı.'; }
function durumYazi(d, simdi = Date.now()) {             // ayar bölümünün durum satırı
  if (!d) return '';
  const ay = `Bu ay ${paraYazi(d.ay)} / ${paraYazi(d.ayar && d.ayar.aylik_tavan)} · bugün ${paraYazi(d.bugun)}`;
  if (d.mod === 'api') {
    const donus = saatYazi(d.donus);
    return `API'den çalışıyor${d.neden ? ' (' + d.neden + ')' : ''}. ${ay}.` + (donus ? ` Aboneliğe dönüş denemesi: ${donus}.` : ' Abonelik saatte bir yoklanır.');
  }
  if (d.bekliyor) {
    const s = saatYazi(d.sifirlanma);
    return `Abonelikten çalışıyor; API kullanımı durduruldu${d.neden ? ' (' + d.neden + ')' : ''}.` + (s ? ` Abonelik sıfırlanması: ${s}.` : '') + ` ${ay}.`;
  }
  if (Number(d.sifirlanma) * 1000 > simdi) return `Abonelik sınırı dolu (sıfırlanma: ${saatYazi(d.sifirlanma)}); API yedeği devrede değil. ${ay}.`;
  return `Abonelikten çalışıyor. ${ay}.`;
}
function ayarGovdesi(acik, gunluk, aylik, sinirlar) {   // form → {tamam, govde} | {tamam:false, neden}
  const s = sinirlar || { gunluk_esik: [0.5, 1000], aylik_tavan: [1, 10000] };
  const say = (v) => Number(String(v).trim().replace(',', '.'));
  const g = say(gunluk), a = say(aylik);
  if (!Number.isFinite(g) || g < s.gunluk_esik[0] || g > s.gunluk_esik[1]) return { tamam: false, neden: `Günlük uyarı eşiği ${s.gunluk_esik[0]} ile ${s.gunluk_esik[1]} dolar arasında olmalı.` };
  if (!Number.isFinite(a) || a < s.aylik_tavan[0] || a > s.aylik_tavan[1]) return { tamam: false, neden: `Aylık tavan ${s.aylik_tavan[0]} ile ${s.aylik_tavan[1]} dolar arasında olmalı.` };
  return { tamam: true, govde: { acik: !!acik, gunluk_esik: Math.round(g * 100) / 100, aylik_tavan: Math.round(a * 100) / 100 } };
}
// YD-SAF-SON
export { paraYazi, saatYazi, rozetYazi, rozetSinifi, anahtarYazi, durumYazi, ayarGovdesi };

const $ = (id) => (typeof document !== 'undefined' ? document.getElementById(id) : null);
const YAZ = { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' };
const MASA = typeof document !== 'undefined' && document.documentElement.dataset.masa === '1';
let D = null;                                           // son bilinen durum
let kirli = false;                                      // form elle değişti: gelen olay alanların üstüne yazmaz

function rozetCiz() {
  const r = $('yedekRozet');
  if (!r) return;
  const yazi = rozetYazi(D);
  r.hidden = !yazi;
  r.textContent = yazi;
  r.className = 'rozet yedek ' + (yazi ? rozetSinifi(D) : '');
}

function bolumCiz() {
  if (!$('aYedek') || !D) return;
  $('aYedekDurum').textContent = durumYazi(D);
  $('aYedekDurum').classList.toggle('h', D.mod === 'api' || Number(D.sifirlanma) * 1000 > Date.now());
  const a = $('aYedekAnahtar');
  a.textContent = anahtarYazi(D.anahtar);
  a.className = D.anahtar === 'var' ? 'iyi' : D.anahtar ? 'h' : '';
  $('aYedekKomutKutu').hidden = D.anahtar === 'var';
  if (D.komut) $('aYedekKomut').textContent = D.komut;
  if (!kirli) {
    $('aYedekAcik').checked = !!(D.ayar && D.ayar.acik);
    $('aYedekGunluk').value = String(D.ayar ? D.ayar.gunluk_esik : '').replace('.', ',');
    $('aYedekAylik').value = String(D.ayar ? D.ayar.aylik_tavan : '').replace('.', ',');
  }
  $('aYedekDon').disabled = D.mod !== 'api';
  $('aYedekSina').disabled = D.anahtar === 'yok';
  const y = D.ayar && D.ayar.aylik_tavan ? Math.round((100 * D.ay) / D.ayar.aylik_tavan) : 0;
  $('aYedekC').style.width = Math.min(100, y) + '%';
  $('aYedekC').className = y >= 100 ? 'kotu' : y >= 80 ? 'uyari' : '';
}

function al(d) {
  if (!d || typeof d !== 'object') return;
  D = { ...(D || {}), ...d };
  rozetCiz(); bolumCiz();
}
function sonuc(metin, hata) {
  const s = $('aYedekSonuc');
  s.textContent = metin || '';
  s.className = hata ? 'h' : '';
}

async function yukle(taze) {
  try {
    const r = await fetch('api/yedek' + (taze ? '?taze=1' : ''), { cache: 'no-store' });
    if (r.ok) al(await r.json());
  } catch { /* panel yeniden başlıyor olabilir: rozet WebSocket olayıyla gelir */ }
}

async function gonder(islem, govde, bekleme) {
  const dugmeler = [$('aYedekKaydet'), $('aYedekDon'), $('aYedekSina')];
  dugmeler.forEach((b) => { b.disabled = true; });
  sonuc(bekleme || 'İşleniyor…');
  try {
    const r = await fetch('api/yedek/' + islem, { method: 'POST', headers: YAZ, body: JSON.stringify(govde || {}) });
    let j = {};
    try { j = await r.json(); } catch { /* gövdesiz yanıt */ }
    if (j && j.mod) al(j);
    if (r.status === 403) sonuc(j.neden || 'Bu işlem için Cloudflare Access ile doğrulanmış sahibin oturumu gerekir.', true);
    else sonuc(j.metin || j.neden || (r.ok ? 'Kaydedildi.' : 'İşlem yapılamadı (HTTP ' + r.status + ').'), !(r.ok && j.tamam !== false));
    return r.ok && j.tamam !== false;
  } catch {
    sonuc('Panele ulaşılamadı.', true);
    return false;
  } finally {
    dugmeler.forEach((b) => { b.disabled = false; });
    bolumCiz();
  }
}

if (typeof document !== 'undefined' && !MASA && $('aYedek')) {
  window.addEventListener('maestro-yedek', (e) => al(e.detail));
  for (const id of ['aYedekAcik', 'aYedekGunluk', 'aYedekAylik']) $(id).addEventListener('input', () => { kirli = true; });
  $('aYedekKaydet').addEventListener('click', async () => {
    const g = ayarGovdesi($('aYedekAcik').checked, $('aYedekGunluk').value, $('aYedekAylik').value, D && D.sinirlar);
    if (!g.tamam) return sonuc(g.neden, true);
    if (await gonder('ayar', g.govde, 'Kaydediliyor…')) { kirli = false; bolumCiz(); }
  });
  $('aYedekDon').addEventListener('click', () => gonder('don', {}, 'Abonelik yoklanıyor…'));
  $('aYedekSina').addEventListener('click', () => gonder('sina', {}, 'API anahtarıyla en küçük istek gönderiliyor…'));
  $('aYedekYokla').addEventListener('click', () => { sonuc('Anahtar yoklanıyor…'); yukle(true).then(() => sonuc('')); });
  $('yedekRozet').addEventListener('click', () => {            // rozet: Ayarlar → "Model ve API yedeği" bölümü, API yedeği satırı
    const a = $('ayarlar');
    if (window.maestroAyarlar) window.maestroAyarlar.ac('model'); else if (a && !a.open) a.showModal();
    yukle(); $('aYedek').scrollIntoView({ block: 'start' });
  });
  $('ayarAc').addEventListener('click', () => yukle());
  window.addEventListener('maestro-ayarlar', (e) => { if (e.detail && e.detail.acik && (e.detail.bolum === 'model' || e.detail.bolum === '*')) yukle(); });
  yukle();
  window.maestroYedek = { al, durum: () => D };
}
