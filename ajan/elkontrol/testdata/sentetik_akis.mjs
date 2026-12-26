// sentetik_akis.mjs — elkontrol sinamasi (sentetik_test.go): el sayfasinin
// (ajan/el/web/el-sayfa.mjs: sentetikBaslat + isle) Go'ya yolladigi iletileri
// KAMERASIZ ve PENCERESIZ, ayni el-mantik.mjs ve sentetik.mjs ile uretir. Her
// satir bir sayfa iletisidir ({t, veri}); veri alanlari el-sayfa.mjs isle()
// ile ayni. Go'nun ack'iyle donen gercek imlec yerine (el-mantik.test.mjs kos
// gibi) hedef degisince imlec oraya gitmis sayilir.
//
// Kullanim: node sentetik_akis.mjs <senaryo> '<ayar JSON>' '<ekran JSON {monitor, sanal, imlec}>'
import { IslemHatti, eylemOzeti } from "../../el/web/el-mantik.mjs";
import { SENARYOLAR, senaryoKareleri } from "../../el/web/sentetik.mjs";
import { imlecKipi } from "../../el/web/bindirme.mjs";

const [ad, ayarJ, ekranJ] = process.argv.slice(2);
const ayar = JSON.parse(ayarJ), ekran = JSON.parse(ekranJ);
const tani = SENARYOLAR[ad];
if (!tani) { console.error("bilinmeyen senaryo " + ad); process.exit(2); }
const yaz = (t, veri) => process.stdout.write(JSON.stringify({ t, veri }) + "\n");

const s = tani(ekran.monitor, ayar);
const kareler = senaryoKareleri(s.bolumler, ayar, ekran.monitor);
const hat = new IslemHatti(ayar, { ...ekran.monitor, sanal: ekran.sanal });
if (ekran.imlec) hat.imlecBildir(ekran.imlec);
yaz("senaryo", { ad, beklenen: s.beklenen, kare: s.kare || null, goreli: s.goreli || null });
yaz("el_hazir", { kaynak: "sentetik", temsilci: "", model_ms: 0, wasm_ms: 0, el_sayisi: ayar.el_sayisi, kamera: { etiket: "sentetik", genislik: 640, yukseklik: 360, kare_hizi: 30 } });
const uretilen = [];
let n = 0, onceki = null;
for (const k of kareler) {
  const { cikti } = hat.adim(k.t, k.eller || (k.el ? [k.el] : [])); // Asama 13: iki elli kareler
  yaz("el_kare", {
    n: ++n, durum: cikti.durum, el: cikti.el, eller: cikti.eller, birincil: cikti.birincil || 0, hedef: cikti.hedef,
    eylemler: cikti.eylemler, poz: cikti.gosterge.poz || "", harici: cikti.gosterge.harici || "", basili: cikti.gosterge.basili || "",
    kip: imlecKipi(ayar), kavrama: !!cikti.gosterge.kavrama, kenar: !!cikti.gosterge.kenar,
    gecikme: { yakalama_ms: 0, model_ms: 0, toplam_ms: 0 },
  });
  for (const e of cikti.eylemler) uretilen.push(e);
  if (cikti.hedef && (!onceki || onceki.x !== cikti.hedef.x || onceki.y !== cikti.hedef.y)) hat.imlecBildir(cikti.hedef);
  if (cikti.hedef) onceki = cikti.hedef;
}
yaz("senaryo_bitti", { ad, uretilen: eylemOzeti(uretilen), kare: n });
