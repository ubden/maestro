# Maestro TV

Maestro panelinin televizyon ekranı: Fire TV ve Android TV için yan yüklenen bir uygulama (`com.ubden.maestro.tv`). Merkeze
ajan olarak bağlanır, panelin TV sayfasını tam ekran gösterir, yanıtları seslendirir, kumandanın mikrofon tuşuyla dinler.
Denenen aygıt: Fire OS 8 (Android 11, 32 bit). `minSdk` ve `targetSdk` 30'dur.

## Ne yapar, ne yapmaz

| Yapar | Yapmaz (bilerek) |
|---|---|
| Merkeze ajan olarak bağlanır; ekran kapalıyken de bağlı kalır | Görev çalıştırmaz: her görev "desteklenmiyor" yanıtı alır |
| Panelin TV sayfasını, gösterimleri ve izinli Grafana panolarını gösterir | İnternetten sayfa, video ya da serbest HTML açmaz |
| Kumandanın mikrofon tuşu **basılıyken** dinler | Tuşa basılmadan dinlemez |
| Onay kartlarını gösterir | Televizyondan onay verdirmez: ne kumandayla ne sesle |
| İstenince kameradan anlık ya da canlı görüntü verir, nöbet tutar | Sürekli kayıt yapmaz |
| Çalarken öbür uygulamanın sesini kısar | Kendini güncellemez; açılışta başlamaz; başka uygulamanın üstüne çizmez |

## Mimari

```
WebView ──http/ws──> yerel vekil ──https/wss + masa bileti──> merkez ──> panel (/masa/tv)
                     127.0.0.1:<rastgele>/<gizli önek>/
Ajan istemcisi ──wss + ajan belirteci──> merkez              (kimlik, izinler, bilgi, masa bileti)
Yerli ses, dinleme, kamera ──wss + masa bileti──> merkez ──> panel (/masa/ws?tv=1…)
```

Sayfa APK'da değildir, panelden gelir. Ajan belirteci yalnız ajan istemcisinde kalır; vekile ve sayfaya yalnız kısa ömürlü masa
bileti iner. Kaynaklar `app/src/main/java/com/ubden/maestro/tv/` altındadır:

| Parça | Yer |
|---|---|
| Süreç ömrü, parçaların bağlanması | `MaestroUygulamasi.kt` |
| Tam ekran sayfa, eşleştirme niyeti ve onayı | `AnaEtkinlik.kt` |
| Kod ekranı · Tanı ekranı | `EslestirmeEtkinligi.kt` · `TaniEtkinligi.kt`, `assets/tani/` |
| Arka planda bağlı kalan ön plan servisi | `AjanServisi.kt` |
| Protokol, kayıt, kimlik, onay kuralı, HTTP istemcisi | `ajan/` |
| Yerel vekil, yol ve başlık kuralları, içerik politikası | `vekil/` |
| WebView ayarları, izinli adresler, sayfa köprüleri | `web/` |
| Grafana görünümü · kumanda tuşları · ses | `pano/` · `kumanda/` · `ses/` |
| Bas-konuş · kamera ve nöbet · aygıt yoklaması | `dinleme/` · `kamera/` · `yoklama/` |

Panel tarafı `sunucu/pi/panel/` altındadır (`tv_kipi.py`, `tv_pano.py`, `tv_kamera.py`, `tv_nobet.py`, `static/tv*.js`).
Protokolün tamamı [`protokol/PROTOKOL.md`](../protokol/PROTOKOL.md) dosyasındadır.

## Kurulum ve eşleştirme

Televizyonda ADB hata ayıklaması açık olmalı ve televizyon `maestro-ajan tv ekle <ip> --ad "Oturma odası"` ile eklenmiş olmalıdır.

1. APK'yı kurun. Güncelleme de aynı komuttur; imza aynı kaldıkça kimlik ve izinler korunur:

   ```
   maestro-ajan tv kur "Oturma odası" <apk> --imza <sertifikanın SHA-256 özeti>
   ```

   `--imza` verilirse APK'nın sertifikası bu özetle karşılaştırılır; tutmazsa kurulmaz. Her zaman verin.
