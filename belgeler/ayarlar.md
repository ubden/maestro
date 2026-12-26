# Ayarlar

Bu sayfa ayarların nereden okunduğunu, nasıl değiştirildiğini ve hangi verinin nerede durduğunu anlatır. Ayarların tam listesi burada yinelenmez: listeyi şemadan (`sunucu/pi/lib/ayar-sema.json`) Pi'deki komut yazar.

```sh
maestro-ayar listele              # bütün ayarlar: değer, kaynak, koruma düzeyi
maestro-ayar listele masa         # tek grup
maestro-ayar goster MAESTRO_HITAP # açıklama, varsayılan, ne zaman geçerli olur
maestro-ayar dogrula              # yanlış yazılmış ve eksik ayarlar
```

## Arama sırası

Maestro her ayarı şu sırayla arar ve ilk bulduğunu kullanır:

1. **Konsoldan kaydedilen değer.** Asıl kaydı Ortak'tadır; Pi onu `~/.config/maestro/ayar.json` kopyasından okur. Ortak'a ulaşılamadığında kopya geçerli kalır. Ortak kullanmıyorsanız bu katman boştur.
2. **Cihaz dosyası:** `/etc/maestro/ops.env`. Örneği: [`ayar.ornek.env`](../ayar.ornek.env).
3. **Ortam değişkeni.**
4. **Varsayılan:** şemada yazan, kişisel olmayan değer.

Kopyadaki geçersiz ya da bilinmeyen değer yok sayılır ve sıradaki katman geçerli olur. Konsol katmanını bütünüyle kapatmak için `ops.env` içine `MAESTRO_AYAR_DB=0` yazın.

Kimin onaylayabileceğini, sırların yerini ve açık bütünleşmeleri belirleyen ayarlarda sıra farklıdır: yalnız `ops.env` okunur. Ortam değişkeni ancak `ops.env` hiç yoksa kullanılır.

## Koruma düzeyleri

`maestro-ayar listele` her ayarın yanında düzeyini yazar.

| Düzey | Nereden değişir | Örnek |
|---|---|---|
| `cihaz` | Yalnız `/etc/maestro/ops.env`. Konsol ve asistan değiştiremez | `MAESTRO_SAHIP_EPOSTA`, `MAESTRO_KUMELER`, `MAESTRO_MASA_POSTA`, `MAESTRO_OTO_KAPSAM` |
| `korumali` | Konsoldan, yalnız sahibi | `MAESTRO_DEVIR_TUR`, `MAESTRO_DEVIR_GUNLUK` |
| `olagan` | Konsoldan | `MAESTRO_HITAP`, `MAESTRO_MODEL`, `MAESTRO_SES` |
| `gizli` | Komuttan ve konsoldan değişmez, değeri hiçbir listede görünmez | Belirteç taşıyan ayarlar |

## Ayarı değiştirme

**`ops.env` ile.** Dosya root'a aittir, Maestro'nun kullanıcısı okuyabilir; parola, belirteç ve anahtar yazmayın.

```sh
sudoedit /etc/maestro/ops.env
maestro-ayar dogrula
```

Her satır `AD=değer` biçimindedir. Açıklama ayrı satırda, `#` ile başlar.

**Konsoldan.** Ayarlar > Kurulum bölümünü ya da şu komutları kullanın. İkisi de Ortak ister:

```sh
maestro-ayar yaz MAESTRO_HITAP "Deniz Hanım" --neden "hitap değişti"
maestro-ayar varsayilana-don MAESTRO_HITAP --neden "deneme bitti"
maestro-ayar cek
```

Çoğu ayar hemen geçerli olur. Bir servisin yeniden başlaması gerekiyorsa `goster` hangisi olduğunu yazar (`maestro-panel`, `maestro-slack` ya da `maestro-merkez`).

| Çıkış kodu | Anlamı |
|---|---|
| 0 | Tamam |
| 1 | Ortak'a ulaşılamadı |
| 2 | Yanlış kullanım ya da geçersiz değer |
| 3 | Yetki yok |
| 4 | Böyle bir ayar yok |
| 5 | Zorunlu ayar eksik |
| 6 | Ayar bu arada başka yerden değişti; `cek` ile yenileyip tekrar deneyin |
| 78 | Ortak kapalı |

## Bütünleşme kümeleri

Bütünleşmeler `MAESTRO_KUMELER` listesiyle açılır, örneğin `MAESTRO_KUMELER=slack,s3`. Listede olmayan küme kapalıdır: servisi başlamaz, komutu 78 koduyla çıkar, başka hiçbir şey bozulmaz.

