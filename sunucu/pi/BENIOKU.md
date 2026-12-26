# sunucu/pi: Pi'de çalışan taraf

Bu klasörde panel ve konsol, Slack dinleyicisi, `maestro-*` komutları, kitaplıklar, systemd birimleri ve asistanın çalışma alanı bulunur. Kurmak için [kurulum kılavuzuna](../../belgeler/kurulum.md), güncellemek için [güncelleme belgesine](../../belgeler/guncelleme.md) bakın. Bu dosya geliştiriciye başvurudur: hangi dosya nereye gider, hangi birim ne yapar, hangi komut neye bağlıdır.

## Klasör ve Pi konumu

Eşlemenin tek kaynağı [`kurulum-haritasi.json`](kurulum-haritasi.json); aşağıdaki tablo özetidir, çelişirse harita geçerlidir.

| Klasör | Pi üzerindeki konum |
|---|---|
| `panel/` | `~/maestro-panel/` |
| `slack/slack.py` | `~/maestro-slack/slack.py` |
| `uyan/` | `~/maestro-uyan/` |
| `bin/` | `/usr/local/bin/maestro-*` |
| `bin/maestro-not` | `/usr/local/bin/maestro-not` (KOPYA olarak kurulur, sembolik bağ kurulmaz) |
| `bin/maestro-claude-anahtar`, `bin/maestro-oturum-denetim` | `~/.local/bin/` |
| `sbin/maestro-kimlikli` | `/usr/local/sbin/maestro-kimlikli` |
| `lib/` | `/usr/local/lib/maestro/` (sınama dosyaları kurulmaz) |
| `lib/microsoft365-mcp/` | `~/.local/lib/maestro/microsoft365-mcp/` |
| `../posta/` | `/usr/local/lib/maestro/posta/` |
| `calisma-alani/` | `~/maestro/` (`CLAUDE.md`, `.claude/`, `bin/`) |
| `claude-kok/CLAUDE.md` | `~/.claude/CLAUDE.md` (haritada değildir, elle kurulur) |
| `araclar/muzik/` | `~/araclar/muzik/` |
| `systemd/kullanici/` | `~/.config/systemd/user/` |
| `systemd/sistem/` | `/etc/systemd/system/` (güncelleyici yalnız `maestro-yedek`'i kurar) |

Bu klasörde olmayan iki parça: `maestro-merkez` ve `maestro-ajan` sürümle gelen Go ikilileridir; Ortak istemcisi (`/usr/local/lib/maestro/ortak/`) özel ek depodan kurulur ve yalnız `ortak` kümesi için gerekir.

**Altyapı notları kurulum sırası:** önce istemci (`/usr/local/lib/maestro/ortak/maestro-ortak`, `not degistir` komutu olan sürüm), sonra `maestro-not`. Daha eski istemci bir notu iki kez yazdırabilir.

**Altyapı betikleri kurulum sırası:** önce istemci (`/usr/local/lib/maestro/ortak/maestro-ortak`, `betik` alt komutlu sürüm), sonra `maestro-betik` ve `calisma-alani/.claude/settings.json`. Eski istemcide `betik` "invalid choice" ile kod 2 verir.

## Birimler

Servisler kullanıcı birimidir (`systemctl --user`) ve yalnız `127.0.0.1`'i dinler.

| Birim | Ne yapar |
|---|---|
| `maestro-panel` | Panel ve konsol, 8081 |
| `maestro-merkez` | Ajan merkezi, 8085 |
| `maestro-slack` | Slack dinleyicisi; `slack` kümesi kapalıysa çalışmaz |
| `maestro-uyan` | Yerel uyandırma sözcüğü tanıyıcısı, 8083 |
| `maestro-terminal` | Tarayıcı terminali (ttyd), 7681 |
| `maestro-tarayici` | Başsız Chromium; gerektiğinde açılır, 10 dakika kullanılmazsa kapanır |
| `maestro` | Claude Code uzaktan denetim oturumu (tmux içinde) |

| Zamanlayıcı | Sıklık | Ne yapar |
|---|---|---|
| `maestro-rutin-zaman` | dakikada bir | Zamanı gelen rutinler |
| `maestro-bekci` | 60 sn | Servis sağlığı; art arda üç başarısızlıkta bir yeniden başlatma, 10 dakikada üçten sonra durur ve haber verir |
| `maestro-alarm-duyur` | 60 sn | Zabbix'teki yeni sorunları SENSEI'ye duyurur |
| `maestro-kanarya` | 5 dk | Yan etkisiz sağlık denetimleri |
| `maestro-posta-nobet` | 10 dk | Yeni önemli iletiler; yalnız okur |
| `maestro-gelen-temizle` | 15 dk | `gelen/` altındaki ekran ve kamera görüntülerini 60 dakika sonra siler |
| `maestro-yedek` | 03:30 | Şifreli yedek (restic); sistem birimidir, `/etc/maestro/restic.env` yoksa çalışmaz |
| `maestro-hafiza-bakim` | 04:15 | Hafıza bakımı |
| `maestro-claude-anahtar` | 04:40 | Claude anahtarını kasadan yeniler |
| `maestro-guncelle-fark` | 07:20 | Güncelleme var mı; yalnız bildirir, hiçbir şey kurmaz |
| `maestro-oturum-denetim` | 09:00 | Claude girişinin bitişi yaklaşınca uyarır |

- `maestro-alarm-duyur` geçici ağ hatasında birimi düşürmez. Art arda beş düşüşte `failed` görünür ve tek Slack uyarısı gider; ilk başarıda aynı mesaj "düzeldi" olur.
- `maestro-panel`, `maestro-terminal` ve `maestro` `OOMPolicy=continue` ile çalışır: bellek sınırına çarpan alt süreç tek başına kapanır, birim durmaz. Panelin sınırı 2 GB'tır (`MemoryMax`).

## Komutlar

Her komutun yardımı `--help` ile gelir. Kümesi kapalı bir bütünleşmeye bağlı komut 78 koduyla çıkar ve nedenini yazar ([kümeler](../../belgeler/ayarlar.md#bütünleşme-kümeleri)).

| Küme | Komutlar |
|---|---|
| gerekmez: iş ve sohbet | `maestro-gorev`, `maestro-kart`, `maestro-goster`, `maestro-rutin`, `maestro-senaryo`, `maestro-ogren`, `maestro-kalip`, `maestro-hafiza`, `maestro-bildir`, `maestro-tarayici`, `maestro-mcp`, `maestro-takvim` (Microsoft 365 bağlayıcısı ister), `maestro-toplu`, `maestro-parti` |
| gerekmez: görsel | `maestro-gorsel` (Codex CLI ister), `maestro-logo`, `maestro-paylas` (`MAESTRO_KONSOL_ADRES` ister) |
| gerekmez: cihazlar | `maestro-masa`, `maestro-ses-ucu`, `maestro-sensei-ayar`, `-duyur`, `-kip`, `-soyle`, `-zaman`, `maestro-tv-kamera`, `maestro-tv-nobet` |
| gerekmez: bakım | `maestro-ayar`, `maestro-guncelle`, `maestro-etiket`, `maestro-bekci`, `maestro-kanarya`, `maestro-tur-ozet`, `maestro-gelen-temizle`, `maestro-terminal`, `maestro-claude-anahtar`, `maestro-oturum-denetim` |
| kasa (Infisical) | `maestro-secret`, `maestro-api` |
| `ortak` | `maestro-not`, `maestro-defter`, `maestro-ortak-ara`, `maestro-arac`, `maestro-gizli`, `maestro-medya`, `maestro-ayar yaz`; `maestro-bul`'un ortak kaynakları; altyapı betikleri |
| `engine` | `maestro-engine` |
| `posta` | `maestro-mail`, `maestro-posta-nobet` |
| `s3` | `maestro-s3` (`aws` ister: `sudo apt install awscli`; ev dizinindeki kopya kullanılmaz), `maestro-yedek`, hafıza arşivi |
| `github` | `maestro-gh`, `maestro-git` |
| `zabbix`, `grafana` | `maestro-zabbix`, `maestro-alarm-duyur`; `maestro-tv-pano` |

Kimlik isteyen komutlar root'a tek kapıdan geçer: `/usr/local/sbin/maestro-kimlikli`. sudoers yalnız bu betiğe izin verir; betik gizli değeri okur ve komuta verir. Komut çalışırken Maestro kullanıcısının süreçleri o değeri görebilir; bu yüzden her anahtarı en dar yetkiyle açın.

## GitHub kimliği (isteğe bağlı küme)

`maestro-gh` ve `maestro-git` kişisel anahtarla değil, sizin GitHub App'inizle çalışır. Uygulamayı hesabınıza kurun, `github` kümesini açın, `MAESTRO_GITHUB_HESAPLAR`'a hesaplarınızı yazın ([ayarlar](../../belgeler/ayarlar.md#bütünleşme-kümeleri)).

- Her çağrı için ayrı kurulum belirteci alınır, iş bitince iptal edilir. Uzak adrese ve `.git/config`'e yazılmaz.
- Belirteç komutun gerektirdiği kapsamı alır: `okuma` (`clone`, `fetch`, `pull`, `pr list|view`…), `yazma` (`push`, `pr create|merge`, `issue comment`…), `yonetim` (depo ve kuruluş ayarları, `gh api` ile yazma). Tanınmayan biçim en geniş kapsamı alır ve kart ister. App'in izni eksikse GitHub 422 döner; kapsam genişletilmez.
- Kartsız olanlar yalnız okumadır: `repo list|view`, `pr list|view|checks|diff`, `issue list|view`, `run list|view`, `release list|view`, `search`, `workflow list|view`. `maestro-git`'in kartsız biçimi yoktur.
- `maestro-git` yalnız `https://github.com/<listedeki hesap>/…` ile konuşur, `pull`'u yalnız ileri sarar ve deponun yerel git ayarında tanımadığı bir anahtar varsa durur. `clone` hedefi `~/depolar/` ya da `/tmp/` altındadır.
- Commit yazarı App'in botudur (`MAESTRO_GITHUB_BOT`). İletinin sonundaki `Yapan:` satırı bilgi içindir, kimlik kanıtı değildir.

### Pi'de kurulum

Elle kuruyorsanız sıra önemlidir; `maestro-guncelle` 2-4'ü tek grup olarak kurar.

**Kurulum sırası**

1. `panel.py`, sonra panel yeniden başlatılır.
2. `lib/github-ekip.mjs`
3. `sbin/maestro-kimlikli`
4. `bin/maestro-git` ve `bin/maestro-gh`
5. `settings.json` (`"Bash(maestro-git *--output*)",` ve `"Read(//tmp/maestro-gh-*/**)",` satırları `deny` listesinde kalmalıdır)

**Geri dönüş:** eski `maestro-kimlikli` ile eski `github-ekip.mjs` birlikte geri konur, sonra panel. Yeni kabuk ile eski panel birlikte **kalmamalıdır**; `maestro-guncelle geri-al` bu sırayı kendisi izler.

## Kurulum haritası ve maestro-guncelle

Haritadaki her girdi kaynağı, Pi'deki hedefi, sahibi, kipi ve değişince yeniden başlatılacak birimi taşır; `gizli` farkı ekrana yazdırmaz, `emin: false` yalnız `--hepsi` ile kurulur, `grup` birlikte kurulacak dosyaları bağlar. Hafıza, durum, `/etc/maestro/`, kimlik dosyaları ve kullanıcı verisi haritaya giremez: izinli hedefler, kipler ve birimler `lib/guncelle.py`'de kapalı listedir, uymayan harita reddedilir. Komutlar ve çıkış kodları: [güncelleme belgesi](../../belgeler/guncelleme.md#pi).

### Güven dosyası

Hangi deponun, hangi adresten kurulacağını yalnız root'un iki dosyası söyler (`root:root`, `0644`). Ortam değişkeninden, seçenekten ya da depodan okunmaz; güncelleyici bunları değiştirmez.

- `/etc/maestro/guncelle-guven.json`: `maestro` girdisi zorunludur, yanına en çok bir özel ek depo yazılır. Dosya yoksa resmî depo ve imza zorunluluğu geçerlidir. Bilinmeyen ya da eksik alanda çıkış 2, hiçbir şey çekilmez. Biçim: [çatallar](../../belgeler/guncelleme.md#çatallar).
- `/etc/maestro/guncelle-imzacilar`: izinli açık anahtarlar, git'in `allowedSigners` biçiminde. Depodaki [`surum/etiket-imzacilar`](../../surum/etiket-imzacilar) yalnız yayındır; parmak izini başka bir yoldan doğrulayıp elle koyun.

İmza zorunluyken yalnız ana dalda duran ve `vX.Y.Z` ya da `pi-YYYYAAGG-N` adlı imzalı etiketi olan commit kurulur; geriye sarma yoktur. Etiketi `maestro-etiket goster` hazırlar, `maestro-etiket at` imzalayıp gönderir ve her zaman kart ister. İmza kapalıysa `uygula` da kart ister. `geri-al`, `koru`, `kur` ve `depo-gecis` her zaman kart ister.

### İki harita, özel katman üstte

Özel ek deponun haritası `maestro/kurulum-haritasi.json`'dur; alanları ve sınırları aynıdır. Önce açık harita, sonra özel harita uygulanır.

- İki depo aynı hedefe dosya verirse hiçbir şey kurulmaz. Özel girdi `"ustte": true` taşıyorsa özel dosya kurulur, `fark` bunu "özel katman üstte" diye yazar. Alan açık haritada kullanılamaz.
- Özel dosya kalkarsa açık depodaki geri gelir. Hiçbir haritada kalmayan dosya "yönetimden çıkan" diye söylenir, dokunulmaz.

### Durumlar ve taban

Taban, bir dosyanın son kurulan (ya da `koru` denen) içeriğinin özetidir.

| Durum | Anlamı | `uygula` |
|---|---|---|
| aynı | Pi ile depo aynı | |
| kip/sahip | içerik aynı, kip ya da sahip farklı | yalnız `--kip` |
| eksik, farklı, bağ | Pi'de yok; tabanda, depo yeni; sembolik bağ | kurar |
| Pi'de değişmiş | ne tabanda ne depoda | yalnız `--zorla` |
| bilinmeyen fark | taban yok, Pi depodan farklı | hiçbir bayrakla kurmaz; `kur` ya da `koru` ile siz karar verirsiniz |
| korunuyor | `koru` dediniz | kurmaz |
| kurulamaz, fazladan, yönetimden çıkan | hedef klasör; haritada var, depoda yok; haritadan çıkmış | dokunmaz |

Bir grubun üyeleri birlikte kurulur ya da hiçbiri kurulmaz. Eski hâller `~/.yedek/guncelle/<zaman>/` altında, durum `~/.local/state/maestro/guncelle.json` içinde durur. Panel, dosyalar kurulduktan sonra ve yalnız boşken yeniden başlar; sonra sağlıksızsa dosyalar eski hâline döner.
