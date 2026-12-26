// HOLOGRAM-SAF-BAS
export function asama(v, bas, son) {
  const k = Math.max(0, Math.min(1, (v - bas) / (son - bas)));
  return k * k * (3 - 2 * k);
}

export function arkGeometri() {
  const phi = (1 + Math.sqrt(5)) / 2;
  const verts = [], edges = [], ortalar = new Map();
  const birim = p => p.map(v => v / Math.hypot(...p));
  for (const a of [-1, 1]) {
    for (const b of [-phi, phi]) verts.push(birim([0,a,b]), birim([b,0,a]), birim([a,b,0]));
  }
  function orta(i, j) {
    const anahtar = Math.min(i, j) * 12 + Math.max(i, j);
    if (!ortalar.has(anahtar)) {
      ortalar.set(anahtar, verts.length);
      verts.push(birim(verts[i].map((v, n) => v + verts[j][n])));
    }
    return ortalar.get(anahtar);
  }
  const komsu = (i, j) => Math.hypot(...verts[i].map((v,n) => v - verts[j][n])) < 1.1;
  for (let i = 0; i < 12; i++) {
    for (let j = i + 1; j < 12; j++) {
      if (!komsu(i, j)) continue;
      const a = orta(i, j);
      edges.push([i,a], [a,j]);
      for (let k = j + 1; k < 12; k++) {
        if (!komsu(i, k) || !komsu(j, k)) continue;
        const b = orta(j, k), c = orta(k, i);
        edges.push([a,b], [b,c], [c,a]);
      }
    }
  }
  return {verts, edges};
}

// Dönüş katsayılarını her nokta yerine her yörünge için bir kez hesapla.
function donus(yaw, tilt, roll) {
  return [Math.cos(yaw), Math.sin(yaw), Math.cos(tilt), Math.sin(tilt), Math.cos(roll), Math.sin(roll)];
}
export function izdusum([x,y,z], r, [ca,sa,cb,sb,cd,sd]) {
  const X = x*ca - z*sa, Z = x*sa + z*ca;
  const Y = y*cb - Z*sb, derinlik = y*sb + Z*cb;
  const k = r / (1 - .116*derinlik);
  return [(X*cd - Y*sd)*k, (Y*cd + X*sd)*k, derinlik];
}
export function agirlikAdimi(v, hedef, dt) {
  return v + (hedef-v) * -Math.expm1(-8*Math.max(0, dt));
}

const kipler = {
  kopuk: ['–', 'Bağlantı yok'], duyuyor: ['Dinleme', 'Sizi duyuyorum'],
  konusuyor: ['Konuşma', 'Konuşuyorum'], onay: ['Düşünme', 'Onayınızı bekliyor'],
  dinliyor: ['Dinleme', 'Dinliyorum'], dusunuyor: ['Düşünme', 'Düşünüyorum'],
  yanit: ['Konuşma (sessiz)', 'Yanıtlıyorum'], uyku: ['Hazır', 'Maestro ile uyanır'],
  hazir: ['Hazır', 'Hazırım'], parti: ['Parti', 'Parti modu']
};
function kipAdi(s) {
  const mod = s.kip ?? s.mod;
  if (s.bagli === false || s.eksik >= 2 || mod === 'kopuk') return 'kopuk';
  if (mod === 'duyuyor' || mod === 'konusuyor') return mod;
  if (s.onay > 0 || mod === 'onay') return 'onay';
  if (mod === 'dinliyor') return mod;
  if (s.yanit || mod === 'yanit') return 'yanit';
  if (mod === 'dusunuyor' || mod === 'anliyor') return 'dusunuyor';
  if (s.parti || mod === 'parti') return 'parti';
  return mod === 'uyku' ? mod : 'hazir';
}
export function kipCoz(s = {}) {
  const kip = kipAdi(s), [gosterge, baslik] = kipler[kip];
  let alt = '';
  if (kip === 'kopuk') alt = 'yeniden bağlanıyor';
  else if (s.hata) alt = s.hata;
  else if (kip === 'onay') alt = (s.onay || 1) + ' kart';
  else if (kip === 'duyuyor') alt = s.canliYazi || '';
  else if (kip === 'dusunuyor') alt = s.orkestra || '';
  else if (kip === 'hazir') alt = s.ajan > 0 ? s.ajan + ' alt ajan çalışıyor' : 'orkestra hazır · yük ' + (s.yuk ?? 0);
  if (s.ipucu && !s.hata && ['hazir', 'uyku', 'dinliyor'].includes(kip)) alt = s.ipucu;
  return {kip, gosterge, baslik, alt, rozet: Boolean(s.onay > 0 || kip === 'onay' || s.otoOnay || s.tonKilidi)};
}
// Başlığın altındaki açıklama kart sayısını zaten söylüyorsa rozet onu yinelemez.
export function rozetMetni(s, alt) {
  const kart = s.onay > 0 && s.onay + ' kart';
  return [kart !== alt && kart, s.otoOnay && 'Oto onay'].filter(Boolean).join(' · ');
}
const duygular = {
  nese: ['Mutlu', 1, 42], uzuntu: ['Üzgün', 1, 225], heyecan: ['Heyecanlı', 1, 322],
  ofke: ['Endişeli', 1, 268], saskinlik: ['Heyecanlı', .5, 322]
};
export function duyguEsle(ad) {
  const anahtar = String(ad ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ı/g, 'i');
  return Object.hasOwn(duygular, anahtar) ? [...duygular[anahtar]] : ['Sakin', 0, 193];
}
export function tonSec(s = {}) {
  const mod = s.kip ?? s.mod;
  if (mod === 'duyuyor') return 140;
  const [, siddet, ton] = duyguEsle(s.duygu);
  if (siddet) return ton;
  if (s.onay > 0 || mod === 'onay') return 40;
  if (s.bagli === false || s.eksik >= 2 || mod === 'kopuk') return 215;
  if (mod === 'uyku') return 193;
  return s.otoOnay || s.tonKilidi ? 358 : 190;
}
// Otomatik düşüş en çok kademe 1'e iner; 0 yalnız hareketi azalt ya da elle seçimdir.
// Kısa takılma %90'lık değere girmez; yalnız sürekli yavaşlık bir kademe indirir.
export function kademeKarari(k, ornekler, hedef) {
  const uygun = ornekler.filter(o => o.aralik > 0 && o.aralik <= 250);
  if (k < 2 || !uygun.length) return k;
  const aralar = uygun.map(o => o.aralik).sort((a,b) => a-b);
  const ortalama = uygun.reduce((n,o) => n+o.cizim, 0) / uygun.length;
  return k - Number(ortalama > 8 || aralar[Math.ceil(.9*aralar.length)-1] > hedef*1.6);
}
// Birim üçgenin sağ yarısı: üst kenarın ortasından sağ köşeye, oradan alt tepeye.
// u 0..1 yol payıdır; dışa bakan dik köşelerde yumuşakça döner. Dönüş [x, y, nx, ny].
const ucKenar = Math.hypot(1,1.723), ucYari = 1+ucKenar;
export function ucgenKontur(u) {
  const s = Math.max(0,Math.min(1,u))*ucYari, e = (s-1)/ucKenar;
  const x = s <= 1 ? s : 1-e, y = s <= 1 ? -.575 : -.575+1.723*e;
  const yan = Math.atan2(1,1.723), aci = -Math.PI/2+(yan+Math.PI/2)*asama(s,.7,1.3)+(Math.PI/2-yan)*asama(s,ucYari-.3,ucYari);
  return [x,y,Math.cos(aci),Math.sin(aci)];
}
// HOLOGRAM-SAF-SON

