# Ajan ↔ Merkez protokolü (sürüm 1)

Tek doğruluk kaynağı bu dosyadır; Go tanımları `protokol/` paketinde durur ve merkez ile ajan aynı paketi kullanır.

## Adresler

Merkez `127.0.0.1:8085` dinler. Tüm yollar `/pwa/ajan` önekiyle de, öneksiz de aynı işleyiciye gider (tünel öneki olduğu gibi iletir).

| Yol | Kim | Ne |
|---|---|---|
| `POST /pwa/ajan/kayit` | ajan | Eşleştirme koduyla kayıt |
| `GET /pwa/ajan/ws` | ajan | Kalıcı WebSocket |
| `GET /pwa/ajan/saglik` | herkes | `{"ok":true,"surum":"..."}` |
| `GET /pwa/ajan/surum/bildirim.json` | herkes | Güncel imzalı sürüm bildirimi, baytı baytına (aşağıda "Sürüm dağıtımı") |
| `GET /pwa/ajan/surum/bildirim.json.imza` | herkes | Bildirimin ayrı imzası |
| `GET /pwa/ajan/indir/<ad>` | herkes | `<ad>` güncel bildirimin `dosyalar`ında varsa kısa ömürlü hazır imzalı S3 adresine `302`; yoksa `404` |
| `GET /pwa/ajan/kur.sh`, `GET /pwa/ajan/kur.ps1` | herkes | Merkeze gömülü kurulum betikleri (`text/plain; charset=utf-8`) |
| `/pwa/ajan/masa/*` | tepsi vekili (masa bileti) | Masa tüneli; izin listesindeki yolları panele iletir (aşağıda "Masa tüneli"). Merkezde panel yapılandırılmamışsa bütün ağaç `404` |
| `/yerel/*` | yalnız 127.0.0.1 + yerel anahtar | Komut ve panel için yönetim API'si |

`/yerel/*` istekleri `X-Maestro-Yerel: <anahtar>` başlığı ister (anahtar merkezin veri klasöründeki `yerel-anahtar` dosyası, 0600) ve yalnız geri döngü adresinden kabul edilir. `X-Forwarded-For` ya da `Cf-Connecting-Ip` taşıyan istek `/yerel/*` için reddedilir (tünelden gelmiştir).

## Kayıt

1. Yönetici `maestro-ajan kod [--ad "Ev PC"]` çalıştırır → 8 karakterlik kod (Crockford base32, karışan harfler yok), 15 dakika geçerli, tek kullanımlık.
2. Ajan: `POST /kayit` gövde `{"kod","ad","bilgi":{...Merhaba.bilgi}}`.
3. Merkez: `{"ajan_id":"aj_<12 hex>","belirtec":"<43 karakter base64url, 32 bayt>","ad":"..."}`. Belirteç yalnız bu yanıtta görünür; merkez SHA-256 özetini saklar.

Hatalı kod: `403 {"hata":"kod_gecersiz"}`. Kayıt ucu IP başına dakikada 10 istekle sınırlıdır (IP `Cf-Connecting-Ip` varsa ondan).

