# SENSEI: geliştirme

Kullanım ve kurulum: [BENIOKU.md](BENIOKU.md). Bu belge kodun yapısını, ekran sözleşmesini ve sınamaları anlatır. Ayrıntı her modülün
başındaki açıklamadadır.

## Mimari

İki ayrı süreç vardır; biri çökerse öteki sürer:

- **Ekran** (`python3 -m sensei`, `sensei-ekran.service`): çizim, dokunma, sayfalar, zamanlayıcı, duyuru, ayarlar.
- **Ses istemcisi** (`python3 -m sensei.ses`, `sensei-ses.service`): mikrofon, uyandırma, konuşma tanıma, panel bağlantısı, çalma.
  Ekranı denetim soketinden `yuz`, `olay` ve `dinleme` komutlarıyla sürer.

**Neden doğrudan `/dev/fb0`.** SPI panellerde SDL/kmsdrm her çevirmede bütün ekranı gönderir (~140 ms). fbdev öykünmesine yalnız değişen
satırları yazmak en az aktarımı ve en sade kurulumu verir: X, Wayland ve GPU gerekmez.

- **Çizim:** her karede sayfa 480x320 RGB tuvale baştan çizilir (Pillow). Olağan hız 1 kare/sn'dir; görünen sayfa `aralik()` ile daha
  kısasını isteyebilir. Dokunuş ya da komuttan sonra kare hemen çizilir (iki kare arası en az 30 ms).
- **Panele yazma:** `cerceve.py` tuvali RGB565'e çevirir, önceki kareyle karşılaştırır, yalnız değişen satırları yazar.
- **Yazı önbelleği:** `tema.Cizici` yazı maskelerini LRU önbellekte tutar; Pillow her `text()` çağrısında yeniden tarardı.
- **Arka plan:** Maestro yoklaması, ağ, güç, dokunma ve denetim soketi ayrı iş parçacıklarıdır; ana döngü ağı beklemez.
- **Dayanıklılık:** ana döngünün her turu ayrı korunur. 20 tur art arda hata verirse süreç 70 koduyla çıkar, systemd yeniden başlatır.
  Bir sayfa hata verirse yalnız o sayfa bozulur ve yüze dönülür.

```
sensei/            ekran
  uygulama.py      ana döngü, kipler (normal / renk / kalibrasyon), denetim komutları
  cerceve.py       /dev/fb0: RGB565, fark, kısmi yazım
  tema.py          renkler, yazı tipleri, Cizici
  veri.py          Maestro yoklaması, ağ, güç, sistem ölçümleri
  yuz.py goz.py    yüz ve göz mantığı (Pillow'suz)        replik.py  replik seçimi (replikler.json)
  uyari.py         zil ve duyuru perdesi                  duyuru.py kip.py nobet.py ayar_komut.py  komutlar
  soyle.py         sensei-soyle                           zaman/     zamanlayıcı ve alarm (SQLite)
  dokunma.py       evdev, kalibrasyon matrisi             kalibre.py klavye.py
  ayar.py          ayar.json                              ayarlar.py ayarlar sayfasının seçenekleri
  pin.py wifi.py   PIN özeti ve kilidi; güvenli Wi-Fi geçişi
  denetim.py       denetim soketi ve istemcisi            bekci.py   systemd nabzı
  sayfalar/        yuz, bekleme (saat), sistem, maestro, ayar; renk ve kalibrasyon kipleri
  ses/             ses istemcisi
    etkin.py       servis: dinleme bağlantısı, pencere, tur, çalma sırası
    bilet.py       ajanın yerel masa bileti               baglanti.py  panel WebSocket'i (yönlendirmeyi reddeder)
    sozcuk.py      yerel sözcük: Silero kapısı, denetim   sozcuk_isci.py  whisper işçisi (ayrı süreç, sanal ortam)
    stt.py         konuşma algılama, ElevenLabs tanıma    kapi.py  durdurma/hitap ayrımı
    alkis.py uc.py çift alkış; ALSA yakalama ve çalma     komut.py tani.py dene.py  tanı
    istemci.py uyan.py  eski kip (ses.etkin_uc: false)
sistem/            systemd birimleri, polkit kuralı, komut sarmalayıcıları (kur.sh yerlerini doldurur)
araclar/           önizleme, ölçüm, model indirme
testler/           birim ve bütünleşik sınamalar
```