const tur = 2*Math.PI;
const ucgen = [[-1,-.575],[1,-.575],[0,1.148]];
let kabuk, ortuler, toz;
// Çizim tablolarını ilk tuval kurulurken hazırla.
function geometriHazirla() {
  if (kabuk) return;
  kabuk = arkGeometri();
  ortuler = [0,0,21,42].map((n,k) => Array.from({length:n}, (_,i) => {
    const boylam = Math.PI*i/n, son = k === 3 ? 76 : 38;
    return Array.from({length:son+1}, (_,j) => {
      const u = tur*j/son;
      return [Math.cos(u)*Math.cos(boylam), Math.sin(u), Math.cos(u)*Math.sin(boylam)];
    });
  }));
  toz = Array.from({length:600}, (_,i) => {
    const a = i*2.39996, r = .22 + (i%89)/73;
    return [Math.cos(a)*r*1.65, Math.sin(a)*r];
  });
}
function halka(g, r, a = 0, son = tur) {
  g.beginPath(); g.arc(0,0,r,a,son); g.stroke();
}
function ucgenYolu(g, olcek) {
  g.beginPath();
  for (const [x,y] of ucgen) g.lineTo(x*olcek,y*olcek);
  g.closePath();
}
function tikler(g, adet, r, kisa, uzun, egim = 0) {
  g.beginPath();
  for (let i = 0; i < adet; i++) {
    const a = i*tur/adet, dis = r + (i%6 ? kisa : uzun);
    g.moveTo(r*Math.cos(a), r*Math.sin(a));
    g.lineTo(dis*Math.cos(a+egim), dis*Math.sin(a+egim));
  }
  g.stroke();
}
function cizgi(g,x,y,u,v) { g.moveTo(x,y); g.lineTo(u,v); }

