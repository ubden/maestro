# Canlı Ofis

Konsolda `#ofis` adresi karma sahneyi açar. Uygulama `sunucu/pi/panel/static/ofis.js` ve `ofis.css` içindedir.

## 1. Sayfanın işi

Tek bakışta şunu görürsünüz: **kim çalışıyor ve ne üzerinde, kim bekliyor, kim sizi bekliyor, kimin koşusu düştü.** Bir ajana
tıklayınca kartı açılır (iş, bugünkü koşu ve sınır, model, sorular, son görevler); **Sohbet** sekmesinden o ajanla konuşursunuz.
Önem sırası her yerde aynıdır: seni bekleyen → düşen → çalışan → bekleyen → boşta / duraklatılmış.

## 2. Yerleşim

### Masaüstü (≥ 821 px)

```
┌ Ofis  ● canlı 19:42  [Çalışan 6][Seni bekleyen 2][Düşen 1][Bekleyen 2]…  ⚠ sağlayıcı      [Ofis|Şema|Liste] ┐
├──────────────────────────────────────────────────────────────┬──────────────────────────────┤
│  karma sahne (odalar, koltuklar)                              │ yan sütun 360 px              │
│  odalar kullanılabilir ene göre dizilir                        │  Seni bekleyenler             │
│                                                               │  Düşen koşular                │
│                                                               │  Şu an çalışanlar (başlık, süre)│
│                                                               │  Son olaylar (akış)           │
│                                                               │  ── ajan seçilince: KART ──   │
└──────────────────────────────────────────────────────────────┴──────────────────────────────┘
```

- Üst şerit: başlık, canlı göstergesi (son başarılı yoklama saati), **özet hapları** (aynı zamanda süzgeç: seçilince diğer koltukların adları ve portreleri soluklaşır), sağlayıcı uyarısı (`saglayici[]` doluysa kırmızı çerçeveli hap), görünüm seçici.
- Yan sütun ajan seçili değilken "şimdi" listeleridir (tam görev başlığı burada okunur; sahnedeki etiket yalnız görev numarası + süredir).
  Ajan seçilince aynı sütun **kart** olur (sahne görünür kalır, seçili koltuğun kenarı durum renginde).

### Telefon (≤ 820 px)

- Üst şerit iki satır: başlık + görünüm seçici; altında yatay kayan haplar.
- Sahne genişliği 720 pikselin altındaysa bölümler tek sütuna dizilir. Koltuklar okunabilir genişlikte yeni satıra geçer.

- Yan sütunun listeleri odaların altına iner. Kart **tam ekran katman** olur (`position:fixed; inset:0`), kapat düğmesi 36 px, Esc / geri kapatır.
- Sohbette yazı alanı altta sabit; klavye açılınca `visualViewport` yüksekliğine göre katman boyu ayarlanır.

## 3. Ofis sahnesi

Her dolu bölüm bir oda alır. Oda ve koltuk sırası canlı verideki `bolumler[].kisiler` sırasını izler. Her koltuk portre veya baş harfleri, adı ve yazılı durumu gösteren bir düğmedir. Yöneticinin adının yanında baklava imi vardır. Koltuğa basınca aynı kişinin kartı açılır.

Çalışan, seni bekleyen ve koşusu düşen kişilerde görev etiketi görünür. Çalışan kişinin süresi ilerler. Açık soru ve düşen koşu ayrıca çalışan kişinin durum satırında `?` ve `!` ile, düğmenin erişilebilir adında ise açık metinle belirtilir. Biten işin numarası dört saniye onay imiyle görünür. Ağ çizgileri bu üç durumu ve seçili kişiyi odaya bağlar.

## 4. Şema ve liste görünümleri

- **Şema:** `amir` alanından kurulan ağaç (genel müdür → yöneticiler; yönetici → uzmanlar). Masaüstünde ilk iki düzey yatay, uzmanlar
  yöneticinin altında dikey; telefonda tümü girintili dikey ağaç. Düğüm: portre (durum halkası), ad, `durum · görev`. Tıklayınca aynı kart açılır.
  Çizgiler CSS kenarlığıdır (SVG / JS ölçümü yok).
- **Liste:** erişilebilir ve yoğun tablo (ajan, durum, iş, model, bölüm, bugün n/sınır); ekran okuyucu ve çok dar ekran için asıl görünüm.

## 5. Ajan kartı ve sohbet

