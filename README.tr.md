<h1 align="center">Maestro</h1>

<p align="center"><b>Kendi Raspberry Pi'nizde çalışan, işi kendi bilgisayarlarınızda yapan kişisel yapay zekâ asistanı.</b></p>

<p align="center"><a href="belgeler/gorsel-kilavuz.md"><b>Görsel kurulum kılavuzu</b></a> · <a href="#kurmadan-bakın">Örnek veriyle deneyin</a> · <a href="#kurulum">Kurulum</a> · <a href="#güvenlik">Güvenlik</a> · <a href="README.md">English</a></p>

<p align="center">
  <a href="https://github.com/ubden/maestro/actions/workflows/sinama.yml"><img alt="sınama" src="https://github.com/ubden/maestro/actions/workflows/sinama.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/ubden/maestro/releases/latest"><img alt="sürüm" src="https://img.shields.io/github/v/release/ubden/maestro"></a>
  <a href="LICENSE"><img alt="lisans: Apache-2.0" src="https://img.shields.io/badge/lisans-Apache--2.0-blue"></a>
</p>

<p align="center"><img src="belgeler/gorseller/konsol-genis.png" width="760" alt="Maestro konsolu: Maestro eski günlük dosyalarını silmeden önce onay istiyor"></p>

Maestro'yla web konsolundan konuşursunuz. Maestro, Raspberry Pi üzerinde [Claude Code](https://code.claude.com/docs/en/overview) çalıştırır ve işi Windows ve Linux makinelerinizdeki küçük ajanlarla yapar: komut çalıştırır, dosya taşır, ekrana bakar. Önemli bir şeyi değiştiren her iş onay kartında sizi bekler.