| Yer (cihazda) | Ne |
|---|---|
| `~/sensei/ayar.json`, `replikler-ek.json` | yerel ayar ve ek replikler (depoda yok) |
| `/etc/sensei/ayarlar-pin`, `pin-kilit.json` | PIN özeti ve deneme sayacı (0600) |
| `/run/sensei/denetim.sock`, `ses.sock` | yerel soketler (yalnız servis kullanıcısı) |
| `/run/sensei/kip.json`, `nobet.json`, `ariza` | sessiz kip, nöbet durumu, arıza kaydı; cihaz yeniden açılınca silinir |
| `~/.local/share/sensei/zaman.db`, `modeller/`, `venv/` | zamanlayıcılar, sözcük modelleri, whisper sanal ortamı |
| `~/.local/state/sensei/turlar.jsonl` | tur günlüğü (metin yok) |
| `/var/backups/sensei/` | `guncelle.sh` yedekleri |

## Yüz sözleşmesi

Ekrana komut `/run/sensei/denetim.sock` üzerinden gider: bağlantı başına tek satır, en çok 4096 bayt, yanıt tek satır JSON. Elle:
`python3 -m sensei.denetim yuz '{"durum": "onay", "metin": "…"}'`. Kaynak: `sensei/yuz.py`.

```
yuz {"durum": "konusuyor", "metin": "…", "zarf": [0.1, 0.8], "bas": <time.monotonic()>, "ileti": "…", "duygu": "…", "karakter": "…"}
olay {"zaman": 1768461876, "tur": "kullanici|maestro|onay|hata|bilgi", "metin": "…"}
```

| `durum` | Göz | Altyazı |
|---|---|---|
| `uyku` | boşta yaşam: uyanık → uykulu → uyuyor → uyanık | boş ya da replik |
| `dinliyor` | dikkatli; çerçevede ince mikrofon dalgası | kısa not |
| `duyuyor` | odaklı | kullanıcının sözü |
| `anliyor`, `dusunuyor` | meraklı; düşünceli | `metin`, soluk |
| `konusuyor` | nötr; çerçeve `zarf` ile dalgalanır | yanıt |
| `onay` | endişeli, kehribar | "Konsoldan ya da Slack'ten onaylayın" ya da `ileti` + `metin` |
| `hata` | üzgün, kırmızı | `ileti` |
| `mik_yok` | 20 sn arayan, sonra boşta yaşam | "Mikrofon bulunamadı" + `ileti` |

- `durum` verilmezse değişmez; `yuz {}` "buradayım" demektir. Durum değişince verilmeyen alanlar temizlenir (`karakter` dinlenmeye dek
  kalır). Bilinmeyen durum ve bozuk JSON reddedilir, öteki geçersiz alanlar yok sayılır.
- `zarf`: 0..1 genlik, 100 ms adım; her gönderim öncekinin yerine geçer. `bas`: ilk örneğin çalındığı an, aynı makinenin
  `time.monotonic()` değeri.
- `duygu`: `notr, mutlu, merakli, uykulu, saskin, uzgun, odakli, dusunceli, masum, yaramaz, gururlu, sitemkar, heyecanli`. Verilmezse
  durumdan türer. `karakter`: `maestro` ya da `sensei`; yanıtı kimin verdiği.
- `olay`: `metin` zorunlu, en çok 300 karakter; Maestro sayfasında son 20 kayıt durur.
- Altyazı iki satır, satır başına 44 karakterdir. Uzun söz baştan, onay ve hata metni sondan kırpılır.
- Yüz uyanınca ekran yüz sayfasına geçer; kullanıcı son 30 sn içinde sayfa değiştirdiyse ya da ayarlar açıksa geçmez. 5 dakika hiç
  `yuz` gelmezse yüz uykuya döner: uzun bekleyen durumda istemci arada `yuz {}` yollamalıdır.
- Yüz uyanıkken ikinci bir komut (`sensei-soyle`) "meşgul" der. Konuşan taraf `durum`daki `yuz.mesaj_sayisi`'na bakar; başkası komut
  gönderdiyse susar.

Gösteri (servis çalışırken): `python3 -m sensei.yuz_dene`, `--duygular`, `--durum konusuyor --duygu mutlu`.

## Ekran bütçesi

SPI hattı 18 MHz'de ~2,2 MB/sn taşır: tam kare ~140 ms, satır başına ~0,44 ms. Bu yüzden animasyon satır sayısıyla sınırlanır.

