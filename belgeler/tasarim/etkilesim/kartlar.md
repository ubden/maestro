# Etkileşimli sohbet: bloklar, kartlar ve çipler

Genel kararlar: [plan.md](plan.md). Kod: `sunucu/pi/panel/ekart.py`, `sunucu/pi/panel/static/{md,ekart,akilli}.js`, `sunucu/pi/bin/maestro-kart`.

## Gösterim blokları

Üç blok yalnız görünümdür. Satır alanları `|` ile ayrılır, `|` içermeyen ilk satır başlıktır.

````
```adimlar
Dağıtım
tamam | Yedek alındı | 2,1 GB, 14 sn
suruyor | Servis yeniden başlatılıyor
bekliyor | Sağlık denetimi
hata | Bildirim | Slack yanıt vermedi
```
```ilerleme
Tarama
kesif | Depolar taranıyor | 60
kod | Sınamalar | bitti
```
```durum
Sunucular
iyi | 12 | çalışıyor
uyarı | 3 | güncelleme bekliyor
kritik | 1 | yanıt vermiyor
```
````

- En çok 12 adım, 8 ilerleme satırı, 3 durum satırı çizilir.
- `ilerleme` modelin yazdığı anlık görüntüdür, canlı değildir.
- Renk tek gösterge değildir: simge ve yazı da çizilir.

## Kod bloğu

- Başlıkta dil adı, "Kaydır" ve "Kopyala" durur. Kopyala ham metni verir.
- 24 satırı aşan kapanmış blok katlanır.
- Vurgu yalnız kapanmış, dil etiketli, en çok 20 000 karakter ve 400 satırlık blokta uygulanır. Dil tahmin edilmez.
- Vurgu kitaplığı Kütüphane'nin yerel highlight.js'idir; ilk kod bloğunda yüklenir, masa penceresinde hiç yüklenmez.

## Eylem kartları

Kartı yalnız `maestro-kart` açar (panelin yerel ucu `POST /api/kart`). Panelde adı `ekart`tır, çünkü "kart" onay kartı demektir.

| Tür | İçerik | Düğme ne yapar |
|---|---|---|
| `secim` | Soru, 2-4 seçenek, isteğe bağlı açıklama ve önerilen seçenek | Seçim söz olur. Aynı anda tek açık seçim vardır |
| `oneri` | 1-4 kısa öneri | Öneri söz olur |
| `bekle` | Sizin yapacağınız iş; not, bağlantı, görsel | "Tamamladım" ya da "Vazgeç" |
| `taslak` | Posta taslağı; alıcı, konu ve gövde panelin kaydından gelir | "Önizle ve gönder" posta penceresini açar. Gönderme düğmesi yalnız oradadır |

Komut biçimleri ve sınırlar: `maestro-kart --help`. Komut kartı açıp hemen döner, turu bekletmez.

**Ne zaman kart:** iki ile dört ayrık seçenekli gerçek bir karar varsa. Evet / hayır, açık uçlu soru, Slack ve SENSEI turu için düz soru sorulur.

### Ömür

Kartlar panelin belleğinde durur (en çok 50) ve panel yeniden başlayınca geri gelmez: doğduğu konuşma da artık yoktur. Kart şu durumlarda kapanır:

| Durum | Neden |
|---|---|
| `yanitlandi` | Yanıt verildi; ikinci tıklama 409 alır |
| `gecti` | Karttan sonra Maestro'ya başka bir söz yazdınız |
| `sure_doldu` | Varsayılan 60 dakika, en çok 24 saat |
| `kapatildi` | `maestro-kart kapat`, `--yerine` ya da yeni seçim kartı |
| `oturum` | Sohbet sıfırlandı ya da Claude yeni bağlamla açıldı |
| `iptal` | Yanıt sıradayken Durdur'a bastınız; söz Maestro'ya gitmedi |

### Tıklamanın yolu

`POST /api/kart/yanit`, posta gönderme düğmesiyle aynı kapıdan geçer: aynı kaynak, Access imzası, sahibin e-postası. WebSocket yerine HTTP seçildi, çünkü her istek güncel Access belirtecini taşır.

İstemci yalnız kartın kimliğini, tek kullanımlık belirtecini ve seçeneğin sıra numarasını yollar. Sözü panel kayıttan kurar:

```
[kart K-12] Seçim: "Arşivle"
[kart K-14] Öneri: "Kısalt"
[kart K-15] Tamamlandı: "Tarayıcıda oturum açma"
```

Yanıtlar: 200 sırada, 400 geçersiz seçenek, 403 kimlik yok, 404 kart yok, 409 kart kapalı, 429 kuyruk dolu (kart açık kalır).

### Sahteciliğe karşı

- `[kart …]` etiketini yalnız panel koyar. Sözün, ekin, Slack iletisinin ve notların içindeki aynı biçim `(kart …)` hâline çevrilir.
- Kart metinleri tek satırdır; köşeli, süslü ve açılı ayraç, çift tırnak, ters bölü, dikey çizgi ve görünmez karakter reddedilir. Metin düzeltilmez: ekranda gördüğünüz metin aynen gider.
- Tur başına 3, saatte 20 kart açılır.
- Kalan sınır: model, tıklamadığınız bir seçimi tıklanmış gibi anlatabilir. Etiket yoksa seçim yoktur; gerçek eylem yine onay kartından geçer.

## Çipler

`akilli.js` yalnız konsolun kapanmış Maestro balonunda çalışır. Engine sohbeti, Kütüphane ve @görev kartı bu olayı yaymadığı için orada çip çıkmaz.

| Çip | Ne tanınır | Kutuya yazılan |
|---|---|---|
| Telefon | E.164, Türkiye ve Almanya biçimleri. IBAN, kimlik numarası, tarih, tutar, sipariş numarası önce maskelenir | "… numarasına WhatsApp yaz:" |
| E-posta | Olağan adres; `ssh` ve `scp` hedefleri hariç | "… adresine e-posta yaz:" |
| Komut bloğu | PowerShell ve cmd Windows ajanlarına, sh ve bash Linux ile macOS ajanlarına. En çok 2000 karakter | "Bu komutu Ana PC üzerinde çalıştır:" ve kod |
| Bağlantı | Tek başına duran `https` adresi | "Bunu pencerede göster:" |

Çip yazı kutusunu doldurur, göndermez; kutudaki yazıyı silmez. Balon başına en çok 8 çip çıkar.

## Öneri satırları

Yanıtın doğal bir sonraki adımı varsa sonda en çok üç satırlık `oneri` bloğu durur. Tıklayınca satırın aynısı yazı kutusuna gelir. Onay sözcüğüyle başlayan satır ("evet", "onaylıyorum", "gönder") çizilmez; sesli turda, Slack'te ve açık onay kartı varken öneri yazılmaz.

## Sınamalar

`sunucu/posta/` altında: `md_gosterim.test.mjs`, `md_kod.test.mjs`, `test_ekart.py`, `test_panel_ekart.py`, `ekart_sayfa.test.mjs`, `akilli.test.mjs` (örnekler `akilli_ornekleri.json`). Komut: `sunucu/pi/lib/test_kart.py`.

Kart kodunu değiştiriyorsanız şu davranışlar sınamada kilitli kalmalıdır: yanıt kapısı, tek kullanım, metnin kayıttan gelmesi, etiketin nötrlenmesi, kart olaylarının masa penceresine gitmemesi, çipin formu göndermemesi.