// Sabit yüzey ve göz bir kez, prizma ve hareketli ışıklar her karede çizilir.
function tauYuzeyi(g,q,renk) {
  g.save();
  ucgenYolu(g,1); g.clip();
  g.fillStyle = renk.cam; g.fill();
  if (q >= 2) {
    g.strokeStyle = renk.iz; g.lineWidth = .003;
    for (let j = 0; j < 3; j++) {
      g.rotate(tur/3); g.beginPath();
      for (let i = -7; i <= 8; i++) cizgi(g,-1,.139*i,1,.139*i);
      g.stroke();
    }
    for (let i = 0; i < 6; i++) halka(g,.56+i*.069);
  }
  g.fillStyle = renk.toz;
  for (let i = 0; i < (q >= 2 ? 280 : 60); i++) {
    const [x,y] = toz[i], s = .003 + i%5*.0017;
    g.fillRect(x*.57,y*.78,s,s);
  }
  g.restore();
  for (const [r,w,boya] of [[1.105,.004,renk.ince],[1,.060,renk.iz],[1,.025,renk.orta],
      [1,.010,renk.sicak],[.94,.004,renk.ince],[.86,.012,renk.orta],[.853,.004,renk.sicak]]) {
    ucgenYolu(g,r); g.strokeStyle = boya; g.lineWidth = w; g.stroke();
  }
  g.save();
  for (let j = 0; j < 3; j++) {
    g.beginPath();
    for (let i = 0; i < 48; i += q >= 2 ? 1 : 2) {
      const x = (i-23.5)*.035;
      cizgi(g,x,-.586,x,-.586-(i%6 ? .008 : .025));
    }
    g.strokeStyle = renk.ince; g.lineWidth = .004; g.stroke();
    g.beginPath(); cizgi(g,-.79,-.48,-.68,-.48);
    g.strokeStyle = renk.sicak; g.lineWidth = .012; g.stroke(); g.rotate(tur/3);
  }
  g.restore();
  g.beginPath(); g.arc(0,0,.397,0,tur); g.fillStyle = '#02070b'; g.fill();
  if (q >= 2) {
    // Gözün geniş renkli halesi sabit katmandadır; parlak yaylar üstünde döner.
    const hale = g.createRadialGradient(0,0,.25,0,0,.45);
    hale.addColorStop(0,'transparent'); hale.addColorStop(.32,renk.orta);
    hale.addColorStop(.5,renk.ana); hale.addColorStop(.68,renk.orta);
    hale.addColorStop(1,'transparent');
    g.fillStyle = hale; g.fillRect(-.45,-.45,.9,.9);
  }
  for (const [r,w,boya] of [[.492,.004,renk.ince],[.453,.009,renk.orta],[.404,.005,renk.ince],
      [.35,.084,renk.iz],[.35,.011,renk.sicak],[.325,.005,renk.ince],[.272,.006,renk.ince],
      [.259,.003,renk.orta],[.166,.004,renk.orta],[.126,.006,renk.ince]]) {
    g.strokeStyle = boya; g.lineWidth = w; halka(g,r);
  }
  g.lineWidth = .005; g.strokeStyle = renk.ince;
  tikler(g,q >= 2 ? 180 : 60,.42,.010,.029);
  if (q >= 2) {
    g.fillStyle = renk.toz;
    for (let i = 0; i < 360; i++) {
      const a = i*2.39996, r = .13+.136*Math.sqrt((i%83)/83);
      g.fillRect(r*Math.cos(a),r*Math.sin(a),.005,.005);
    }
  }
}
function prizma(g,t,q,koruma,renk,isik,ex = 0,ey = 0) {
  const yaw = .078*Math.sin(.61*t)+.16*ex, tilt = .064*Math.cos(.51*t)+.13*ey;
  if (q >= 2 && koruma > .001) {
    g.save(); g.globalAlpha *= koruma;
    for (let i = 1; i <= 14; i++) {
      const f = i/14*koruma;
      g.beginPath();
      for (const [x,y] of ucgen) {
        const k = (1+.115*f)/(1+.26*f*(x*yaw+y*tilt));
        g.lineTo(x*k+f*yaw, y*k+f*tilt);
      }
      g.closePath(); g.lineWidth = i === 14 ? .005 : .0024;
      g.strokeStyle = i === 14 ? renk.ince : renk.iz; g.stroke();
    }
    g.restore();
  }
  g.save();
  for (let j = 0; j < 3; j++) {
    isik(-1,-.575,.17);
    for (let i = 0; i < (q >= 2 ? 3 : 1); i++) {
      const x = ((i/3+t*.085+j*.134)%1)*1.88-.94;
      isik(x,-.575,.083);
      g.beginPath(); cizgi(g,x-.045,-.575,x+.045,-.575);
      g.lineWidth = .006; g.strokeStyle = renk.sicak; g.stroke();
    }
    g.rotate(tur/3);
  }
  g.restore();
  g.save(); g.rotate(-t*.18); g.lineWidth = .004; g.strokeStyle = renk.ince;
  tikler(g,q >= 2 ? 96 : 48,.398,.03,.067,.089); g.restore();
  for (let i = 0; i < (q >= 2 ? 7 : 2); i++) {
    g.beginPath();
    const r = .287+i*.012;
    for (let j = 0; j < 7; j++) {
      const a = j*tur/7+(i%2 ? 1 : -1)*t*(.48+i*.068)+i*.9;
      g.moveTo(r*Math.cos(a),r*Math.sin(a)); g.arc(0,0,r,a,a+.12+.32*(j%3)/2);
    }
    g.strokeStyle = i%3 ? renk.orta : renk.ince; g.lineWidth = .004+i%3*.002; g.stroke();
  }
  if (q >= 2) {
    g.save(); g.globalCompositeOperation = 'lighter';
    for (let j = 0; j < 7; j++) {
      const a = j*tur/7+t*.82;
      isik(.34*Math.cos(a),.34*Math.sin(a),.094);
      g.strokeStyle = renk.ince; g.lineWidth = .009; halka(g,.34,a,a+.093);
    }
    isik(0,0,.105+.057*Math.sin(2*t));
    g.restore();
  }
  isik(.342*Math.cos(t*.91),.342*Math.sin(t*.91),q >= 2 ? .245 : .16);
}
function ark(g, t, q, koruma, renk, isik, ex = 0, ey = 0) {
  const yon = donus(t*.46+.5*ex,.22+.52*Math.sin(t*.63)+.4*ey,t*.21);
  const koseler = kabuk.verts.map(v => {
    const dalga = Math.sin(3*v[1]+2*v[0]+1.84*t) + .55*Math.sin(4*v[2]-2*v[1]-2.12*t);
    return izdusum(v,.57*(1+.073*dalga),yon);
  });
  for (const on of [false,true]) {
    g.beginPath();
    for (const [i,j] of kabuk.edges) {
      const [x,y,z] = koseler[i], [u,v,d] = koseler[j];
      if ((z+d > 0) === on) cizgi(g,x,y,u,v);
    }
    if (on && q >= 2) {
      g.save(); g.globalCompositeOperation = 'lighter';
      g.strokeStyle = renk.iz; g.lineWidth = .034; g.stroke();
      g.strokeStyle = renk.orta; g.lineWidth = .013; g.stroke();
      g.restore();
    }
    g.strokeStyle = on ? renk.sicak : renk.orta;
    g.lineWidth = on ? .0055 : .0035; g.stroke();
  }
  for (const [x,y,z] of koseler) {
    if (z > .28) {
      isik(x,y,q >= 2 ? .084 : .032);
      if (q >= 2) {
        g.beginPath(); g.arc(x,y,.009,0,tur); g.fillStyle = renk.sicak; g.fill();
      }
    }
  }
  g.strokeStyle = renk.sicak; g.lineWidth = .007;
  const kristalDonus = donus(-.87*t,.56+.35*Math.sin(t),.19*Math.sin(.7*t));
  const kristal = [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]]
    .map(v => izdusum(v,.257,kristalDonus));
  g.beginPath();
  for (let i = 0; i < kristal.length; i++) {
    for (let j = i+1; j < kristal.length; j++) {
      if (Math.floor(i/2) === Math.floor(j/2)) continue;
      g.moveTo(kristal[i][0],kristal[i][1]); g.lineTo(kristal[j][0],kristal[j][1]);
    }
  }
  g.stroke();
  for (let j = 0; j < 3; j++) {
    g.save(); g.rotate(-.34+j*1.24+.21*Math.sin(t*.46));
    const r = .731+.083*j, b = 1.18+.21*Math.sin(.42*t+j);
    const dikey = r*Math.cos(b);
    g.strokeStyle = renk.orta; g.lineWidth = .004;
    g.beginPath(); g.ellipse(0,0,r,dikey,0,Math.PI,tur); g.stroke();
    g.strokeStyle = q >= 2 ? renk.sicak : renk.ince; g.lineWidth = .008;
    g.beginPath(); g.ellipse(0,0,r,dikey,0,0,j ? 2.62 : Math.PI); g.stroke();
    const a = t*(.67+j*.09)+j;
    isik(r*Math.cos(a),dikey*Math.sin(a),.14);
    g.restore();
  }
  for (let i = 0; i < 5; i++) {
    const a = t*(.14+i*.031)*(i%2 ? -1 : 1)+i*2.51;
    g.strokeStyle = i%2 ? renk.orta : renk.ince; g.lineWidth = .005;
    halka(g,.82+.023*i,a,a+1.18+i*.15);
  }
  for (let i = 0; i < 3; i++) {
    const a = t*.32+i*tur/3;
    g.lineWidth = .004; halka(g,.923,a,a+1.7);
    g.strokeStyle = renk.sicak; g.lineWidth = .01; halka(g,.924,a,a+.24);
    isik(.924*Math.cos(a),.924*Math.sin(a),.12);
  }
  if (koruma < .001) return;
  g.save(); g.globalAlpha *= koruma; g.strokeStyle = renk.orta; g.lineWidth = .003;
  const radius = .5 + .295*koruma;
  const don = donus(-t*.21,.56+.29*Math.cos(t*.38),-.55+.36*Math.sin(t*.28));
  g.beginPath();
  for (const hat of ortuler[q]) {
    for (let i = 0; i < hat.length; i++) {
      const [x,y] = izdusum(hat[i],radius,don);
      if (i === 0) g.moveTo(x,y);
      else g.lineTo(x,y);
    }
  }
  g.stroke();
  if (q >= 2) {
    g.rotate(-.55+.36*Math.sin(t*.28)); g.strokeStyle = renk.ince;
    g.lineWidth = .006; g.beginPath();
    g.ellipse(0,0,radius*1.075,radius*Math.sin(.56+.29*Math.cos(t*.38)),0,0,tur); g.stroke();
  }
  if (q < 2) for (let i = 0; i < 3; i++) halka(g,radius,i*2+t,i*2+t+1.5);
  g.restore();
}
function cubuk(g, x, y, w, h) {
  const r = Math.min(w,h)/2;
  g.moveTo(x+r,y);
  if (g.roundRect) g.roundRect(x,y,w,h,r);
  else {
    g.arcTo(x+w,y,x+w,y+h,r); g.arcTo(x+w,y+h,x,y+h,r);
    g.arcTo(x,y+h,x,y,r); g.arcTo(x,y,x+w,y,r); g.closePath();
  }
}
// Parti ton tablosu (36 ton × 6 parlaklık; oto onay için kırmızı satır). Düşük kademe dizgi kurmaz.
const partiTablosu = Array.from({length:37}, (_,i) => Array.from({length:6}, (_,j) =>
  i < 36 ? 'hsl('+i*10+',92%,'+(58+6*j)+'%)' : 'hsl(358,60%,'+(52+6*j)+'%)'));
