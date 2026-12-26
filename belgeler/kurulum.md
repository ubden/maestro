# Kurulum kılavuzu

Bu kılavuzun sonunda Pi'nizde çalışan bir Maestro, onay verebildiğiniz bir konsol ve bağlı bir bilgisayarınız olur. Kısa yol [README](../README.tr.md#kurulum)'dedir; burada her adımın ayrıntısı ve sorun giderme var. İlk kez kuruyorsanız boş SD karttan başlayan [görsel kılavuzu](gorsel-kilavuz.md) izleyin.

## Başlamadan önce

| Gereken | Neden |
|---|---|
| Raspberry Pi 5, 64 bit Raspberry Pi OS (Debian 13), 4 GB ya da üstü bellek | Sınadığımız ortam. `kur.sh` arm64 ve amd64 kabul eder |
| Yalnız Maestro için bir Linux kullanıcısı, `sudo` yetkisiyle | Servisler bu kullanıcıyla çalışır |
| Claude aboneliği ya da Anthropic API anahtarı | Yanıtı Claude Code üretir |
| Cloudflare'de bir alan adı ya da bir Slack çalışma alanı | Onay verebilmek için |

## 1. Claude Code

```sh
curl -fsSL https://claude.ai/install.sh | bash
~/.local/bin/claude
```

Bir kez giriş yapın ve `/exit` ile çıkın. Uzun ömürlü belirteç kullanmak isterseniz `claude setup-token` çıktısını dosyaya siz yazın:

```sh
mkdir -p ~/.config/maestro && install -m 0600 /dev/null ~/.config/maestro/claude.env
nano ~/.config/maestro/claude.env     # CLAUDE_CODE_OAUTH_TOKEN=...
```

## 2. Maestro

```sh
sudo apt install -y git curl python3-venv
git clone https://github.com/ubden/maestro maestro-kaynak
sh maestro-kaynak/sunucu/pi/kur.sh
```

Klon `~/maestro` klasöründe olmamalı: orası asistanın çalışma alanıdır, betik bu durumda durur.

Betik beş adım yapar:

1. `/etc/maestro/ops.env` yoksa kullanıcı adınızla oluşturur, imza anahtarlarını `/etc/maestro/guncelle-imzacilar` dosyasına koyar. Var olan dosyaya dokunmaz.
2. Son imzalı etiketi `~/depolar/maestro` altına çeker ve program dosyalarını kurar.
3. `~/maestro-panel/venv` ortamını kurar, konsolun iki kitaplığını SHA-256 denetimiyle indirir.
4. Merkez ikilisini son GitHub sürümünden indirir, `/usr/local/bin/maestro-merkez` olarak kurar.
5. `maestro-merkez` ve `maestro-panel` servislerini başlatır, oturum kapalıyken de çalışmaları için `loginctl enable-linger` çağırır.

Denetleyin:

```sh
systemctl --user status maestro-panel maestro-merkez
curl -s http://127.0.0.1:8081/saglik
curl -s http://127.0.0.1:8085/pwa/ajan/saglik
```

## 3. Konsol

Panel yalnız `127.0.0.1:8081` adresini dinler. Tünel kurana kadar bilgisayarınızdan `ssh -N -L 8081:127.0.0.1:8081 <kullanıcı>@<pi>` ile açın. Bu yoldan sohbet edebilirsiniz ama kart onaylayamazsınız.

## 4a. Onay: Cloudflare Access