Çalışması için Claude Code yeterlidir. İsterseniz çoklu ajan yapısı için yanında [Harness](https://github.com/harness/harness) da kullanabilirsiniz; bu isteğe bağlıdır, Maestro'da hazır bağlantısı yoktur.

Bir Raspberry Pi'si ve birkaç bilgisayarı olan, asistanı kendi evinde çalışsın isteyen tek kişi içindir. Çok kullanıcılı bir ürün ya da barındırılan bir hizmet değildir.

<table>
<tr>
<td rowspan="2" width="34%"><img src="belgeler/gorseller/konsol-telefon.png" alt="Telefonda konsol ve onay kartı"><br><sub>Aynı konsol telefonunuzda.</sub></td>
<td><img src="belgeler/gorseller/onay-karti.png" alt="Onay kartı: Maestro çalıştırmak istediği komutu gösteriyor, altında Onayla ve Reddet düğmeleri"><br><sub>Değişiklik yapan iş sizi bekler. Kartta çalışacak komutun kendisi yazar.</sub></td>
</tr>
<tr>
<td><img src="belgeler/gorseller/ajanlar-genis.png" alt="Ajanlar penceresi: bağlı dört cihaz, üçü çevrimiçi"><br><sub>Her biri küçük bir ajanla bağlanan bilgisayarlarınız.</sub></td>
</tr>
<tr>
<td><img src="belgeler/gorseller/sensei-konusuyor.png" alt="SENSEI: küçük ekranda hareketli bir yüz ve söylediği metin"></td>
<td><b>SENSEI</b> (isteğe bağlı), 3,5" ekranlı ikinci bir Raspberry Pi'dir: konuşan bir yüz, zamanlayıcı, alarm ve duyuru. <a href="sensei/BENIOKU.md">Kılavuzu</a>.</td>
</tr>
</table>

> **Ubden Engine.** Maestro, yapay zekâ ajan ekipleri için geliştirdiğimiz Ubden Engine altyapısıyla birlikte çalışır. [Buradan demo talep edebilirsiniz](https://www.ubden.com/services/software-development/products/engine).

> **Dil.** Arayüz, asistanın talimatları, kod yorumları ve ayrıntılı belgeler Türkçedir. README, [görsel kurulum kılavuzu](belgeler/gorsel-kilavuz.md), güvenlik politikası ve katkı kılavuzu İngilizce de vardır. Kayıt ve PR'ları iki dilde de açabilirsiniz.

## Kurmadan bakın

Konsolu örnek veriyle açar. Python 3.11 ya da üstü ister, hiçbir yere bağlanmaz.

```sh
git clone https://github.com/ubden/maestro
cd maestro
python3 -m venv .venv && . .venv/bin/activate
pip install aiohttp
python sunucu/posta/onizleme_konsol.py
```

<http://127.0.0.1:8765> adresini açın. Windows'ta etkinleştirme komutu `.venv\Scripts\activate`.

## Mimari

```mermaid
flowchart LR
    siz["Siz<br/>tarayıcı ya da telefon"]
    slack["Slack (isteğe bağlı)"]
    tunel["Cloudflare Tunnel ve Access<br/>(isteğe bağlı)"]
    subgraph pi["Raspberry Pi"]
        panel["Panel<br/>konsol, onay kartları, rutinler"]
        claude["Claude Code oturumu"]
        merkez["Merkez<br/>ajan kaydı ve görevler"]
        hafiza["Yerel hafıza"]
    end
    subgraph cihazlar["Cihazlarınız"]
        win["Windows ajanı"]
        lin["Linux ajanı"]
        sensei["SENSEI<br/>küçük ekranlı ikinci Pi"]
    end
    tv["Fire TV"]
    siz --> tunel --> panel
    siz -->|"SSH tüneli"| panel
    slack <--> panel
    panel <--> claude
    claude --> merkez
    claude --> hafiza
    win -->|"dışarı doğru WebSocket"| tunel
    lin --> tunel
    sensei --> tunel
    tunel -->|"/pwa/ajan"| merkez
    win -->|"ADB, aynı ağ"| tv
```

| Parça | Ne yapar | Kod |
|---|---|---|
| **Panel** (Python) | Konsolu sunar, Claude Code oturumunu açık tutar, onay kartlarını gösterir, rutinleri ve görev listesini yürütür | `sunucu/pi/panel/` |
| **Merkez** (Go) | Ajanları kaydeder, görev gönderir, masa penceresini aktarır | `sunucu/merkez/`, `sunucu/cmd/` |
| **Ajanlar** (Go) | Windows'ta tepsi simgeli servis, Linux'ta systemd servisi olarak çalışır. Dışarı doğru bağlanır, port açmaz | `ajan/` |
| **SENSEI** (Python) | İsteğe bağlı, 3,5" ekranlı ikinci Raspberry Pi: yüz, zamanlayıcı, alarm, duyuru | `sensei/` |
| **Fire TV uygulaması** (Kotlin) | İsteğe bağlı: Maestro'yu televizyonda gösterir, kumandayla konuşturur | `tv/` |

Ayrıntı: [`belgeler/mimari.md`](belgeler/mimari.md).

## Durum

Maestro, geliştirenlerin kendi kurulumunda her gün çalışıyor. Aşağıdaki tablo gerçek cihazda çalıştığı görüleni ve yalnız sınamalardan geçeni ayırır.

| Özellik | Gerçek cihaz | Yalnız sınama |
|---|:---:|:---:|
| Konsolda sohbet, tarayıcıdan ve telefondan onay kartı | ✓ | |
| Ajanlar: eşleştirme, komut, Claude Code görevi, imzalı kendiliğinden güncelleme | ✓ | |
| Windows'ta ekran görüntüsü, pencere, fare ve klavye | ✓ | |
| Pi ile ajan arasında dosya aktarımı (S3 ister) | ✓ | |
| Ajandan ajana aktarım, Wake-on-LAN | | ✓ |
| ADB ile Fire TV: durum, tuş, ses, uygulama, uyutma | ✓ | |
| Bas-konuşlu Fire TV uygulaması | | ✓ |
| Slack onay kartları | ✓ | |
| Slack özel iletisinden iş başlatma | | ✓ |
| Çift alkışla açılan masa penceresi | ✓ | |
| Masa penceresinde sesle onay | | ✓ |
| Kamerayla el kontrolü | | ✓ |
| SENSEI: yüz, zamanlayıcı, alarm, duyuru | ✓ | |
| Rutinler | | ✓ |
| Özel katmanımız olmadan `kur.sh` ile kurulum | | ✓ |

## Kurulum

**İlk kez mi kuruyorsunuz?** [Görsel kurulum kılavuzu](belgeler/gorsel-kilavuz.md) boş SD karttan ilk onaya ve ilk bağlı bilgisayara kadar resimlerle anlatır. Aşağıdaki adımlar kısa yoldur. Temiz kurulumu Debian 13 kabında ve yayımlanan `v0.8.0` ile Ubuntu 24.04'te (amd64, WSL) denedik, boş bir Raspberry Pi'de henüz denemedik: [neyi denedik, neyi denemedik](belgeler/gorsel-kilavuz.md#neyi-denedik-neyi-denemedik).

### Gerekenler

- 64 bit Raspberry Pi OS (Debian 13) kurulu Raspberry Pi 5. systemd'li, 64 bit başka Debian türevlerinde de çalışması beklenir ama biz onları kullanmıyoruz.
- En az 4 GB bellek, Python 3.11 ya da üstü, `git`, `curl`, `sudo`.
- [Claude Code](https://code.claude.com/docs/en/setup) ve kendi Claude aboneliğiniz ya da kendi API anahtarınız. Maestro bunu içermez.
- İşleri onaylamak için: Cloudflare'de kendi alan adınız ve [Access](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/) ya da bir Slack çalışma alanı. **İkisi de yoksa Maestro konuşur ve okur ama onay kartları yalnız reddedilebilir.**

### 1. Maestro'yu Pi'ye kurun

Maestro'yu çalıştıracak kullanıcıyla girin. Root kullanmayın.

```sh
sudo apt install -y git curl python3-venv
curl -fsSL https://claude.ai/install.sh | bash
~/.local/bin/claude          # bir kez giriş yapın, /exit ile çıkın
git clone https://github.com/ubden/maestro maestro-kaynak
sh maestro-kaynak/sunucu/pi/kur.sh
```

`kur.sh` ayar dosyasını yazar, son imzalı etiketteki program dosyalarını kurar, merkezi son sürümden indirir ve iki kullanıcı servisi başlatır: `maestro-panel` ve `maestro-merkez`. İstediğiniz zaman yeniden çalıştırabilirsiniz. Depoyu `~/maestro` klasörüne klonlamayın: orası asistanın çalışma alanıdır, betik bu durumda durur.

### 2. Konsolu açın

Panel yalnız Pi'nin kendisinden erişilir. Bilgisayarınızda:

```sh
ssh -N -L 8081:127.0.0.1:8081 <kullanıcı>@<pi>
```

<http://127.0.0.1:8081> adresini açıp merhaba deyin.

### 3. Onayı ve uzaktan erişimi açın

1. Alan adınız için yalnız sizin e-posta adresinize izin veren bir Access uygulaması açın. `/pwa/ajan` yolu için **Bypass** politikalı ikinci bir uygulama ekleyin: ajanlar orada kendi belirteçleriyle doğrulanır.
2. Pi'de bir Cloudflare Tunnel kurun ve alan adına şu sırayla iki kural verin: `^/pwa/ajan` yolu `http://localhost:8085`'e, kalan her şey `http://localhost:8081`'e.
3. Değerleri `/etc/maestro/ops.env` dosyasına yazın (`sudoedit /etc/maestro/ops.env`), sonra `systemctl --user restart maestro-panel` çalıştırın:

```ini
MAESTRO_KONSOL_ADRES=maestro.example.com
MAESTRO_CF_TAKIM=takiminiz.cloudflareaccess.com
MAESTRO_CF_AUD=<Access uygulamasının hedef kitle etiketi>
MAESTRO_SAHIP_EPOSTA=siz@example.com
```

Tık tık anlatımı: [görsel kılavuz, 6. adım](belgeler/gorsel-kilavuz.md#6-onay-yolunu-kurun). Slack seçeneği ve sorun giderme: [`belgeler/kurulum.md`](belgeler/kurulum.md).

### 4. Bilgisayar ekleyin

Pi'de kod alın. Kod 8 karakterdir, bir kez kullanılır ve 15 dakika geçerlidir.

```sh
maestro-ajan kod --ad "Ofis PC"
```

Sisteminize uygun ajanı [son sürümden](https://github.com/ubden/maestro/releases/latest) indirin, sonra:

```powershell
# Windows, yönetici PowerShell'inde
.\maestro-ajan-istemci-<sürüm>-windows-amd64.exe kur --merkez https://maestro.example.com/pwa/ajan --kod <KOD> --guncelleme-kapali
```

```sh
# Linux
chmod +x maestro-ajan-istemci-<sürüm>-linux-amd64
sudo ./maestro-ajan-istemci-<sürüm>-linux-amd64 servis-kur --merkez https://maestro.example.com/pwa/ajan --kod <KOD> --kullanici "$USER" --guncelleme-kapali
```

`maestro-ajan liste` ile denetleyin. Linux'ta `--kullanici` görevlerin hangi hesapla çalışacağını belirler. Vermezseniz `sudo`'yu çağıran hesap kullanılır; root olarak giriş yaptıysanız görevler root olarak çalışır. `--guncelleme-kapali` seçeneğini yalnız ajan güncellemesi için S3 kurduysanız çıkarın.

### Yeni kurulumda bilinen eksikler

- Ajanlar kendini yalnız merkezde imzalı sürümleri tutan bir S3 deposu varsa günceller. S3 yoksa ajanları elle güncellersiniz: [adımlar](belgeler/kurulum.md#6-ajanlar).
- Dosya aktarımı S3 ister.
- Konsoldaki eller serbest konuşma, kurulumun henüz indirmediği ses algılama dosyalarını ister. Yazışma onlarsız çalışır.
- Uyandırma sözcüğü servisini, web terminalini, SENSEI'yi ve TV uygulamasını `kur.sh` kurmaz; her birinin kendi kılavuzu vardır.
- Asistanın becerilerinin çoğu Türkçe yazılmıştır.

## Ayarlar

Maestro her ayarı şu sırayla arar: konsoldan kaydedilen değer (Ortak ister), `/etc/maestro/ops.env`, ortam değişkeni, koddaki varsayılan. `maestro-ayar listele` bütün ayarları, değerlerini ve nereden geldiklerini gösterir; gizli değerlerde yalnız var ya da yok yazar. Gizli değerler yalnız root'un okuyabildiği `/etc/maestro/gizli.env` dosyasında durur.

| Ayar | Varsayılan | Anlamı |
|---|---|---|
| `MAESTRO_KULLANICI` | `kur.sh` yazar | Maestro'yu çalıştıran Linux kullanıcısı |
| `MAESTRO_KUMELER` | boş | Açılacak bütünleşmeler: `ortak`, `engine`, `slack`, `posta`, `s3`, `grafana`, `zabbix`, `github`, `ses` |
| `MAESTRO_KONSOL_ADRES` | boş (yalnız bu cihaz) | Konsolun dışarıya açık alan adı |
| `MAESTRO_CF_TAKIM`, `MAESTRO_CF_AUD`, `MAESTRO_SAHIP_EPOSTA` | boş (onaylar kapalı) | Cloudflare Access takımı, hedef kitlesi ve sahip |
| `MAESTRO_HITAP` | `Efendim` | Maestro'nun size hitabı |
| `MAESTRO_SAAT_DILIMI` | cihazın saat dilimi | Saatler ve rutinler için saat dilimi |
| `MAESTRO_SES` | boş (ses kapalı) | ElevenLabs ses kimliği |

Kimin onaylayabileceğini ve güncellemenin nereden geleceğini belirleyen ayarlar konsoldan hiçbir zaman değiştirilemez. Tam liste: [`belgeler/ayarlar.md`](belgeler/ayarlar.md).

## İsteğe bağlı bütünleşmeler

Buradakilerin hepsi kapalı gelir. Maestro hiçbiri olmadan çalışır.

| Bütünleşme | Ne ekler | Yoksa |
|---|---|---|
| **Ortak**, ortak hafıza servisimiz | Paylaşılan hafıza ve belgeler, konsoldan ayar | Pi'de yerel hafıza, ayarlar `ops.env`'de |
| **S3 uyumlu depolama** | Dosya aktarımı, ajanların kendini güncellemesi | Ajanlar elle güncellenir |
| **Engine**, ajan ekibi sunucumuz | İşi başka yapay zekâ ajanlarına devretme | İşi Maestro kendisi yapar |
| **Infisical** | Gizli değerler kasadan gelir | Gizli değerler `/etc/maestro/gizli.env`'de |
| **Slack** | Kendi özel iletinizde onay ve bildirim | Onaylar konsolda |
| **ElevenLabs** | Konuşma tanıma ve seslendirme | Yalnız yazı |
| **Microsoft 365, Zabbix, Grafana, GitHub** | Önizlemeli posta taslağı, alarm, pano, depo | Kullanılamaz |

Ortak ve Engine kendi servislerimizdir ve şu an herkese açık değildir. Bağlantı noktaları koddadır ama o servisler olmadan kullanamazsınız.

## Bizim kurulumumuzun farkı

Maestro'yu biz de bu depodan kullanıyoruz; tek ekimiz var. Yalnız bizim altyapımızda anlamı olan betikler ve notlar ayrı bir özel depodadır (`ubden-deploys`) ve güncelleyici onları üste kurar. Hafıza ve belgeler Ortak'ta, S3 üzerinde durur. Gizli değerler bir kasadadır.

**Bunların hiçbiri size gerekmez.** Sizin kurulumunuzda hafıza Pi'de (`~/maestro/hafiza`), ayarlar `/etc/maestro/ops.env`'de, gizli değerler `/etc/maestro/gizli.env`'de durur. Size ait hiçbir şey bu depoya girmez. Yalnız size özel betikleri kendi özel deponuzda tutun; güncelleyici onu da aynı biçimde üste kurabilir. Hangi verinin nerede durduğu: [`belgeler/ayarlar.md`](belgeler/ayarlar.md#hangi-veri-nerede-durur).

**Bu depoda kişisel veri yoktur.** Sınamalardaki ve örneklerdeki adlar, şirketler, adresler ve kimlikler uydurmadır. Gerçek görünen bir şey bulursanız lütfen [özel olarak bildirin](SECURITY.md).

## Güncelleme

- **Pi.** Kendiliğinden hiçbir şey kurulmaz. `maestro-guncelle fark` neyin değişeceğini gösterir, `sudo -v && maestro-guncelle uygula` kurar, `maestro-guncelle geri-al` geri döner. Güncelleyici yalnız imzalı etiketle yayımlanmış commit'i kabul eder; imzayı depodaki bir dosyayla değil, Pi'nizdeki `/etc/maestro/guncelle-imzacilar` ile denetler. Sürüm notu isterse güncellemeden sonra `kur.sh` betiğini yeniden çalıştırın: merkezi ve Python paketlerini o yeniler.
- **Ajanlar.** Yalnız geçerli Ed25519 imzası taşıyan sürümü kabul eder, eski sürüme inmez, yeni sürüm açılmazsa öncekine döner.
- **SENSEI ve TV uygulaması** elle güncellenir.

Çatallar kendi imza anahtarını kullanabilir ya da denetimi kapatabilir: [`belgeler/guncelleme.md`](belgeler/guncelleme.md).

## Güvenlik

Maestro bağlı her bilgisayarda komut çalıştırabilir. Kurmadan önce şunları bilin:

- **Pi her şeyin anahtarıdır.** Panel, Claude ve betikler aynı Linux kullanıcısıyla çalışır. O kullanıcıyı yöneten, Maestro'yu ve bağlı bütün ajanları yönetir. Pi'yi başkasıyla paylaşmayın.
- **Sınır onay kartıdır.** Gündelik okumalar ve küçük işler kartsız yürür, gerisi sizi bekler. Onaylamadan önce karttaki komutu okuyun.
- **Claude yanıltılabilir:** bir web sayfasındaki, iletideki ya da dosyadaki metin onu yönlendirebilir. Varsayılan izinleri sıkı, otomatik onayı dar tutun.
- Riskli kartı işin yapılacağı bilgisayardan değil, başka bir cihazdan onaylayın.

Modelin tamamı ve sınırları: [`belgeler/guvenlik-modeli.md`](belgeler/guvenlik-modeli.md). Açık bildirmek için: [`SECURITY.md`](SECURITY.md).

## Katkı

Hata kaydı, düzeltme, çeviri ve cihaz deneyimi beklenir. Sınamaların nasıl koşulacağı, commit'lerin nasıl imzalanacağı ve PR'ınızın izleyeceği yol: [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Lisans

[Apache Lisansı 2.0](LICENSE). Üçüncü taraf parçalar: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

Ubden, Maestro ve SENSEI adları ile logolar lisansa dahil değildir. Değiştirilmiş bir sürüm yayımlıyorsanız kendi adınızı kullanın: [`TRADEMARKS.md`](TRADEMARKS.md).

Maestro'nun Anthropic ile bağlantısı yoktur. Claude Code, Anthropic'in koşullarıyla ve kendi hesabınızla kurup kullandığınız ayrı bir üründür. Başkalarına hizmet veren bir şey kuruyorsanız API anahtarı kullanın.
