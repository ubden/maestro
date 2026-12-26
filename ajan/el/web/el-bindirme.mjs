// el-bindirme.mjs — tam ekran el bindirmesi (hologram): monitoru kaplayan,
// tiklamayi alttaki pencerelere geciren saydam pencerede iki elin iskeleti,
// parmak ucu parilti, cimdik halkasi, imlec hedef halkasi ve (goreli kipte)
// elden imlece isin, buyuk halka menu, mikrofon isareti gostergesi, kenar (kavrama)
// parlamasi; kosede suruklenebilir durum rozeti (el sayisi, durum, mikrofon,
// ▣ onizleme, ⚙, ✕), rozetin yaninda ayar paneli, hareket karti ve ipucu
// balonu. Esleme ve geometri bindirme.mjs'de (saf, sinanir).
//
// Tiklanabilir yalniz rozet ve (acikken) ayar paneli: sayfa bunlarin
// dikdortgenlerini "bindirme_bolgeleri" ile Go'ya bildirir; Go imlec bu
// bolgelerdeyken pencereyi tiklanabilir yapar, baska her yerde pencere
// WS_EX_TRANSPARENT'tir (tiklama ve WindowFromPoint alttaki pencereyi bulur).
//
// Maliyet: cizim yalniz kamera karesi islendikce (15-30 fps) ve yalniz
// degisen bolgede (onceki karenin kirli dikdortgeni temizlenir); el yokken
// ve cizilecek bir sey yokken tuval hic dokunulmaz. Tuval cozunurlugu
// devicePixelRatio'nun en cok 1,5 katidir (ince cizgiler icin yeterli).

import { BAGLANTILAR, N, KISAYOLLAR, HALKA_MENU, halkaOgeleri, DURUM } from "./el-mantik.mjs";
import {
  hologramEslemesi, imlecKipi, kameradanEkrana, aynaliKameradanEkrana, ekrandakiImlec, halkaCapi, halkaYeri, dilimAcilari, kenarlar,
  rozetYeri, panelYeri, RENKLER, KEHRIBAR, HATA, durumParlakligi, rgba, bolgeGenislet, hareketKarti, KART_MS,
} from "./bindirme.mjs";
import { kisaAd } from "./kamera.mjs";

const UCLAR = [N.BAS_UC, N.ISARET_UC, N.ORTA_UC, N.YUZUK_UC, N.SERCE_UC];
const AVUC = [N.BILEK, N.BAS_CMC, N.ISARET_MCP, N.ORTA_MCP, N.YUZUK_MCP, N.SERCE_MCP];
const UST_AD = Object.fromEntries(HALKA_MENU.ana.filter(o => o && o.alt).map(o => [o.alt, o.ad]));
const YAZI = "\"Segoe UI\", system-ui, sans-serif", EMOJI = "\"Segoe UI Emoji\", \"Segoe UI Symbol\", \"Segoe UI\", sans-serif";

export class Bindirme {
  // b: { $, yolla, saklaOku, saklaYaz } — sayfanin yardimcilari.
  constructor(b) {
    this.b = b;
    this.acik = false; this.gizli = false;
    this.ayar = {}; this.monitor = { sol: 0, ust: 0 };
    this.kirli = null; this.flaslar = []; this.mik = { bilinen: false, acik: true, el: false, not: "" };
    this.panel = false; this.onizleme = false; this.surukle = null; this.sonBolge = "";
    this.tuval = b.$("holo"); this.x = this.tuval.getContext("2d");
    this.k = 1; this.W = 0; this.H = 0;
    this.kartT = null; this.balonT = null;
    this.rozetKur();
    window.addEventListener("resize", () => { if (this.acik) { this.boyutla(); this.yerlesim(); } });
  }

  // ------------------------------------------------------------ yerlesim
  etkin(acik) {
    this.acik = !!acik;
    document.body.classList.toggle("bindirme", this.acik);
    if (this.acik) { this.boyutla(); this.yerlesim(); } else this.temizle(true);
  }
  ayarla(ayar) { this.ayar = ayar || {}; }
  ekranAyarla(ekran) { if (ekran && ekran.monitor) this.monitor = ekran.monitor; }
  boyutla() {
    const k = Math.min(window.devicePixelRatio || 1, 1.5);
    this.W = window.innerWidth; this.H = window.innerHeight; this.k = k;
    this.tuval.width = Math.max(1, Math.round(this.W * k)); this.tuval.height = Math.max(1, Math.round(this.H * k));
    this.x.setTransform(k, 0, 0, k, 0, 0);
    this.kirli = null;
  }
  // gizle (Go, tam ekran Direct3D uygulamasi): cizim durur, tuval bos kalir.
  gizle(g) { this.gizli = !!g; if (this.gizli) this.temizle(true); }

