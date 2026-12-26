# API yedeği

Yedek yalnız acil durum içindir: Claude aboneliğinizin sınırı dolunca Maestro kendi Anthropic API hesabınızla sürer. Model ve efor
değişmez. Aylık tavanı ve günlük uyarı eşiğini konsoldan ayarlarsınız; API kipindeyken konsolda "API'den çalışıyor" rozeti durur.

Anahtar vermezseniz hiçbir şey değişmez: abonelik sınırı dolunca Maestro sınır sıfırlanana kadar bekler ve bunu söyler.

## Anahtarı verme

Anahtarın adı `ANTHROPIC_API_KEY`'dir ve öbür gizli değerler gibi verilir: `/etc/maestro/gizli.env` dosyasına ya da kasanıza yazın
([gizli değerler](ayarlar.md#gizli-değerler)). Konsoldan girilmez; Ayarlar → API yedeği yalnız kayıtlı olup olmadığını gösterir.

Infisical kullanıyorsanız anahtarı bilgisayarınızdan gizli girişle yazabilirsiniz. Betik `~/.claude/bin/infisical.mjs` yardımcısını ister:

```sh
node sunucu/pi/araclar/api-anahtari-kaydet.mjs <proje>/<klasör>/ANTHROPIC_API_KEY
```

Sonra konsolda Ayarlar → API yedeği bölümünde sırayla "Anahtarı yokla" ve "API yedeğini sına" düğmelerine basın. Sınama birkaç kuruşluk
bir istek gönderir ve maliyetini yazar.

## Nasıl çalışır

- **Geçiş:** tur abonelik sınırı yüzünden düşerse panel Claude'u API anahtarıyla, aynı model ve aynı oturumla yeniden açar. Araç
  çalışmadan yarım kalan söz bir kez yeniden gönderilir; araç çalıştıysa gönderilmez ve Maestro sizden isteği yinelemenizi ister.
- **Geçirmeyenler:** aşırı yük (529), sıradan 429, 5xx ve kimlik hatası.
- **Oturum sürdürülemezse** yeni oturum açılır ve geçmişin son altı turu özet olarak verilir.
- **Bütçe:** harcama Claude Code'un bildirdiği tutardan izlenir.

  | Eşik | Varsayılan | Ne olur |
  |---|---|---|
  | Günlük uyarı | 10 dolar | Konsol, Slack ve bildirimle haber verilir; iş sürer |
  | Aylık tavanın yüzde 80'i | | Uyarı; rozet kırmızı olur |
  | Aylık tavan | 200 dolar | Bir sonraki turdan önce API durur, Maestro aboneliği bekler |

- **Dönüş:** sınır sıfırlandıktan 5 dakika sonra kendiliğinden ya da "Şimdi aboneliğe dön" düğmesiyle. Panel önce aboneliği kısa bir
  istekle yoklar; hazır değilse API'de kalır ve en erken 15 dakika sonra yeniden dener.
- **Yetki:** yedeğin ayarını, dönüşünü ve sınamasını yalnız siz değiştirirsiniz. Maestro'nun bu uçlara ya da anahtarın adına dokunan
  komutu her zaman onay kartına düşer.

## Kim API'yi kullanır

| Parça | Davranış |
|---|---|
| Sohbet ve Slack'ten gelen iş | Kipi izler |
| Yardımcı MCP oturumu | Kipi izler, harcaması aynı deftere yazılır |
| Konsoldaki terminal | Abonelikte kalır: sizin etkileşimli oturumunuzdur |
| Gece hafıza bakımı | Abonelikte kalır: ertelenebilir iştir |

## Anahtar belleği

Anahtarı her açılışta kasadan okumak sözü saniyelerce geciktirir ve kasaya ulaşılamayınca Maestro'yu yanıtsız bırakır. Bu yüzden panel,
yalnız API kipindeyken, okuduğu anahtarı belleğinde en çok 30 dakika tutar ve süre dolmadan arka planda yeniler.

- Yedeği kapattığınızda, aboneliğe dönüldüğünde, anahtar reddedildiğinde ve panel kapanırken bellek silinir.
- Kasada değiştirdiğiniz anahtar en geç 30 dakikada devralınır. Hemen devralmak için "Anahtarı yokla"ya basın.
- Değer diske, günlüğe ve yanıtlara yazılmaz.

## Bilinen sınırlar

- Komut çalışırken Maestro kullanıcısının süreçleri anahtarı görebilir. Bu iş için ayrı bir anahtar açın ve Anthropic Console'da ona
  harcama sınırı koyun.
- Sıfırlanma anı Claude Code'un bildirdiği değerden gelir. Yalnız hata metni geldiyse abonelik saatte bir yoklanır.
- Panel yeniden başlarsa kip korunur, oturum yeni açılır.

## Claude Code'un sınır işaretleri

Panel sınırı şu işaretlerden tanır. Claude Code güncellemesi bunları değiştirirse geçiş çalışmaz; kod `sunucu/pi/panel/api_yedek.py`'dedir.

- `rate_limit_event.rate_limit_info`: `status` (`allowed`, `allowed_warning`, `rejected`), `resetsAt` (unix saniyesi), `rateLimitType`.
- Yapay `assistant` iletisi (model `<synthetic>`): `error: "rate_limit"`, `api_error_status: 429`, metin "You've hit your … limit · resets …".
- `result`: `is_error: true`, `api_error_status: 429`, `total_cost_usd: 0`.
- Geçersiz anahtar: `error: "authentication_failed"`, `api_error_status: 401`.

Sınamalar: `sunucu/posta/test_panel_yedek.py`, `sunucu/posta/yedek_sayfa.test.mjs`.
