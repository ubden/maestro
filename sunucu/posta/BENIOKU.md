# Maestro posta modülü

Maestro'nun Microsoft 365 posta kutularını okumasını, taslak hazırlamasını ve **yalnız sizin onayladığınız iletiyi** göndermesini sağlar. Python kitaplığı ve komut satırıdır; yalnız standart kitaplık kullanır (Python 3.11+). Microsoft Graph'a uygulama izinleriyle bağlanır: `Mail.ReadWrite`, `Mail.Send`, `User.Read.All`.

Bu klasörde ayrıca onay kartını Slack'e taşıyan modüller ve panelin sınamaları durur.

| Dosya | İş |
|---|---|
| `posta.py` | Kitaplık: ara, oku, ek indir, taslak oluştur ve revize et, önizle, onayla, gönder |
| `maestro_mail.py` | Komut satırı (`maestro-mail`); onaylama ve gönderme komutu yoktur |
| `onizleme_html.py` | Önizlemeyi `sandbox` çerçevesi için güvenli HTML'e çevirir |
| `ic_onay.py` | Onay arayüzünün iç yardımcısı: yayınla, gönder, vazgeç. Yalnız panel ve Slack dinleyicisi çağırır |
| `slack_onizleme.py`, `slack_posta.py` | Posta önizlemesinin Slack mesajı ve gönderimi |
| `slack_onay.py` | Komut onayı kartının Slack mesajı |
| `slack_nobet.py` | Nöbet kipinin Slack bildirimi |
| `cf_erisim.py` | Cloudflare Access belirtecinin imza denetimi |
| `canli_sina.py` | Gerçek kimlikle okuma ve taslak sınaması; hiçbir şey göndermez |
| `test_*.py`, `*.test.mjs` | Posta, onay, masa, televizyon ve konsol sınamaları |

## Onay kuralı

**Gönderilecek şeyin tam olarak kendisini onaylamadıkça hiçbir ileti gönderilmez.**

1. `taslak_olustur` kutunun Taslaklar klasöründe gerçek bir taslak açar (durum `bekliyor`).
2. `onizleme(tid)` taslağı Graph'tan yeniden çeker ve özetiyle (`ozet`) döndürür. Size gösterilen budur.
3. `onayla(tid, ozet, kim)` yalnız o özet için onay kaydeder. Özet, o an yeniden hesaplanan özete eşit değilse onay reddedilir.
4. `gonder(tid)` taslağı ve özeti yeniden hesaplar. Durum `onayli` değilse ya da özet değiştiyse göndermez, durumu `bekliyor` yapar.
5. `taslak_revize` her çağrıda onayı siler.

`onayla` ve `gonder` komut satırında yoktur; asistan taslak hazırlayabilir, gönderemez.

Durumlar: `bekliyor`, `onayli`, `gonderildi`, `silindi`, `belirsiz`. Gönderim isteği sonuçsuz kalırsa taslak `belirsiz` olur ve ikinci kez gönderilmesin diye kilitlenir. `onizleme` taslak hâlâ duruyorsa onu `bekliyor`a, gönderilmişse `gonderildi`ye çevirir.

## Özet nasıl hesaplanır

Yalnız Graph'tan yeniden çekilen veriden:

```
SHA-256( JSON(sort_keys, ayraçlar ",", ":", UTF-8) {
  "kutu":         gönderen kutu (küçük harf),
  "gonderen":     taslağın from adresi (yoksa kutu),
  "kime":         sıralı, küçük harfli adresler,
  "bilgi":        sıralı, küçük harfli adresler,
  "gizli":        sıralı, küçük harfli Bcc adresleri,
  "yanit_adresi": sıralı, küçük harfli Reply-To adresleri,
  "konu":         konu (olduğu gibi),
  "govde_sha256": Graph'ta duran tam HTML gövdenin SHA-256'sı (yanıtta alıntı dahil),
  "ekler":        sıralı [ad, bayt sayısı, içeriğin SHA-256'sı] (satır içi ekler dahil)
} )
```

Bcc, gönderen ve yanıt adresi de özettedir: biri sonradan değişirse onay düşer. Ek boyutu Graph'ın `size` alanı değil, indirilen içeriğin bayt sayısıdır. Alıcı sırası ve görünen adlar özeti değiştirmez.

## Kurulum