Başlık: portre (64 px), ad, unvan, bölüm · amiri, durum hapı, kapat. Sekmeler: **Durum** | **Sohbet**.

- **Durum:** iş kutusu (görev bağlantısı → Engine, başlık, adım, süre) · üç ölçü (bugün koşu n/sınır + çubuk, %80 üstü amber; token; soru sayısı) ·
  model ve havuz · "Sana açık sorular" (amber kutular; karar Onaylar penceresinde / Slack kartında verilir, burada yalnız gösterilir) ·
  "Son görevler" tablosu (görev no, başlık, süre · token; sonuç noktası: yeşil tamam, kırmızı düştü, cyan sürüyor) · "Bugünkü koşular" (düşenin nedeni).
- **Sohbet:** balonlar (sahip sağda cyan tonlu, ajan solda), saat, `yaziyor` iken "Ceyda yazıyor…". Yazı alanı: 2000 karakter sayacı, Enter gönderir,
  Shift+Enter satır. Gönder basılınca balon hemen "gönderiliyor" olarak eklenir; yanıt `mesaj.id` ile kesinleşir. Boş sohbette uyarı:
  "İlk iletin ajanı uyandırır (bir koşu harcar)". `429` → "biraz yavaş" satırı, metin alanda kalır. `kirpildi: true` iletide "devamı Engine'de" bağlantısı.
- Sohbet, Engine arayüzünüzdeki "Chat with <ajan>" konuşmasıyla AYNI konudur (Engine kullanıcı + ajan başına tek sohbet tutar); `/new` yazmak
  Engine'de oturumu sıfırlar (kartta küçük not olarak söylenir).
- Bütün metinler `textContent` ile basılır (`baslik`, `adim`, `soru`, `not`, `metin` VERİDİR; HTML / Markdown yorumlanmaz, bağlantıya çevrilmez).

## 6. Yoklama ve canlandırma bütçesi

Ortak, Engine'in olay akışına abone değildir; bu yüzden sayfa **kısa yoklama** yapar. Sunucu önbelleği 5 sn olduğu için daha sık sormak boşunadır.

| Ne | Uç | Sıklık |
|---|---|---|
| ilk açılış, `sifirla`, `yenile` olayı, sekme yeniden görünür olunca | `GET /api/ortak/ofis` | gerektiğinde |
| olaylar + özet | `GET /api/ortak/ofis/akis?sonra=<imlec>` | 5 sn |
| güvenlik ağı (olay kaçtıysa) | `GET /api/ortak/ofis` | 60 sn |
| kart açıkken | `GET /api/ortak/ofis/ajan/<ad>` | açılışta + 30 sn |
| Sohbet sekmesi açıkken | `POST /api/ortak/ofis/ajan/<ad>/mesajlar` | `yaziyor` iken 3 sn, değilken 6 sn |

- `document.hidden` iken HİÇ yoklama yapılmaz; görünür olunca önce tam görüntü okunur. Art arda 3 hata → aralık 15 sn, sonra 30 sn; ilk başarıda 5 sn'ye döner.
- Süre sayaçları (`12 dk`) istemcide `basladi`'dan hesaplanır, saniyede bir yalnız etiket metni güncellenir.

Odaların zemini ve ağ çizgileri ayrı 2B tuvallerde çizilir. İkisi de ekran okuyucudan gizlidir. Bölüm başlıkları, koltuklar ve metinler DOM'dadır. Yerleşim, oda üyeleri veya kullanılabilir en değişince yeniden kurulur ve klavye odağı aynı kişiye döner. Tema değişince zemin yeniden boyanır.

Hareketli noktalar en çok sekiz çalışan koltukta çizilir. Ağ saniyede en çok 12 kare çizer. Bir olaydan sonraki 1,2 saniye boyunca üst sınır 30 karedir. Kapalı pencere, gizli sekme, diğer görünümler ve telefonda açık kişi kartı çizimi durdurur. Azaltılmış harekette ağ durağandır.

## 7. Görsel varlıklar

Portre HTTPS ile yüklenir. Yükleme hatasında veya 256 pikselden dar görselde baş harfler görünür. Zemin ve ağ için görsel dosya gerekmez. Yedi durum temanın `--d-*` renkleri ve yazılı adlarıyla gösterilir. Başlık ve metin, konsolun Inter yazı ailesini kullanır.

## 8. Erişilebilirlik ve azaltılmış hareket

