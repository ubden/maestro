# Sesli masaüstü: tasarım

Bu belge masa penceresinin, tünelin, onay kuralının ve el kontrolünün nasıl birleştiğini ve neden böyle olduğunu anlatır. Kurulum ve kullanım: [`BENIOKU.md`](BENIOKU.md). İleti ve uçların biçimi: [`protokol/PROTOKOL.md`](../protokol/PROTOKOL.md).

## Akış

1. Tepsi parçası (kullanıcı oturumunda çalışır) alkış dinleyicisini açar. Çift alkış pencereyi uyandırır.
2. Pencere gizli kurulur; aynı anda bilet, tünel ve panel denetlenir. Denetim başarısızsa pencere hiç gösterilmez, tepsi nedeni bildirir.
3. Pencere, konsolun kendi sayfasını masa kipinde (`?masa=1`) yükler. Adresi tepsi parçasındaki yerel vekildir: `http://127.0.0.1:<rastgele port>/<rastgele önek>/`.
4. Sayfa karşılama cümlesini ister; panel sesi ve altyazıyı gönderir.
5. Konuşma konsolun ses yolundan akar. Ses aynı pencerede çalınır; yankı giderimi böyle çalışır.
6. Pencere sessizlikte, "kapat" ya da "bilgisayarı bırak" sözüyle ya da ikinci çift alkışla kapanır ve yok edilir. Dinleyici çalışmayı sürdürür.

LocalSystem servisi mikrofon, pencere ve vekil kullanmaz; hepsi oturum parçasındadır.

## Masa tüneli

Sayfa ve bütün bağlantıları tek bir yoldan geçer. Tarayıcıya gizli değer konmaz, ikinci bir giriş yoktur.

```
pencere ──http/ws──> tepsi vekili (127.0.0.1) ──https/wss + bilet──> merkez /pwa/ajan/masa/* ──http/ws + yerel anahtar──> panel
```

- **Bilet:** tepsi parçası servisten ister, servis merkeze kendi kimliğiyle sorar. Merkez ajana ve oturuma bağlı, 10 dakikalık, yenilenebilir bir bilet verir. Ajanın kendi belirteci kullanıcı oturumuna hiç inmez. Bilet diske ve günlüğe yazılmaz.
- **Merkez:** bileti doğrular, yalnız izinli yolları panele iletir, isteğe ajan kimliğini (`X-Maestro-Masa`) ve panelin yerel anahtarını ekler. Tünel `--masa-panel` verilmezse kapalıdır.
- **Panel:** bu başlıkla gelen bağlantı "masa bağlantısı"dır. Başlık yalnız geçerli yerel anahtarla birlikte kabul edilir; tarayıcı ya da tünel başlığı taşıyan masa isteği reddedilir.
- **Vekil:** yalnız `127.0.0.1`'i dinler; port ve yol öneki her açılışta rastgeledir. Merkeze yalnız HTTPS ile gider (düz HTTP yalnız merkez aynı makinedeyse). Sayfa ile merkez arasında yalnız izin listesindeki başlıklar geçer: çerez, `Referer`, `Origin` ve `X-Maestro-*` geçmez.
- **Sınırlar:** istek gövdesi 1 MiB, yanıt 64 MiB, istek 5 dakika, eşzamanlı WebSocket 4, WebSocket iletisi 1 MiB. Bilet reddedilirse okuma istekleri taze biletle bir kez yinelenir, POST yinelenmez.

### Mutlak yollar

Konsol sayfası bazı yolları mutlak yazar: `/ws`, `/vad/…`, `/pwa/…`. Bunlar vekilin önekini taşımaz.

- Vekil önekli her yanıta `HttpOnly`, `SameSite=Strict` bir oturum çerezi koyar. Değer her açılışta yeniden üretilir.
- Öneksiz istek yalnız bu üç yol için ve yalnız bu çerezle kabul edilir. Kalan her öneksiz istek 404 alır. Öneksiz WebSocket ayrıca `Origin` ister.
- Her istekte `Host` tam `127.0.0.1:<port>` olmalı, `Origin` varsa vekilin kökeni, `Sec-Fetch-Site` varsa `same-origin` ya da `none` olmalıdır. Başka bir yerel sayfa ve DNS yeniden bağlama burada takılır.

