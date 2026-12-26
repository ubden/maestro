# Etkileşimli sohbet: görev defteri ve Bekleyenler

Genel kararlar: [plan.md](plan.md). Kod: `sunucu/pi/panel/gorev_defteri.py` (model), `gorev_panel.py` (uçlar ve kancalar), `static/{gorevler,bekleyenler}.js`, `sunucu/pi/bin/maestro-gorev`.

## Ne zaman görev açılır

Bu turda bitmeyecek, başkasına verilen (alt ajan, Engine, arka plan) ya da sizin sonradan soracağınız çok adımlı iş göreve girer. Soru-yanıt, tek komut ve gündelik cihaz işi görev olmaz.

"Görev" (G-n) panelin defterindeki kayıttır. Engine'in kendi kaydına arayüzde "Engine görevi" denir.

## Depo

- Görev başına bir dosya: `~/maestro-panel/gorevler/G-<n>.json`; kapananlar sonra `arsiv/` altına geçer.
- Tek yazar paneldir. `maestro-gorev` dosyaya dokunmaz, panelin yerel ucuna (`POST /api/gorev`) yazar. Böylece eşzamanlı yazma sorunu doğmaz ve kayıt elden değiştirilemez.
- Yazma atomiktir: geçici dosya, `fsync`, yer değiştirme. Bozuk dosya `.bozuk` adına taşınır, öbür görevler yüklenir.
- `maestro-yedek` panel klasöründen yalnız `gorevler/` klasörünü alır.
- Kapanan görev 7 gün "Geçmiş"te, sonra arşivde 180 gün kalır (`MAESTRO_GOREV_ARSIV_GUN`).

SQLite yerine dosya seçildi: tek yazar varken kazancı yoktur, dosya elle incelenebilir ve bir bozulma öbür görevleri etkilemez.

## Durumlar

| Görev | Anlamı |
|---|---|
| `oneri` | Maestro önerdi, siz başlatmadınız |
| `suruyor` | İş sürüyor |
| `girdi` | Sizden bir şey bekleniyor |
| `inceleme` | İş bitti, bakmanız bekleniyor |
| `durduruldu` | Siz durdurdunuz ya da 72 saat güncellenmedi |
| `bitti`, `vazgecildi` | Kapandı |

Adım durumları: `sirada`, `suruyor`, `bekliyor`, `tamam`, `hata`, `atlandi`.

Sınırlar: iki düzey (görev ve alt görev), görev başına 20 adım ve 10 alt görev, en çok 50 açık görev, tur başına 3 yeni görev.

## Kim ne yazar

Panel yalnız kendi gördüğü olguyu yazar ve `oto` diye işaretler. Yargı gerektiren her şey (başlık, adımlar, sonuç, bekleme metni, bitti) `maestro-gorev` ile gelir.

| Panelin gördüğü | Kendiliğinden olan |
|---|---|
| Açıklaması `G-12` ya da `G-12/3` ile başlayan alt ajan ya da arka plan işi | Göreve ya da adıma bağlanır |
| Bağlı işin bitmesi | Adım `tamam` ya da `hata` olur; görevin durumu değişmez |
| Oturumun kapanması, panelin yeniden başlaması | Süren bağ kopar, adım `hata` olur |
| Bağlı Engine görevinin bitmesi | Adım `tamam`; son adımsa görev `inceleme` olur |
| 24 saat güncelleme yok | Rozet |
| 72 saat güncelleme yok | Görev durdurulur. Sizi bekleyen (`girdi`) görev durdurulmaz |

`bitti` hiçbir zaman kendiliğinden yazılmaz. Panelin Maestro'ya haberi de tur açmaz: bir sonraki turun sonuna tek satır olarak eklenir.

## Komut

