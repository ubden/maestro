# Güncelleme

Maestro'nun parçaları ayrı yollardan güncellenir. Varsayılan ayarla hiçbiri `main` dalını izlemez; hepsi yayımlanmış bir sürüm ya da etiket bekler.

| Ne | Nasıl | Neyle doğrulanır |
|---|---|---|
| Pi'deki program dosyaları | `maestro-guncelle uygula`, siz başlatırsınız | Etiketin SSH imzası, `/etc/maestro/guncelle-imzacilar` |
| Merkez ikilisi, Python paketleri, konsol kitaplıkları | `kur.sh`'ı yeniden çalıştırmak | SHA-256 |
| Ajanlar | S3 varsa kendiliğinden, yoksa elle ([kurulum kılavuzu](kurulum.md#6-ajanlar)) | `bildirim.json`'ın Ed25519 imzası |
| SENSEI, Fire TV | elle: [`sensei/BENIOKU.md`](../sensei/BENIOKU.md), [`tv/BENIOKU.md`](../tv/BENIOKU.md) | sabit etiket; APK imzası |

## Pi

```sh
maestro-guncelle fark                    # ne değişecek; kurulu hiçbir dosyayı değiştirmez
sudo -v && maestro-guncelle uygula       # yalnız değişen dosyaları kurar
maestro-guncelle yeniden-baslat          # ertelenmiş yeniden başlatmaları tamamlar
maestro-guncelle geri-al                 # son kurulumdan önceki dosyalar
```

- Hangi dosyanın nereye gideceği tek yerdedir: `sunucu/pi/kurulum-haritasi.json`.
- Pi'de elle değiştirdiğiniz dosyanın üzerine yazılmaz. `fark` onu ayrıca gösterir. Önce `fark <hedef>` ile inceleyin, sonra `kur <hedef>` ile depodakini kurun ya da `koru <hedef>` ile sizinkini kalıcı olarak bırakın.
- `uygula` değişen servisleri kendisi yeniden başlatır. Panel meşgulse en çok 30 dakika bekler, sonra erteler.
- Yeniden başlatmadan sonra bir servis sağlıksızsa dosyalar kendiliğinden eski hâline döner.
- `geri-al` ilk kurulumun kendisine gelince durur ve hiçbir dosyaya dokunmaz: ondan eski bir sürüm yoktur. Programı kaldırmak istiyorsanız yazdığı zamanı verin: `maestro-guncelle geri-al <zaman>`.

| Çıkış kodu | Anlamı |
|---|---|
| 0 | Tamam |
| 1 | Fark var (`fark`, `durum`) ya da bazı dosyalar atlandı (`uygula`) |
| 2 | Hata; nedeni ekrana yazılır (ağ, imza, eksik zorunlu ayar, sağlıksız servis). `maestro-guncelle durum` süren hatayı yeniden gösterir |
| 3 | Kuruldu, yeniden başlatma bekliyor |
| 4 | Yeniden başlatmadan sonra sağlıksızdı; geri alındı, eski hâli çalışıyor |
| 75 | Başka bir güncelleme sürüyor |
| 128 + sinyal | Kesildi; yarım kalan dosyalar geri kondu ya da "bekleyen" olarak yazıldı |

## Sürüm numarası

Yama yalnız düzeltmedir. Ara sürüm yeni özellik getirir. Ana sürüm uyumsuz değişikliktir; geçiş notu olmadan yayımlanmaz. Yalnız Pi'yi ilgilendiren düzeltmeler `pi-YYYYAAGG-N` etiketiyle, ajan sürümü çıkmadan yayımlanır.

## Çatallar

Güncelleyici, ayar dosyası yoksa resmî depoyu izler; kendi çatalınızdan `kur.sh` çalıştırsanız bile. Çatalınızı izlemesi için **kurulumdan önce** şu dosyayı yazın:

```sh
sudo install -d -m 0755 /etc/maestro
sudo tee /etc/maestro/guncelle-guven.json >/dev/null <<'SON'
{"surum": 1, "depolar": {"maestro": {"url": "https://github.com/<siz>/maestro", "imza": "zorunlu", "kimlikli": false}}}
SON
```

Sonra kendi açık anahtarınızı `/etc/maestro/guncelle-imzacilar` dosyasına git'in `allowedSigners` biçiminde koyun ve etiketlerinizi o anahtarla imzalayın:

```text
adiniz namespaces="git" ssh-ed25519 AAAA…
```

İzlediğiniz deponun adresi ya da geçmişi değişirse (yeniden başlatılmış depo, çatala geçiş) yerel kopyayı `maestro-guncelle depo-gecis maestro` ile yenileyin. Kurulu dosyalar değişmez; `--geri` eski kopyaya döner.

`"imza": "kapali"` denetimi kaldırır: çatalınızın `main` dalına yazabilen herkes Pi'nizde root olarak dosya değiştirebilir. Yalnız geliştirme makinesinde kullanın. Bu kipte `uygula`, son `fark`tan sonra gelen commit'i kendiliğinden kurmaz: önce yeniden `fark` çalıştırın ya da commit'i `--commit` ile verin.