- Her masa `<button aria-pressed>`; `aria-label` = "Ceyda, Finans Uzmanı. Çalışıyor: ABC-71 başlık". Sekme sırası oda, sonra masa sırası.
- Odalar bölüm adıyla etiketlenmiş `section` öğeleri; kart `aria-live="polite"`; sohbet günlüğü `role="log"`; özet hapları `aria-pressed` düğmeler.
- Yeni "seni bekleyen" ve "düşen" olayları görünmez bir `role="status"` bölgesinde tek cümleyle duyurulur ("Gökhan sana soruyor: ABC-67").
- Dokunma hedefi en az 44 px (koltuk yüksekliği 88 px, liste satırı 48, kapat 36 + boşluk). Odak halkası 2 px `--vurgu`.
- Karşıtlık: metin `--metin` / `--metin-2` (Night üstünde 17:1 / 7,6:1); durum bilgisi renk + biçim + yazı.
- `prefers-reduced-motion: reduce`: bütün canlandırma ve geçişler kapanır; durum yazısı güncellenir; süre sayaçları dakikada bir güncellenir.

## 9. Boş ve hata durumları

| Durum | Görünüş |
|---|---|
| kimse çalışmıyor | sahne sakin (bütün ekranlar kapalı); yan sütunda "Şu an çalışan yok. Bekleyen iş olan ajanlar uyandığında burada görünür." |
| `engine.durum = "bayat"` | üst şeritte amber hap "Engine yanıt vermiyor · son bilgi SS:DD"; sahne son bilinen hâliyle, canlı noktası gri |
| `engine.durum = "hata"` / `"kapali"` | bütün masalar `bilinmiyor`; sahnenin üstünde tek satır açıklama + "Yeniden dene"; sohbet sekmesi kapalı |
| vekil 502 / ağ yok | son görüntü kalır, canlı noktası kırmızı + "bağlantı yok, yeniden deneniyor" |
| `akis` → `sifirla: true` | sessizce tam görüntü okunur (servis yeniden başlamış ya da olaylar bellekten düşmüş) |
| sohbet yok | "… ile henüz konuşma yok" + ilk iletinin bir koşu harcadığı notu |
| ileti gönderilemedi | balon kırmızı çerçeve + "yeniden dene"; metin kaybolmaz |
| ajan duraklatılmış / koşu sınırı dolu | sohbet sekmesinde uyarı: "Ceyda bugün 40/40 koşu yaptı; iletin yarın işlenir" (kişi satırındaki `bugun` ve `not` alanlarından) |

## 10. Panel uçları

Panel, Ortak'ın ofis uçlarına vekillik eder; belirteç panelde kalır. Ofis `ortak` kümesini ister.

| Panel ucu | Kapı | Ne döner |
|---|---|---|
| `GET /api/ortak/ofis` | aynı kaynak | Bütün görüntü. Ortak 5 saniye önbellekler, panelde ek önbellek yoktur |
| `GET /api/ortak/ofis/akis?sonra=<imleç>` | aynı kaynak | Son olaylar ve özet |
| `GET /api/ortak/ofis/ajan/{ad}` | aynı kaynak | Ajan kartı |
| `POST /api/ortak/ofis/ajan/{ad}/mesajlar` | kimliği doğrulanmış tarayıcı | Sohbet. İçerik özel olduğu için okuma da yazmayla aynı kapıdan geçer |
| `POST /api/ortak/ofis/ajan/{ad}/mesaj` | kimliği doğrulanmış tarayıcı | İletiyi gönderir (en çok 2000 karakter). 409 ve 429 olduğu gibi iletilir |

- Masa penceresi bu uçlara giremez.
- Maestro'nun kendi oturumu `/api/ortak/` yollarına giremez.

## 11. Kararlar ve sınırlar

- **Tek sohbet:** konsoldaki sohbet Engine'deki ajan sohbetinin aynısıdır. Ayrı bir konu açmak iki yerde iki geçmiş doğururdu.
- **Her ileti bir koşu harcar** ve ajanın günlük sınırından düşer. İleti sınırı Ortak'tadır.
- **Hesap adı yoktur:** Engine, koşuya hangi havuz üyesinin hizmet verdiğini bildirmez. Yalnız havuzun adı görünür.
- **E-posta adresleri maskelenir;** kurum içi alan adları Ortak'ın ayarındadır.
- **Telefonda ve bilgisayarda aynı 2B sahne açılır.** Şema ve Liste ayrı görünümlerdir.