Bu kurallar tarayıcıdaki başka sayfalara karşıdır. Aynı Windows hesabında çalışan bir programa karşı sınır değildir ("Kalkanın sınırı").

### İzin listesi

Merkez panele yerel anahtarı kendisi eklediği için bu liste panelin iç uçlarını masaya kapatan kapıdır. Panel kendi listesini ayrıca uygular. İkisinde de varsayılan rettir (404).

| İzinli | Neden |
|---|---|
| GET/HEAD `/` ve konsolun modülleri (`/app.js`, `/konsol.js`, `/pencere.js`, `/posta.js`, `/ag.js`, `/three.module.min.js`) | Sayfanın kendisi |
| GET/HEAD `/vad/*`, `/pwa/*` | Konuşma algılama dosyaları, simgeler |
| GET `/api/durum` | Çekirdek görünümünün durum yoklaması; gizli değer taşımaz |
| POST `/api/stt-token` | Konuşma tanıma için tek kullanımlık belirteç |
| WS `/ws` | Sohbet, onay kartları, ses |
| `/masa/*` | Masa ayarı |

Bilerek dışarıda: servis çalışanı, onay, posta, ajan yönetimi, bildirim, ayar ve yükleme uçları, `/gelen/*`, `/terminal/`. Merkezin listesini `MAESTRO_MASA_IZINLI` değiştirir; genişletirken hangi iç ucu açtığınıza bakın.

Masa WebSocket'inden kabul edilen iletiler de listelidir: konuşma, `onay_yanit` (kuraldan geçer), kesme, görünürlük ve masa iletileri. Otomatik onay, model seçimi ve sıfırlama masadan yapılamaz. Masaya sohbet geçmişi ve HTML gitmez.

## Onay kuralı

Masa bağlantısından gelen onay için:

| İş | Sesle | Elle (penceredeki düğme) |
|---|---|---|
| Sıradan kart (komut, dosya, program) | kabul | kabul |
| Posta gönderme | varsayılan ret; açılırsa kabul | varsayılan ret; açılırsa kabul |
| "Her zaman sor" (yeni cihaz kodu, kimlik iptali, durdurma kodu, anahtar ve ayar dosyaları) | ret | ret |

- Onay yalnız `MAESTRO_MASA_ONAY_AJAN` ayarında kimliği yazan ajanlardan alınır; boşsa hiçbir cihazdan alınmaz. Listede olmayan cihazda kart Onayla düğmesi olmadan görünür. Televizyon ajanı listeye yazılsa da onay veremez.
- Çalışacak metin 3000 karakterden uzunsa kart kısaltılmış açılır; "Tümünü göster"e basılmadan Onayla düğmesi açılmaz.
- Kart özetiyle birlikte onaylanır. Özet bu bağlantıda gösterilenden farklıysa, kart daha önce yanıtlandıysa ya da hiç gösterilmediyse onay reddedilir.
- **Sesle** onay ancak kart sesle okunduktan sonra, sözlükteki bir cümleyle tam eşleşince ve Maestro'nun kendi sesiyle örtüşmeyince geçerlidir (çalma aralığı ve sonraki 800 ms). "Onaylamıyorum" ya da "onayla lütfen" eşleşmez. Sözlük: `MAESTRO_MASA_ONAY_SOZLERI`, `MAESTRO_MASA_RET_SOZLERI`.
- **Elle** onay ancak kart en az 1,0 saniye göründükten sonra geçerlidir. Düğme bu süre boyunca kapalıdır.
- Reddetmek her zaman serbesttir. Otomatik onay masadan açılamaz.
- Her karar günlüğe, kabul edilen her onay konsola ve Slack kartına "masadan sesle" ya da "masadan elle" diye yazılır.

**Maestro'nun kendi girdisi.** Fare ve klavye görevleri kartsızdır, bu yüzden Maestro'nun kendi onay yüzeyine ulaşması ayrıca engellenir:

