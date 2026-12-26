# SENSEI

SENSEI, Maestro'nun ekranı ve yüzü olan masaüstü yardımcısıdır: 3,5 inç ekranlı bir Raspberry Pi. Boşta canlı gözler gösterir;
saat, sistem ve Maestro durumu bir dokunuş uzaktadır. "Sensei, …" dediğinizde dinler, sözünüzü Maestro'ya iletir, yanıtı
seslendirir ve altyazı olarak yazar. Zamanlayıcı, alarm ve duyuruları gösterir. Maestro olmadan da saat, zamanlayıcı ve duyuru
ekranı olarak çalışır; masaüstü ortamı istemez, doğrudan `/dev/fb0`'a çizer.

| Dinlerken | Konuşurken |
|---|---|
| ![SENSEI dinliyor](../belgeler/gorseller/sensei-dinliyor.png) | ![SENSEI konuşuyor](../belgeler/gorseller/sensei-konusuyor.png) |

Kodun yapısı, yüz sözleşmesi ve sınamalar: [GELISTIRME.md](GELISTIRME.md). Aynı cihazda Home Assistant: [ev/BENIOKU.md](ev/BENIOKU.md).

## Donanım

| Parça | Sınanan | Not |
|---|---|---|
| Kart | Raspberry Pi 5, 8 GB | Raspberry Pi OS Lite 64 bit (Trixie); masaüstü yok |
| Ekran | 3,5" SPI, ILI9486, 480x320 | `/dev/fb0`, RGB565; tam ekran ~140 ms |
| Dokunmatik | XPT2046 (`ADS7846 Touchscreen`) | aygıt ada göre bulunur; bir kez kalibre edilir |
| Mikrofon | USB, tek kanal | yalnız kayıt yapan kart önce seçilir |
| Hoparlör | USB ses kartı ya da USB jak adaptörü | Pi 5'te analog çıkış yoktur; HDMI hoparlör sayılmaz |
| Güç | resmî 27 W (5,1 V / 5 A) adaptör | hoparlörün gücünü ayrı bir kaynaktan verin; soğutucu takın |

Zayıf adaptörün belirtileri: ekranda "VOLTAJ DÜŞTÜ", USB mikrofonun kendiliğinden kopması, yük altında yavaşlama. Yazılımla
düzelmez.

Ses parçaları isteğe bağlıdır. Mikrofon yoksa ses istemcisi takılmasını bekler, hoparlör yoksa yanıt yalnız altyazı olur; ikisi de
sonradan takılınca yeniden başlatma gerekmeden kullanılır.

## Kurulum

**1. Ekran bindirmesi.** `/boot/firmware/config.txt` sonuna ekleyip cihazı yeniden başlatın; `cat /proc/fb` çıktısında
`ili9486drmfb` görünmelidir:

```
dtoverlay=piscreen,drm,speed=18000000
```

**2. Kaynak.** Sabit bir etiketi indirin (servis kullanıcısıyla, root değil):

```sh
git clone --depth 1 --branch <etiket> https://github.com/ubden/maestro ~/maestro-kaynak
cp -r ~/maestro-kaynak/sensei ~/sensei
```

**3. Kur.** `kur.sh` yinelenebilir; eksik paketleri, systemd birimlerini, komutları ve polkit kuralını kurar, servisleri başlatır:

```sh
sudo env SENSEI_MAESTRO_URL=https://maestro.example.com/pwa/ajan/saglik SENSEI_HITAP="Ayşe Hanım" bash ~/sensei/kur.sh
```

| Değişken | Varsayılan | Etkisi |
|---|---|---|
| `SENSEI_MAESTRO_URL` | — | Maestro sağlık adresi (`ayar.json` `maestro_saglik_url`). Yönlendirmesiz, son adres |
| `SENSEI_HITAP` | — | repliklerdeki hitap (`hitap`, en çok 20 harf). Boşsa hitaplı replikler çıkmaz |
| `SENSEI_DNS="a b"` | dokunma | etkin Wi-Fi profiline yazılacak IPv4 DNS listesi |
| `SENSEI_IPV6_DOKUNMA=1` | kapalı | yolu olmayan IPv6 profilde kapatılmaz |
| `SENSEI_SES_KAPALI=1` | kapalı | ses istemcisi etkinleştirilmez ve yeniden başlatılmaz |
| `SENSEI_KULLANICI=ad` | kaynağın sahibi | servis kullanıcısı |

