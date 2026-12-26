# Etkileşimli sohbet: olayların ve tıklamaların yolu

Sohbete yeni bir blok, kart ya da düğme eklemeden önce okuyun. Dosyalar `sunucu/pi/panel/` altındadır.

## Yanıt sayfaya nasıl gelir

1. `panel.py` Claude sürecinin çıktısını okur (`Oturum.isle`) ve olaylara çevirir: metin (`delta`), araç (`arac`, `arac_sonuc`), arka plan işi (`gorev`), tur sonu (`bitti`).
2. `Oturum.yayinla` olayı WebSocket ile bütün sayfalara yollar. Masa penceresine yalnız `masa.py`'deki izin listesinden geçen olaylar gider.
3. `static/konsol.js` metni biriktirir ve `static/md.js` ile çizer. Değişmeyen blok yeniden kurulmaz.
4. Kapanan her Maestro balonu için `maestro-balon` olayı yayılır; çipleri `static/akilli.js` ekler.

Sohbet geçmişi panelin belleğindedir ve sınırlıdır; panel yeniden başlayınca silinir. Görevler diskte durur.

## Markdown çiziminin kuralları

- `innerHTML` kullanılmaz; her öğe `createElement` ile kurulur.
- Bağlantı yalnız `http`, `https` ve `mailto` olabilir. Uzak görsel siz dokununca yüklenir.
- Mermaid "strict" kipte çalışır, çıktısı ikinci kez süzülür.
- Tanınmayan, kapanmamış ya da bozuk çit olağan kod bloğu kalır. Yeni blok eklerken de bu davranış korunur.
- `md.js` Engine sohbetinde, @görev kartında ve Kütüphane'de de çizer; yani üçüncü tarafın metnini de alır. Bu yüzden `md.js`'e eylem başlatan blok eklenmez.

Yeni gösterim bloğu için gerekenler: `md.js`'te `BLOK_ADI` girdisi, çözücü ve çizici; `gosterim.css`; `sese_hazirla.py`'de söylenecek adı; `gosterim-sohbet` becerisi; `sunucu/posta/md_gosterim.test.mjs`.

## Tıklama nereye gider

| Tıklama | Yol | Modelden geçer mi |
|---|---|---|
| Yazı kutusu, çip ve öneri (gönderince) | WebSocket `kullanici` | evet |
| İzin kartı (Onayla, Reddet) | WebSocket `onay_yanit`; izin yalnız kimliği doğrulanmış bağlantıdan | hayır |
| Eylem kartı | `POST /api/kart/yanit` | evet, `[kart K-n]` etiketiyle |
| Görev düğmesi (Başlat, Sürdür, Durdur, Tamamla, Vazgeç, Yorum) | `POST /api/gorevler/G-n/soz` | evet, `[görev G-n · …]` etiketiyle |
| Görevi arşivle, geri al, gizle, incelemeyi kapat | `POST /api/gorevler/G-n/{arsivle,geri-al,gizle,kapat}` | hayır |
| Posta gönder | `POST /api/posta/onay` | hayır |
| Ortak kararı, devir başlatma | `/api/ortak/*` | hayır |
| Rutin çalıştır, ajan kısayolu, televizyon tuşu | `/api/rutin/calistir`, `/api/ag/*` | hayır |

Modelden geçmeyen uçların hepsi sabit şemalıdır, serbest metin taşımaz ve kimliği doğrulanmış tarayıcı ister. İzin, posta, Ortak, kart, görev ve ajan uçlarını Maestro kendisi çağıramaz: bu yollar çalışma alanının engel listesinde ya da onay kapısının korumalı kalıplarındadır.

## Kendiliğinden gelen satırlar

| Kaynak | Rozet | Ek model turu |
|---|---|---|
| Arka plan işinin bitmesi | "Maestro devam ediyor" | evet |
| Zamanlı rutin | RUTİN | son adımı isterse |
| Beceri düzeltmesi | BECERİ | evet |
| Ortak ve Engine olayları | bilgi satırı ve bildirim | hayır |
| Bekleyenler kartı | yok | hayır |