1. *Kumanda:* ön plandaki ya da tıklanacak noktadaki pencere Maestro'nun onay yüzeyiyse (masa penceresi, konsol sekmesi) görev `korunan_pencere` ile reddedilir (çıkış 109). Pencere okunamıyorsa da reddedilir.
2. *Masa kalkanı:* pencere açıkken işletim sisteminin yapay saydığı fare ve tuş basmaları masaya ulaşmaz. Uzak destek yazılımı, ekran klavyesi ve sesle erişim de bu yüzden masada basamaz; konsolu ya da Slack'i kullanın. Kamerayla el kontrolü geçer.
3. *Dokunuş kanıtı:* vekil, elle onayın arkasında son 1,5 saniyede gerçek bir basma arar. Kip ajanın `masa.json` dosyasındaki `dokunus_kaniti` alanıdır: `kapali`; `izle` (varsayılan) yalnız günlüğe yazar; `zorunlu` kanıtsız onayı göndermez. Bilinmeyen değer `zorunlu` sayılır. Reddetme ve sesle onay bu denetimin dışındadır.

### Kalkanın sınırı

Aynı Windows kullanıcısı olarak çalışan bir program o cihazda sizinle aynı yetkidedir. Masa kalkanı yanlışlıkla ya da basit yapay tıklamayla onayı engeller; kararlı bir zararlı yazılıma karşı sınır değildir. Erişilebilirlik arayüzünden (UI Automation) düğmeye basmayı kalkan görmez; onu yalnız `dokunus_kaniti: zorunlu` durdurur. Tarayıcıda açık konsol sekmesi de aynı durumdadır. Riskli kartları **başka bir cihazdan** (telefon, Slack) onaylayın.

Masadan gelen onay o cihazın bildirdiğine dayanır; yankı ve "okundu" koşulları kazayı önler. "Her zaman sor" işleri bu yüzden masadan hiç onaylanamaz.

### Posta kararı

Posta geri alınamaz ve dışarıya gider; masadan gelen onay ise Maestro'nun komut çalıştırabildiği cihazda üretilir. Bu yüzden masadan posta onayı **varsayılan olarak kapalıdır**: kart bilgi satırı olarak görünür, konsoldan ya da Slack'ten onaylanır. Açmak için `/etc/maestro/ops.env`'e `MAESTRO_MASA_POSTA=1` yazın. Açıkken şu önlemler geçerlidir; kazayı önler ve sizi hemen haberdar eder, aynı cihazdaki zararlı yazılıma karşı sınır değildir.

| Önlem | Ne yapar | Ayar |
|---|---|---|
| Sesli özet | Gönderen kutu, alıcı adresleri ve konu okunur. Sesle onay yalnız bu özet eksiksiz okunduysa geçerlidir; bilgi eksikse, alıcı altıdan çoksa ya da konu çok uzunsa yalnız elle onay kalır | yok |
| Posta sözlüğü | Posta kartını onaylayan sözler ayrı tanımlanabilir | `MAESTRO_MASA_POSTA_SOZLERI`; boşsa onay sözleri |
| Uzun bekleme | Kart bu kadar görünmeden elle onaylanamaz | `MAESTRO_MASA_POSTA_EL_SN`, 2 saniye |
| Hemen duyuru | Her onay, uygulanmadan önce Slack DM'inize yeni satır ve konsola uyarı olarak yazılır. Duyuru yolu yoksa onay reddedilir | yok |
| Saatlik sınır | Bütün masalar için bir saatte en çok bu kadar onay | `MAESTRO_MASA_POSTA_SAATLIK`, 10 |

Taslak onayı konsoldakiyle aynı tamamlama yolundan geçer: özet Graph'taki güncel taslakla yeniden karşılaştırılır, taslak değiştiyse gönderilmez, aynı taslak iki kez gönderilmez. Masadan Reddet taslağı silmez, yalnız o masada kartı kapatır.

## Sayfa: masa kipi

Aynı `index.html` ve `konsol.js` çalışır; görünen yalnız çekirdek, altyazı şeridi (duyulan ve söylenen), bekleyen kart ve durum işaretleridir (mikrofon, kamera, el). Zemin saydamdır. Konsolun öbür bölümleri, bildirim ve yükleme bu kipte kapalıdır.

