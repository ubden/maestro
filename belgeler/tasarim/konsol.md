# Konsol tasarımı

Konsol sayfasını (`sunucu/pi/panel/static/`) değiştirmeden önce okuyun. "Ek A" incelemede tek tek denetlenir ([REVIEW.md](../../REVIEW.md)).

## Yerleşim

- **Üst çubuk:** solda logo, "Maestro" ve durum noktası; ortada gezinme (Merkez, Ajanlar, Görevler, Ofis, Kütüphane); sağda Onaylar, Oto onay, Terminal, Ayarlar, Profil. Telefonda gezinme alt çubuğa iner.
- **Sahne sütunu (sol):** ses göstergeleri, hologram, durum başlığı, kip göstergeleri; altında Bekleyenler şeridi, Görevler ve Orkestra bandı.
- **Sohbet sütunu (sağ):** başlık, akış, çalışan araç ve alt ajan kartları, yazma kutusu, alt satır (oto onay rozeti, sayaç, yanıt süresi).
- **Alt bilgi:** işlemci, bellek, disk ve sıcaklık ölçüleri, altyapı özeti, saat, sürüm.
- **Sistem paneli:** ayrıntılı ölçüler, Orkestra ve Altyapı. 1180 pikselin üstünde sahne ile sohbeti sağa iter, altında örtüyle açılır.

### Telefon

Sohbet önceliklidir ve sayfa kaymaz. Sahne üstte tek satırdır (küçük hologram, durum ve Odak düğmesi); kipler ve tam sahne Odak görünümündedir. Ölçüler, alt bilgi ve yanıt süresi Sistem çekmecesine taşınır. Yatay telefonda yalnız başlık, sohbet ve giriş kutusu kalır.

Konuşma bas konuştur (`bas-konus.js`, 28 Aralık 2026). Birincil işaretçisi parmak olan cihazda mikrofon yalnız düğme basılıyken açıktır; sürekli dinleme, uyandırma sözü ve alkış orada çalışmaz.

- Düğme giriş kutusunun altında, tam genişlikte ve 56 piksel yüksektir. Yazarken boş kutuda satırın sonunda simgeye iner, metin girilince yerini gönder düğmesine bırakır.
- Döküm paneli kutunun üstünde açılır ve yerleşimi kaydırmaz: basılı parmağın altındaki düğme yerinden oynamaz.
- Söz hiçbir durumda sessizce kaybolmaz: kesilen ya da reddedilen söz yazı kutusuna düşer, kopan tanıma bağlantısı bellekteki sesle artan aralıklarla yeniden kurulur. Balon hemen çizilir; panelden dokuz saniyede yankı gelmezse kalkar ve söz kutuya döner. Son döküm gelmediyse yarım söz kendiliğinden gönderilmez. Kutuya dönen söz değiştirilmeden yeniden gönderilirse aynı kimlikle gider ve panel onu iki kez işlemez.
- Basmak dinlemeyi bu sayfaya alır, yanıt bitip sekiz saniye geçince önceki cihaza geri verir. Dinleme sırası, devir kaydı ve ses yeri telefon hiç araya girmemiş gibi kalır. Bu gidiş gelişler sohbete satır yazmaz.

### Neden böyle

- Yazma kutusunun yanında ikinci bir oto onay anahtarı yoktur: gönder düğmesinin yanında yanlışlıkla dokunulur. Yerine kapatılabilir rozet durur.
- Konsol WebGL çekirdek yerine 2B hologram çizer. Masa penceresi ve televizyon WebGL çekirdekle kalır.
- Sohbet sütununun payı yaklaşık yüzde 38, en az 360 pikseldir. Ayırıcıyla değiştirdiğiniz genişlik tarayıcıda saklanır.
- Renk önceliği: sizi duyuyor (yeşil), son sözünüzün duygusu, onay bekliyor (kehribar), bağlantı yok, uyku, temel ton.

## İlkeler