  rozetKur() {
    const r = this.b.$("rozetB");
    this.rozet = r;
    const tut = this.b.$("rbTut");
    tut.addEventListener("pointerdown", (e) => {
      if (!this.acik) return;
      const s = r.getBoundingClientRect();
      this.surukle = { dx: e.clientX - s.left, dy: e.clientY - s.top, id: e.pointerId };
      try { tut.setPointerCapture(e.pointerId); } catch (_) { /* yok say */ }
      e.preventDefault();
    });
    tut.addEventListener("pointermove", (e) => {
      if (!this.surukle) return;
      this.rozetKoy({ x: e.clientX - this.surukle.dx, y: e.clientY - this.surukle.dy });
      this.bolgeBildir(false, 160); // surukleme suresince genis bolge: imlec kacmasin
    });
    const bitir = () => {
      if (!this.surukle) return;
      this.surukle = null;
      const s = r.getBoundingClientRect();
      this.b.saklaYaz("maestro.el.rozet", JSON.stringify({ x: s.left / Math.max(1, this.W), y: s.top / Math.max(1, this.H) }));
      this.bolgeBildir(true);
    };
    tut.addEventListener("pointerup", bitir);
    tut.addEventListener("pointercancel", bitir);
  }
  rozetKoy(yer) {
    const s = this.rozet.getBoundingClientRect();
    // Calisma alaninin alti (gorev cubugu altta varsayilir; bindirme monitorun sol ustundedir).
    const alt = window.screen && window.screen.availHeight > 0 ? window.screen.availHeight + (window.screen.availTop || 0) - (window.screen.top || 0) : this.H;
    const p = rozetYeri(yer, s.width || 320, s.height || 34, this.W, this.H, alt);
    this.rozet.style.left = p.x + "px"; this.rozet.style.top = p.y + "px"; this.rozet.style.right = "auto";
    this.panelYerlestir();
  }
  yerlesim() {
    let kayit = null;
    try { kayit = JSON.parse(this.b.saklaOku("maestro.el.rozet") || "null"); } catch (_) { kayit = null; }
    this.rozetKoy(kayit && Number.isFinite(kayit.x) ? { x: kayit.x * this.W, y: kayit.y * this.H } : null);
    this.bolgeBildir(true);
  }
  panelAc(acik) {
    this.panel = !!acik;
    this.panelYerlestir();
    requestAnimationFrame(() => this.bolgeBildir(true));
  }
  onizlemeAc(acik) {
    this.onizleme = !!acik;
    this.b.$("onizleme").classList.toggle("gizli", this.acik && !this.onizleme);
    this.panelYerlestir();
    this.b.$("rbOnizle").classList.toggle("acik", this.onizleme);
  }
  panelYerlestir() {
    if (!this.acik) return;
    const r = this.rozet.getBoundingClientRect();
    const panel = this.b.$("panel"), on = this.b.$("onizleme");
    if (this.panel) {
      const p = panelYeri({ x: r.left, y: r.top }, r.width, r.height, 420, Math.min(600, this.H - 80), this.W, this.H);
      panel.style.left = p.x + "px"; panel.style.top = p.y + "px"; panel.style.height = Math.min(600, this.H - 80) + "px";
    }
    if (this.onizleme) {
      // Onizleme rozetin altina (panel aciksa panelin soluna).
      let x = r.left + r.width - 256, y = r.top + r.height + 8;
      if (y + 144 > this.H - 8) y = r.top - 144 - 8; // rozet altta: onizleme ustune
      if (this.panel) { const ps = panel.getBoundingClientRect(); x = ps.left - 256 - 8; y = ps.top; }
      const q = rozetYeri({ x, y }, 256, 144, this.W, this.H);
      on.style.left = q.x + "px"; on.style.top = q.y + "px";
    }
  }
  // bolgeBildir: tiklanabilir bolgeler (CSS pikseli): rozet ve acikken panel.
  bolgeBildir(zorla, pay = 6) {
    if (!this.acik) return;
    const l = [];
    const ekle = (el) => { const s = el.getBoundingClientRect(); if (s.width > 0 && s.height > 0) l.push(bolgeGenislet({ x: s.left, y: s.top, w: s.width, h: s.height }, pay, this.W, this.H)); };
    ekle(this.rozet);
    if (this.panel) ekle(this.b.$("panel"));
    const v = { dpr: window.devicePixelRatio || 1, bolgeler: l.map(b => ({ x: +b.x.toFixed(1), y: +b.y.toFixed(1), w: +b.w.toFixed(1), h: +b.h.toFixed(1) })) };
    const j = JSON.stringify(v);
    if (!zorla && j === this.sonBolge) return;
    this.sonBolge = j;
    this.b.yolla("bindirme_bolgeleri", v);
  }