Ajan kimliğini `ajan.json` dosyasında saklar (0600; Windows'ta yalnız SYSTEM ve Administrators).

## WebSocket

`GET /ws`, başlıklar `Authorization: Bearer <belirtec>` ve `X-Maestro-Ajan: <ajan_id>`. Geçersizse `401`. İptal edilmiş ajan `403 {"hata":"iptal"}` alır ve yeniden denemeyi bırakır (kimlik dosyasını silmez; `durum: iptal` yazar).

Aynı ajan ikinci kez bağlanırsa eski bağlantı kapatılır.

Uygulamaya özel kapanış kodları: `4001` aynı ajan yeniden bağlandı (yerine geçildi), `4003` kimlik iptal edildi, `4011` masa WebSocket'i bilet bittiği için kapandı (nedenler aşağıda "Masa tüneli").

Çerçeveler JSON metin, her biri `{"t":"<tür>", ...}`. Bilinmeyen tür yok sayılır (ileri uyum). En büyük çerçeve 1 MiB.

### Ajan → Merkez

| t | Alanlar |
|---|---|
| `merhaba` | `surum`, `protokol` (1), `bilgi` |
| `cikti` | `gorev`, `akis` (`out`\|`err`), `veri` (UTF-8 metin; ikili çıktı geçersiz baytları `�` olur) |
| `bitti` | `gorev`, `kod` (çıkış kodu; iç hata -1), `hata` (boş ya da kısa kod), `sonuc` (isteğe bağlı nesne) |
| `nabiz` | `yuk` (isteğe bağlı: `{"gorev_sayisi":n}`; Windows servis kipinde isteğe bağlı `son_girdi_sn`, aşağıda) |
| `veda` | `neden` (`durduruldu`\|`kapanis`\|`uyku`\|`guncelleme`\|`kaldirildi`). Ajan bilerek ayrılırken yollar, ardından bağlantıyı kapatır (aşağıda "Veda ve beklenmedik kopuş") |
| `bilgi` | `bilgi` (`merhaba.bilgi` ile aynı biçim). Bağlantı sürerken değişen bilgiyi (oturum, kilit, yetenekler) yeniden bildirir; merkez kaydı günceller |
| `masa_bilet_iste` | `istek` (ajanın seçtiği kimlik, en çok 64 harf), `oturum` (Windows oturum kimliği; Linux'taki yerel masa biletinde bileti alan sürecin uid'i), `yenile` (isteğe bağlı: yenilenecek geçerli bilet). Merkez `masa_bilet` ile yanıtlar (aşağıda "Masa tüneli"). Eski merkez yok sayar |
| `masa_bilet_iptal` | `oturum`. O oturumun bütün masa biletlerini iptal ettirir (oturumdaki parça ayrıldı); yanıt yoktur |

`bilgi`:

```json
{"os":"windows|linux","arch":"amd64|arm64","host":"DESKTOP-..","kullanici":"deniz",
 "yetenekler":["kabuk","kabuk_gizli","claude","dosya","wol","yokla","oturum","tarayici"],
 "ag":[{"ad":"Ethernet","mac":"aa:bb:cc:dd:ee:ff","ip":"192.0.2.20","cidr":"192.0.2.0/24","kablolu":true}],
 "uyanma":{"hizli_baslatma":true,"uyandiranlar":["Realtek PCIe GbE Family Controller"]}}
```

Televizyon uygulaması `os:"android"`, `arch:"arm"` ve ek `android` alanı yazar (aşağıda "Android ucu").

Yetenek yalnız gerçekten varsa bildirilir (`claude`: ikili PATH'te ya da bilinen kurulum yerinde; `dosya`: `dosya_yukle`/`dosya_indir` destekleniyor; `oturum`: etkileşimli kullanıcı oturumunda çalışan parça bağlı; `masa_yerel`: Linux servisi `--masa-yerel` ile çalışıyor ve yerel masa bileti soketi açıldı, aşağıda "Masa tüneli" → "Yerel masa bileti soketi").

Servis kipindeki Windows ajanı ek, isteğe bağlı alanlar yazar; konsol kipinde hiçbiri yazılmaz:

```json
{"kilitli":false,
 "oturumlar":[{"oturum":1,"kullanici":"deniz","etkin":true,"konsol":true,"kilitli":false,"yardimci":true}]}
```

Ajan (konsol ve servis kipinde) ek, isteğe bağlı `guncelleme` alanı yazar:

```json
{"guncelleme":{"kip":"servis|konsol","kapali":false,"durum":"guncel","hedef_surum":"1.2.0",
               "kabul_sira":1764400000,"son_kontrol":"2030-01-01T12:00:00Z","son_hata":""}}
```

`durum`: `guncel`, `uygulaniyor`, `ertelendi`, `var` (konsol kipi ya da güncelleme kapalı: yeni sürüm var, kurulmadı), `kapali`, `reddedildi`, `hata`, `onay_bekliyor` (yeni sürüm çalışıyor, sağlık onayı bekleniyor), `geri_alindi`; henüz denetlenmediyse boş. `kapali`: `--guncelleme-kapali`. Durum değişince ajan `bilgi` çerçevesi yollar.

Windows ajanı yalnız **servis** kipinde ek, isteğe bağlı `koruma` alanı yazar. Alan, açılıştan ~10 sn sonra arka planda yapılan denetim bitince eklenir ve ajan `bilgi` çerçevesi yollar; denetim bitmeden giden `merhaba`da yoktur:

```json
{"koruma":{"guvenlik_duvari":"eklendi","defender":"eklendi",
           "ayrinti":"Güvenlik duvarı: kurallar eklendi. Defender: dışlama eklendi: C:\\Program Files\\Maestro",
           "zaman":"2030-01-01T12:00:10Z"}}
```

- `guvenlik_duvari`: `var` (iki kural vardı ve doğruydu), `eklendi`, `duzeltildi` (aynı adla yanlış ya da yinelenen kural vardı: silinip doğrusu eklendi), `yok` (Windows Güvenlik Duvarı hizmeti çalışmıyor), `hata`, `kapali` (ayarla kapatıldı). Kurallar: `Maestro Ajan (giden)` (giden izin, bütün profiller) ve `Maestro Ajan (gelen)` (gelen izin, yalnız Özel ve Etki alanı; Genel yok); ikisi de yalnız kurulu ikilinin yolu için, grup `Maestro Ajan`. Başka hiçbir kurala, güvenlik duvarının açık/kapalı durumuna ve varsayılan ilkelerine dokunulmaz.
- `defender`: `var` (kurulum klasörü ya da üst klasörü etkin dışlama listesinde), `eklendi` (eklendi ve geri okunarak görüldü), `yok` (Defender modülü/hizmeti yok ya da etkin değil, başka AV de yok), `yonetiliyor` (dışlamalar ilkeyle yönetiliyor: `DisableLocalAdminMerge` ya da `TPExclusions`=1 ise eklenmez; yerel ekleme erişim reddi aldıysa ya da eklendi ama etkin listede görünmüyorsa), `merkezi` (cihaz Microsoft Defender for Endpoint'e bağlı (onboarded) ve dışlama yok: ajan EKLEMEDİ; dışlama merkezi/Intune olarak eklenmeli; aşağıda "EDR"), `baska_av` (başka bir virüsten koruma etkin, Defender pasif/kapalı; eklenmez), `bilinmiyor` (ekleme komutu başarılı ama liste okunamıyor; tahmin edilmez), `hata`, `kapali`. Yalnız kurulum klasörünün (kurulu ikilinin klasörü, sabit değil) **yol** dışlaması eklenir; işlem, uzantı ya da veri klasörü dışlaması eklenmez, gerçek zamanlı korumaya ve kurcalama korumasına dokunulmaz.
- **EDR (Defender for Endpoint):** cihaz EDR'ye bağlıysa (kayıt defteri `HKLM\SOFTWARE\Microsoft\Windows Advanced Threat Protection\Status` `OnboardingState==1` **ya da** `Sense` hizmeti çalışıyor) ve dışlama henüz yoksa ajan dışlamayı KENDİ eklemez (`merkezi`): imzasız bir SYSTEM sürecinin PowerShell ile Defender dışlaması eklemesi saldırgan davranışına (TTP) benzer ve EDR uyarısı doğurabilir / engellenebilir; dışlama merkezi (Intune) olarak eklenir. Dışlama zaten varsa (Intune eklemiş olabilir) durum `var` olur. Güvenlik duvarı davranışı EDR'den etkilenmez. `kur --defender-dislama-zorla` (`koruma.json` `defender_zorla:true`) verilirse ajan EDR'li makinede de EDR'siz makinedeki gibi davranır (ekler); günlük ve `ayrinti` bunun EDR'ye rağmen zorlandığını belirtir. `merkezi` bir bilgilendirmedir, uyarı değildir.
- `ayrinti`: kısa Türkçe açıklama (en çok 300 harf); `zaman`: denetimin bittiği an.
- Uyarı kuralı (konsol kartı ve `maestro-ajan bilgi`): `guvenlik_duvari` ya da `defender` `hata` ise veya `defender` `yonetiliyor` ise.

Denetim her servis açılışında bir kez yapılır (kendini güncellemeden sonraki ilk açılış dahil) ve en çok 3 dakika sürer; açılışı, merkez bağlantısını ve görevleri bekletmez, hatası ölümcül değildir. Kurulum (`kur`, yerinde güncelleme dahil) aynı denetimi yükseltilmiş olarak kendisi de yapar; ikisi `Global\MaestroAjanKoruma` adlı süreçler arası kilitle sırayla çalışır. **Yeni kurulumda Defender dışlaması kapalıdır:** `kur` onu ancak `--defender-dislama` açıkça verilirse ekler. Var olan kurulumda bayrak verilmezse ayar değişmez. Kapatma: `kur --guvenlik-duvari-kurali=false` / `--defender-dislama=false` (kalıcı, veri klasöründe `koruma.json`; kapatılan korumanın Maestro kuralı/dışlaması o anda silinir, `=true` yeniden açar). EDR'li makinede dışlamayı yine de ajana ekletmek için `kur --defender-dislama-zorla` (kalıcı, `koruma.json` `defender_zorla`). `kaldir` iki kuralı (yalnız adı ve programı bizimle eşleşenleri) ve tam kurulum klasörünün dışlamasını siler. Uygulama: güvenlik duvarı COM (`HNetCfg.FwPolicy2`), Defender Windows PowerShell 5.1 (`Get-MpComputerStatus`, `Get-MpPreference`, `Add-MpPreference -ExclusionPath`, `Remove-MpPreference -ExclusionPath`, `root/SecurityCenter2`) ve kayıt defterindeki ilke değerleri; dilden bağımsızdır (netsh metni ayrıştırılmaz).

Merkez `bilgi`yi türlü yapıya (`protokol.Bilgi`) çözüp saklar; tanımadığı alanı atar.

Windows ajanı yalnız **servis** kipinde ek, isteğe bağlı `masa` alanı yazar (sesli masaüstü; ayrıntı [masa tasarımı](../ajan/MASA-TASARIM.md#durum-makinesi)):

```json
{"masa":{"acik":true,"dinleme":true,"pencere":false,"mikrofon":true,"durum":"dinliyor"}}
```

- `acik`: ajan ayarı `masa` (servisin veri klasöründeki `masa.json`; yoksa açık; `servis --masa=false` ya da `MAESTRO_MASA_KAPALI=1` zorla kapatır). Kapalıyken oturum parçaları mikrofonu hiç dinlemez, pencere açılmaz, merkezden masa bileti istenmez.
- `dinleme`: bir oturumda çift alkış dinleyicisi mikrofonu yakalıyor; `pencere`: bir oturumda masa penceresi açık ya da açılıyor; `mikrofon`: ajan şu an mikrofonu kullanıyor (dinleyici ya da penceredeki sayfa). Birden çok oturum varsa herhangi birinde doğruysa doğru.
- `durum` (isteğe bağlı): tercih edilen oturumdaki parçanın kısa kodu: `kapali` (ajan ayarı), `merkez_kapali` (merkezde masa tüneli yok ya da panel `/masa/ayar`'ı bilmiyor), `bekliyor` (merkezin desteği henüz bilinmiyor), `duraklatildi` (tepsiden yerelde), `konsol_kapali` (konsoldaki ajan kartından: merkezin `dinleme` izni kapalı), `izin_kapali` (merkezin `masa` izni kapalı: bu cihazdan Maestro'ya konuşma yok), `kilitli` (oturum kilitli ya da bağlı değil), `dinliyor`, `pencere`, `hata` (mikrofon açılamıyor, WebView2 yok), `parca_yok` (oturumda bağlı parça yok), `mikrofon_sessiz` (dinleyici çalışıyor ama mikrofon ses vermiyor; aşağıda).
- Alan her `bilgi`de tamdır (alt alanlar `false` da yazılır). Parçanın durumu değişince servis `bilgi` çerçevesi yollar (300 ms birleştirme).
- **Mikrofon seçimi ve sessizlik** (alanlar yalnız doluyken yazılır). Hepsi tercih edilen oturumun parçasındandır:
  - `mikrofonlar`: o oturumdaki etkin kayıt aygıtları `[{"ad","kimlik","varsayilan"?}]` (en çok 16; `ad` en çok 160, `kimlik` en çok 256 bayt; `kimlik` Windows uç nokta kimliği `{0.0.1.00000000}.{…}`, `varsayilan` Windows'un varsayılan kayıt aygıtı). Parça listeyi 30 sn'de bir okur (salt okunur); konsoldaki ajan kartında alkış mikrofonu bu listeden seçilir.
  - `mikrofon_adi`: çift alkış dinleyicisinin şu an dinlediği aygıt; `mikrofon_yedek`: konsolda seçilen aygıt takılı değil, Windows varsayılanı dinleniyor (takılınca seçiliye döner).
  - `mikrofon_sessiz`: dinleyici çalışıyor ama mikrofon ses vermiyor: 60 sn boyunca her saniyenin gürültü tabanı ≤ −100 dBFS ve en yüksek 5 ms seviyesi ≤ −50 dBFS (kapak kapalı, mikrofon tuşu kapalı, sessize alınmış uç nokta, sanal aygıt). Taban > −90 dBFS olan 3 saniye ya da −40 dBFS'i aşan tek ses uyarıyı kaldırır. Gerekçe: [masa tasarımı](../ajan/MASA-TASARIM.md#mikrofon-seçimi-ve-sessiz-mikrofon).
  - Merkez bu alanları `protokol.MasaBilgisi` ile saklar ve `GET /yerel/ajanlar` satırında (`bilgi.masa`) aynen verir.

`kilitli`: görevlerin varsayılan olarak gittiği oturumun kilidi (bağlı oturum parçası yoksa yazılmaz). `oturumlar`: kullanıcısı olan etkin ve bağlantısız Windows oturumları (kimse oturum açmamışsa boş liste `[]`); `yardimci`: o oturumdaki parça (tepsi) servise bağlı. Servis kipinde `kullanici` görevlerin gittiği oturumun kullanıcısıdır; `claude` yeteneği o kullanıcıda claude bulunursa, `oturum` yeteneği bağlı parça varsa bildirilir. Bu alanlar değişince (oturum açma/kapama, kilit, parça bağlanması) ajan `bilgi` çerçevesi yollar.

`ag` yalnız açık, geri döngü olmayan, MAC ve IPv4 adresi olan kartları içerir. Sanal görünen kartlar (adı ya da Windows bağdaştırıcı açıklaması vEthernet, VirtualBox, VMware, Hyper-V, WSL, docker, br-, veth, tailscale, wg, tun, tap, Bluetooth, loopback, VPN/Virtual/Tunnel içeren; Windows'ta türü Ethernet ya da 802.11 olmayan; Linux'ta `/sys/class/net/<ad>/device` olmayan) gerçek kart varsa atılır; yalnız sanal kart varsa onlar bildirilir. `kablolu` (isteğe bağlı): Windows'ta `GetAdaptersAddresses` IfType Ethernet → `true`, 802.11 → `false`; Linux'ta `wireless`/`phy80211` → `false`, tür 1 → `true`; anlaşılamazsa alan yazılmaz.

`uyanma` (isteğe bağlı, salt okunur tanılama): `hizli_baslatma` (Windows, `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power\HiberbootEnabled`), `uyandiranlar` (Windows, `powercfg /devicequery wake_armed` satırları; boş liste: hiçbir aygıt uyandıramaz), `arayuzler` (Linux, `[{"ad","durum"}]`, `/sys/class/net/<ad>/device/power/wakeup` içeriği), `hata` (bir bölüm okunamadıysa kısa açıklama). Okunamayan alan yazılmaz.

Merkez her ajanın son `bilgi`sini `ajanlar.json`'da saklar; çevrimdışı ajanın MAC'leri ve ağları uyandırmada bu kayıttan bilinir.

### Merkez → Ajan

| t | Alanlar |
|---|---|
| `hosgeldin` | `ajan_id`, `ad`, `sunucu_surum`, `nabiz_sn` (varsayılan 20) |
| `gorev` | `gorev` (kimlik `g_<12 hex>`), `tur`, `arg` (türe göre nesne), `zaman_asimi_sn` |
| `iptal` | `gorev` |
| `guncelleme_var` | `surum`, `sira`. Yalnız ipucudur: merkez yeni bir bildirim sırası gördüğünde sürümü farklı bağlı ajanlara ve `hosgeldin`'den hemen sonra (ajanın `merhaba.surum`'u geçerli bildirimdekinden farklıysa) yollar. Ajan değerlere güvenmez; 0-60 sn içinde bildirimi kendisi alıp doğrular |
| `masa_bilet` | `istek` (`masa_bilet_iste`'deki), başarıda `bilet`, `sure_sn`, `gecerlilik` (merkezin saatiyle, bilgi için); hatada yalnız `hata`: `masa_yok`, `masa_izin_yok`, `bilet_gecersiz`, `cok_fazla_istek`, `gecersiz_istek`, `ic_hata` |
| `izinler` | `masa`, `dinleme`, `el` (bool). Ajan izinleri (aşağıda): `hosgeldin`'in hemen ardından ve izin değişince |

**Son kullanıcı girdisi.** Windows servis kipindeki ajan, tercih edilen oturumdaki son kullanıcı girdisinin (klavye/fare) kaç saniye önce olduğunu `nabiz.yuk.son_girdi_sn` ile bildirir (oturum parçası `GetLastInputInfo` ile okur; tuş ya da içerik yoktur, yalnız zaman). Maestro'nun kendi fare/klavye görevlerinin girdisi sayılmaz (görev sürerken ve bittikten sonraki 2 sn içinde görülen girdi yerine önceki gerçek değer kalır). Bilinmiyorsa (Linux, konsol kipi, bağlı parça yok) alan yazılmaz. Merkez değeri bağlantıda tutar ve yerel API'deki ajan özetine `bilgi.son_girdi` (RFC 3339, UTC) ve `bilgi.son_girdi_sn` (yanıt anındaki yaş) olarak koyar; bu iki alanı ajanın `bilgi` çerçevesinden kabul etmez. Panel bunu bildirim kanalı seçiminde yalnız sahibin PC ajanları için kullanır (`MAESTRO_PC_BASINDA_AJAN`, varsayılan "Ana PC"; "PC başında": kilitsiz oturum ve son girdi `MAESTRO_PC_BASINDA_SN` içinde).

Ajan `nabiz_sn` aralığıyla `nabiz` yollar; merkez 3 aralık boyunca hiçbir çerçeve almazsa bağlantıyı düşürür. Ajan 3 aralık boyunca hiçbir şey alamazsa (WebSocket ping dahil) yeniden bağlanır. Yeniden bağlanma: 1 sn'den 60 sn'ye üstel, ±%20 sapmalı.

## Görev türleri

| tur | arg | Davranış |
|---|---|---|
| `kabuk` | `komut` (dize), `kabuk` (`powershell`\|`cmd`\|`sh`; boşsa Windows'ta `powershell`, Linux'ta `sh`), `dizin`, `gizli` (ad → değer; en çok 8, değer en çok 8 KiB) | Komutu çalıştırır, çıktıyı akıtır, çıkış kodunu döndürür |
| `claude` | `istem`, `dizin` (boşsa ev klasörü), `model`, `ek_arg` (dize listesi), `devam` (oturum kimliği), `izin_modu` | Claude Code'u başsız çalıştırır (aşağıda) |
| `dosya_yukle` | `yol`, `url` (hazır imzalı PUT), `basliklar`, `tek_siniri`; ya da çok parçalı alanlar | Dosyayı diskten akıtarak yükler (aşağıda); `sonuc`: `{"ad","boyut","sha256"}` |
| `dosya_indir` | `url` (hazır imzalı GET), `yol`, `ad`, `sha256`, `boyut`, `ustune_yaz` (bool), `ac` (bool) | İndirir, özeti doğrular, `ac` ise ekranda açar (aşağıda) |
| `dosya_bul` | `desen`, `kok` (`masaustu`\|`belgeler`\|`indirilenler`\|mutlak yol), `en_cok` | Eşleşen dosyaları listeler; `sonuc`: `{"dosyalar":[{"yol","boyut","degisim"}]}`. Bilinen kökler `dosya_indir` ile aynı çözümü kullanır (Windows'ta Known Folder API; klasör diskte yoksa `gecersiz_arg`) |
| `wol` | `mac`, `yayin` (isteğe bağlı yayın adresi) | Sihirli paket gönderir (UDP 9, 3 kez) |
| `yokla` | `adres`, `port` (isteğe bağlı) | Port verilirse TCP bağlantısı, yoksa ICMP/ARP; `sonuc`: `{"ayakta":bool,"ms":n}` |
| `kilitle` | `oturum` (isteğe bağlı) | Oturumu kilitler (`oturum` yeteneği ister; yalnız Windows servis kipinde, oturum parçası `LockWorkStation` çağırır; konsol kipinde `desteklenmiyor`) |
| `guncelle` | `simdi`, `surum`, `sira` (ipucu); eski tanımdaki `url`, `sha256`, `imza` kabul edilir ama **kullanılmaz** | "Şimdi denetle". Ajan bildirimi her zaman merkezin `/surum/bildirim.json` ucundan alır ve imzayla doğrular; merkezin verdiği adrese ya da özete tek başına güvenmez. Çıktı ilerleme satırlarıdır; `sonuc`: `{"durum","surum","hedef_surum","sira","ileti"}` (`durum` `bilgi.guncelleme.durum` değerlerinden). `bitti.kod` 0: `guncel`, `uygulaniyor`, `var`, `kapali`, `onay_bekliyor`; 1: diğerleri. Konsol kipinde yalnız bildirir. `uygulaniyor`dan ~1,5 sn sonra ajan `veda: guncelleme` yollar ve yeniden başlar |
| `oturum_bilgi` | – | Servis kipi: `sonuc`: `{"oturumlar":[...]}` (`bilgi.oturumlar` ile aynı biçim). Konsol kipinde `desteklenmiyor` |
| `ekran_goruntusu`, `pencereler`, `pencere`, `fare`, `klavye`, `kisayol` | aşağıda | Ekran ve girdi, yalnız Windows oturum parçasında ("Ekran ve girdi") |
| `tv` | `islem` + işleme göre alanlar (aşağıda) | Ağdaki televizyon (ADB), servis/konsol kipinde; yalnız `/yerel/tv`'den gönderilir ("Ağdaki cihazlar: televizyon") |
| `durdurma_kodu` | `islem`, `yontem`, `tuz`, `yineleme`, `ozet`, `sure_sn` | Servis kipi: durdurma/kaldırma kodunun özetini saklar (aşağıda); `sonuc`: `{"islem","gecerlilik"}`. Yalnız `/yerel/durdurma-kodu` ile gönderilir |
| `bildirim` | `baslik` (≤ 63), `metin` (1–255 karakter) | Windows oturum parçası tepsi simgesinden sessiz balon gösterir (yetenek `bildirim`). Yalnız merkezin fırlatma işi gönderir; `/yerel/gorev` kabul etmez (aşağıda "Cihazlar arası fırlatma") |

Desteklenmeyen tür: `bitti` `kod:-1`, `hata:"desteklenmiyor"`. Aynı anda en çok 4 görev; fazlası `hata:"mesgul"` (`durdurma_kodu`, `oturum_bilgi` ve `guncelle` bu sınıra sayılmaz). Ajan yeni ikiliye geçmeden hemen önce yeni görev kabulünü kapatır; o anda gelen görev başlatılmadan `kod:-1`, `hata:"guncelleniyor"` ile biter (denetim görevleri hariç).

**Gizli değer (`kabuk`):** `gizli`, komuta yazılmayacak parola ve belirteçler içindir. Ajan komutu bu ortam değişkenleriyle başlatır ve değer çıktıda geçerse yerine `•••` yollar; böylece görev kaydına da düşmez (4 bayttan kısa değer ve değerin dönüştürülmüş hâli örtülmez). Merkez değerleri günlüğe yazmaz. Yalnız `kabuk_gizli` yeteneğini bildiren ajana gider; bildirmeyene 409 `yetenek_yok` (eski ajan alanı yok sayar, komut boş değerle çalışırdı).

**Oturum seçimi (servis kipi):** oturuma bağlı görevlerin (`kabuk`, `claude`, `dosya_yukle`, `dosya_indir`, `dosya_bul`, `kilitle`) `arg`'ı isteğe bağlı iki ortak alan taşıyabilir; konsol kipindeki ajan ikisini de yok sayar:

- `oturum`: görevin çalışacağı oturumun kullanıcı adı (büyük/küçük harf ve `ALAN\` öneki gözetilmez) ya da Windows oturum kimliği. Boşsa: tek bağlı oturum; birden çoksa fiziksel konsoldaki etkin oturum, yoksa etkin (RDP) oturum, yoksa en küçük oturum kimliği.
- `sistem` (bool): `true` ise görev servisin kendisinde (Windows'ta SYSTEM) çalışır. Yalnız `kabuk` ve `dosya_*` için geçerlidir; `claude` ve `kilitle` için yok sayılır.

Bağlı oturum parçası yoksa (kimse oturum açmamış) ve `sistem` verilmemişse görev `hata:"oturum_yok"` ile biter; `wol`, `yokla`, `guncelle`, `oturum_bilgi`, `durdurma_kodu` her zaman serviste çalışır. Oturum parçasına aktarılan görevin çıktı akışı, çıkış kodu, iptal ve zaman aşımı yerel görevle aynıdır: zaman aşımı ve iptal servisin görev bağlamından gelir, parça süreç ağacını öldürür, hata kodu yine `zaman_asimi`/`iptal`'dir. Görev sürerken parça kapanırsa `hata:"oturum_koptu"`.

Zaman aşımında ajan süreci (alt süreçleriyle) öldürür ve `hata:"zaman_asimi"` döner. `iptal` aynı şekilde `hata:"iptal"`. Kesilen görev o ana dek bir `sonuc` ürettiyse (ör. `claude`'un oturum kimliği) `bitti.sonuc`'ta yine gelir.

`zaman_asimi_sn` verilmezse (0) süre türe göre seçilir (merkez ve ajan aynı kuralı uygular): `claude` 1800 sn, `dosya_yukle` ve `dosya_indir` 14400 sn, diğerleri 600 sn.

### `claude`

Ajan `claude -p --output-format stream-json --verbose [--model M] [--resume DEVAM] [--permission-mode IZIN_MODU] <ek_arg...>` çalıştırır; istem **standart girdiden** verilir. İkili PATH'te, sonra bilinen yerlerde aranır (Windows: `%USERPROFILE%\.local\bin\claude.exe`, `%APPDATA%\npm\claude.cmd`; Linux: `~/.local/bin/claude`, `~/.claude/local/claude`, `~/.npm-global/bin/claude`, `/usr/local/bin`, `/usr/bin`); bulunamazsa `hata:"claude_yok"`. npm'in `.cmd` kısayolu doğrudan çalıştırılmaz: gösterdiği `claude.exe` (ya da `node cli.js`) bulunup o çalıştırılır; bulunamazsa `cmd.exe /d /s /c` ile, argümanlar tırnaklanarak (cmd özel karakteri `"%!^&|<>` taşıyan argüman reddedilir). Çocuk süreç ajanın ortamını alır; yalnız üst Claude Code oturumunu bağlayan değişkenler (`CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_CODE_CHILD_SESSION`, `CLAUDE_CODE_MESSAGING_*`, `CLAUDE_CODE_EXECPATH`, `CLAUDE_PID`, `AI_AGENT`...) çıkarılır.

stream-json çevirisi (bilinmeyen olay türü yok sayılır; JSON olmayan satır olduğu gibi `out`):

| Olay | Çeviri |
|---|---|
| `assistant`, `message.content[].type=="text"` (üst düzey, `parent_tool_use_id` boş) | `out`; blok sonunda satır sonu yoksa eklenir |
| `stream_event`, `event.type=="content_block_delta"`, `delta.type=="text_delta"` (`--include-partial-messages` ile) | `out` parça parça; o iletinin tam `assistant` metni ikinci kez yazılmaz |
| `assistant`, `content[].type=="tool_use"` | `err`: `[arac] <name>: <kısa özet>` (en çok 160 harf; özet `command`, `file_path`, `pattern`, `url`, `query`, `description`... alanından) |
| `result` | `bitti.sonuc` |
| her olayın `session_id`'si | oturum kimliği |

`bitti.kod` claude'un çıkış kodudur. `bitti.sonuc`: `{"oturum","sure_ms","tur","maliyet_usd"(varsa),"sonuc"(en çok 64 KiB),"hatali"(result.is_error ise true)}`; `sure_ms` yoksa ölçülen süredir.

### Dosya görevleri

`dosya_yukle` tek parça: `{"yol","url","tek_siniri"}`. Dosya `tek_siniri` (boşsa 64 MiB) baytından büyükse ajan **yüklemeden** `bitti{kod:-1, hata:"parcali_gerekli", sonuc:{"ad","boyut"}}` döner; merkez çok parçalı adreslerle yeniden ister.

`dosya_yukle` çok parçalı: `{"yol","boyut","parca_boyutu","toplam_parca","parcalar":[{"no","url"}]}`. Parça `i` dosyanın `[(i-1)*parca_boyutu, i*parca_boyutu)` aralığıdır; `toplam_parca = ceil(boyut/parca_boyutu)` (boş dosya 1). Ajan dosyayı baştan sona okur; listede olan parçaları kendi adresine PUT eder, olmayanları yalnız özete katar. `sonuc`: `{"ad","boyut","sha256","etiketler":[{"no","etag"}]}` (bu görevde yüklenen parçaların ETag'leri). `boyut`/`toplam_parca` dosyayla tutmazsa `dosya_degisti`. Bir parça HTTP 403 alırsa (adresin süresi dolmuş olabilir) ajan durur: `bitti{hata:"url_suresi_doldu", sonuc:{"ad","boyut","etiketler":[o ana dek yüklenenler]}}`; merkez kalan parçalar için yeni adreslerle yeni görev yollar.

Her iki biçimde de dosya belleğe alınmaz, SHA-256 yüklerken hesaplanır, ağ hatası ve 5xx'te parça başına en çok 3 deneme yapılır, ilerleme `err` akışında en çok saniyede bir satır olarak bildirilir: `[yukleme] %42 12.3/29.0 MB` (indirmede `[indirme] ...`). Dosya yüklenirken boyutu değişirse `dosya_degisti`.

`dosya_indir`: `yol` boşsa `indirilenler`; `masaustu`, `belgeler`, `indirilenler` kullanıcının bilinen klasörüdür (Windows: Known Folder API, OneDrive yönlendirmesi dahil; Linux: `XDG_*_DIR` ortamı, `~/.config/user-dirs.dirs`, sonra `~/Desktop`, `~/Masaüstü`...; klasör yoksa oluşturulur). `yol` var olan bir klasörse ya da ayıraçla bitiyorsa dosya adı `ad`'dan alınır (temizlenir); değilse `yol` dosyanın tam yoludur. Mutlak olmayan yol `gecersiz_arg`. Hedef doluysa ve `ustune_yaz` false ise `ad (2).uzanti`, `ad (3).uzanti`... seçilir. İndirme aynı klasörde gizli geçici dosyaya yapılır, sonra yeniden adlandırılır; `sha256` tutmazsa geçici dosya silinir ve `hata:"ozet_uyusmuyor"`. `ac:true` ise dosya açılır (Windows `ShellExecute "open"`, Linux `xdg-open`); etkileşimli oturum yoksa (Windows oturum 0, Linux `DISPLAY`/`WAYLAND_DISPLAY` boş) indirme yine başarılıdır, `sonuc.acilamadi` nedeni taşır. `sonuc`: `{"yol","ad","boyut","sha256","acildi"(bool),"acilamadi"(neden)}`.

### Claude ve dosya hata kodları

| `hata` | Anlam |
|---|---|
| `claude_yok` | claude ikilisi bu cihazda yok |
| `dosya_yok` | dosya bulunamadı |
| `parcali_gerekli` | dosya tek parça sınırından büyük (yükleme yapılmadı) |
| `url_suresi_doldu` | hazır imzalı adres HTTP 403 ile reddedildi |
| `aktarim_hatasi` | S3'e ya da S3'ten aktarım başarısız |
| `ozet_uyusmuyor` | SHA-256 tutmadı (yarım dosya silindi) |
| `dosya_degisti` | dosya yüklenirken boyutu değişti |
| `yazilamadi` | hedef dosya ya da klasör yazılamadı |
| `nesne_yok` | S3 nesnesi yok (HTTP 404) |
| `s3_yok` | merkezde S3 ayarı/kimliği yok |
| `cok_aday` | desene birden çok dosya uydu; aktarım yapılmadı |
| `ortak_ag_yok` | hedefle aynı ağda çevrimiçi ajan yok |
| `uyanmadi` | hedef bekleme süresinde çevrimiçi olmadı |

### Oturum hata kodları

| `hata` | Anlam |
|---|---|
| `oturum_yok` | servis kipindeki ajanda bağlı oturum parçası yok (kimse oturum açmamış ya da istenen kullanıcının oturumu yok) |
| `oturum_koptu` | görev sürerken kullanıcı oturumundaki parça kapandı |

### Güncelleme hata kodları

| `hata` | Anlam |
|---|---|
| `guncelleniyor` | ajan kendini güncelliyor; görev başlatılmadı |
| `surum_yok` | merkezde geçerli (imzası doğrulanmış) sürüm bildirimi yok |

## Veda ve beklenmedik kopuş

Ajan bilerek ayrılırken `{"t":"veda","neden":...}` yollar ve bağlantıyı normal kapanışla (1000) kapatır: servis durdurma koduyla durdurulunca `durduruldu`, kaldırılınca `kaldirildi`, işletim sistemi kapanırken `kapanis`, uykuya geçerken `uyku` (Windows `PBT_APMSUSPEND`; ajan uyanma bildirimine ya da en geç 3 dakikaya dek yeniden bağlanmaz), kendini güncellerken ya da güncellemeyi geri alırken `guncelleme` (ardından süreç 75 koduyla çıkar, servis yöneticisi yeniden başlatır); konsol kipinde Ctrl-C/SIGTERM ile `durduruldu`, Linux servisi sistem kapanırken `kapanis`. Merkez veda alınca `veda` olayı yayınlar.

Merkez, **veda etmeden** kopan ajan için (bağlantı hatası, 3 nabız aralığı sessizlik, vedasız kapanış) bir bekleme sayacı kurar (varsayılan 3 dakika, `--kopma-suresi`/`MAESTRO_KOPMA_SURESI`; `0` kapatır). Ajan süre içinde yeniden bağlanırsa sayaç düşer. Dönmezse ve kimliği hâlâ etkinse `ajan_beklenmedik_koptu` olayı yayınlanır ve (tanımlıysa) kopma kancası çalışır. Merkezin kendisinin kapattığı bağlantılar (kimlik iptali, aynı kimlikle yeni bağlantı, merkez kapanışı) sayaç kurmaz. Sayaçlar bellektedir; merkez yeniden başlarsa bekleyenler düşer.

Beklenen kopma: televizyon uygulaması (Android ucu) ekran kapanınca veda etmez, bağlı kalmaya çalışır; televizyon beklemede ağı yine de kesebilir. Süre dolduğunda ajanın son bildirdiği durum `bilgi.android.ekran_acik:false` ise ya da ajan `tv_ekran` yetenekli bir gösterim ucuysa kopma beklenen sayılır: `ajan_beklenmedik_koptu` olayı yayınlanmaz, kopma kancası (Slack DM) çalışmaz; merkez günlüğüne bilgi satırı yazılır (`kopma beklenen sayıldı (<neden>), uyarı yok`). Olağan `koptu` olayı yine yayınlanır.

Kopma kancası (`--kopma-kancasi "<komut>"`, ortam `MAESTRO_KOPMA_KANCASI`): komut yöneticinin verdiği metindir ve kabukla çalışır (Linux `/bin/sh -c`, Windows `cmd.exe /d /s /c`), en çok 60 sn. Ajana ait değerler komut metnine eklenmez; yalnız ortam değişkeni olarak verilir: `MAESTRO_OLAY` (`ajan_beklenmedik_koptu`), `MAESTRO_AJAN_ID`, `MAESTRO_AJAN_AD`, `MAESTRO_AJAN_HOST`, `MAESTRO_AJAN_OS`, `MAESTRO_KOPMA_NEDENI` (`nabiz_yok`\|`kapandi`\|`koptu`), `MAESTRO_KOPMA_ZAMANI` ve `MAESTRO_SON_GORULME` (RFC 3339), `MAESTRO_CEVRIMDISI_SN`. Kanca içinde bu değişkenleri tırnaklayarak kullanın (`"$MAESTRO_AJAN_AD"`).

## Durdurma ve kaldırma kodu

Windows servisi `sc stop` ile durmaz (Stop denetimi kabul edilmez); durdurma ve kaldırma merkezden alınan kısa ömürlü kod ister.

1. Yönetici merkezde `maestro-ajan durdurma-kodu <ajan> [--islem durdur|kaldir] [--sure 10m]` çalıştırır → `POST /yerel/durdurma-kodu`.
2. Merkez 8 karakterlik kod (eşleştirme koduyla aynı Crockford alfabesi), 16 bayt rastgele tuz üretir ve `ozet = PBKDF2-HMAC-SHA256(KodDuzle(kod), tuz, 100000 yineleme, 32 bayt)` hesaplar. Ajana `durdurma_kodu` görevi gider: `{"islem","yontem":"pbkdf2-sha256","tuz"(base64),"yineleme","ozet"(base64),"sure_sn"}`. Kodun kendisi ajana gitmez, merkezde saklanmaz, günlüğe yazılmaz; yalnız bu yanıtta bir kez görünür (`ABCD-EFGH` biçiminde).
3. Ajan (servis) özeti ve kendi saatine göre bitişi bellekte ve veri klasöründe `durdurma-kodu.json` dosyasında (yalnız SYSTEM ve Administrators) saklar; her işlem için en çok bir kod (yenisi eskisinin yerine geçer). Konsol kipindeki ajan `desteklenmiyor` döner.
4. Cihazda yükseltilmiş komut isteminde `maestro-ajan-istemci durdur --kod XXXX-XXXX` (ya da `kaldir`) yerel denetim borusuna (yalnız SYSTEM ve Administrators) gider. Servis kodu sabit zamanlı karşılaştırmayla doğrular; kod tek kullanımlıktır, kaldırma kodu durdurmayı da kapsar, 5 yanlış denemede kod silinir. Doğruysa servis `veda` yollar ve durur (kaldırmada kendi servis kaydını da siler).

Kod `KodDuzle` ile sadeleştirilir (büyük harf, tire ve boşluk atılır, `O`→`0`, `I`/`L`→`1`).

### Kaldır ve iptal et

Konsoldaki ajan kartında "Kaldır ve iptal et" düğmesi (`POST /yerel/kendini-kaldir {"ajan","veriyi_koru"}`). Yalnız çevrimiçi ve `kendini_kaldir` yeteneğini bildiren ajanda çalışır: Windows servisi (önplan kipi dahil) ve systemd altında root çalışan Linux servisi (`/usr/local/bin` ikilisi, birim dosyası var, `systemd-run` bulunur). Konsol kipi bildirmez; merkez onlara hiçbir görev yollamaz (`409 yetenek_yok`; çevrimdışıysa `409 cevrimdisi`).

1. Merkez yeni bir kaldırma kodu üretir ve özetini `durdurma_kodu` göreviyle ajana gönderir (yukarıdaki gibi; `islem:"kaldir"`, 120 sn).
2. Kodun kendisini `kendini_kaldir` göreviyle iletir: `{"kod","veriyi_koru"}` (30 sn). Ajan kodu `kaldir --kod`'daki aynı depo ve doğrulamayla denetler; tutmazsa hiçbir şey silinmez (`kod_reddedildi`). Kod hiçbir yanıtta, günlükte, olayda, görev dosyasında ya da ajan çıktısında görünmez (görev dosyası argümanı tutmaz; `/yerel/gorev` bu türü `400` ile reddeder).
3. Ajan `bitti{kod:0,sonuc:{"kabul":true}}` yollar, ~1 sn sonra `veda{neden:"kaldirildi"}` ile ayrılır ve kendini kaldırır:
   - Windows: servis kaydını siler (`DeleteService`), koruma kurallarını (güvenlik duvarı, Defender dışlaması) kaldırır, ikilisinin geçici bir kopyasını `kaldir-temizle --pid <servis> --plan <…>` komutuyla başlatır ve çıkar. Kopya servis sürecinin bitmesini bekler; kurulum klasöründeki ikiliyi ve `.eski/.yeni/.bozuk` kopyalarını, veri klasörünü (kimlik, açık günlük dahil), kullanıcı profillerindeki `%LOCALAPPDATA%\Maestro\{ajan,el,el-varliklar,masa}` klasörlerini siler, boş kalan `Program Files\Maestro`, `ProgramData\Maestro` ve `%LOCALAPPDATA%\Maestro`'yu kaldırır, en sonda kendi geçici kopyasını `cmd` ile siler. Önplan kipinde yalnız veri klasörü silinir.
   - Linux: kabulden önce `systemd-run --on-active=4 … servis-kaldir --ikiliyi-sil --veriyi-sil` ile geçici bir birim zamanlar (servisin denetim grubunda olmadığı için birim durdurulurken sürer): birim durdurulur ve etkisizleştirilir, birim dosyası ve eki, veri klasörü ve ikili silinir.
4. Merkez bağlantının bitmesini en çok 30 sn bekler, sonra kimliği iptal eder (`iptal_edildi` olayı) ve `kaldirildi` olayını yayınlar (`neden`: `ayrildi` ya da süre içinde ayrılmadıysa `ayrilmadi`; ikincisinde de kimlik iptal edilir, çünkü ajan kodu kabul etmiştir). Yanıt `{"ok","id","ad","ayrildi","iptal"}`. Aynı ajana süren ikinci istek `409 kaldirma_suruyor`.

İptal edilmiş kimlik: servis kipindeki Linux ajanı merkezden `iptal` alınca birimini `systemctl disable --now --no-block` ile durdurur. Windows servisi iptalde boşta bekler; kodsuz elle kaldırma adımlarını konsol gösterir (servisi etkisizleştirme ve silme, süreci durdurma, iki güvenlik duvarı kuralı, varsa Defender dışlaması ve iki klasör).

## Yerel API (`/yerel`)

| Yol | Ne |
|---|---|
| `GET /yerel/ajanlar` | `[{"id","ad","cevrimici","varsayilan","son_gorulme","bilgi","surum","durum"}]` |
| `POST /yerel/kod` `{"ad"}` | `{"kod","gecerlilik"}` |
| `POST /yerel/gorev` `{"ajan","tur","arg","zaman_asimi_sn","bekle","kaynak"}` | `ajan`: kimlik ya da ad (büyük/küçük harf ve Türkçe harf duyarsız); boşsa varsayılan. `bekle:true` ise yanıt akışlıdır: satır satır JSON (`cikti`... `bitti`). Değilse `{"gorev"}`. `tur:"durdurma_kodu"` burada kabul edilmez (`400 gecersiz_istek`) |
| `POST /yerel/durdurma-kodu` `{"ajan","islem","sure_sn"}` | `islem` `durdur` (varsayılan) ya da `kaldir`; `sure_sn` varsayılan 600, en az 30, en çok 86400. Ajana `durdurma_kodu` görevini yollar ve bitmesini bekler (en çok 40 sn). Yanıt `{"kod","islem","gecerlilik","ajan","ad"}`; kod yalnız burada görünür. Ajan konsol kipindeyse `409 desteklenmiyor`, çevrimdışıysa `409 cevrimdisi` |
| `POST /yerel/kendini-kaldir` `{"ajan","veriyi_koru"}` | Cihazdan kaldır ve kimliği iptal et (yukarıda "Kaldır ve iptal et"); en çok ~110 sn sürer. Yanıt `{"ok","id","ad","ayrildi","iptal"}`; kod içermez. Hatalar: `409 cevrimdisi`, `409 yetenek_yok`, `409 kod_reddedildi`, `409 kaldirma_suruyor`, `504 zaman_asimi`, ajanın görev hatası (`desteklenmiyor`, `baslatilamadi`) |
| `GET /yerel/gorev/{id}` | Durum ve birikmiş çıktı (son 1 MiB) |
| `POST /yerel/gorev/{id}/iptal` | |
| `POST /yerel/varsayilan` `{"ajan"}` | |
| `POST /yerel/ajan/{id}/ad` `{"ad"}` | |
| `DELETE /yerel/ajan/{id}` | Kimliği iptal eder, bağlantıyı düşürür |
| `GET /yerel/ajan/{id}` | Tek ajanın `/yerel/ajanlar` satırı (`{id}` kimlik ya da ad; boşluk varsayılan ajan) |
| `GET /yerel/olaylar` | Sunucu-gönderimli olay akışı (bağlandı, koptu, görev başladı/bitti); panel için. Ajan olayları: `veda` (`neden`), `bilgi_degisti`, `ajan_beklenmedik_koptu` (`neden`: `nabiz_yok`\|`kapandi`\|`koptu`, `son_gorulme`); `koptu` olayında ajan veda ettiyse `neden` veda nedenidir |
| `POST /yerel/dosya/al` `{"ajan","yol","zaman_asimi_sn"}` | Ajandaki dosyayı S3'e yükletir; akışlı; `sonuc`: aktarım nesnesi |
| `POST /yerel/dosya/gonder` `{"ajan","ref"\|"yerel_yol","hedef","ac","ustune_yaz","zaman_asimi_sn"}` | Nesneyi ajana indirtir; `yerel_yol` (merkezin diskinde, mutlak) önce S3'e yüklenir; akışlı; `sonuc`: `{"nesne","indirme"}` |
| `POST /yerel/dosya/aktar` `{"kaynak","hedef","yol","hedef_yol","ac","ustune_yaz","zaman_asimi_sn"}` | Kaynak yükler, hedef indirir, nesne silinir; akışlı; `sonuc`: `{"nesne","indirme","silindi"}` |
| `POST /yerel/dosya/indir-pi` `{"ref","yol","ustune_yaz"}` | Nesneyi merkezin kendi diskine indirir (`yol` mutlak; klasörse ya da ayıraçla bitiyorsa nesnenin adıyla); akışlı; `sonuc`: `{"yol","ad","boyut","sha256"}` |
| `POST /yerel/dosya/temizle` | 24 saatten eski nesneleri siler, yarım çok parçalı yüklemeleri iptal eder; `{"silinen","iptal_edilen","kalan"}` |
| `POST /yerel/uyandir` `{"hedef","ag","uzerinden","bekle_sn"}` | Wake-on-LAN (aşağıda); akışlı; `sonuc`: `{"hedef","hedef_ad","uzerinden","uzerinden_ad","ag","yayin","macler","zaten_cevrimici","beklendi","uyandi","sure_sn"}` |
| `GET /yerel/surum[?yenile=1]` | Güncel bildirimin özeti `{"var","surum","sira","gecerlilik","suresi_doldu","platformlar","anahtar","alinma","hata"}`; `yenile` S3'ten hemen alır |
| `POST /yerel/guncelle` `{"ajan","hepsi","simdi"}` | Bildirimi S3'ten hemen yeniler; hedef(ler)e (`hepsi`: bütün etkin ajanlar; yoksa ad çözümü, boşsa varsayılan) `simdi` değilse `guncelleme_var` ipucu (sürümü bildirimdekiyle aynı olana gönderilmez), `simdi` ise `guncelle` görevi (900 sn) yollar. Yanıt `{"bildirim":<surum özeti>,"ajanlar":[{"id","ad","surum","durum","gorev"}]}`; `durum`: `ipucu_gonderildi`, `gorev_gonderildi`, `guncel`, `cevrimdisi`, `gonderilemedi`, `ayri` (sürümü bu akıştan bağımsız televizyon uygulaması; ipucu ve görev gitmez). Geçerli bildirim yokken ipucu kipi `503 surum_yok` |

Ad çözümünde eşleşme yoksa `404 {"hata":"ajan_yok"}`, birden çok eşleşme varsa `409 {"hata":"belirsiz","adaylar":[...]}`. Ajan çevrimdışıysa `409 {"hata":"cevrimdisi"}`; görev kuyruğa alınmaz.

"Akışlı" uçlar, istek geçerliyse ve ajanlar çözüldüyse `200` ile satır satır JSON döner (`bekle:true` görev akışıyla aynı biçim): bilgi ve ilerleme satırları `{"t":"cikti","gorev":"","akis":"err","veri":"..."}`, sonda tek `{"t":"bitti","gorev":"","kod":0|-1,"hata":"...","sonuc":{...}}`. Akış başlamadan önceki hatalar düz JSON'dur: bozuk istek `400 gecersiz_istek`, S3 yok `503 s3_yok`, ajan sorunları yukarıdaki gibi. İstemci bağlantıyı keserse merkez süren alt görevi iptal eder.

## Dosya aktarımı (S3)

Dosya merkezin belleğinden ve WebSocket'ten geçmez: merkez S3 uyumlu nesne deposu için hazır imzalı adres üretir, ajanlar doğrudan HTTPS ile yükler/indirir. İmza AWS Signature V4 sorgu imzasıdır (`X-Amz-Algorithm=AWS4-HMAC-SHA256`, `X-Amz-SignedHeaders=host`, gövde `UNSIGNED-PAYLOAD`), yol tarzı adres: `https://<uç>/<kova>/<anahtar>`. Adres ömrü 30 dakikadır (S3 süreyi isteğin başladığı anda denetler; süren aktarım kesilmez).

- Ayarlar (merkez): `--s3-adres`/`MAESTRO_S3_ENDPOINT` (yalnız https; ör. `https://s3.example.com`), `--s3-bolge`/`MAESTRO_S3_REGION` (varsayılan `us-east-1`), `--s3-kova`/`MAESTRO_S3_BUCKET`, `--s3-onek`/`MAESTRO_S3_ONEK` (varsayılan `aktarim/`). Adres ve kovanın varsayılanı yoktur. Kimlik yalnız ortamdan: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (varsa `AWS_SESSION_TOKEN`). Adres, kova ya da kimlik yoksa dosya uçları `s3_yok` döner, merkezin geri kalanı çalışır.
- Anahtar: `<önek><yyyy-aa-gg>/<16 hex rastgele>/<temiz ad>`. Ad temizliği: yol ayıracı ve `<>:"|?*` → `_`, denetim ve biçim karakterleri atılır, boşluklar teke iner, sondaki nokta/boşluk atılır, en çok 120 harf (uzantı korunur), Windows aygıt adları (`CON`, `NUL`...) `_` önekli; Türkçe harfler korunur. Anahtar imzada her bayt `%XX` olacak biçimde (A-Z a-z 0-9 `-._~` hariç, `/` korunur) bir kez kodlanır.
- Başvuru (`ref`): `s3://<kova>/<anahtar>`; yalnız merkezin kovasında ve öneki altında kabul edilir.
- `dosya/al`: `yol` ajanın işletim sisteminde mutlak değilse desen sayılır ve `dosya_bul` ile `masaustu`, `belgeler`, `indirilenler` altında (her birinde en çok 20) aranır; tek eşleşme yoksa aktarım yapılmaz (`dosya_yok` ya da `cok_aday`, `sonuc.adaylar`). Boyut bilinmiyorsa önce tek PUT denenir; `parcali_gerekli` gelirse (ya da boyut zaten sınırdan büyükse) çok parçalı yükleme açılır: parça boyutu en az 16 MiB, parça sayısı en çok 1000 (gerekirse boyut ikiye katlanır), bir görevde en çok 1000 parça adresi. `url_suresi_doldu` gelirse kalan parçalar yeni adreslerle istenir (en çok 20 görev); başarısız yükleme iptal edilir (`AbortMultipartUpload`).
- Merkez yüklenen nesnenin adını, boyutunu ve SHA-256'sını `aktarimlar.json`'da tutar; `dosya/gonder` ve `dosya/indir-pi` indirmeyi bu özetle doğrulatır (kayıt yoksa doğrulama yapılmaz).
- Nesneler en çok 24 saat kalır: `dosya/aktar` başarılı indirmeden hemen sonra siler; merkez saatte bir ve `dosya/temizle` ile 24 saatten eski nesneleri siler ve 24 saatten eski yarım çok parçalı yüklemeleri iptal eder. Aktarımda indirme başarısızsa nesne silinmez (`dosya/gonder` ile yeniden denenebilir).

## Sürüm dağıtımı ve kendini güncelleme

### Bildirim

Her sürümün tanımı `bildirim.json`'dur; GitHub Actions derlerken üretir ve imzalar (`araclar/imza`). Biçim (üretici tek biçimde yazar: iki boşluk girintili JSON, harita anahtarları sıralı, sonda tek satır sonu):

```json
{
  "surum": "1.2.0",
  "sira": 1764400000,
  "gecerlilik": "2030-04-01T12:00:00Z",
  "en_dusuk_sira": 0,
  "dosyalar": {
    "linux/amd64":   {"ad": "maestro-ajan-istemci-1.2.0-linux-amd64",       "boyut": 12345678, "sha256": "<64 hex>"},
    "linux/arm64":   {"ad": "maestro-ajan-istemci-1.2.0-linux-arm64",       "boyut": 11234567, "sha256": "<64 hex>"},
    "windows/amd64": {"ad": "maestro-ajan-istemci-1.2.0-windows-amd64.exe", "boyut": 13456789, "sha256": "<64 hex>"}
  },
  "ekler": {"maestro-merkez-1.2.0-linux-arm64": {"ad": "maestro-merkez-1.2.0-linux-arm64", "boyut": 1, "sha256": "<64 hex>"}},
  "notlar": "commit <sha> (...)"
}
```

`surum` anlamsal sürüm; `sira` her yayında kesin artan tamsayı (derlemenin Unix zamanı); `gecerlilik` derlemeden 90 gün sonra; `en_dusuk_sira` isteğe bağlı taban (en çok `sira`); `dosyalar` platforma göre ajan ikilileri (yalnız `windows|linux|darwin` / `amd64|arm64|386|arm`); `ekler` özeti imzalanan ama ajanın indirmediği dosyalar (merkez ikilisi; `/indir` bunları vermez). Dosya adı ve sürüm `[A-Za-z0-9._-]`, `..` yok, ilk harf nokta değil; özet 64 küçük onaltılık harf; boyut 1 bayt - 512 MiB.

### İmza

`bildirim.json.imza`: `{"yontem":"ed25519","anahtar":"<16 harf>","imza":"<base64, 64 bayt>"}`. İmzalanan ileti `"maestro-surum-bildirimi/1\n"` + **yayımlanan dosyanın tam baytlarıdır**; doğrulayıcı dosyayı yeniden yazmaz, kanonik biçime çevirmez (bir bayt farkı imzayı bozar). `anahtar`, açık anahtarın SHA-256 özetinin ilk 8 baytıdır (onaltılık).

Güvenilen açık anahtarlar ikiliye gömülüdür (`surum/anahtarlar.go`): `birincil` ve `yedek` üretim anahtarları; geliştirme anahtarına (`gelistirme`) yalnız sürümü `gelistirme` ya da `0.0.0-` ile başlayan ikili güvenir ve `-tags surum` ile derlenen yayın ikilisinde geliştirme anahtarı hiç yoktur. Merkez ve S3 hiçbir özel anahtar tutmaz; merkez yalnız açık anahtarlarla doğrular.

### Ajanın kuralları

Ajan sırayla denetler (herhangi biri tutmazsa bildirim reddedilir, hiçbir şey indirilmez ya da değiştirilmez):

1. İmza güvenilen bir anahtarla doğrulanıyor; yapı geçerli.
2. `gecerlilik` geçmemiş.
3. `sira` ≥ ajanın sakladığı taban (`taban_sira`, gördüğü en büyük `en_dusuk_sira`; imzası doğrulanan ve süresi dolmamış her bildirimde yükseltilir).
4. `sira` ≥ kabul edilen son sıra (`kabul_sira`). Bildirimdeki `surum` çalışan sürümse "güncel" (kabul_sira = sira). Değilse `sira` kabul edilen son sıradan **kesin büyük** olmalı ve sürüm (ikisi de anlamsal sürümse) çalışandan eski olmamalı.
5. İkili `<merkez>/indir/<ad>` ile indirilir (yönlendirme izlenir), boyutu ve SHA-256'sı bildirimle karşılaştırılır; tutmazsa silinir.

Bu durum ajanın korumalı veri klasöründe `guncelleme.json`'dadır (aşağıda). Bir sıra iki kez uygulanıp sağlık onayı alamadıysa ya da yeni sürüm çöktüyse o sıra "yakılır" (`kabul_sira` = sıra; bir daha denenmez).

Denetim zamanı: bağlandıktan 10 sn sonra (son otomatik denetimden en az 10 dk geçtiyse), sonra 6 sa ±%10; `guncelleme_var` gelince 0-60 sn içinde; `guncelle` görevinde hemen. Görevler sürüyorsa en çok 30 dk (yerinde kurulumda 2 dk) beklenir, sonra ertelenir (`ertelendi`; indirilen dosya silinir). `--guncelleme-kapali` (ortam `MAESTRO_GUNCELLEME_KAPALI=1`) otomatik ve görevle güncellemeyi kapatır, durumu bildirir; bekleyen bir güncellemenin sağlık denetimi ve geri alması yine çalışır. Konsol kipi (`calistir`) yalnız bildirir, ikiliye dokunmaz.

### Yerine koyma, sağlık onayı ve geri alma (servis kipi)

1. Yeni ikili `<ikili>.yeni`'ye indirilir ve doğrulanır; görevler bitince yeni görev kabulü kapanır.
2. `guncelleme.json`'a **önce** `bekleyen` (eski/yeni sürüm, sıra, ikili, yedek) yazılır, sonra takas: Windows'ta çalışan ikili `<ikili>.eski`'ye, `.yeni` ikilinin yerine adlandırılır; Linux'ta ikili `.eski`'ye sert bağlanır, `.yeni` ikilinin üzerine atomik adlandırılır. Takas başarısızsa geri çevrilir.
3. Merkeze `veda: guncelleme`; süreç **75** koduyla çıkar. Windows servis yöneticisinin kurtarma eylemi (5 sn) ya da systemd `Restart=always` yeni ikiliyi başlatır. Oturum parçaları `kapan` alır; yeni servis yedekten çalışan eski parçaları sonlandırır, sürümü farklı parçayı kapatır (5 sn'de çıkmazsa sonlandırır) ve kendi parçasını başlatır.
4. Her servis açılışında, bağlanmadan önce: `bekleyen` varsa ve çalışan sürüm `bekleyen`deki yeni sürümse başlama sayacı (aynı açılış içinde; Linux `boot_id`, Windows açılış anı) artar. Sayaç 3'ü aşarsa (çökme döngüsü) ya da onaysız çalışma süresi 15 dakikayı bulursa geri alınır. Yeni sürüm merkeze **60 sn kesintisiz bağlı** kalınca onaylanır (`kabul_sira` = sıra, `bekleyen` silinir; `.eski` elle dönüş için kalır). Onaysız çalışma süresi takastan bu yana geçen duvar saatine değil, yeni sürümün gerçekten çalıştığı süreye bağlıdır (30 sn'de bir diske yazılır; uyku ve saat sıçraması sayılmaz): takastan hemen sonra kapatılıp günler sonra açılan makine geri almaz.
5. Geri alma: Windows'ta çalışan (yeni) ikili `<ikili>.bozuk`'a, `.eski` ikilinin yerine; Linux'ta `.eski` ikilinin üzerine adlandırılır; `veda: guncelleme`, çıkış 75, eski ikili başlar. Çalışan sürüm `bekleyen`deki yeni sürüm değilse (takas tamamlanmamış) işaret silinir.

Sınır: yeni ikili bu denetime ulaşamadan (Go çalışma zamanı başlarken) çökerse kendiliğinden geri alınmaz; elle dönüş için `<ikili>.eski` durur.

### Yükseltilmiş kurulumla yerinde güncelleme

`maestro-ajan-istemci kur` (Windows) servis kuruluyken: kurulu sürüm (durum borusundan ya da `<ikili> surum`) aynıysa durumu yazar ve 0 ile çıkar; daha yeniyse ya da kurulu yayın sürümünün yerine geliştirme ikilisi isteniyorsa reddeder; eskiyse:

- Servis çalışıyorsa denetim borusuna (yalnız SYSTEM ve Administrators) `{"komut":"guncelle-yerine","yol","surum","bildirim","imza"}` yollar. **Servis** dosyayı korumalı yere (`<ikili>.yeni`) kopyalar ve imzalı bildirimle (verilmediyse merkezden alır) kendi kurallarıyla doğrular; imzasız ikili yalnız kurulu sürüm geliştirme sürümüyse kabul edilir. Doğrularsa yanıt verir ve yukarıdaki 2-5 işler. Hatalar: `dogrulanamadi`, `mesgul`, `ayni_surum`, `onay_bekliyor`.
- Servis bu komutu bilmiyorsa (`bilinmeyen`) `--durdurma-kodu` ile önce servisi durdurur; servis duruyorsa ikiliyi kurulum kendisi değiştirir (eskisi `.eski`), `bekleyen` işaretini yazar ve servisi başlatır.

Linux'ta `servis-kur` birim kuruluysa aynı karşılaştırmayı yapar ve eskiyse ikiliyi atomik değiştirir, `bekleyen` yazar, `systemctl restart` eder. İki kurulum da `--bildirim` ile verilen bildirimin imzasını kendi anahtarlarıyla ve kendi özetini denetler (bozuk indirmeyi yakalamak için; güvenlik sınırı değildir) ve yeni kurulumda kabul edilen sırayı yazar.

### Merkez ve S3

S3 (özel kova) düzeni: `surumler/<surum>/<ad>` (ikililer, ekler, o sürümün `bildirim.json(.imza)`) ve `surumler/guncel/bildirim.json(.imza)`. Önek merkezde `--surum-onek` (ortam `MAESTRO_SURUM_ONEK`, varsayılan `surumler/`). Yükleyen `araclar/yayinla`'dır: imzayı ve özetleri denetler, kovadaki güncelden küçük ya da eşit sıralı bildirimi `--zorla` olmadan yüklemez; güncel çifti en son (önce imza, sonra bildirim) yazar.

Merkez güncel çifti S3'ten okur, açık anahtarlarla doğrular ve **yalnız doğrulanmış** çifti sunar (yeni çift doğrulanmazsa öncekini sunmayı sürdürür; kovadan kaldırılırsa sunmaz), 1 dk önbellekte tutar ve 5 dk'da bir (`--surum-yoklama`) arka planda yoklar. `/indir/<ad>` yalnız güncel bildirimin `dosyalar`ındaki adlar için `surumler/<surum>/<ad>` anahtarına 5 dk ömürlü hazır imzalı GET adresi verir (`302`, `Cache-Control: no-store`); başka her ad `404` (kova listelenmez, başka anahtar istenemez). Hız sınırı IP başına dakikada 20 `/indir`, 60 bildirim ve betik isteği (`429`, `Retry-After: 60`).

Güven sınırı: merkez hiçbir şey imzalamaz. Merkezi ya da kovayı ele geçiren biri en kötü güncellemeyi **saklayabilir** ya da daha eski ama imzalı ve süresi dolmamış bir bildirimi sunabilir: ajan kabul ettiği son sıradan küçük ya da eşit sırayı ve tabanın altını reddeder; eski bildirim en geç geçerlilik sonunda (90 gün) tümden reddedilir. Hiç güncellenmemiş ajan (kabul_sira 0) için eski bildirim, çalışan sürümden eski sürüm kuralıyla reddedilir.

## Uyandırma (Wake-on-LAN)

`hedef` ajan adı/kimliği ya da ham MAC'tir. Ajansa MAC ve ağları son `bilgi`den gelir. Ham MAC için `ag` (CIDR) ya da `uzerinden` zorunludur (`400 gecersiz_istek`); ham MAC bilinen bir ajana aitse bekleme o ajanla yapılır.

Seçim: hedefin her ağı kanonik CIDR'a indirilir (`192.0.2.20/24` → `192.0.2.0/24`; `ag` verilmişse yalnız o). Aynı CIDR'ı bildiren **çevrimiçi** ajanlar (hedef hariç; `uzerinden` verildiyse yalnız o) aday olur. Sıra: hedefin kablolu ağı önce, sonra adayın o ağdaki kartının kablolu olması, sonra adın alfabetik sırası. Seçilen ajana hedefin o ağdaki her MAC'i için (kablolular önce) `wol {mac, yayin}` gider; `yayin` o ağın yönlü yayın adresidir (`/31` ve `/32`'de boş: ajan bütün kartlarından yayınlar). Ham MAC + yalnız `uzerinden`: ajanın tek ağı varsa onun yayını, yoksa boş. Ortak ağ yoksa `ortak_ag_yok`; açıklama hedefin ağlarını ve çevrimiçi ajanların ağlarını sayar. Hedef zaten çevrimiçiyse paket gönderilmez (`zaten_cevrimici`). `bekle_sn` (varsayılan 90, 0 beklemez, en çok 3600) boyunca hedefin bağlanması beklenir; olmazsa `uyanmadi` (hedefin `uyanma.hizli_baslatma` açıksa açıklamaya "Hızlı Başlatma açık: kapatılmış PC uzaktan uyandırılamaz" eklenir).

## Masa tüneli

Masa penceresi (kullanıcı oturumundaki WebView2) panelin konsol sayfasını ajanın kimliğiyle, ikinci bir giriş olmadan ve tarayıcıya gizli değer konmadan açar:

```
pencere ──http/ws──> tepsi vekili (127.0.0.1) ──https/wss + X-Maestro-Bilet──> merkez /pwa/ajan/masa/* ──http/ws + X-Maestro-Yerel──> panel
```

Tasarım, tepsi vekilinin kuralları ve izin listesinin gerekçesi: [masa tasarımı](../ajan/MASA-TASARIM.md#masa-tüneli). Ortak kurallar `masatunel` paketinde, merkez tarafı `sunucu/merkez/masa_*.go`, vekil `ajan/masavekil`.

### Bilet

1. Oturum parçası bileti servisten oturum borusuyla ister (`masa_bilet_iste`, `ajan/oturumipc`). Servis isteği merkeze kendi WebSocket'inden `masa_bilet_iste` olarak iletir; `oturum` alanını parçanın beyanından değil borunun doğrulanmış oturumundan koyar. Merkez `masa_bilet` ile yanıtlar (bekleme en çok 15 sn); servis parçaya yalnız bileti, `sure_sn`'yi ve kimliğindeki merkez adresini iletir. **Ajan belirteci kullanıcı oturumuna hiç inmez.**
2. Biçim `m1.<kimlik>.<gizli>` (63 harf): `kimlik` 8 rastgele bayt, 16 onaltılık harf (gizli değildir, arama anahtarıdır); `gizli` 32 rastgele bayt, 43 harf base64url. Merkez yalnız gizlinin SHA-256 özetini **bellekte** tutar (diske ve günlüğe yazılmaz); karşılaştırma sabit zamanlıdır, bilinmeyen kimlikte de aynı karşılaştırma yapılır.
3. Ömür 10 dakikadır (`sure_sn: 600`); alan taraf bitişi kendi saatiyle hesaplar.
4. Bağlılık: ajan kimliği, biletin istendiği ajan WebSocket bağlantısı ve Windows oturumu (Linux yerel masa biletinde uid). Bilet yalnız o bağlantı merkezde ajanın geçerli bağlantısı olduğu ve ajan kaydı `etkin` olduğu sürece geçerlidir. Merkez oturumun işletim sistemine bakmaz.
5. Yenileme: `yenile` dolu ise o bilet geçerli olmalı ve aynı ajan, aynı oturum, aynı bağlantıdan gelmelidir (yoksa `bilet_gecersiz`). Yeni bilet aynı "aile"dedir; eski bilet en çok 30 sn daha geçer (yoldaki istekler düşmesin). Masa WebSocket'leri aileye bağlıdır: ailenin son biletinin süresi yenilenmeden dolarsa kapanır.
6. Bilet biter: süre dolunca; ajan bağlantısı bitince (kopma, aynı kimlikle yeni bağlantı); kimlik iptalinde (`DELETE /yerel/ajan/{id}`, anında); `masa_bilet_iptal` ile (servis, oturumdaki parça ayrılınca yollar); merkez yeniden başlayınca (bellekte).
7. Sınırlar: ajan başına dakikada 30 bilet (yenileme dahil) ve en çok 32 canlı bilet; aşılırsa `cok_fazla_istek`.
8. Merkezde masa tüneli yapılandırılmamışsa `masa_yok`. Ajan ayarı `masa` (varsayılan açık; kalıcı yeri servisin veri klasöründeki `masa.json`, `kur --masa=false|true` yazar; ayrıca `servis --masa=false` ya da ortam `MAESTRO_MASA_KAPALI=1` zorla kapatır): kapalıysa servis isteği merkeze hiç iletmez, parçaya `masa_kapali` döner.
9. Oturum parçası (masa denetleyicisi) bileti hem vekil hem de konsolun ayarını okumak için kullanır (`GET /pwa/ajan/masa/masa/ayar`, vekilsiz, `X-Maestro-Bilet` ile). Parça biletleri paylaşır (onbellek): ömrü en az 2 dk kalan bilet yeniden kullanılır, boştayken yenileme yapılmaz; dakikada bir ayar okunsa da saatte en çok ~8 bilet alınır. Merkez 401 derse bilet atılır ve bir kez taze bilet alınır; ajan yeniden bağlanınca (eski biletler ölür) önbellek boşaltılır.

### Yerel masa bileti soketi

Linux'ta oturum parçası yoktur; tarayıcısız bir yerel istemci (SENSEI'de Python ses istemcisi) bileti ajan servisinden bir Unix alan soketiyle alır ve tünele **vekilsiz** bağlanır (`X-Maestro-Bilet` ile HTTP ve WebSocket). Tasarım ve gerekçe: [masa tasarımı](../ajan/MASA-TASARIM.md#linux-yerel-masa-bileti); istemcinin tam sözleşmesi (istek/yanıt örnekleri, yaşam döngüsü): [`ajan/masayerel/BENIOKU.md`](../ajan/masayerel/BENIOKU.md).

- Açma: servis `--masa-yerel U` (ortam `MAESTRO_MASA_YEREL`; kurulumda `servis-kur --masa-yerel U` ya da `kur.sh --masa-yerel U` systemd eki yazar, `--masa-yerel-kapat` siler). Verilmezse soket yoktur (varsayılan). Açıkken ajan `bilgi.yetenekler`'e `masa_yerel` ekler.
- Soket `/run/maestro-ajan/masa.sock` (`--masa-yerel-soket`); dizin systemd `RuntimeDirectory` (root, 0711), soket `0600`, sahibi U. Bağlanan sürecin uid'i çekirdekten (`SO_PEERCRED`) alınır; U'nunki değilse (root dahil) `{"t":"hata","hata":"yetkisiz"}` yazılıp bağlantı kapanır.
- Çerçeve: tek satır JSON + `\n` (en çok 4096 bayt), `t` türdür, istek-yanıt sırayla; `istek` (isteğe bağlı, en çok 64 yazdırılabilir ASCII) yanıtta aynen döner.

  | İstek | Yanıt |
  |---|---|
  | `{"t":"masa_bilet_iste","istek","yenile"?}` | `{"t":"masa_bilet","istek","bilet","sure_sn","bitis","tunel","ajan_id","ad","oturum"}` ya da `{"t":"masa_bilet","istek","hata","neden"}` |
  | `{"t":"masa_bilet_iptal","istek"}` | `{"t":"masa_bilet_iptal","istek"}` (ya da `hata`) |
  | `{"t":"durum","istek"}` | `{"t":"durum","istek","bagli","ajan_id","ad","tunel","oturum","surum"}` |
  | bozuk, bilinmeyen tür, sınır dışı alan | `{"t":"hata","istek"?,"hata":"gecersiz_istek","neden"}` |

- Ajan merkeze `masa_bilet_iste{oturum: <uid>}` yollar; merkez bileti Windows'taki gibi verir. `tunel` = kimlikteki merkez + `/masa` (ör. `https://maestro.example.com/pwa/ajan/masa`); `bitis` ajanın saatiyle (bilgi; istemci `sure_sn`'yi kendi saatiyle saymalı). Ajan belirteci sokete hiçbir zaman yazılmaz.
- Bilet tutan bağlantı kapanınca (ve aynı uid'in geçerli bilet tutan başka bağlantısı yoksa) ajan `masa_bilet_iptal{oturum: <uid>}` yollar: biletler düşer, açık masa WebSocket'leri `4011 oturum_ayrildi` ile kapanır.
- Sınırlar: dakikada 6 bilet (yenileme dahil), 4 eşzamanlı bağlantı (aşan `{"t":"hata","hata":"mesgul"}` alıp kapanır), satır 4096 bayt (aşan `gecersiz_istek` alıp kapanır), ilk istek 10 sn, istekler arası 15 dk boşta, 5 geçersiz istekten sonra kapanış.
- Hata kodları: `masa_kapali`, `masa_yok`, `cevrimdisi`, `bilet_gecersiz`, `cok_fazla_istek`, `gecersiz_istek`, `ic_hata` (Windows yolundakilerle aynı) ve soketin `yetkisiz`, `mesgul`. `neden` kısa Türkçe açıklamadır, iç ayrıntı taşımaz.

### `/pwa/ajan/masa/*` (tünel öneki olmadan `/masa/*`)

- Bilet yalnız `X-Maestro-Bilet` başlığıyla gelir (HTTP istekleri ve WebSocket el sıkışması); sorgudaki ya da URL'deki bilet sayılmaz, `Sec-WebSocket-Protocol` kullanılmaz. Ajan belirteci (`Authorization`) bu ağaçta geçmez.
- Sıra: tünel kapalı → `404`; bilet yok, bozuk, geçersiz, süresi dolmuş ya da ajanı bağlı değil → `401 {"hata":"yetkisiz"}` (neden söylenmez; biletsiz biri izin listesini de yoklayamaz); hedef geçersiz ya da izin listesinde yok → `404`; yol var, yöntem yok → `405`; ajan başına dakikada 600 istek ya da 4 eşzamanlı WebSocket aşıldı → `429`; panele ulaşılamadı ya da panel anahtarı okunamadı → `502`; gövde 1 MiB'tan büyük → `413`.
- Hedef kuralı, ham istek hedefine (yol temizlenmeden, kodlama çözülmeden) uygulanır: hedef `/` ile başlar (mutlak biçimli `http://...` ve `*` reddedilir); yol en çok 256 bayt ve yalnız `A-Z a-z 0-9 - . _ ~ /`; yüzde kodlaması, ters bölü, `;`, boş bölüm (`//`), `.` / `..` ve nokta ile başlayan bölüm yok (kök `/` ve sondaki tek bölü hariç); sorgu en çok 256 bayt ve yalnız `A-Z a-z 0-9 - . _ ~ = &`. Panele iletilen yol denetlenen yolun aynısıdır.
- Varsayılan izin listesi (`--masa-izinli` ile değişir; biçim `"YÖNTEMLER YOL; ..."`, `YOL` `/*` ile biterse önek, yöntemler `GET HEAD POST PUT PATCH DELETE WS`):

  | Yöntem | Panel yolu |
  |---|---|
  | GET, HEAD | `/`, `/app.js`, `/konsol.js`, `/pencere.js`, `/posta.js`, `/ag.js`, `/three.module.min.js`, `/vad/*`, `/pwa/*` |
  | GET | `/api/durum` |
  | POST | `/api/stt-token` |
  | WS | `/ws` |
  | GET, HEAD, POST | `/masa/*` (panel tanımadığı masa ucunu `404` ile reddeder) |

- `POST /api/stt-token`: panel belirteci ElevenLabs'ten alır; bağlantı koparsa isteği bir kez yineler, yine olmazsa (zaman aşımında yinelemeden) `502 {"hata":"<Türkçe açıklama>"}` döner. ElevenLabs'in hata yanıtı yinelenmez, o da `502`; anahtar yoksa `503`.
- Panele giden istek: yalnız `Accept`, `Accept-Language`, `Cache-Control`, `Content-Type`, `If-Modified-Since`, `If-None-Match`, `Pragma`, `Range`, `User-Agent` iletilir (Cookie, Authorization, Origin, Referer, `Cf-*`, `X-Forwarded-*`, istemciden gelen her `X-Maestro-*`, atlamalı başlıklar ve `Accept-Encoding` atılır); merkez ekler: `X-Maestro-Masa: <ajan kimliği>`, `X-Maestro-Masa-Oturum: <Windows oturum kimliği; Linux yerel masa biletinde uid>`, `X-Maestro-Yerel: <panelin yerel anahtarı>`. Yanıttan yalnız `Accept-Ranges`, `Cache-Control`, `Content-Encoding`, `Content-Language`, `Content-Length`, `Content-Range`, `Content-Type`, `ETag`, `Expires`, `Last-Modified`, `Vary`, `X-Content-Type-Options` geçer (`Set-Cookie` ve `Location` geçmez; yönlendirme izlenmez).
- Dönüştürülmezlik: merkez bu ağaçtaki **her** yanıtın (panelinkiler, kendi hata yanıtları, WebSocket reddi) `Cache-Control`'una `no-transform` ekler (panelinkiyle birleşir, örn. `no-store, no-transform`). Gerekçe: merkezin önündeki bir ara katman (ör. Cloudflare Rocket Loader) HTML'deki betikleri yeniden yazarsa, kökeni tepsi vekili (127.0.0.1) olan sayfada hiçbir betik çalışmaz. Cloudflare `no-transform` taşıyan yanıtı dönüştürmez.
- Gövde özeti: `200` dönen `GET` HTML ve JavaScript yanıtlarında (`text/html`, `text/javascript`, `application/javascript`...) merkez panelden aldığı gövdenin özetini `X-Maestro-Govde-Ozeti: sha256=<64 onaltılık>` ile yollar (gövde 8 MiB'ı aşarsa özetsiz akar). Tepsi vekili gövdeyi özetle karşılaştırır, uymazsa sayfaya `502` verir; özet yoksa HTML'de ara katman izi (`/cdn-cgi/`, `-text/javascript"`, `-module"`, `data-cf-settings`, `rocket-loader`, `cloudflareinsights`) arar. Masa denetleyicisi pencereyi göstermeden önce sayfanın girişini (`GET /pwa/ajan/masa/?masa=1`, biletle, vekilsiz) aynı denetimden geçirir; yolda değişmişse pencere gösterilmez, tepside "Masa sayfası yolda değiştirildi" bildirimi çıkar ve neden masa günlüğüne yazılır. Başlık sayfaya iletilmez.
- Sınırlar: tek yanıt en çok 64 MiB (parça parça akar, belleğe alınmaz; aşarsa bağlantı kesilir; özetli HTML/JS gövdesi en çok 8 MiB belleğe alınır), tek istek en çok 5 dk. WebSocket: ileti en çok 1 MiB (aşan ileti iki ucu `1009` ile kapatır), iki yönde 5 dk veri yoksa `1001`, iki uca 30 sn'de bir ping (yanıtsızsa `1001`), ajan başına en çok 4 eşzamanlı.
- WebSocket kapanışı: bir uç kapatırsa öbür uç aynı kodu ve nedeni alır (gönderilemeyen kodlarda `1001`). Merkez kapatırsa `4011` ve neden: `bilet_suresi_doldu`, `ajan_koptu`, `kimlik_iptal`, `oturum_ayrildi`; merkez kapanırken `1001 merkez_kapaniyor`.
- Günlük: masa WebSocket'i başına bir açılış ve bir kapanış satırı (ajan kimliği, oturum, yol, kapatan, kod, süre, ileti sayısı) ve yeni bilet ailesi başına "masa bileti verildi" satırı; bilet, anahtar ve gövde yazılmaz.
- Merkez ayarı (varsayılan kapalı): `maestro-merkez sunucu --masa-panel http://127.0.0.1:8081` (ortam `MAESTRO_MASA_PANEL`), `--masa-panel-anahtar DOSYA` (ortam `MAESTRO_MASA_PANEL_ANAHTAR`; boşsa `~/maestro-panel/.yerel-anahtar`, panelin `X-Maestro-Yerel` anahtarı; her istekte okunur), `--masa-izinli` (ortam `MAESTRO_MASA_IZINLI`). Panel adresi geri döngü değilse merkez uyarı yazar (anahtar ağdan geçer).

Panel tarafı: `X-Maestro-Masa` yalnız geçerli `X-Maestro-Yerel` ile birlikte gelirse "masa bağlantısı" sayılır (yerel bir süreç de `X-Maestro-Masa` yazabilir; anahtarı bilen yalnız merkez ve panel); anahtarsız, biçimsiz, yinelenmiş ya da `Origin`/`Cookie`/`Cf-*` taşıyan masa isteği `403` alır ve günlüğe yazılır. Panel masa sınıfına kendi izin listesini de uygular (anahtara bakan iç uçlar masaya kapalı; listede olmayan `404`). Masa uçları: `GET /masa/ayar` → çağıran ajanın `{"dinleme": bool, "hassasiyet": 1..10}` (varsayılan `true`, `5`), `izinler` ve, konsolda alkış mikrofonu seçildiyse, `"mikrofon": {"kimlik", "ad"}` (yoksa alan yazılmaz: Windows varsayılanı). Konsol seçimi `POST /api/masa/ayar {ajan, mikrofon: {kimlik, ad} | null}` ile yapar (sahibin tarayıcı kapısı; masa sınıfına kapalı), panel `masa-ayar.json`'da ajanın kaydına yazar; masa sayfası seçimi `masa_durum.mikrofon` ile alır ve kendi mikrofonunu (`getUserMedia`) etiketi ada uyan aygıta geçirir. Masa WebSocket'inin iletileri (`masa_merhaba`, `masa_karsilama`, `masa_durum`, `masa_tts`, `masa_kart_okundu`, `masa_onay_red`, `masa_posta`, `masa_kapat`) ve onay kuralı (sıradan kart sesle ve elle; posta gönderimi varsayılan kapalı; "her zaman sor" masadan hiç): ["Onay kuralı"](../ajan/MASA-TASARIM.md#onay-kuralı) ve ["Posta kararı"](../ajan/MASA-TASARIM.md#posta-kararı). Masadan posta onayı açıksa posta taslağı kartı `masa_posta` (kimlik `posta:<tid>`) ile gelir ve olağan `onay_yanit` ile yanıtlanır; masa `/api/posta/*`'a ulaşamaz.

### Masa tüneli hata kodları

| `hata` | Anlam |
|---|---|
| `masa_yok` | merkezde masa tüneli yapılandırılmamış |
| `masa_izin_yok` | sahibi bu ajandan Maestro'ya konuşmayı kapattı (izin `masa`). Yalnız `izin` yeteneğini bildiren ajana; bildirmeyene `masa_yok` döner |
| `masa_kapali` | ajanda masa kipi kapalı (ayar `masa`); merkeze sorulmadı |
| `bilet_gecersiz` | yenilenmek istenen bilet geçersiz, süresi dolmuş ya da başka ajan/oturum/bağlantının |

## Ajan izinleri

Her ajan için, o cihazdan Maestro'ya söz ve komut gelip gelemeyeceği merkezde saklanır ve merkez ile panel tarafından zorlanır; ajana güvenilmez, ajan yalnız görünümünü (dinleyici, pencere, tepsi) buna uydurur. Maestro'nun ajanı yönetmesi (görevler: `kabuk`, `claude`, ekran, girdi, dosya, tv…) bu izinlerden **etkilenmez**.

| İzin | Anlamı | Zorlama |
|---|---|---|
| `masa` | Bu ajandan Maestro'ya konuşma (masa penceresi, SENSEI ses terminali) | Merkez bilet vermez (`masa_izin_yok`), kapatılınca o ajanın bütün biletlerini iptal eder ve açık masa WebSocket'lerini `4011 izin_kapali` ile keser, masa ağacındaki istek `403 masa_izin_yok`; panel masa sınıfı isteği ve `ws_masa`'yı `403` ile reddeder, açık bağlantıyı keser, o masadan başlamış turu durdurur |
| `dinleme` | Çift alkışla uyanma (sürekli mikrofon); televizyonda ve SENSEI'de (her zaman dinleyen cihaz) cihazın mikrofonuyla dinleme (etkin uç) | Ajan (dinleyici durur); panelin `/masa/ayar` `dinleme`'si de kapalı döner. `masa` kapalıyken dinleme de etkin değildir. Televizyonda panel bu ajanı etkin uç yapmaz, sözünü kabul etmez ve konuşma tanıma belirteci vermez; uygulama da mikrofonu açmaz |
| `el` | Kamerayla el kontrolü | Ajan (kamera açılmaz, açıksa kapanır; sayfaya `masa_kamera_durum {durum:"izin_yok"}`) |
| `ogretme` | Göstererek öğretme: Maestro bu cihazda sahibinin tarayıcıda gösterdiği işi kaydedebilir ve öğrenilen işi sahibinin tarayıcısında yineleyebilir | Merkez: `tarayici` görevinde kayıt başlatmak ve sahibin Chrome'unda tekrar (kuru tekrar dahil) izin kapalıyken `403 ogretme_kapali` alır. İzin istemeyenler: süren kaydı bitirme, iptal, durum ve ayrı tarayıcı profilinde tekrar (`tarayici:"ayri"`, komutta `--ayri`). **Varsayılan KAPALI**: yeni kayıt onu açmaz; kayıtta alan yoksa kapalı sayılır. Konuşma izninden bağımsızdır |

- **Saklama:** `ajanlar.json` kaydında `izinler` (`{"masa":bool,"dinleme":bool,"el":bool}`). Alanı olmayan eski kayıtta `masa`, `dinleme` ve `el` açık sayılır ve dosya bir kez yeniden yazılır. **Yeni kayıtta hepsi kapalı** başlar.
- **Ajana iletim:** `izinler` çerçevesi her `hosgeldin`'in ardından (ajan çevrimdışıyken değişen izin bağlanınca gelir) ve değişince. Ajan `merhaba`'da `izin` yeteneğini bildirir. Windows servisi izinleri `oturumipc` durumunda (`izinler`) parçaya iletir; Linux `masayerel` soketinin `durum` yanıtı da `izinler` taşır.
- **Yerel API:** `POST /yerel/ajan/{id}/izin {masa?, dinleme?, el?, kaynak?}` (en az biri; ad çözümü diğer uçlarla aynı) → `{ok, id, ad, izinler, degisti, iletildi}`. `GET /yerel/ajanlar` ve `GET /yerel/ajan/{id}` satırlarında `izinler`. Değişiklik merkez günlüğüne (`ajan izinleri değişti: … (kaynak …)`) ve olay akışına (`izin_degisti`, `neden`: `masa:kapali,…`) yazılır. Komut satırı: `maestro-ajan izin <ajan> [masa|dinleme|el acik|kapali]...`. Panelde konsol ucu `POST /api/ag/izin` (Access + sahibin e-postası). Uç ve komut panelin "her zaman sor" kalıbındadır (Maestro kendiliğinden açamaz; otomatik onayda da sorulur).
- **Yerel tercihle ilişki:** merkez izni üst sınırdır; ajanın yerel tercihi (tepsiden "Dinlemeyi duraklat") yalnız daraltır, etkin durum = izin VE yerel tercih. Yerel tercih izin kapanıp açılınca kendiliğinden değişmez. Ajan `bilgi.masa`'da `yerel_duraklat`'ı ayrıca bildirir; `bilgi.masa.durum`: `izin_kapali` (konuşma merkezden kapalı); dinleme izni kapalıyken `konsol_kapali`.

## Göstererek öğretme: tarayıcı görevi

Tek görev türü `tarayici` (yetenek `tarayici`), Windows servis kipinde kullanıcının oturum parçasında yürür (Chrome orada); yeteneği bildirmeyen ajana merkez `409 yetenek_yok` verir. Ajan `playwright-cli`'yi (npm `@playwright/cli`, sabit 0.1.25, kullanıcı kapsamında `%APPDATA%\npm`) çalıştırır; sahibinin Chrome'una **Playwright Extension** (`mmlmfjhmonkocbjadbfplnigmagldckm`) üzerinden bağlanır (`attach --extension=chrome`; CDP portu açılmaz; çerez cihazdan çıkmaz). Çalışma klasörü `%LOCALAPPDATA%\Maestro\ogretme` (`kayitlar/`, `cikti/`, geçici `tekrar/`, `girdi/`); playwright-cli'nin sayfa anlıkları her işlemden sonra silinir; iz ve video kapalı.

Argüman `{islem, ad?, sure_sn?, tarayici?: uzanti|ayri, adres?, betik?, param?, dosyalar?, kuru?, oturum?, belirtec?}`; sonuç `{islem, durum, ad, tarayici, baslangic, bitis, kalan_sn, neden, dosya, eylem, sure_sn, deger, ekran, hata, not}`.

| İşlem | Ne yapar |
|---|---|
| `kayit_baslat` | (yalnız `ogretme` izniyle) eklentiye bağlanır (sahibi bağlantı sayfasını onaylar; `belirtec` varsa sormadan), kırmızı `maestro-ogren` sekme grubunda yeni sekme (`adres`), `recording-start`; tepsi balonu. Süre sınırı `sure_sn` (30-1800, varsayılan 600) dolunca kayıt kendiliğinden biter ve dosyaya yazılır. Tek kayıt (`kayit_suruyor`) |
| `kayit_bitir` | `recording-stop`; kod `kayitlar/<ad>-<zaman>.js` (başına `adres` için `goto`), oturum bırakılır (sekmeler açık kalır). **Kod sonuca konmaz** (merkezin görev kaydına girmesin); Maestro `dosya al` ile alır |
| `kayit_iptal` | süren kaydı dosya yazmadan bitirir; süren kayıt yoksa **temizlik**: `kayitlar/*.js` ve `cikti/*.png` silinir (Maestro ham kaydı aldıktan sonra çağırır) |
| `kayit_durum` | `kayitta` (kalan süre) / `bitti` (süresi dolan) / `yok` |
| `tekrar` | (`ogretme` izniyle; `tarayici:"ayri"` izinsiz) `betik` GÖVDEdir: ajan onu `async page => { const P = <JSON>; <gövde> }` içine koyar (değerler JSON olarak P'ye girer, koda karışmaz); `dosyalar` çalışma klasörüne kopyalanıp P'ye yolu verilir; `P.kuru`, `P.ekran` (ekran görüntüsü yolu) ajan ekler. Birleştirilmiş betik ve girdi kopyaları koşudan sonra silinir. `kuru_tamam` / `tamam`; betik hatası `betik_hatasi` |

Hata kodları: `ogretme_kapali` (merkez, 403), `arac_yok`, `eklenti_yok` (Chrome profillerinde eklenti yok; `PlaywrightEklentiAdresi`), `kayit_suruyor`, `kayit_yok`, `baglanamadi`, `betik_hatasi`. Kullanım kaydı özeti param DEĞERLERİNİ ve belirteci yazmaz. Komut satırı: `maestro-ajan tarayici-kayit <ajan> baslat <ad> [--sure] [--adres] [--ayri] | bitir | iptal | durum`, `maestro-ajan tarayici-tekrar <ajan> <betik> [--param ad=değer]… [--param-dosya ad=yol]… [--dosya ad=ajandaki yol]… [--kuru] [--ayri]` (belirteç `MAESTRO_TARAYICI_BELIRTEC` ortamından). Maestro tarafı `maestro-ogren` (`sunucu/pi/bin`, işleme `sunucu/pi/lib/ogretme.py`): parametreye çevirme, dinamik kimlik reddi, yayın düğmesinin önüne onay kapısı (`if (P.kuru) …`), kuru koşu; `maestro-ogren yayinla` ve `--kuru`'suz `tarayici-tekrar` panelde her zaman sorulur. Masa penceresi göstergesi: panel `POST /api/masa-kayit {ajan, durum: basladi|bitti, ad, bitis}` (yerel) → pencereye `{t:"masa_kayit"}`.

## Ekran ve girdi

Windows ajanının kullanıcı oturumunda (servis kipinde oturum parçası) çalışan altı görev türü. Hepsi oturuma bağlıdır
(`oturum` alanı yukarıdaki gibi; `sistem:true` yok sayılır, SYSTEM olarak hiçbir zaman çalışmaz) ve kilitli oturumda,
oturum açılmamışken ya da güvenli masaüstünde (kilit ekranı, UAC) `oturum_kilitli` ile reddedilir (`kisayol`'un yalnız Core
Audio kullanan `ses_*` adları kilitliyken de çalışır). Canlı yayın, dönemli yakalama ya da tuş kaydı API'si **yoktur**; her ekran görüntüsü tek
karedir.

**Yetenekler.** Oturum parçası `merhaba` iletisinde (`ajan/oturumipc`, `yetenekler`) `ekran`, `pencere`, `girdi`,
`kisayol` bildirir; servis bunları kendi `bilgi.yetenekler`'ine ekler (tercih edilen oturumun parçası bağlıyken). Merkez
`/yerel/gorev` ve `/yerel/ekran`'da türün yeteneğini (`ekran_goruntusu`→`ekran`, `pencereler`/`pencere`→`pencere`,
`fare`/`klavye`→`girdi`, `kisayol`→`kisayol`, `ogeler`/`adimlar`→`oge`) arar; yoksa görev gönderilmez: `409 {"hata":"yetenek_yok"}`. Linux ajanı bu
yetenekleri bildirmez.

| tur | arg | sonuc |
|---|---|---|
| `ekran_goruntusu` | `alan` (`hepsi` varsayılan \| `monitor` + `monitor` N \| `pencere`: ön plan penceresinin görünen çerçevesi \| `bolge` + `bolge` `{sol,ust,genislik,yukseklik}`), `olcek` (0–1), `en_buyuk` (uzun kenar px), `bicim` (`png` \| `jpeg`), `kalite` (1–100, 85), `imlec` (bool), `url` (merkezin hazır imzalı PUT adresi), `satir_ici_siniri` (bayt; varsayılan 256 KiB, en çok 640 KiB) | `zaman`, `sure_ms`, `alan`, `monitor`, `bolge` (yakalanan sanal px), `genislik`/`yukseklik` (görüntü px), `olcek`, `bicim`, `boyut`, `sha256`, `imlec` `{x,y}`, `sanal_ekran`, `monitorler`, `on_plan`; görüntü sınırın altındaysa `satir_ici:true` + `veri` (base64), değilse `url`'ye yüklenir (`yuklendi:true`); ikisi de olmazsa `goruntu_buyuk` |
| `pencereler` | `hepsi` (bool: uygulama penceresi olmayan görünürler de) | `pencereler` `[{tutamac,baslik,sinif,surec,pid,bolge,monitor,kucultulmus,buyutulmus,on_plan,yukseltilmis,uygulama}]` (Z sırası; gizli/cloaked olanlar yok), `monitorler`, `sanal_ekran`, `on_plan` (tutamaç) |
| `pencere` | seçici `tutamac` (`0x…`) \| `baslik` (`*` `?` joker, büyük/küçük ve Türkçe harf duyarsız) \| `surec` (`notepad`/`notepad.exe`); boşsa ön plan. `islem`: `odakla`, `kucult`, `buyut`, `geri`, `kapat` (WM_CLOSE), `tasi` (`x`,`y`; isteğe bağlı `genislik`,`yukseklik`), `boyut`, `monitor` (`monitor` N), `sonraki_monitor`, `onceki_monitor`, `yasla_sol`/`sag`/`ust`/`alt` | `islem`, `yontem` (`api` \| `kisayol` \| `tus`), `pencere`, `on_plan`, `not`; seçime birden çok pencere uyarsa `cok_pencere` + `adaylar` |
| `fare` | `islem`: `tasi`, `tikla`, `cift`, `sag`, `orta`, `bas`, `birak`, `surukle` (`hedef_x`,`hedef_y`, `sure_ms` ≤ 10000), `tekerlek` (`dikey`, `yatay` çentik, ≤ 50); `x`,`y` (sanal masaüstü px; boşsa imlecin yeri), `goreli`, `dugme` (`sol`\|`sag`\|`orta`), `sayi` (1–3), `kullanici_girdisi` (`iptal`\|`bildir`) | `islem`, `konum`, `pencere` (noktadaki), `olay_sayisi`, `kullanici` `{fare,klavye,ilk_ms}`, `not` |
| `klavye` | `islem` `yaz`: `metin` (Unicode, en çok 2000 karakter; `\n` Enter, `\t` Tab; başka denetim karakteri yok), `gecikme_ms` (≤ 200); `islem` `tus`: `tuslar` (`["ctrl+shift+esc"]` ya da `["win","shift","left"]`; tuş tablosu `ajan/klavye`), `tekrar` (≤ 50); ortak `kullanici_girdisi`, `takilanlari_birak` | `islem`, `karakter`, `olay_sayisi`, `tuslar`, `pencere` (ön plan), `kullanici`, `birakilan`, `sure_ms`. **Metin sonuçta, görev kaydında ve günlükte yer almaz** |
| `kisayol` | `ad` (aşağıda), `deger` (`ses_ayarla`/`parlaklik` 0–100; `ses_ac`/`ses_kis` adımı 1–100, 10), `sessiz` (bool), `yon` (`sonraki`\|`onceki`), `metin` (`pano_yaz`, ≤ 64 KiB), `hedef`, `hedef_arg` (`uygulama_ac`) | `ad`, `yontem`, `not`, `ses` `{seviye,sessiz}`, `on_plan`, `pencere`, `parlaklik`, `pano` (yalnız `pano_oku`), `uzunluk`, `pid` |
| `ogeler` (0.9.0) | pencere seçicisi, `ara`, `ekran_disi` (bool), `en_cok` (150, en çok 600) | `pencere`, `ogeler` `[{no,rol,ad,kimlik,deger,durum,islemler,bolge,pencere}]`, `toplam`, `kesildi`, `sure_ms`, `not`. Hedefin açılan menüleri ve iletişim kutuları dahildir. Parola alanının değeri hiç okunmaz; merkez `ogeler`'i saklamaz |
| `adimlar` (0.9.0) | pencere seçicisi, `adimlar` (1–25) `[{is,oge,ad,rol,metin,tuslar,tekrar,x,y,tik,dikey,pencere,kosul,ms}]`, `onayli`, `ogeler` (sonunda oku), `ara`, `en_cok` | `adimlar` `[{no,is,ne,yontem,sure_ms,not,hata,ileti,adaylar}]`, `istenen`, `pencere`, `on_plan`, `ogeler`, `kullanici`. İlk hatada durur. **`metin` hiçbir kayda girmez** |

`adimlar` işleri: `odakla`, `bas`, `yaz`, `odak`, `gor`, `ac`, `kapat`, `isaretle`, `isareti_kaldir`, `tus`, `tikla`, `kaydir`, `bekle`
(`kosul`: `sure`, `durul`, `var`, `yok`). Bozuk bir adım varsa dizi hiç başlamaz. Öge işi Windows UI Automation ile yapılır, imleci ve odağı
değiştirmez; öge kendisi basılamıyorsa ortasına gerçek tık verilir (`yontem:"fare"`). Her öge işinden önce `fare`/`klavye` denetimleri
aynen geçerlidir (kilitli oturum, onay yüzeyi, yükseltilmiş pencere) ve öge tazelenir. Sahibi hedef pencereyi kullanıyorsa ya da adım gerçek
girdi istiyorsa `kullanici_etkin`; başka pencerede çalışıyorsa öge işi sürer.

Kısayol adları: `masaustu_goster`, `gorev_gorunumu`, `uygulama_degistir`, `pencere_sonraki_monitor`,
`pencere_onceki_monitor`, `pencere_tam_ekran`, `pencere_kucult`, `pencere_kapat`, `medya_oynat_duraklat`,
`medya_sonraki`, `medya_onceki`, `ses_ac`, `ses_kis`, `ses_sessiz`, `ses_ayarla`, `ses_durum`, `parlaklik`, `pano_oku`,
`pano_yaz`, `ekran_kapat`, `uygulama_ac`, `adres_ac`. Önce gerçek API denenir (Shell `ToggleDesktop`, Core Audio, pano, `SC_MONITORPOWER`,
`ShellExecuteEx`, pencere API'si); olmazsa eşdeğer tuş birleşimi (`yontem:"kisayol"`) ya da medya tuşu (`yontem:"tus"`).
`adres_ac`: `hedef` yalnız `http`/`https` adres (`protokol.AdresDenetle`: makine adı var, kullanıcı adı/parola yok, boşluk,
tırnak, ters bölü ve denetim karakteri yok, ≤ 2048 bayt), `hedef_arg` boş; adres `ShellExecuteEx`'e tek parça, argümansız verilir
(varsayılan tarayıcı). Komut satırı ve ajan ayrı ayrı denetler.

**Koordinatlar.** `fare`'nin `x`,`y`'si ve bütün `bolge`'ler sanal masaüstü pikselidir (Per-Monitor DPI v2: gerçek piksel,
birincil monitörün sol üstü 0,0; eksi değer olabilir). Görüntü pikselinden çevrim:
`x = bolge.sol + floor((xg + 0.5) * bolge.genislik / genislik)` (y için aynı).

**Emniyet.** Bir oturumda aynı anda tek girdi görevi (öbürü en çok 5 sn bekler, sonra `girdi_mesgul`). Bizim bastığımız her
tuş ve düğme görev sonunda (hata ya da iptalde de) bırakılır; 2 sn'den uzun basılı kalan tuşu bekçi bırakır (`bas`'ta
10 sn). Gerçek kullanıcının girdisi düşük düzey kancalarla (yalnız sayılır; tuş kaydedilmez) izlenir: `surukle` ve `yaz`
varsayılan olarak durur (`kullanici_etkin`), tek tık/tuş tamamlanır ve sonuçta `kullanici` bildirilir. Hedef pencere ya da
nokta yükseltilmiş bir sürecinse (UIPI) `yukseltilmis_pencere`. Ctrl+Alt+Del üretilmez, Win+L yerine `kilitle` görevi
(`yasak_kisayol`). Görev başında Ctrl/Alt/Shift/Win basılı görünürse 600 ms beklenir, sonra `degistirici_basili`
(`takilanlari_birak` ile önce bırakılır). Yazarken ön plan değişirse `odak_degisti`.

**Gizlilik ve kayıt.** Merkez ekran ve girdi görevlerinin her birini (başladı/bitti) `kullanim.jsonl`'e yazar:
`{zaman,olay,gorev,ajan,ajan_ad,tur,ozet,kaynak,kod,hata,metin_gizli}`. `ozet` metin içermez (`yaz: 19 karakter (metin
gizli)`, `tuş: ctrl+shift+esc`, `tikla sol (812,-40)`, `monitör 2, ölçek 0.50, jpeg`, `pano_yaz: 120 karakter (metin
gizli)`); piksel, pano içeriği ve yazılan metin kayda, günlüğe ve `gorevler/` dosyalarına girmez. `ekran_goruntusu`'nun
`veri`'si ve `kisayol`'un `pano`'su yalnız görevin **ilk** tüketicisine (bekleyen `/yerel/gorev` ya da `/yerel/ekran`
akışı) bir kez gider (en çok 1 dk tutulur); saklanan ve `GET /yerel/gorev/{id}` ile okunan sonuçta yoktur
(`veri_kaldirildi:true`, `pano_gizli:true`). `GorevIstegi.kaynak` (isteğe bağlı: `maestro-ajan:<kullanıcı>`,
`konsol:<e-posta>`) kayda yazılır; yalnız bilgi içindir.

| Yol | Ne |
|---|---|
| `POST /yerel/ekran` `{"ajan","arg":<ekran_goruntusu arg>,"yol","ustune_yaz","kaynak","zaman_asimi_sn"}` | Tek ekran görüntüsü; akışlı; `sonuc`: `ekran_goruntusu` sonucu + `yol` ya da `nesne`. S3 varsa merkez `arg.url`'yi kendisi verir (büyük görüntü ajandan doğrudan S3'e). `yol` (merkezin diskinde, mutlak; dosya ya da ayıraçla biten klasör: `ekran-<ajan>-<zaman>.png`) verilirse görüntü oraya yazılır ve S3 nesnesi **hemen silinir**; verilmezse nesne 24 saatte temizlenir (ya da küçükse `veri` satır içi döner). S3 yoksa satır içi sınır 640 KiB. Varsayılan zaman aşımı 120 sn |
| `GET /yerel/kullanim[?ajan=&n=50]` | Son `n` (≤ 500) kullanım kaydı, eskiden yeniye |

| `hata` | Anlam |
|---|---|
| `oge_yok`, `cok_oge` | öge yok, okunduğundan beri değişti ya da beklenen görünmedi (111); ada birden çok öge uydu, `adimlar[].adaylar` (112) |
| `oge_islem`, `oge_parola` | öge etkin değil ya da işi desteklemiyor; parola alanına ögeyle yazılmaz (113) |
| `onay_gerek` | gönderen, para harcayan ya da silen düğme (basma, açma, işaretleme): `onayli` ve adımda düğmenin tam adı gerekir (114) |
| `uygulama_yanitsiz` | uygulama süresinde yanıt vermedi; iş yapılmış olabilir, kendiliğinden yinelenmez (115) |
| `yetenek_yok` | (merkez, `409`) ajan bu türün yeteneğini bildirmiyor; görev gönderilmedi |
| `oturum_kilitli` | oturum kilitli, kimse oturum açmamış ya da güvenli masaüstü |
| `yukseltilmis_pencere` | hedef pencere/nokta ya da öndeki pencere yükseltilmiş (yönetici) bir sürecin; Windows girdiyi engeller. Fare, imleç hedefe varmadan düğmeye basmaz |
| `kullanici_etkin` | sahibi fareyi ya da klavyeyi kullandı; iş durdu |
| `girdi_mesgul` | bu oturumda başka bir girdi görevi sürüyor |
| `yasak_kisayol` | Ctrl+Alt+Del ya da Win+L (bunun için `kilitle`) |
| `pencere_yok`, `monitor_yok` | seçiciye uyan pencere ya da monitör yok |
| `cok_pencere` | seçiciye birden çok pencere uydu (`sonuc.adaylar`) |
| `kabuk_penceresi` | masaüstü ya da görev çubuğu bu işleme açık değil |
| `korunan_pencere` | `fare`/`klavye`: ön plandaki ya da tıklanacak noktadaki pencere Maestro'nun onay yüzeyi (masa penceresi, konsol sekmesi); komut çıkışı 109 |
| `sinir_asildi` | metin, olay, süre, tekrar ya da boyut sınırı |
| `goruntu_buyuk` | görüntü satır içi sınırdan büyük ve yükleme adresi yok |
| `odak_degisti` | yazarken ön plan penceresi değişti; yazılan karakter sayısı sonuçta |
| `degistirici_basili` | görev başında Ctrl/Alt/Shift/Win basılı |

## Ağdaki cihazlar: televizyon

Maestro, ağdaki Fire TV / Android TV'ye o cihazla **aynı yerel ağdaki** bir ajan üzerinden ADB ile ulaşır. Ajan cihazın TCP
5555'ine doğrudan bağlanır (adb sunucusu, USB ve TLS/kablosuz hata ayıklama eşleşmesi yok); ADB tel protokolünün gereken alt
kümesi `ajan/adb`'dedir (saf Go): CNXN (sürüm `0x01000001`, en büyük yük 256 KiB, kimlik `host::features=shell_v2,cmd`), AUTH
(jetonun `RSA PKCS#1 v1.5 / SHA-1` imzası; `RSAPUBLICKEY` yalnız eşleşmede), OPEN/OKAY/WRTE/CLSE akışları (her WRTE'den sonra
OKAY beklenir), `shell,v2,raw:` (stdout/stderr/çıkış kodu; cihaz `shell_v2` bildirmiyorsa `shell:`, çıkış kodu bilinmez),
`exec:` (ham ikili: `screencap -p`) ve yalnız dosya göndermek için `sync:` (SEND/DATA ≤ 64 KiB/DONE; pull, list, delete yok).
Cihaz STLS isterse `tls_gerekli`.

**Yetenek.** Ajan `tv` yeteneğini servis ya da konsol kipinde (Windows ve Linux) veri klasörü varsa bildirir; oturum parçası
bildirmez. `MAESTRO_TV_KAPALI=1` kapatır. Merkez `tv` görevini yalnız bu yeteneği bildiren ajana gönderir; `/yerel/gorev` `tur:"tv"`
isteğini `400 gecersiz_istek` ile reddeder (kimlik, ajan seçimi, APK aktarımı ve kayıt `/yerel/tv`'de). `tv` ile birlikte
`tv_parcali`: ajan `kur`da parçalı paketi, `imza` denetimini ve `diller` seçimini bilir. Merkez parçalı paket uzantılı (`.apkm`, `.xapk`, `.apks`) ya da `imza`/`diller` içeren `kur`u yalnız
`tv_parcali` bildiren ajana gönderir (yoksa akışta `yetenek_yok`).

**Eşleşme anahtarı.** Ajanın veri klasöründe `tv-adb-anahtar.pem` (2048 bit RSA, PKCS#8 PEM; ilk tv görevinde üretilir;
`KorunmusYaz`: Windows'ta yalnız SYSTEM ve Administrators, Linux'ta 0600). Anahtar ve imza günlüğe, sonuca, merkeze gitmez;
televizyonun izin penceresinde görünen parmak izi (Android biçimli açık anahtarın MD5'i, `AA:BB:…`) `baglan` sonucunda verilir.

**Ağ sınırı.** Ajan yalnız kendi ağ kartlarının (sanal kartlar süzülmüş, `bilgi.ag` ile aynı) **özel** IPv4 ağlarında
(10/8, 172.16/12, 192.168/16) çalışır: genel adresli ağ hedeflenmez ve taranmaz, başka ağ argümanla verilemez. Keşif önce
mDNS `_amzn-wplay._tcp.local` PTR (QU, tek nokta yanıt) ve SSDP/DIAL `urn:dial-multiscreen-org:service:dial:1` M-SEARCH
yapar, yanıt verenlerde yalnız TCP 5555'i yoklar; **hiç yanıt yoksa** (yedek) ajanın IP'sinin /24'ünde (ağ daha küçükse ağın
kendisi; ajan, ağ ve yayın adresi hariç, en çok 254) TCP 5555 yoklaması yapar (48 eşzamanlı, 600 ms). Kimlik aramasında
mDNS/SSDP adaylarında cihaz çıkmazsa yoklama da yapılır. Yanıtlar yalnız gönderenin IP'siyle ve yalnız ajanın ağındaysa kabul edilir; DIAL açıklama belgesi yalnız `LOCATION`
yanıt veren IP'yi gösteriyorsa okunur (64 KiB, 2 sn). ADB açık adreste **yalnız imzayla** el sıkışılır: açık anahtar
gönderilmez, televizyonda pencere açılmaz.

**Kimlik.** Cihaz adresle değil seri numarasıyla (`getprop ro.serialno`, yoksa `ro.boot.serialno`, o da yoksa `mac:<ilk MAC>`)
tanınır; MAC'ler (`/sys/class/net/*/address`) yardımcıdır. Kimlik isteyen her işlemde ajan: kayıtlı adres → ARP tablosunda
kayıtlı MAC'i taşıyan adres → keşif adayları sırasıyla dener, her adayda yalnız imzayla bağlanıp seri no'yu okur; tutmayana
hiçbir komut gönderilmez. Bulunamazsa `cihaz_bulunamadi` (denenen adresler ve sonuçları `sonuc.denenen`'de); ADB açık ama
anahtarımızı tanımayan bir cihaz görüldüyse `eslesme_yok` (ajan kendiliğinden eşleşme istemez; izin penceresini merkez
`baglan` ile açtırır, aşağıda "Yetkili ajanlar"). MAC'ler hiç örtüşmezse `cihaz.mac_degisti` (Wi-Fi MAC rastgeleleştirmesi;
kimlik yine seri no). Başarılı bağlantıda (kimlikli işlem ve `baglan`) adresin ARP tablosundaki MAC'i `cihaz.macler`'e eklenir
(cihazın kendi bildirdiği MAC başka arayüzün olabilir; merkez kayda ekler, en çok 6). Aynı cihazdaki işlemler
ajanda sırayla yapılır.

**Kapalı televizyon ve arama kipi.** Televizyon tam kapalıyken ağdan düşer. Ajan her işlemde ağı taramasın diye sıra şudur:

1. Kayıtlı adreste ADB açık ama anahtar tanınmıyorsa arama yapılmaz: hemen `eslesme_yok`.
2. Adres değişmiş görünüyorsa tam keşif yapılır. Değişti sayılan durumlar: kayıtlı adreste başka seri no ya da anlaşılamayan yanıt
   var; adres bağlantıyı reddediyor ve ARP'ta kayıtta olmayan bir MAC var; adres ajanın ağında değil; kayıtlı adres yok.
3. Değişmiş görünmüyorsa **/24 taraması yapılmaz**. Cihaz TLS istiyorsa `tls_gerekli`; bağlantı reddedildi ve ARP televizyonun
   MAC'ini gösteriyorsa `adb_kapali`. Yanıt yoksa 1,5 sn'lik mDNS/SSDP sorusu gönderilir (adresi değişmiş açık televizyon yanıt verir),
   sonra `cihaz_ulasilamiyor` ("kapalı ya da ağda değil") döner. Kapalı televizyonda yanıt en geç yaklaşık 5 sn'dir.

`arg.tara: true` (komut `--tara`) kayıtlı adreste yoksa tam keşfi zorlar. `uyandir` bulamazsa tam arama yapar, sonra Wake-on-LAN
gönderir (ilk hata `cihaz_bulunamadi` ya da `cihaz_ulasilamiyor`), bekleme döngüsünde yalnız kayıtlı adrese ve ARP'a bakar, sonda yeniden
tam arama yapar.

**Komutlar.** Genel `adb shell` geçidi YOKTUR. Gönderilen her kabuk komutu `ajan/tv/komutlar.go`'da sabittir ya da doğrulanmış
argümanla kurulur ve değişken parça tek tırnakla sarılır: tuşlar sabit tablodan (`input keyevent N…`), paket adı
`^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$` (≤ 150) ya da sabit takma ad, adres yalnız http/https (kullanıcı bilgisi,
boşluk, denetim karakteri, tırnak, ters bölü yok; yeniden kodlanır, `'` → `%27`; `am start -a android.intent.action.VIEW -d
'<adres>'`, uygulamaya yöneltilirse sonuna ` -p '<paket>'`), metin yalnız yazdırılabilir ASCII + `\n`
(Enter) + `\t` (Tab) (`input text`; boşluk `%s`, metindeki `%s` iki çağrıya bölünür). Doğrulanamayan istek cihaza hiç gitmez.
Salt okuma için sabit komutlar: ön plan (`dumpsys window | grep -m 1 -E 'mCurrentFocus=|mFocusedApp='`), oynatma
(`dumpsys media_session | grep -E 'package=|state=PlaybackState'; cat /proc/uptime`), ekran klavyesi
(`dumpsys input_method | grep -m 1 -o 'mInputShown=[a-z]*'`), kurulum için cihaz özellikleri (`getprop` ile
`ro.product.cpu.abilist`, `ro.product.cpu.abi`, `ro.build.version.sdk`, `persist.sys.locale`, `ro.product.locale`,
`persist.sys.language`; ardından `wm density`). Parçalı kurulum oturumu: `pm install-create -r`, `pm install-write <oturum>
'<parça>' '<uzak yol>'`, `pm install-commit <oturum>`, `pm install-abandon <oturum>`; oturum numarası install-create yanıtından
(`Success: created install session [N]`) Go'da ayıklanır ve yalnız rakam (1..2³¹−1) kabul edilir, parça adı
`^[A-Za-z0-9][A-Za-z0-9._-]*\.apk$` (ilk karakter `-` olamaz: pm'e seçenek gibi görünürdü), uzak yol
`/data/local/tmp/maestro-<16 hex>.apk`.

| `islem` | `arg` alanları | `sonuc` |
|---|---|---|
| `bul` | `sure_ms` (3000; ≤ 10000) | `aglar`, `bulunanlar` `[{adres,port,ag,kaynaklar(mdns\|ssdp\|adb),ad,model,uretici,mac,adb(yetkili\|eslesmemis\|kapali\|tls\|bilinmiyor),seri}]` |
| `baglan` | `adres` (IPv4[:port]), `onay_bekle_sn` (45; ≤ 120) | `cihaz`, `parmak_izi`. İmza reddedilirse açık anahtar gönderilir ve onay beklenir |
| `durum` | `hedef` | `durum` `{guc(uyanik\|uykuda\|uyukluyor\|bilinmiyor), on_plan, ses{seviye,en_cok,yuzde}, secici, oynatma}`. "Bununla aç" penceresinde (`android/com.android.internal.app.ResolverActivity`) `on_plan:"android"`, `secici:true`. `oynatma` `{paket, durum(durdu\|duraklatildi\|oynuyor\|ileri_sariyor\|geri_sariyor\|arabellege_aliyor\|hata\|baglaniyor\|atliyor\|bilinmiyor), durum_kodu (PlaybackState.state: 1 durdu, 2 duraklatıldı, 3 oynuyor, 6 arabelleğe alıyor…), konum_ms (-1: bilinmiyor)}`: durumu 3 olan ilk oturum, yoksa gösterilmeye değer ilk oturum (`protokol.TvOynatmaAnlamli`: oynuyor ve arabelleğe alıyor her zaman; durdu ve 0 hiçbir zaman; duraklatıldı ve diğerleri yalnız oturumun paketi `on_plan` ise); oynarken konum `updated`'dan `/proc/uptime`'a hızla taşınır. Okunamazsa, oturum yoksa ya da anlamlı oturum yoksa alan yoktur (durum yine döner) |
| `tus` | `hedef`, `tuslar` (≤ 20), `tekrar` (1–10) | `tuslar` (tablodaki adlar) |
| `ac`, `kapat`, `kaldir` | `hedef`, `paket` (paket adı ya da takma ad) | `paket` (seçilen paket); `kaldir`: `cikti` (`pm` yanıtı). Takma adın aday paketleri sırayla denenir, kurulu ilki seçilir (`prime`: `com.amazon.firebat`, `com.amazon.avod`; hiçbiri kurulu değilse `paket_yok`); `baglanti`'nın `uygulama`'sında da aynı. Sistem paketleri (`android`, `android.*`, `com.android.*`, `com.amazon.*`, `amazon.*`, `com.google.android.*`, `com.mediatek.*`, `com.xiaomi.*`) kaldırılmaz |
| `uygulamalar` | `hedef`, `hepsi` | `uygulamalar` (sıralı paket adları) |
| `baglanti` | `hedef`, `baglanti`, `uygulama` (isteğe bağlı: paket adı ya da takma ad; `yok`: seçilmez) | `paket` (niyetin yöneltildiği paket; yoksa paketsiz açıldı), `on_plan` (komuttan sonra ön plan), gerekirse `not`. `uygulama` verilmezse paket adresin makine adına göre sabit tablodan (`ajan/tv` `BaglantiUygulamalari`: `watch.amazon.com`, `app.primevideo.com` → `com.amazon.firebat`, `disneyplus.com`, `www.disneyplus.com` → `com.disney.disneyplus`; `netflix.com`, `www.netflix.com` → `com.netflix.ninja`, `youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtu.be` → `com.amazon.firetv.youtube`) ve yalnız kuruluysa seçilir; o paket adresi açamazsa (`Error…`/`unable to resolve`) niyet paketsiz yeniden gider (`not`). Verilen `uygulama` kurulu değilse `paket_yok` (niyet gitmez), adresi açamazsa `tv_komut_hatasi`. Sonra ön plan en çok 4 sn izlenir: "Bununla aç" görülürse `secici_acik` (niyet gitmiştir, televizyon seçim bekler; `on_plan:"android"`) |
| `yaz` | `hedef`, `metin` (≤ 500; **gizli**) | `karakter` (televizyona gönderilen; ekranda göründüğü doğrulanmaz: odak metin alanında değilse metin kaybolur), `klavye_acik` (yazmadan önce `mInputShown`; yalnız bilgi, okunamazsa yok: Fire TV aramasının harf ızgarasında `false` iken yazma çalışır). Metin sonuçta, görev kaydında ve günlükte yoktur |
| `ses` | `hedef`, `ses` (`ac`\|`kis` + `deger` adım 1–15, `sessiz`, `ayarla` + `deger` yüzde 0–100, `durum`) | `ses` |
| `uyut`, `uyandir` | `hedef` | `uyandir`: ulaşılamazsa MAC'lere Wake-on-LAN, en çok 25 sn beklenir (`wol:true`) |
| `ekran` | `hedef`, `bicim` (`jpeg` varsayılan \| `png`), `kalite`, `en_buyuk` (1920), `url`, `satir_ici_siniri` | `ekran` (`EkranSonuc`; `alan:"tv"`, `bolge` televizyonun ekranı). Ekran görüntüsünün özel sonuç yolu: küçükse satır içi, değilse `url`'ye. `screencap -p` 0 bayt dönerse (korumalı içerik) `korumali_ekran`, `on_plan`: ön plandaki paket |
| `kur` | `hedef`, `apk_url`, `apk_sha256`, `apk_boyut` (≤ 512 MiB), `apk_ad` (`.apk`, `.apkm`, `.xapk`, `.apks`); bunları merkez doldurur; `imza` (isteğe bağlı: beklenen imza sertifikasının SHA-256'sı, 64 küçük hex), `diller` (isteğe bağlı, parçalı paket: dil kodları ya da `["hepsi"]`; boşsa cihazın dili ve `en`) | `cikti` (pm'in ham satırı: `Success` / `Failure [...]`), `paket` (ana APK'nin ikili `AndroidManifest.xml`'inden okunan ve televizyonda doğrulanan ad), `guncellendi` (paket kurulumdan önce de vardı), `imza` (imza sertifikasının SHA-256'sı; parçalı pakette bütün parçaların ortak değeri) ya da `imza_okunamadi` (neden), parçalı pakette `parcalar` (seçilenler, ilki ana APK; kurulum başarısız olsa da) ve `atlanan` (tanınmayan, alınmayan parçalar), gerekirse `not` |

Her kimlikli sonuçta `cihaz` (`seri, adres, port, ag, macler, model, uretici, urun, android, fire_os, ad, adres_degisti,
mac_degisti`) ve gerekirse `denenen`, `not` bulunur. `kur`: dosya ajanın veri klasöründe `tv-gecici/`'ye indirilir (özet ve boyut
denetimli, zip imzası `PK\x03\x04`). Türü **uzantıya değil içeriğe** bakılarak belirlenir: zip'in merkez dizini akarak taranır
(adlar belleğe alınmaz); kökte `AndroidManifest.xml` varsa **tek APK**: `sync:` ile `/data/local/tmp/maestro-<16 hex>.apk`'ya
gönderilir, `pm install -r` çalışır (merkez dizini okunamayan zip de bu yoldan gider, pm karar verir). Yoksa ve kökte `.apk`
girdileri varsa **parçalı paket**; ikisi de yoksa `apk_gecersiz` (bundletool `.apks`'ın `splits/` klasörü desteklenmez).

Parçalı paket (`.apkm` APKMirror/SAI: `base.apk` + `split_config.<x>.apk`; `.xapk`: `<paket>.apk` + `config.<x>.apk` +
`manifest.json`): yalnız **kökteki** `*.apk` girdileri okunur (alt klasör, `..`, mutlak yol, ters bölülü ad okunmaz; `Android/obb/`
kurulmaz, `not`ta yazar). Ret (`apk_gecersiz`): en çok 4096 zip girdisi ve kökte 256 `.apk`; parça adı
`^[A-Za-z0-9][A-Za-z0-9._-]*\.apk$` değilse, aynı ad (büyük/küçük harf duyarsız) iki kezse, girdi düz dosya değilse (simge
bağlantı, klasör), sıkıştırma Store/Deflate değilse, açılmış boyu 0 ya da 512 MiB'tan büyükse, 1 MiB'tan büyük girdide
açılmış/sıkıştırılmış oranı 100'ü aşıyorsa (zip bombası); seçilen parçaların açılmış toplamı en çok 1 GiB. Ana APK: `base.apk`;
yoksa `manifest.json`'da `id:"base"` olan kökteki dosya; o da yoksa config olmayan tek APK (birden çoksa `apk_gecersiz`). Parça
sınıfları (`(split_)?config.<x>.apk`): işlemci (`armeabi_v7a`, `arm64_v8a`, `x86`, `x86_64`, `armeabi`, `mips`, `mips64`,
`riscv64`), yoğunluk (`ldpi` 120, `mdpi` 160, `tvdpi` 213, `hdpi` 240, `xhdpi` 320, `xxhdpi` 480, `xxxhdpi` 640), dil (2-3 harf);
geri kalan (özellik modülleri `split_<ad>.apk`, tanınmayan config parçaları) **alınmaz**, `atlanan`'da listelenir. Seçim: ana APK;
cihazın ABI listesindeki sırayla ilk uyan işlemci parçası (pakette işlemci parçası var ama hiçbiri uymuyorsa `islemci_uyumsuz`:
"paket bu cihazın işlemcisi için parça içermiyor (cihaz armeabi-v7a, armeabi; pakette arm64_v8a)"); ekran yoğunluğuna eşit
yoğunluk parçası, yoksa bir üstteki, üstte yoksa en büyüğü (yoğunluk okunamazsa 320 varsayılır, `not`); dil parçaları. Seçilen
parçalar geçici dosyalara (bildirilen boyutla sınırlı; archive/zip boyut ve CRC-32'yi de denetler) açılır, imzaları okunur ve
ancak hepsi tutunca cihaza gönderilir; tek oturumda kurulur (create → write × N → commit; hata olursa `pm install-abandon`).

İmza: her APK'nın (parçalı pakette her seçilen parçanın) APK Signing Block'u (EOCD → merkez dizin ofseti → hemen önündeki
`APK Sig Block 42`) okunur; v2 (`0x7109871a`), v3 (`0xf05368c0`) ve v3.1 (`0x1b93ad61`) bloklarındaki **bütün** imzacıların ilk
sertifikası toplanır, `imza` o DER baytlarının SHA-256'sıdır (apksigner'ın "certificate SHA-256 digest"i). İmza kriptografik
olarak **doğrulanmaz** (kurulumda Android doğrular); birden çok farklı sertifika (anahtar döndürme, çok imzacı) ya da blok yoksa
(yalnız v1) `imza_okunamadi`. Parçalı pakette bütün parçalar aynı sertifikayı taşımalı (bir kısmı okunamıyor ya da farklıysa
`imza_uyusmuyor`). `imza` verildiyse tutmayan ya da okunamayan paket kurulmaz (`imza_uyusmuyor`); televizyona hiçbir şey gitmez.
`pm` hataları (`INSTALL_FAILED_OLDER_SDK` → "paket daha yeni bir Android istiyor (cihaz SDK 30)", `NO_MATCHING_ABIS`,
`UPDATE_INCOMPATIBLE` → "kurulu sürüm başka imzayla imzalı; önce kaldırılmalı (sahibine sor)", `VERSION_DOWNGRADE`,
`INSUFFICIENT_STORAGE`, `MISSING_SPLIT`, `INSTALL_PARSE_FAILED_*` …) hata iletisinde Türkçe açıklanır; ham satır `cikti`'da kalır.
Geçici dosyalar (indirilen dosya, açılan parçalar, cihazdaki kopyalar) iki uçta da silinir.

**Merkez.** Cihaz kaydı veri klasöründe `cihazlar.json` (`protokol.TvCihazi`: `id` `tv_<12 hex>`, `ad`, `tur`
(`firetv`\|`androidtv`), `seri`, `macler`, `model`, `uretici`, `surum`, `son_adres`, `port`, `son_ag`, `son_ajan`, `son_ajan_ad`,
`son_gorulme`, `eklenme`, `yetkili_ajanlar`; en çok 64 cihaz). Ajan seçimi: cihazın `son_ag`'ını paylaşan
çevrimiçi `tv` ajanları uyandırmadaki kuralla (`ortakAgSecenekleri`: kablolu kart önce, sonra ad) sıralanır. **Başka
ağlardaki** `tv` ajanları yalnız `arg.tara` (`--tara`) verilmişse ya da aynı ağdaki bir ajan tam keşifte cihazı
bulamamışsa (`cihaz_bulunamadi`: televizyon taşınmış olabilir) ve hiçbir ajan televizyona ulaşmamışsa denenir (kendi ağlarında
arar); aynı ağda çevrimiçi ajan yoksa ve `tara` yoksa hemen `ortak_ag_yok` ("başka ağlardaki ajanlar (…) denenmedi; televizyon
başka bir ağa taşındıysa --tara"). Kaydın `son_ag`'ı yoksa her ajan denenir. Hiç ajan yoksa `ortak_ag_yok`. Ajanın
bildirdiği adres, ağ ve MAC'lerle kayıt güncellenir. **`uzerinden` ile açıkça seçilen ajan** televizyonun `son_ag`'ında
değilse `tara` verilmedikçe ajana gidilmez: akışta nedeni ve televizyonun ağındaki ajanlar yazar, hemen `ag_disi` döner (komut çıkışı
84). Kimlikli işlemdeki açık seçim varsayılanı değiştirmez: seçilen ajan `yetkili_ajanlar`'da öne geçmez (listedeyse yeri değişmez,
yoksa sona eklenir) ve `son_ajan`'ı (boş değilse) yazmaz. Varsayılan ajanı elle seçmenin yolu `ekle` `cihaz` + `uzerinden`'dir
(`tv ekle <cihaz> --uzerinden A`): ajanı yetkilendirir (zaten yetkiliyse pencere açılmaz) ve öne alır.

**Yetkili ajanlar.** ADB eşleşme anahtarı ajan başınadır; televizyon yalnız onayladığı anahtarları tanır. Kayıtta `yetkili_ajanlar`
`[{ajan, ad, son_basari}]` (en son başarılı önce, en çok 16) tutulur: bir ajan cihaza imzayla bağlanıp seri no'su tuttuğunda
(işlemin kendisi başarısız olsa da) listenin başına geçer (`uzerinden` ile açıkça seçilen ajan geçmez: yukarıda);
`eslesme_yok` ya da `onay_reddedildi` alırsa listeden çıkar
(televizyonda yetkiler kaldırılmış). Sıralama: her iki grupta (aynı ağ, başka ağ) yetkisi bilinenler önce (listedeki sırayla), yetkisi bilinmeyenler
arkada eski sırayla. İlk aday yetkili değilse akışa "yetkisi bilinen ajan çevrimiçi değil (yetkili: …); … deneniyor
(televizyon anahtarı tanımazsa ekranında izin penceresi açılır)" yazılır. Bir ajan başarısız olunca karar hata koduna göredir:

| Ajanın hatası | Merkez |
|---|---|
| `eslesme_yok`, `onay_reddedildi`, `cevrimdisi` (görev gönderilemedi), `baglanti_koptu`, `mesgul`, `guncelleniyor`, `desteklenmiyor`, `ic_hata`, `yetenek_yok` | ajana özgü: sıradaki ajan ("[tv] Ana PC: televizyon bu ajanın anahtarını tanımıyor; SENSEI deneniyor"). `eslesme_yok`tan sonra (televizyon yerinde) yalnız yetkisi bilinen ajanlar denenir |
| `cihaz_bulunamadi` (ajan tam keşif yaptı) | aynı ağı paylaşan öbür ajanlar atlanır (aynı tarama); hiçbir ajan televizyona ulaşmadıysa başka ağlardakiler denenir |
| `cihaz_ulasilamiyor`, `adb_kapali`, `tls_gerekli`, işlem hataları, `zaman_asimi`, `uyanmadi` | durur (televizyonun kendisi: kapalı televizyonda tek ajan, ~5 sn) |

**Otomatik yetkilendirme.** Maestro'ya
kayıtlı (eşleşmiş, iptal edilmemiş) her `tv` ajanı kayıtlı bir televizyona onay kartı ya da ayrı komut olmadan ulaşabilir.
Ajan kimlikli işlemde açık anahtar **göndermez**; yetkisi bilinen ajanlardan hiçbiri televizyona ulaşamadıysa (çevrimdışı,
anahtarı unutulmuş) ve televizyona ulaşan ama anahtarı tanınmayan (`eslesme_yok`) bir ajan varsa merkez o ajanla cihazın
son adresinde `baglan` (`onay_bekle_sn` 45) ister: **televizyon ekranında ADB izin penceresi açılır** (televizyonun kendisi
sorar; kaldırılamaz). Yetkisi bilinen ajan çevrimiçiyken (ya da meşgul / güncelleniyorken: `mesgul` döner) pencere açılmaz;
bir ajan anahtarıyla bağlanıp işlem televizyonda başarısız olduysa da açılmaz. Pencere istek içinde en çok 20 sn (merkez ayarı
`TvOtoOnayBekle`; `zaman_asimi_sn` verilmişse en çok yarısı, en az 5 sn) beklenir: kabul edilirse ajan `yetkili_ajanlar`'a girer
ve işlem o ajanla yinelenir ("[tv] Ana PC artık Salon TV televizyonunda yetkili; işlem yineleniyor"). Yanıtlanmazsa istek
**`onay_bekleniyor`** ile döner (komut çıkışı 98), akışın son satırı: "Salon TV: televizyonda çıkan pencerede 'her zaman izin
ver' deyin: 'USB hata ayıklamaya izin verilsin mi?' → 'Bu bilgisayardan her zaman izin ver' + TAMAM (Ana PC için; pencere
yaklaşık 45 sn açık kalır). Kabul edilince Ana PC yetkili ajanlara eklenir; sonra yeniden deneyin." Eşleşme arka planda 45
sn sürer; o sürede kabul edilirse ajan yine yetkili olur (merkez günlüğü: "tv ajanı yetkilendirildi (televizyonda
onaylandı)"). Aynı televizyonda bekleyen pencere varken yeni istek ikinci pencere açmaz (`onay_bekleniyor`, "izin penceresi
zaten açık (Ana PC için)"). Pencerede İptal: `onay_reddedildi`; sonraki istek pencereyi yeniden açar. Bağlanan cihazın seri
no'su kayıttakiyle tutmazsa kayıt değişmez. Denenen ajanların hataları `sonuc.hatalar`'da (`[{ajan, ajan_ad, hata}]`; başarıda
yalnız önce başarısız olan varsa). **Elle yetkilendirme** (çoğunlukla gerekmez; panelde `tv ekle` her zaman onay kartlıdır):
`/yerel/tv` `ekle` `adres` yerine `cihaz` ile verilirse kayıtlı cihazın son adresi kullanılır ve `uzerinden` ajanı (yoksa
adresin ağındaki ilk ajan) `baglan` ile eşleşir (televizyonda izin penceresi; ajan zaten yetkiliyse pencere açılmadan
başarır); bağlanan cihazın seri no'su kayıttakiyle tutmazsa `cihaz_bulunamadi`, kayıt değişmez. `GET /yerel/tv/cihazlar`
`yetkili_ajanlar`'ı güncel adlarla ve `cevrimici` ile verir (kimliği iptal edilmiş ajan yazılmaz). Her tv görevi kullanım kaydına düşer (`tur:"tv"`, özet: `Salon TV: tuş:
yukari+tamam`, `yaz: N karakter (metin gizli)`, bağlantıda sorgu ve parça yazılmaz, verilen `uygulama` `(uygulama: X)` olarak eklenir). Ekran görüntüsünün pikselleri "Ekran ve girdi"
kuralıyla saklanmaz (`sonuc.ekran.veri_kaldirildi`); APK S3'e yüklenir ve sonuç yazılmadan önce silinir.

| Yol | Ne |
|---|---|
| `POST /yerel/tv` `{"islem","cihaz","uzerinden","arg":<TvArg>,"adres","ad","yol","ustune_yaz","yerel_yol","kaynak","zaman_asimi_sn"}` | Akışlı; `sonuc`: `TvSonuc` + `kayit`, `uzerinden`, `uzerinden_ad`. `islem`: `bul` (uzerinden yoksa bütün çevrimiçi tv ajanlarında; diğerleri `diger`, hatalar `hatalar`), `ekle` (`adres`, `ad`, `arg.onay_bekle_sn`; adresin ağındaki ajan, eşleşir ve kaydeder; aynı seri no güncellenir; `adres` yerine `cihaz` verilirse kayıtlı cihaza `uzerinden` ajanını yetkilendirme), kimlikli işlemler (`cihaz`: kimlik, seri no ya da ad; boşsa tek kayıtlı cihaz; `arg.tara`: kayıtlı adreste yoksa tam keşif). `ekran`: `yol` (mutlak; `EkranIstegi` kuralı). `kur`: `yerel_yol` (merkezin diskinde mutlak, `.apk`, `.apkm`, `.xapk` ya da `.apks`), `arg.imza` (SHA-256; iki nokta ve büyük harf düzeltilir), `arg.diller`; S3 gerekir; parçalı uzantı, `imza` ya da `diller` varsa yalnız `tv_parcali` bildiren ajan (yoksa akışta `yetenek_yok`). Paket merkezde açılmaz: bütünüyle S3'e gider, seçimi ajan yapar. Varsayılan süre: `bul` 45, `ekle` onay+30, `kur` 900, `ekran` 120, `uyandir` 120, diğerleri 90 sn. Akış öncesi hatalar: `400 gecersiz_istek`, `404 tv_yok`, `409 belirsiz` (`adaylar`), `409 yetenek_yok`, `409 ortak_ag_yok` (`ekle`), `404 dosya_yok` / `400 apk_gecersiz` / `503 s3_yok` (`kur`) |
| `GET /yerel/tv/cihazlar` | Kayıtlı cihazlar (ada göre) + `ulasilabilir` (son ağında çevrimiçi tv ajanı var) |
| `DELETE /yerel/tv/cihaz/{id}` | Kaydı siler (televizyondaki ADB yetkisi kalır) |

**Panel.** `GET /api/ag/tv` (kayıtlı cihazlar; seri no ve MAC tarayıcıya gitmez) ve `POST /api/ag/tv {"cihaz","tus"}` (yalnız
sabit tablo: yön tuşları, `tamam`, `geri`, `ana_ekran`, `oynat_duraklat`, `ses_kis`, `ses_ac`, `uyut`, `uyandir`; kapı ajan yazma
uçlarıyla aynı; cihaz başına 0,35 sn (uyut/uyandır 3 sn), toplam dakikada 90; masa sınıfına kapalı). APK kurma, uygulama açma,
bağlantı ve yazma konsolda yoktur.

**Panel: televizyon ekle** (Ajanlar → Televizyonlar → "Televizyon ekle": tara → listele → adla ekle; komut satırındaki `tv bul`
ve `tv ekle` ile aynı merkez işlemleri). Kapı ajan yazma uçlarıyla aynı (düğmeye basan sahibidir, ayrıca kart yok; Maestro'nun
kendi `maestro-ajan tv ekle` çağrısı her zaman sorulur), masa sınıfına kapalı (404). Aynı anda tek tarama ya da ekleme
(`409 suruyor`); sıklık: `bul` 10 sn, `ekle` 5 sn, `sil` 2 sn arayla, toplam dakikada 10 (`429 hiz_siniri`, `Retry-After`). Hata
yanıtı: `{"tamam":false,"kod","neden"}` (`neden` Türkçe; merkezin ve ajanın kodları olduğu gibi `kod`'da).

| Uç | Gövde | Yanıt |
|---|---|---|
| `POST /api/ag/tv/bul` | `{"uzerinden"?: "aj_<12 hex>"}` (yoksa bütün çevrimiçi tv ajanları) | `{"tamam":true,"gruplar":[{"ajan","ajan_ad","aglar","bulunanlar":[{"adres","port","ag","ad","model","adb","kaynaklar","kayitli"}]}],"hatalar":[{"ajan_ad","kod","neden"}],"not"}`; seri no, MAC ve özel ağ dışı adres gitmez. Merkeze `{"islem":"bul","arg":{},"zaman_asimi_sn":45}`; yanıt en çok 60 sn beklenir |
| `POST /api/ag/tv/ekle` | `{"adres": "özel IPv4[:port]" (10/8, 172.16/12, 192.168/16), "ad": 1-64 karakter (harf, rakam, boşluk, `. , ' ’ ( ) & + # / _ - : !`), "uzerinden"?: "aj_<12 hex>"}` | `{"tamam":true,"cihaz":<GET /api/ag/tv satırı>,"uzerinden_ad","yenilendi": true\|false\|null (aynı seri no zaten kayıtlıydı; merkez kaydı günceller),"ad_degisti"}`. Merkeze `{"islem":"ekle","adres","ad","arg":{"onay_bekle_sn":45},"zaman_asimi_sn":75}`; yanıt en çok 90 sn beklenir (Cloudflare'in 100 sn sınırının altında), aşılırsa `504 zaman_asimi`. `onay_bekleniyor`/`onay_reddedildi`'de `parmak_izi` (televizyondaki pencerede görünen) da döner |
| `POST /api/ag/tv/sil` | `{"cihaz": "tv_<12 hex>"}` | `{"tamam":true,"id","ad"}` (merkezin `DELETE /yerel/tv/cihaz/{id}`'si; televizyondaki ADB yetkisi kalır) |

| `hata` | Anlam |
|---|---|
| `tv_yok` | (merkez, `404`) kayıtlı cihaz yok ya da ad çözülemedi |
| `onay_bekleniyor` | açık anahtar gönderildi; televizyondaki izin sorusu bekleme süresinde yanıtlanmadı. Kimlikli işlemde merkezin otomatik yetkilendirmesi de bunu döner (pencere arka planda 45 sn açık; kabul edilince ajan yetkili olur, istek yinelenir) |
| `onay_reddedildi` | açık anahtardan sonra cihaz bağlantıyı kapattı ya da yeni jeton yolladı |
| `eslesme_yok` | cihaz ajanın anahtarını tanımıyor (eşleşme yok ya da televizyonda yetkiler iptal edilmiş) |
| `cihaz_bulunamadi` | ajanın ağında seri no'su tutan cihaz bulunamadı (tam keşif yapıldı) |
| `cihaz_ulasilamiyor` | kayıtlı adres yanıt vermiyor ve adres değişmiş görünmüyor: televizyon kapalı ya da ağda değil; ağ taranmadı (`arg.tara` ile taranır). Komut çıkışı 110 |
| `adb_kapali` | adreste ADB yanıt vermiyor (bağlantı kurulamadı; kimlikli işlemde: bağlantı reddedildi ve ARP o adreste televizyonun MAC'ini gösteriyor) |
| `tls_gerekli` | cihaz STLS istiyor (kablosuz hata ayıklama eşleşmesi); desteklenmiyor |
| `ag_disi` | adres ajanın kendi özel yerel ağında değil; merkez: `uzerinden` ile seçilen ajan televizyonun son ağında değil ve `tara` yok (ağ taranmadı) |
| `ascii_disi` | metinde yazdırılamayan ya da ASCII dışı karakter (Türkçe harf) var |
| `paket_yok` | uygulama kurulu değil (`pm path` boş) |
| `tv_komut_hatasi` | televizyondaki komut sıfırdan farklı kodla bitti ya da tamamlanamadı |
| `kurulum_basarisiz` | `pm install`/`install-write`/`install-commit`/`pm uninstall` `Success` dönmedi (`sonuc.cikti` ham satır; iletide Türkçe açıklama) |
| `korunan_paket` | sistem paketi kaldırılmaz |
| `apk_gecersiz` | APK değil (zip imzası yok), çok büyük, boyutu tutmuyor, adı `.apk`/`.apkm`/`.xapk`/`.apks` değil, ne APK ne parçalı paket ya da parçalı paket güvenlik denetiminden geçmedi |
| `imza_uyusmuyor` | `kur`: imza sertifikası `imza` ile tutmuyor ya da `imza` verildi ama okunamadı, ya da parçaların sertifikaları aynı değil; kurulmadı, televizyona bir şey gitmedi |
| `islemci_uyumsuz` | `kur`: parçalı pakette işlemci parçaları var ama hiçbiri cihazın ABI listesine uymuyor; kurulmadı |
| `secici_acik` | `baglanti`: niyet gitti ama ön planda "Bununla aç" (`ResolverActivity`) penceresi var: televizyon adresin hangi uygulamayla açılacağını soruyor (kumandayla seçilir ya da `uygulama` verilir); `sonuc.on_plan` |
| `korumali_ekran` | `ekran`: `screencap -p` 0 bayt döndü; ön plandaki uygulama ekran görüntüsüne izin vermiyor (korumalı içerik); `sonuc.on_plan` |

## Cihazlar arası fırlatma

Sahibi el kontrolü açıkken halka menünün "Cihazlar" alt halkasından (ya da "tut ve fırlat" hareketinden; [masa tasarımı](../ajan/MASA-TASARIM.md#el-kontrolü)) bir
içeriği başka bir cihaza gönderir. **İşi merkez yapar, kendi yetkisiyle**: kaynak ajan yalnız
isteği yollar; hedefe giden her iş merkezin görevidir, dosyayı merkezin S3 aktarımı taşır. Ajanlar birbirine bağlanmaz. Tanımlar
`protokol/firlat.go`, merkez `sunucu/merkez/firlat.go`.

| Yön | Çerçeve | Alanlar |
|---|---|---|
| ajan → merkez | `firlat_hedefler_iste` | `istek` |
| merkez → ajan | `firlat_hedefler` | `istek`, `hedefler` `[{id, ad, tur (ajan\|tv), kabul [baglanti, metin, dosya]}]`, hata varsa `hata`, `neden` |
| ajan → merkez | `firlat_iste` | `istek`, `hedef` (`aj_<12 hex>` \| `tv_<12 hex>`), `icerik` `{tur, baglanti \| metin \| yol}`, `hareket` (`halka` \| `savurma`; yalnız kayıt) |
| merkez → ajan | `firlat_sonuc` | `istek`, `hata`, `neden`, `hedef_ad`, `ozet` (kısa Türkçe; metnin kendisi yok), `bildirildi` (alıcıda balon gösterildi) |

- **İzin:** kaynak ajanın `el` izni kapalıysa liste de gönderim de `firlat_izin_yok`. Sınır: kaynak ajan başına dakikada 60
  hedef listesi, 20 geçerli gönderim (`cok_fazla_istek`), aynı anda bir gönderim (`mesgul`).
- **Hedefler:** kaynak hariç çevrimiçi **Windows** ajanları ve ulaşılabilir (son ağında çevrimiçi tv ajanı olan) kayıtlı
  televizyonlar; önce ajanlar, ada göre, en çok 16. Kabul: Windows ajanı yalnız `bildirim` yeteneği varsa (oturum parçası bağlı,
  güncel sürüm) hedef olur: `kisayol` → `baglanti`; `dosya` + merkezde S3 → `metin`, `dosya`. Bildirim gösteremeyen Windows
  ajanına (oturum yok) **hiçbir şey gönderilmez** (başka kullanıcının bilgisayarına giden gönderim görünür olmalı).
  **Linux ajanı** hiçbir
  şey almaz: listede **görünmez**, gönderim `icerik_desteklenmiyor` ("Windows değil: fırlatma yalnız Windows cihazlar
  arasında"). **Televizyon:** yalnız `baglanti`. Merkezde S3 yoksa `metin`/`dosya` kabul listesinde yoktur (gönderim `s3_yok`).
- **İçerik denetimi** (`FirlatIcerikDenetle`, merkez ve ajan ayrı ayrı): `baglanti` yalnız http/https (`AdresDenetle`: makine
  adı var, kullanıcı/parola yok, boşluk/tırnak/denetim karakteri yok); `metin` 1 bayt–64 KiB geçerli UTF-8; `dosya` kaynak ajanın
  işletim sisteminde **mutlak** yol (desen yok: `*?` reddedilir), en çok 2 GiB. Hata: `icerik_gecersiz`; hedef bu türü almıyorsa
  `icerik_desteklenmiyor`; hedef yok, çevrimdışı ya da kaynağın kendisiyse `hedef_yok`.
- **Yürütme (alıcıda hiçbir şey çalıştırılmaz):** ajan + `baglanti` → `kisayol adres_ac` (varsayılan tarayıcı); `dosya` → kaynak
  yükler (`dosya/al` kuralı), hedef **İndirilenler**'e indirir (`ac:false`, aynı ad varsa `ad (2)`), nesne hemen silinir. `metin`
  (alıcının panosunun üzerine yazılmasın diye dosya olarak gider): merkez metni UTF-8 (BOM'lu) bir `.txt`
  nesnesi olarak S3'e koyar, hedef **İndirilenler**'e `Maestro metni - <kaynak ajan adı> - <yyyy-aa-gg ss.dd.nn>.txt` adıyla
  indirir (merkezin yerel saati; açılmaz), nesne hemen silinir. Ardından Windows alıcısına `bildirim` görevi: başlık
  "Maestro · <kaynak> gönderdi", metin "Bağlantı açıldı: <şema://makine/yol> (sorgu gizli)" / "Metin dosya olarak geldi (N
  karakter): <ad> (İndirilenler; açılmadı)" / "Dosya geldi: <ad> (İndirilenler; açılmadı)". Televizyon + `baglanti` →
  `/yerel/tv` `baglanti` (ajan seçimi, yetkili ajan, otomatik yetkilendirme ve kapalı televizyon kuralları aynen; süreç içi
  çağrı; televizyonda izin penceresi açıldıysa `onay_bekleniyor` ve neden "…televizyonda çıkan pencerede 'her zaman izin ver'
  deyin…"). Görevlerin `kaynak`'ı `firlat:<kaynak ajan adı>` (kullanım kaydına düşer).
- **Gizlilik:** metin merkez günlüğüne, kullanım kaydına, sonuca ve görev argümanına yazılmaz; S3'te yalnız aktarım süresince
  durur (silinemezse temizlik döngüsü siler). Metin nesnesi `aktarimlar.json`'a yazılmaz ve SHA-256'sı ne alınır ne `dosya_indir`
  argümanına konur (kısa bir parolanın özeti kırılabilirdi); dosya adında metinden hiçbir şey yoktur. Merkez günlüğüne tek
  satır: `fırlatma (halka): Ana PC → Ofis PC: bağlantı https://example.com/yol (sorgu gizli): gönderildi`. `adres_ac`'ın
  kullanım özeti de sorguyu yazmaz (`tv baglanti` kuralı).
- **Ajan içi yol (Windows servisi):** el kontrolü (oturum parçası) → oturum borusu `firlat_iste {istek, arg}` (`arg`
  `{"hedefler":true}` ya da `FirlatIste`) → servis kendi WebSocket'inden merkeze → `firlat_yanit {istek, sonuc | hata, neden}`
  (`ajan/oturumipc`). Servis parça başına en çok 4 eşzamanlı istek taşır.
- **Uyumluluk:** çerçeveleri tanımayan merkez yanıt vermez (ajan 10 sn / 15 dk sonra "merkez yanıt vermedi"). `/yerel/gorev`
  `bildirim`'i `400` ile reddeder.

## Depolama

Merkez veri klasörü (varsayılan `~/.local/share/maestro-merkez`): `ajanlar.json` (atomik yazım: geçici dosya + yeniden adlandırma; her ajanın son `bilgi`si dahil), `yerel-anahtar`, `gorevler/` (son 200 görevin çıktısı), `aktarimlar.json` (S3 nesnelerinin adı, boyutu ve SHA-256'sı; 24 saatte budanır). Belirteçler yalnız özet olarak saklanır; S3 kimliği diske yazılmaz. Masa biletleri hiç diske yazılmaz (yalnız bellekte özet). `kullanim.jsonl`: ekran, girdi ve tv görevlerinin kullanım kaydı (metin ve piksel yok; 4 MiB'de `kullanim.jsonl.1`'e taşınır). `cihazlar.json` (televizyon kaydı; 0600, atomik yazım).

Ajan veri klasörü: Windows servisinde `%ProgramData%\Maestro\ajan` (klasör izni yalnız SYSTEM ve Administrators, devralma kesik): `ajan.json`, `durdurma-kodu.json` (yalnız PBKDF2 özeti, tuz, bitiş ve yanlış deneme sayısı; kod kalmayınca silinir), `gunluk\servis.log` (5 MiB'de bir öncekine taşınır). Linux servisinde `/var/lib/maestro-ajan` (0700, systemd `StateDirectory`).

Aynı klasörde (yalnız Windows) `masa.json`: `{"masa":true|false,"dokunus_kaniti":"kapali|izle|zorunlu"}`. `masa` alanını yalnız yükseltilmiş `kur --masa=...` açıkça verilen bayrakla yazar, servis açılışta ve sonra 15 sn'de bir okur (yeniden başlatma gerekmez). Dosya yoksa ya da alan eksikse açık sayılır; dosya bozuksa masa **kapalı** sayılır ve günlüğe yazılır (mikrofon gizliliği). Kullanıcı başına (oturum parçası) `%LOCALAPPDATA%\Maestro\masa\`: `ayar.json` (tepsiden yerel duraklatma, konsolun son bilinen ayarı ve merkez desteği; ajan kimliğine bağlı) ve `webview2\` (masa penceresinin WebView2 profili).

Aynı klasörde (yalnız Windows) `koruma.json`: `{"guvenlik_duvari_kurali":true|false,"defender_dislama":true|false,"defender_zorla":true|false}` (`defender_zorla` varsayılan false: EDR'li makinede dışlamayı ajan eklemez); yalnız yükseltilmiş `kur` açıkça verilen bayrakla yazar, servis her açılışta okur. Dosya yoksa ya da alan eksikse açık sayılır; dosya bozuksa servis hiçbir koruma işlemi yapmaz ve `hata` bildirir.

Aynı klasörde (Windows ve Linux) `tv-adb-anahtar.pem` (ADB eşleşme anahtarı; korunmuş yazım) ve yalnız APK ya da parçalı paket kurulurken `tv-gecici/` (indirilen dosya ve parçalı paketten açılan parçalar; iş bitince boşalır).

Aynı klasörde `guncelleme.json` (`kabul_sira`, `taban_sira`, `bekleyen`, `son_deneme`, `son_olay`; konsol kipi yazmaz). Kurulu ikilinin yanında güncelleme sırasında `<ikili>.yeni` (indirilen), `<ikili>.eski` (önceki sürüm; elle dönüş için kalır), geri almada `<ikili>.bozuk` (sonraki açılışta silinir).

Servis ile kullanıcı oturumundaki parça arasındaki yerel boru protokolü bu belgenin parçası değildir; `ajan/oturumipc` paketinin belgesindedir.

## Android ucu: televizyon uygulaması

Fire TV ve Android TV'ye kurulan uygulama (`tv/`, paket `com.ubden.maestro.tv`; `protokol.TvPaketAdi`) merkeze bu belgedeki
protokolle **ajan olarak** bağlanır. ADB yolundan bağımsızdır: o yol televizyonu başka bir ajan üzerinden yönetir, bu uç
televizyonun kendisidir. Kurulum ve kullanım: [`tv/BENIOKU.md`](../tv/BENIOKU.md).

- **Kayıt:** olağan `POST /kayit {kod, ad, bilgi}`. Kod üç yoldan gelir: adb (`am start -n com.ubden.maestro.tv/.AnaEtkinlik
  --es kod XXXX-XXXX [--es merkez URL] [--es ad "Salon TV"]`), bağlantı işlemi (`maestro-ajan tv baglanti <tv>
  "https://maestro.example.com/pwa/ajan/tv/eslestir?kod=XXXXXXXX" --uygulama com.ubden.maestro.tv`; merkez adresi bağlantıdaki
  `/tv/eslestir`'den öncesidir, yalnız https) ya da uygulamadaki kumandayla kod ekranı. Zaten eşleştirilmiş uygulamaya gelen
  yeni kod kumandayla onay ister (başka bir uygulama niyet yollamış olabilir). Belirteç Android Keystore'daki çıkarılamaz
  AES-256-GCM anahtarıyla şifreli saklanır.
- **Sürüm:** `surum` `tv-<sürüm>` biçimindedir ve merkezin ajan sürüm akışından bağımsızdır; güncellemesi `maestro-ajan tv
  kur`'dur. Merkez bu ajana `guncelleme_var` ve `guncelle` yollamaz, `/yerel/guncelle` satırı `ayri` der. Ölçüt
  `protokol.AyriSurumluMu`: `os` android, `android` alanı ya da `tv-` öneki.
- **`bilgi`:** `os` `android`, `arch` (`arm`, `arm64`, `amd64`, `386`), `host` cihaz adı, `kullanici` boş. `ag` satırlarında
  `mac` boştur (Android MAC'i uygulamaya vermez; merkez bu satırları uyandırmada kullanmaz). Ek `android` alanı
  (`protokol.AndroidBilgisi`):

  ```json
  {"android":{"uygulama":"1.0.0","paket":"com.ubden.maestro.tv","surum_kodu":100,"derleme":"yayin|deneme","imza":"<64 hex>",
    "model":"...","uretici":"...","cihaz":"...","android":"11","sdk":30,"yapi":"...","abi":["armeabi-v7a","armeabi"],
    "ekran":{"genislik":1920,"yukseklik":1080,"yogunluk":320,"olcek":2,"yenileme":60},
    "webview":{"paket":"...","surum":"...","ua":"Mozilla/5.0 ..."},
    "keystore":"donanim|yazilim|bilinmiyor","ekran_acik":true,"on_planda":false,"arka_plan_ses":true,
    "sayfa":{"kip":"3B|2B","webgl":{"var":true,"cizici":"..."},"kare":41.5,"ses":"running","ws":true,"zaman":"..."},
    "tani":{...},"yoklama":{...}}}
  ```

  `ekran_acik` (televizyonun ekranı açık mı), `on_planda` (Maestro sayfası görünüyor mu) ve `arka_plan_ses` (sayfa görünmezken
  sesi çalan yerli istemci panele bağlı mı) durum değişince güncellenir. `sayfa` (en çok 4 KiB) ve `tani` (Tanı ekranının son
  sonucu, en çok 16 KiB) uygulamanın biçimidir; merkez ham JSON olarak saklar. Değişince uygulama `bilgi` çerçevesi yollar (3 sn
  birleştirme).
- **Yoklama** (`bilgi.android.yoklama`, en çok 8 KiB): izin gerektirmeyen aygıt bilgisi `{zaman, neden, ozellikler, ses_girisleri,
  kameralar, kamera_hata?, usb, izinler{mikrofon, kamera: verildi|verilmedi}}`, Tanı ekranında elle başlatılan denemelerin son
  sonuçları (`mikrofon_denemesi`, `kamera_denemesi`, `dinleme_denemesi`, `webview`), canlı dinleme durumu (`dinleme`) ve
  `ses_isleme`. Yalnız ölçüm ve aygıt adı taşır; ses, görüntü ve söz metni taşımaz. Açılışta, uygulama öne gelince, aygıt takılıp
  çıkınca ve 10 dakikada bir yapılır; istekle: `maestro-ajan tv baglanti <tv> "https://maestro.example.com/pwa/ajan/tv/yokla"
  --uygulama com.ubden.maestro.tv`.
- **Yetenekler:** `tv_ekran` (panelin TV kipi sayfasını gösterir; panel bu ajanın masa bağlantısını "yalnız gösterir" sayar),
  `ses_cikis` (Maestro'nun sesini kendi hoparlöründen çalabilir), `ses_giris` (kendi mikrofonuyla dinleyebilir), `izin`
  (`izinler` çerçevesini ve `masa_izin_yok`'u tanır). Görev yeteneği (`kabuk`, `dosya`, `claude`, `tv`...) **yoktur**: her `gorev`
  `bitti{kod:-1, hata:"desteklenmiyor"}` ile biter.
- **İzinler:** yeni kayıt bütün izinler kapalı başlar. Sayfanın açılması için `masa` izni gerekir (`maestro-ajan izin <tv> masa
  acik` ya da konsoldaki ajan kartı). `dinleme` televizyonun kendi mikrofonunun, `el` televizyondaki kameranın üst sınırıdır.
- **Masa bileti:** `masa_bilet_iste{istek, oturum, yenile?}`; `oturum` bileti alan sürecin Android uid'idir. Bilet yalnız
  uygulamanın kendi süreci içindeki yerel vekile verilir; ajan belirteci WebView'a ve vekile hiç inmez.
- **Yerel vekil:** [masa tüneli](../ajan/MASA-TASARIM.md#masa-tüneli) kurallarının Kotlin karşılığı (`tv/app/.../vekil/`). Tek
  fark: **öneksiz istek hiç kabul edilmez** (TV sayfası yalnız göreli adres kullanır, çerez konmaz). Bilet alınamadığında sayfaya
  `503 {"hata":"bilet_yok","neden":"<kod>"}` verir. Önekli `/_tv/` yolu merkeze gitmez: uygulamanın kendi tanı sayfasıdır.
- **Arka planda bağlı kalma:** uygulama arka plandayken ve ekran kapalıyken de bağlı kalır (ön plan servisi, kalıcı en düşük
  öncelikli bildirim, kısmi uyanıklık ve Wi-Fi kilidi). Ekran kapanınca uyku vedası yollanmaz; `ekran_acik:false` bildirilir. Ağ geri
  gelince ve ekran açılınca kopmuş bağlantı beklemeden kurulur. Televizyon beklemede ağdan düşerse merkez bunu beklenen kopma sayar
  ("Veda ve beklenmedik kopuş"). Sistem kapanırken `veda:kapanis`.
- **Arka planda ses:** sayfa görünmüyorken uygulama panele ikinci bir masa bağlantısı açar (`/ws?tv=1`) ve yalnız sesi çalar (ses
  odağı: diğer uygulama kısılır); sayfa görününce bu bağlantı kapanır. Ekran kapalıyken gelen ses çalınmaz. İstemci `masa_ses_kes`
  gelince çalanı durdurur ve kuyruğu boşaltır; kesilen turun sonradan gelen parçaları (`ses.sira > 0`) yeni tura dek çalınmaz. Çalma
  başını ve sonunu `masa_tts {olay: basladi|bitti, an}` ile bildirir; panele gönderdiği tek ileti budur.

### TV kipi sayfası

- Sayfa `GET /masa/tv` ve `/masa/tv.js`, WebSocket `/ws?tv=1&sayfa=1`. Panel bağlantıyı `tv=1` beyanıyla ya da ajanın `tv_ekran`
  yeteneğiyle televizyon sayar (beyan yetkiyi yalnız daraltır).
- Sayfadan yalnız `masa_tts`, `tv_pano_durum` ve `tv_pencere_kapat` kabul edilir. **Televizyondan onay verilmez.** Bağlantı görünür
  sayılmaz (telefon bildirimlerini bastırmaz). Onay kartları ve posta taslakları salt okunur gösterilir.
- Ses yalnız ses ucu televizyonken ve yalnız televizyona gider. `MAESTRO_TV_SES`: `kapali` (televizyona ses gitmez), `gecis`
  (yalnız "televizyona geç" denince; değer verilmemişse bu), `hep` (konsola ek olarak). `[[EKRAN]]` blokları `masa_ekran` olarak gider;
  `MAESTRO_TV_EKRAN=0` kapatır.
- Gösterim dosyası `GET /masa/tv/medya/<belirteç>`: yalnız masa sınıfı, yalnız panelin o an verdiği belirteç; Range en çok 4 MiB.
- Köprü (`window.MaestroTv`): `panoAc(adres, baslik, olcek)`, `panoKapat()`, `kumandaDurumu(json)`, `kumandaSurumu()`,
  `kameraDurumu()`. Uygulamadan sayfaya `maestroTvTus(ad)`, `maestroTvKamera(durum)`, `maestroTvNobetKare(dataUrl)` (cihazdaki
  önizleme; panele gitmez), `maestroTvPano({durum})`.

### Televizyonun dinleme bağlantısı

Yerli bağlantı `/ws?tv=1&dinleme=1` (masa biletiyle doğrudan merkeze; ses, gösterim ve `[[EKRAN]]` almaz) yalnız `uc`
(merhaba/durum/al/birak), `kullanici` (yalnız mikrofon sözü: `sesli`, `mik`, `soz_once_ms`, isteğe bağlı `kapi:"kes"`) ve `kes`
gönderebilir. Panel sözü yalnız televizyon etkin uçken ve `dinleme` izni açıkken kabul eder. Konuşma tanıma belirteci (`POST
{merkez}/masa/api/stt-token`) yalnız etkin uçken verilir, değilse `403 {"hata":"etkin_degil"|"dinleme_izni"|"etkin_uc_kapali"}`; ses
doğrudan ElevenLabs'e gider. Son söz oradan `MAESTRO_TV_BASINDA_SN` (120) içinde geldiyse sahibi başında sayılır. Geçiş kuralları:
[masa tasarımı, "Etkin uç"](../ajan/MASA-TASARIM.md#etkin-uç).

### SENSEI dinleme ucu

SENSEI'nin ses istemcisi yerel masa biletiyle ("Yerel masa bileti soketi") **tek** kalıcı bağlantı açar: `/ws?dinleme=1` (televizyon
değil: `tv=1` yok).

- Panel bağlantıyı görünür saymaz ve Claude oturumunu onunla açık tutmaz. Yalnız `uc`, `kullanici` (yalnız mikrofon sözü), `kes`,
  `gorunur`, `masa_tts`, `masa_kapat` kabul edilir. SENSEI'den, hangi bağlantıdan olursa olsun, `onay_yanit` kabul edilmez.
- `uc` merhaba/durum/al iletileri `ses_verebilir` (bool) taşır; `false` diyen uca hiçbir `ses` gitmez. `true` diyene yanıt sesi (`ses`
  başlığı ve ikili mp3) bu bağlantıdan gelir. SENSEI'nin sesiyle sentezlenen ses `ses_karakter:"sensei"` taşır ve yalnız SENSEI'nin
  bağlantılarına gider.
- Yerel uyandırma sözcüğüyle alınan dinleme `uc al {neden:"sozcuk", guclu:true}`'dur. "Mikrofonu kapat" sözüyle uç
  `birakti:mik_kapat` nedeniyle boşalır; konsol sekmesine `{"t":"masa_uc_kapat","neden":"mik_kapat"}` gider.
- Konuşma tanıma belirteci yalnız etkin uçken ve `dinleme` izni açıkken verilir. Son söz oradan `MAESTRO_SENSEI_BASINDA_SN` (boşsa
  `MAESTRO_TV_BASINDA_SN`) içinde geldiyse sahibi başında sayılır.

### Panelin masa olayları

| Olay | Kime | Alanlar |
|---|---|---|
| `masa_ses_ucu` | bütün sayfalar | `hedef: cihaz\|televizyon`, `ad`, `kip`, `neden` |
| `masa_kapi` | bağlantıya özel (televizyona gitmez) | `kapali`, `kalan_ms\|null`, `soru`, `uc`, `kuyruk_ms`: başka bir uçta Maestro'nun sesi çalıyor mu |
| `masa_ses_kes` | bütün sayfalar | `neden`: başka bir uçta durdurma sözü söylendi, çalan sesi kes |
| `masa_kapi_red` | sözü gönderen | `neden: yanki\|yanki_icerik\|durduruldu\|etkin_uc`, `metin`, `sessiz` |
| `masa_komut` | masa penceresi | `komut: birak\|kamera_ac\|kamera_kapat\|el_dur` (`maestro-masa` → yerel `POST /api/masa-komut`) |
| `kart_esitle` | bütün sayfalar | `kartlar: [kimlik]`: bekleyen izin ve posta kartları; sayfa listede olmayan kartı kaldırır |
| `masa_gosterim` | TV sayfası | `tam:true`, `ogeler` (kümenin tamamı, en çok 12), `yerlesim {ad, sahneler}`, `odak`, `neden`: sayfa öncekileri bununla değiştirir |
| `masa_gosterim_kapat` | TV sayfası | `id\|hepsi`, `neden` |
| `tv_pano` | TV sayfası | `islem: ac\|kapat`, `uid`, `ad`, `adres`, `liste`, `yenile`, `olcek`, `neden`, `dondur_sn?` |
| `tv_nobet` | TV sayfası | `durum: acik\|duraklatildi\|kapali`, `olay`, `son_olay`, `baslangic`, `neden`, `hareket` |
| `tv_nobet_durum` | konsollar | `durum`, `olay`, `son_olay`, `baslangic`, `neden` |

Sayfalardan gelen isteğe bağlı alanlar: `kullanici.mik` (söz mikrofondan mı), `kullanici.soz_once_ms` ve `onay_yanit.soz_once_ms`
([sözün başından, sonundan bu yana ms]; yoksa panel son 4 sn'yi sözün aralığı sayar), `kullanici.kapi` (`kes|cevap|sahip`: sayfa
kapı kararını verdi), `kullanici.kapi_sor` (sayfa sözü kendi kapısında attı; panel yalnız yerel komutu arar). Ses ucu komutla değişir:
yerel `POST /api/ses-ucu` (`maestro-ses-ucu`).

### Grafana panosu, kamera ve nöbet

- *Grafana:* `GET|HEAD|POST /masa/tv/grafana/*`, yalnız masa sınıfı ve yalnız televizyon. Panel yalnız izin listesindeki panoları ve
  uçları vekiller (salt okunur hizmet hesabı). Sayfadan `tv_pano_durum {acik, uid?}` ve `tv_pencere_kapat {id}` gelir. Yerel `POST
  /api/tv-pano {islem: ac|dondur|kapat|liste, ad?}` (`maestro-tv-pano`).
- *Kamera bağlantısı:* uygulamanın yerli bağlantısı `/ws?tv=1&kamera=1`; yalnız `el` izni açıkken kurulur. Panel buna ses, gösterim ve
  tur olayı yollamaz; yalnız `tv_kamera_durum {durum, kip, neden, ...}` ve `tv_nobet_olay {olay, an, skor, bolgeler}` kabul eder ve
  yalnız panelin istediği iş sürerken. Panelden uygulamaya `tv_kamera {kip: goruntu|canli|nobet, belirtec, kalite, fps, sure_sn,
  genislik, yukseklik, duyarlilik, soguma_sn, onizleme, arka}` ve `tv_kamera {kip: kapat, hangi: canli|nobet|hepsi}`.
- *Kareler:* `POST /masa/tv/kamera/<belirteç>?tur=goruntu|canli` ya da `?olay=<kimlik>&sira=1..3` (JPEG ≤ 900 KB). Belirteci panel
  verir ve o anki işe bağlıdır; bilinmeyen ya da kapanmış iş 404, bilinmeyen olay ya da 3'ten fazla kare 400.
- *Konsol uçları* (sahibin doğrulanmış isteği ister, POST): `/api/tv/kamera/kare {n}` → 200 JPEG (`X-Kare-No`), 204 yeni kare yok, 410
  canlı görüntü yok; `/api/tv/nobet/kare {ad}`; `/api/tv/nobet/ac-kayitlar`. Canlı görüntü penceresi televizyona gitmez.
- *Yerel uçlar:* `POST /api/tv-kamera {islem: goruntu|canli|kapat|durum, goster?}` (`maestro-tv-kamera`), `POST /api/tv-nobet {islem:
  ac|kapat|durum|olaylar}` (`maestro-tv-nobet`).
