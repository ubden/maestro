# Ajan

Ajan, Maestro'nun başka bir bilgisayardaki elidir. Windows ya da Linux makinenize kurulur; komut çalıştırır, dosya taşır, Windows'ta ekrana bakar, pencereleri, fareyi ve klavyeyi kullanır, bulunduğu ağdaki televizyonu yönetir.

Kurulum: [README](../README.tr.md#4-bilgisayar-ekleyin). Kaldırma, elle güncelleme ve S3'süz kurulum: [kurulum kılavuzu](../belgeler/kurulum.md#6-ajanlar). İzinlerin güvenlik anlamı: [güvenlik modeli](../belgeler/guvenlik-modeli.md).

## Bağlantı

- Ajan merkeze dışarı doğru bağlanır. Cihazda dışarıya açık port olmaz; yönlendiricide ayar gerekmez.
- Ajan, Pi'de üretilen tek kullanımlık bir kodla kaydolur ve kendi kimliğini alır. Kimlik `maestro-ajan iptal-et <ajan>` ile iptal edilir.
- Cihaz kapalıyken Maestro onu "çevrimdışı" görür. Komut 74 koduyla biter, iş sıraya girmez.
- Ajan bağlanınca işletim sistemini, yeteneklerini ve ağlarını bildirir. Yeteneği olmayan ajana iş gönderilmez (78).
- Komutta ajan adı yoksa varsayılan ajan kullanılır: `maestro-ajan varsayilan "Ana PC"`.

Kurduğunuz ajan, kurulduğu hesabın yetkisiyle her komutu çalıştırabilir. Komutun kart isteyip istemeyeceğine Pi'deki izin listesi karar verir. Ajanı yalnız kendinize ait makinelere kurun.

## Windows

Tek program iki süreç olarak çalışır:

| Süreç | Hesap | Görevi |
|---|---|---|
| Servis (`MaestroAjan`) | SYSTEM | Merkez bağlantısını tutar, güncellemeyi kurar, oturum parçasını başlatır |
| Oturum parçası | Oturum açan kullanıcı, yükseltilmemiş | Komut, Claude Code, dosya, ekran, girdi, masa penceresi ve tepsi simgesi |

- Kullanıcı işleri oturum parçasında, kullanıcının profiliyle çalışır. Kimse oturum açmamışsa iş 86 ile biter. `calistir --sistem` komutu servisin kendisinde, SYSTEM olarak çalıştırır.
- Oturum parçası kapatılırsa servis onu yeniden açar.
- Tepsi simgesi bağlantı durumunu, son işi ve sürümü gösterir; iş sürerken "Maestro bu bilgisayarı kullanıyor" yazar.
- Birden çok oturum varsa `--oturum <kullanıcı>` ile seçin. Boş bırakırsanız ekran başındaki oturum kullanılır.

### Kurulum seçenekleri

| Seçenek | Etkisi |
|---|---|
| `kur --merkez URL --kod KOD [--ad AD]` | Kaydeder ve servisi kurar (yönetici PowerShell'i) |
| `kur --bildirim bildirim.json` | İmzalı bildirimle yerinde günceller; kod gerekmez |
| `--guncelleme-kapali` | Kendiliğinden güncellemeyi kapatır |
| `--masa=false` | Masa penceresi ve dinleme parçası olmadan kurar. Windows Server'a yeni kurulumda varsayılan budur; açmak için `--masa=true` |
| `--guvenlik-duvari-kurali=false` | Windows güvenlik duvarı kurallarını eklemez, varsa siler. Varsayılan: yalnız bu program için bir giden, bir gelen kuralı (gelen yalnız Özel ve Etki alanı ağlarında) |
| `--defender-dislama` | Kurulum klasörü için Microsoft Defender dışlaması ekler. Yeni kurulumda varsayılan kapalıdır |
| `--defender-dislama-zorla` | Dışlamayı Defender for Endpoint'e bağlı makinede de ajan ekler. Vermezseniz ajan eklemez ve `merkezi` bildirir; dışlamayı yöneticiniz tanımlar |

`kaldir` güvenlik duvarı kurallarını ve dışlamayı da siler. Durumu `maestro-ajan bilgi <ajan>` gösterir.

### Durdurma ve kaldırma kodu

Windows ajanını cihazdan durdurmak ya da kaldırmak Pi'den alınan bir kod ister:

```sh
maestro-ajan durdurma-kodu "Ofis PC"                    # durdurma, 10 dakika geçerli
maestro-ajan durdurma-kodu "Ofis PC" --islem kaldir     # kaldırma
```

Kod, kazara ve yetkisiz durdurmaya karşı bir eşiktir, yöneticiye karşı kilit değildir. Yönetici yetkisi olan biri servisi yine de durdurabilir; ajan haber vermeden koparsa Maestro üç dakika sonra size bildirir. Konsoldaki ajan kartında "Kaldır ve iptal et", ajanı cihazdan kaldırır ve kimliğini iptal eder.

## Linux

```sh
sudo maestro-ajan-istemci servis-kur --merkez URL --kod KOD [--ad AD] --kullanici "$USER"
sudo maestro-ajan-istemci servis-kaldir
```

- Ajan bir systemd servisidir; işler `--kullanici` ile verdiğiniz hesapla çalışır. Yetkisi dar bir hesap seçin.
- Tepsi simgesi, durdurma kodu, ekran ve girdi yoktur. Servisi root durdurabilir.
- `--masa-yerel <kullanıcı>` yerel masa biletini açar: o kullanıcının süreçleri konsolun ses akışına bağlanabilir. SENSEI bunu kullanır, varsayılan kapalıdır. Kapatma: `servis-kur --masa-yerel-kapat`. Sözleşme: [`masayerel/BENIOKU.md`](masayerel/BENIOKU.md).

## İzinler

Bir ajandan Maestro'ya söz ya da iş gelmesi izne bağlıdır. Dört izin de yeni ajanda kapalıdır:

| İzin | Açtığı |
|---|---|
| `masa` | Bu bilgisayardan Maestro'yla konuşma: masa penceresi, ses |
| `dinleme` | Çift alkışla masa penceresini açma |
| `el` | Kamerayla el hareketleri: fare, kaydırma, pencere, kısayol |
| `ogretme` | Göstererek öğretme: tarayıcı işini kaydetme ve sizin Chrome'unuzda tekrar etme |

```sh
maestro-ajan izin "Ana PC"                  # bugünkü izinler
maestro-ajan izin "Ana PC" masa acik        # Maestro çalıştırırsa her zaman kart ister
```

Konsolda Ajanlar ekranındaki ajan kartı aynı anahtarları gösterir. İzinler merkezde tutulur; Maestro'nun ajanı yönetmesini etkilemezler. Kaydedilmiş işi ayrı, oturumsuz bir tarayıcı profilinde tekrar etmek (`--ayri`) öğretme izni istemez.

Masa penceresinin tasarımı: [`MASA-TASARIM.md`](MASA-TASARIM.md).

## Komut ve dosya

```sh
maestro-ajan calistir --ajan "Ana PC" -- hostname
maestro-ajan claude --ajan "Ana PC" --dizin 'C:\is\proje' -- "Sınamaları çalıştır, sonucu özetle"
maestro-ajan dosya al --ajan "Ana PC" "*teklif*.pdf"
maestro-ajan dosya aktar --kaynak "Ana PC" --hedef "Ofis PC" "rapor.xlsx"
```

- `claude`, ajandaki Claude Code'u kullanır; o makinede kurulu ve giriş yapılmış olmalıdır.
- Desen yalnız Masaüstü, Belgeler ve İndirilenler altında aranır. Birden çok dosya uyarsa komut 81 ile biter ve adayları yazar.
- Dosyalar merkezin belleğinden geçmez, geçici S3 adresleriyle taşınır. `s3` kümesi kapalıysa komut 83 ile biter.
- Ajan aynı anda en çok dört iş yapar; fazlası 79 ile döner.

## Ekran ve girdi

Yalnız Windows'ta ve oturum açıkken:

```sh
maestro-ajan ekran "Ana PC" --olcek 0.5 -o ~/gelen/
maestro-ajan pencereler "Ana PC"
maestro-ajan pencere "Ana PC" odakla --surec notepad
maestro-ajan ogeler "Ana PC" --surec notepad
maestro-ajan adim "Ana PC" --surec notepad 'yaz "Merhaba"' 'tus ctrl+s' 'yaz "Dosya adı" "not.txt"' 'bas "Kaydet"'
maestro-ajan kisayol "Ana PC" ses_kis
```

- Her ekran görüntüsü tek karedir; canlı yayın ve dönemli yakalama yoktur. Görüntü ajanın diskine yazılmaz.
- `ogeler` bir pencerenin düğmelerini ve alanlarını numaralarıyla okur, `adim` birkaç işi tek görevde sırayla yapar (0.9.0+). Düğmeye koordinatla değil kendisiyle basar: imleç oynamaz, pencere öne gelmez. Parola alanı okunmaz ve yazılmaz.
- "Gönder", "Satın al", "Onayla", "Kabul et", "Sil" gibi düğmelere `adim` basmaz (114); `adim-onayli` basar, düğmenin tam adını ister ("Öde 1.250 TL") ve otomatik onay açıkken bile size sorulur. Tanıma düğmenin adına (adı yoksa kimliğine) göredir; `tus`, `tikla`, `fare` ve `yaz` içindeki satır sonu (Enter) bu ayrımı bilmez.
- Bakmak (`ekran`, `pencereler`, `ogeler`) kartsız çalışır. `fare`, `klavye` ve `adim` kart ister. Ses, medya ve pencere düzeni kısayolları kendi ajan adınız için kartsız açılabilir.
- Kilitli oturumda ve UAC penceresinde ne görür ne yazar. Yönetici olarak çalışan pencereye girdi göndermez (88). Ctrl+Alt+Del üretmez; kilitlemek için `kilitle` vardır.
- Siz fareyi ya da klavyeyi kullanırsanız sürükleme ve yazma durur (89).
- Maestro kendi onay yüzeyine girdi göndermez: masa penceresi ve konsol sekmesi korunur (109).
- Her iş merkezin kullanım kaydına düşer: kim, ne zaman, hangi ajan, kısa özet. Görüntü, yazılan metin ve pano içeriği hiçbir kayda girmez. Kayıt: `maestro-ajan kullanim`.

## Televizyon

Ajan, aynı yerel ağdaki Fire TV ya da Android TV'yi ADB ile yönetir: tuş, uygulama, bağlantı, metin (yalnız ASCII), ses, uyku, ekran görüntüsü, uygulama kurma ve kaldırma. ADB istemcisi ajanın içindedir, ayrıca bir şey kurmazsınız.

```sh
maestro-ajan tv bul                          # ağda arar; televizyonda pencere açılmaz
maestro-ajan tv ekle 192.0.2.40 --ad "Salon TV"
maestro-ajan tv ac "Salon TV" youtube
maestro-ajan tv yardim
```

- Televizyonda önce ADB hata ayıklamayı açın. İlk eklemede televizyonda "USB hata ayıklamaya izin verilsin mi?" penceresi çıkar; "her zaman izin ver" ile onaylayın.
- Televizyon seri numarasıyla tanınır. Adresi değişirse `--tara` ile kendi ağında aranır; numarası tutmayan cihaza hiçbir şey yapılmaz.
- Ajan üzerinden genel bir `adb shell` yoktur; yalnız tanımlı işlemler çalışır.
- Uygulama kurmak ve kaldırmak, televizyon eklemek ve silmek onay kartı ister. `--imza SHA256` verirseniz sertifikası tutmayan paket kurulmaz.

Maestro'nun kendi televizyon uygulaması: [`tv/BENIOKU.md`](../tv/BENIOKU.md).

## Yerel ağ

- `maestro-ajan uyandir "Ofis PC"`, aynı ağdaki açık bir ajandan Wake-on-LAN sinyali gönderir. BIOS'ta ve ağ kartında açık olmalıdır; kablolu bağlantıda güvenilirdir. Kilit ekranını açmaz.
- `maestro-ajan yokla <adres>`, ajanın ağındaki bir cihazın yanıt verip vermediğine bakar.
- Ajan genel bir ağ geçidi değildir. O ağdaki cihazlara erişim gerekiyorsa VPN kullanın.

## Çıkış kodları

| Kod | Anlamı |
|---|---|
| 71 | Merkeze ulaşılamadı |
| 72, 73, 74 | Ajan bulunamadı; ad birden çok ajana uyuyor; ajan çevrimdışı |
| 75, 76 | Yerel anahtar okunamadı; süre doldu |
| 77 | İş iptal edildi |
| 78 | Ajan bu işi desteklemiyor |
| 79 | Ajan meşgul |
| 80 | Görev hata verdi |
| 81, 82 | Birden çok dosya uydu; dosya bulunamadı |
| 83 | S3 ayarlı değil |
| 84, 85 | Aynı ağda uygun ajan yok; cihaz uyanmadı |
| 86, 87 | Kullanıcı oturumu yok; oturum kilitli |
| 88, 89 | Pencere yönetici olarak çalışıyor; siz bilgisayarı kullandınız |
| 97–110 | Televizyon (`maestro-ajan tv yardim`); 109 Maestro'nun korunan penceresi |
| 120–124 | Öğretme: izin kapalı, araç yok, kayıt durumu uygun değil, betik hatası, tarayıcıya bağlanamadı |

## Geliştirme

Ajan Go ile yazılır. Sınamalar: `go test -count=1 ./ajan/...` (Windows'a özel sınamalar yalnız Windows'ta derlenir). Merkezle konuştuğu iletiler: [`protokol/PROTOKOL.md`](../protokol/PROTOKOL.md). İkilileri ve imzayı `surum.yml` iş akışı üretir.
