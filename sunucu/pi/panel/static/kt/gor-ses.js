// gor-ses.js — Kütüphane "ses" görünümü (tembel modül): tarayıcının <audio> öğesi, kendi tasarımımız oynatıcıyla.
// Akış panelin biletli vekilinden (Range iletilir). Başlık, süre, sarma çubuğu, hız, ses düzeyi; küçük dosyada (≤ 12 MB) dalga biçimi
// (dosya bir kez indirilip çözülür; çözülemezse düz çubuk kalır). Listede başka ses dosyaları varsa çalma listesi gibi gezilir
// (önceki / sonraki, "sıradakini çal"). Bilet dolarsa yenisi alınıp kaldığı saniyeden sürer.
const DALGA_SINIR = 12 * 1024 * 1024, CUBUK = 180;
export function tepeler(kanal, adet) {                   // Float32Array → [0..1] tepe değerleri (adet çubuk); boşsa []
  const n = kanal ? kanal.length : 0, l = [];
  if (!n || !(adet > 0)) return l;
  const adim = n / adet; let enb = 0;
  for (let i = 0; i < adet; i++) {
    let t = 0; const bas = Math.floor(i * adim), son = Math.min(n, Math.floor((i + 1) * adim) || bas + 1), atla = Math.max(1, Math.floor((son - bas) / 400));
    for (let j = bas; j < son; j += atla) { const x = Math.abs(kanal[j]); if (x > t) t = x; }
    l.push(t); if (t > enb) enb = t;
  }
  return enb > 0 ? l.map((x) => x / enb) : l;
}
export function sira(kardesler, id) {                    // çalma listesi: {liste, i, onceki, sonraki}
  const liste = (Array.isArray(kardesler) ? kardesler : []).filter((k) => k && k.id), i = liste.findIndex((k) => k.id === id);
  return { liste, i, onceki: i > 0 ? liste[i - 1].id : '', sonraki: i >= 0 && i < liste.length - 1 ? liste[i + 1].id : '' };
}
const depo = { al: (a) => { try { return sessionStorage.getItem(a); } catch { return null; } }, yaz: (a, d) => { try { if (d == null) sessionStorage.removeItem(a); else sessionStorage.setItem(a, d); } catch { /* */ } } };

export function oynatmaTusu(e, ses, kok, oynat) {
  if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
  const tusAdi = e.key.toLowerCase();
  const hedef = e.target;
  if (tusAdi !== ' ' && !kok.contains(hedef)) return;
  if (hedef?.closest?.('input:not([type=range]),textarea,select,[contenteditable]')) return;
  if (hedef?.closest?.(tusAdi === ' ' ? 'button,a' : 'input[type=range]')) return;
  switch (tusAdi) {
    case ' ': case 'k': oynat(); break;
    case 'j': case 'l':
      if (!Number.isFinite(ses.duration)) return;
      ses.currentTime = Math.max(0, Math.min(ses.duration, ses.currentTime + (tusAdi === 'j' ? -10 : 10)));
      break;
    case 'm': ses.muted = !ses.muted; break;
    case 'f':
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      else if (kok.requestFullscreen) kok.requestFullscreen().catch(() => {});
      else return;
      break;
    default: return;
  }
  e.preventDefault();
}