function partiBoya(q, ton, l) {
  if (ton < 0) return partiTablosu[36][Math.max(0,Math.min(5,Math.round((l-52)/6)))];
  if (q >= 2) return 'hsl('+Math.round(ton%360)+',92%,'+Math.min(92,l)+'%)';
  return partiTablosu[Math.round(ton%360/10)%36][Math.max(0,Math.min(5,Math.round((l-58)/6)))];
}
export function partiTonu(taban, ses, t) { return ((taban+(t-(ses?.baslangic ?? 0))*.013)%360+360)%360; }
// Çubuk çiftleri aynı logaritmik bandı paylaşır. Ark'ta çember, TAU'da hologram üçgeninin konturu;
// üst ve alt eksenler sabittir. Çubuklar tam ton çemberini taşır, vuruşta parlar.
function partiCiz(g, bant, ses, t, dt, taban, r, w, h, tepeler, {tau = false, q = 3, kirmizi = false} = {}) {
  const ton = partiTonu(taban,ses,t), uz = r*(tau ? .22 : .32);
  if (ses) ses.ton = ton;
  let parla = 0;
  g.save(); g.globalCompositeOperation = 'lighter'; g.lineCap = g.lineJoin = 'round';
  for (const vurus of ses?.vuruslar || []) {
    const yas = (t - vurus) / 1000;
    if (yas < 0 || yas > 1.4) continue;
    parla = Math.max(parla,Math.exp(-yas/.25));
    g.strokeStyle = `hsla(${kirmizi ? 358 : ton},${kirmizi ? 60 : 95}%,75%,${.6*Math.exp(-yas/.45)})`;
    g.lineWidth = 1.8;
    if (tau) { ucgenYolu(g,r*(1+yas*.9)); g.stroke(); }
    else halka(g,r*(1+yas*.9));
  }
  g.lineWidth = Math.max(1.5,r*(tau ? ucYari : Math.PI)/bant.length*.64);
  for (let i = 0; i < bant.length; i++) {
    let x, y, nx, ny;
    if (tau) [x,y,nx,ny] = ucgenKontur((i+.5)/bant.length);
    else {
      const aci = Math.PI*(i+.5)/bant.length;
      x = nx = Math.sin(aci); y = ny = -Math.cos(aci);
    }
    const seviye = Math.min(1,bant[i]), uc = 2+uz*seviye;
    tepeler[i] = Math.max(tepeler[i]-dt*.4,seviye);
    const tepe = 6+uz*tepeler[i], renk = ton+i/bant.length*360;
    // Oto onayda kırmızı baskın kalır; tam ton çemberi yalnız tepe noktalarında.
    g.strokeStyle = partiBoya(q,kirmizi ? -1 : renk,60+18*seviye+12*parla);
    g.beginPath();
    cizgi(g,-x*r,y*r,-(x*r+nx*uc),y*r+ny*uc); cizgi(g,x*r,y*r,x*r+nx*uc,y*r+ny*uc); g.stroke();
    g.fillStyle = partiBoya(q,renk,82+6*parla);
    g.beginPath();
    for (const yon of [-1,1]) {
      const px = yon*(x*r+nx*tepe), py = y*r+ny*tepe;
      g.moveTo(px+1.3,py); g.arc(px,py,1.3,0,tur);
    }
    g.fill();
  }
  const dalga = ses?.dalga;
  if (dalga?.length) {
    g.lineWidth = 1.5;
    g.strokeStyle = kirmizi ? 'hsla(358,60%,72%,.8)' : `hsla(${ton+130},95%,72%,.8)`;
    g.beginPath();
    for (let i = 0; i < 180; i++) {
      const deger = (dalga[Math.floor(i*dalga.length/180)]-128)/128;
      if (tau) {
        const u = i/90, yon = u <= 1 ? 1 : -1, [x,y,nx,ny] = ucgenKontur(u <= 1 ? u : 2-u);
        g.lineTo(yon*(x*r*.94+nx*r*.13*deger),y*r*.94+ny*r*.13*deger);
      } else {
        const a = tur*i/180, boy = r*(.94+.13*deger);
        g.lineTo(Math.cos(a)*boy,Math.sin(a)*boy);
      }
    }
    g.closePath(); g.stroke();
    g.beginPath();
    for (let i = 0; i <= 160; i++) {
      const deger = (dalga[Math.round(i*(dalga.length-1)/160)]-128)/128;
      g.lineTo((i/160-.5)*w,h*(.43+.05*deger));
    }
    g.stroke();
  }
  g.restore();
}
function imler(g, kip, t, guc, duygu, isik) {
  if (kip === 'dinliyor' || kip === 'duyuyor') {
    g.beginPath();
    for (let i = -7; i <= 7; i++) {
      const h = .012 + (.035 + .14*guc)*(.65+.35*Math.sin(5*t+i*.89))*(1-Math.abs(i)/9);
      cubuk(g,i*.025,-h,.014,2*h);
    }
    g.fill();
  } else if (kip === 'konusuyor' || kip === 'yanit') {
    for (let j = 0; j < 4; j++) halka(g,.022+((t*.77+j/4)%1)*(.24+.1*guc));
  } else if (kip === 'dusunuyor') {
    for (let j = 0; j < 3; j++) {
      const a = t*2.7+j*tur/3;
      g.beginPath();
      for (let k = 0; k < 30; k++) {
        const u = a-k*.053, r = .18+.045*Math.sin(3*u-2*t);
        g.lineTo(r*Math.cos(u),r*Math.sin(u));
      }
      g.stroke();
      isik(.18*Math.cos(a),.18*Math.sin(a),.065);
    }
  }
  const [ad, siddet] = duygu;
  g.save(); g.globalAlpha *= siddet;
  if (ad === 'Mutlu' || ad === 'Endişeli') {
    for (let i = 0; i < 6; i++) halka(g,.14+.02*Math.sin(6*t+i),i*tur/6+t,i*tur/6+t+.58);
  } else if (ad === 'Üzgün') {
    g.beginPath();
    for (let i = -20; i <= 20; i++) g.lineTo(i*.009,.035*Math.sin(i*.12+t));
    g.stroke();
  } else if (ad === 'Heyecanlı') halka(g,.05+.07*(.5+.5*Math.cos(6*t))**6);
  g.restore();
}
function tercih(ad, deger) {
  try {
    const key = 'maestro.holo.'+ad;
    if (deger === undefined) return JSON.parse(localStorage.getItem(key));
    localStorage.setItem(key, JSON.stringify(deger));
  } catch { return null; }
}
const kademeler = [0,1,2,3];
// kademe2: eski anahtarda otomatik düşüşle kalmış 0 kaydı yok sayılır.
function otomatikBaslangic(kayit) {
  if (!kademeler.includes(kayit?.k) || (kayit.oto && !kayit.k)) return navigator.maxTouchPoints || navigator.hardwareConcurrency <= 4 ? 2 : 3;
  if (Date.now()-kayit.t < 7*86400000 || !kayit.oto || kayit.k === 3) return kayit.k;
  const k = kayit.k+1;
  tercih('kademe2',{k,oto:true,t:Date.now()});
  return k;
}

