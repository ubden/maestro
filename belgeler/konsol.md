# Konsol

Konsol, Maestro'yla konuştuğunuz sayfadır. Aynı sayfa bilgisayarda, telefonda, Windows masa penceresinde ve televizyonda çalışır. Kurulum için [README](../README.tr.md#2-konsolu-açın), telefondan güvenli erişim için [kurulum kılavuzu](kurulum.md).

Kurmadan bakmak için depo kökünde `python sunucu/posta/onizleme_konsol.py` çalıştırın ve <http://127.0.0.1:8765> adresini açın.

## Ekranlar

| Ekran | Ne gösterir | Adres |
|---|---|---|
| Merkez | Hologram ve sohbet | `/` |
| Ajanlar | Bağlı bilgisayarlar, izinleri, televizyonlar, rutinler | `#ajanlar` |
| Görevler | Görev defteri: süren, bekleyen ve biten çok adımlı işler | yan çekmece |
| Onaylar | Ortak'tan gelen kararlar, kurallar, devirler, kullanım (`ortak` kümesi) | `#onaylar` |
| Ofis | Engine ekibinin bölümleri ve kişileri (`engine` kümesi) | `#ofis` |
| Kütüphane | Belgeler, görüntüleyici, medya oynatıcısı | `#kutuphane` |
| Terminal | Pi'nin kabuğu (isteğe bağlı servis) | `/terminal/` |
| Ayarlar | Ses, model, izinler, bağlantılar, bildirimler, cihazlar, kurulum | dişli simgesi |

Telefonda Merkez, Ajanlar, Görevler, Ofis ve Kütüphane alt çubuktadır. Yazarken ya da bir çekmece açıkken çubuk kaybolur. İşlemci, bellek, disk ve sıcaklık Sistem panelindedir. Escape açık çekmeceyi kapatır.

Tarayıcınız uygulama kurmayı destekliyorsa konsolu ana ekrana ekleyin; bildirimleri Ayarlar → Bildirimler'den açın. Bildirimdeki Onayla ve Reddet düğmeleri de çalışır.

## Konuşma

- Yazın ve Enter'a basın; yeni satır için Shift+Enter kullanın. Artı düğmesi dosya, fotoğraf ya da Kütüphane belgesi ekler.
- Mikrofon düğmesi konuşma kipini açar. Uyandırma servisi kuruluysa "Maestro" diye seslenin.
- Telefonda ve tablette konuşma bas konuştur: "Basılı tutup konuşun" düğmesini basılı tutun, bırakınca sözünüz gönderilir. Yukarı kaydırıp bırakmak iptal eder. Araya arama girerse söz yazı kutusuna düşer. Bilgisayar gibi sürekli dinlemesi için Ayarlar > Ses ve dinleme > Bas konuş kutusunu kapatın.
- Telefonda Enter yeni satıra geçer; ok düğmesi gönderir.
- Maestro çalışırken yazdığınız söz sıraya girer. Sıradaki sözü balonundaki çarpıyla iptal edin.
- **Durdur** düğmesi süren işi keser, sesi susturur, bekleyen onay kartlarını iptal eder ve konsoldan sıraya giren sözleri düşürür. Slack'ten gelen işlere ve rutinlere dokunmaz.
- Geçmiş düğmesi eski sohbetleri açar; gizli görünen alanlar orada maskelenir.

## Onay kartı

İzin listesinde olmayan her araç çağrısı sohbette bir kart açar. Kartta çalışacak komutun kendisi yazar.