- Sayfa bağlanınca `masa_merhaba` yollar; panel karşılamayı ve ardından bekleyen kartları okur. Karşılama metni: `MAESTRO_MASA_KARSILAMA`.
- "Kapat" sözü, `MAESTRO_MASA_SESSIZLIK_SN` (60) saniye etkinliksizlik ya da pencerenin gizlenmesi pencereyi kapatır. Maestro çalışırken ya da konuşurken süre işlemez. Kamera açıkken en erken 10 dakikada kapanır.

**Ara katman sayfayı değiştirirse:** merkezin önündeki bir ara katman (örneğin Cloudflare Rocket Loader) HTML'deki betikleri değiştirebilir ve sayfa çalışmaz. Merkez masa yanıtlarına `Cache-Control: no-transform` ve gövde özeti ekler; vekil özeti tutmayan HTML ve JS'yi vermez, pencere gösterilmez, tepsi bildirir.

## Durum makinesi

Saf kural `ajan/masadenet/cekirdek.go`'dadır; görünen kod tepside ve ajanın `bilgi.masa.durum` alanındadır.

```
servis durumu yok ─────────────────────────────> bekliyor (dinlemez)
   │ servis: masa açık, merkez bağlı → ayar okunur (bilet + GET /masa/ayar)
   ├── tünel yok ───────────> merkez_kapali (dinlemez; 10 dakikada bir yeniden bakılır)
   ├── dinleme kapalı ──────> konsol_kapali (dinlemez; "Pencereyi aç" çalışır)
   └── dinleme açık ────────> dinliyor ──(çift alkış ya da "Pencereyi aç")──> açılıyor
                                 ▲                                           │ vekil, gizli pencere, ön denetim
                                 │                       ön denetim hatası ──┤ bildirim; pencere gösterilmeden kapanır
                                 │                                           ▼
                                 │                                        pencere (dinleyici sürer)
                                 │                                           │ söz, sessizlik, ikinci çift alkış, tepsi,
                                 │                                           │ kilit, merkez koptu, duraklat, pencere öldü
                                 └──── kapandı ◄─────── kapanıyor ◄──────────┘ (kamera açıksa önce o kapanır)
```

- **Dinleme koşulu:** servisin masa ayarı açık, merkez tüneli destekliyor, tepsiden duraklatılmadı, oturum kilitli değil, izin açık. Öncelik: yerel duraklatma, sonra konsoldaki izin, sonra varsayılan.
- Ajan çevrimdışıyken son bilinen ayara göre davranır; bilinen ayar yoksa dinlemez.
- Aynı anda tek pencere vardır. Açılırken ve kapanırken gelen alkış yok sayılır.
- Kilitlenince pencere kapanır, mikrofon bırakılır.
- Merkez koparsa açık pencere bildirimle kapanır; dinleme sürer, sonraki alkış yeniden dener.
- WebView2 yoksa bildirilir ve bir daha denenmez. Mikrofon açılamazsa dinleyici aralıklarla yeniden dener.

### Alkışla kapatma kuralı

Pencere açıkken çift alkış şu durumlarda kapatma sayılmaz: pencere gösterileli 3 saniye olmadı; sayfa şu an ses çalıyor; sayfanın sesi susalı 2,8 saniye olmadı. Böylece Maestro'nun hoparlörden çıkan sesi kapatma sayılmaz. Alkışla kapanışta sayfa vedayı söyler; 10 saniyede bitmezse ajan pencereyi kendisi kapatır.

### Pencere güvenliği

- Mikrofon ve otomatik oynatma yalnız vekil kökenine verilir. Kamera masa penceresinde hiçbir kökene verilmez; yalnız ayrı el penceresinde, yalnız kamera açıkken vardır.
- Pencere yalnız vekil kökenine gidebilir. Yeni pencere istekleri engellenir, başka yerel adrese giden istekler tarayıcıdan çıkmadan kesilir, vekil her yanıta sıkı bir içerik politikası ekler. Neden: vekilin çerezi `127.0.0.1`'in her portuna gider; sayfa başka bir yerel porta gidebilseydi çerez oraya sızardı.
- Pencere tıklama geçirgendir. Yalnız kart ve düğme bölgeleri, imleç üstlerindeyken tıklanır.
- WebView2 süreçleri bir iş nesnesindedir: parça zorla öldürülse bile geride tarayıcı süreci kalmaz.
- Tanı günlüğü `%LOCALAPPDATA%\Maestro\masa\gunluk.txt`'dedir. Bilet, çerez, önek ve sorgu dizesi yazılmaz.

