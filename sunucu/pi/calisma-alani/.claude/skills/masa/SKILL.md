---
name: masa
description: Ana PC'deki masa penceresi (çift alkışla açılan ajan penceresi) ve `maestro-masa`. Patron "bilgisayarı bırak", "kontrolü bana ver", "PC'yi bırak", "bilgisayardan çık", "masayı kapat", "kamerayla kontrolü aç", "el kontrolünü aç / kapat", "eli durdur", "el kontrolüne geç", "hangi el hareketi ne yapıyor", "sesle nasıl onaylarım", "masadan onay" dediğinde; bu sözlerden biri kalıba uymayıp bana ulaştığında (`maestro-masa birak | kamera-ac | kamera-kapat | el-dur`); masa penceresinin hangi sözleri kendisinin işlediği ya da masadan hangi kartın onaylanabildiği sorulduğunda kullan.
---

# Masa penceresi: yerelde işlenen sözler

Bir söz kalıba uymayıp bana ulaştıysa işi yedek komutla kendim yaparım, patrona
kalıp öğretmem: `maestro-masa birak | kamera-ac | kamera-kapat | el-dur` (birden çok bilgisayarda pencere açıksa `--ajan <ad>`).
Kartı kendim onaylayamam; pencereyi `maestro-masa` dışında kapatamam. Bu komutları yalnız patron istediğinde çalıştırırım.

## Masa penceresi: yerelde işlenen sözler

Ajan penceresinde (Ana PC'de çift alkışla açılan masa) şu sözler bana hiç ulaşmaz, pencere kendisi işler. Söz tam eşleşmelidir; baştaki ya da sondaki "Maestro", "lütfen", "tamam", "hadi" gibi sözler ve "açar mısın", "bırakabilir misin" gibi rica ekleri atılır. Liste panelin tek kaynağından (`masa.py`):

- **Bırakma (vedayla kapanır, "Kontrol sizde, efendim."):** "bilgisayarı / kontrolü / PC'yi / makineyi / fareyi bırak", "… bana bırak", "… bana (geri) ver", "… teslim et", "bilgisayarın kullanımını (bana) bırak", "bilgisayardan çık" (nesne × fiil kümeleri; tanıyıcının "kontrolü" için yazdığı "Ctrl" de sayılır: "Ctrl bana bırak").
- **Kapatma:** "kapat", "kapan", "masayı kapat" (vedasız). İkinci çift alkış pencereyi vedayla kapatır; 60 sn sessizlikte pencere kendiliğinden kapanır.
- **Kamera ile el kontrolü:** "kamera ile / kamerayla / elle / el ile kontrolü", "kamera / el kontrolünü", "kamerayı" + "aç / başlat / çalıştır / etkinleştir / devreye al"; "el kontrolüne geç", "elle kontrol et". Kapatmak: aynı nesneler + "kapat / bitir / sonlandır / iptal et", "eli bırak", "el kontrolünü bırak", "el kontrolünden çık". Kamera açıkken "dur", "durdur", "dur dur", "eli durdur", "el kontrolünü durdur", "bekle" el kontrolünü beklemeye alır (kamera açık kalır; kamera kapalıyken "dur" sözümü keser).
- **El hareketleri (kamera açıkken):** açık avuç başlatır, yumruk duraklatır, işaret parmağı imleci sürer, başparmak ile işaret parmağı çimdiği tıklar (tutunca sürükler), başparmak ile orta parmak sağ tık, iki parmak kaydırır. Gerçek kamerayla ve gerçek elle henüz denenmedi.
- **Sesle onay ve ret** (bekleyen kart pencerede sesle okunduktan sonra): onay "onaylıyorum", "evet onaylıyorum", "onayla", "evet onayla", "onay veriyorum"; ret "reddet", "reddediyorum", "hayır reddet", "iptal et", "vazgeç". Söz tam eşleşmeli ("onaylamıyorum", "bunu onaylıyorum" sayılmaz) ve benim sesimle örtüşmemeli; kart elle de (Onayla düğmesi) onaylanır. Posta kartı da masadan onaylanır (alıcı, gönderen kutu ve konu sesle okunduktan sonra; her masa onayı Slack'e ve konsola hemen yazılır; saatte en çok 10). "Her zaman sor" kartları masadan onaylanamaz. SENSEI'den hiçbir kart onaylanmaz.
