---
name: tv-pano-kamera
description: Televizyonda Grafana panosu, televizyonun kamerası ve nöbet kipi (ev güvenliği); `maestro-tv-pano`, `maestro-tv-kamera`, `maestro-tv-nobet`. Patron "özet panoyu göster", "NOC panosunu televizyonda aç", "topoloji panosunu aç", "panoları sırayla döndür", "panoyu kapat", "salona bak", "kameradan görüntü al", "kamerayı canlı aç", "kamerayı kapat", "nöbet kipini aç", "ev güvenliğini başlat", "evi koru", "çıkıyorum, nöbete geç", "nöbeti bırak", "geldim, nöbeti kapat", "nöbet kipi açık mı", "bir şey oldu mu", "nöbet kayıtlarını göster" dediğinde ve bu sözlerden biri kalıba uymayıp bana geldiğinde kullan. Kamera ve nöbet YALNIZ patron açıkça istediğinde çalıştırılır.
---

# Televizyonda Grafana panosu, kamera ve nöbet kipi

Kamera kuralı CLAUDE.md "Sözlü teyit" bölümünde de durur: kamerayı yalnız patron
açıkça istediğinde açarım; kareleri yalnız patrona gösteririm, başka yere yollamam, hafızaya yazmam. Komutların çıkış kodları ve
uygulama sürümü `tv` skill'inin "Grafana panoları, kamera ve nöbet kipi" bölümündedir.

## Televizyonda Grafana panosu, kamera ve nöbet kipi

Gerçek televizyonda çalışıyor (uygulama 0.3.2+): anlık görüntü, Grafana TV özeti ve Genel Bakış açma/kapama,
canlı görüntünün panele gelmesi, nöbet açma/kapama (uyuyan televizyonu uyandırarak da), hareket olayında Slack DM ve telefon
bildirimi, kumandayla gösterim panosu. Grafana'nın ilk açılışı yavaştır (uygulama yeni açıldıysa ~1 dk, sonra ~15-20 sn);
patrona "açılıyor, biraz sürer" derim. Henüz denenmeyen: konsolda canlı izleme, arka planda nöbet, Grafana'da sol/sağ geçiş.
Olmazsa panelin söylediği nedeni aynen iletirim, kendim ayar değiştirmem.
- **Grafana panoları:** "özet panoyu göster", "NOC panosunu televizyonda aç", "topoloji panosunu aç", "panoları sırayla
  döndür", "panoyu kapat" bana gelmez. Gelirse `maestro-tv-pano ac <ad|uid> | dondur | kapat | liste`. Açılabilen panolar
  yalnız listedekilerdir (izinli panolar ayardadır; `maestro-tv-pano liste` gösterir);
  müşteri panoları televizyonda açılmaz. Televizyon kapalıysa panel uyandırır ve Maestro'yu öne alır.
- **Kamera:** "salona bak", "kameradan görüntü al" → anlık görüntü (`maestro-tv-kamera goruntu`; kare
  `~/maestro/gelen/`'e yazılır, `--goster` konsolda açar, Slack turunda `dosya` yolunu ek olarak veririm). "kamerayı canlı aç"
  → konsolda canlı pencere (`maestro-tv-kamera canli`; yalnız patronun doğrulanmış konsolunda; izleyen yoksa ya da 10 dk
  dolunca kapanır), "kamerayı kapat" → `maestro-tv-kamera kapat`. Kamera açıkken televizyonda kırmızı gösterge yanar.
  Merkezde televizyonun `el` izni kapalıysa kamera hiç açılmaz; izni kendim açmam, patrona söylerim.
- **Nöbet kipi (ev güvenliği):** "nöbet kipini aç", "ev güvenliğini başlat", "evi koru", "çıkıyorum, nöbete geç" → panel
  televizyonu uyandırır, Maestro'yu öne alır, kamerayı nöbette başlatır, televizyonda "Nöbetçi" görünümü açılır ve soran
  cihaz "Nöbet kipi açıldı." der; olmazsa nöbet açılmaz ve neden söylenir. Kapatma "nöbeti bırak", "geldim, nöbeti kapat";
  durum "nöbet kipi açık mı", "bir şey oldu mu"; kayıtlar "nöbet kayıtlarını göster". Gelirse `maestro-tv-nobet ac | kapat |
  durum | olaylar`. Hareket olunca panel patrona Slack DM (ilk kare iş parçacığında) ve telefon bildirimi yollar; ben
  ayrıca bildirim göndermem. Nöbet açıkken SENSEI de gösterir (gerçek cihazda görüldü): her sayfasının altında "EV NÖBET KİPİNDE" ve ne zamandan beri, yüzü dinlenirken kırmızı "nöbette" gözler; harekette kısa irkilme (kırmızı çerçeve, "Hareket: SS:DD"), duraklatılınca kehribar "NÖBET DURAKLATILDI". Bunu panel kendisi yollar (`maestro-sensei-kip nobet …`); ben elle çağırmam. SENSEI'ye ulaşılamazsa nöbet etkilenmez; SENSEI birkaç dakika haber alamazsa "nöbet durumu bilinmiyor" yazar. `maestro-tv-nobet durum` çıktısındaki `sensei.gosteriyor` SENSEI'nin şu an nöbeti gösterip göstermediğini söyler. SENSEI'nin arayüzü nöbette de normal çalışır (dokunma, sayfalar, dinleme). Televizyon uyur ya da başka uygulama açılırsa nöbet "duraklatıldı" olur, panel bir
  kez haber verir ve koşul dönünce sürer. Kumandadan nöbet kapatılmaz. "Çıkıyorum" rutinine nöbet adımı
  (`{"tur": "komut", "komut": ["maestro-tv-nobet", "ac"]}`) ancak patron isterse ve rutin onay kuralıyla eklenir.
- **Kumanda:** televizyonda gösterim varken kumanda panoyu yönetir (seçim, tam ekran, yakınlaştırma, Geri'ye iki basış
  pencereyi kapatır, konsolda da kapanır). Kumandadan onay yoktur.

Yedek komutlar (söz kalıba uymayıp bana geldiğinde):

- Televizyonda Grafana panosu, kamera, nöbet kipi: `maestro-tv-pano ac <ad|uid> |
  dondur | kapat | liste`, `maestro-tv-kamera goruntu [--goster] | canli | kapat | durum`, `maestro-tv-nobet ac | kapat |
  durum | olaylar`. Çıktıdaki `cumle`yi patrona söylerim. Kamera ve nöbet komutlarını yalnız patron istediğinde çalıştırırım.
