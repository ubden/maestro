# Araştırma: Fire TV için Maestro uygulaması

> Bu belge televizyon uygulamasından önce yazılan araştırmadır; seçeneklerin gerekçesini ve Fire OS olgularını taşır. Uygulamanın bugünkü hâli [tv/BENIOKU.md](../../tv/BENIOKU.md) ve [protokol](../../protokol/PROTOKOL.md) belgelerindedir. İkisi çelişirse onlar geçerlidir.

Kaynaklar Aralık 2026'da okundu. Kapsam: yalnız web araştırması ve depodaki belgeler; bu araştırmada kod yazılmadı, cihaza dokunulmadı. Her olgunun yanında kaynak var; kaynağı bulunamayan ya da kaynaktan doğrulanamayan şey açıkça "doğrulanamadı" ya da "tahmin" diye işaretli. Süre ve boyut sayıları, kaynak gösterilmedikçe tahmindir.

Hedef cihaz: Fire OS 8.1.8.6 çalıştıran bir Fire TV (Android 11, SDK 30), 32 bit armeabi-v7a, xhdpi, 1920x1080. Amazon'un EMEA akıllı TV özellik sayfasında bu model satırı okunamadı (sayfa kırpıldı); ABI bilgisi bu yüzden yalnız cihazın kendi bildirimine dayanır. Aynı sayfada başka bir TV (Hisense U7 2026) için ABI "32-bit" yazıyor, yani 32 bit Fire TV'ler var ([Amazon, Smart TV EMEA](https://developer.amazon.com/docs/device-specs/device-specifications-fire-tv-edition-smart-tv-emea.html), arama özeti).

---

## 1. Öneri (bir sayfa)

**Mimari: (a) ince Kotlin kabuk + WebView içinde panelin yeni "TV kipi" sayfası + kabukta küçük bir yerel vekil.** Windows masa penceresinin birebir Android karşılığı. Tam yerli arayüz (b) ve Go ajanını gomobile ile taşımak (c) ilk sürüm için seçilmedi; gerekçe 1. soruda.

**Kabuğun yaptığı iş (yerli Kotlin, tahmini 1000 satırın altı):**
1. `LEANBACK_LAUNCHER` + banner ile başlatıcıda görünür ([Android TV başlangıç](https://developer.android.com/training/tv/get-started/create)).
2. Ajan olarak merkeze kaydolur (eşleştirme kodu, mevcut protokol), OkHttp WebSocket ile bağlı kalır, masa biletini ister ve yeniler.
3. **Loopback vekil** (127.0.0.1, rastgele port + önek, bilet başlığını ekler, Host/Origin/çerez denetimi): WebView JavaScript'ten WebSocket'e başlık ekleyemez ve merkez bileti yalnız `X-Maestro-Bilet` başlığıyla kabul eder (protokol: sorgu/alt-protokol yok). Windows masa penceresinin vekil kuralları ([MASA-TASARIM.md](../../ajan/MASA-TASARIM.md)) Kotlin'e aktarılır.
4. WebView yalnız vekil kökenini yükler; başka adres engellenir.
5. Ses önce sayfada (Web Audio, mevcut `konsol.js`) çalınır; yedek yol yerli Media3 (7. soru).
6. Ekran açık kalır, kopuşta yeniden bağlanır, sürümü `bilgi` ile bildirir.

**Hazır parçalar:** OkHttp (Apache-2.0, Android 5+), androidx.media3 (Apache-2.0, yalnız yedek ses yolunda), sistem WebView (Amazon WebView). Hiçbir uygulama çatallanmadı: TV Bro'nun lisansı çatallamayı kısıtlıyor, kiosk-satellite kaynağı açık ama ticari olmayan kullanım lisanslı, wallpanel-android 2021'den beri durgun (2. soru). Asıl hazır kazanç **kiosk-satellite'ın `docs/fire.md` notları**: Fire OS 8 tuzaklarının çoğu orada gerçek cihazla yazılmış.

**İlk sürüm (en küçük işe yarar sürüm):** televizyonda tam ekran Maestro: altyazı (duyulan + söylenen), çekirdek animasyonu, bekleyen onay kartının görünmesi, **sesin TV hoparlöründen çıkması**; mikrofon yok. APK GitHub Actions'ta derlenir, imzalanır, `tv kur` ile yüklenir. Panelde yeni `?tv=1` sayfa kipi ve "yanıtı TV'de çal" yönlendirmesi gerekir (Pi tarafı değişikliği).

**İkinci sürüm:** bindirme (başka uygulamanın üstünde altyazı/bildirim kartı; `SYSTEM_ALERT_WINDOW` adb ile), konuşurken diğer uygulamanın sesini kısma (audio focus), açılışta kendiliğinden başlama, `MediaSession` okuma (şu an ne oynuyor; bildirim dinleyici izni adb ile), D-pad ile onay (4. bölüm).

**Üçüncü sürüm ve sonrası:** erişilebilirlik servisi (ekran içeriği okuma, ekran görüntüsü), uygulama içi derin bağlantı kısayolları.

**Yapılamayacaklar / yapılmayacaklar:** uygulama içinden mikrofon (kumanda mikrofonu sistem tarafından tutuluyor, sideload uygulamanın mikrofon izni Fire OS tarafından iptal ediliyor; 3. soru), HDMI-CEC'e doğrudan erişim, kök/sistem izni gerektirenler, Home ve ses tuşunu yakalama, sessiz APK kurma. Ekran görüntüsü için ADB yolu (`tv ekran`) zaten çalışıyor ve daha güvenilir görünüyor.

---

## 2. Soru soru bulgular

### 2.1 Mimari seçenekleri ve WebView durumu

| | (a) İnce kabuk + WebView | (b) Tam yerli Compose for TV | (c) Go ajanı gomobile/yerli + WebView |
|---|---|---|---|
| Süre (tahmin) | İlk sürüm 3-5 iş günü; en büyük kalem vekil (1-2 gün) ve panel `?tv=1` kipi | 3-6 hafta: konsolun çekirdek, altyazı, onay, ajan görünümleri yeniden yazılır | 2-4 hafta ek; toplam (a)'dan uzun |
| Risk | AWV'nin WebGL/Web Audio davranışı (aşağıda), vekil yeniden yazımı | Çift kod tabanı; arayüz Windows/konsolla ayrışır | gomobile + NDK + CGO'suz kuralı çelişir; Android 10+ ikili çalıştırma kısıtı |
| Bakım | Arayüz tek yerde (panel); kabuk nadir değişir | İki arayüz, her özellik iki kez | Go ajanının Android'e özgü kollarını bakmak |

Dayanaklar:
- **(a)** Windows'ta aynı desen çalışıyor ([MASA-TASARIM.md](../../ajan/MASA-TASARIM.md)): sayfa `?masa=1` ile yükleniyor, yerel vekil bilet ekliyor.
- **(b)** Google yeni TV arayüzü için Compose for TV öneriyor; `androidx.tv.material` 1.0.0 Eylül 2024'te kararlı oldu, sürüm sayfasında 1.1.0 görünüyor ([Android Developers Blog](https://medium.com/androiddevelopers/migrating-compose-for-tv-from-alpha-to-stable-b0074d6fd350), [sürüm sayfası](https://developer.android.com/jetpack/androidx/releases/tv)). Leanback 1.2.0 kararlı, kullanımdan kaldırıldığına dair duyuru bulunamadı ([leanback sürümleri](https://developer.android.com/jetpack/androidx/releases/leanback)). Örnekler: `android/tv-samples` (Apache-2.0, 1290 yıldız, son itme 2026-11-18, GitHub API). Bu yol yalnız ileride tam yerli bir arayüz istenirse anlamlı.
- **(c)** `golang/mobile` (BSD-3, 6232 yıldız, son itme 2026-11-17, GitHub API) var; ancak Android 10 ve üstünü hedefleyen uygulama uygulama dizinindeki dosyayı `execve` ile çalıştıramaz, yalnız APK içindeki kodu yükleyebilir ([Android 10 davranış değişiklikleri](https://developer.android.com/about/versions/10/behavior-changes-10)); yani ayrı Go ikilisi çalıştırmak yerine `.so`/JNI gerekir. Go ajanı Windows/Linux varsayımlarıyla yazılı (servis, boru, oturum); yalnız `masavekil` ve `protokol` paketleri yeniden kullanılabilir olurdu. Fire OS 8'in `targetSdk 30`'da da bu kısıtı uyguladığına dair Fire'a özgü kaynak bulunamadı (kısıt platform belgesinde API 29+ için yazılı, Fire OS 8 Android 11 tabanlı).

**Fire OS 8 ve Amazon WebView (AWV):**
- Fire OS 8, Android 10 (API 29) ve 11 (API 30) güncellemelerini içerir ([Amazon, Fire OS 8](https://developer.amazon.com/docs/fire-tv/fire-os-8.html)).
- AWV, "Fire OS'a özgü, donanım hızlandırmalı özel Chromium derlemesi" ve standart `WebView` sınıfının saydam yedeği olarak tanımlı; **Chromium sürüm numarası Amazon belgelerinde yok** ([Hibrit uygulamalar](https://developer.amazon.com/docs/fire-tv/hybrid-apps-overview.html), [derleme ve sınama](https://developer.amazon.com/docs/fire-tv/build-and-test-your-hybrid-app.html)). **AWV sürümü doğrulanamadı.** Dolaylı bilgiler: Android 11'li Fire TV'lerde Silk tarayıcısı Chrome/146.0.7680.165 bildiriyor ([DeviceAtlas](https://deviceatlas.com/blog/list-smart-tv-user-agent-strings)); Silk ile AWV aynı şey değil, bu sayı AWV için kanıt sayılmaz. Fully Kiosk: "Android WebView ayrı güncellenemiyor, Fire OS ile güncelleniyor, test edilen Fire OS 7 ve 8 cihazlarında biraz eskiydi" ([Fully Kiosk Fire SSS](https://www.fully-kiosk.com/docs/en/faq/fire)). Amazon user-agent'taki sürümlere güvenmeyin diyor ([UA belgesi](https://developer.amazon.com/docs/fire-tv/user-agent-strings.html), arama özeti).
- **WebRTC yok:** Amazon WebView WebRTC desteklemiyor ([kiosk-satellite fire.md](https://raw.githubusercontent.com/jxlarrea/kiosk-satellite/master/docs/fire.md)). `getUserMedia` zaten mikrofon izninin Fire OS'ta iptal edilmesiyle (3. soru) kullanılamaz.
- **WebGL / three.js:** Amazon sayfası GPU hızlandırmasını genel olarak sayıyor (CSS, Canvas, WebGL) ama AWV'ye özel kanıt vermiyor. Olumsuz iz: Fully, "Fire TV'lerde gömülü video, Grafik Hızlandırma Kipi 'Yok' yapılmadıkça oynamıyor" diyor (Fully SSS). **three.js çekirdeğinin bu TV'de çalışıp çalışmadığı doğrulanamadı; ilk deneme budur.** Yedek: TV kipinde çekirdeği WebGL'siz (CSS/2D canvas) çizmek.
- **WebSocket:** AWV Chromium tabanlı; standart WebSocket desteklediği varsayılır ama AWV için kaynak bulunamadı; doğrulanamadı. Dolaylı: kiosk-satellite ve Fully, Home Assistant panolarını (WebSocket tabanlı) AWV'de gösteriyor (Fire tablet/OS 8 cihazlarda; TV'de değil).
- **Otomatik ses çalma:** `WebSettings.setMediaPlaybackRequiresUserGesture` varsayılanı **true** (API 17), `false` yapılırsa jest istemez ([WebSettings](https://developer.android.com/reference/android/webkit/WebSettings)). Web Audio'da jestten önce yaratılan `AudioContext` "suspended" doğar, `resume()` jestten sonra çağrılmalı ([Chrome otomatik oynatma](https://developer.chrome.com/blog/autoplay)); bu yazı WebView'dan söz etmiyor. `konsol.js` `sesBaglami()` zaten `resume()` çağırıyor ama TV'de jest yok. **WebView'da Web Audio'nun jestsiz açılıp açılmadığı doğrulanamadı; gerçek cihazda ilk denenecek.** Jest sayılması için kumanda tuşu basışı denenebilir (doğrulanamadı).
- **Ses çökmesi:** kiosk-satellite, Fire OS'ta WebView ses çalarken `libaaudio` içinde yerli çökme görüldüğünü ve çökme sonrası uygulamayı yeniden başlattığını yazıyor (fire.md; cihaz Fire HD 10 tablet). TV'de tekrarlanacağı doğrulanamadı ama risk gerçek; bu yüzden yedek yol Media3.
- **D-pad:** Amazon'a göre kumandadan uygulamaya `KeyEvent` olarak yalnız yön tuşları, Seç (`DPAD_CENTER`), Geri, Menü, oynat/duraklat, ileri/geri sar, kanal tuşları gelir; **Home ve sesli arama (mikrofon) düğmesi sistemde, uygulamaya gelmez**; kumanda `MotionEvent` göndermez ([Uzaktan kumanda girişi](https://developer.amazon.com/docs/fire-tv/remote-input.html)). WebView içinde odak davranışına dair Amazon notu yok. TV Bro "TV kumandasıyla çalışır" diyor ama kendi imleç/odak katmanını yazmış; sayfada odaklanacak az öğe olacağından (Onayla/Reddet, Kapat) sorun küçük: sayfa `keydown`'u kendisi dinler, kabuk `dispatchKeyEvent` ile iletir.

**Öneri:** (a). (c) yalnız Kotlin vekili yazmak beklenenden zor çıkarsa `masavekil`'i taşımak için değerlendirilir.

### 2.2 Hazır açık kaynak tabanlar

Veriler GitHub API'sinden (2026-12-01) ve README/lisans dosyalarından.

| Proje | Lisans | Yıldız | Son itme / sürüm | Fire'da çalıştığına dair kanıt | Ne alınır |
|---|---|---|---|---|---|
| [thanksmister/wallpanel-android](https://github.com/thanksmister/wallpanel-android) | Apache-2.0 | 78 | 2021-10-19 (durgun) | Yok (README WebView sürümü uyarısı veriyor) | Hiçbir şey; kullanma |
| [truefedex/tv-bro](https://github.com/truefedex/tv-bro) | Özel BSD tarzı "Diğer" (`LICENSE.md`: ikili yeniden dağıtım yalnız yazarın sürümüyle birebir ya da kurallı yollardan) | 1963 | 2026-12-01; v3.1.0 2026-11-26 | TV'de çalışır (Android TV odaklı; Fire'a özgü kanıt doğrulanamadı); armeabi-v7a APK'ları var; minSdk 26 | Çatallama: hayır (lisans). Okuma: kumandayla WebView gezinmesi nasıl çözülmüş |
| [jxlarrea/kiosk-satellite](https://github.com/jxlarrea/kiosk-satellite) | GitHub "NOASSERTION"; README: "kişisel, ticari olmayan kullanım ücretsiz" | 3139 | 2026-12-01; 2026.11.38 (2026-11-29) | `docs/fire.md`: Fire HD 10 (Fire OS 8) tabletinde doğrulanmış; **TV değil**. armeabi-v7a APK var | Çatallama: hayır (lisans, kapsam fazla). **Okuma: Fire OS 8 izin/adb/boot/WebView tuzakları** |
| [home-assistant/android](https://github.com/home-assistant/android) | Apache-2.0 | 4102 | 2026-12-01; 2026.11.1 | README'de Android TV/Fire TV geçmiyor; doğrulanamadı | Yok (büyük, telefon odaklı) |
| [android/tv-samples](https://github.com/android/tv-samples) | Apache-2.0 | 1290 | 2026-11-18 | Android TV örneği; Fire kanıtı doğrulanamadı | Yalnız (b) yolunda |
| [androidx/media](https://github.com/androidx/media) (Media3/ExoPlayer) | Apache-2.0 | 3104 | 2026-12-01; son sürüm etiketi 1.12.0-rc01 (2026-11-25) | Fire OS'ta kullanıldığı bilinen bir kaynak bulunamadı; doğrulanamadı | Yedek ses yolu; `setAudioAttributes(..., handleAudioFocus=true)` ses odağını kendisi yönetir ([ses odağı](https://developer.android.com/media/optimize/audio-focus)) |
| [OkHttp](https://github.com/square/okhttp) (şimdi `lysine-dev/okhttp`) | Apache-2.0 | 47127 | 2026-12-01 | "Android 5.0+ (API 21) ve Java 8+" (README) | Merkez WebSocket'i, vekilin yukarı akış bağlantısı |
| [golang/mobile](https://github.com/golang/mobile) | BSD-3 | 6232 | 2026-11-17 | – | Yalnız (c) yolunda |
| Amazon Fire TV örnek depoları | – | – | – | Denenen `amzn/...` adları 404; Amazon'un resmî örnek deposu bulunamadı | – |
| Fully Kiosk Browser | Kapalı kaynak, ücretli (fiyatı doğrulanmadı) | – | – | Fire OS 8.1.8.0'da denenmiş, adb ile izin verme yolları yazılı ([Fully SSS](https://www.fully-kiosk.com/docs/en/faq/fire)) | Hazır uygulama olarak denenebilir mi? Panel Cloudflare Access ve bilet ister; Fully bilet ekleyemez, bu yüzden yoldan çıktı |

**Çatallamak mı, sıfırdan mı?** Sıfırdan ince kabuk daha hızlı ve temiz: gereken şey (WebSocket + vekil + WebView + ses) üç sınıflık iş; mevcut çatalların hiçbiri bilet tünelini bilmiyor, lisansları da çatallamaya uygun değil. Üç tane hazır parça yeter: OkHttp, Media3 (yedek), AndroidX çekirdek.

### 2.3 Fire TV'ye özgü gerekler

- **Başlatıcı:** `CATEGORY_LEANBACK_LAUNCHER` filtresi olmayan uygulama TV arayüzünde görünmez; banner xhdpi 320x180 px, metin görselin içinde; `uses-feature touchscreen required=false` ([Android TV başlangıç](https://developer.android.com/training/tv/get-started/create)). Amazon'a özgü ek gereksinim bulunmadı (Appstore dışı yan yükleme için zaten gerekmiyor olabilir; doğrulanamadı).
- **minSdk / targetSdk:** Amazon'un Fire OS 8 için önerdiği minSdk 30, targetSdk "denediğiniz en yüksek"; API 30 ve üstünü hedefleyen APK **APK İmza Şeması v2** ile imzalı olmalı (yalnız v1 olanlar Fire OS 8'e kurulamaz/güncellenemez) ve `resources.arsc` sıkıştırılmamış, 4 bayt hizalı olmalı ([Amazon, Fire OS 8](https://developer.amazon.com/docs/fire-tv/fire-os-8.html)). **Öneri: minSdk 30, targetSdk 30** (yalnız bu cihaz hedef; 31+ davranış değişiklikleriyle uğraşmamak için). Paket görünürlüğü API 30'da filtreli: başka uygulamayı başlatmak için `<queries>` bildirilmeli (aynı sayfa).
- **ABI:** saf Kotlin/Java ve sistem WebView ile yerli kütüphane yok; 32 bit sorun olmaz. Yerli kütüphane (Media3 yazılım kod çözücüleri hariç) eklenirse `abiFilters armeabi-v7a`. TV Bro ve kiosk-satellite armeabi-v7a APK yayınlıyor (GitHub sürüm dosyaları), yani 32 bit hedef yaygın.
- **Mikrofon:** Amazon test ölçütleri `RECORD_AUDIO`'yu Fire tablet/TV'de bulunmayan izinler arasında sayar ([test ölçütleri](https://developer.amazon.com/docs/app-testing/test-criteria), arama özeti). Fire OS, Appstore dışı (yan yüklenen) uygulamaların `RECORD_AUDIO` iznini açılışta ve bazen çalışırken (Wi-Fi yeniden bağlanınca) iptal ediyor; neden `fosservices.jar` içindeki `AudioRecordPermissionEnforcer`, yalnız sistem ve Amazon'un uzaktan ayarında adı geçen Appstore uygulamaları muaf; Amazon forumda kabul etmiş, çözüm yok; kamera/konum etkilenmiyor (kiosk-satellite fire.md; **Fire HD 10 tabletlerde gözlenmiş, TV'de doğrulanamadı**). Zoom geliştirici forumunda Fire TV Cube'da izin isteği hiç çıkmıyor ([Zoom forum](https://devforum.zoom.us/t/how-to-enable-record-audio-permission-on-a-ftv-cube-app/67454)). Kumandanın mikrofon düğmesi sistem sesli aramasını açar ve yakalanamaz; sesli komutlar Alexa'dan geçer, uygulamaya ses değil D-pad olayı gelir ([uzaktan kumanda](https://developer.amazon.com/docs/fire-tv/remote-input.html), [sesle etkinleştirme](https://developer.amazon.com/docs/fire-tv/voice-enable-your-app-and-content.html)). USB mikrofona dair kaynak bulunamadı. **Sonuç: TV uygulamasında mikrofon yok.** Sesli konuşma bilgisayar, SENSEI ya da telefondan sürer.

  > **DÜZELTME (gerçek cihaz denemesi, Fire OS 8):** yukarıdaki sonuç bu cihazda YANLIŞ çıktı. Uygulama
  > `AudioRecord` ile kayıttayken (kaynak `MIC`, 48 kHz mono PCM16) kumandanın mikrofon tuşu basılı tutulunca ses UYGULAMAYA gelir
  > (Android'in "yerleşik mikrofon"u, tür 15, adres "bottom", HAL 16 kHz mono); basılıyken akış %99, tepe ≈ -46 dBFS; basılmadığında
  > veri hiç gelmez. Kayıt açıkken Alexa açılmaz; kayıt kapalıyken basmak Alexa katmanını açar. Tuşun kendisi `KeyEvent` olarak
  > gelmez (basış sesin gelmesinden anlaşılır). `RECORD_AUDIO` iznini Fire OS yine geri alabiliyor (bir kez görüldü).
  > Maestro TV 0.4.0 bunu "bas-konuş" olarak kullanır (`tv/BENIOKU.md` "Bas-konuş"). Kameranın USB mikrofonu ise bu
  > cihazda Android'e hiç görünmedi (0.2.x denemeleri).
- **Açılışta başlama:** Fire OS 7'de ek adım gerekmiyor, Fire OS 8'de "başlangıçta başlat" için uygulamanın `SYSTEM_ALERT_WINDOW` izni adb ile verilmeli: `adb shell cmd appops set <paket> SYSTEM_ALERT_WINDOW allow` ([Pickcel](https://docs.pickcel.com/player-installation/amazon/fire-os-8-auto-launch.md)); kiosk-satellite aynı komutu kullanıyor, Fully "izin + kullanım erişimi sonrası açılışta başlama çalışıyor ama yavaş" diyor. Bunun nedeni Android 10+ arka plandan etkinlik başlatma kısıtı: `SYSTEM_ALERT_WINDOW` izni olan uygulama muaf ([Android, arka plan etkinlik başlatma](https://developer.android.com/guide/components/activities/background-starts)). **Düz `BOOT_COMPLETED` alıcısının Fire OS 8'de adb izni olmadan tetiklenip tetiklenmediği doğrulanamadı.** Politika notu: Amazon, Kodi'yi açılışta başlatan bir yan yükleme uygulamasını daha önce kara listeye almış ([AFTVnews](https://www.aftvnews.com/?p=21828), tarihi doğrulanmadı).
- **Arka plan / ön plan servisi:** Fire OS 8 (Android 10/11) arka plandan etkinlik başlatmayı kısıtlar; kullanıcı eylemine bağlı başlatmalar etkilenmez; API 30 hedefli uygulama mikrofon/kamerayı ön plan servisinde kullanacaksa `microphone`/`camera` servis türü bildirmeli ([Amazon, Fire OS 8](https://developer.amazon.com/docs/fire-tv/fire-os-8.html)); mikrofon kullanılacaksa bu tür bildirilir. kiosk-satellite: "yapışkan servisler Fire OS'ta standart Android'den belirgin yavaş yeniden başlıyor; bu yüzden ayrı bir kalp atışı alarmı kullanıyor" ve `dumpsys deviceidle whitelist +<paket>` uyguluyor (fire.md). Öneri: ön planda tam ekran etkinlik + `FLAG_KEEP_SCREEN_ON`; ayrıca Doze listesine adb ile ekleme.
- **Bindirme izni:** `adb shell appops set <paket> SYSTEM_ALERT_WINDOW allow` (kiosk-satellite, Pickcel); Fully `pm grant ... SYSTEM_ALERT_WINDOW` kullanıyor. Bir blog yazısı "Fire OS 8 bindirme isteyen uygulamayı açtırmıyor" diyor; kaynağı zayıf, doğrulanamadı; gerçek cihazda denenecek.
- **Bildirim/toast:** Fire OS 8'de arka plandan özel görünümlü toast engelli, metin `Toast.makeText()` serbest (Amazon, Fire OS 8). Heads-up bildirimin TV'de görünüp görünmediği doğrulanamadı. Bindirme penceresi (kendi çizimi) daha öngörülebilir.
- **Erişilebilirlik servisi:** Fully, Fire TV'lerin izin ve erişilebilirlik servisini olağan yoldan veremediğini, adb ile verilmesi gerektiğini yazıyor (Fire OS 8.1.8.0 denenmiş; `pm grant`/`appops` örnekleri Fully SSS'de); kiosk-satellite `settings put secure enabled_accessibility_services <paket>/<sınıf>` ve `settings put secure accessibility_enabled 1` komutlarını veriyor (tablette doğrulanmış). Neler yapabilir (Android belgesi): pencere içeriği ağacı (`getRootInActiveWindow`), genel eylemler (geri, ana ekran, son uygulamalar, bildirimler, ekran görüntüsü...), jest gönderme "dokunmatik ekrana" (TV'de dokunmatik yok, işe yaramaz), `takeScreenshot` (güvenli/DRM pencerede `ERROR_TAKE_SCREENSHOT_SECURE_WINDOW`) ([AccessibilityService](https://developer.android.com/reference/android/accessibilityservice/AccessibilityService)). `takeScreenshot`'ın API düzeyi (API 30 olduğu sanılıyor) ve `onKeyEvent`/tuş süzme bayrağı için belge alıntısı bulunamadı; Fire OS 8 = API 30 sınırda, doğrulanamadı. Yön tuşu genel eylemlerinin API düzeyi de doğrulanamadı.
- **`MediaSession` / ses odağı:** bkz. 4 ve 7. soru.
- **HDMI-CEC ve giriş değiştirme:** Uygulamadan CEC komutu gönderildiğine dair kaynak yok, doğrulanamadı. Amazon yardım sayfaları CEC'in cihaz ayarlarından açılıp kapandığını söylüyor. Home Assistant forumunda bir kullanıcı Fire TV Stick 4K'da CEC ile TV açma ve kaynak değiştirmenin çalıştığını, ADB ile "uyut"un TV'yi kapatmadığını yazmış ([HA forum](https://community.home-assistant.io/t/fire-tv-stick-4k-cant-turn-off-tv-via-adb/253641)). Hedef cihaz Fire TV yerleşik bir televizyon; HDMI girişleri TV'nin kendi katmanı olduğundan CEC çubuk senaryosundan farklı; ayrıca doğrulanamadı.
- **Uyandırma/uyutma:** ADB yolu çalışıyor (tuş, uyut, uyandır); tam kapalı televizyon Wake-on-LAN ile uyanmadı. Uygulama içinden `WAKE_LOCK`/`turnScreenOn` ile tam uykudaki TV'yi uyandırmanın çalışıp çalışmadığı doğrulanamadı; uygulamanın uykuda süreci dondurulmuş olabilir. Bu özellik ADB'de kalsın.
- **Kilit ekranı:** Fire OS 8 tabletlerde `dismissKeyguard` izin hatası ve kilit ekranı sorunu kiosk-satellite notlarında (tablet); TV'de doğrulanamadı.
- **Sideload politikası (risk):** Amazon, "lisanssız içeriğe erişim sağladığı belirlenen" yan yükleme uygulamalarının önce açılmasını, 2026-01'den itibaren kurulmasını da engelliyor; Amazon "istisna yapmıyoruz" diyor; Vega OS'lu yeni çubuklar yan yüklemeyi tümüyle kapatıyor ([9to5Google](https://9to5google.com/2026/01/31/amazon-fire-tv-is-now-blocking-the-installation-of-some-sideloaded-apps/), [AFTVnews](https://www.aftvnews.com/?p=45650)). Piracy dışı yan yüklemenin sürdüğü Amazon'ca teyit edilmiş görünüyor. Uygulamanın listeye düşme riski düşük ama sıfır değil; adb ile yüklemenin bu süzgeçten muaf olup olmadığı doğrulanamadı. Cihaz Fire OS 8 (Android tabanlı); Vega değil.

### 2.4 "Televizyonu daha efektif kullanma": ADB'ye göre kazanç

| Özellik | Uygulama içinden | ADB'ye göre kazanç | Ek izin / sınır |
|---|---|---|---|
| Altyazı ve Maestro kartı (aktif uygulamanın üstünde) | Bindirme penceresi | Büyük: ADB'de ekrana çizim yok | `SYSTEM_ALERT_WINDOW` (adb ile verilir). DRM videonun üstünde görünüp görünmediği doğrulanamadı |
| Bildirim kartı | Bindirme ya da tam ekran etkinlik | Büyük | Aynı; arka plandan etkinlik başlatma kısıtı (bindirme izni muaf) |
| Ses çalma ve kısma (ducking) | Media3/Web Audio + ses odağı `AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK` | Büyük | Android 8+ otomatik kısma, kısılan uygulama konuşma içeriği (`CONTENT_TYPE_SPEECH`) değilse; Android 11'de sistem ses odağını zorlamaz, diğer uygulamanın uyması gönüllü ([ses odağı](https://developer.android.com/media/optimize/audio-focus)). HDMI girişinden gelen ses Android sesi değil, kısılamaz (doğrulanamadı) |
| Şu an ne oynuyor | `MediaSessionManager.getActiveSessions` | Orta: ADB'de `dumpsys media_session` ile de okunur (denenmedi) | Bildirim dinleyici izni gerekir; TV arayüzünde menü yoksa adb `cmd notification allow_listener <paket>/<sınıf>` ([kaynak özeti](https://gist.github.com/bylaws/6db669bb048c1207c3309235ce42c92c)); Fire'da `getActiveSessions` verisinin dolu geldiği doğrulanamadı |
| Uygulama başlatma / derin bağlantı | `startActivity` | Küçük (ADB zaten yapıyor) | Ön plandayken serbest; arka plandan bindirme izniyle; paket görünürlüğü için `<queries>` |
| Ekran görüntüsü | `MediaProjection` ya da erişilebilirlik `takeScreenshot` | **Kazanç yok:** `tv ekran` ADB'den çalışıyor | `MediaProjection` izin penceresi ister; Fire TV'de çalıştığına dair kaynak bulunamadı, doğrulanamadı. Erişilebilirlik güvenli pencerede başarısız |
| Kumanda (tuş basma) | Erişilebilirlik genel eylemleri | Yok: ADB `input keyevent` yeterli | Yön tuşu eylemlerinin API düzeyi doğrulanamadı |
| Ses seviyesi | `AudioManager` kendi akışı | Küçük | Sistem sesini ayarlamak için izin gerekmediği sanılıyor; doğrulanamadı |
| TV'yi uyutma / HDMI giriş değiştirme | – | – | Sistem/kök yetkisi gerektirir; yapılamaz |
| Uygulama kurma / kaldırma | – | – | Sessiz kurulum yok; `REQUEST_INSTALL_PACKAGES` + kullanıcı onayı (kiosk-satellite: bir dokunuş gerekiyor). `tv kur` ADB'de kalsın |
| Cihaz içi ADB (kendi `adbd`'sine bağlanıp kabuk yetkisi) | – | Büyük olabilir | Fire TV'de çalıştığına dair kaynak bulunamadı; doğrulanamadı. Araştırma konusu |

Önemli çıkarım: uygulamanın gerçek değeri **bindirme + ses + kısma**; ADB zaten yapabildiğini uygulama yapmasın.

### 2.5 Kimlik ve güvenlik

- **Kayıt akışı (protokol):** `POST /pwa/ajan/kayit {kod, ad, bilgi}` → `{ajan_id, belirtec, ad}`, belirteç yalnız bu yanıtta görünür, merkez özetini saklar; kod 8 karakter, 15 dk, tek kullanımlık; WebSocket `Authorization: Bearer` + `X-Maestro-Ajan` başlıklarıyla (`protokol/PROTOKOL.md` "Kayıt", "WebSocket"). OkHttp el sıkışmasında başlık ekleyebilir (OkHttp `Request.Builder.header`; bu, OkHttp'nin yaygın kullanımı, kaynağı ayrıca doğrulanmadı).
- **Eşleştirme kodunu TV'de girmek zor (D-pad).** Öneri: Maestro mevcut ADB yoluyla uygulamayı kodla başlatsın, kod ekranda yazılmasın: `adb shell am start -n <paket>/.EslestirActivity --es kod ABCD1234 --es merkez https://maestro.ornek.com/pwa/ajan` (komutun biçimi standart Android; Fire'da denenmedi). Böylece `maestro-ajan tv kur` sonrası yeni bir `tv eslestir` adımı olur. Kod kısa ömürlü ve tek kullanımlı olduğundan adb argümanında görünmesi tolere edilebilir.
- **Belirteç saklama:** uygulamaya özel depoda, Android Keystore'da duran çıkarılamaz AES-GCM anahtarıyla şifreli ([Android Keystore](https://developer.android.com/privacy-and-security/keystore)). Fire TV'de Keystore'un donanım destekli olup olmadığı doğrulanamadı; yazılım destekli olsa bile uygulama sınırında korur. Merkez tarafında iptal zaten var (`maestro-ajan iptal-et`).
- **Bilet ve tünel:** uygulama hem "servis" hem "parça" olur (tek süreç); `masa_bilet_iste` kendi WebSocket'inden gider, ajan belirteci WebView'a ve vekile inmez, yalnız bilet vekile verilir. Merkez bileti yalnız başlıkta kabul eder, sorgu/alt-protokolde etmez (PROTOKOL.md "Bilet"). Android'de `shouldInterceptRequest` HTTP isteklerini görür ama WebSocket el sıkışmasını görmediği sanılıyor; **kaynak bulunamadı, doğrulanamadı**; arama sonuçları yalnız GET sınırlamalarını ve gövde kaybını anlatıyor ([WebResourceRequest](https://developer.android.com/reference/android/webkit/WebResourceRequest)). Bu belirsizlikten bağımsız, vekil hem HTTP hem WebSocket'te çalıştığı için güvenli yol.
- **Protokol etkisi (tasarım notu, doğrulanmadı):** `merhaba.bilgi.os` şu an `windows|linux` ve `arch` `amd64|arm64`; Android için `android` ve `arm` eklenmeli; `yetenekler`'e `tv_ekran`, `ses_cikis` gibi yeni adlar; `masa_bilet_iste.oturum` Android'de tek süreç olduğundan sabit değer. Merkez tarafı küçük Go değişikliği.
- **WebView sıkılaştırma:** yalnız vekil kökeni; `shouldOverrideUrlLoading` ile başka adres engelli; dosya erişimi kapalı; `addJavascriptInterface` yalnız ses/olay köprüsü; uzaktan hata ayıklama yalnız geliştirme sürümünde (Chrome DevTools, `chrome://inspect`; Amazon, Android 4.4+ için belgeliyor: [derleme ve sınama](https://developer.amazon.com/docs/fire-tv/build-and-test-your-hybrid-app.html)).
- **Onay yüzeyi:** TV masa sınıfına benzer bir bağlantı olur; öneri: TV **yalnız gösterir**, onay vermez (salonda kumanda başkasının elinde olabilir).
- **APK imzası:** API 30 hedefli APK v2 imzalı olmalı (Amazon, Fire OS 8). CI'da `apksigner` ile ayrı bir işte imzalanır; keystore GitHub Actions gizli değeri olarak (özel depo) ya da mevcut Ed25519 imza işi gibi ayrı iş. **İmza anahtarı sabit kalmalı:** aynı anahtarla imzalanmayan sürüm üzerine kurulamaz (standart Android davranışı), anahtar kaybı = kaldırıp yeniden kurma + yeniden eşleştirme. Anahtar gizli değer kasasına yedeklenmeli.
- **Güncelleme:** merkezden `tv kur` ile (mevcut, onay kartlı, ADB'den `install -r`). Uygulamanın kendini güncellemesi `REQUEST_INSTALL_PACKAGES` ve her seferinde kullanıcı dokunuşu ister (kiosk-satellite: "güncelleme yardımcısı" ADB ile başlatılıyor ve yeniden başlatmada duruyor); Maestro'nun "her zaman sor" kuralıyla da çelişir. APK, imzalı sürüm bildirimine (`dosyalar`) eklenir; `tv kur` ajanda bildirimdeki SHA-256 ile doğrular.

### 2.6 Derleme ve dağıtım

- **GitHub Actions:** `ubuntu-24.04` hazır imajında Android SDK `/usr/local/lib/android/sdk`, build-tools 34 ile 37, platformlar API 34-37, NDK 27/29/30, Java 17 (varsayılan) ve 21, Gradle 9.9.2 var ([runner-images](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md)). **API 30 platformu önceden kurulu değil;** `compileSdk 35` ile derleyip `targetSdk 30` vermek yeterli, ek indirme gerekmez. Gradle önbelleği için `gradle/actions/setup-gradle@v6`; v6 itibarıyla önbellek mantığı kapalı kaynaklı bir kütüphaneye taşındı, açık kaynak "temel önbellek" sağlayıcısı 6.1.0'da eklendi ([Gradle blog](https://blog.gradle.org/github-actions-for-gradle-v6)). Mevcut `.github/workflows/` altındaki `sinama.yml` ve `surum.yml` ile uyumlu: sürüm işine bir `tv-apk` işi eklenir, imza ayrı işte, çıktı bildirimin `dosyalar` listesinde.
- **Süre ve boyut (tahmin, ölçülmedi):** soğuk derleme 3-6 dk, önbellekle 1-2 dk; saf Kotlin + WebView + OkHttp APK'sı birkaç MB (Compose/Media3 eklenirse ~10 MB civarı).
- **Yerelde Android SDK kurmadan geliştirme döngüsü:** arayüzün neredeyse tamamı panel sayfasıdır; `?tv=1` kipi masaüstü tarayıcıda 960x540 CSS px'e daraltılmış pencerede geliştirilir (Chrome cihaz emülasyonu). Kotlin kabuk nadir değişir; değiştiğinde GitHub'a it, APK'yı indirip `tv kur` ile TV'ye gönder (döngü ~5-8 dk, tahmin). Gerçek WebView sınaması için `setWebContentsDebuggingEnabled` ve `chrome://inspect` ile ADB üzerinden TV'deki sayfa denetlenir (Amazon belgesi 4.4+ diyor; Fire OS 8'de çalıştığı doğrulanamadı).
- **Emülatör:** Amazon, Fire OS 8 için Android 11 (API 30) sistem görüntüsü + "TV > Android TV (1080p)" cihaz tanımı öneriyor ([Fire App Builder emülatör rehberi](https://developer.amazon.com/docs/fire-app-builder/use-an-android-tv-emulator.html), arama özeti); Amazon WebView içermez, bu yüzden WebGL/ses sonuçları temsil etmez. Emülatör önerilmiyor, gerçek TV tek sınama ortamı.

### 2.7 Ses

**Sayfanın ses yolu (`konsol.js`):** panel sesi WebSocket'ten ikili `ses` çerçevesi olarak yollar; sayfa `AudioContext.decodeAudioData` ile çözer, `createBufferSource → sesKazanc → analiz → ac.destination` zincirinde çalar; oynatma başı/sonu masa kipinde sunucuya `masaTts('basladi'|'bitti')` ile bildirilir; araya girmede `sesiKes()`.

| | A. WebView Web Audio (değişiklik yok) | B. Yerli Media3 + JS köprüsü |
|---|---|---|
| Çaba | Sıfır (yalnız TV kipinde mikrofon kapalı olmalı) | Orta: sayfada `sesEkle` TV kipinde köprüye yönlendirilir; kabuk `ExoPlayer`'a verir |
| Risk | Jestsiz `AudioContext` açılışı (doğrulanamadı); `libaaudio` çökmesi (kiosk-satellite gözlemi, tablet) | Köprüde gecikme/biçim; altyapı daha çok kod |
| Ses odağı | WebView kendiliğinden ses odağı istiyor mu doğrulanamadı; yoksa kabuk `basladi/bitti` olaylarında kendisi istemeli | `handleAudioFocus=true` ve `AudioAttributes(USAGE_ASSISTANT, CONTENT_TYPE_SPEECH)` ile kendiliğinden |
| Gecikme | Ölçülmedi | Ölçülmedi |

Ses odağı için gerekli olay zaten sayfada var (`masaTts('basladi'|'bitti')`): kabuk bunları dinleyip `requestAudioFocus(GAIN_TRANSIENT_MAY_DUCK)` / `abandon` yapabilir; böylece A yolunda da diğer uygulamayı kısmak çözülür. Önerilen sıra: **A ile başla, gerçek TV'de ilk gün ölç; sorun varsa B'ye geç.** Gecikmeyi ve biçim sorunlarını ölçmeden sayı verilemez. Not: Android 11'de ses odağını sistem zorlamaz, diğer uygulama uymak zorunda değil ([ses odağı](https://developer.android.com/media/optimize/audio-focus)); Netflix, YouTube vb. Fire TV uygulamalarının uyup uymadığı doğrulanamadı.

### 2.8 Emsaller ve tasarım dersleri

- **Alexa / Fire TV:** Amazon, Alexa'nın görsel yanıtları için APL kullanıyor; Fire TV, Echo Show ve bazı tabletleri kapsar; Alexa Haus kılavuzu ekranların "3 ayak ve 10 ayak" mesafeden okunabilir olmasını ister ([APL](https://developer.amazon.com/en-US/alexa/alexa-haus/intro-to-apl), [multimodal giriş](https://developer.amazon.com/en-US/alexa/alexa-haus/multimodal-introduction)). Echo Show kart ölçüleri ve APL yazı boyutu asgarileri bulunamadı.
- **Google TV'de asistan bindirmesi:** araştırılmadı.
- **Home Assistant:** TV'de değil, duvar tabletinde; Fully + TileBoard örnekleri ve kiosk-satellite (Android'de yerli sesli uydu, zamanlayıcı, alarm, interkom, ekran koruyucu, "Echo Show" kasaları) en yakın emsal; kaynağı açık ama ticari olmayan lisanslı. Daha önceki tarama için [acik-kaynak-ses.md](acik-kaynak-ses.md) zaten var.
- **10 ayak arayüz:** Fire TV: arayüz öğelerini kenarların dış %5'inden uzak tut, düşük bilgi yoğunluğu, ~10 ft'ten okunacak boyut ([Amazon Fire TV tasarım](https://developer.amazon.com/docs/fire-tv/design-and-user-experience-guidelines.html), [test ölçütleri](https://developer.amazon.com/docs/app-testing/test-criteria), arama özeti). Android TV: 960x540 dp tasarım tuvali, **sol-sağ 48 dp, üst-alt 27 dp (yaklaşık %5) güvenli kenar** (aynı sayfa 58/28 dp de yazıyor, çelişki var), "çoğu yeni TV artık aşırı tarama yapmıyor"; çok panel kullanma, yön tuşları net bir amaca sahip olsun ([Android TV yerleşim](https://developer.android.com/design/ui/tv/guides/styles/layouts)). Yazı boyutu için kaynaklı asgari değer bulunamadı.
- **Çözünürlük farkı:** TV 1920x1080 xhdpi (2x) ise WebView'da 960x540 CSS pikseli görür (Android WebView'ın CSS pikselini dp'ye eşlemesi standart davranış, AWV'de ayrıca doğrulanmadı). Konsolun masaüstü CSS'i bu genişlikte sıkışır; `?tv=1` için ayrı, büyük yazılı, tek sütunlu CSS gerekir. Yazı boyutları öneridir, kaynaklı değildir: gövde en az 28 px, başlık 40+ px, kontrast koyu zeminde yüksek (mevcut gece paleti uygun), kart tek panel.
- **Çıkarılan dersler:** TV'de az bilgi, büyük altyazı, kısa ömürlü bindirme (film sırasında rahatsız etmemeli; kapalı sessiz kip), odak yalnız 2 düğme (Onayla/Reddet/Kapat), her şeyi D-pad ile ulaşılır tut.

---

## 3. Riskler ve gerçek cihazda denenecekler

Liste uygulama yazılmadan önce çıkarıldı. Yeni bir televizyon modelinde aynı sırayla deneyin; sıra "ucuz ve karar belirleyen" önceliklidir. Uygulamanın yoklama ekranı bu maddelerin bir bölümünü kendisi ölçer.

1. **AWV sürümü ve yetenekleri.** Cihazda `adb shell dumpsys webviewupdate` ve `adb shell pm list packages | grep -i webview` (komutlar bu araştırmada denenmedi); sınama sayfası `navigator.userAgent`, WebGL bağlamı, three.js reaktör çekirdeği kare hızı, `WebSocket` (Cloudflare tüneline), Web Audio jestsiz açılış, bir TTS örneğinin çalınması ve gecikmesi. Karar: three.js çalışmıyorsa TV'de 2D çekirdek.
2. **Sesin çökmesi/kesilmesi.** 30 dakikalık sürekli çalma; `libaaudio` çökmesi (kiosk-satellite gözlemi) görülürse Media3 yoluna geç.
3. **Mikrofon izni gerçekten gidiyor mu** (`pm grant` ve yeniden başlatma sonrası gözleyin; 2.3'teki düzeltmeye bakın).
4. **`SYSTEM_ALERT_WINDOW`** `adb shell cmd appops set <paket> SYSTEM_ALERT_WINDOW allow` sonrası bindirme: Netflix/YouTube gibi DRM'li uygulamanın üstünde görünüyor mu; Fire OS 8'in bindirme isteyen uygulamayı açtırmama iddiası doğru mu.
5. **Açılışta başlama:** `BOOT_COMPLETED` alıcısı, bindirme izni verilmeden ve verildikten sonra olmak üzere iki durumda da denenir.
6. **Ses odağı:** başka bir uygulama (video) çalarken Maestro konuşunca kısılıyor mu; HDMI girişinde ne oluyor.
7. **Sideload politikası:** `adb install` ile kurulum engellenmiyor mu (Amazon filtresi); beklenmeyen bir "uygulama engellendi" ekranı.
8. **Eşleştirme niyeti:** `adb shell am start ... --es kod ...` ile uygulamaya kod geçirme.
9. **Bildirim dinleyici izni** `cmd notification allow_listener` ile verilip `getActiveSessions`'ın veri dönmesi.
10. **Keystore** destek düzeyi ve yeniden başlatma sonrası belirteç okuma.
11. **Güç davranışı:** TV bekleme/uykuya girerken uygulama süreci; uyandırınca WebSocket'in yeniden bağlanması; kalp atışı alarmı gerekir mi.
12. **Yükseltme:** aynı imzayla `install -r`'in veriyi (belirteç) koruması.

**En büyük üç risk:** (1) AWV'nin three.js/WebGL ve Web Audio davranışı bilinmiyor (sürüm yayımlanmamış; Fully ve kiosk-satellite olumsuz izler bildiriyor); (2) Fire OS 8 yan yükleme tuzakları: izinlerin iptali, açılışta başlama için bindirme izni, Amazon'un yan yükleme süzgeci; (3) kimlik ve ses tarafında Pi'de de değişiklik gerekmesi (panel `?tv=1`, "yanıtı TV'de çal" yönlendirmesi, merkezde `os: android`), yani iş yalnız APK değil.

---

## 4. Araştırmanın sorduğu, uygulamanın yanıtladığı sorular

| Soru | Bugünkü yanıt |
|---|---|
| Televizyon dinlesin mi? | Kumandanın mikrofon tuşu basılıyken dinler; tuşa basılmadan dinlemez |
| Başka uygulamanın üstüne çizsin mi? | Hayır |
| Televizyondan onay verilsin mi? | Hayır: ne kumandayla ne sesle. Kumanda başkasının elinde olabilir |
| Başka uygulama çalarken ses ne olsun? | Öbür uygulamanın sesi kısılır; uyması gönüllüdür |
| Televizyon açılınca kendiliğinden başlasın mı? | Hayır |
| Uygulama kendini güncellesin mi? | Hayır; `maestro-ajan tv kur` onay kartıyla kurar |
| Ekran içeriğini okusun mu (erişilebilirlik servisi)? | Hayır |

Amazon'un yan yükleme süzgeci bir risk olarak durur: uygulama listeye takılırsa panelin TV sayfası tarayıcıda açılabilir, ama
tarayıcı bilet ekleyemediği için eşleştirme ayrıca çözülmelidir.