Menülerin tık tık anlatımı: [görsel kılavuz, 6. adım](gorsel-kilavuz.md#6-onay-yolunu-kurun). Önce Access'i, sonra tüneli kurun; tersi sırada konsolun adresi Access olmadan açılmış olur.

1. Zero Trust → Access controls → Applications altında alan adı için bir uygulama açın; politika yalnız sizin e-posta adresinize izin versin. Uygulamanın hedef kitle etiketini (AUD) kopyalayın.
2. Aynı alan adının `/pwa/ajan` yolu için ikinci bir uygulama açın, politikası **Bypass / Everyone** olsun. Ajanlar bu yolda kendi belirteçleriyle doğrulanır; bu adım atlanırsa ajan bağlanamaz.
3. Networking → Tunnels altında bir tünel açın, verdiği komutla Pi'de `cloudflared`'i kurup bağlayın.
4. Tünelde alan adınıza iki kural verin. Sıra önemlidir:

   | Yol | Hedef |
   |---|---|
   | `^/pwa/ajan` | `http://localhost:8085` |
   | boş | `http://localhost:8081` |

5. `sudoedit /etc/maestro/ops.env`:

   ```ini
   MAESTRO_KONSOL_ADRES=maestro.example.com
   MAESTRO_CF_TAKIM=takiminiz.cloudflareaccess.com
   MAESTRO_CF_AUD=<hedef kitle etiketi>
   MAESTRO_SAHIP_EPOSTA=siz@example.com
   ```

6. `systemctl --user restart maestro-panel`, ardından konsolu alan adından açın.

**Asla** 8081 portunu Access olmadan dışarıya açmayın.

## 4b. Onay: Slack

1. Slack'te bir uygulama açın, **Socket Mode**'u ve **Interactivity**'yi etkinleştirin.
2. Bot izinleri: `chat:write`, `im:write`, `im:history`, `im:read`, `app_mentions:read`, `files:write`, `reactions:write`. Olaylar: `message.im`, `app_mention`. Uygulama belirteci: `connections:write`.
3. Belirteçleri `sudoedit /etc/maestro/gizli.env` ile yazın: `SLACK_APP_TOKEN=`, `SLACK_BOT_TOKEN=`.
4. `ops.env` içine kendi kullanıcı kimliğinizi ve botla olan özel iletinizin kimliğini yazın: `SLACK_YETKILI=U…`, `SLACK_SAHIP=U…` (aynı kimlik), `SLACK_SAHIP_DM=D…`. Üçünden biri eksikse dinleyici Slack'e bağlanmaz. `MAESTRO_KUMELER` değerine `slack` ekleyin.
5. Gizli değer okuyan tek betiğe parolasız izin verin (5. bölüm), sonra `systemctl --user enable --now maestro-slack`.

## 5. Gizli değer isteyen bütünleşmeler

Slack, S3, ses ve öteki bütünleşmeler gizli değerini `/etc/maestro/gizli.env` dosyasından ya da Infisical'den alır. Dosyayı yalnız root okur. Değeri komuta veren tek betik `maestro-kimlikli`'dir ve parola sormadan çalışabilmelidir:

```sh
echo "$(id -un) ALL=(root) NOPASSWD: /usr/local/sbin/maestro-kimlikli" | sudo tee /etc/sudoers.d/maestro-kimlikli >/dev/null
sudo chmod 0440 /etc/sudoers.d/maestro-kimlikli && sudo visudo -c
```

Bu satırdan genişini vermeyin.

## 6. Ajanlar

README'deki [bilgisayar ekleme](../README.tr.md#4-bilgisayar-ekleyin) adımını izleyin. Notlar:

- Merkez adresi `https` olmalı ve `/pwa/ajan` ile bitmelidir. `http` yalnız aynı makinedeki deneme için kabul edilir.
- Windows kurulum dosyası kod imzalama sertifikası taşımaz; Windows "bilinmeyen yayıncı" uyarısı verir. İndirdiğiniz dosyanın özetini sürümdeki `SHA256SUMS` ile karşılaştırın.
- S3 yoksa ajanı `--guncelleme-kapali` ile kurun. Yeni sürümü elle kurmak için sürümden ajanı, `bildirim.json` ve `bildirim.json.imza` dosyalarını aynı klasöre indirip çalıştırın; kimlik korunur, kod gerekmez:
  - Windows: `.\maestro-ajan-istemci-<sürüm>-windows-amd64.exe kur --bildirim bildirim.json` (yönetici PowerShell'i)
  - Linux: `sudo ./maestro-ajan-istemci-<sürüm>-linux-amd64 servis-kur --kullanici "$USER" --guncelleme-kapali --bildirim bildirim.json` (Linux'ta bu iki seçenek saklanmaz, her seferinde yineleyin)
- Kaldırma, Linux: `sudo maestro-ajan-istemci servis-kaldir`.
- Kaldırma, Windows: önce Pi'de `maestro-ajan durdurma-kodu "Ofis PC" --islem kaldir` ile kod alın, sonra yönetici PowerShell'inde `& "$env:ProgramFiles\Maestro\maestro-ajan-istemci.exe" kaldir --kod <KOD>` çalıştırın.

## 7. İsteğe bağlı servisler

```sh
systemctl --user enable --now maestro-rutin-zaman.timer     # zamanlı rutinler
systemctl --user enable --now maestro-hafiza-bakim.timer    # hafızanın gece bakımı
systemctl --user enable --now maestro-bekci.timer           # servis bekçisi
```

SENSEI: [`sensei/BENIOKU.md`](../sensei/BENIOKU.md). Fire TV: [`tv/BENIOKU.md`](../tv/BENIOKU.md).

## Güncelleme ve geri dönüş

```sh
maestro-guncelle fark
sudo -v && maestro-guncelle uygula
maestro-guncelle durum
maestro-guncelle geri-al
```

`uygula` değişen servisleri kendisi yeniden başlatır; panel meşgulse boşalmasını bekler, süre dolarsa işi `maestro-guncelle yeniden-baslat` komutuna bırakır. Python paketleri, konsol kitaplıkları ve merkez ikilisi `kur.sh` ile yenilenir. Ayrıntı: [`guncelleme.md`](guncelleme.md).

## Kaynaktan derleme ve çatal

```sh
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -o maestro-merkez ./sunucu/cmd/maestro-merkez
sh sunucu/pi/kur.sh --merkez-ikili ./maestro-merkez
```

Kendi çatalınızdan kurmak için depo adresini ve imza kipini `/etc/maestro/guncelle-guven.json` dosyasında belirtirsiniz: [`guncelleme.md`](guncelleme.md#çatallar).

## Sorun giderme

| Belirti | Neden ve çözüm |
|---|---|
| `kur.sh: kullanıcı oturumu yok` | `su` ya da `sudo -u` ile girmişsiniz. Doğrudan o kullanıcıyla, örneğin SSH ile girin |
| `imzacılar dosyası yok … Hiçbir şey çekilmedi, kurulmadı` | Klonda imza anahtarı yok. `git -C ~/maestro-kaynak pull` ile yenileyip `kur.sh`'yi yeniden çalıştırın |
| `geçerli imzalı etiket yok; hiçbir şey kurulmadı` | Güncelleyici, Pi'nizin güvendiği bir anahtarla imzalanmış etiket bulamadı. Kendi çatalınızı izliyorsanız etiketi sizin imzalamanız gerekir: [Çatallar](guncelleme.md#çatallar) |
| `kur.sh: sürüm özetleri alınamadı` | Yayımlanmış sürüm yok ya da GitHub'a ulaşılamıyor. Merkezi kaynaktan derleyip `--merkez-ikili` ile verin |
| `kur.sh: venv kurulamadı` | `sudo apt install python3-venv` |
| `kur.sh: sürümde linux/… merkezi yok` | Sürüm o mimariyi içermiyor. Kaynaktan derleyip `--merkez-ikili` ile verin |
| `sudo: a password is required` | Betik parola soramaz. Aynı kabukta önce `sudo -v` çalıştırın |
| Konsol açılıyor, yanıt gelmiyor | `~/.local/bin/claude` yok ya da giriş yapılmamış. `journalctl --user -u maestro-panel -n 50` |
| Kartta "Onayla" soluk, yalnız "Reddet" çalışıyor | Access ayarı eksik (4a) |
| "Bu bağlantı Cloudflare Access ile doğrulanmadı", onay reddediliyor | Konsolu `127.0.0.1` adresinden açmışsınız. Onayı alan adından açtığınız konsolda verin |
| Kart "erişim" hatası veriyor | `MAESTRO_CF_TAKIM` tam adres olmalı: `takiminiz.cloudflareaccess.com` |
| Ajan bağlanamıyor, yanıt bir giriş sayfası | `/pwa/ajan` için Bypass uygulaması eksik (4a, 2. adım) |
| `maestro-ajan` 72, 73 ya da 74 ile çıkıyor | 72: ajan bulunamadı, 73: ad birden çok ajana uyuyor, 74: ajan çevrimdışı. `maestro-ajan liste` ile bakın |