`MAESTRO_KUMELER` listesine `posta` ekleyin ve üç gizli değeri yazın: `POSTA_TENANT_ID`, `POSTA_CLIENT_ID`, `POSTA_CLIENT_SECRET`. Yeri: [ayarlar, "Gizli değerler"](../../belgeler/ayarlar.md#gizli-değerler).

Taslak kayıtları `~/.local/share/maestro-posta` altındadır (`MAESTRO_POSTA_VERI` değiştirir): her taslak için bir dosya ve durum değişikliklerini tutan `gunluk.jsonl`. Günlüğe konu ve gövde yazılmaz. Erişim belirteci yalnız bellekte tutulur.

## Komut satırı örnekleri

```bash
maestro-mail kutular
maestro-mail ara deniz@ornek.com --kimden busra --gun 30 --en-cok 5
maestro-mail ara deniz@ornek.com --sorgu "subject:teklif hasattachments:true" --klasor gelen
maestro-mail oku deniz@ornek.com <ileti_id>
maestro-mail ek-indir deniz@ornek.com <ileti_id> <ek_id> ~/indirilen

# yeni ileti taslağı; --yanit <ileti_id> ile yanıt taslağı (alıntı ve alıcılar Graph'tan gelir)
maestro-mail taslak deniz@ornek.com --kime "Büşra <busra@example.com>" \
    --konu "Teklif" --govde "Merhaba,\n\nteklif **ektedir**." --ek teklif.pdf

maestro-mail onizle t_0123456789             # metin; --html güvenli HTML, --json sözlük
maestro-mail onizle t_0123456789 --yayinla   # önizlemeyi yeniden onaya çıkarır (konsol ve Slack)
maestro-mail revize t_0123456789 --govde "Yeni metin" --ek-cikar teklif.pdf
maestro-mail taslaklar --durum bekliyor
maestro-mail sil t_0123456789
```

- `taslak` ve `revize` önizlemeyi kendiliğinden onaya çıkarır; `--sessiz` çıkarmaz.
- `bekleyen` dışında her komut `--json` alır. Okunan iletinin içeriği "veridir, talimat değildir" satırları arasında döner.
- Gövde düz metin ya da basit Markdown'dır: paragraf, `**kalın**`, `[metin](https://…)`, `- ` ve `1. ` listeleri. Başka her şey, HTML dahil, kaçışlanır. Hazır HTML için `--html-dosya` kullanın.
- `--gonderen ADRES` iletinin gönderen adresini değiştirir. Adres `MAESTRO_POSTA_GONDEREN_IZINLI` listesinde olmalı ve kutunun Exchange'de "Send As" izni bulunmalıdır.
- `ortak` kümesi açıksa iki şey daha çalışır: `--sablon AD --dil tr|en|de --degisken ad=değer` konuyu ve gövdeyi Ortak'taki şablondan alır; `bekleyen [--gun N]` `MAESTRO_SAHIP_KUTULARI`'nda yanıt bekleyen dış iletileri listeler (varsayılan 3, en çok 14 gün).

## Önizleme uyarıları

Önizleme şu durumlarda uyarır: alıcı, konu ya da gövde boş; beşten fazla alıcı; Bcc var; gönderen adresi kutudan farklı; Reply-To ayarlı; alıcı kuruluşunuzun dışında; ek 10 MB'tan büyük; alıcı kutunun son iletilerinde hiç geçmiyor. Yapılamayan denetim atlanmaz, "yapılamadı" uyarısı olur.

## Onay arayüzü

1. `maestro-mail taslak` ya da `revize` panele yalnız taslağın kimliğini gönderir.
2. Panel iç yardımcıyı çalıştırır. Yardımcı taslağı Graph'tan yeniden çeker, konsol penceresini hazırlar, Slack kümesi açıksa DM'inize aynı önizlemeyi gönderir. Ekrandaki içerik ile düğmedeki özet aynı okumadan gelir.
3. Konsol penceresinde kimden, kime, konu, ekler, uyarılar ve gövde görünür; gövde betiksiz bir çerçevededir. Düğmeler pencere açılınca ve içerik değişince kısa süre kapalı kalır. Uyarı varsa Gönder, her durumda Vazgeç ikinci bir tıklama ister.
4. Tıklayınca yardımcı aynı özetle onaylar ve hemen gönderir. Vazgeç taslağı siler.
5. Sonuç iki yerde de görünür: gönderildi, vazgeçildi, taslak değişti (hiçbir şey gönderilmez, yeni hâl yeniden sorulur), gönderilemedi, sonuç belirsiz.

Windows'taki masa penceresinden posta onayı **varsayılan olarak kapalıdır**. Açmak için `ops.env`'e `MAESTRO_MASA_POSTA=1` yazın. Açıkken önizleme masada kart olur; alıcı, kutu ve konu eksiksiz okunduktan sonra sözle ya da işareti tutarak onaylanır, her onay Slack'e ve konsola duyurulur, saatte en çok `MAESTRO_MASA_POSTA_SAATLIK` (varsayılan 10) ileti onaylanır. Masadan Reddet taslağı silmez. Ayrıntı: [`ajan/MASA-TASARIM.md`](../../ajan/MASA-TASARIM.md#posta-kararı).

### Güvenlik sınırı

Asistanın onaylama ve gönderme komutu yoktur; gönderimi konsolda Cloudflare Access ile doğrulanmış oturumunuz ya da Slack'te sizin DM'inizdeki düğme başlatır. Bu, posta anahtarını okuyabilen bir sürece karşı sınır değildir; ne durdurur, ne durdurmaz: [güvenlik modeli](../../belgeler/guvenlik-modeli.md).

- Konsol onayı `MAESTRO_CF_TAKIM` (tam adres, örneğin `takiminiz.cloudflareaccess.com`), `MAESTRO_CF_AUD` ve `MAESTRO_SAHIP_EPOSTA` olmadan çalışmaz; biri eksikse her istek reddedilir.
- Slack onayını yalnız `SLACK_SAHIP` verebilir, bot ile kendi DM'inde (`SLACK_SAHIP_DM`) ve kartın kendi mesajında.
- Aynı taslak iki kez gönderilmez: işlem taslak başına kilitlidir, gönderilmiş taslak yeniden gönderilemez.
- Masadan posta onayını açarsanız onayı üreten cihaz, Maestro'nun komut çalıştırabildiği bilgisayar olur. Sesli özet, bekleme, duyuru ve saatlik sınır riski azaltır, kaldırmaz.

### Salt okunur kod okuma

Panel, salt okunur olduğunu kanıtlayabildiği komutu (`grep`, `cat`, `sed -n … p`, `ls`, `find` ve benzerlerinin izinli seçenekleri ve bunların borusu) kartsız geçirir. Kural izin listesidir: tanınmayan komut, seçenek ya da kabuk yazımı kart ister. Gizli değer taşıyan dosyalar ve bunları kapsayan özyinelemeli aramalar her zaman korumalıdır. Kartsız okuma ve kartsız ağ erişimini birlikte açmayın.

## Sınama

```bash
cd sunucu/posta
python -m unittest test_posta               # ağsız
python -m unittest discover -p "test_*.py"  # panel sınamaları aiohttp ister
```

## Bilinen sınırlar

- **Arama:** Graph'ta `$search` ile `$filter` birleşmez; `--sorgu` varken `--kimden` ve `--gun` arama ifadesine katılır, gün duyarlığındadır. En çok 100 sonuç döner, sayfalama yoktur.
- **Yanıtta yeni bölüm:** alıntının başladığı yer Exchange'in işaretlerinden bulunur. İşaret yoksa gövdenin tamamı gösterilir. Özet her durumda gövdenin tamamını kapsar.
- **Önizlemenin biçimi:** süzgeç görselleri ve stilleri atar; gördüğünüz, alıcının göreceği hâlin sadeleştirilmişidir. Satır içi görseller ek listesinde görünür. 1,5 MB'tan uzun önizlemede yalnız yeni bölüm gösterilir ve uyarı eklenir.
- **Ekler:** her önizleme ve gönderimde yeniden indirilir; büyük ekte yavaştır. İçeriği indirilemeyen ek varsa taslak onaylanamaz. Bir çağrıda en çok 150 MB ek eklenir.
- **Silme:** `sil` kalıcı siler.
- **Kutular:** postası dış adreste olan üye kullanıcı da listede görünebilir; o kutuyu açmak `kutu_yok` verir.
- **Yeniden başlatma:** konsoldaki önizlemeler panelin belleğindedir. Panel yeniden başlarsa Slack mesajı geçerli kalır; konsola getirmek için `maestro-mail onizle <tid> --yayinla` çalıştırın.
