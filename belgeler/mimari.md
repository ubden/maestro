# Mimari

Bu sayfa Maestro'nun parçalarını, birbirleriyle nasıl konuştuklarını ve verinin nerede durduğunu anlatır. Genel resim [README](../README.tr.md#mimari)'dedir; mesajların tam tanımı [`protokol/PROTOKOL.md`](../protokol/PROTOKOL.md)'de.

## Klasörler

| Klasör | İçerik |
|---|---|
| `sunucu/pi/` | Pi'de çalışan taraf: panel ve konsol, Slack dinleyicisi, komutlar, kitaplıklar, systemd birimleri, asistanın çalışma alanı. [`BENIOKU.md`](../sunucu/pi/BENIOKU.md) |
| `sunucu/merkez/`, `sunucu/cmd/`, `sunucu/s3/` | Merkez (Go): ajan kaydı, görevler, masa tüneli, sürüm dağıtımı |
| `sunucu/komut/` | `maestro-ajan` komutu (Pi'den ajan yönetimi) |
| `sunucu/kurulum/` | Merkezin sunduğu ajan kurulum betikleri (`kur.ps1`, `kur.sh`) |
| `sunucu/posta/` | Microsoft 365 posta kitaplığı, Slack onay kartı ve panel sınamaları. [`BENIOKU.md`](../sunucu/posta/BENIOKU.md) |
| `ajan/` | Ajan istemcisi (Go): servis, oturum parçası, masa penceresi. [`BENIOKU.md`](../ajan/BENIOKU.md) |
| `protokol/` | Merkez ile ajanın ortak mesaj tanımları ve belgesi |
| `masatunel/`, `aktarim/` | Masa tüneli ve dosya aktarımının iki uçta da kullanılan kodu |
| `surum/` | Sürüm dizgesi, gömülü açık anahtarlar, imzalı bildirim denetimi |
| `araclar/` | Derleme ve yayın araçları: imzalama, S3'e yükleme, lisans dökümü |
| `sensei/` | SENSEI, küçük ekranlı ikinci Pi. [`BENIOKU.md`](../sensei/BENIOKU.md) |
| `tv/` | Fire TV uygulaması (Kotlin). [`BENIOKU.md`](../tv/BENIOKU.md) |
| `sinama/` | Parçaları birlikte koşan sınamalar |
| `belgeler/` | Kılavuzlar; `tasarim/` ve `arastirma/` altında tek konunun tasarım notları |

## Süreçler ve portlar

Pi'deki bütün servisler Maestro kullanıcısının systemd birimleridir ve yalnız `127.0.0.1` adresini dinler. Dışarıya açılan tek yol Cloudflare Tunnel'dır.

| Servis | Port | Ne yapar |
|---|---|---|
| `maestro-panel` | 8081 | Konsolu sunar, Claude Code oturumunu açık tutar, onay kartlarını yönetir |
| `maestro-merkez` | 8085 | Ajanların WebSocket bağlantısı, görev dağıtımı, masa tüneli |
| `maestro-uyan` | 8083 | "Maestro" uyandırma sözcüğünü yerelde tanır (isteğe bağlı) |
| `maestro-terminal` | 7681 | Konsoldaki web terminali (isteğe bağlı) |
| `maestro-slack` | yok | Slack'e dışarı doğru bağlanır (`slack` kümesi) |
| `maestro-tarayici` | yok | Asistanın ekransız tarayıcısı; istenince açılır, boş kalınca kapanır |

Zamanlayıcılar ayrı birimlerdir: rutinler, bekçi, kanarya, hafıza bakımı, posta nöbeti, yedek. Tam liste: [`sunucu/pi/BENIOKU.md`](../sunucu/pi/BENIOKU.md), "Birimler".

Panel, Claude Code ve komutlar aynı Linux kullanıcısıyla çalışır; aralarında güvenlik sınırı yoktur. Sonuçları: [güvenlik modeli](guvenlik-modeli.md).

## Bir sözün yolu

```mermaid
sequenceDiagram
    actor S as Siz
    participant C as Konsol ya da cihaz
    participant P as Panel
    participant M as Claude oturumu
    participant A as Ajan
    S->>C: Yazı ya da söz
    C->>P: Metin
    alt Hazır kalıba uyuyor
        P->>A: Komut (zamanlayıcı, TV, ses)
        A-->>P: Sonuç
    else Uymuyor
        P->>M: Tur
        M->>P: Araç isteği
        alt İzin listesinde
            P-->>M: Kartsız izin
        else Listede değil
            P->>S: Onay kartı
            S-->>P: Onayla ya da Reddet
            P-->>M: Karar
        end
        M->>A: Görev (merkez üzerinden)
        A-->>M: Sonuç
        M-->>P: Yanıt
    end
    P-->>C: Metin, gösterim blokları, istenirse ses
```

Sesli turda birkaç kural daha işler:

- **Sese hazırlama.** Bağlantı, kimlik, dosya yolu, komut, kod, tablo, IBAN ve IP okunmaz; sayı, tarih, para ve yüzde Türkçe okunur. Ekrandaki metin değişmez.
- **Ekran bloğu.** Okunmayacak ayrıntı `[[EKRAN]]…[[/EKRAN]]` arasına yazılır: ekranda görünür, seslendirilmez.
- **Ara söz.** Bekleme uzarsa panel kısa bir söz söyler; bir turda en çok üç.
- **Araya girme.** Konuşurken söze girerseniz önce ses kısılır, söz doğrulanırsa yanıt kesilir.
- **Tek yerden ses.** Yanıt yalnız sorduğunuz cihazdan çıkar. İki cihaz aynı sözü iki saniye içinde duyarsa tek tur sayılır.

## Ajan kaydı ve belirteç

1. Pi'de `maestro-ajan kod --ad "Ofis PC"` 8 karakterlik, tek kullanımlık, 15 dakikalık bir kod üretir.
2. Ajan kurulurken bu kodu merkeze gönderir (`POST /pwa/ajan/kayit`) ve kendi kimliğiyle belirtecini alır. Merkez belirtecin kendisini değil, SHA-256 özetini saklar.
3. Ajan belirteçle kalıcı bir WebSocket açar. Bağlantı hep ajandan merkeze doğrudur; cihazda açık port olmaz.
4. `maestro-ajan iptal-et "Ofis PC"` kimliği iptal eder; ajan yeni kod olmadan bağlanamaz.

`/pwa/ajan` yolu Cloudflare Access'in dışındadır, çünkü ajanlar kendi belirteçleriyle doğrulanır. Merkezin yerel API'si (`/yerel`) yalnız Pi'nin içinden, dosyadaki yerel anahtarla çalışır.

## Masa tüneli

Çift alkışla açılan masa penceresi ve SENSEI'nin ses istemcisi panele doğrudan bağlanmaz:

```
pencere → ajanın yerel vekili (127.0.0.1) → merkez /pwa/ajan/masa/* → panel
```

Merkez pencereye 10 dakikalık bir bilet verir, süresi dolmadan yeniler ve yalnız izin listesindeki yolları geçirir. Bilet diske yazılmaz. Masa bağlantısında onay kuralı konsoldakinden dardır: [`ajan/MASA-TASARIM.md`](../ajan/MASA-TASARIM.md#onay-kuralı).

## Dosya aktarımı

Dosya merkezin belleğinden geçmez. Merkez iki tarafa kısa ömürlü, imzalı S3 adresi verir; biri yükler, öteki indirir ve SHA-256 özetini karşılaştırır. Ajandan ajana aktarımda nesne iş bitince silinir; kalan nesneler en geç 24 saatte temizlenir. `s3` kümesi kapalıysa aktarım 83 koduyla biter.

## Veri nerede durur

| Yer | İçerik |
|---|---|
| `~/maestro/` | Asistanın çalışma alanı: talimatlar, beceriler, hafıza, rutinler, raporlar |
| `~/maestro-panel/` | Panelin kodu ve durumu: konuşma, kartlar, görev defteri, yerel anahtar |
| `~/.local/share/maestro-merkez/` | Merkezin kaydı: ajanlar, son 200 görev, cihazlar, kullanım kaydı, yerel anahtar |
| `~/.local/state/maestro/` | Güncelleyicinin, bekçinin ve kanaryanın durumu |
| `~/depolar/` | Güncelleyicinin kurduğu depoların yerel kopyası |
| `/etc/maestro/` | Cihaz ayarları, gizli değerler, imza anahtarları (root) |
| Windows: `%ProgramData%\Maestro\ajan` | Ajanın kimliği ve ayarı |
| Linux: `/var/lib/maestro-ajan` | Ajanın kimliği ve ayarı |

Ortak ve S3 kullanıldığında hangi verinin oraya gittiği: [ayarlar](ayarlar.md#hangi-veri-nerede-durur).