export function kur(kap, secenek = {}) {
  geometriHazirla();
  const canvas = document.createElement('canvas'), g = canvas.getContext('2d');
  const yuzey = document.createElement('canvas'), kat = yuzey.getContext('2d');
  const bloom = document.createElement('canvas'), bg = bloom.getContext('2d');
  const anaDamga = document.createElement('canvas');
  let damga = anaDamga, partiPaletleri = null;
  canvas.style.cssText = 'display:block;width:100%;height:100%';
  canvas.setAttribute('aria-hidden','true');
  kap.prepend(canvas);
  const hareket = matchMedia('(prefers-reduced-motion: reduce)');
  const kayit = tercih('kademe2');
  const secim = secenek.kalite ?? (kayit?.oto === false ? kayit.k : 'oto');
  let oto = !kademeler.includes(secim);
  let k = oto ? otomatikBaslangic(kayit) : secim;
  let bicim = (secenek.bicim ?? tercih('bicim')) === 'ark' ? 'ark' : 'tau';
  const durum = {...secenek}, simdi = () => performance.now();
  let etkin = simdi(), duyguSon = (durum.duyguT ?? etkin)+8000, hataSon = durum.hata ? etkin+4000 : 0;
  let kip, ton, duygu, renk, koruma = 1, enerji = 0, guc = 0, bant = [], partiSes;
  let tepeler = new Float32Array(0), partiTaban = 319;
  let fx = 0, fy = 0, px = 0, py = 0, itki = 0;
  let hedefTon, gecisTonu, gecisBas = 0;
  // --kip-parti altı haneli palet rengidir; HSL tonunu bir kez oku.
  const partiHex = globalThis.getComputedStyle?.(kap).getPropertyValue('--kip-parti').trim();
  if (/^#[0-9a-f]{6}$/i.test(partiHex)) {
    const [r,g,b] = partiHex.slice(1).match(/../g).map(x => parseInt(x,16));
    const max = Math.max(r,g,b), d = max-Math.min(r,g,b);
    if (d) partiTaban = 60*(max === r ? (g-b)/d : max === g ? 2+(b-r)/d : 4+(r-g)/d);
  }
  let kare = 0, zaman = 0, parlama = 0, gorunur = false, modal = false;
  let dur = false, bitti = false, kirli = true, raf = 0, son = null, vade = 0;
  let isinma = 0, pencere = 0, ornek = [], oncekiHedef = 0;
  let en = 0, boy = 0, yuzeyAnahtari = '';
  const tozYollari = [150,150,300,600].map(adet => {
    const yollar = Array.from({length:3}, () => new Path2D());
    for (let i = 0; i < adet; i++) {
      const s = .003+i%7*.0012;
      yollar[i%3].rect(...toz[i],s,s);
    }
    return yollar;
  });
  const sureler = [], kademe = () => hareket.matches ? 0 : k;
  function durumOku() {
    kip = kipAdi(durum);
    // Partide duygu adı yerine "Parti modu" yazar; renk de duyguyu izlemez.
    const renkDurumu = durum.duygu && (simdi() >= duyguSon || durum.parti) ? {...durum,duygu:null} : durum;
    const eskiDuygu = duygu?.[1];
    duygu = duyguEsle(renkDurumu.duygu);
    const yeni = tonSec(renkDurumu);
    if (yeni !== hedefTon) {
      gecisTonu = eskiDuygu && !duygu[1] && kademe() > 0 ? ton : undefined;
      gecisBas = simdi();
      hedefTon = yeni;
    }
    paletGuncelle(simdi());
  }
  function paletYap(ton, tuval) {
    const doyum = ton === 358 ? 56.3 : 98;
    const boya = (l,a) => 'hsla('+ton+','+doyum+'%,'+l+'%,'+a+')';
    const ana = ton === 190 ? '#00D4FF' : ton === 358 ? '#D9777A' : boya(62,1);
    tuval.width = tuval.height = 48;
    const dg = tuval.getContext('2d'), hale = dg.createRadialGradient(24,24,0,24,24,24);
    hale.addColorStop(0,'white');
    hale.addColorStop(.065,boya(88,.95)); hale.addColorStop(.18,boya(68,.62));
    hale.addColorStop(.43,boya(57,.23)); hale.addColorStop(1,boya(48,0));
    dg.clearRect(0,0,48,48); dg.fillStyle = hale; dg.fillRect(0,0,48,48);
    return {damga:tuval, renk:{sicak:boya(85,1), ince:boya(69,.85), orta:boya(58,.46), iz:boya(55,.14),
      cam:boya(28,.26), toz:boya(77,.78), ana}};
  }
  // Partide RGB baskındır (oto onay da; gösterge "Parti modu · Oto onay" kırmızı yazar). Ton kilidi ve dikkat isteyen kipler (duyuyor, onay, kopuk) kendi rengini korur.
  function partiRgb() {
    return Boolean(durum.parti || kip === 'parti') && !durum.tonKilidi && !['duyuyor','onay','kopuk'].includes(kip);
  }
  function paletGuncelle(t) {
    let yeni = hedefTon;
    const rgb = partiRgb();
    if (rgb) yeni = Math.round(partiTonu(partiTaban,partiSes,t)/10)%36*10;
    else if (gecisTonu !== undefined) {
      const pay = asama(t,gecisBas,gecisBas+1200);
      yeni = Math.round(gecisTonu + ((hedefTon-gecisTonu+540)%360-180)*pay + 360)%360;
      if (pay === 1) gecisTonu = undefined;
    }
    if (ton === yeni) return;
    ton = yeni;
    // Parti paletleri (36 ton, 10 derece) bir kez kurulur; karede dizgi ve gradyan üretilmez.
    if (rgb) partiPaletleri ??= Array.from({length:36}, (_,i) => paletYap(i*10,document.createElement('canvas')));
    ({damga, renk} = rgb ? partiPaletleri[ton/10] : paletYap(ton,anaDamga));
  }
  function isik(x,y,r) { g.drawImage(damga,x-r,y-r,2*r,2*r); }
  function sabitKatman(q, temel) {
    const boyut = Math.max(1,Math.ceil(temel*3));
    // Partide sabit yüzey 20 derecelik adımlarla döner; her ton adımında yeniden boyanmaz.
    const rgb = partiRgb() && partiPaletleri, yTon = rgb ? Math.round(ton/20)*20%360 : ton;
    const anahtar = [boyut,yTon,bicim,q].join('/');
    if (yuzeyAnahtari === anahtar) return;
    yuzeyAnahtari = anahtar;
    const yRenk = rgb ? partiPaletleri[yTon/10].renk : renk;
    yuzey.width = yuzey.height = boyut;
    kat.translate(boyut/2,boyut/2); kat.scale(boyut/3,boyut/3);
    for (const [x,y,hue,r] of [[-.23,-.06,yTon,1.33],[.44,.18,yTon+(yTon === 358 ? 14 : 66),1.06]]) {
      const hale = kat.createRadialGradient(x,y,0,x,y,r);
      hale.addColorStop(0,'hsla('+hue+',96%,48%,.27)');
      hale.addColorStop(.5,'hsla('+hue+',96%,42%,.12)');
      hale.addColorStop(1,'hsla('+hue+',96%,38%,0)');
      kat.fillStyle = hale; kat.fillRect(-1.5,-1.5,3,3);
    }
    if (bicim === 'tau') tauYuzeyi(kat,q,yRenk);
    else {
      kat.strokeStyle = yRenk.ince; kat.lineWidth = .005;
      tikler(kat,q >= 2 ? 160 : 48,.993,-.016,-.048);
      if (q >= 2) {
        kat.drawImage(rgb ? partiPaletleri[yTon/10].damga : damga,-.31,-.31,.62,.62);
        // Taslaktaki yoğun merkez tozunu ton veya boyut değişince bir kez çiz.
        kat.fillStyle = yRenk.toz;
        for (let i = 0; i < 620; i++) {
          const a = i*2.39996, r = .21*((i*37)%619)/619;
          const s = .0036+.0072*(i%17)/16;
          kat.fillRect(r*Math.cos(a),r*Math.sin(a)*.73,s,s);
        }
      }
    }
    if (q < 2) return;
    bloom.width = bloom.height = Math.max(1,Math.ceil(boyut/4));
    if (q === 3 && 'filter' in bg) bg.filter = 'blur(1.5px)';
    bg.drawImage(yuzey,0,0,bloom.width,bloom.height);
  }
  function boyutUygula() {
    const d = Math.min(window.devicePixelRatio || 1,[1,1,1.25,1.5][kademe()],Math.sqrt(1500000/Math.max(1,en*boy)));
    const w = Math.max(1,Math.floor(en*d)), h = Math.max(1,Math.floor(boy*d));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w; canvas.height = h;
    }
    yenile();
  }
  function boyutla() {
    en = kap.clientWidth; boy = kap.clientHeight;
    boyutUygula();
  }
  function ciz(t,dt) {
    const q = kademe(), w = canvas.width, h = canvas.height;
    paletGuncelle(t);
    const kalkan = Number(durum.koruma !== false && !durum.otoOnay && !durum.tonKilidi);
    guc = q ? agirlikAdimi(guc,enerji,dt) : enerji;
    koruma = q && kare ? agirlikAdimi(koruma,kalkan,dt) : kalkan;
    const hiz = kip === 'kopuk' ? .25 : kip === 'uyku' ? .4 : durum.otoOnay || durum.tonKilidi ? 1.8 : 1;
    // İmleç eğimi ve tıklama itkisi taslaktaki gibi yumuşar; durağan kademede ve hareketi azaltta yok.
    const yum = q ? -Math.expm1(-5*Math.max(0,dt)) : 1;
    px += ((q ? fx : 0)-px)*yum; py += ((q ? fy : 0)-py)*yum;
    itki = q ? itki*Math.exp(-2.7*dt) : 0;
    zaman += dt*hiz*(1+.66*guc+1.2*itki);
    const a = zaman, nabiz = kip === 'onay' ? Math.sin(t*.0008*tur) : Math.sin(a*2);
    const parti = durum.parti || kip === 'parti';
    // Taslakta üst ve alt denetimler arasındaki alan sahnenin yaklaşık %80'idir.
    const taslakKadraj = q > 0 && !parti;
    let temel = bicim === 'tau' ? Math.min(w*.35,h*.445) : Math.min(w*.355,h*.425);
    if (taslakKadraj) {
      const alan = Math.min(w*.4,h*.8*.435);
      temel = bicim === 'tau' ? alan*(1.04-.11*koruma) : alan*(.915-.045*koruma);
    }
    const bas = parti ? partiSes?.bas || 0 : 0;
    const r = temel*(parti ? .67+.085*bas : 1)*(1+.018*nabiz+.035*guc+.05*itki);
    sabitKatman(q,parti ? temel*.7 : temel);
    // Hologram ve ekolayzer aynı eğimli çerçevede: TAU üçgeni ile çubuklar hizalı kalır.
    const ox = w/2+px*.12*r, oy = h*(taslakKadraj ? .47 : .5)+py*.1*r;
    const egim = () => { g.rotate(px*.06); g.transform(1,py*.05,px*.05,1,0,0); };
    g.clearRect(0,0,w,h); g.save();
    g.translate(ox + (kip === 'kopuk' ? r*.013*Math.sin(24*a) : 0),oy - (!parti && bicim === 'tau' ? .284*r : 0));
    egim(); g.scale(r,r); g.strokeStyle = g.fillStyle = renk.ana;
    g.globalAlpha = kip === 'kopuk' ? .32 : kip === 'uyku' ? .56 : .9;
    g.drawImage(yuzey,-1.5,-1.5,3,3);
    if (q >= 2) {
      g.save(); g.globalAlpha *= .42; g.globalCompositeOperation = 'lighter';
      g.drawImage(bloom,-1.5,-1.5,3,3); g.restore();
    }
    g.save(); g.rotate(.07*Math.sin(a*.25));
    for (const [kova,yol] of tozYollari[q].entries()) {
      g.save(); g.globalAlpha *= .26+kova*.19;
      g.fill(yol); g.restore();
    }
    g.restore();
    g.lineWidth = .007;
    if (bicim === 'ark') ark(g,a,q,asama(koruma,0,1),renk,isik,px,py);
    else prizma(g,a,q,asama(koruma,0,1),renk,isik,px,py);
    g.strokeStyle = g.fillStyle = renk.ana; g.lineWidth = .012;
    imler(g,kip,a,guc,duygu,isik);
    if (bicim === 'ark') {
      isik(0,0,(q >= 2 ? .071 : .17)+.05*guc);
      if (q >= 2) {
        g.beginPath(); g.arc(0,0,.015,0,tur); g.fillStyle = '#fff'; g.fill();
      }
    }
    if (parlama > t) halka(g,1.19);
    if (itki > .02) {
      g.save(); g.globalAlpha *= itki; g.lineWidth = .004+.01*itki;
      halka(g,.45+.9*(1-itki)); isik(0,0,.3*itki); g.restore();
    }
    g.restore();
    if (parti && bant.length) {
      const tau = bicim === 'tau';
      g.save(); g.translate(ox,oy); egim();
      // TAU'da kontur hologram üçgeninin dış çizgisidir (ölçek 1,105); Ark'ta küreyi saran çember.
      partiCiz(g,bant,partiSes,t,dt,partiTaban,tau ? r*1.105 : Math.min(r*1.26,Math.min(w,h)*.355),w,h,tepeler,
        {tau,q,kirmizi:Boolean(durum.tonKilidi)});
      g.restore();
    }
  }
  let modalSecici = ':modal';
  function modalGuncelle() {
    try { modal = Boolean(document.querySelector(modalSecici)); }
    catch {
      modalSecici = 'dialog[open]';
      modal = Boolean(document.querySelector(modalSecici));
    }
  }
  function uygun() { return !bitti && !dur && !document.hidden && gorunur && !modal && en > 0 && boy > 0; }
  function planla() {
    if (uygun() && (kademe() > 0 || kirli)) {
      if (!raf) raf = requestAnimationFrame(adim);
    } else {
      if (raf) cancelAnimationFrame(raf);
      raf = 0; son = null; vade = 0;
    }
  }
  function yenile() { kirli = true; planla(); }
  function degisti() { etkin = simdi(); durumOku(); yenile(); }
  // Kademe 3 ve 2 ekran hızında (tavansız, 0); kademe 1 ve partisiz üç dakika olaysızlık 30 fps.
  function hedefAralik(t) {
    const parti = durum.parti || kip === 'parti';
    return kademe() === 1 || (!parti && t-etkin >= 180000) ? 1000/30 : 0;
  }
  function kaydet(fark, ms, hedef) {
    if (!oto || !kademe() || fark <= 0 || fark > 250) return;
    if (oncekiHedef !== hedef) { ornek = []; pencere = 0; oncekiHedef = hedef; }
    if (isinma < 2500) { isinma += fark; return; }
    ornek.push({aralik:fark,cizim:ms}); pencere += fark;
    if (pencere < 3000) return;
    const yeni = kademeKarari(k,ornek,hedef || 1000/60);
    ornek = []; pencere = 0;
    if (yeni < k) {
      k = yeni; tercih('kademe2',{k,oto,t:Date.now()}); boyutUygula();
    }
  }
  function adim(t) {
    raf = 0;
    modalGuncelle();
    if (!uygun()) { planla(); return; }
    const hedef = hedefAralik(t), fark = son === null ? 0 : t-son;
    if (t+.6 >= vade || !kademe()) {
      const bas = simdi();
      ciz(t,fark <= 250 ? fark/1000 : 0);
      const ms = simdi()-bas;
      sureler.push(ms);
      if (sureler.length > 180) sureler.shift();
      kare++; kirli = false; son = t;
      // 60 Hz ekranda 30 fps tavanında kesirli dönemleri koru.
      vade = vade && t-vade < hedef ? vade+hedef : t+hedef;
      kaydet(fark,ms,hedef);
    }
    planla();
  }
  function alanKontrol() {
    const b = kap.getBoundingClientRect();
    gorunur = b.width > 0 && b.height > 0 && b.bottom > 0 && b.right > 0 && b.top < innerHeight && b.left < innerWidth;
    planla();
  }
  function kontrol() {
    secenek.esitle?.();
    modalGuncelle();
    const t = simdi();
    if (duygu[1] && t >= duyguSon) { durumOku(); kirli = true; }
    if (durum.hata && t >= hataSon) { durum.hata = ''; kirli = true; }
    if (parlama && t >= parlama) { parlama = 0; kirli = true; }
    planla();
  }
  const io = typeof IntersectionObserver === 'function' ? new IntersectionObserver(([e]) => {
    gorunur = e.isIntersecting && e.intersectionRatio > 0; planla();
  }) : null;
  const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(boyutla) : null;
  function pencereBoyutu() { boyutla(); if (!io) alanKontrol(); }
  io?.observe(kap); ro?.observe(kap);
  if (!ro || !io) window.addEventListener('resize',pencereBoyutu);
  if (!io) { window.addEventListener('scroll',alanKontrol,true); alanKontrol(); }
  document.addEventListener('visibilitychange',kontrol);
  // Fare: sahne üzerinde eğim ve paralaks, basınca itki. Mikrofonun click dinleyicisine dokunmaz.
  function fare(e) {
    const b = kademe() && kap.getBoundingClientRect?.();
    if (b?.width && b.height) { fx = (e.clientX-b.left)/b.width-.5; fy = (e.clientY-b.top)/b.height-.5; }
  }
  function fareCik() { fx = fy = 0; }
  function itkiVer(e) { fare(e); if (kademe()) itki = 1; }
  const fareOlaylari = [['pointermove',fare],['pointerleave',fareCik],['pointerdown',itkiVer]];
  for (const [ad,f] of fareOlaylari) kap.addEventListener?.(ad,f,{passive:true});
  if (hareket.addEventListener) hareket.addEventListener('change',boyutUygula);
  else hareket.addListener(boyutUygula);
  const tik = setInterval(kontrol,200);
  durumOku(); boyutla(); kontrol();
  return {
    ayarla(s) {
      if (!s || !Object.keys(s).some(key => durum[key] !== s[key])) return;
      if (('duygu' in s && s.duygu !== durum.duygu) || ('duyguT' in s && s.duyguT !== durum.duyguT)) {
        duyguSon = (s.duyguT ?? simdi())+8000;
      }
      Object.assign(durum,s);
      if (s.hata) hataSon = simdi()+4000;
      degisti();
    },
    enerji(v) {
      const yeni = Math.min(1,Math.max(0,Number(v) || 0));
      if (yeni === enerji) return;
      enerji = yeni;
      if (kademe() === 0) yenile();
    },
    bantlar(v, ses) {
      bant = v || []; partiSes = ses;
      if (tepeler.length !== bant.length) tepeler = new Float32Array(bant.length);
    },
    olay(ad, metin) {
      if (ad === 'yanit' || ad === 'tamam') durum.yanit = ad === 'yanit';
      if (ad === 'hata') { durum.hata = metin || 'Hata'; hataSon = simdi()+4000; }
      if (kademe()) parlama = simdi()+400;
      degisti();
    },
    bicim(v) {
      if (v !== 'tau' && v !== 'ark') return;
      bicim = v; tercih('bicim',v); degisti();
    },
    kalite(v) {
      if (v !== 'oto' && !kademeler.includes(v)) return;
      if (v === 'oto' && !oto) k = otomatikBaslangic(null);
      oto = v === 'oto';
      if (!oto) k = v;
      ornek = []; pencere = isinma = 0;
      tercih('kademe2',{k,oto,t:Date.now()}); boyutUygula();
    },
    durakla(v = true) { dur = v; planla(); },
    olcum() {
      const d = [...sureler].sort((a,b) => a-b);
      return {kare,bicim,kalite:oto ? 'oto' : k,kademe:kademe(),ortalama:d.reduce((a,b) => a+b,0)/(d.length || 1),
        p95:d[Math.ceil(.95*d.length)-1] || 0, ...kipCoz(durum)};
    },
    kaldir() {
      bitti = true; planla(); clearInterval(tik); io?.disconnect(); ro?.disconnect();
      document.removeEventListener('visibilitychange',kontrol);
      for (const [ad,f] of fareOlaylari) kap.removeEventListener?.(ad,f);
      window.removeEventListener('scroll',alanKontrol,true);
      window.removeEventListener('resize',pencereBoyutu);
      if (hareket.removeEventListener) hareket.removeEventListener('change',boyutUygula);
      else hareket.removeListener(boyutUygula);
      canvas.remove();
    }
  };
}
export function arkKucuk(kap, secenek = {}) { return kur(kap,{...secenek,bicim:'ark'}); }