Verilmeyen değişken var olan değere dokunmaz. `kur.sh` ayrıca Wi-Fi güç tasarrufunu kapatır: açıkken bağlantı arada yarı açık kalıp
görevleri geciktiriyordu. `config.txt`, `cmdline.txt`, SSH ve kayıtlı Wi-Fi ağlarının geri kalanına dokunmaz.

**4. Dokunmatik.** Ekrana 3 saniye basılı tutun ve çıkan 5 hedefe sırayla dokunun (ya da `python3 -m sensei.kalibre`).

**5. PIN.** Ayarlar sayfası PIN belirlenmeden açılmaz. 4-8 hane; 6 ve üstünü seçin, parola yöneticinizde saklayın:

```sh
ssh -t <cihaz> 'cd ~/sensei && python3 -m sensei.pin_ayarla'
```

**6. "Sensei" sözcüğü (isteğe bağlı).** Sözcük cihazda tanınır; modelleri ve sanal ortamı `kur.sh` indirmez. Bunlar yoksa dinleme
dokunma ve çift alkışla açılır.

```sh
sudo apt install python3-onnxruntime python3-venv python3-requests python3-tqdm python3-platformdirs
sh ~/sensei/araclar/buyuk-indir.sh ~/.local/share/sensei/modeller       # iki model, ~80 MB, SHA-256 denetimli
python3 -m venv --system-site-packages ~/.local/share/sensei/venv
echo 'pywhispercpp==1.5.1 --hash=sha256:28e0499f88354abbc2c5e60e4e645fe417c43349435f23166b4c115f6f295de1' > /tmp/gerek.txt
~/.local/share/sensei/venv/bin/python -m pip install --no-deps --only-binary :all: --require-hashes -r /tmp/gerek.txt
sudo systemctl restart sensei-ses
```

Özet Python 3.13 / aarch64 tekerleğinindir (Trixie). Kurulumu denetlemek: `cd ~/sensei && python3 -m sensei.ses.tani`.

## Maestro'ya bağlama

Üç bağlantı vardır, birbirinden bağımsızdır:

| Bağlantı | Ne sağlar | Nasıl |
|---|---|---|
| Sağlık adresi | ekrandaki "MAESTRO BAĞLI", sürüm | `SENSEI_MAESTRO_URL` (kimlik gerekmez, 30 sn'de bir yoklanır) |
| Maestro ajanı | Maestro'nun SENSEI'de komut çalıştırması (söyletme, zamanlayıcı, duyuru) | cihaza Linux ajanı kurulur |
| Yerel masa bileti | sesli konuşma | `sudo maestro-ajan-istemci servis-kur --masa-yerel <servis kullanıcısı>` |

Ses istemcisi Maestro'nun paneline ajanın verdiği kısa ömürlü biletle bağlanır; SENSEI'de panel parolası ya da ses hizmeti anahtarı
durmaz. Sözleşme: [ajan/masayerel/BENIOKU.md](../ajan/masayerel/BENIOKU.md). Denetim: `python3 -m sensei.ses.dene --durum`.

**Maestro'suz kullanım.** Adres boşken Maestro göstergeleri "TANIMLI DEĞİL" yazar, hiçbir adres yoklanmaz. Yüz, replikler, saat,
sistem sayfası, zamanlayıcı/alarm, duyuru, sessiz kip ve ayarlar çalışır. Sesli konuşma çalışmaz: `SENSEI_SES_KAPALI=1` ile kurun ya
da `sudo systemctl disable --now sensei-ses`.

## Güncelleme ve geri alma

Güncelleme elle yapılır: kod root ile kurulur, etiketi siz seçersiniz. Kendiliğinden güncelleyen bir zamanlayıcı yoktur.

```sh
rm -rf ~/maestro-kaynak
git clone --depth 1 --branch <yeni etiket> https://github.com/ubden/maestro ~/maestro-kaynak
sudo bash ~/maestro-kaynak/sensei/guncelle.sh ~/sensei
```

`guncelle.sh` sırayla: kaynağı denetler → `/var/backups/sensei/<zaman>/` yedeğini alır (son 3 kalır) → servisleri durdurur → kodu
değiştirir → `kur.sh`'yi çalıştırır → 60 saniye içinde doğrular: servisler çalışıyor, sürüm yeni, kalibrasyon aynı, Maestro bağlı.
**Doğrulama tutmazsa kendiliğinden eski sürüme döner.**

| Çıkış | Anlam |
|---|---|
| 0 | güncellendi (ya da geri alındı) |
| 1 | hata oldu; eski sürüme dönüldü (dönüş de olmadıysa ileti elle ne yapılacağını yazar) |
| 2 | başlamadan durdu, hiçbir şey değişmedi: bozuk kaynak, yanlış dizin ya da tanımsız Maestro adresi |

Maestro adresi hiç tanımlı değilse durur; bilerek Maestro'suz kullanıyorsanız `--merkezsiz` verin. `kur.sh`'nin değişkenleri burada da
geçerlidir. Elle geri alma:

```sh
sudo bash ~/sensei/guncelle.sh --geri-al              # en yeni yedeğe
sudo bash ~/sensei/guncelle.sh --geri-al 20260115-102436
```

`ayar.json`, `replikler-ek.json`, PIN, modeller ve Wi-Fi profilleri ne güncellemede ne geri almada değişir.

## Sayfalar ve dokunma

| | |
|---|---|
| ![Saat](../belgeler/gorseller/sensei-saat.png) | ![Sistem](../belgeler/gorseller/sensei-sistem.png) |
| ![Maestro](../belgeler/gorseller/sensei-maestro.png) | ![Uyarı](../belgeler/gorseller/sensei-uyari.png) |

1. **Yüz (ana sayfa).** Boştayken gözler kırpar, bakınır, uyuklar; arada kısa replikler çıkar. Duyuru ve zil de burada görünür.
2. **Saat.** Saat, saniye çubuğu, tarih, hafta; altta Maestro, Wi-Fi, internet ve sorun varsa güç.
3. **Sistem.** Cihaz, ağ, sıcaklık, işlemci, bellek, disk, güç.
4. **Maestro.** Bağlantı, son duyurular ve son olaylar (yalnız bellekte; servis yeniden başlayınca silinir).
5. **Ayarlar.** PIN korumalı.

| Hareket | Sonuç |
|---|---|
| sola / sağa kaydırma | sonraki / önceki sayfa |
| dokunma | sonraki sayfa (sayfa dokunuşu kendisi işlemezse) |
| yüzde sağ alttaki mikrofona dokunma ya da 1-2,5 sn basılı tutma | dinlemeyi al / bırak |
| SENSEI konuşurken herhangi bir yere dokunma | susar ve dinler |
| zil ya da duyuru varken dokunma | kapatır |
| 3 sn basılı tutma | dokunmatik kalibrasyonu |

Kalibrasyondan önce yalnız "dokun = sonraki sayfa" ve basılı tutma çalışır. Elle sayfa değiştirince ekran 120 sn sonra yüze döner.

Üst şeritteki mikrofon simgesi: **soluk** = yalnız cihazda dinleniyor, ses dışarı çıkmıyor · **camgöbeği** = dinleme SENSEI'de ·
**kırmızı** = ses tanıma için buluta gidiyor · simge yok = mikrofon kapalı ya da SENSEI konuşuyor.

Maestro'nun ev nöbet kipi açıkken her sayfanın altında "EV NÖBET KİPİNDE" yazar, dinlenen gözler kırmızıya döner. Panelden haber
kesilirse yazı "NÖBET DURUMU BİLİNMİYOR" olur.

## Ayarlar

| | |
|---|---|
| ![Ayarlar](../belgeler/gorseller/sensei-ayarlar.png) | ![Wi-Fi](../belgeler/gorseller/sensei-wifi.png) |

| Bölüm | İçerik |
|---|---|
| Wi-Fi | bağlı ağ, tarama, ekran klavyesiyle parola, kayıtlı ağlar ve unutma |
| Ekran döngüsü | yalnız yüz, yüz + saat, yalnız saat; süreler; yüze dönüş süresi |
| Yüz ve replikler | replik aç/kapa ve sıklığı, gece sessizliği, göz ayrıntıları |
| Cihaz | sürüm, sıcaklık, saat dilimi, dokunmatik ayarı, renk sınaması, yeniden başlatma, kapatma |
| Bağlantı | Maestro sunucusu, Maestro ajanı, tünel (yalnız bilgi) |
| Zamanlayıcılar, Sessiz kip | bekleyenler, iptal, hızlı zamanlayıcı; sessiz kip menüden açılıp kapanır |
| Ses | mikrofon duyarlılığı, dinleme penceresi, canlı düzey, hoparlör adı |

**PIN.** Cihazda yalnız tuzlu özeti durur (`/etc/sensei/ayarlar-pin`, PBKDF2-SHA256). 5 ardışık yanlışta 60 sn kilitlenir, sonraki her
yanlış süreyi ikiye katlar (en çok 1 saat); sayaç dosyada tutulur, cihazı yeniden başlatmak kilidi açmaz. 60 sn dokunulmazsa ya da
sayfadan çıkılırsa yeniden kilitlenir. PIN'i unuttuysanız SSH ile `python3 -m sensei.pin_ayarla` yenisini yazar.

**Wi-Fi'nin güvenli geçişi.** Yeni ağa geçerken eski profil silinmez ve NetworkManager'a 150 sn'lik bir geri dönüş noktası bırakılır.
45 sn içinde IP ve internet doğrulanmazsa eski ağa dönülür; SENSEI o sırada çökse bile NetworkManager kendisi döner. Aynı adla hem
açık hem parolalı yayın varsa ağ parolalı gösterilir. Kurumsal (802.1X) ve WEP ağlar desteklenmez.

## Ses

- **Dinleme nasıl başlar.** "Sensei, …" ya da "Maestro, …" demek, mikrofon simgesine dokunmak, yüze 1-2,5 sn basılı tutmak ya da çift
  alkış (gece ve sessiz kipte kapalı). Maestro'nun cihazlarından aynı anda yalnız biri dinler: SENSEI dinlemeyi alınca öteki bırakır.
- **Dinleme penceresi.** Uyandırmadan ve her yanıttan sonra 40 sn boyunca seslenmeden konuşabilirsiniz (20 / 40 / 60 sn seçilir);
  kalan süre mikrofonun çevresindeki halkada görünür. Pencere kapanınca yalnız "Sensei, …" ile başlayan söz işlenir. Hitap sözün
  başında olmalıdır.
- **Zincir.** Mikrofon → konuşma algılama (Silero) → sözcük denetimi (whisper tiny, cihazda) → uyanınca aynı söz konuşma tanımaya
  (ElevenLabs, Maestro'nun verdiği tek kullanımlık belirteçle) → metin Maestro'ya → yanıt sesi ve altyazı. Uyandıran sözün bulut dökümü
  hitapla başlamıyorsa söz atılır.
- **Susturma.** SENSEI konuşurken mikrofonu dinlemez, bu yüzden sesle kesilemez: ekrana dokunun. "Mikrofonu kapat" derseniz sözcük ve
  alkış dahil bütün dinleme durur, dokunana dek açılmaz.
- **Onay.** SENSEI onay kartlarını yanıtlayamaz; kart ekranda "konsoldan ya da Slack'ten onaylayın" diye görünür.

## Komutlar

`kur.sh` beş komutu `/usr/local/bin`'e koyar; servis kullanıcısıyla çalışırlar. Maestro aynı komutları ajan üzerinden kullanır.
Çıkış kodları ortaktır: 0 tamam, 1 beklenmeyen hata, 2 geçersiz girdi, 3 ekran servisi çalışmıyor.

```sh
sensei-soyle "Merhaba, ben Sensei."                    # yüz konuşur, metin altyazı olur (ses çıkmaz)
sensei-soyle --ses yanit.mp3 "…"                       # dalga sesin zarfıyla oynar, hoparlör varsa çalınır
sensei-soyle --durum dusunuyor --sure 2 "Buldum."      # önce 2 sn düşünen yüz
sensei-zaman kur --sure 10dk --etiket çay
sensei-zaman alarm --saat 07:00 --tekrar hafta_ici
sensei-zaman hatirlat --saat 18:00 --etiket ilaç
sensei-zaman liste | iptal <id|hepsi> | sustur
sensei-duyur "sunucu-01 yanıt vermiyor" --siddet kritik --kaynak zabbix --anahtar zabbix:4711
sensei-duyur "sunucu-01 düzeldi" --siddet bilgi --kaynak zabbix --anahtar zabbix:4711 --cozuldu
sensei-kip sessiz --sure 60 | normal | durum
sensei-ayar pencere 20|40|60 | duyarlilik dusuk|orta|yuksek | durum
```

Zaman, duyuru, kip ve ayar komutları `--json` ile tek satır JSON yazar.

- **`sensei-soyle`** konuşma bitince döner; en çok 2000 karakter. Uzun metin cümle cümle bölünür. Yüz başka işteyse 4 (meşgul) ile çıkar
  (`--bekle SN` bekler), sözü yarıda kesilirse 5. Maestro'nun sesini üretmez: panel yalnız sabit cümleler söyletir, bu yüzden sesli
  söyletme için dosya verilir.
- **`sensei-zaman`** Türkçe süre ve saat anlar: "1 saat 30 dk", "yarım saat", "sabah 7", "yarın 07:30". Tekrar: `gunluk`, `hafta_ici`,
  `hafta_sonu`, `haftalik` ya da gün adları. Kayıtlar kalıcıdır; cihaz kapalıyken kaçan zamanlayıcı ve alarm açılışta bildirilir. Zil 2
  dakika sonra susar. Bulunamayan kayıt 5 ile döner.
- **`sensei-duyur`** şiddetleri: `bilgi` 10 sn, `uyari` 20 sn görünür; `kritik` dokunulana ya da çözülene dek (en çok 10 dk). Aynı
  `--kaynak` ve `--anahtar` ile gelen `--cozuldu` ilgili duyuruyu kapatır. Gece sessiz saatinde (23-08) ve sessiz kipte bilgi ve uyarı
  yalnız listeye düşer; kritik her zaman gösterilir.
- **`sensei-kip sessiz`** replikleri ve bilgi/uyarı duyurularını durdurur; zamanlayıcı, alarm ve kritik duyuru sürer.

**Tanı komutları** (`cd ~/sensei` içinde):

```sh
python3 -m sensei.denetim durum                        # ekranın bütün durumu, JSON (gizli değer yok)
python3 -m sensei.denetim ayar-yukle                   # elle değişen ayar.json'u uygula
python3 -m sensei.denetim --help                       # öteki komutlar
python3 -m sensei.ses.komut durum                      # dinleme, mikrofon, sözcük, sayaçlar (söz metni yok)
python3 -m sensei.ses.komut sozcuk-dene                # "Sensei" deyin: cihaz tanıyor mu (buluta gitmez)
python3 -m sensei.ses.tani                             # ses donanımı ve paketler
python3 -m sensei.wifi durum | tara | kayitli
```

## `ayar.json`

`~/sensei/ayar.json` yalnız varsayılandan farklı anahtarları tutar; parola ve PIN içermez. Çoğu ayarlar sayfasından değişir. Tek değer
yazmak: `python3 -m sensei.ayar koy hitap "Ayşe Hanım"`. Elle düzenledikten sonra `python3 -m sensei.denetim ayar-yukle`; `hitap` ve
`maestro_saglik_url` için `sudo systemctl restart sensei-ekran`, `ses` nesnesi için `sudo systemctl restart sensei-ses`.

| Anahtar | Varsayılan | Anlam |
|---|---|---|
| `maestro_saglik_url` | `""` | Maestro sağlık adresi; `https://` (`http://` yalnız özel ağdaki bir IP'ye). Boş: yoklanmaz |
| `maestro_aralik_sn`, `maestro_zaman_asimi_sn` | 30, 5 | yoklama aralığı ve zaman aşımı |
| `hitap` | `""` | repliklerdeki hitap |
| `renk_sirasi`, `renk_ters` | `"RGB"`, false | panel kırmızı/maviyi ya da renkleri ters gösteriyorsa |
| `acilista_renk_sinamasi`, `renk_sinamasi_sn` | true, 6 | açılıştaki renk sınaması |
| `dokunmatik`, `uzun_basma_sn` | null, 3.0 | kalibrasyon matrisi; kalibrasyonu başlatan basma süresi |
| `bekleme_donus_sn` | 120 | elle gezinmeden sonra yüze dönüş (0: dönme) |
| `yuz_dongu_kip` | `"yuz"` | dinlenirken `yuz`, `yuz_saat` ya da `saat` |
| `yuz_dongu_yuz_sn`, `yuz_dongu_saat_sn` | 10, 5 | yüz + saat kipinin süreleri |
| `goz_parilti`, `goz_kas`, `goz_paralaks`, `goz_nefes`, `goz_mikro_sakkad`, `goz_halka` | true | göz ayrıntıları |
| `replik`, `replik_aralik_sn`, `replik_sure_sn`, `replik_ilk_sn` | true, [25, 40], [6, 8], [15, 30] | replikler ve süreleri |
| `replik_gece`, `replik_gece_carpani` | [0, 7], 1 | gece aralığı; 0 gece hiç replik yok, 4 dört kat seyrek |
| `duyuru_sessiz_saat` | [23, 8] | gece sessiz saati (`[]`: kapalı) |
| `zil_dosyasi` | null | 16 bit mono WAV; yoksa yerleşik bip |
| `mik_duyarlilik`, `dinleme_pencere_sn` | `"orta"`, 40 | Ayarlar → Ses |
| `ses` | — | ses istemcisinin ayarları (aşağıda) |

`ses` nesnesinin en çok gerekenleri (tümü, açıklamalarıyla: `sensei/ses/ayar.py`):

| Anahtar | Varsayılan | Anlam |
|---|---|---|
| `mikrofon`, `hoparlor` | null | ALSA adı, ör. `"plughw:CARD=Device,DEV=0"`; null: kendiliğinden |
| `hoparlor_ac` | true | false: yanıt yalnız altyazı |
| `yerel_sozcuk`, `yerel_sozcuk_maestro` | true, true | "Sensei" cihazda tanınır; "Maestro" da uyandırır. **`yerel_sozcuk: false` için "Gizlilik"e bakın** |
| `yerel_sozcuk_sessizde` | true | sözcük gece ve sessiz kipte de dinlenir |
| `uyandirma_alkis`, `alkis_hassasiyet`, `alkis_gece` | true, 3, false | çift alkış (1 seçici, 10 kolay) |

**Kendi replikleriniz.** `~/sensei/replikler-ek.json`, `sensei/replikler.json` ile aynı biçimdedir ve havuza eklenir; güncelleme
dokunmaz. Bir replik en çok 44 karakterdir; `{saat}`, `{gun}`, `{sicaklik}`, `{calisma_suresi}` ve `{hitap}` yer tutucuları vardır.

## Gizlilik ve güvenlik

- **SENSEI kimin konuştuğunu tanımaz.** Ekrana dokunabilen ya da "Sensei" diyebilen herkes, televizyondan gelen ses dahil, Maestro'ya
  sizin adınıza söz söyler. Onay gerektiren işler SENSEI'den onaylanamaz. İstemiyorsanız `sensei-ses` servisini kapatın.
- **Hangi ses dışarı gider.** Pencere kapalıyken mikrofonun sesi cihazdan çıkmaz: sözcük ve alkış yerelde tanınır. Pencere açıkken
  konuşma, tanınması için ElevenLabs'e gider; o sırada mikrofon simgesi kırmızıdır. Yanıt metnini Maestro seslendirir.
- **`ses.yerel_sozcuk: false` yapmayın.** Bu ayar, SENSEI dinleyen cihazken odadaki her konuşmayı buluta yollar; yalnız hitapsız
  sözlerin işlenmesini engeller.
- **Günlükte ne var.** Söz ve yanıt metni, PIN, Wi-Fi parolası ve masa bileti yazılmaz; kilit ve parola ekranında dokunuşun yeri de
  yazılmaz. Yazılanlar: olaylar, süreler, sözcük sayıları, ses düzeyi, öteki dokunuşların yeri. Tur günlüğü
  (`~/.local/state/sensei/turlar.jsonl`) metin içermez.
- **Ekranda ne var.** Son sözler, yanıtlar ve duyurular Maestro sayfasında PIN'siz görünür. Yalnız bellektedir.
- **Wi-Fi parolası** NetworkManager'a 0600 izinli geçici dosyayla verilir. Yalnız bu yol çalışmazsa komut satırından geçer ve o an aynı
  cihazdaki başka bir kullanıcı `ps` ile görebilir.
- **Servis kullanıcısı** polkit kuralıyla Wi-Fi'yi, saat dilimini ve yeniden başlatmayı yönetir; bu yetki kayıtlı Wi-Fi parolalarını
  okumaya da yeter. Bu kullanıcıyla başka hizmet çalıştırmayın.
- **Bilet yönlendirilen adrese gönderilmez.** Tünel başka adrese yönlendiriyorsa bağlantı "ağ (YonlendirmeReddi)" hatasıyla kesilir:
  Maestro'da son adresi yazın.
- Denetim soketleri `/run/sensei` altındadır, ağdan erişilmez. Home Assistant kuracaksanız sırasına uyun:
  [ev/BENIOKU.md](ev/BENIOKU.md).

## Sorun giderme

```sh
systemctl status sensei-ekran sensei-ses
journalctl -u sensei-ekran -u sensei-ses -f
cat /run/sensei/ariza                                  # arıza kaydı; yoksa arıza olmamış
```

| Belirti | Bakılacak |
|---|---|
| Ekran boş | `cat /proc/fb`; `config.txt` bindirmesi; `systemctl status sensei-ekran` |
| Kırmızı ile mavi yer değiştirmiş ya da renkler ters | `python3 -m sensei.denetim renk 30`; sonra `renk-sirasi BGR` ya da `renk-ters 1` |
| Dokunuş başka yere düşüyor | 3 sn basılı tutup yeniden kalibre edin; `kalibre-sil` kalibrasyonu siler |
| "PIN TANIMLI DEĞİL" | `python3 -m sensei.pin_ayarla` |
| "Sensei" deyince uyanmıyor | `python3 -m sensei.ses.tani`; `ses.komut sozcuk-dene`; Ayarlar → Ses düzeyi |
| Sizi zor duyuyor | Ayarlar → Ses: konuşurken çubuk yeşil olmalı; kırmızıysa duyarlılığı düşürün, tabana yakınsa yükseltin |
| Yanlış mikrofon seçilmiş | `ses.komut durum` → `mik.aygit`; `arecord -l`; `ayar.json` `ses.mikrofon` |
| Ses çıkmıyor | `aplay -l`; hoparlör HDMI dışında bir kart olmalı; `ses.komut ses-dene --dosya ~/parca.mp3` (`/tmp` olmaz) |
| Konuşma "bilet" hatası veriyor | `python3 -m sensei.ses.dene --durum`; ajanda `--masa-yerel` açık mı |
| Mikrofon ara sıra kopuyor | `journalctl -k` içinde "Undervoltage": adaptör |

- **Bekçi.** Takılan ya da çöken servis kendiliğinden yeniden başlar (ekran 30 sn, ses 60 sn nabız vermezse öldürülür). 10 dakikada 3
  başlatma hakkı vardır, elle yeniden başlatmalar da sayılır. Hak dolunca servis durur ve `/run/sensei/ariza`'ya tek satır JSON yazılır.
  Nedeni düzeltince: `sudo systemctl reset-failed sensei-ekran && sudo systemctl start sensei-ekran`.
- **Metin konsolu.** Servis çalışırken giriş ekranı küçük ekranda görünmez; SSH ve seri konsol etkilenmez. Servis durunca konsol geri
  gelir: `sudo systemctl stop sensei-ekran`. Gelmezse `sudo /usr/local/lib/sensei/konsol.sh bagla`.
- **Ağ.** `kur.sh`'nin değişikliğini geri almak: `nmcli con mod "<profil>" ipv6.method auto ipv4.dns ""`, sonra `nmcli device reapply wlan0`.
  IPv6 ve DNS ayarı profile yazılır; yeni bir Wi-Fi ağına geçince gerekiyorsa `kur.sh`'yi yeniden çalıştırın.

**Kaldırma:**

```sh
sudo systemctl disable --now sensei-ses sensei-ekran
sudo rm -r /etc/systemd/system/sensei-*.service /etc/polkit-1/rules.d/50-sensei.rules /usr/local/lib/sensei \
  /etc/NetworkManager/conf.d/sensei-wifi-guc.conf /usr/local/bin/sensei-{soyle,zaman,duyur,kip,ayar} /etc/sensei
sudo systemctl daemon-reload                           # ~/sensei, ~/.local/share/sensei ve /var/backups/sensei elle silinir
```

## Bilinen sınırlar

- Ekranın arka ışığı yazılımdan denetlenemez; gece karartma yoktur.
- SPI hattı saniyede ~7 tam kare taşır: sayfa geçişi animasyonsuzdur, göz animasyonu ~12 kare/sn'dir.
- "Sensei" sözün başında olmalıdır. Algılama, konuşma başladıktan ~2 sn sonra biter; kaçırma oranı ölçülmemiştir.
- Konuşma tanıma ve arayüz Türkçedir.
- Güç uyarısı "açılıştan beri" bitlerine dayanır; adaptör değişse de cihaz yeniden başlayana dek kalır.
