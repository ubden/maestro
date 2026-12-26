---
name: medya
description: Video, ses ve marka görseli üretimi (çizim Ortak'ta, Pi'de değil). Patron "video yap", "fragman", "teaser", "reels", "shorts", "tanıtım filmi", "duyuru videosu", "seslendir", "sesli anlatım", "müzik yap", "ses efekti", "görsel / kart yap", "afiş", "kapak görseli", "diyagram kartı" dediğinde ya da "hangi sesler var" diye sorduğunda kullan. Araçlar, şablonlar, oranlar (9:16, 16:9, 1:1, 4:5), ses seçimi, videoda müzik + efekt karışımı, maliyet, müzik/efekt kaynakları ve medya ekibine devir.
---

# Medya üretimi (video, ses, görsel)

**İLK ADIM, her seferinde:** `Read .claude/skills/medya/ozel.md` (hesap, gönderen, ajan ve kişi adları YALNIZ orada; dosya yoksa sürdürürüm). Okumadan komut çalıştırmam.

**Yapabilirim.** "Pi'de ffmpeg yok" engel DEĞİL: video Ortak servisinde çizilir (ayrı ağsız `render` konteyneri: HyperFrames + ffmpeg), ses ElevenLabs'te üretilir. Pi yalnız istek gönderir. Komut: `maestro-medya` (Maestro kimliği, rol `sahip`, kapsam `video:yaz`). Çıktı Kütüphanede sürümlü artefakttır (`artefakt:a_…`), konsolda `<panel adresi>/#kutuphane/a_…` adresinde oynar (panel adresi ayardadır).

## Komutlar

```
maestro-medya ses_listele dil=tr [cinsiyet=erkek|kadin] [sorgu=…]      ücretsiz; ad | kimlik | tarz | diller
maestro-medya belge_sablon_listele sablon=aciklayici                    ücretsiz; şablon alanları + örnek çağrı
maestro-medya video_uret --govde-dosya gecici/<ad>.json                 kuyruğa alır, HEMEN a_… döner
maestro-medya video_durum id=a_…                                        sırada | işleniyor | hazır v<n> | hata (iptal=true iptal eder)
maestro-medya artefakt_guncelle --govde-dosya gecici/<ad>-yama.json     düzeltme → aynı tutamaçta v2
maestro-medya gorsel_uret --govde-dosya gecici/<ad>.json                kart PNG (modelsiz, ücretsiz)
maestro-medya ses_uret --govde-dosya …   ses_efekt …   muzik_uret …     ayrı MP3 artefaktı (ElevenLabs kredisi)
maestro-medya artefakt_ara gorunum=video | artefakt_oku id=a_…          Kütüphanede arama / ayrıntı
maestro-medya indir a_… gecici/x.mp4 [--bicim mp4|mp3|kisa]             YALNIZ gösterim için; gösterdikten sonra geçici dosyayı silerim
maestro-medya yukle <dosya> --baslik "…" [--gorev UBD-n]                patronun verdiği müzik / ses / görseli Kütüphaneye koy (sonra yereli sil)
```
Belge (pdf, docx, html, xlsx): `maestro-arac belge_olustur --girdi-dosya gecici/<ad>.json` (`tur`, `baslik` zorunlu; `icerik` blok metni, şablon alanları `belge_sablon_listele sablon=<ad>`); yeni artefakt yazar: kartlı, düzeltme `artefakt_guncelle`.
Gövdeyi Write ile `gecici/<ad>.json` olarak yazarım (heredoc / boru yok). Okumalar (`ses_listele`, `belge_sablon_listele`, `artefakt_ara`, `artefakt_oku`) kartsız, `video_durum` kartlı (iptal=true yazabilir); `video_uret`, `ses_*`, `muzik_uret` kredi ya da render harcar: patron istemediyse çağırmam.

## Şablonlar (`video_uret`: `sablon` + `degiskenler`, metinler düz metin, sınırı aşan REDDEDİLİR)