| Küme | Ne açar | Zorunlu ayar | Gizli değer |
|---|---|---|---|
| `ortak` | Ortak hafıza, belgeler, konsoldan ayar | `ORTAK_URL` | `ORTAK_TOKEN` |
| `engine` | Ajan ekibine iş devri | `ORTAK_URL` | `ORTAK_TOKEN` |
| `slack` | Onay kartı ve bildirim, özel iletiden iş | `SLACK_YETKILI`, `SLACK_SAHIP`, `SLACK_SAHIP_DM` | `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` |
| `posta` | Microsoft 365 posta kutuları | yok | `POSTA_TENANT_ID`, `POSTA_CLIENT_ID`, `POSTA_CLIENT_SECRET` |
| `s3` | Dosya aktarımı, ajan sürümleri, yedek | `MAESTRO_S3_ENDPOINT`, `MAESTRO_S3_BUCKET` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` |
| `grafana` | Televizyonda Grafana panosu | `MAESTRO_TV_GRAFANA_ADRES` | `TV_GRAFANA_TOKEN` |
| `zabbix` | Zabbix alarmları | `MAESTRO_ZABBIX_SSH` | `ZBX_TOKEN` |
| `github` | GitHub App kimliğiyle `gh` ve `git` | `MAESTRO_GITHUB_HESAPLAR` | `GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY` |
| `ses` | ElevenLabs ile konuşma ve seslendirme | `MAESTRO_SES` | `ELEVENLABS_API_KEY` |

`claude` ve `merkez` kümeleri her zaman açıktır, listeye yazılmaz.

## Gizli değerler

Gizli değer `ops.env`'e değil, `/etc/maestro/gizli.env` dosyasına yazılır (`root:root`, `0600`, satır başına `AD=değer`):

```sh
sudo install -m 0600 -o root -g root /dev/null /etc/maestro/gizli.env   # yalnız dosya yoksa: var olanı boşaltır
sudoedit /etc/maestro/gizli.env
```

Kasa olarak Infisical kullanıyorsanız `ops.env`'e değerin yerini yazın: `MAESTRO_SIR_<AD>=proje[@ortam]/klasor/AD`. Bu satır yoksa değer `gizli.env`'de aranır. Bir kümenin bütün gizli değerleri aynı yerde durmalıdır. Okumanın sudo kuralı: [kurulum kılavuzu, 5. bölüm](kurulum.md#5-gizli-değer-isteyen-bütünleşmeler).

## Hangi veri nerede durur

Bu depoda kod, belgeler ve kişisel olmayan varsayılanlar vardır. Kurulumunuza özel hiçbir şey depoya girmez.

| Veri | Ortak ile | Ortak olmadan |
|---|---|---|
| Program | Bu depo; Pi'ye imzalı etiketten kurulur | Aynı |
| Paylaşılan hafıza | Ortak'ın veritabanında, dosyaları S3'te | Yok |
| Yerel hafıza | Pi'de `~/maestro/hafiza`; `s3` kümesi açıksa arşivi S3'te | Aynı |
| Belgeler ve dosyalar | Ortak'ın Kütüphanesi: kayıt veritabanında, dosya S3'te | Pi'deki dosyalar |
| Altyapı notları | Ortak'ta, sürümlü | Yok (`maestro-not` 78 ile çıkar) |
| Konsol ayarları | Ortak'ın veritabanında, Pi'de kopyası | Yalnız `ops.env` |
| Cihaz ayarları, sırların yeri | `/etc/maestro/ops.env` | Aynı |
| Gizli değerler | `/etc/maestro/gizli.env` ya da kasa | Aynı |
| Ajan kaydı, görevler | Pi'de `~/.local/share/maestro-merkez` | Aynı |
| Konuşma, kartlar, görev defteri | Pi'de `~/maestro` ve `~/maestro-panel` | Aynı |

Yalnız sizin altyapınızda anlamı olan betikleri bu depoya eklemeyin; ikinci, özel bir depoda tutun. `maestro-guncelle` bir özel ek depoyu destekler ve onun dosyalarını bu deponun üstüne kurar ([ayrıntı](../sunucu/pi/BENIOKU.md), "İki harita, özel katman üstte"). Biz kendi betiklerimizi `ubden-deploys` adlı özel depoda böyle tutuyoruz.

## Ortak yoksa

Ortak kendi servisimizdir ve şu an herkese açık değildir. Maestro onsuz çalışır:

- **Çalışır:** sohbet, onay kartları, ajanlar, yerel hafıza ve araması, görev defteri, rutinler, eylem kartları, televizyon, SENSEI, Slack, S3 aktarımı, ses.
- **Çalışmaz:** konsoldan ayar değiştirme, Kütüphane'nin ortak belgeleri, altyapı notları ve defter, Engine'e devir, zamanlanmış posta gönderimi. Bu komutlar 78 koduyla çıkar ve nedenini yazar.
