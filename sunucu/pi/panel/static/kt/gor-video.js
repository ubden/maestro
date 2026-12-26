// gor-video.js — Kütüphane "video" görünümü (tembel modül; kutuphane.js import() ile yükler).
// Tarayıcının kendi <video> öğesi: akış panelin biletli vekilinden gelir (Range iletilir: ileri sarma çalışır), afiş = küçük resim.
// Ek: oynatma hızı, resim içinde resim, döngü, klavye kısayolları, sürümde .vtt varsa altyazı. Bilet dolarsa (uzun duraklatma)
// yenisi alınıp kaldığı saniyeden sürer. Henüz çizilmemiş / işlenen video için render durumu gösterilir (4 sn'de bir yoklanır, iptal edilebilir).
// Dosya içeriği sayfaya metin olarak hiç girmez; bütün yazılar textContent ile basılır.
export const HIZLAR = [0.5, 0.75, 1, 1.25, 1.5, 2];
export function hizDegis(simdi, yon) {                   // bir sonraki / önceki hız basamağı (uçlarda kalır)
  let i = HIZLAR.indexOf(Number(simdi)); if (i < 0) i = HIZLAR.indexOf(1);
  return HIZLAR[Math.max(0, Math.min(HIZLAR.length - 1, i + (yon < 0 ? -1 : 1)))];
}
export function kisayol(tus) {                           // klavye → eylem (oklar belgeler arası gezinmeye ayrılmıştır; sarma J / L)
  const t = String(tus || '');
  return { ' ': 'oynat', k: 'oynat', K: 'oynat', j: 'geri', J: 'geri', l: 'ileri', L: 'ileri', m: 'sessiz', M: 'sessiz', f: 'tam', F: 'tam', p: 'pip', P: 'pip', '<': 'yavas', ',': 'yavas', '>': 'hizli', '.': 'hizli' }[t]
    || (/^[0-9]$/.test(t) ? 'yuzde' + t : '');
}
export function kuyrukYazi(isler, id) {                  // render kuyruğunda bu artefakttan önce kaç iş var
  const l = (Array.isArray(isler) ? isler : []).filter((i) => i && (i.durum === 'sirada' || i.durum === 'isleniyor'));
  const sira = l.slice().reverse().findIndex((i) => i.id === id);   // liste yeniden eskiye gelir: sondan saymak önündekileri verir
  return sira < 0 ? '' : sira === 0 ? 'sıradaki iş bu' : `önünde ${sira} iş var`;
}