2. Kod alın (8 harf, 15 dakika, tek kullanımlık): `maestro-ajan kod --ad "Oturma odası ekranı"`. Ajanın adı televizyonun aygıt
   adından farklı olsun.
3. Kodu televizyona şu üç yoldan biriyle verin:
   - **Kumandayla:** uygulamayı açın. Eşleşmemiş televizyonda kod ekranı gelir; merkez adresini ve kodu yazın.
   - **Merkezden:** `maestro-ajan tv baglanti "Oturma odası" "https://maestro.example.com/pwa/ajan/tv/eslestir?kod=XXXXXXXX" --uygulama com.ubden.maestro.tv`
   - **adb ile:** `adb shell am start -n com.ubden.maestro.tv/.AnaEtkinlik --es kod XXXX-XXXX --es merkez https://maestro.example.com/pwa/ajan`
     (isteğe bağlı `--es ad "Ad"`; derlemede varsayılan merkez varsa `--es merkez` gerekmez)
4. İzinleri açın. Yeni ajanın bütün izinleri kapalıdır:

   | İzin | Ne açar |
   |---|---|
   | `masa` | TV sayfası ve ses; kapalıyken ekranda uyarı durur |
   | `dinleme` | Kumandanın mikrofon tuşu |
   | `el` | Kamera: anlık görüntü, canlı görüntü, nöbet |

   ```
   maestro-ajan izin "Oturma odası ekranı" masa acik
   ```

**Kumandayla onay.** Eşleştirme niyetini televizyondaki başka bir uygulama da yollayabilir. Bu yüzden ikinci ve üçüncü yolda
televizyon "Bu televizyon şu merkeze bağlansın mı?" diye sorar, merkezin makine adını büyük yazar; odak "Vazgeç"tedir. Onay
yalnız şu iki durumda sorulmaz, ikisinde de televizyonun geçerli kimliği yoktur:

- istek, derlemenin varsayılan merkezine aittir;
- istek, televizyonun daha önce eşleştiği merkeze aittir (kimlik iptal edilmiş ya da okunamıyordur).

Zaten eşleşmiş televizyonda her zaman sorulur. Geri tuşu "Vazgeç" sayılır. Pencere açıkken yeni istek gelirse eskisinin yerine geçer.

## Kumanda

| Tuş | İş |
|---|---|
| Mikrofon (basılı tutun) | Konuşma; bırakınca söz biter. Maestro konuşuyorsa susar, dinleme ve ses televizyona geçer |
| Oynat/Duraklat | Maestro'nun sesini keser |
| Seç | Mikrofon izni yoksa izin penceresini açar |
| Menü | Tanı ekranı |
| Geri | Uygulamadan çıkar; ajan arka planda bağlı kalır |

Ekranda gösterim ya da pano varken sayfa şu tuşları kendine alır:

| Tuş | Pencereler yan yana | Tam ekran |
|---|---|---|
| Yön | Komşu pencereye geçer; kenarda sahne değişir | Yakınken kaydırır, sayfa çevirir ya da 10 sn sarar |
| Seç | Seçili pencereyi tam ekran yapar | Yan yana görünüme döner |
| Geri | Üç saniye içinde ikinci basış pencereyi kapatır | Önce yakınlaştırmayı sıfırlar, sonra yan yana görünüme döner |
| İleri/geri sar | – | Yakınlaştırır, uzaklaştırır ya da 10 sn sarar |

## Bas-konuş

Televizyonun mikrofonu kumandanın mikrofon tuşudur. Fire OS 8'de "yerleşik mikrofon" kumandanın ses kanalıdır; USB kameranın
mikrofonu ses girişi olarak görünmez. Kayıt `MIC` kaynağı, 48 kHz, mono, PCM16 ile açılır ve 16 kHz'e indirilir.