1. **Özellik kaybolmaz.** Görünümü değiştiren iş hiçbir işlevi düşürmez.
2. **DOM sözleşmesi korunur.** Kimlik, sınıf ve veri özniteliği yeniden adlandırılmaz; öğe taşınır ve yeniden giydirilir. Sınamanın birebir aradığı satır, sınamasıyla aynı commit'te değişir.
3. **Satır içi olay işleyicisi, `innerHTML` ve genel değişken eklenmez.**
4. **Tasarım değişkenleri tek yerdedir:** `index.html` içindeki `:root` (Ek B).
5. **Yeni statik dosya açılmaz.** Kabuk mantığı `duzen.js`'e, kabuk stili `ayarlar.css`'e ve satır içi stile yazılır.
6. **Kırılma noktaları 760 ve 1180 pikseldir.** Dört modül ve sınamalar buna bağlıdır.
7. **Hareket ve erişilebilirlik:** yalnız `transform` ve `opacity` canlandırılır; `prefers-reduced-motion` her şeyi durdurur; dokunma hedefi 40 piksel, alt gezinmede 44; odak sırası görsel sırayla aynıdır; metin karşıtlığı en az 4,5:1; durum yalnız renkle anlatılmaz.
8. **Televizyonun görünümü değişmez.** `app.js` ve `parti.js` ortaktır.

## Ölçütler

- Yeni istek ve yeni yazı tipi yok; satır içi stil en çok 50 KB, hologram en çok 14 KB (gzip).
- Hologram: orta sınıf telefonda yanıt akarken kare başına çizim ortalaması 6 milisaniyenin altında, 50 milisaniyeyi aşan görev yok. Sahne ekran dışındayken ya da pencere açıkken kare çizilmez.
- Yazma kutusunda gecikme 200 milisaniyenin altında.

## Doğrulama

Depo kökünden, Linux'ta:

```sh
node --test sunucu/posta/*.test.mjs
(cd sunucu/posta && python3 -m pytest -p no:cacheprovider -o addopts= -q test_panel_duzen.py test_panel_hologram.py test_masa.py)
```

Sınamalar kaynak metnini okur, tarayıcı açmaz. Görünümü `sunucu/posta/onizleme_konsol.py` ile bakarak denetleyin; örnek durumları (akan yanıt, kartlar, kırmızı tema, bağlantı kopması) canlı Maestro'ya dokunmadan oynatır. 1440, 1024 ve 390 piksel genişlikte, iki temada bakın.

Televizyonla ortak dosyaya dokunduysanız televizyonda kare hızına, masa penceresinde de yalnız şerit ve kartların göründüğüne bakın.

## Ek A: uygulama tuzakları