## Yerel sözler

Masada tanınan söz önce bu listeyle karşılaştırılır. Eşleşen söz Maestro'ya gönderilmez.

| Komut | Örnek sözler | Ayar | Sonuç |
|---|---|---|---|
| bırak | bilgisayarı bırak, kontrolü bana ver | `MAESTRO_MASA_BIRAK_SOZLERI` | Veda ve kapanış |
| kamera aç | kamerayı aç, el kontrolünü aç | `MAESTRO_MASA_KAMERA_AC_SOZLERI` | El penceresi açılır |
| kamera kapat | kamerayı kapat, el kontrolünü kapat | `MAESTRO_MASA_KAMERA_KAPAT_SOZLERI` | El penceresi kapanır, masa açık kalır |
| el dur | dur, eli durdur, bekle | `MAESTRO_MASA_EL_DUR_SOZLERI` | Yalnız kamera açıkken: el kontrolü beklemeye geçer |
| kapat | kapat, masayı kapat | `MAESTRO_MASA_KAPAT_SOZLERI` | Kapanış |

- Tam listeler `sunucu/pi/panel/masa.py`'dedir. Ayar listenin yerine geçer: `"a|b|c"`, en çok 12 söz.
- Eşleme: büyük/küçük harf, Türkçe harf ve noktalama farkı atılır; baştaki ve sondaki hitap ("Maestro"), "lütfen" ve "tamam" gibi sözler çıkarılır; "açar mısın" yalın emre iner. Kalan söz listedekine **tam** eşit olmalıdır. "Bilgisayarı bırakma" ya da "kamerayı açtın mı" eşleşmez.
- Maestro'nun sesiyle örtüşen yerel söz yok sayılır; yalnız "dur" her zaman geçerlidir. Maestro kendi sesiyle yerel ya da onay sözlerini söylemez.
- Kapanış cümlesi `MAESTRO_MASA_VEDA` ile değişir. Sayfa önce mikrofonu ve kamerayı bırakır, sonra vedayı çalar.

## El kontrolü

Kamera ile el kontrolü ayrı bir pencerede çalışır. İzni (`el`) yeni ajanda kapalıdır; açıkken yalnız masa penceresinde sözle başlar ("kamerayı aç"), alkışla başlamaz ve masa penceresi kapanınca kapanır. Kamera açıkken ekranda ve tepside işaret vardır.

- **Görüntü sayfadan çıkmaz.** Kamera karesi ve el noktaları el sayfasında kalır: panele, merkeze, modele gitmez, diske yazılmaz. Ajana yalnız imleç hedefi ve eylemler gelir. Maestro'nun aldığı ekran görüntüsünde el çizimi gizlenir.
- **Varlıklar:** el izleme kitaplığı ve modeli (MediaPipe, yaklaşık 23 MB) ilk açılışta npm ve Google'dan indirilir, SHA-256 ile doğrulanır, `%LOCALAPPDATA%\Maestro\el-varliklar` altında durur. Her sunumda yeniden doğrulanır.
- **Açılış beklemededir.** Fareyi ancak açık avuç etkinleştirir; yumruk duraklatır. Gerçek fareye dokunursanız el kontrolü duraklar.
- **Görünüm:** el iskeleti ekranın üstünde saydam çizilir (`el_gorunum: bindirme`). Pencere tıklamaları alta geçirir. Tam ekran Direct3D uygulaması öndeyken çizim durur.
- **İmleç:** varsayılan mutlaktır: imleç elin olduğu yere gider ve başparmak ile işaret parmağının arasında görünür. Göreli kip fareye benzer. Ayarlar ⚙ menüsündedir ve `%LOCALAPPDATA%\Maestro\el\ayar.json`'a yazılır.
- **Onay yüzeyi:** ön planda ya da imlecin altında Maestro'nun onay yüzeyi varsa hiçbir el kısayolu çalışmaz. Elle Onayla'ya basmanız serbesttir.

