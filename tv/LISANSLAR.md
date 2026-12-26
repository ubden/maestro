# Lisans notu (Maestro TV)

Uygulamanın kendi kodu Maestro deposunun parçasıdır. APK'ya giren üçüncü taraf bileşenler:

| Bileşen | Sürüm | Lisans | Nerede |
|---|---|---|---|
| OkHttp (`com.squareup.okhttp3:okhttp`) | 4.12.0 | Apache-2.0 | merkez WebSocket'i, vekilin merkeze giden bağlantıları |
| Public Suffix List (OkHttp'nin içinde, derlenmiş liste) | OkHttp 4.12.0 ile gelen | [MPL-2.0](https://mozilla.org/MPL/2.0/) | OkHttp'nin alan adı denetimi; kaynağı <https://publicsuffix.org/list/public_suffix_list.dat> |
| Okio (OkHttp bağımlılığı) | 3.x | Apache-2.0 | aynı |
| Kotlin standart kitaplığı | 2.0.21 | Apache-2.0 | her yer |

Yalnız derleme ve sınamada kullanılanlar (APK'ya girmez): Gradle sarmalayıcısı (Apache-2.0), Android Gradle Plugin
(Apache-2.0), JUnit 4.13.2 (EPL-1.0), org.json 20240303 (kamu malı), OkHttp MockWebServer 4.12.0 (Apache-2.0).

Görseller: banner'daki "MAESTRO" ve "televizyon" yazıları panelin marka yazı tipleriyle (Sora ve Inter, SIL Open Font
License 1.1; lisans metinleri `sunucu/pi/panel/static/marka/yazi/OFL-*.txt`) çizilmiş görseldir; yazı tipi dosyası APK'ya
girmez (OFL çizilmiş görselin dağıtımını kısıtlamaz). Görseller `araclar/marka_uret.py` ile üretildi.

Uygulamanın gösterdiği sayfa (panelin `tv.html`, `tv.js`, `app.js` ve three.js r160, MIT) APK'da değildir; masa tünelinden
panelden gelir.