1. **Terminal bağlantısı, `.otoAnahtar` ve `#ayarAc` `header`'ın doğrudan çocuğu kalır.** `ag.js`, `ofis.js`, `tembel.js` ve `kutuphane.js` düğmelerini bunların yanına ekler; sarmalarsanız modül çalışmaz.
2. **`#sahne` içine yeni öğe konmaz.** `konsol.js` sahnedeki tıklamayı mikrofona bağlar ve masa kipinde `#sahne`'yi dar şeride taşır. Yeni araç kardeş olur: `.sahne-cerceve` içinde `.sahne-ust`, `#sahne`, `.sahne-alt`.
3. **`.kabuk` ve `.orta` içine eklenen her durağan öğe için** satır içi stilde `html[data-masa] … {display:none!important}` kuralı gerekir. Masa penceresi CSS dosyası, dış yazı tipi ve görsel yüklemez. Tıklanabilir bölgeleri `#masa .onay`, `#masa button` ve `[data-masa-tiklanir]` seçicisidir.
4. **`app.js`'in zorunlu kimlikleri:** `isik`, `cpuC`, `belC`, `disC`, `sicC`, `altyapi`, `uyeler`, `surecS`. Biri eksikse ölçüler hiç yayılmaz. Öğeyi silmeyin, taşıyın.
5. **Görevler ve Bekleyenler `#gorevYuva`'ya yerleşir,** o yoksa `#ajanlar`'ın yanına. İkisini birlikte taşımayın.
6. **Gezinme iki katmanlıdır:** JS'siz de çalışan düz başlık ve `duzen.js`'in düğmeleri `nav#gezinme` içine sabit sırayla taşıması. `nav`, `header`'ın içinde ve Terminal'den önce durur.
7. **Modüllerin ürettiği stiller basamakta sondadır.** Merkezden ezmek için kimlikli seçici kullanın (`#gezinme .ag-dugme svg`). Bu stilleri modülden çıkarmayın: masa penceresi onları yalnız böyle alır.
8. **Oto onayın tek doğruluk kaynağı `#otoOnay`'dır.** Alt satırda yalnız `#otoRozet` durur. İpucu metni birebir sınanır (`oto_ipucu.test.mjs`).
9. **Orkestra bandı `#uyeler`'in aynasıdır** (`MutationObserver`). Hâli ikinci kez yorumlamayın.
10. **`app.js` ve `parti.js` televizyonla ortaktır.** Çekirdek rengi `--cekirdek`'ten okunur; `tv.html` onu tanımlamadığı için yedek renge düşer.
11. **Vurgu rengi ile "iyi" yeşili ayrı tonlardır** (`--vurgu`, `--iyi`). "Sürüyor" ile "tamam" karışmamalıdır.
12. **Değişkenlerin kopyaları vardır:** `ornek-gosterim.html` (`:root`), `gosterim.css`, `md.js` (Mermaid renkleri), `index.html` ile `pwa/manifest.webmanifest` (tema rengi), `ofis.css`, `posta.js`, `terminal.js`. Bir rengi değiştirirken hepsine bakın.
13. **Sabit konumlu öğeler** `--alt-pay` ve `--ust-yuk` ile kayar. Katman sırası: alt gezinme, çekmece, görev çekmecesi, gösterim penceresi, terminal, posta.
14. **Simge kısıtları:** Terminal bağlantısının içi tam `>Terminal</a>` kalır, simge `::before` ile gelir. Logo satır içi `<svg>`'dir.
15. **Yeni tam ekran kip Escape sırasına girer:** `maestroDuzen.durum().cekmece` değerini doğru vermelidir.
16. **CSS biçimi:** kural tek satırda ve boşluksuzdur (`.a .b{c:d;e:f}`). Sınamaların aradığı satırlar, betik satırlarının sırası, `konsol.js`'in en sonda olması ve `// …-SAF-BAS/SON` işaretleri bayt düzeyinde korunur.
17. **`header` kuralında `transform`, `filter`, `contain` ve `backdrop-filter` olmaz;** alt gezinme `position:fixed` kullanır.

## Ek B: değişken tablosu

| Değişken | Değer |
|---|---|
| `--zemin` | `#090c0f` |
| `--yuzey-0` (üst çubuk, bant, alt bilgi) | `#0e1215` |
| `--yuzey-1`, `-2`, `-3` | `#101316`, `#181d22`, `#22282e` |
| `--cizgi`, `-2`, `-3` | `#272d31`, `#343c43`, `#4a545c` |
| `--orten` | `rgba(3,6,8,.68)` |
| `--metin`, `-2`, `-3` | `#f1f5f6`, `#abb4bd`, `#98a3ab` |
| `--vurgu`, `--vurgu-ustu` | `#6ff4ce`, `#072521` |
| `--uyari` | `#ffcd75` |
| `--hata`, `--hata-ustu` | `#ff8f8a`, `#321718` |
| `--bilgi` | `#81bbff` |
| `--sensei`, `--sensei-metin` | `#b19aff`, `#c9aaff` |
| `--iyi` | `#b5ea75` |
| `--cyan`, `--violet`, `--emerald`, `--amber`, `--deepsky` | `#6fe8ff`, `#b19aff`, `#69ebc7`, `#ffcd75`, `#81bbff` |
| `--grafik-1…8` | `#69ebc7`, `#81bbff`, `#b19aff`, `#ffaf73`, `#6fe8ff`, `#ff8f8a`, `#ffcd75`, `#98a3ab` |
| `--kip-*` | dinleme `#6fe8ff`, konuşma `#c9aaff`, düşünme `#ffcd75`, parti `#ff92dd` |
| `--cekirdek` | `#00D4FF`; `app.js` okur |
| `--yazi-baslik`, `--yazi-ust` | `var(--yazi-govde)` (Inter); Sora ve Space Grotesk dosyalarını yalnız televizyon kullanır |
| `--r-1…4` | 8, 12, 16, 20 px |
| `--ust-yuk`, `--bant-yuk`, `--alt-yuk`, `--gezinme-yuk` | 50, 40, 62 (dar 50), 58 px |

Kırmızı tema (`:root[data-tema=kirmizi]`): `--vurgu:#ff908b`, `--zemin:#140b11`, `--yuzey-0/1:#1a1016`, `--yuzey-3:#372029`, `--cizgi:#422831`, `--cizgi-2:#62333b`, `--metin-3:#c599a5`.