- Kayıt yalnız Maestro TV öndeyken, ekran açıkken, merkezde `dinleme` izni ve uygulamada mikrofon izni varken açıktır.
- Tuş uygulamaya tuş olayı olarak gelmez; basış, sesin gelmesinden anlaşılır. 350 ms veri gelmemesi ya da 400 ms dijital
  sıfır bırakma sayılır. 300 ms'den kısa basış yok sayılır.
- Konuşma tanıma bağlantısı yalnız tuş basılıyken açılır. Ses saklanmaz; yalnız konuşma tanımaya gider.
- Başka bir katman Maestro TV'yi kısa süre örterse televizyon 12 sn boyunca etkin uç kalır.
- Fire OS yan yüklenen uygulamanın mikrofon iznini geri alabilir. Pencere çıkmıyorsa:
  `adb shell pm grant com.ubden.maestro.tv android.permission.RECORD_AUDIO`

## Grafana panoları

Panel, Grafana'yı `/masa/tv/grafana/` altında salt okunur vekiller; televizyon Grafana'ya doğrudan bağlanmaz.

- Grafana'da yalnız görüntüleme yetkili bir hizmet hesabı açın. `grafana` kümesini açın ve belirteci `TV_GRAFANA_TOKEN` adıyla
  verin ([bütünleşme kümeleri](../belgeler/ayarlar.md#bütünleşme-kümeleri), [gizli değerler](../belgeler/ayarlar.md#gizli-değerler)).
- Adresi `MAESTRO_TV_GRAFANA_ADRES` ile, gösterilebilecek panoları `MAESTRO_TV_GRAFANA_PANOLAR` (JSON listesi) ile verin. Listede olmayan pano açılmaz.
- Pano ayrı ve köprüsüz bir WebView'da açılır. Grafana'nın eklenti yükleyicisi `'unsafe-eval'` ister; gevşek politika yalnız
  bu yolda geçerlidir ve köprülü sayfa bu yolu yükleyemez.
- Sol ve sağ öbür panoya geçer, Geri kapatır. Komut: `maestro-tv-pano ac <pano> | dondur | kapat | liste`.

## Kamera ve nöbet

Harici (USB) kamera varsa o seçilir. Kamera yalnız panelin isteğiyle ve merkezde `el` izni açıkken açılır. Kareler panele
`POST /masa/tv/kamera/<belirteç>` ile gider; belirteç o işe özeldir.

- **Anlık görüntü:** tek kare gönderilir ve kamera kapanır. Komut: `maestro-tv-kamera goruntu`.
- **Canlı görüntü:** saniyede en çok 5 kare. İzleyen kalmazsa ya da süre dolarsa kapanır; kayıt yoktur.
- **Nöbet:** hareket televizyonda algılanır (160x90 parlaklık ızgarası, 8x6 bölge, ışık değişimi telafisi). Olayda panele en çok üç
  kare gider, sonra soğuma başlar. Sürekli kayıt yoktur. Komut: `maestro-tv-nobet ac | kapat | durum | olaylar`.
  Geri, nöbet görünümünü küçültür; nöbet kumandadan kapatılamaz.

Kamera açıkken televizyonda gösterge durur. Nöbet varsayılan olarak yalnız Maestro TV öndeyken ve ekran açıkken sürer; koşul
bozulunca duraklar ve panel bunu bildirir.

> **Uyarı: `MAESTRO_NOBET_ARKA=1` göstergesiz izleme demektir.** Bu ayarla nöbet, başka uygulama açıkken ve ekran kapalıyken de
> sürer. O sırada ekranda "kamera açık" göstergesi YOKTUR; tek iz Android'in kalıcı bildirimidir. Odadaki kişiler kameranın
> çalıştığını göremez. Ayar varsayılan olarak kapalıdır. Açmadan önce odayı kullanan herkese söyleyin ve bulunduğunuz yerin
> görüntü kaydı kurallarına uyun.

## Arka plan ve ses

Uygulama bir kez açılınca ön plan servisi ajanı yaşatır: Ana ekrana dönülse ya da ekran kapansa da bağlantı sürer. Servis kısmi
uyanıklık kilidi ve Wi-Fi kilidi tutar. Sayfa görünürken ses sayfada, görünmüyorken yerli çalıcıda çalar; ekran kapalıyken
çalınmaz. Televizyon ses ucu değilse panel ses yollamaz ("televizyona geç" ile olur). Beklemede ağ kesiliyorsa:
`adb shell dumpsys deviceidle whitelist +com.ubden.maestro.tv`

## Tanı

Menü tuşuyla açılır: sürüm ve imza özeti, WebView ve WebGL, Web Audio, merkez bağlantısı, kare hızı, ses girişleri, kameralar ve
USB aygıtları. "Mikrofonu dene" kumandanın tuşunu, "Kamerayı dene" tek karenin parlaklığını ölçer. Ses ve görüntü saklanmaz,
gönderilmez; merkeze yalnız ölçümler gider. Uzaktan okuma: `maestro-ajan bilgi "Oturma odası ekranı" --json`.

Aygıt yoklamasını uzaktan yenilemek için `…/tv/yokla` adresini `tv baglanti` ile yollayın ya da niyete `--ez yokla true` ekleyin.

## Güvenlik ve gizlilik

- **Kimlik:** ajan belirteci Android Keystore anahtarıyla şifrelenir; yedeğe girmez, günlüğe ve sayfaya yazılmaz.
- **Merkez:** yalnız HTTPS ve sistem sertifikaları. Yönlendirme izlenmez; kod ve belirteç onaylanmamış bir makineye taşınmaz.
  Merkezin adresi değişirse yeni adresle yeniden eşleştirin.
- **İzinler:** merkezdeki izin üst sınırdır. Merkez izinleri bildirene dek dinleme ve kamera kapalıdır.
- **Vekil:** yalnız 127.0.0.1'de, rastgele kapıda, her açılışta değişen 192 bitlik önekle çalışır. Host, Origin, yol ve sorgu
  denetlenir; çerez, `Authorization`, `Set-Cookie` ve `Location` geçmez.
- **WebView:** yalnız vekilin kökenini yükler. Mikrofon, kamera ve konum isteklerini reddeder. Uzaktan hata ayıklama yayın derlemesinde kapalıdır.
- **Ses ve görüntü:** kumanda sesi konuşma tanıma hizmetine (ElevenLabs), kareler panele gider. Panel nöbet karelerini süreli saklar ve ayarlıysa
  Slack'e yollar.

## Panel ayarları

Ayarları konsoldaki Ayarlar sayfasından ya da `/etc/maestro/ops.env`'den verirsiniz ([ayarlar](../belgeler/ayarlar.md)). Boş bırakılan
ayar varsayılanını alır.

| Değişken | Varsayılan | İş |
|---|---|---|
| `MAESTRO_TV_SES` | aşağıda | `kapali`: ses yok · `gecis`: yalnız ses ucu televizyonken · `hep`: her yanıt televizyonda da |
| `MAESTRO_TV_EKRAN` | açık | Gösterimler televizyona da gider |
| `MAESTRO_ETKIN_UC` | açık | `kapali`: televizyon hiç dinlemez |
| `MAESTRO_TV_ARKA_DINLE` | kapalı | Uygulama arka plandayken de dinleyebilir |
| `MAESTRO_TV_GRAFANA` · `_ADRES` · `_PANOLAR` | açık · boş · boş | Pano özelliği, Grafana adresi, izinli panolar. Adres ya da liste boşsa pano kapalıdır |
| `MAESTRO_TV_GRAFANA_YENILE` · `_DONDUR_SN` · `_OLCEK` | `1m` · 60 · 50 | Yenileme aralığı, sırayla gösterme süresi, ölçek (%) |
| `MAESTRO_TV_KAMERA` · `_KALITE` | açık · 80 | Kamera özelliği, JPEG kalitesi |
| `MAESTRO_TV_CANLI_FPS` · `_KALITE` · `_DK` · `_IZLEYICI_SN` | 3 · 70 · 10 · 20 | Canlı görüntünün hızı, kalitesi, en uzun süresi, izleyicisiz süre |
| `MAESTRO_NOBET_ARKA` | **kapalı** | Yukarıdaki uyarıyı okuyun |
| `MAESTRO_NOBET_DUYARLILIK` · `_SOGUMA_SN` · `_FPS` | `orta` · 30 · 3 | `dusuk`, `orta`, `yuksek`; olaylar arası süre; algılama hızı |
| `MAESTRO_NOBET_SAKLA_GUN` · `_BILDIRIM_DK` | 7 · 5 | Karelerin saklanması, bildirimler arası süre |
| `MAESTRO_NOBET_SLACK` · `_SLACK_GORUNTU` · `_PUSH` · `_ONIZLEME` | açık | Slack iletisi, iletide kare, telefon bildirimi, ekranda önizleme |

`MAESTRO_TV_SES` değerini açıkça yazın: televizyondan ses istiyorsanız `gecis`, istemiyorsanız `kapali`.

## Derleme

JDK 17 ve Android SDK (platform 35) gerekir. CI iş akışı `.github/workflows/tv.yml` dosyasındadır.

```
cd tv
./gradlew testReleaseUnitTest                  # birim sınamaları; imza ayarı istemez
./gradlew assembleRelease -Pimza=deneme        # denemek için
```

Yayın APK'sının imzası açıkça seçilir. Seçilmezse `assembleRelease` hata verir; deneme anahtarına sessizce düşmez.

| Verilen | Çıktı (`app/build/outputs/apk/release/`) |
|---|---|
| `MAESTRO_TV_KEYSTORE` ortam değişkeni | `app-release.apk`, kendi anahtarınızla |
| `-Pimza=deneme` | `app-release.apk`, Android'in hata ayıklama anahtarıyla; uygulamada "deneme imzası" yazar |
| `-Pimza=yok` | `app-release-unsigned.apk`; ayrı bir adımda `apksigner` ile imzalanır |
| hiçbiri, bilinmeyen değer ya da anahtarla birlikte `-Pimza` | hata |

- Kendi anahtarınız için ayrıca `MAESTRO_TV_KEYSTORE_PAROLA`, `MAESTRO_TV_TAKMA_AD` ve `MAESTRO_TV_ANAHTAR_PAROLA` gerekir.
- **Anahtarı yedekleyin ve değiştirmeyin.** Başka anahtarla imzalı APK kurulu uygulamanın üstüne kurulmaz; kaldırmak kimliği
  siler ve yeniden eşleştirme gerekir. Deneme APK'sından gerçek anahtara geçiş de böyledir.
- `--imza` için özet: `apksigner verify --print-certs <apk>`.
- Kod ekranında merkez adresi hazır gelsin isterseniz: `-Pmerkez=https://maestro.example.com/pwa/ajan` ya da `MAESTRO_TV_MERKEZ`.
  Bu adres için eşleşmemiş televizyonda onay sorulmaz. Varsayılan boştur.
- Sürüm `app/build.gradle.kts` içindeki `surumAdi` ve `surumKodu` değerleridir; kod her yayında artar.
- Banner ve simgeler `araclar/marka_uret.py` ile üretilir.

## Bilinen sınırlar

- Amazon'un WebView sürümü aygıta göre değişir. WebGL yoksa sayfa çekirdeği 2B çizer; zorlamak için adrese `?cekirdek=2b` ekleyin.
- Ses odağı Android 11'de zorlayıcı değildir: öbür uygulamanın kısılması gönüllüdür, HDMI girişinin sesi kısılmaz.
- Android 11 uygulamaya MAC adresini vermez; televizyonu uyandırmak ADB yolundadır (`maestro-ajan tv uyandir`).
- Bazı televizyonlar beklemede ağı kapatır ya da USB kameranın gücünü keser. Ekran açılınca bağlantı kendiliğinden kurulur.

Üçüncü taraf bileşenlerin lisansları: [LISANSLAR.md](LISANSLAR.md).