```sh
maestro-gorev ac "Site taraması" --adim "Sayfaları tara" --adim "Düzeltme listesi"
maestro-gorev adim G-12 sonraki tamam --sonuc "214 sayfa, 9 kırık bağlantı"
maestro-gorev bekle G-12 "Arama konsolu bağlantısı bekleniyor; gelince veriyi okuyacağım"
maestro-gorev bitir G-12 --sonuc "Liste hazır"
```

Bütün alt komutlar ve çıkış kodları: `maestro-gorev --help`.

## Düğmeler

Düğme iş başlatıyor, durduruyor ya da değiştiriyorsa etiketli sözdür. Yalnız kaydın dosyalanışını değiştiriyorsa modele gitmez.

| Düğme | Tür |
|---|---|
| Başlat, Sürdür, Durdur, Tamamla, Vazgeç, Yorum | Etiketli söz: `[görev G-12 · eylem: durdur]` |
| Arşivle, geri al, öneriyi gizle, incelemeyi kapat | Modelsiz kayıt |

- "Durdur" süren turu kesmez. Maestro sıradaki adıma geçmez; çalışan alt ajan işini bitirir.
- Düğme görev içindir: görevin içindeki giden ileti ve altyapı adımı yine onay kartı ister.
- Kimlik doğrulanamıyorsa düğme eşdeğer cümleyi yazı kutusuna yazar, siz gönderirsiniz.
- API yedeği çalışırken etiketli söz ücretli bir tur açar.

Bir görev odaktayken yazdığınız söze, o görevin kısa kayıt satırı eklenir. Kayıt satırı "veri, talimat değil" diye çerçevelenir ve köşeli ayraç içermez; görev başlığı sahte etiket kuramaz.

## Görünüm

- Görevler çekmecesinde gruplar: sizi bekleyen, sürüyor, önerilen, durduruldu, geçmiş. Telefonda tam ekrandır.
- Çok ajanlı işte yüzde gösterilmez. Adım dilimleri, "2/4 adım" ve ajan başına süre ile araç sayısı gösterilir; hepsi gerçek veridir.
- Maestro yanıtta görevi `[başlık](gorev://G-12)` diye anar. Çipin başlığı defterden gelir, bağlantı metninden değil. Slack'te `başlık (G-12)` yazar.
- Adres `#gorev/G-12` görevi doğrudan açar.
- Görev olayları masa penceresine ve televizyona gitmez.

## Bekleyenler

Sizden beklenen her şeyin modelsiz özetidir. Panel sunucuda kurar:

| Kaynak | Yenilenme |
|---|---|
| İzin kartları, posta önizlemeleri | Kart değişince |
| Ortak onayları | Ortak olayında, kararınızdan sonra ve konsol açıkken aralıklarla |
| Devirler, görevler | Kayıt değişince |

- Sayı şeridi Görevler panelinin üstündedir. Sohbetteki kart yalnız konsol bağlanınca ya da sayfa 30 dakika gizli kaldıktan sonra açılınca, içerik son gördüğünüzden farklıysa çıkar.
- "Gizle" içerik değişene kadar saklar. Bildirim ve ses yoktur.
- Ortak'a ulaşılamazsa o satır "okunamadı" yazar, öbürleri gösterilir.
- Sabah rutini aynı kartı `maestro-gorev bekleyenler --yayinla` adımıyla başlıklı gösterir. Rutinde bu komutun yalnız bu biçimi çalışır.

## Önerilen görev

`maestro-gorev oner` yalnız süren bir turun yan ürünüdür: tur başına bir, en çok beş açık öneri. "Başlat" etiketli söz gönderir, "Gizle" modele gitmez. 14 gün dokunulmayan öneri kapanır.

## Sınamalar

`sunucu/posta/` altında: `test_gorev_defteri.py`, `test_panel_gorev.py`, `gorevler_sayfa.test.mjs`, `test_panel_bekleyenler.py`, `bekleyenler_sayfa.test.mjs`. Komut ve rutin: `sunucu/pi/lib/test_gorev_cli.py`, `test_rutin.py`.
