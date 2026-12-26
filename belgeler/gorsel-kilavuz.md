# Görsel kurulum kılavuzu

[English](visual-guide.md)

Boş bir SD karttan başlar; sonunda konsolda sohbet eder, ilk işinizi kartla onaylar ve ilk bilgisayarınızı bağlarsınız. Linux bilmeniz gerekmez. Her adımda ne yapacağınız, ne görmeniz gerektiği ve olmadıysa nereye bakacağınız yazar. Kısa yol [README](../README.tr.md#kurulum)'de, her ayrıntı [`kurulum.md`](kurulum.md)'dedir.

**Elinizde olması gerekenler:** Raspberry Pi 5 (4 GB ya da üstü), güç kaynağı, microSD kart, kartı yazacak bir bilgisayar, ücretli bir Claude planı ya da Anthropic API anahtarı. Onay verebilmek için ayrıca Cloudflare'e bağlı bir alan adı ya da bir Slack çalışma alanı.

**Önce şuna bakın:** [Sürümler sayfasında](https://github.com/ubden/maestro/releases) en az bir sürüm olmalı. Yoksa 4. adımdaki `kur.sh` tamamlanamaz, çünkü program dosyalarını imzalı etiketten, merkezi de sürümden alır.

Kılavuzun hangi bölümünün gerçekten denendiği en sonda yazar: [Neyi denedik, neyi denemedik](#neyi-denedik-neyi-denemedik).

Örneklerdeki değerleri kendinizinkiyle değiştirin:

| Örnek | Anlamı |
|---|---|
| `deniz` | Pi'deki kullanıcı adınız |
| `maestro.local` | Pi'nin ev ağındaki adı |
| `maestro.example.com` | Konsolun internetteki adresi |
| `siz@example.com` | Access'e giriş yapacağınız e-posta |
| `takiminiz` | Cloudflare Zero Trust takım adınız |

Dokuz adım var:

| Adım | Nerede |
|---|---|
| [1. SD kartı hazırlayın](#1-sd-kartı-hazırlayın) | Bilgisayarınızda |
| [2. Pi'ye bağlanın](#2-piye-bağlanın) | Bilgisayarınızda |
| [3. Claude Code'u kurun](#3-claude-codeu-kurun) | Pi'de |
| [4. Maestro'yu kurun](#4-maestroyu-kurun) | Pi'de |
| [5. Konsolu açın](#5-konsolu-açın) | Bilgisayarınızda |
| [6. Onay yolunu kurun](#6-onay-yolunu-kurun) | Cloudflare'de ve Pi'de |
| [7. İlk kartı onaylayın](#7-ilk-kartı-onaylayın) | Konsolda |
| [8. İlk bilgisayarı bağlayın](#8-ilk-bilgisayarı-bağlayın) | Pi'de ve o bilgisayarda |
| [9. Güncelleyin, gerekirse geri dönün](#9-güncelleyin-gerekirse-geri-dönün) | Pi'de |

## 1. SD kartı hazırlayın

[Raspberry Pi Imager](https://www.raspberrypi.com/software/)'ı bilgisayarınıza kurun, kartı takın ve sekmeleri sırayla geçin:

| Sekme | Seçiminiz |
|---|---|
| **Device** | Raspberry Pi 5 |
| **OS** | Raspberry Pi OS Lite, 64 bit. Masaüstlü 64 bit sürüm de olur |
| **Storage** | SD kartınız. **Kartın içindekiler silinir**; listede doğru aygıtı seçtiğinize bakın |
| **Customisation** | Hostname: `maestro`. User: `deniz` ve güçlü bir parola. Wi-Fi: kablo kullanmayacaksanız ağınız. Remote access: **Enable SSH** açık, **Use password authentication** seçili |
| **Writing** | **Write**, sonra silme uyarısını onaylayın |

**Ne görmelisiniz:** Yazma bitince **Done** sekmesi açılır. **Finish** deyin, kartı Pi'ye takın ve Pi'ye güç verin.

**Olmadıysa:** Ekran adları sürümden sürüme değişebilir; güncel anlatım [Raspberry Pi'nin kendi belgesindedir](https://www.raspberrypi.com/documentation/computers/getting-started.html). Customisation sekmesini atladıysanız kartı yeniden yazın: SSH açık değilse sonraki adım çalışmaz.

## 2. Pi'ye bağlanın

Bilgisayarınızda bir terminal açın (Windows'ta PowerShell):

```sh
ssh deniz@maestro.local
```

İlk bağlantıda anahtarı tanımadığını söyler; `yes` yazın, sonra parolanızı girin. Parola yazılırken ekranda görünmez. Ardından Pi'de sistemi güncelleyin ve gereken paketleri kurun:

```sh
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git curl python3-venv
uname -m && python3 --version
```

**Ne görmelisiniz:** Komut satırı `deniz@maestro` ile başlar. Son komut `aarch64` ve `Python 3.11` ya da üstü bir sürüm yazar.

**Olmadıysa:**

- `maestro.local` bulunamıyor: Pi'nin açılması için birkaç dakika bekleyin. Olmazsa modeminizin cihaz listesinden IP adresini bulup onunla girin, örneğin `ssh deniz@192.168.1.20`.
- `Connection refused`: SSH açılmamış. 1. adımı yineleyin.
- `aarch64` yerine `armv7l` yazıyor: 32 bit sistem kurulmuş. Kartı 64 bit sürümle yeniden yazın.

## 3. Claude Code'u kurun

Maestro'nun yanıtlarını Claude Code üretir. Pi'de, `sudo` kullanmadan:

```sh
curl -fsSL https://claude.ai/install.sh | bash
~/.local/bin/claude
```

Pi'de tarayıcı olmadığı için giriş adresi terminalde yazar. Adresi bilgisayarınızın tarayıcısında açın, giriş yapın, verilen kodu terminaldeki `Paste code here if prompted` satırına yapıştırın. Giriş bitince `/exit` yazarak çıkın.

**Ne görmelisiniz:** `~/.local/bin/claude --version` bir sürüm numarası yazar; `~/.local/bin/claude` yeniden açıldığında giriş istemez.

**Olmadıysa:** Ücretsiz Claude planı Claude Code'u kapsamaz. Giriş sorunları için [Claude Code belgesine](https://code.claude.com/docs/en/authentication), uzun ömürlü belirteç kullanmak için [`kurulum.md`](kurulum.md#1-claude-code)'ye bakın.

## 4. Maestro'yu kurun

Pi'de, `deniz` kullanıcısıyla (root olmadan):

```sh
git clone https://github.com/ubden/maestro maestro-kaynak
sh maestro-kaynak/sunucu/pi/kur.sh
```

Betik gerektiğinde `sudo` parolanızı sorar. Ne yaptığı [`kurulum.md`](kurulum.md#2-maestro)'de adım adım yazar.

**Ne görmelisiniz:** Temiz bir Debian 13 kabındaki denememizin çıktısı şöyle:

```text
1/5 ayar ve güven dosyaları: /etc/maestro
2/5 program dosyaları (kurulum haritası)
  eklendi:     ~/maestro-panel/static/tv.js
  eklendi:     ~/maestro-panel/static/yedek.js
Tamam: 278 dosya kuruldu.
3/5 Python ortamı ve üçüncü taraf dosyaları
4/5 merkez: /usr/local/bin/maestro-merkez
5/5 servisler
Eksik: Claude Code (~/.local/bin/claude). Kurup 'claude' ile giriş yapmadan Maestro yanıt vermez.
Tamam. Konsol: http://127.0.0.1:8081
```

Dosya sayısı sürüme göre değişir. Kapta Claude Code yoktu; 3. adımı yaptıysanız `Eksik:` satırı çıkmaz. Şimdi iki servisi denetleyin:

```sh
systemctl --user status maestro-panel maestro-merkez
curl -s http://127.0.0.1:8085/pwa/ajan/saglik
```

İki servis de `active (running)` olmalı. İkinci komut `{"ok":true,"surum":"…"}` yazar.

**Olmadıysa:** Sorunu giderip `kur.sh`'yi yeniden çalıştırın; var olan ayarınıza dokunmaz.

| Yazan | Yapılacak |
|---|---|
| `imzacılar dosyası yok … Hiçbir şey çekilmedi, kurulmadı` | Klonunuz eski, imza anahtarı yok. `git -C ~/maestro-kaynak pull` ile yenileyip yeniden deneyin |
| `geçerli imzalı etiket yok; hiçbir şey kurulmadı` | Güncelleyici, Pi'nizin güvendiği bir anahtarla imzalanmış etiket bulamadı. Kendi çatalınızı izliyorsanız etiketi sizin imzalamanız gerekir: [Çatallar](guncelleme.md#çatallar) |
| `kur.sh: sürüm özetleri alınamadı` | Yayımlanmış sürüm yok ya da GitHub'a ulaşılamıyor. Merkezi [kaynaktan derleyebilirsiniz](kurulum.md#kaynaktan-derleme-ve-çatal) |
| `bu klon ~/maestro klasöründe` | Orası asistanın çalışma alanıdır: `mv ~/maestro ~/maestro-kaynak` |
| Başka bir ileti | [Sorun giderme tablosu](kurulum.md#sorun-giderme) |

## 5. Konsolu açın

Panel yalnız Pi'nin kendisini dinler; ev ağınızdan bile doğrudan açılmaz. **Bilgisayarınızda** yeni bir terminal açıp bir SSH tüneli kurun:

```sh
ssh -N -L 8081:127.0.0.1:8081 deniz@maestro.local
```

Parolayı girince komut hiçbir şey yazmadan bekler; pencereyi açık bırakın. Tarayıcıda <http://127.0.0.1:8081> adresini açın ve alttaki kutuya "Merhaba" yazın.

**Ne görmelisiniz:**

<p align="center"><img src="gorseller/ilk-acilis.png" width="820" alt="Kurulumdan sonraki ilk açılış: üstte kırmızı Onaylar kapalı uyarısı, altta boş sohbet"></p>

Üstteki kırmızı **Onaylar kapalı** uyarısı hata değildir, 6. adımda kalkar. O zamana kadar sohbet edebilir, onay veremezsiniz.

**Ofis** ve **Onaylar** düğmelerindeki `–` işareti, bizim herkese açık olmayan Ortak servisimizin bağlı olmadığını söyler. Maestro onsuz çalışır. En altta **Altyapı tamam** yazmalı; tünel ve web terminali, kenar çubuğundaki Altyapı listesinde "kurulmadı" diye görünür ve uyarı sayılmaz.

**Olmadıysa:**

- Sayfa açılmıyor: SSH penceresi kapanmış olabilir. `Address already in use` yazıyorsa bilgisayarınızda 8081 doludur; komutta `-L 8082:127.0.0.1:8081` kullanıp <http://127.0.0.1:8082> adresini açın.
- "mesaj gönderilemedi: … `.local/bin/claude`" yazıyor: 3. adım eksik kalmış.
- Yanıt gelmiyor: Pi'de `journalctl --user -u maestro-panel -n 50` çıktısına bakın.

## 6. Onay yolunu kurun

Onayı yalnız siz verebilmelisiniz. Bunun için konsol, Cloudflare Access'in kim olduğunuzu doğruladığı bir adresten açılır. SSH tünelinden bilerek onay verilemez.

Alan adınız yoksa [Slack ile onay](kurulum.md#4b-onay-slack) seçeneğini kullanıp 7. adıma geçebilirsiniz; ama 8. adımda bilgisayar bağlamak için de Pi'ye giden bir `https` adresi gerekir.

```mermaid
flowchart LR
    siz["Tarayıcınız ya da<br/>telefonunuz"] --> access{"Cloudflare Access<br/>siz misiniz?"}
    ajan["Bağlı bilgisayar<br/>(ajan)"] -->|"/pwa/ajan<br/>girişsiz (Bypass)"| tunel["Cloudflare Tunnel"]
    access -->|"evet"| tunel
    tunel --> cf
    subgraph pi["Raspberry Pi"]
        cf["cloudflared"]
        merkez["Merkez<br/>127.0.0.1:8085"]
        panel["Panel<br/>127.0.0.1:8081"]
        cf -->|"1. kural: ^/pwa/ajan"| merkez
        cf -->|"2. kural: geri kalan her şey"| panel
    end
```

Menü adları [Cloudflare'in belgelerinden](https://developers.cloudflare.com/cloudflare-one/) alınmıştır ve değişebilir. Sırayı bozmayın: kapıyı (Access) yoldan (tünel) önce kurarsanız konsolunuz bir an bile korumasız kalmaz.

**a. Takım adı.** [Cloudflare panelinde](https://dash.cloudflare.com/) **Zero Trust**'ı açın ve bir takım adı seçin. Ücretsiz plan yeterlidir, yine de ödeme bilgisi sorar ([belge](https://developers.cloudflare.com/cloudflare-one/setup/)).

**b. Konsolun kapısı.** **Zero Trust → Access controls → Applications → Create new application → Self-hosted and private → Add public hostname** ([belge](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)):

- Adres: `maestro.example.com`, yol boş.
- Politika: Action **Allow**, kural **Emails** = `siz@example.com`. Başka kimseyi eklemeyin. Yeni hesaplarda giriş Cloudflare hesabınızla yapılır; bunun yerine e-postanıza kod gelsin isterseniz **Zero Trust → Integrations → Identity providers** altından **One-time PIN** ekleyin.
- Kaydedin. Uygulamayı **Edit** ile açıp **Additional settings** altındaki **Application Audience (AUD) Tag** değerini kopyalayın.

**c. Ajanların yolu.** Aynı yerden ikinci bir uygulama açın: adres `maestro.example.com`, yol `/pwa/ajan`, politika Action **Bypass**, kural **Everyone**. Ajan bir programdır, giriş sayfasını geçemez; bu yolda kendi belirteciyle doğrulanır.

**d. Tünel.** **Networking → Tunnels → Create a tunnel** ([belge](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/)). İşletim sistemi olarak Debian ve arm64 seçin, verilen kurulum komutunu Pi'de çalıştırın. Komutun içindeki uzun belirteç tünelinizin anahtarıdır; kimseyle paylaşmayın. Tünelin durumu `Healthy` olmalı.

**e. Yollar.** Tünelin **Routes** sekmesinde **Add route → Published application** ile iki yol ekleyin. İlk uyan kural geçerlidir, bu yüzden ajan yolu üstte olmalı:

| Sıra | Adres | Yol (path) | Service URL |
|---|---|---|---|
| 1 | `maestro.example.com` | `^/pwa/ajan` | `http://localhost:8085` |
| 2 | `maestro.example.com` | boş | `http://localhost:8081` |

**f. Maestro'ya bildirin.** Pi'de ayar dosyasını açın:

```sh
sudoedit /etc/maestro/ops.env
```

Var olan satırlara dokunmadan şunları ekleyin. Adresi `https://` olmadan yazın:

```ini
MAESTRO_KONSOL_ADRES=maestro.example.com
MAESTRO_CF_TAKIM=takiminiz.cloudflareaccess.com
MAESTRO_CF_AUD=<b adımında kopyaladığınız AUD değeri>
MAESTRO_SAHIP_EPOSTA=siz@example.com
```

Kaydedin (nano'da Ctrl+O, Enter, Ctrl+X) ve paneli yeniden başlatın:

```sh
systemctl --user restart maestro-panel
```

**Ne görmelisiniz:** İki adresi tarayıcıda açın:

- `https://maestro.example.com` önce Access girişini, sonra konsolu gösterir. Kırmızı **Onaylar kapalı** uyarısı artık yoktur.
- `https://maestro.example.com/pwa/ajan/saglik` giriş istemeden `{"ok":true,"surum":"…"}` yazar.

**Olmadıysa:**

| Belirti | Neden |
|---|---|
| "Oturum doğrulanamadı, sayfayı yenileyin" | `ops.env` değerlerinden biri yanlış. `MAESTRO_KONSOL_ADRES` tarayıcıdaki adla aynı olmalı, `MAESTRO_CF_TAKIM` `.cloudflareaccess.com` ile bitmeli |
| "Bu bağlantı Cloudflare Access ile doğrulanmadı" | Konsolu hâlâ `127.0.0.1` adresinden açıyorsunuz |
| `/pwa/ajan/saglik` giriş sayfası gösteriyor | c adımındaki Bypass uygulaması eksik ya da yolu yanlış |
| `/pwa/ajan/saglik` "404" yazıyor | Tünel yollarının sırası ters: `^/pwa/ajan` üstte olmalı |

**8081 portunu Access olmadan internete açmayın.** Konsola giren, bağlı bütün bilgisayarlarınızda komut çalıştırabilir.

## 7. İlk kartı onaylayın

Konsolu `https://maestro.example.com` adresinden açın ve zararsız bir iş isteyin:

> maestro klasöründe deneme.txt adında boş bir dosya oluştur.

**Ne görmelisiniz:** Dosya oluşturmak bir değişikliktir, bu yüzden Maestro durur ve sorar:

<p align="center"><img src="gorseller/onay-karti.png" width="530" alt="İlk onay kartı: çalışacak komut, altında Onayla ve Reddet düğmeleri"></p>

Kartta çalışacak komutun kendisi yazar. Kararınızı Maestro'nun açıklamasına değil **komuta bakarak** verin, sonra **Onayla** deyin. Kart "Onaylandı" olur, Maestro işi yapıp sonucu yazar. Komut her seferinde aynı olmayabilir; Claude aynı işi başka bir araçla da yapabilir. Pi'de denetleyin:

```sh
ls -l ~/maestro/deneme.txt
```

Arkada olan şudur:

```mermaid
sequenceDiagram
    actor S as Siz
    participant M as Maestro
    participant K as Onay kapısı
    S->>M: İş isteği
    M->>K: Çalıştırmak istediği komut
    alt yalnız okuyor ya da izin listesinde
        K-->>M: Kartsız geçer
    else başka her şey
        K->>S: Onay kartı
        S-->>K: Onayla ya da Reddet
        Note over S,K: 5 dakika yanıt yoksa reddedilir
        K-->>M: Karar
    end
    M->>S: Sonuç
```

Aynı kart telefonunuzda da açılır; adres ve giriş aynıdır:

<p align="center"><img src="gorseller/konsol-telefon.png" width="300" alt="Konsol telefonda: sohbet ve onay kartı"></p>

**Olmadıysa:** Kart aşağıdaki gibi soluk bir **Onayla** düğmesiyle geliyorsa 6. adım tamamlanmamıştır; **Reddet** her zaman çalışır.

<p align="center"><img src="gorseller/onay-kapali.png" width="530" alt="Access ayarlanmadan önceki kart: Onayla düğmesi soluk, üstte Onaylar kapalı uyarısı"></p>

Hangi işlerin kart açtığı: [konsol](konsol.md#onay-kartı). Kartın sizi neden koruduğu ve nerede koruyamadığı: [güvenlik modeli](guvenlik-modeli.md#onay-kapısı).

## 8. İlk bilgisayarı bağlayın

Bağlayacağınız bilgisayara "ajan" adlı küçük bir program kurulur. Pi'de bir eşleştirme kodu alın; ad size kalmış:

```sh
maestro-ajan kod --ad "Ofis PC"
```

```text
Eşleştirme kodu: 6ESQM58Y
Geçerlilik: 2026-12-24 06:29:23 (tek kullanımlık)
```

Kod 15 dakika geçerlidir. [Son sürümden](https://github.com/ubden/maestro/releases/latest) sisteminize uyan ajanı indirin ve terminalde indirdiğiniz klasöre geçin (Windows'ta genellikle `cd $HOME\Downloads`). Komutlardaki `<sürüm>` ve `<KOD>` yerine kendi değerlerinizi yazın.

**Windows** (PowerShell'i "Yönetici olarak çalıştır" ile açın):

```powershell
Get-FileHash .\maestro-ajan-istemci-<sürüm>-windows-amd64.exe
.\maestro-ajan-istemci-<sürüm>-windows-amd64.exe kur --merkez https://maestro.example.com/pwa/ajan --kod <KOD> --guncelleme-kapali
```

İlk komutun yazdığı özet, sürüm sayfasındaki `SHA256SUMS` dosyasındakiyle aynı olmalı. Dosya kod imzalama sertifikası taşımadığı için Windows "bilinmeyen yayıncı" uyarısı verir. Kurulum ajan için bir güvenlik duvarı kuralı ekler; mikrofon, kamera ve masa penceresi izinleri kapalı başlar, dilerseniz sonra konsoldan açarsınız.

**Linux** (Raspberry Pi gibi 64 bit ARM cihazlarda dosya adı `linux-arm64` ile biter):

```sh
sha256sum maestro-ajan-istemci-<sürüm>-linux-amd64
chmod +x maestro-ajan-istemci-<sürüm>-linux-amd64
sudo ./maestro-ajan-istemci-<sürüm>-linux-amd64 servis-kur --merkez https://maestro.example.com/pwa/ajan --kod <KOD> --kullanici "$USER" --guncelleme-kapali
```

Görevler `--kullanici` ile verdiğiniz hesapla çalışır. `--guncelleme-kapali`, S3 depolaması olmayan kurulum içindir: S3 yoksa ajan kendini güncelleyemez, yeni sürümü siz kurarsınız ([ayrıntı](kurulum.md#6-ajanlar)).

**Ne görmelisiniz:** Pi'de iki komutla denetleyin. Alttaki örnek, denememizdeki Linux ajanının satırıdır; sizde verdiğiniz ad yazar:

```sh
maestro-ajan liste
maestro-ajan calistir --ajan "Ofis PC" -- hostname
```

```text
AD      KİMLİK           DURUM      VARSAYILAN  SİSTEM       HOST       SÜRÜM       GÜNCELLEME  SON GÖRÜLME
Sunucu  aj_000000000001  çevrimiçi  evet        linux/amd64  sunucu-01  gelistirme  kapalı      2026-12-24 06:14:24
```

Durum **çevrimiçi** olmalı, ikinci komut o bilgisayarın adını yazmalı. Konsolda **Ajanlar** penceresi aynı bilgiyi gösterir. Artık sohbette "Ofis PC'de boş disk alanı ne kadar?" diye sorabilirsiniz.

<p align="center"><img src="gorseller/ajanlar-genis.png" width="820" alt="Ajanlar penceresi: bağlı dört cihaz, üçü çevrimiçi"></p>

Sonraki bilgisayarlar için Pi'de kod almanız gerekmez: penceredeki **Ajan ekle** kodu üretir, kurulum komutunu kodunuz ve adresinizle doldurup verir ve ajanı indireceğiniz sayfaya bağlantı koyar. S3 kurduysanız ajanı kendisi indiren daha kısa bir komut gösterir.

**Olmadıysa:**

- Kayıt sırasında bir giriş sayfası ya da HTML hatası: 6. adımın c bölümüne (Bypass) dönün.
- `eşleştirme kodu geçersiz, süresi dolmuş ya da kullanılmış`: Pi'de yeni kod alın.
- Ajan çevrimdışı: Linux'ta o bilgisayarda `systemctl status maestro-ajan` çıktısına bakın; öteki durumlar için [sorun giderme](kurulum.md#sorun-giderme).

## 9. Güncelleyin, gerekirse geri dönün

Pi'de hiçbir şey kendiliğinden güncellenmez. Önce ne değişeceğine bakın:

```sh
maestro-guncelle fark
```

Yeni bir şey yoksa çıktı şöyle biter:

```text
toplam 278 dosya: 278 aynı
Pi depoyla aynı.
```

Değişiklik varsa kurun, sonucu görün:

```sh
sudo -v && maestro-guncelle uygula
maestro-guncelle durum
```

**Ne görmelisiniz:** `durum` çıktısının son satırlarında `uygula` ve `tamam` yazar. Güncelleyici yalnız imzalı sürümü kurar ve değişen servisleri kendisi yeniden başlatır. Sürüm notu isterse `kur.sh`'yi yeniden çalıştırın; merkezi ve Python paketlerini o yeniler.

**Olmadıysa:** Son güncellemeyi geri alın:

```sh
sudo -v && maestro-guncelle geri-al
```

Henüz hiç güncelleme yapmadıysanız geri dönülecek bir sürüm yoktur. `geri-al` bunu söyleyip durur ve hiçbir dosyaya dokunmaz.

Çıkış kodları, çatallar ve kendi imza anahtarınız: [`guncelleme.md`](guncelleme.md).

## Bundan sonra

- Hitabı, saat dilimini ve öteki ayarları değiştirin: [`ayarlar.md`](ayarlar.md).
- Konsolda **Ayarlar → İzinler ve onaylar**'a bakın. **Otomatik onay** açıkken gündelik komutlar size sorulmadan çalışır; [ne yaptığını okumadan](konsol.md#otomatik-onay) açmayın.
- Yüzü olan ikinci bir cihaz kurun: [SENSEI](../sensei/BENIOKU.md). Televizyona taşıyın: [Fire TV](../tv/BENIOKU.md).
- Kurulumunuzu genişletmeden önce [güvenlik modelini](guvenlik-modeli.md) okuyun.

<p align="center"><img src="gorseller/ayarlar-genis.png" width="820" alt="Ayarlar penceresi, İzinler ve onaylar sayfası: otomatik onay kapalı"></p>

## Neyi denedik, neyi denemedik

Maestro bizim Pi'mizde her gün çalışıyor; hangi özelliğin gerçek cihazda görüldüğü [README'deki Durum tablosundadır](../README.tr.md#durum). Bu kılavuzun anlattığı **sıfırdan kurulum** ise boş bir Pi'de baştan sona yapılmadı:

| Bölüm | Durum |
|---|---|
| `kur.sh`'nin durduğu yerler, program dosyaları, Python ortamı, yeniden çalıştırma | Temiz Debian 13 kabında (amd64) denendi |
| Panelin ve merkezin yanıtı, `maestro-guncelle fark` ve `durum`, eşleştirme kodu | Aynı kapta denendi |
| Linux ajanının kaydı, komut çalıştırma | Aynı kapta denendi; servis olarak kurulmadan, `http://127.0.0.1` üstünden |
| arm64'te temiz kurulum, SD karttan başlayarak | **Denenmedi** |
| systemd servislerinin açılışı, yeniden başlatmadan sonra da | Yayımlanan `v0.8.0` ile temiz Ubuntu 24.04'te (amd64, WSL) denendi |
| Claude Code girişi | **Denenmedi**; Claude Code'un belgesinden yazıldı |
| Merkezin GitHub sürümünden indirilmesi | Aynı Ubuntu'da denendi |
| Yeni bir Cloudflare hesabında 6. adım | **Denenmedi**; menü adları Cloudflare'in belgesinden |
| Linux ajanını servis olarak kurma, `geri-al` | Aynı Ubuntu'da, `http://127.0.0.1` üstünden denendi. Tek kurulum ilk kurulumsa `geri-al` durur: dönülecek daha eski sürüm yoktur |

Ekran görüntüleri konsolun kendisidir, içlerindeki ad ve veriler uydurmadır.

**Denediyseniz bize yazın.** Çalışması da çalışmaması da işimize yarar: [yeni kayıt açın](https://github.com/ubden/maestro/issues/new/choose), cihazınızı, işletim sistemi sürümünü, takıldığınız adımın numarasını ve ekrandaki iletiyi ekleyin. Belirteç, alan adı ve e-posta adresini silin. Güvenlik açığını oraya değil, [SECURITY.md](../SECURITY.md)'deki özel yola bildirin.