| Hareket | Sonuç | Varsayılan |
|---|---|---|
| Çimdik, tutup sürükleme, iki parmakla kaydırma | Tık, sürükleme, kaydırma | açık |
| Başparmak ve yüzük çimdiği, yarım saniye | Halka menü: ses, medya, uygulama, pencere, mikrofon, kamera, ayar, cihazlar | açık |
| Başparmak aşağı ya da yukarı, 0,8 sn | Masa mikrofonunu kapatır ya da açar | açık |
| İki elle yakınlaştırma, pencere büyütme, tutup taşıma | Ön plandaki pencere | kapalı |
| Savurma, el sallama | Uygulama değiştirme, masaüstü | kapalı |
| Yumrukla tutup fırlatma | Panodakini ya da seçili dosyayı atanmış cihaza gönderir | kapalı |

Riskli her hareket iki adım ister (duruş ve bekleme, sonra yön ya da bırakma), çünkü tek duruşla tetiklenen komut istemeden de çalışır. El kısayolu olarak yalnız kapalı listedeki adlar kabul edilir (`ajan/el/kisayol.go`).

**Cihaza gönderme:** gönderim merkezin yetkisiyle ve S3 üzerinden olur; ajanlar birbirine bağlanmaz. Alıcıda hiçbir şey çalıştırılmaz: dosya İndirilenler'e kaydedilir, metin `.txt` olur, pano değişmez, bağlantı (yalnız http/https) varsayılan tarayıcıda açılır. Alıcı Windows'ta tepsi bildirimi gösteremiyorsa hiçbir şey gönderilmez. Hedef olarak yalnız Windows ajanları ve televizyonlar (yalnız bağlantı) görünür.

## Linux: yerel masa bileti

Linux'ta pencere ve tepsi vekili yoktur. Tarayıcısız bir ses istemcisi (örneğin SENSEI) bileti ajan servisinden bir Unix soketiyle alır ve tünele doğrudan bağlanır. İstek ve yanıt sözleşmesi: [`masayerel/BENIOKU.md`](masayerel/BENIOKU.md).

```
istemci ──/run/maestro-ajan/masa.sock──> ajan servisi ──ajan belirteci──> merkez
istemci ──https/wss + X-Maestro-Bilet──> merkez /pwa/ajan/masa/* ──> panel
```

- Varsayılan kapalıdır. `servis-kur --masa-yerel <kullanıcı>` açar, `--masa-yerel-kapat` kapatır; ayar ayrı bir systemd ekinde durur. `root` kabul edilmez.
- Soketi yalnız o kullanıcı kullanabilir; kimliği çekirdekten okunur, istemcinin beyanına bakılmaz.
- Bağlantı kapanınca bilet iptal edilir. Dakikada en çok 6 bilet, en çok 4 eşzamanlı bağlantı.
- O kullanıcıyla çalışan başka bir süreç de bilet alabilir. Soketi yalnız ses istemcisine ayrılmış bir kullanıcıya açın, ajan görevlerini başka kullanıcıyla çalıştırın.

## Ajan izinleri

İzin merkezde tutulur ve konsoldan ajan başına verilir. İzin kapalıyken cihaz Maestro'ya söz ya da iş yollayamaz; Maestro cihazı yönetmeyi sürdürür (konsolda "yalnız yönetilir").

| İzin | Anlamı | Kim uygular |
|---|---|---|
| `masa` | Bu cihazdan Maestro'ya konuşma | Merkez (bilet vermez, açık bağlantıyı keser) ve panel |
| `dinleme` | Çift alkışla uyanma, sürekli mikrofon | Ajan; panel de etkin uçta uygular |
| `el` | Kamerayla el kontrolü | Ajan; merkez bu ajandan fırlatmayı da reddeder |

`dinleme` ve `el` cihazda uygulanır, çünkü mikrofon ve kamera cihazdadır. Merkezin kesin olarak kapatabildiği tek şey Maestro'ya ulaşan yoldur. Göstererek öğretmenin izni (`ogretme`) ayrıdır: [`PROTOKOL.md`](../protokol/PROTOKOL.md), "Ajan izinleri".