- **Onayla** işi başlatır, **Reddet** Maestro'ya "hayır" der. Beş dakika yanıtlanmayan kart reddedilir.
- Salt okunur olduğu kanıtlanan komutlar kartsız geçer.
- `slack` kümesi açıksa kart Slack'teki özel iletinize de gelir.
- Masa penceresinde ve televizyonda onay kuralı daha dardır: [masa tasarımı](../ajan/MASA-TASARIM.md#onay-kuralı).

Kararınızı kartın açıklamasına değil, komutun kendisine bakarak verin. Kapının neyi durdurup neyi durdurmadığı: [güvenlik modeli](guvenlik-modeli.md#onay-kapısı).

### Öteki kartlar

| Kart | Ne sorar | Sonucu |
|---|---|---|
| Posta önizlemesi | Metin, gönderen, tam alıcı adresi, ekler | Gönder yalnız gördüğünüz metni gönderir. Metin değişirse yeni önizleme çıkar |
| Seçim | 2-4 seçenekli soru | Yanıtınız Maestro'ya düz söz olarak döner |
| Bekleme | Sizin yapacağınız iş | "Tamamladım" dediğinizde Maestro sürdürür |
| Taslak | Üstünde çalışılan e-posta | Göndermez; yalnız düzeltme ister |
| Devir | Engine'in Maestro'ya bıraktığı iş | "Şimdi başlat" ya da "Bırak" |

Seçim, bekleme ve taslak kartlarını Maestro `maestro-kart` ile açar. Bunlar onay kartının ve postadaki Gönder'in yerini tutmaz.

## Otomatik onay

Otomatik onay kapalı gelir. Açtığınızda süre seçersiniz: 30 dakika, 2 saat, 6 saat ya da 12 saat. Açıkken konsol kırmızıya döner; süre dolunca kendiliğinden kapanır.

| İş | Varsayılan kapsam | `MAESTRO_OTO_KAPSAM=genis` |
|---|---|---|
| Gündelik komut, ajanda iş | geçer | geçer |
| `sudo`, kasa ve API yazmaları, git ve GitHub yazmaları, silme, televizyona uygulama kurma, reklam ve bulut hesaplarında değişiklik | sorulur | geçer |
| Başkasına giden ileti ve yayın | sorulur | sorulur |
| Maestro'nun talimatı ve becerileri | sorulur | sorulur |
| Onay kapısının kendisi, anahtarlar, eşleştirme ve ajan izinleri | sorulur | sorulur |

Kapsamı değiştirmek için `/etc/maestro/ops.env` dosyasını düzenlemeniz gerekir; konsoldan ve Maestro'dan değişmez. Geniş kapsamda, siz ekran başında değilken de sorulmasını istiyorsanız `MAESTRO_OTO_UZAKTA=sor` yazın.

## Yanıtın biçimi

Maestro Markdown yazar. Bunun yanında şu bloklar çizilir; hiçbiri bir işi başlatmaz ve seslendirilmez:

| Blok | Görünüm |
|---|---|
| `sema` | Mermaid şeması |
| `kartlar` | Yan yana bilgi kartları |
| `cubuk` | Çubuk grafik |
| `baglantilar`, `kaynaklar` | Bağlantı ve kaynak listesi |
| `adimlar`, `ilerleme`, `durum` | Adım listesi, ilerleme çubuğu, durum satırı |
| `oneri` | Yanıtın altında en çok üç öneri |

`> [!not]`, `uyarı`, `ipucu`, `önemli` ve `ayrıntı` kutuları da desteklenir. Tasarım: [`tasarim/etkilesim/kartlar.md`](tasarim/etkilesim/kartlar.md).

**Çipler.** Kapanan yanıtta telefon numarası, e-posta adresi, komut bloğu ve bağlantı için çipler çıkar ("Şurada çalıştır…", "Pencerede göster"). Çip ve öneri yalnız yazı kutusunu doldurur; göndermek size kalır.

## Görev defteri

Üç adımı aşan, bu turda bitmeyecek ya da sizden bir şey bekleyen iş deftere yazılır. Maestro defteri `maestro-gorev` ile yürütür; siz Görevler çekmecesinden izlersiniz.

- Bir görevde en çok 20 adım olur.
- "Bitti" kendiliğinden yazılmaz. Engine'in bitirdiği iş "inceleme"ye düşer.
- 24 saat ilerlemeyen göreve rozet konur, 72 saatte görev durdurulur. Sizi bekleyen görev durdurulmaz.
- **Bekleyenler** şeridi sizden beklenen her şeyi toplar: onay kartı, posta önizlemesi, Ortak kararı, devir, görev girdisi.

Tasarım: [`tasarim/etkilesim/gorevler.md`](tasarim/etkilesim/gorevler.md).

## Onaylar penceresi

`ortak` kümesi açıkken beş sekmesi vardır: Bekleyen onaylar, Oto onaylılar, Yollar, Devirler, Kullanım. Posta kartında "Şimdi gönder" yerine tarih ve saat seçebilirsiniz; Ortak o dakikada gönderir, göndermeden önce iptal edebilirsiniz ([tasarım](tasarim/zamanli-posta-onayi.md)).

### Devirler

Engine ajanının Maestro'ya bıraktığı iş burada görünür. Varsayılanda siz başlatırsınız. `MAESTRO_DEVIR_TUR=1` ile kendiliğinden, ayrı ve kısıtlı bir oturumda başlar:

- Yalnız okuma araçları ve panelin izin listesindeki komutlar çalışır; kart çıkmaz, listede olmayan reddedilir.
- Günde 10 devir (`MAESTRO_DEVIR_GUNLUK`), aynı anda bir oturum, iş başına en az 30 dakika arayla iki deneme, oturum başına 10 dakika.

## Hologram ve parti

Sahnedeki hologram Maestro'nun gerçek durumunu gösterir: boşta, dinliyor, düşünüyor, konuşuyor, onay bekliyor. Kare hızı düşerse kalitesini kendisi indirir. Parti kipi (`maestro-parti ac | kapat`) `~/maestro/muzik/parti/` altındaki parçaları çalar.

## Model ve kullanım

Ayarlar → Model ve API yedeği, sohbet modelini ve abonelik kullanımınızı gösterir. Abonelik sınırı dolunca kendi Anthropic API anahtarınızla sürdürmek isterseniz: [API yedeği](api-yedegi.md).

Öteki ayarlar ve kaynakları: [ayarlar](ayarlar.md). Ayarlar → Hakkında kurulu sürümü yazar.