  // ------------------------------------------------------------ rozet, kart, balon
  rozetGuncelle(durum, eller, kip) {
    if (!this.acik) return;
    const d = this.b.$("rbDurum");
    d.textContent = { ETKIN: "ETKİN", DURAKLADI: "DURAKLADI", BEKLEME: "BEKLEME" }[durum] || durum;
    d.dataset.durum = durum;
    this.b.$("rbEl").textContent = "✋" + (eller || 0);
    this.b.$("rbKip").textContent = kip === "gercek" ? "" : "ALIŞTIRMA";
    this.b.$("rbKip").hidden = kip === "gercek";
    if (this.rozet.getBoundingClientRect().right > this.W) this.rozetSigdir();
  }
  // rozetSigdir: icerik (mikrofon yazisi) uzayinca rozet ekrandan tasmasin.
  rozetSigdir() {
    if (!this.acik || this.surukle) return;
    const s = this.rozet.getBoundingClientRect();
    this.rozetKoy({ x: s.left, y: s.top });
    this.bolgeBildir(false);
  }
  // mikDurumu (Go'nun mik_durum'u): masa penceresinin mikrofonu.
  mikDurumu(v) {
    const once = this.mik;
    this.mik = { bilinen: !!v.bilinen, acik: !!v.acik, el: !!v.el, not: v.not || "" };
    const e = this.b.$("rbMik");
    e.classList.toggle("kapali", this.mik.bilinen && !this.mik.acik);
    e.textContent = !this.mik.bilinen ? "🎙 —" : this.mik.acik ? "🎙 açık" : "🎙 KAPALI" + (this.mik.el ? " (el)" : "") + " · alkış dinleniyor";
    e.title = !this.mik.bilinen ? (this.mik.not || "masa penceresi yok") : this.mik.acik ? "Masa penceresi sizi dinliyor" :
      "Konuşma tanımaya ses gitmiyor; çift alkış yine dinleniyor (tepsideki dinleyici). Başparmak yukarı tutun: açılır.";
    this.rozetSigdir();
    if (once.bilinen && once.acik !== this.mik.acik) {
      this.flas(this.mik.acik ? "🎙 Mikrofon açıldı" : "🎙 Mikrofon kapandı · alkış dinleniyor", true, 1600);
    }
    requestAnimationFrame(() => this.bolgeBildir(false));
  }
  kartGoster(ayar, sure = KART_MS) {
    const k = this.b.$("kart"), l = this.b.$("kartListe");
    l.textContent = "";
    for (const o of hareketKarti(ayar)) {
      const s = document.createElement("div"); s.className = "kart-oge";
      const i = document.createElement("span"); i.className = "kart-simge"; i.textContent = o.simge;
      const m = document.createElement("div");
      const b = document.createElement("b"); b.textContent = o.baslik;
      const a = document.createElement("span"); a.textContent = o.aciklama;
      m.append(b, a); s.append(i, m); l.append(s);
    }
    k.hidden = false; k.classList.remove("sonuyor");
    clearTimeout(this.kartT);
    this.kartT = setTimeout(() => { k.classList.add("sonuyor"); this.kartT = setTimeout(() => { k.hidden = true; }, 700); }, sure);
  }
  balon(metin, sure = 5000) {
    const e = this.b.$("balon");
    e.textContent = metin; e.hidden = false;
    clearTimeout(this.balonT);
    this.balonT = setTimeout(() => { e.hidden = true; }, sure);
  }
  flas(metin, iyi = true, sure = 1200) {
    this.flaslar.push({ metin, iyi, bitis: performance.now() + sure });
    if (this.flaslar.length > 3) this.flaslar.shift();
  }