function konsolKur(K) {
  const $ = id => document.getElementById(id);
  const baslik = $('cekirdek'), alt = $('cekirdekAlt');
  const kipler = [...$('sahneKip').querySelectorAll('[data-kip]')];
  let sonGosterge;
  function metin(el, yeni) {
    if (el.textContent !== yeni) el.textContent = yeni;
  }
  function esitle() {
    if (!K.holo) return;
    const an = performance.now();
    const duygu = an < K.duyguT + 8000 ? K.duygu : null;
    const durum = {
      bagli: K.bagli === true && K.servisAcik !== false, eksik: K.eksik, mod: K.mod,
      onay: K.onay, otoOnay: $('otoOnay').checked, yanit: K.yaziliYanit,
      parti: Boolean(K.partiBant), duygu, duyguT: K.duyguT,
      hata: an < K.hataSon ? K.hataMetni : '', canliYazi: $('canli').textContent,
      ipucu: an < K.etiketSon ? K.etiket : '',
      ajan: K.ajan, yuk: K.yuk ?? '–', orkestra: K.ajan ? K.ajan + ' alt ajan çalışıyor' : ''
    };
    K.holo.ayarla(durum);
    K.holo.enerji(K.seviye);
    const {baslik: ust, alt: aciklama, gosterge, rozet} = kipCoz(durum);
    metin(baslik, ust);
    metin(alt, aciklama);
    const duyguEl = $('holoDuygu');
    metin(duyguEl, durum.parti ? (durum.otoOnay ? 'Parti modu · Oto onay' : 'Parti modu') : duyguEsle(duygu)[0]);
    duyguEl.classList.toggle('parti-normal', durum.parti && !durum.otoOnay);
    duyguEl.classList.toggle('oto-uyari', durum.parti && durum.otoOnay);
    const rozetEl = $('sahneRozet');
    const rozetYazi = rozetMetni(durum, aciklama), rozetAcik = rozet && rozetYazi !== '';
    metin(rozetEl, rozetYazi);
    if (rozetEl.hidden === rozetAcik) rozetEl.hidden = !rozetAcik;
    if ($('partiDurdur').hidden === durum.parti) $('partiDurdur').hidden = !durum.parti;
    if (sonGosterge !== gosterge) {
      sonGosterge = gosterge;
      for (const el of kipler) {
        if (el.dataset.kip === gosterge.split(' (')[0]) el.setAttribute('aria-current', 'true');
        else el.removeAttribute('aria-current');
      }
    }
  }
  K.holo = kur($('sahne'), {esitle});
  K.holo.bantlar(K.partiBant,K.partiSes);
  $('sahneDurum').replaceChildren(baslik, alt);
  const kayit = K.holo.olcum();
  const bicim = $('holoBicim');
  bicim.querySelector(kayit.bicim === 'ark' ? '[value=ark]' : '[value=tau]').checked = true;
  $('holoKalite').value = kayit.kalite;
  bicim.addEventListener('change', e => K.holo.bicim(e.target.value));
  $('holoKalite').addEventListener('change', e => {
    const v = e.target.value;
    K.holo.kalite(v === 'oto' ? v : Number(v));
  });
  $('partiDurdur').addEventListener('click', () => {
    window.dispatchEvent(new CustomEvent('maestro-parti', {detail:{acik:false}}));
    esitle();
    $('dinlemeAc').focus();
  });
  window.addEventListener('maestro-cekirdek', e => {
    if (e.detail?.tur) K.holo.olay(e.detail.tur, e.detail.metin);
    esitle();
  });
  document.documentElement.dataset.holoHazir = '1';
  esitle();
}

if (globalThis.document?.documentElement?.dataset.holo === '1') {
  konsolKur(window.maestroCekirdek || (window.maestroCekirdek = { mod: 'bos', seviye: 0 }));
}