- Satırlar hep tam genişlikte yazılır. Sürücü bir karede yazılan bütün bantları **tek dikdörtgende** birleştirir: üst ve alt kenar aynı
  karede değişirse aradaki bütün satırlar da gider.
- Bu yüzden `yuz.Planlayici` bir karenin maliyetini değişen bölgelerin kapsamı (en üst satırdan en alta) sayar. Sınır 100 satırdır
  (`BUTCE`), gözler değişirken 210 (`BUYUK_BUTCE`). Konuşurken üst ve alt dalga sırayla güncellenir.
- `cerceve.TAM_KARE_ESIGI` 240'tır: daha düşük eşikte göz kırpma kareleri 320 satırlık tam kareye dönüyordu.
- Göz içinde dikey gradyan yoktur ve tarama çizgileri ekrana sabittir: göz kayınca yalnız kenar satırları değişir. Bütün değerler tam
  piksele yuvarlanır; olay yokken panele hiçbir şey gitmez.
- Yüz sayfasının üst şeridinde saniye gösterilmez: her saniye bütçeden pay yerdi.

Ölçüm: `python3 araclar/yuz_olc.py` (canlı), `python3 araclar/profil.py <sayfa no>` (çizim maliyeti), `denetim durum` →
`cerceve_istatistik`.

## Yeni sayfa

`sensei/sayfalar/` altına `temel.Sayfa`'dan türeyen bir sınıf yazıp `sayfalar/__init__.py` listesine ekleyin: `ad`, `baslik`,
`ciz(img, d, b)`; isteğe bağlı `dokun(x, y, b)`, `sag_baslik(b)`, `aralik(b)`, `hazirla(b)`, `acildi()`, `ayrildi()`. Neyin değiştiğini
`cerceve.py` hesaplar. Gizli değer girilen bir sayfa `gizli_dokunus` özelliğini doğru döndürmelidir: o sırada dokunuşun yeri günlüğe
yazılmaz.

## Sınama

Linux gerekir (cihaz ya da WSL); Raspberry Pi gerekmez.

```sh
sudo apt install python3-pil python3-numpy python3-evdev python3-aiohttp fonts-jetbrains-mono fonts-dejavu-core bubblewrap
cd sensei
PYTHONPATH=.:testler python3 -m unittest discover -s testler                 # tümü, birkaç dakika
PYTHONPATH=.:testler python3 -m unittest test_wifi                           # tek modül
```

- `test_guncelle`, `guncelle.sh` ve `kur.sh`'yi `bwrap` içinde sahte bir kök dizinde, sahte `systemctl`/`nmcli` ile uçtan uca koşar;
  `bwrap` yoksa atlanır.
- `sahte_maestro.py` sahte ajan soketi ve sahte panel verir: ses istemcisi gerçek Maestro olmadan sınanır.
- Bazı ses sınamaları Maestro deposunun tamamını, onnxruntime'ı ya da modelleri ister; yoksa atlanır.
- Metin genişliğini ölçen sınamalar JetBrains Mono ister.

## Önizleme ve belge görselleri

Araçlar ekrana dokunmadan PNG üretir ve varsayılan olarak **uydurma veri** kullanır (`araclar/ornek_veri.py`: 192.0.2.x, example.com,
sabit saat). Ağa ve cihazın ayarına bakmazlar; `test_ornek_veri` bunu denetler.

```sh
python3 araclar/onizleme.py /tmp/onizleme                       # sayfalar ve yüzün durumları
python3 araclar/ayar_onizleme.py /tmp/onizleme                  # ayarlar ekranları
python3 araclar/uyari_onizleme.py /tmp/onizleme                 # zil ve duyurular
python3 araclar/belge_gorselleri.py ../belgeler/gorseller       # belgelerdeki sekiz görsel
```

`--gercek` cihazın kendi verisiyle çizer (ağ adı, IP); o çıktıyı yayımlamayın. Çalışan ekranın görüntüsü:
`cp /dev/fb0 /tmp/ekran.fb && python3 araclar/fb2png.py /tmp/ekran.fb /tmp/ekran.png`.

## Yayın

Sürüm `sensei/__init__.py`'deki `SURUM`'dur (ses istemcisininki `sensei/ses/__init__.py`). `guncelle.sh` yeni sürümün çalıştığını bu
değerle doğrular: kod değişince sürümü yükseltin.
