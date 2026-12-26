import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const kaynak = readFileSync(new URL('../pi/panel/static/hologram.js', import.meta.url), 'utf8');
const saf = kaynak.split('// HOLOGRAM-SAF-BAS')[1].split('// HOLOGRAM-SAF-SON')[0];
const {asama, arkGeometri, izdusum, agirlikAdimi, kipCoz, rozetMetni, tonSec, duyguEsle, kademeKarari, ucgenKontur} =
  await import('data:text/javascript;base64,' + Buffer.from(saf).toString('base64'));

test('saf bölüm, kaynak kısıtları ve boyut', () => {
  assert.equal(kaynak.split('// HOLOGRAM-SAF-BAS').length,2);
  assert.equal(kaynak.split('// HOLOGRAM-SAF-SON').length,2);
  assert.doesNotMatch(saf,/\b(document|window|localStorage|performance)\b|Date\s*\.\s*now/);
  assert.doesNotMatch(kaynak,/\b(innerHTML|getUserMedia|AudioContext)\b|\bonclick\s*=|\bimport\s*(?:\(|[\s\S]*?['"]three)/i);
  // Klasik betik dilbilgisi üst düzey await'i reddeder, async işlevlere izin verir.
  assert.doesNotThrow(() => new vm.Script(kaynak.replace(/^export /gm,'')));
  assert.ok(Buffer.byteLength(kaynak) <= 48*1024);
});

test('Ark birim kürede 42 ayrı köşe ve 120 ayrı kenardır', () => {
  const {verts,edges} = arkGeometri();
  assert.equal(verts.length,42);
  assert.equal(new Set(verts.map(p => p.join())).size,42);
  assert.ok(verts.every(p => Math.abs(Math.hypot(...p)-1) < 1e-12));
  assert.equal(edges.length,120);
  assert.equal(new Set(edges.map(([a,b]) => [Math.min(a,b),Math.max(a,b)].join())).size,120);
  for (const [a,b] of edges) assert.ok(verts[a] && verts[b] && a !== b);
  assert.deepEqual(izdusum([1,0,0],2,[1,0,1,0,1,0]),[2,0,0]);
});

test('aşama tekdüzedir, ağırlık kare sıklığından bağımsız yakınsar', () => {
  let son = 0;
  for (let i = -10; i <= 110; i++) {
    const yeni = asama(i,0,100);
    assert.ok(son <= yeni && yeni <= 1); son = yeni;
  }
  assert.equal(asama(-1,0,100),0);
  assert.equal(son,1);
  let v = 0;
  for (let i = 0; i < 60; i++) v = agirlikAdimi(v,1,1/60);
  assert.ok(v > .999 && v < 1);
  assert.ok(Math.abs(agirlikAdimi(0,1,1)-v) < 1e-12);
  assert.equal(agirlikAdimi(v,0,0),v);
});

test('Ek C satırlarının kipi, göstergesi, başlığı, alt satırı ve tonu', () => {
  for (const [s,kip,gosterge,baslik,alt,ton] of [
    [{bagli:false,mod:'duyuyor'},'kopuk','–','Bağlantı yok','yeniden bağlanıyor',140],
    [{eksik:2},'kopuk','–','Bağlantı yok','yeniden bağlanıyor',215],
    [{mod:'duyuyor',onay:2,canliYazi:'merhaba'},'duyuyor','Dinleme','Sizi duyuyorum','merhaba',140],
    [{mod:'konusuyor'},'konusuyor','Konuşma','Konuşuyorum','',190],
    [{onay:3,mod:'dinliyor',yanit:true},'onay','Düşünme','Onayınızı bekliyor','3 kart',40],
    [{mod:'dinliyor',yanit:true},'dinliyor','Dinleme','Dinliyorum','',190],
    [{mod:'dusunuyor',orkestra:'iki araç'},'dusunuyor','Düşünme','Düşünüyorum','iki araç',190],
    [{mod:'anliyor'},'dusunuyor','Düşünme','Düşünüyorum','',190],
    [{mod:'dusunuyor',yanit:true},'yanit','Konuşma (sessiz)','Yanıtlıyorum','',190],
    [{mod:'uyku'},'uyku','Hazır','Maestro ile uyanır','',193],
    [{mod:'bos',ajan:2},'hazir','Hazır','Hazırım','2 alt ajan çalışıyor',190],
    [{eksik:1,yuk:3},'hazir','Hazır','Hazırım','orkestra hazır · yük 3',190],
    [{parti:1},'parti','Parti','Parti modu','',190],
    [{otoOnay:true},'hazir','Hazır','Hazırım','orkestra hazır · yük 0',358],
  ]) {
    const sonuc = kipCoz(s);
    assert.deepEqual([sonuc.kip,sonuc.gosterge,sonuc.baslik,sonuc.alt,tonSec(s)], [kip,gosterge,baslik,alt,ton]);
  }
  assert.ok(kipCoz({otoOnay:true}).rozet);
  assert.ok(kipCoz({onay:2}).rozet);
  assert.equal(kipCoz({mod:'konusuyor',onay:2}).kip,'konusuyor');
  assert.equal(kipCoz({mod:'uyku',hata:'Bağlantı hatası'}).alt,'Bağlantı hatası');
});

test('renk önceliğinin her basamağı aynı anda etkin alt basamakları ezer', () => {
  const s = {bagli:false,mod:'duyuyor',onay:2,tonKilidi:true,duygu:'nese',parti:1};
  for (const [degisim,ton] of [
    [{},140],[{mod:'dusunuyor'},42],[{duygu:null},40],[{onay:0},215],
    [{bagli:true,mod:'uyku'},193],[{mod:'konusuyor'},358],[{tonKilidi:false},190]
  ]) assert.equal(tonSec(Object.assign(s,degisim)),ton);
});

test('beş duygu sınıfı, düşük şiddetli şaşkınlık ve konsol anahtarları', () => {
  for (const [tr,kod,ad,siddet] of [
    ['neşe','nese','Mutlu',1],['üzüntü','uzuntu','Üzgün',1],
    ['heyecan','heyecan','Heyecanlı',1],['öfke','ofke','Endişeli',1],['şaşkınlık','saskinlik','Heyecanlı',.5]
  ]) {
    assert.deepEqual(duyguEsle(tr).slice(0,2),[ad,siddet]);
    assert.deepEqual(duyguEsle(kod),duyguEsle(tr));
  }
});

test('kalite yalnız düşer, otomatikte en çok 1e iner, ortalama ve p90 eşikleri sıkıdır, 250 ms üstü atılır', () => {
  const pencere = (cizim,aralik) => Array.from({length:10}, () => ({cizim,aralik}));
  for (let k = 0; k <= 3; k++) {
    assert.equal(kademeKarari(k,pencere(8,80),50),k);
    for (const agir of [pencere(8.01,50),pencere(1,80.01),pencere(1,250)]) {
      assert.equal(kademeKarari(k,agir,50),Math.max(Math.min(k,1),k-1));
    }
    const iyi = pencere(1,50);
    iyi[9].aralik = 180;
    iyi.push({cizim:999,aralik:251});
    assert.equal(kademeKarari(k,iyi,50),k);
    assert.equal(kademeKarari(k,[],50),k);
  }
});

test('60 fps hedefinde sürekli 30 fps bir kademe indirir, kısa takılma indirmez', () => {
  const hedef = 1000/60;
  const yavas = Array.from({length:90}, () => ({aralik:1000/30,cizim:2}));
  const takilma = Array.from({length:180}, (_,i) => ({aralik:i%30 ? hedef : 120,cizim:2}));
  for (const k of [3,2,1]) {
    assert.equal(kademeKarari(k,yavas,hedef),Math.max(1,k-1));
    assert.equal(kademeKarari(k,takilma,hedef),k);
    assert.equal(kademeKarari(k,yavas,1000/30),k); // Kademe 1 ve olaysız sahnenin hedefi 30 fps.
  }
});

test('üçgen konturu kenara dik, köşede yumuşak döner, tepede aşağı bakar', () => {
  const yakin = (a,b) => a.every((v,i) => Math.abs(v-b[i]) < 1e-9);
  assert.ok(yakin(ucgenKontur(0),[0,-.575,0,-1]));
  assert.ok(yakin(ucgenKontur(1),[0,1.148,0,1]));
  const kenar = Math.hypot(1,1.723), orta = ucgenKontur((1+kenar/2)/(1+kenar));
  assert.ok(yakin(orta,[.5,-.575+1.723/2,1.723/kenar,1/kenar]));
  const kose = ucgenKontur(1/(1+kenar));
  assert.ok(Math.abs(kose[0]-1) < 1e-9 && kose[2] > 0 && kose[3] < 0);
  let onceki = ucgenKontur(0);
  for (let u = .005; u <= 1; u += .005) {
    const n = ucgenKontur(u);
    assert.ok(Math.abs(Math.hypot(n[2],n[3])-1) < 1e-9);
    assert.ok(Math.acos(Math.min(1,n[2]*onceki[2]+n[3]*onceki[3])) < .12, String(u));
    onceki = n;
  }
});

function denemeOrtami(querySelector = () => null, onKayit = {}) {
  const kayit = new Map(Object.entries(onKayit));
  let bekleyenKare, kesisim, tik, an = 10, yay = 0;
  const bos = () => {}, dinleyici = new Map();
  const baglam = new Proxy({createRadialGradient: () => ({addColorStop:bos}), arc: () => { yay++; }},
    {get: (ctx, ad) => ctx[ad] ?? bos});
  const ortam = {
    document: {
      createElement: () => ({style:{}, getContext:() => baglam, setAttribute:bos, remove:bos}),
      querySelector, addEventListener:bos, removeEventListener:bos
    },
    window:{addEventListener:bos,removeEventListener:bos}, navigator:{hardwareConcurrency:8},
    matchMedia:() => ({matches:false,addEventListener:bos,removeEventListener:bos}),
    Path2D:class { rect() {} },
    IntersectionObserver:class {
      constructor(cb) { kesisim = cb; }
      observe() {} disconnect() {}
    },
    localStorage:{getItem:key => kayit.get(key) ?? null, setItem:(key,value) => kayit.set(key,value)},
    setInterval(cb) { tik = cb; },clearInterval:bos,performance:{now:() => an},
    requestAnimationFrame(cb) { bekleyenKare = cb; return 1; },
    cancelAnimationFrame() { bekleyenKare = undefined; }
  };
  const kur = vm.runInNewContext(kaynak.replace(/^export /gm,'') + '\nkur',ortam);
  const kap = {clientWidth:320,clientHeight:240,prepend:bos,
    addEventListener:(ad,f) => dinleyici.set(ad,f), removeEventListener:ad => dinleyici.delete(ad),
    getBoundingClientRect:() => ({left:0,top:0,width:320,height:240})};
  function kareCiz(t = 10) {
    const ciz = bekleyenKare;
    bekleyenKare = undefined;
    an = t; ciz(t);
  }
  return {kur:() => kur(kap), baglam, kareCiz, dinleyici, yay:() => yay, kayit, saat:t => { an = t; }, renk:() => baglam.fillStyle, bekliyor:() => Boolean(bekleyenKare),
    goster:() => kesisim([{isIntersecting:true,intersectionRatio:1}]), tik:() => tik()};
}

test('Hazır kipinin ilk karesinde merkez ve ölçek üç hareketli kademede aynıdır', () => {
  function kadraj(bicim, kalite) {
    const {kur, goster, kareCiz, baglam} = denemeOrtami();
    const h = kur();
    h.bicim(bicim);
    h.kalite(kalite);
    let merkez, olcek;
    baglam.clearRect = () => { merkez = olcek = undefined; };
    baglam.translate = (x,y) => { merkez ??= [x,y]; };
    baglam.scale = (x,y) => { olcek ??= [x,y]; };
    goster();
    kareCiz();
    h.kaldir();
    assert.ok(merkez && olcek);
    return {merkez, olcek};
  }
  for (const bicim of ['tau','ark']) {
    const tam = kadraj(bicim,3);
    for (const kalite of [1,2]) assert.deepEqual(kadraj(bicim,kalite),tam);
  }
});

test('parti spektrumu her bandı iki yana aynalar, tepe ve zaman dalgalarını ayrı çizer', () => {
  const ciz = vm.runInNewContext(kaynak.replace(/^export /gm,'') + '\npartiCiz');
  const bant = new Float32Array(72), tepeler = new Float32Array(72);
  bant[0] = .75;
  const iz = [], yay = [];
  const bos = () => {};
  const g = {beginPath:bos,moveTo:bos,stroke:bos,save:bos,restore:bos,fill:bos,closePath:bos,
    lineTo:(x,y) => iz.push([x,y]),arc:(...args) => yay.push(args)};
  const dalga = Uint8Array.of(128,255,0,128);
  ciz(g,bant,{dalga,vuruslar:[100,900]},1000,.02,319,100,500,400,tepeler);
  assert.equal(iz.length,144+180+161);
  assert.equal(yay.length,2+144);
  assert.ok(yay[0][2] > yay[1][2]);
  for (let i = 0; i < 144; i += 2) {
    assert.equal(iz[i][0],-iz[i+1][0]);
    assert.equal(iz[i][1],iz[i+1][1]);
  }
  assert.ok(iz[0][1] < -124 && iz[143][1] > 101);
  assert.ok(iz.slice(-161).some(([,y]) => y > 172));
  bant[0] = 0;
  ciz(g,bant,null,1020,.02,319,100,500,400,tepeler);
  assert.ok(tepeler[0] > .7 && tepeler[0] < .75);
});

test('son söz sekiz saniye kalır, sonra güncel temel renge yumuşak döner', () => {
  const {kur, kareCiz, goster, renk, saat, tik} = denemeOrtami();
  const h = kur();
  goster(); kareCiz(10);
  assert.equal(renk(),'#00D4FF');
  h.ayarla({mod:'dusunuyor',otoOnay:true}); kareCiz(110);
  assert.equal(renk(),'#D9777A');
  h.ayarla({duygu:'nese',duyguT:110}); kareCiz(210);
  const mutlu = renk();
  saat(8109); tik(); kareCiz(8109);
  assert.equal(renk(),mutlu);
  saat(8110); tik(); kareCiz(8710);
  assert.notEqual(renk(),mutlu);
  assert.notEqual(renk(),'#D9777A');
  kareCiz(9410); assert.equal(renk(),'#D9777A');
  h.kaldir();
});

test('durağan sahne enerji değişince tek kare çizer ve elle seçilen tercihleri geri alır', () => {
  const {kur, kareCiz, bekliyor, goster} = denemeOrtami();
  const ilk = kur();
  ilk.kalite(0);
  ilk.bicim('ark');
  ilk.kaldir();
  const h = kur();
  assert.equal(h.olcum().bicim,'ark');
  assert.equal(h.olcum().kalite,0);
  goster();
  kareCiz();
  h.enerji(.7);
  h.enerji(.8);
  kareCiz();
  assert.equal(h.olcum().kare,2);
  h.enerji(.8);
  assert.equal(bekliyor(),false);
  h.kaldir();
});

for (const secici of [':modal','dialog[open]']) {
  test(`kipsel pencere (${secici}) açılınca sıradaki kare çizilmez, kapanınca çizim sürer`, () => {
    let acik = false;
    const {kur, goster, kareCiz, bekliyor, tik} = denemeOrtami(s => {
      if (s === ':modal' && secici !== s) throw new SyntaxError();
      return s === secici && acik ? {} : null;
    });
    const h = kur();
    goster();
    kareCiz(10);
    assert.equal(h.olcum().kare,1);
    assert.ok(bekliyor());
    acik = true;
    kareCiz(70);
    assert.equal(h.olcum().kare,1);
    assert.equal(bekliyor(),false);
    acik = false;
    tik();
    kareCiz(210);
    assert.equal(h.olcum().kare,2);
    h.kaldir();
  });
}

test('uzun kare ölçümü kısa hologram betiklerini tek kareye bağlar', async () => {
  const kod = readFileSync(new URL('./hologram_olcum.js', import.meta.url), 'utf8');
  const betik = {sourceURL:'http://localhost/hologram.js?v=1',duration:7};
  const baska = {sourceURL:'http://localhost/konsol.js',duration:45};
  const kareler = [[70,[betik,baska,betik]], [51,[baska]], [50,[betik]]]
    .map(([duration,scripts]) => ({startTime:2,duration,scripts}));
  let an = 0;
  const olc = vm.runInNewContext(kod,{
    URL, document:{baseURI:'http://localhost/'}, performance:{now:() => an},
    maestroCekirdek:{holo:{olcum:() => ({kademe:2,kare:an ? 24 : 0})}},
    PerformanceObserver:class {
      static supportedEntryTypes = ['long-animation-frame'];
      observe() {} disconnect() {} takeRecords() { return kareler; }
    },
    setTimeout(bitir) { an = 1000; bitir(); }, setInterval() {}, clearInterval() {}
  });
  const sonuc = await olc(1000);
  assert.equal(sonuc.fps,24);
  assert.deepEqual(JSON.parse(JSON.stringify(sonuc.uzunKareler)),
    [{ms:2,kareMs:70,hologramBetikleriMs:[7,7]}]);
});

test('TAU ekolayzeri hologram üçgeninin konturunu aynalı izler, halkalar üçgen genişler', () => {
  const ciz = vm.runInNewContext(kaynak.replace(/^export /gm,'') + '\npartiCiz');
  const bant = new Float32Array(72).fill(.5), tepeler = new Float32Array(72);
  const iz = [], git = [], yay = [];
  const bos = () => {};
  const g = {beginPath:bos,stroke:bos,save:bos,restore:bos,fill:bos,closePath:bos,
    moveTo:(x,y) => git.push([x,y]),lineTo:(x,y) => iz.push([x,y]),arc:(...args) => yay.push(args)};
  ciz(g,bant,{dalga:Uint8Array.of(128,255,0,128),vuruslar:[100,900]},1000,.02,319,100,500,400,tepeler,{tau:true,q:1});
  assert.equal(iz.length,6+144+180+161);
  assert.equal(yay.length,144);
  // Vuruş halkası üçgendir: köşeleri (±s, -.575s) ve (0, 1.148s).
  assert.ok(Math.abs(iz[0][1]/iz[2][1]+.575/1.148) < 1e-9 && iz[2][0] === 0);
  const kenar = Math.hypot(1,1.723);
  for (let i = 0; i < 72; i++) {
    const [ic1,ic2] = git.slice(4*i,4*i+2), [dis1,dis2] = iz.slice(6+2*i,8+2*i);
    assert.equal(ic1[0],-ic2[0]); assert.equal(dis1[0],-dis2[0]); assert.equal(dis1[1],dis2[1]);
    const [x,y] = ic2;
    const uzaklik = Math.min(Math.abs(y+57.5) + (x > 100 ? 1 : 0), Math.abs(1.723*x + y - 114.8)/kenar);
    assert.ok(uzaklik < 1e-6, `çubuk ${i} kontur üstünde`);
    assert.ok(Math.hypot(...dis2) > Math.hypot(x,y), `çubuk ${i} dışa uzar`);
  }
  assert.ok(Math.abs(git[1][0]-iz[7][0]) < 1e-9 && iz[7][1] < git[1][1]); // Bas üst kenara dik.
  const sonIc = git[4*71+1], sonDis = iz[6+143];
  assert.ok((sonDis[1]-sonIc[1]) > 3*Math.abs(sonDis[0]-sonIc[0])); // Tepede aşağı döner.
});

test('parti hologramı dönen tam ton çemberi kullanır; oto onayda da RGB döner', () => {
  const {kur, kareCiz, goster, renk} = denemeOrtami();
  const h = kur();
  goster(); kareCiz(10);
  h.bantlar([],{baslangic:0,bas:0,vuruslar:[]});
  h.ayarla({parti:true,duygu:'nese',duyguT:10});
  kareCiz(1000); const ilk = renk();
  kareCiz(9000); const sonra = renk();
  assert.notEqual(ilk,sonra);
  for (const r of [ilk,sonra]) assert.ok(r !== '#00D4FF' && !r.startsWith('hsla(42,'), r);
  h.ayarla({parti:true,otoOnay:true}); kareCiz(9100); const oto1 = renk();
  kareCiz(17000); const oto2 = renk();
  for (const r of [oto1,oto2]) assert.ok(r !== '#D9777A' && r !== '#00D4FF', r);
  assert.notEqual(oto1,oto2);
  h.kaldir();
});

test('kademe 3 ekran hızında, kademe 1 ve üç dakika olaysızlık 30 fps çizer', () => {
  const {kur, kareCiz, goster} = denemeOrtami();
  const h = kur();
  goster();
  for (let i = 0; i < 6; i++) kareCiz(10+i*1000/60);
  assert.equal(h.olcum().kare,6);
  h.kalite(1);
  kareCiz(10+6*1000/60); kareCiz(10+7*1000/60);
  let once = h.olcum().kare;
  for (let i = 8; i < 14; i++) kareCiz(10+i*1000/60);
  assert.equal(h.olcum().kare-once,3);
  h.kalite(3);
  kareCiz(200000);
  once = h.olcum().kare;
  for (let i = 1; i < 7; i++) kareCiz(200000+i*1000/60);
  assert.equal(h.olcum().kare-once,3);
  h.ayarla({mod:'dusunuyor'});
  once = h.olcum().kare;
  for (let i = 7; i < 13; i++) kareCiz(200000+i*1000/60);
  assert.ok(h.olcum().kare-once >= 5);
  h.kaldir();
});

test('eski kademe kaydı yok sayılır; otomatik 0 kaydı 1 altına inmez, elle 0 kalır', () => {
  const eski = denemeOrtami(undefined,{'maestro.holo.kademe':JSON.stringify({k:0,oto:false,t:1})});
  assert.deepEqual([eski.kur().olcum().kalite,eski.kur().olcum().kademe],['oto',3]);
  const oto = denemeOrtami(undefined,{'maestro.holo.kademe2':JSON.stringify({k:0,oto:true,t:Date.now()})});
  assert.equal(oto.kur().olcum().kademe,3);
  const elle = denemeOrtami(undefined,{'maestro.holo.kademe2':JSON.stringify({k:0,oto:false,t:1})});
  assert.equal(elle.kur().olcum().kademe,0);
});

test('fare sahnede eğim ve tıklamada itki dalgası verir, kaldırınca dinleyiciler gider', () => {
  const {kur, kareCiz, goster, dinleyici, yay} = denemeOrtami();
  const h = kur();
  assert.deepEqual([...dinleyici.keys()].sort(),['pointerdown','pointerleave','pointermove']);
  goster(); kareCiz(10); kareCiz(30);
  let once = yay(); kareCiz(50);
  const olagan = yay()-once;
  dinleyici.get('pointermove')({clientX:300,clientY:40});
  dinleyici.get('pointerdown')({clientX:300,clientY:40});
  once = yay(); kareCiz(70);
  assert.equal(yay()-once,olagan+1);
  dinleyici.get('pointerleave')();
  h.kaldir();
  assert.equal(dinleyici.size,0);
});

test('sahne rozeti açıklamadaki kart sayısını yinelemez', () => {
  const onayda = {kip:'onay',onay:1};
  assert.equal(rozetMetni(onayda,kipCoz(onayda).alt),'');
  assert.equal(rozetMetni({onay:1,otoOnay:true},'1 kart'),'Oto onay');
  assert.equal(rozetMetni({onay:2},'orkestra hazır'),'2 kart','açıklama başka bir şey söylüyorsa sayı rozette kalır');
});