export async function ac(c) {
  const { h, simge, kok } = c;
  let bitti = false, yokla = 0, v = null;
  const kapat = () => { bitti = true; clearInterval(yokla); if (v) { try { if (document.pictureInPictureElement === v) document.exitPictureInPicture(); } catch { /* */ } v.pause(); v.removeAttribute('src'); v.load(); } };
  const durum = () => String((c.kart.render && c.kart.render.durum) || '');

  // ---- render durumu (şerit ya da tam ekran) ----
  function renderKutusu(tam) {
    const yazi = h('b', null, durum() === 'isleniyor' ? 'Video işleniyor…' : 'Video render sırasında'), alt = h('span', null, tam ? 'Bittiğinde burada kendiliğinden açılır.' : 'Yeni sürüm hazırlanıyor; bitince kendiliğinden açılır.');
    const iptal = h('button', { type: 'button', class: 'kt-btn' }, 'Render işini iptal et');
    const kutu = h('div', { class: tam ? 'kt-render kt-render-tam' : 'kt-render', role: 'status' }, h('span', { class: 'kt-donen', 'aria-hidden': 'true' }), h('div', null, yazi, alt), iptal);
    iptal.addEventListener('click', async () => {
      iptal.disabled = true;
      const j = await c.istek(`/api/ortak/kutuphane/${c.id}/render-iptal`, {});
      if (bitti) return;
      if (j.tamam) { clearInterval(yokla); yazi.textContent = 'Render iptal edildi'; alt.textContent = ''; iptal.remove(); kutu.dataset.durum = 'iptal'; }
      else { iptal.disabled = false; alt.textContent = c.kapiNotu(j, 'İptal'); }
    });
    yokla = setInterval(async () => {
      if (document.hidden) return;
      const [j, q] = await Promise.all([c.istek('/api/ortak/kutuphane/' + c.id), c.istek('/api/ortak/kutuphane/render')]);
      if (bitti || !j.tamam || !j.kart) return;
      const d = String((j.kart.render && j.kart.render.durum) || ''), surum = Array.isArray(j.surumler) && j.surumler[0] ? j.surumler[0].surum : 0;
      if (d === 'sirada' || d === 'isleniyor') {
        yazi.textContent = d === 'isleniyor' ? 'Video işleniyor…' : 'Video render sırasında';
        const k = q.tamam ? kuyrukYazi(q.isler, c.id) : '', ort = q.tamam && q.olcum && q.olcum.ort_render_sn ? `ortalama render ${Math.round(q.olcum.ort_render_sn)} sn` : '';
        if (d === 'sirada' && (k || ort)) alt.textContent = [k, ort].filter(Boolean).join(' · ');
        return;
      }
      clearInterval(yokla);
      if (d === 'hata') { yazi.textContent = 'Render başarısız oldu'; alt.textContent = String((j.kart.render && j.kart.render.hata) || '').slice(0, 200); iptal.remove(); kutu.dataset.durum = 'hata'; return; }
      if (surum > (c.surum.surum || 0) || !tam) c.tazele(); else { yazi.textContent = d === 'iptal' ? 'Render iptal edildi' : 'Render bitti'; alt.textContent = ''; iptal.remove(); }
    }, 4000);
    return kutu;
  }
  if (!c.ic && (!c.surum.surum || !c.surum.dosyalar.length)) {            // henüz çizilmemiş video
    const d = durum();
    if (d === 'sirada' || d === 'isleniyor') kok.replaceChildren(renderKutusu(true));
    else c.ileti(d === 'hata' ? 'Video üretilemedi' : d === 'iptal' ? 'Render iptal edilmiş' : 'Bu videonun dosyası henüz yok', d === 'hata' ? String((c.kart.render && c.kart.render.hata) || '').slice(0, 200) : '');
    return kapat;
  }

  // ---- oynatıcı ----
  v = h('video', { class: 'kt-video', controls: true, playsinline: true, preload: 'metadata', poster: c.onizleme || null, controlslist: 'nodownload', 'aria-label': c.kart.baslik || c.kaynak.ad || 'Video' });
  const hiz = h('select', { class: 'kt-secim kt-hiz', 'aria-label': 'Oynatma hızı', title: 'Oynatma hızı (< ve >)' }, HIZLAR.map((x) => h('option', { value: String(x), selected: x === 1 }, String(x).replace('.', ',') + '×')));
  const dongu = h('button', { type: 'button', class: 'kt-hap', 'aria-pressed': 'false', title: 'Bitince baştan oynat' }, 'Döngü');
  const pip = document.pictureInPictureEnabled ? h('button', { type: 'button', class: 'kt-hap', 'aria-pressed': 'false', title: 'Resim içinde resim (P)' }, 'Küçük pencere') : null;
  const bilgi = h('span', { class: 'kt-arac-bilgi' }, [c.sureYazi(c.kaynak.sure), c.boyutYazi(c.kaynak.boyut)].filter(Boolean).join(' · '));
  const ipucu = h('span', { class: 'kt-arac-ipucu', title: 'Boşluk / K: oynat-duraklat · J / L: 10 sn geri-ileri · M: ses · F: tam ekran · P: küçük pencere · < >: hız · 0-9: yüzde' }, 'Kısayollar: K J L M F');
  const sahne = h('div', { class: 'kt-video-sahne' }, v);
  kok.replaceChildren(...[(durum() === 'sirada' || durum() === 'isleniyor') && !c.ic ? renderKutusu(false) : null, sahne, h('div', { class: 'kt-arac' }, hiz, dongu, pip, bilgi, ipucu)].filter(Boolean));
  kok.tabIndex = -1;
  hiz.addEventListener('change', () => { v.playbackRate = Number(hiz.value) || 1; });
  dongu.addEventListener('click', () => { v.loop = !v.loop; dongu.setAttribute('aria-pressed', String(v.loop)); });
  const pipDegis = async () => { try { if (document.pictureInPictureElement === v) await document.exitPictureInPicture(); else await v.requestPictureInPicture(); } catch { /* izin yok ya da üst veri gelmedi */ } };
  if (pip) {
    pip.addEventListener('click', pipDegis);
    v.addEventListener('enterpictureinpicture', () => pip.setAttribute('aria-pressed', 'true'));
    v.addEventListener('leavepictureinpicture', () => pip.setAttribute('aria-pressed', 'false'));
  }
  v.addEventListener('ratechange', () => { hiz.value = String(v.playbackRate); });
  const eylem = { oynat: () => (v.paused ? v.play().catch(() => {}) : v.pause()), geri: () => { v.currentTime = Math.max(0, v.currentTime - 10); }, ileri: () => { v.currentTime = Math.min(v.duration || 1e9, v.currentTime + 10); },
    sessiz: () => { v.muted = !v.muted; }, tam: () => { if (document.fullscreenElement) document.exitFullscreen(); else if (v.requestFullscreen) v.requestFullscreen().catch(() => {}); }, pip: pipDegis,
    yavas: () => { v.playbackRate = hizDegis(v.playbackRate, -1); hiz.value = String(v.playbackRate); }, hizli: () => { v.playbackRate = hizDegis(v.playbackRate, 1); hiz.value = String(v.playbackRate); } };
  const tus = (e) => {
    if (bitti || !kok.isConnected || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
    const t = e.target;
    if (t && t.closest && (t.closest('input,textarea,select,[contenteditable]') || (t.closest('button,a') && e.key === ' '))) return;
    if (t === v && (e.key === ' ' || e.key === 'f' || e.key === 'm')) return;                 // odak videodaysa tarayıcı zaten yapar
    const a = kisayol(e.key); if (!a) return;
    e.preventDefault();
    if (a.startsWith('yuzde')) { if (Number.isFinite(v.duration)) v.currentTime = v.duration * Number(a.slice(5)) / 10; } else eylem[a]();
  };
  const pencere = kok.closest('dialog') || document;
  pencere.addEventListener('keydown', tus);
  const eskiKapat = kapat, kapatHepsi = () => { pencere.removeEventListener('keydown', tus); eskiKapat(); };

  let yeniden = 0;
  async function kaynakVer(kaldigi, oynat) {
    let url = '';
    try { url = await c.kaynak.url(); } catch (e) { if (!bitti) c.ileti('Video açılamadı', String(e.message || e)); return; }
    if (bitti) return;
    v.src = url;
    if (kaldigi > 0) v.addEventListener('loadedmetadata', () => { try { v.currentTime = kaldigi; } catch { /* */ } if (oynat) v.play().catch(() => {}); }, { once: true });
  }
  v.addEventListener('error', () => {                                       // bilet doldu / bağlantı koptu: yeni biletle kaldığı yerden (en çok 3 kez)
    if (bitti || !v.error || yeniden >= 3) { if (!bitti && yeniden >= 3) c.not('Video akışı kesildi; sayfayı yenileyip yeniden deneyin.', true); return; }
    yeniden++; kaynakVer(v.currentTime || 0, !v.paused || v.currentTime > 0);
  });
  v.addEventListener('playing', () => { yeniden = 0; });
  const vtt = c.ic ? null : c.surum.dosyalar.find((d) => d.bicim === 'vtt');     // sürümde altyazı dosyası varsa
  if (vtt) c.bilet('icerik', 'vtt').then((b) => { if (!bitti && b.tamam) v.append(h('track', { kind: 'subtitles', srclang: 'tr', label: 'Altyazı', default: true, src: b.url })); });
  await kaynakVer(0, false);
  return kapatHepsi;
}