İzin cihazı kapsar, sizi değil: o bilgisayarda açık bir konsol sekmesi, Slack DM'iniz ve rutinler bu izinden etkilenmez.

### Tepsi menüsü

Merkezin izni üst sınırdır; tepsi yalnız daraltır.

| Seçenek | İzin kapalıyken |
|---|---|
| Dinlemeyi duraklat / sürdür | Devre dışı, "merkezden kapatıldı" notuyla. Yerel tercih saklanır |
| Pencereyi aç | `masa` kapalıysa devre dışı; yalnız `dinleme` kapalıysa çalışır |
| Pencereyi kapat, Kamerayı kapat, Ayrıntı | Her zaman çalışır |
| Durdur | Yalnız geçerli bir durdurma kodu varken görünür ve çalıştırılacak komutu gösterir |

Tepside "Çıkış" yoktur. Simge dinleme, pencere, kamera ve sessiz mikrofon için ayrı işaret taşır.

## Mikrofon seçimi ve sessiz mikrofon

Windows'un varsayılan mikrofonu donanımda kesik olabilir (kapağı kapalı dizüstü): aygıt açık görünür ama alkış duyulmaz. Konsoldaki ajan kartından "Alkış mikrofonu" seçebilirsiniz; seçim masa penceresinin mikrofonuna da uygulanır. Seçili aygıt yoksa varsayılana dönülür.

Dinleyici her saniye bakar:

| Saniye | Koşul | Sonuç |
|---|---|---|
| ölü | gürültü tabanı ≤ −100 dBFS ve tepe ≤ −50 dBFS | art arda 60 saniyede "mikrofon ses vermiyor" uyarısı |
| canlı | taban > −90 dBFS | art arda 3 saniyede uyarı kalkar |
| güçlü ses | tepe > −40 dBFS | uyarı hemen kalkar |

Sessiz bir odadaki sağlam mikrofonun kendi gürültüsü −100 dBFS'in belirgin üstündedir; kesik mikrofon −110 dBFS'in altındadır. Uyarı tepside, konsoldaki ajan kartında ve bir kez bildirim olarak görünür.

## Etkin uç

Aynı anda yalnız bir cihaz dinler. Panel tek bir **etkin uç** tutar: dinlenen ve Maestro'nun sesinin çaldığı cihaz. Öbür cihazlarda konuşma tanıma bağlantısı açılmaz, ses buluta gitmez; yalnız yerel uyandırmaları çalışır. Kurallar `sunucu/pi/panel/ses_ucu.py`'dedir; `MAESTRO_ETKIN_UC=kapali` hepsini kapatır.

Uçlar: konsol sekmesi, Windows masa penceresi, SENSEI, televizyon. **Geçiş ya tam olur ya da hiç olmaz:** hedef dinleyemiyorsa eski uç dinlemeyi ve sesi korur, Maestro nedenini söyler.

### Geçiş tablosu

Geçiş sözle ("televizyona geç") ya da `maestro-ses-ucu <hedef>` ile istenir.

| Hedef | Hazırlık | Olmazsa |
|---|---|---|
| `televizyon` | Uyandırma, uygulamayı öne alma, gerekirse mikrofon izni penceresi | Dinleme yerinde kalır; kalıcı engelde yalnız ses geçer ve bu söylenir |
| `konsol` | Dinleyebilen sekme; yoksa açık bir sekmede konuşma açılır | "Açık bir konsol yok" |
| `pc` | Açık pencere; kapalıysa ajan pencereyi açar | "Ana PC çevrimdışı" ya da pencerenin açılamama nedeni |
| `sensei` | SENSEI bağlı ve dinleyebilir olmalı | Söylenir |
| `cihaz` ("buraya dön") | Sözün geldiği cihaz; yoksa önceki uç | Dinleme yerinde kalır |