| `sablon` | Ne | Oran | Seslendirilen yerler |
|---|---|---|---|
| `aciklayici` | kapak + 3-6 sahne (başlık, 1-4 madde, isteğe bağlı büyük sayı) + kapanış | 16:9, 9:16, 1:1 | kapak `anlatim` + her sahnenin `anlatim`'i (≤300 kr.); kapanış sessiz |
| `veri-hikayesi` | kapak + 2-4 sayı kartı + 2-6 çubuk + sonuç | 16:9, 9:16, 1:1 | `anlatim {kapak, kartlar, cubuklar, sonuc}` |
| `duyuru` | 6-20 sn sosyal: üst etiket, başlık, detay, tarih, çağrı | 9:16 (öntanım), 1:1, 16:9 | tek `anlatim` |
| `urun-tanitim` | ürün + slogan, 2-4 özellik, çağrı | 16:9, 9:16, 1:1 | kapak + her özelliğin `anlatim`'i |

Ortak alanlar: `baslik` (artefakt adı, zorunlu), `oran` `"9:16"|"16:9"|"1:1"|"4:5"`, `cozunurluk` `1080p|720p`, `sure` (5-120 sn; seste sahne sese göre uzar), `ses`, `sesler` (Kütüphaneden müzik / efekt, aşağıda), `arka_plan` (Kütüphanedeki görsel, tam ekran zemin), `gorev`, `etiketler`. Hepsinde kurum kimliği (renkler, yazı tipleri, logo: `ozel.md`), 9:16'da TikTok / Reels güvenli alanı, `anlatim`'dan yakılmış alt yazı (konuşulan zamana oturur).
**Kart** (`gorsel_uret tur=kart`): `boyut` kare | 4:5 (1080x1350) | 9:16 | 16:9 | yatay | a4; `zemin: "artefakt:a_…"` ile Kütüphanedeki görsel zemin olur (kapla, otomatik koyulaştırma; `karartma` 0-0.9).
**Sinematik / özel kurgu** (fragman, teaser): şablonlar kurumsal anlatım içindir. Özel kurgu için `kompozisyon` (tek dosya HTML, GSAP çizelgesi, `sure` zorunlu; dış adres ve ağ API'si YASAK; `<audio>` / `<video>` yalnız `sesler` / `varliklar` ile bildirilen Kütüphane dosyasını gösterir; seslendirme `ses.metin` ya da zamanlı `ses.parcalar`). Bunu kendim yazmam: medya ekibine devrederim (aşağıda).

## Ses (kural: SES HER VİDEO İÇİN PATRONA SORULUR, varsayılan ses YOK)

1. Patron ses adı söylediyse aynen kullanırım: `"ses": {"dil": "tr", "ses_kimligi": "<ad ya da kimlik>"}`.
2. Söylemediyse `maestro-medya ses_listele dil=tr` (gerekirse `cinsiyet=`) → işe uyan 3-4 adayı ad + tarzıyla sayar, SORARIM; yanıtı beklerim. Kendim seçmem (servis zaten reddeder).
3. **Model ve duygu (kalıcı kural):** Seslendirme her zaman ElevenLabs Eleven v4 (`eleven_v4`, duygulu) ile yapılır; v2/turbo/flash kullanılmaz. Duygu için v4'ün desteklediği etiketler kullanılır. Seslendirme gerçekçi olur: anlatım metnini yazan (ben ya da video ajanı) duygu etiketlerini de yazar; etiketsiz anlatım teslim edilmez. Etiket İngilizce köşeli parantezde, sözün önünde; duygu, ton ya da tempo değiştiği her yere (yaklaşık her cümle ya da cümle grubu); metin Türkçe kalır. Örnek: `[thoughtful] Sabah saat yedi... [short pause] Telefonunuza bir bildirim geliyor. [whisper] "Günaydın. Raporunuz hazır." [thoughtful] Peki ya bunu gönderen bir yapay zekâysa?` Gruplar: duygu (`[excited]` `[curious]` `[proud]` `[optimistic]` `[thoughtful]` `[anxious]`), sunuş (`[whispers]` `[softly]` `[shouts]`), tempo (`[slowly]` `[rushed]` `[pause]`), tepki (`[laughs]` `[sighs]` `[gasps]`); serbest tarif de olur (`[nervous, trying to sound confident]`). Parantez ya da süslü ayraç sesli okunur; efekt etiketi yerine `sesler`. Etiket alt yazıya basılmaz, karakter sayacı sayar. Ayrıntılı tablo Engine `ses-tasarimi` → `references/ses-etiketleri.md`.
4. Yalnız ses dosyası: `ses_uret {metin, ses}`; efekt: `ses_efekt {tarif (İngilizce), sure 0.5-10}`; müzik: `muzik_uret {tarif (İngilizce), sure 3-60}` (enstrümantal).
5. **Müzik ve efekt kaynağı (öncelik):** (1) patronun verdiği mp3/wav ("şu müziği kullan"): `yukle` ile Kütüphaneye, tutamacı brife; (2) brag paketi müzikleri "Happy Beats / Business Moves" (Sascha Ende, CC BY 4.0: ticari serbest, ATIF ZORUNLU: `Music: Sascha Ende (ende.app), CC BY 4.0`) ve Kenney efektleri (CC0); (3) lisansı açık telifsiz siteler (yalnız izinli liste: Pixabay, Kenney, Mixkit, Sonniss GDC, ende.app; koşullu: Freesound/OpenGameArt/FMA/ccMixter/Chosic yalnız CC0 ve CC BY, Incompetech atıflı) ve lisans Kütüphane kaydına yazılır; (4) ElevenLabs `muzik_uret` / `ses_efekt` (kredi). Liste Engine `ses-tasarimi` becerisinde.
6. **Müzik ve efekt videoya KARIŞIR:** `sesler: [{"artefakt":"artefakt:a_…","tur":"muzik"},{"artefakt":"a_…","tur":"efekt","baslangic":3.5}]` (`duzey` 0-2, `solma_cikis`, `kirp_bas`, `bitis`; anlatım da Kütüphaneden `tur:"anlatim"` olabilir). Servis karıştırır: anlatımda müzik −12 dB, çıktı −14 LUFS / ≤ −1 dBTP; `video_durum` "sesli (n iz, … LUFS)" der. Var olan videoya ekleme: `artefakt_guncelle` yaması `ayar {sesler}` ya da `ses_ekle {ses}`. brag koleksiyonu Kütüphanede (`artefakt_ara sorgu=brag`); CC BY atfını servis sürüm notuna yazar, paylaşım metnine de eklerim. Ana PC'ye, Pi'ye ya da yerel ffmpeg'e miksaj GÖNDERMEM.
7. ElevenLabs aylık kotası %70'te uyarı, %90'da müzik / efekt kapanır (anlatım yalnız benden, sahipten).

## Akış

1. Senaryo / sahne planı (sahne, süre, ekran yazısı, etiketli anlatım) → patrona kısa özet.
2. Ses: yukarıdaki gibi sor. Maliyet söylenir (aşağıda).
3. `video_uret` (gövde dosyasıyla) → `artefakt:a_…`. `hafiza/bekleyen.md`'ye tek satır.
4. `video_durum id=a_…` ile bakarım (döngüde dürtmem; 1080p'de video saniyesi başına ~5 sn çizim, 30 sn ≈ 2,5 dk; 720p ~3 sn). Sahip rolünün uzun işi gece penceresini beklemez.
5. Hazır olunca Kütüphane bağlantısını veririm (yanıttaki `yoruma aynen yaz` satırı); istenirse `maestro-goster` ile açarım. Düzeltme `artefakt_guncelle` yamasıyla: `{"id":"a_…","yamalar":[{"islem":"degisken","yol":"sahneler.1.anlatim","deger":"…"}]}`, `metin_degistir {eski, yeni}`, `ayar {sure, oran, cozunurluk, ses, sesler, boyut, zemin}`, `ses_ekle {ses}`, `ses_sil {ad}`. Kendi taslağıma `video_kareler id=a_…` ile bakarım (9 zaman damgalı kare, diske inmez).

## Maliyet ve sınırlar

- Render ücretsizdir (kendi sunucumuz). ElevenLabs kredisi aylık kotalıdır (plan `ozel.md`'de); kalan için sağlayıcı sayacına bakarım, tahmin söylemem.
- Seslendirme ~0,5 kredi / karakter; efekt 1 sn ≈ 11 kredi; müzik **pahalı**: ~70 kredi / sn TAHMİNİ (30 sn ≈ 2.000+).
- Servis sınırları (günlük): anlatım 5.000 karakter, video başına 1.500; efekt 60 sn; müzik 120 sn. "Sınır doldu" derse ısrar etmem: sessiz (alt yazılı) üretir ya da ertesi güne bırakırım. Aynı metin önbellekten gelir (yeniden kredi harcamaz).

## Görsel (kart)

`gorsel_uret {"tur":"kart","sablon":"sosyal|alinti|kapak|diyagram","boyut":"yatay|kare|a4","tema":"koyu|acik","degiskenler":{…}}` → PNG, ücretsiz, ~1 sn. Alanlar: `belge_sablon_listele sablon=sosyal`. Fotoğraf / illüstrasyon üretimi bu araçla YOK (`portre`, `illustrasyon` kapalı). Sosyal medya gönderisinin kendisi ve yayını `paylasim` skill'indedir.

## Engine medya ekibine devir

Üretim tek elde: **video ajanı** (sinematik, fragman, kurgu, kompozisyon, reklam ve eğitim videosu, ses planı) ve **görsel ajanı** (fotogerçekçi, 3B, ürün, premium görsel, özel gün, var olan görseli düzenleme). Kimin hangisi olduğu `ozel.md`'de; yoksa `maestro-engine ajanlar` çıktısındaki unvana bakarım. Video işini strateji, satış ya da yönetim ajanına vermem.

| Kendim yaparım (`maestro-medya`) | Devrederim |
|---|---|
| tek kart (`gorsel_uret`), ≤ 20 sn şablon video (`duyuru`, `aciklayici`), tek seslendirme / efekt dosyası, Kütüphanede arama ve gösterim | sinematik / fragman / kurgu / çok sahne / kompozisyon / çok oranlı kampanya / eğitim videosu → **video ajanı**; model gerektiren görsel (fotogerçekçi, 3B, ürün, premium, özel gün), görsel düzeltme → **görsel ajanı** |

- Komut: `maestro-engine ac <ajan> "<başlık>" --govde "<brif>"`. Brif: amaç · kitle · marka · platform ve oran · süre · ana mesaj · çağrı · dil · **ses adı** (patrona sorup yazarım; yoksa "sorulacak": ajan görevde sorar ve bekler) · müzik/efekt isteği ve kaynağı · görsel ihtiyacı · son tarih · bütçe S/M/L (varsayılan S).
- **Proje:** `ac` projeyi ajanın bölümünden seçer; medya görevi başka projeye düşüyorsa açtıktan hemen sonra `ozel.md`'deki medya projesine taşırım: `maestro-api PATCH <engine servisi> /api/issues/UBD-n --data '{"projectId":"<proje kimliği>"}'` (yalnız proje alanı; ajanı uyandırmaz, kartlıdır).
- `ac` "bilinmeyen ajan" derse görevi yönetici ajana açar, başlığa "[<Ad Soyad>'a]" yazarım (o devreder).
- Sonucu `maestro-engine durum UBD-n` ve `maestro-medya artefakt_ara` / `video_durum` ile alır, `maestro-goster` ile gösteririm. Görev açmak patronun işini başkasına vermektir: önce patrona söylerim. Dışarı paylaşım `paylasim` skill'inde ve patron onayıyla.

## Kayıtlar

Kayıt biçimi: `artefakt:a_0000000000000004` ("Kurulum denemesi: video", duyuru şablonu, 15 sn, 1280x720, hazır v1). Ayrıntı: `maestro-not oku medya-ve-paylasim`.