export async function ac(c) {
  const { h, simge, kok } = c;
  let bitti = false, yeniden = 0, tepe = [], suruklenen = false;
  const ses = h('audio', { preload: 'metadata' });
  const baslik = h('h4', { class: 'kt-ses-baslik' }, c.ic ? c.kaynak.ad : (c.kart.baslik || c.kaynak.ad || 'Ses'));
  const altYazi = h('p', { class: 'kt-ses-alt' }, [c.ic ? '' : (c.kart.ajan && c.kart.ajan.ad) || '', (c.kaynak.bicim || '').toUpperCase(), c.boyutYazi(c.kaynak.boyut)].filter(Boolean).join(' · '));
  const tuval = h('canvas', { class: 'kt-dalga', 'aria-hidden': 'true' });
  const cubuk = h('input', { type: 'range', class: 'kt-sar', min: '0', max: '1000', value: '0', step: '1', 'aria-label': 'Konum' });
  const gecen = h('span', { class: 'kt-ses-an' }, '0:00'), toplam = h('span', { class: 'kt-ses-an' }, c.sureYazi(c.kaynak.sure) || '–:––');
  const oynat = h('button', { type: 'button', class: 'kt-ses-oynat', 'aria-label': 'Oynat', title: 'Oynat / duraklat (boşluk)' }, simge('oynat'));
  const q = c.ic ? sira([], '') : sira(c.kardesler(), c.id);
  const onceki = h('button', { type: 'button', class: 'kt-gez', 'aria-label': 'Önceki ses', title: 'Önceki ses', disabled: !q.onceki }, simge('geri'));
  const sonraki = h('button', { type: 'button', class: 'kt-gez', 'aria-label': 'Sonraki ses', title: 'Sonraki ses', disabled: !q.sonraki }, simge('ileri'));
  const dongu = h('button', { type: 'button', class: 'kt-hap', 'aria-pressed': 'false', title: 'Bitince aynı sesi baştan oynat' }, 'Döngü');
  const hiz = h('select', { class: 'kt-secim kt-hiz', 'aria-label': 'Oynatma hızı' }, [0.5, 0.75, 1, 1.25, 1.5, 2].map((x) => h('option', { value: String(x), selected: x === 1 }, String(x).replace('.', ',') + '×')));
  const duzey = h('input', { type: 'range', class: 'kt-duzey', min: '0', max: '100', value: '100', 'aria-label': 'Ses düzeyi' });
  const oto = h('button', { type: 'button', class: 'kt-hap', 'aria-pressed': String(depo.al('kt-ses-oto') !== '0'), title: 'Bitince listedeki sonraki sesi çal', hidden: q.liste.length < 2 }, 'Sıradakini çal');
  const liste = q.liste.length > 1 ? h('ol', { class: 'kt-ses-liste', 'aria-label': 'Ses dosyaları' }, q.liste.map((k, i) => h('li', null,
    h('button', { type: 'button', 'aria-current': i === q.i ? 'true' : null, on: { click: () => { if (i !== q.i) c.git(k.id); } } },
      h('span', { class: 'kt-ses-no' }, i === q.i ? simge('ses') : String(i + 1)), h('span', { class: 'kt-ses-ad' }, String(k.baslik || 'Ses').slice(0, 120)), h('span', { class: 'kt-ses-sure' }, c.sureYazi(k.sure)))))) : null;
  kok.replaceChildren(h('div', { class: 'kt-ses' + (liste ? ' kt-ses-listeli' : '') },
    h('div', { class: 'kt-ses-kart' },
      h('div', { class: 'kt-ses-ust' }, h('span', { class: 'kt-ses-simge', 'aria-hidden': 'true' }, simge('ses')), h('div', null, baslik, altYazi)),
      h('div', { class: 'kt-ses-iz' }, tuval, cubuk), h('div', { class: 'kt-ses-zaman' }, gecen, toplam),
      h('div', { class: 'kt-ses-dugmeler' }, onceki, oynat, sonraki), h('div', { class: 'kt-arac kt-ses-arac' }, hiz, dongu, h('label', { class: 'kt-duzey-kutu' }, h('span', null, 'Ses'), duzey), oto),
      h('span', { class: 'kt-arac-ipucu' }, 'K oynat/duraklat · J/L 10 sn sar · M sesi aç/kapat · F tam ekran')), liste), ses);

  // ---- dalga biçimi / düz çubuk çizimi ----
  function ciz() {
    const g = tuval.getContext('2d'), en = tuval.clientWidth, boy = tuval.clientHeight, o = Math.min(2, devicePixelRatio || 1);
    if (!g || !en || !boy) return;
    if (tuval.width !== Math.round(en * o)) { tuval.width = Math.round(en * o); tuval.height = Math.round(boy * o); }
    g.setTransform(o, 0, 0, o, 0, 0); g.clearRect(0, 0, en, boy);
    const stil = getComputedStyle(tuval), on = stil.getPropertyValue('--kt-tur').trim() || '#2BC4D4', arka = 'rgba(238,241,251,.16)', oran = ses.duration ? ses.currentTime / ses.duration : 0;
    if (!tepe.length) { g.fillStyle = arka; g.fillRect(0, boy / 2 - 2, en, 4); g.fillStyle = on; g.fillRect(0, boy / 2 - 2, en * oran, 4); return; }
    const adim = en / tepe.length, kalin = Math.max(1, adim * 0.62);
    tepe.forEach((t, i) => { const yuk = Math.max(2, t * (boy - 6)); g.fillStyle = (i + 0.5) / tepe.length <= oran ? on : arka; g.fillRect(i * adim + (adim - kalin) / 2, (boy - yuk) / 2, kalin, yuk); });
  }
  const gozlem = typeof ResizeObserver === 'function' ? new ResizeObserver(ciz) : null; if (gozlem) gozlem.observe(tuval);
  async function dalgaOku(url) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC || !(c.kaynak.boyut > 0) || c.kaynak.boyut > DALGA_SINIR) return;
    let baglam = null;
    try {
      const r = await fetch(url, { credentials: 'same-origin' }); if (!r.ok) return;
      const veri = await r.arrayBuffer(); if (bitti || veri.byteLength > DALGA_SINIR) return;
      baglam = new AC();
      const tampon = await baglam.decodeAudioData(veri);
      if (!bitti) { tepe = tepeler(tampon.getChannelData(0), CUBUK); ciz(); }
    } catch { /* çözülemeyen biçim: düz çubuk kalır */ } finally { if (baglam && baglam.close) baglam.close().catch(() => {}); }
  }

  // ---- oynatma ----
  const guncelle = () => { if (!suruklenen && ses.duration) cubuk.value = String(Math.round(ses.currentTime / ses.duration * 1000)); gecen.textContent = c.sureYazi(ses.currentTime) || '0:00'; ciz(); };
  const dugmeCiz = () => { oynat.replaceChildren(simge(ses.paused ? 'oynat' : 'dur')); oynat.setAttribute('aria-label', ses.paused ? 'Oynat' : 'Duraklat'); };
  ses.addEventListener('timeupdate', guncelle); ses.addEventListener('play', dugmeCiz); ses.addEventListener('pause', dugmeCiz);
  ses.addEventListener('loadedmetadata', () => { if (Number.isFinite(ses.duration)) toplam.textContent = c.sureYazi(ses.duration); guncelle(); });
  ses.addEventListener('playing', () => { yeniden = 0; });
  ses.addEventListener('ended', () => { dugmeCiz(); if (q.sonraki && oto.getAttribute('aria-pressed') === 'true' && !bitti) { depo.yaz('kt-ses-cal', q.sonraki); c.git(q.sonraki); } });
  const degistir = () => (ses.paused ? ses.play().catch(() => {}) : ses.pause());
  oynat.addEventListener('click', degistir);
  cubuk.addEventListener('pointerdown', () => { suruklenen = true; }); cubuk.addEventListener('pointerup', () => { suruklenen = false; });
  cubuk.addEventListener('input', () => { if (ses.duration) { ses.currentTime = ses.duration * Number(cubuk.value) / 1000; guncelle(); } });
  cubuk.addEventListener('change', () => { suruklenen = false; });
  dongu.addEventListener('click', () => { ses.loop = !ses.loop; dongu.setAttribute('aria-pressed', String(ses.loop)); });
  hiz.addEventListener('change', () => { ses.playbackRate = Number(hiz.value) || 1; });
  duzey.addEventListener('input', () => { ses.volume = Number(duzey.value) / 100; });
  oto.addEventListener('click', () => { const a = oto.getAttribute('aria-pressed') !== 'true'; oto.setAttribute('aria-pressed', String(a)); depo.yaz('kt-ses-oto', a ? '1' : '0'); });
  onceki.addEventListener('click', () => q.onceki && c.git(q.onceki)); sonraki.addEventListener('click', () => q.sonraki && c.git(q.sonraki));
  const tus = (e) => { if (!bitti && kok.isConnected) oynatmaTusu(e, ses, kok, degistir); };
  const pencere = kok.closest('dialog') || document;
  pencere.addEventListener('keydown', tus);
  async function kaynakVer(kaldigi, cal) {
    let url = '';
    try { url = await c.kaynak.url(); } catch (e) { if (!bitti) c.ileti('Ses açılamadı', String(e.message || e)); return ''; }
    if (bitti) return '';
    ses.src = url;
    ses.addEventListener('loadedmetadata', () => { if (kaldigi > 0) { try { ses.currentTime = kaldigi; } catch { /* */ } } if (cal) ses.play().catch(() => {}); }, { once: true });
    return url;
  }
  ses.addEventListener('error', () => { if (bitti || !ses.error || yeniden >= 3) return; yeniden++; kaynakVer(ses.currentTime || 0, !ses.paused); });
  const otoCal = !c.ic && depo.al('kt-ses-cal') === c.id; depo.yaz('kt-ses-cal', null);
  const url = await kaynakVer(0, otoCal);
  ciz();
  if (url) dalgaOku(url);
  return () => { bitti = true; pencere.removeEventListener('keydown', tus); if (gozlem) gozlem.disconnect(); ses.pause(); ses.removeAttribute('src'); ses.load(); };
}