## Ek C: durum ve ton

Hologram durumu `K` nesnesinden okur: `K.mod` (`bos`, `uyku`, `dinliyor`, `duyuyor`, `dusunuyor`, `konusuyor`), `K.seviye` (0 ile 1 arası), `K.onay` (kart sayısı), `K.duygu` (son sözünüzün tonu, 8 saniye), `K.parti` (bas düzeyi). Olaylar: `maestro-cekirdek`, `tema`, `maestro-orkestra`, `maestro-durum`.

Kip önceliği (ilk tutan): bağlantı yok → duyuyor → konuşuyor → onay bekliyor → dinliyor → düşünüyor (anlıyor ve yazılı yanıt dahil) → uyku → hazır. Hata kip değildir: kısa çakma ve 4 sn alt satır.

| Durum | Kip göstergesi | Başlık / alt satır | Hologram |
|---|---|---|---|
| Bağlantı kapalı ya da veri iki kez gelmedi | yok | "Bağlantı yok" / "yeniden bağlanıyor" | soluk, çeyrek hız, titreme |
| Duyuyor | Dinleme | "Sizi duyuyorum" + canlı yazı | dinleme çubukları, genlik ses düzeyi |
| Konuşuyor | Konuşma | "Konuşuyorum" | konuşma halkaları |
| Onay bekliyor | Düşünme + rozet | "Onayınızı bekliyor" / "n kart" | kuyruklar durur; 0,8 Hz nabız |
| Dinliyor | Dinleme | "Dinliyorum" | çubuklar, düşük genlik |
| Düşünüyor / anlıyor | Düşünme | "Düşünüyorum" / orkestra özeti | üç kuyruklu yay; TAU'da iç girdap |
| Yazılı yanıt akıyor (`yanit` → `tamam`) | Konuşma (sessiz) | "Yanıtlıyorum" | halkalar, yapay ritim |
| Uyku | Hazır (soluk) | "Maestro ile uyanır" | hız 0,4 |
| Hazır | Hazır | "Hazırım" / "orkestra hazır · yük x" ya da "n alt ajan çalışıyor" | sakin nefes; `ajan` olayında çakma |
| Parti | Parti | Duygu göstergesinde mavi "Parti modu", oto onay açıkken kırmızı "Parti modu · Oto onay" | 72 bandın aynalı 144 çubuğu, tepeler, zaman dalgası halkası ve alt dalga, en çok altı vuruş halkası; Ark'ta küreyi saran çember, TAU'da hologram üçgeninin dış konturu (kenara dik, köşede yumuşak dönüş; halkalar üçgen genişler); basla atan çekirdek. RGB: çubuklarda tam ton çemberi, zamanla dönen ton, vuruşta parlama; hologram da aynı tonla döner. Oto onay açıkken tema kırmızıya döner, hologram ve spektrum RGB döngüsünü sürdürür. Duyuyor, onay bekliyor ve bağlantı kopuk kiplerinde hologram kendi rengini korur. Konsolda sahnenin üstünde "Şimdi çalıyor" cam kartı (TV şeridi değişmez) |
| Oto onay | değişmez + rozet | partide "Parti modu · Oto onay", diğer kiplerde değişmez | hareket hızlanır, koruma katmanı kalkar. Parti kapalıyken temel ton sabit kırmızıdır |

Parti kapalıyken çekirdeğin temel rengi normalde `#00D4FF`, oto onayda `#D9777A`. Düşünme, konuşma, dinleme ve hazır kipleri hareket ve kip çubuğuyla gösterilir. Çekirdekte duyuyor yeşili, son sözünüzün duygusu (8 sn, ardından yumuşak dönüş), onay kehribarı, bağlantı yok, uyku ve temel ton sırasıyla değerlendirilir. Konsoldaki duygu göstergesi salt okunurdur.

Duygu eşlemesi: neşe → Mutlu, üzüntü → Üzgün, heyecan → Heyecanlı, öfke → Endişeli, şaşkınlık → Heyecanlı (düşük şiddet).

## Ek D: `hologram.js`