| Olay | Kural |
|---|---|
| Mikrofon düğmesi, çekirdeğe dokunma, çift alkış, pencerenin açılması, kumandanın mikrofon tuşu | Güçlü üstlenme: dinlemeyi her zaman alır (izin varsa) |
| Sayfanın kendiliğinden açılması, yeniden bağlanma | Zayıf üstlenme: yalnız uç boşsa ya da zaten kendisiyse |
| Mikrofonu kapatmanız | Uç boşalır, kimse dinlemez |
| Bağlantı 5 saniyede dönmez, pencere kapanır, izin geri alınır | Önceki uca, yoksa konsola, yoksa masa penceresine geçer |
| Televizyon kopar ya da uyur | Dinleme ve ses önceki uca döner |

Dinleme televizyondaysa ses de televizyondadır; tersi zorunlu değildir. Etkin uçtan gelmeyen söz reddedilir ("Dinleme şu an … üzerinde"); yazı ve Slack etkilenmez.

### Sohbet etiketleri

Her sözün altında geldiği yol ("Salon TV · kumanda", "konsol · yazıyla", "SENSEI"), her yanıtın altında sesin çaldığı yer yazar. Geçişler ince bir sistem satırıdır.

### SENSEI

- Hitapsız söz yalnız takip penceresinde gider: uyandırmadan ve her yanıttan sonra 40 saniye (`maestro-sensei-ayar pencere 20|40|60`). Dışında söz "Sensei" ya da "Maestro" ile başlamalıdır. Pencere olmasaydı odadaki her konuşma bir tur başlatırdı.
- SENSEI dinleyen uç değilken "Sensei" sözcüğü cihazda aranır, ses buluta gitmez.
- SENSEI'nin kendi sesi `MAESTRO_KARAKTER_SESLERI=sensei=<ses kimliği>` ile verilir ve yalnız SENSEI'de çalar.
- "Mikrofonu kapat" SENSEI mikrofonunu tümüyle kapatır; dokunmak yeniden açar. SENSEI konuşurken dokunmak sesi keser.

SENSEI'den ve televizyondan onay verilmez. Son sözünüz o cihazın mikrofonundan geldiyse `MAESTRO_TV_BASINDA_SN` (120) saniye boyunca "başında" sayılırsınız; SENSEI için `MAESTRO_SENSEI_BASINDA_SN`.

**Yankı giderici olmayan uç:** bazı televizyonlarda yankı giderici yoktur. Panel bu cihazların kendi çaldığı sesi de mikrofon süzgecine katar.

## Bilinen sınırlar

- El hareketlerinin eşikleri yapay el dizileriyle sınanmıştır; ışığa, kameraya ve ele göre ⚙ menüsünden ayar isteyebilir. Birden çok monitör, %100 dışı ölçek ve tam ekran oyun kendi cihazınızda denenmelidir.
- El penceresi ayrı bir tarayıcı sürecidir: kamera açıkken yaklaşık 200-300 MiB bellek ve bir çekirdeğin üçte biri kadar işlemci kullanır.
- Kamera açıkken başlayan bir Maestro fare görevi sizin fareyi kullandığınızı izleyemez; görev sürerken kamera açılamaz.
- Kart, sesi gönderilince "okundu" sayılır; hoparlörün kapalı olduğunu sunucu bilemez.
- Masa penceresi görünürken telefona bildirim gitmez; Slack mesajı gider.
- Eski bir sekme etkin uç kurallarını bilmeyebilir: sözü reddedilir ama sesi konuşma tanımaya gidebilir. Sekmeyi yenileyin.

## Sınama

- Ajan: `go test -p 1 ./ajan/masadenet/ ./ajan/masavekil/ ./ajan/masa/ ./ajan/elkontrol/ ./ajan/masayerel/ ./ajan/tepsi/`. `MAESTRO_MASA_SINAMA=1` gerçek pencere açar (Windows, ekran başında).
- Sayfa ve panel: `node --test ajan/el/web/*.test.mjs sunucu/posta/masa_sayfa.test.mjs`; `cd sunucu/posta && python -m unittest discover -p "test_*.py"`.
- Uçtan uca: `go test -p 1 -run Masa ./sinama/`.
- Elle: `maestro-ajan-istemci masa-dene <pencere|olcum|alkis|el|tunel|zincir>`.