  // ------------------------------------------------------------ cizim
  temizle(hepsi) {
    const x = this.x;
    if (hepsi || !this.kirli) x.clearRect(0, 0, this.W, this.H);
    else { const d = this.kirli; x.clearRect(d.x0 - 4, d.y0 - 4, d.x1 - d.x0 + 8, d.y1 - d.y0 + 8); }
    this.kirli = null;
  }
  isaretle(cx, cy, r) {
    const d = this.yeniKirli || (this.yeniKirli = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity });
    d.x0 = Math.min(d.x0, cx - r); d.y0 = Math.min(d.y0, cy - r); d.x1 = Math.max(d.x1, cx + r); d.y1 = Math.max(d.y1, cy + r);
  }

  // ciz: o karenin hologrami. izleme: ElIzleyici ciktisi (eller), c: denetleyici
  // ciktisi (durum, hedef, gosterge), s: { imlec (Go, fiziksel), kamera {genislik, yukseklik} }.
  ciz(izleme, c, s) {
    if (!this.acik || this.gizli) return;
    const simdi = performance.now();
    this.flaslar = this.flaslar.filter(f => f.bitis > simdi);
    const g = (c && c.gosterge) || {};
    const bos = !izleme.eller.length && !g.halka && !this.flaslar.length && !(g.kalibrasyon && !g.kalibrasyon.bitti);
    if (bos && !this.kirli) return; // onceki kare de bostu: dokunma
    this.temizle(false);
    this.yeniKirli = null;
    if (!bos) this.cizKare(izleme, c, g, s);
    this.kirli = this.yeniKirli;
  }

  cizKare(izleme, c, g, s) {
    const x = this.x, a = this.ayar;
    const renk = RENKLER[a.bindirme_renk] || RENKLER.camgobegi;
    const p0 = durumParlakligi(c.durum, a.bindirme_saydamlik);
    const kamW = (s.kamera && s.kamera.genislik) || 640, kamH = (s.kamera && s.kamera.yukseklik) || 360;
    // Tek kaynak: imlec (mutlak kipte) de bu eslemeyle hesaplanir (el-mantik).
    const e = hologramEslemesi(a, kamW, kamH, this.W, this.H);
    // Kenar (kavrama) parlamasi: elin kutusu kadrajin kenar bandinda.
    if (g.kenar || g.kavrama) this.kenarCiz(kenarlar(g.kutu, a.kenar_bandi), g.kavrama);
    for (const el of izleme.eller) {
      const p = el.el.lm.map(q => kameradanEkrana(q, e));
      const surukleme = el.birincil && (g.basili || (g.surukHazir && g.bekleyen));
      const r = surukleme ? KEHRIBAR : el.birincil ? renk.ana : renk.ikinci;
      const parl = el.birincil ? p0 : p0 * 0.75;
      this.elCiz(p, r, parl, el.birincil);
      if (el.birincil) {
        if (g.cimdikSol !== null && g.cimdikSol !== undefined) this.cimdikCiz(p, g, r, parl);
        if (g.mik) this.mikCiz(p, g.mik, renk.ana);
      }
    }
    // Imlec hedefi ve elden imlece isin (imlec onceliklidir: halka imlecin
    // gercek yerindedir; iskelet elin kadrajdaki yeridir). Mutlak kipte imlec
    // elin capasinin ustundedir: isin cizilmez.
    const imlec = c.durum === DURUM.ETKIN && c.hedef ? c.hedef : s.imlec;
    if (imlec) {
      const m = ekrandakiImlec(imlec, this.monitor, window.devicePixelRatio || 1);
      if (m.x > -40 && m.y > -40 && m.x < this.W + 40 && m.y < this.H + 40) {
        const isin = imlecKipi(a) === "goreli" && g.capa && izleme.eller.some(el => el.birincil);
        const capa = isin ? aynaliKameradanEkrana(g.capa, e) : null;
        this.hedefCiz(m, capa, c.durum, g.basili ? KEHRIBAR : renk.ana, p0);
      }
    }
    if (g.halka) this.halkaCiz(g.halka, g, e, renk);
    if (g.ikiEl && g.ikiEl.noktalar && g.ikiEl.noktalar.length === 2) this.ikiElCiz(g.ikiEl, e, renk.ana);
    if (g.kalibrasyon && !g.kalibrasyon.bitti) this.kalibrasyonCiz(g.kalibrasyon);
    let y = Math.max(90, this.H * 0.16);
    for (const f of this.flaslar) {
      x.font = `bold 34px ${EMOJI}`; x.textAlign = "center"; x.textBaseline = "middle";
      const w = x.measureText(f.metin).width + 48;
      x.fillStyle = "rgba(4,8,14,.62)"; this.yuvarlak(this.W / 2 - w / 2, y - 30, w, 60, 16); x.fill();
      x.fillStyle = f.iyi ? "#ffffff" : rgba(HATA, 1); x.fillText(f.metin, this.W / 2, y + 1);
      this.isaretle(this.W / 2, y, w / 2 + 6);
      y += 72;
    }
    x.textAlign = "start"; x.textBaseline = "alphabetic";
  }

  elCiz(p, r, parl, birincil) {
    const x = this.x;
    // Avuc: cok silik dolgu (hologram govdesi).
    x.beginPath();
    AVUC.forEach((i, k) => (k ? x.lineTo(p[i].x, p[i].y) : x.moveTo(p[i].x, p[i].y)));
    x.closePath(); x.fillStyle = rgba(r, 0.08 * parl); x.fill();
    // Kemikler: genis silik parilti + orta + ince parlak cekirdek (shadowBlur yok: pahali).
    for (const [w, al] of birincil ? [[14, 0.10], [7, 0.28], [2.6, 0.95]] : [[10, 0.08], [5, 0.22], [2, 0.8]]) {
      x.lineWidth = w; x.lineCap = "round"; x.strokeStyle = rgba(r, al * parl);
      x.beginPath();
      for (const [i, j] of BAGLANTILAR) { x.moveTo(p[i].x, p[i].y); x.lineTo(p[j].x, p[j].y); }
      x.stroke();
    }
    x.fillStyle = rgba(r, 0.9 * parl);
    for (const q of p) { x.beginPath(); x.arc(q.x, q.y, birincil ? 3.2 : 2.6, 0, 2 * Math.PI); x.fill(); }
    // Parmak ucu parilti.
    for (const i of UCLAR) {
      const q = p[i], gr = x.createRadialGradient(q.x, q.y, 0, q.x, q.y, 16);
      gr.addColorStop(0, rgba(r, 0.75 * parl)); gr.addColorStop(1, rgba(r, 0));
      x.fillStyle = gr; x.beginPath(); x.arc(q.x, q.y, 16, 0, 2 * Math.PI); x.fill();
    }
    for (const q of p) this.isaretle(q.x, q.y, 20);
  }

  // cimdikCiz: basparmak ile isaret ucunun ortasinda dolan halka (uclar
  // yaklastikca dolar, basinca dolu, SURUKLE hazirken mavi yazi).
  cimdikCiz(p, g, r, parl) {
    const x = this.x, a = this.ayar;
    const m = { x: (p[N.BAS_UC].x + p[N.ISARET_UC].x) / 2, y: (p[N.BAS_UC].y + p[N.ISARET_UC].y) / 2 };
    const dolu = Math.min(Math.max((a.yaklasma - g.cimdikSol) / Math.max(1e-6, a.yaklasma - a.kapanma), 0), 1);
    if (!(dolu > 0) && !g.basili && !g.bekleyen) return;
    x.lineWidth = 4;
    x.strokeStyle = "rgba(255,255,255,.16)"; x.beginPath(); x.arc(m.x, m.y, 20, 0, 2 * Math.PI); x.stroke();
    x.strokeStyle = g.basili ? rgba(KEHRIBAR, 1) : rgba(r, Math.max(0.6, parl));
    x.beginPath(); x.arc(m.x, m.y, 20, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * (g.basili || g.bekleyen ? 1 : dolu)); x.stroke();
    if (g.surukHazir) { x.font = `bold 16px ${YAZI}`; x.fillStyle = rgba(KEHRIBAR, 1); x.fillText("SÜRÜKLE", m.x + 26, m.y + 6); }
    this.isaretle(m.x + 40, m.y, 64);
  }

  // mikCiz: basparmak ucunda mikrofon isaretinin dolan halkasi.
  mikCiz(p, mk, r) {
    const x = this.x, u = p[N.BAS_UC];
    const c = { x: u.x, y: u.y + (mk.yon === "kapat" ? 46 : -46) };
    x.fillStyle = "rgba(4,8,14,.6)"; x.beginPath(); x.arc(c.x, c.y, 30, 0, 2 * Math.PI); x.fill();
    x.lineWidth = 5; x.strokeStyle = mk.yon === "kapat" ? rgba(HATA, 0.95) : rgba(r, 0.95);
    x.beginPath(); x.arc(c.x, c.y, 30, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * (mk.ilerleme || 0)); x.stroke();
    x.font = `22px ${EMOJI}`; x.textAlign = "center"; x.textBaseline = "middle"; x.fillStyle = "#fff";
    x.fillText("🎙", c.x, c.y - 2);
    x.font = `bold 15px ${YAZI}`;
    x.fillText(mk.yon === "kapat" ? "mikrofonu kapat" : "mikrofonu aç", c.x, c.y + (mk.yon === "kapat" ? 48 : -48));
    x.textAlign = "start"; x.textBaseline = "alphabetic";
    this.isaretle(c.x, c.y, 90);
  }

  hedefCiz(m, capa, durum, r, parl) {
    const x = this.x;
    if (capa && durum === DURUM.ETKIN && Math.hypot(capa.x - m.x, capa.y - m.y) > 40) {
      // Elden imlece isin (Meta/Magic Leap el isini gibi): goreli kipte imlec
      // elin kadrajdaki yerinden ayridir; isin hangi imleci surdugunu gosterir.
      x.setLineDash([6, 8]); x.lineWidth = 2; x.strokeStyle = rgba(r, 0.38 * parl);
      x.beginPath(); x.moveTo(capa.x, capa.y); x.lineTo(m.x, m.y); x.stroke(); x.setLineDash([]);
      this.isaretle(Math.min(capa.x, m.x), Math.min(capa.y, m.y), 4);
      this.isaretle(Math.max(capa.x, m.x), Math.max(capa.y, m.y), 4);
    }
    const al = durum === DURUM.ETKIN ? 0.95 : 0.4;
    x.lineWidth = 2.5; x.strokeStyle = rgba(r, al * Math.max(parl, 0.5));
    x.beginPath(); x.arc(m.x, m.y, 15, 0, 2 * Math.PI); x.stroke();
    x.beginPath();
    for (const [dx, dy] of [[0, -1], [1, 0], [0, 1], [-1, 0]]) { x.moveTo(m.x + dx * 20, m.y + dy * 20); x.lineTo(m.x + dx * 27, m.y + dy * 27); }
    x.stroke();
    this.isaretle(m.x, m.y, 30);
  }

  kenarCiz(k, kavrama) {
    const x = this.x, b = 26, r = kavrama ? KEHRIBAR : HATA;
    const bant = (x0, y0, x1, y1, w, h) => {
      const gr = x.createLinearGradient(x0, y0, x1, y1);
      gr.addColorStop(0, rgba(r, 0.55)); gr.addColorStop(1, rgba(r, 0));
      x.fillStyle = gr; x.fillRect(Math.min(x0, x1), Math.min(y0, y1), w, h);
    };
    if (k.sol) { bant(0, 0, b, 0, b, this.H); this.isaretle(b / 2, this.H / 2, Math.max(b, this.H / 2)); }
    if (k.sag) { bant(this.W, 0, this.W - b, 0, b, this.H); this.isaretle(this.W - b / 2, this.H / 2, Math.max(b, this.H / 2)); }
    if (k.ust) { bant(0, 0, 0, b, this.W, b); this.isaretle(this.W / 2, b / 2, Math.max(b, this.W / 2)); }
    if (k.alt) { bant(0, this.H, 0, this.H - b, this.W, b); this.isaretle(this.W / 2, this.H - b / 2, Math.max(b, this.W / 2)); }
    if (kavrama) {
      x.font = `bold 22px ${YAZI}`; x.textAlign = "center"; x.fillStyle = rgba(KEHRIBAR, 1);
      x.fillText("KAVRAMA — eli ortaya getirin", this.W / 2, this.H - 40); x.textAlign = "start";
      this.isaretle(this.W / 2, this.H - 46, 200);
    }
  }

  // halkaCiz: buyuk halka menu (cap ekran yuksekliginin ~%40'i), elin
  // ekrandaki yerinde (ekrana sigacak bicimde). Aday: elin uzerinde dolan yay.
  halkaCiz(h, g, e, renk) {
    const x = this.x, a = this.ayar;
    if (h.durum === "aday") {
      if (!g.capa) return;
      const c = aynaliKameradanEkrana(g.capa, e);
      x.lineWidth = 7; x.strokeStyle = rgba(renk.ana, 0.95);
      x.beginPath(); x.arc(c.x, c.y, 52, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * (h.ilerleme || 0)); x.stroke();
      x.font = `bold 15px ${YAZI}`; x.textAlign = "center"; x.fillStyle = "#fff"; x.fillText("halka menü", c.x, c.y + 76); x.textAlign = "start";
      this.isaretle(c.x, c.y, 90);
      return;
    }
    if (!h.merkez) return;
    const cap = halkaCapi(this.W, this.H), R = cap / 2, r0 = R * 0.3;
    const c = halkaYeri(aynaliKameradanEkrana(h.merkez, e), cap, this.W, this.H);
    const ogeler = halkaOgeleri(h.menu), aci = dilimAcilari(ogeler.length);
    x.fillStyle = "rgba(4,8,14,.58)"; x.beginPath(); x.arc(c.x, c.y, R + 8, 0, 2 * Math.PI); x.fill();
    x.textAlign = "center"; x.textBaseline = "middle";
    ogeler.forEach((o, i) => {
      const { a0, a1, orta } = aci[i], sec = i === h.secili;
      x.beginPath(); x.arc(c.x, c.y, R, a0, a1); x.arc(c.x, c.y, r0, a1, a0, true); x.closePath();
      x.fillStyle = sec ? rgba(renk.ana, 0.55) : o ? "rgba(255,255,255,.07)" : "rgba(255,255,255,.02)"; x.fill();
      x.lineWidth = 1.5; x.strokeStyle = rgba(renk.ana, 0.45); x.stroke();
      if (!o) return;
      const rm = (r0 + R) / 2, cx = c.x + rm * Math.cos(orta), cy = c.y + rm * Math.sin(orta);
      x.font = `${Math.round(R * 0.17)}px ${EMOJI}`; x.fillStyle = "#fff"; x.fillText(o.simge, cx, cy - R * 0.07);
      x.font = `bold ${Math.max(13, Math.round(R * 0.068))}px ${YAZI}`; x.fillStyle = sec ? "#ffffff" : "rgba(235,242,255,.92)";
      x.fillText(o.ad, cx, cy + R * 0.1);
      if (o.ic === "ayar" && o.ayar) {
        const ac = a[o.ayar] === "acik";
        x.font = `bold ${Math.max(11, Math.round(R * 0.055))}px ${YAZI}`; x.fillStyle = ac ? "#7dffb0" : "rgba(200,210,225,.75)";
        x.fillText(ac ? "● açık" : "○ kapalı", cx, cy + R * 0.19);
      } else if (o.ic === "imlec_kipi") {
        x.font = `bold ${Math.max(11, Math.round(R * 0.055))}px ${YAZI}`; x.fillStyle = "rgba(200,210,225,.85)";
        x.fillText(imlecKipi(a) === "mutlak" ? "mutlak (elde)" : "göreli", cx, cy + R * 0.19);
      } else if (o.ic === "kamera") {
        x.font = `bold ${Math.max(11, Math.round(R * 0.055))}px ${YAZI}`; x.fillStyle = "rgba(200,210,225,.85)";
        x.fillText(a.kamera_adi ? kisaAd(a.kamera_adi, 16) : "otomatik", cx, cy + R * 0.19);
      } else if (o.id === "mikrofon" && this.mik.bilinen) {
        x.font = `bold ${Math.max(11, Math.round(R * 0.055))}px ${YAZI}`; x.fillStyle = this.mik.acik ? "#7dffb0" : "#ff8a80";
        x.fillText(this.mik.acik ? "● dinliyor" : "○ kapalı", cx, cy + R * 0.19);
      }
      if (sec && h.alt_ilerleme > 0 && (o.alt || o.geri)) {
        x.lineWidth = 6; x.strokeStyle = rgba(renk.ana, 1);
        x.beginPath(); x.arc(c.x, c.y, R + 4, a0, a0 + (a1 - a0) * h.alt_ilerleme); x.stroke();
      }
    });
    // Merkez: halkanin adi ve secim (merkezde birakmak iptal).
    x.fillStyle = "rgba(4,8,14,.72)"; x.beginPath(); x.arc(c.x, c.y, r0 - 4, 0, 2 * Math.PI); x.fill();
    const baslik = h.menu === "ana" ? "Maestro" : (UST_AD[h.menu] || "Geri");
    x.font = `bold ${Math.max(14, Math.round(r0 * 0.24))}px ${YAZI}`; x.fillStyle = rgba(renk.ana, 1);
    x.fillText(baslik, c.x, c.y - r0 * 0.28);
    const sec = h.secili >= 0 ? ogeler[h.secili] : null;
    x.font = `bold ${Math.max(12, Math.round(r0 * 0.17))}px ${YAZI}`;
    x.fillStyle = h.durum === "bekle" ? "rgba(235,242,255,.9)" : sec ? "#ffffff" : "#ff8a80";
    const alt = h.durum === "bekle" ? "çimdikle, seç" : sec ? (sec.kisayol ? (KISAYOLLAR[sec.kisayol] || sec.ad) : sec.ad) : "bırak: iptal";
    x.fillText(alt, c.x, c.y + r0 * 0.12);
    x.font = `${Math.max(11, Math.round(r0 * 0.13))}px ${YAZI}`; x.fillStyle = "rgba(200,210,225,.8)";
    x.fillText(h.durum === "bekle" ? "yumruk: kapat" : "yön + bırak", c.x, c.y + r0 * 0.42);
    x.textAlign = "start"; x.textBaseline = "alphabetic";
    this.isaretle(c.x, c.y, R + 14);
  }

  ikiElCiz(ik, e, r) {
    const x = this.x;
    const [p, q] = ik.noktalar.map(n => aynaliKameradanEkrana(n, e));
    x.lineWidth = ik.durum === "etkin" ? 5 : 3; x.setLineDash(ik.durum === "aday" ? [10, 10] : []);
    x.strokeStyle = rgba(r, ik.durum === "etkin" ? 0.95 : 0.6);
    x.beginPath(); x.moveTo(p.x, p.y); x.lineTo(q.x, q.y); x.stroke(); x.setLineDash([]);
    const m = { x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 };
    const etiket = { yakinlastir: "🔍 " + (ik.adim > 0 ? "+" : "") + (ik.adim ?? ""), pencere: "⤢ pencere", tasi: "✊ taşı" }[ik.tur] || "";
    x.font = `bold 26px ${EMOJI}`; x.fillStyle = "#fff"; x.textAlign = "center"; x.fillText(etiket, m.x, m.y - 18); x.textAlign = "start";
    this.isaretle(Math.min(p.x, q.x), Math.min(p.y, q.y) - 40, 10);
    this.isaretle(Math.max(p.x, q.x), Math.max(p.y, q.y), 10);
  }

  kalibrasyonCiz(k) {
    const x = this.x, w = Math.min(640, this.W - 40), h = 150, x0 = (this.W - w) / 2, y0 = this.H * 0.62;
    x.fillStyle = "rgba(4,8,14,.72)"; this.yuvarlak(x0, y0, w, h, 16); x.fill();
    x.font = `bold 26px ${YAZI}`; x.fillStyle = "#fff"; x.fillText(`KALİBRASYON ${k.adim + 1}/3`, x0 + 24, y0 + 40);
    x.font = `22px ${YAZI}`; x.fillText(k.yonerge + (k.ad === "cimdik" ? ` (${k.dongu}/3)` : ""), x0 + 24, y0 + 78);
    x.fillStyle = "rgba(255,255,255,.15)"; x.fillRect(x0 + 24, y0 + h - 36, w - 48, 12);
    x.fillStyle = "#57d6ff"; x.fillRect(x0 + 24, y0 + h - 36, (w - 48) * (k.ilerleme || 0), 12);
    this.isaretle(x0 + w / 2, y0 + h / 2, w / 2 + 6);
  }

  yuvarlak(x0, y0, w, h, r) {
    const x = this.x;
    x.beginPath(); x.moveTo(x0 + r, y0); x.arcTo(x0 + w, y0, x0 + w, y0 + h, r); x.arcTo(x0 + w, y0 + h, x0, y0 + h, r);
    x.arcTo(x0, y0 + h, x0, y0, r); x.arcTo(x0, y0, x0 + w, y0, r); x.closePath();
  }
}