- Tek dosya, bağımlılıksız; hedef ≤ 48 KB ham. `export function kur(kap, secenek)` → `H` (`ayarla({kip, duygu, koruma, tonKilidi})`, `enerji`, `bantlar`, `olay`, `bicim('tau'|'ark')`, `kalite('oto'|0..3)`, `durakla`, `olcum`, `kaldir`); `arkKucuk` (Ofis ve masa için küçük çekirdek); saf işlevler `asama, arkGeometri, izdusum, agirlikAdimi, kipCoz, tonSec, duyguEsle, kademeKarari` `// HOLOGRAM-SAF-BAS/SON` arasında. Kalıcı tercihler `maestro.holo.bicim`, `maestro.holo.kademe2`.
- Döngü: tek `requestAnimationFrame`; kademe 3 ve 2'de tavansız (ekran hızı, ~60 fps), Hazır ve uykuda da; partisiz üç dakika olaysızlıkta 30; kademe 1'de 30 tavan. Fare: sahne üzerinde imleçle eğim ve paralaks (ayrılınca yumuşakça sıfır), basınca itki dalgası; durağanda ve hareketi azaltta kapalı, mikrofon tıklamasına dokunmaz. Yalnız `#sahne` ekranda, sekme görünür ve kipsel pencere açık değilken çalışır (`:modal`, yedeği `dialog[open]`; 5 Hz durum tiki). Yerleşim yalnız boyut değişince ölçülür.
- `app.js` bayrağı: `const HOLO = document.documentElement.dataset.holo === '1'`; `renderer` bayrak varken kurulmaz; `boyutla()` ve `baslat()` erken döner. Bayrağı `index.html`'in ilk satır içi betiği yalnız masa değilken koyar. Masa ve TV bayraksız, WebGL çekirdekle kalır.
- `parti.js`: `K.partiBant` canlı bantları, `K.partiSes` bası, zaman alanı örneklerini ve son altı vuruşun zamanını taşır (hologram güncel parti tonunu `K.partiSes.ton`'a yazar). Hologram etkinse ekolayzeri kendi tuvaline çizer. Konsolda parça şeridi yerine "Şimdi çalıyor" cam kartı (`.parti-yuva` > `.parti-kart`, `#sahne`'nin önündeki kardeş; mini ekolayzer, "Çalıyor" + dalga simgesi, ad, sıra, ilerleme, süre; duraklat / sonraki / kapat; kademe ≥ 2'de `backdrop-filter`). TV ortak analiz verisini kendi parti katmanında çizer.
- Kayıt: `panel.py` `STATIK["/hologram.js"]` ve `STATIK_GRUPLARI["konsol"]`; TV grubuna ve `masa.py`'ye eklenmez. `index.html`'de tampon betiğinden sonra `<script type="module" async src="hologram.js"></script>`.

| Kademe | Bloom | Ark örtüsü | Toz | Piksel oranı |
|---|---|---|---|---|
| 3 Tam | çeyrek tuval + bulanıklık | 42 × 77 | tam | ≤ 1,5 ve 1,5 MP |
| 2 Orta | küçült-büyüt | 21 × 39 | yarı | 1,25 |
| 1 Düşük | yok | üç basit yay | 150 | 1,0; 30 fps tavan |
| 0 Durağan (yalnız hareketi azalt ya da elle) | yok | durum değişince tek kare | durağan | 1,0 |

Başlangıç: hareketi azalt → 0; kayıtlı kademe → o (otomatik kayıtta 0 geçersiz); dokunmatik ya da ≤ 4 çekirdek → 2; masaüstü → 3. Düşürme: 2,5 sn ısınmadan sonra 3 sn'lik pencerede çizim ortalaması > 8 ms ya da kare aralığının %90'lık değeri hedefin (tavansızda 60 fps = 16,7 ms, 30 fps tavanda 33,3 ms) 1,6 katını geçerse bir kademe iner; kısa takılma %90'lık değere girmez. Otomatik düşüş en çok kademe 1'e iner; 0 yalnız hareketi azalt ya da Ayarlar'da elle seçimdir. Oturum içinde kendiliğinden yükselmez; 7 gün sonra bir üst kademe yeniden denenir. Yedekler: tuval `filter` yoksa bulanıklıksız bloom; `roundRect` yoksa `arcTo`.

## Ek E: Ofis

Ofis sahnesinin tasarımı: [ofis.md](ofis.md).
