---
name: whatsapp
description: WhatsApp mesajları. Patron "Ali'ye WhatsApp'tan yaz", "müşteriye ödeme alındı mesajı at", "bana WhatsApp'tan haber ver", "şu olunca bana WhatsApp at", "WhatsApp kurallarımı göster" dediğinde kullan.
---

# WhatsApp

**İLK ADIM, her seferinde:** `Read .claude/skills/whatsapp/ozel.md` (hesap, gönderen, ajan ve kişi adları YALNIZ orada; dosya yoksa sürdürürüm). Okumadan komut çalıştırmam.

Araçlar Ortak servisindedir; hepsini `maestro-arac` ile çağırırım: gövdeyi Write ile `gecici/<ad>.json` olarak yazar (heredoc, boru yok), `maestro-arac <araç> --girdi-dosya gecici/<ad>.json` derim. Alanlardan emin değilsem önce `maestro-arac bilgi <araç>`. Gönderim kurumun WhatsApp hattından, Chatwoot gelen kutusu üzerinden gider. Başka WhatsApp aracıyla (doğrudan gönderen bağlayıcı) müşteriye mesaj yollamam. Doğrudan yazan ya da gönderen araçlar (`whatsapp_sahibe`, `bildirim_kurali_ekle`, `bildirim_kurali_sil`) Pi'de izin kartına düşer, otomatik onayda da; `whatsapp_gonder` kartsız çalışır, kararı Ortak'ın onay kartı verir.

## Müşteriye mesaj
- WhatsApp Business bağlayıcısının (MCP) GÖNDEREN araçlarını müşteriye mesaj için kullanmam; gönderim yalnız `whatsapp_gonder` ve onay kartıyla.
- Komut: `maestro-arac whatsapp_gonder --girdi-dosya gecici/wa-<kısa ad>.json`. Örnek gövde:
  `{"alici": "+90 555 000 00 00", "sablon": "odeme_alindi", "dil": "tr", "degiskenler": ["Ali Bey", "05.01.2026", "1.250 TL", "Kasım hizmet bedeli"], "gorev": "UBD-12"}`
  `alici` (telefon ya da Chatwoot kişi adı) zorunlu; `sablon` + `degiskenler` ya da `metin`; `dil`, `konu`, `ad`, `gorev` isteğe bağlı.
- Araç GÖNDERMEZ: patronun onay kartını açar (Slack DM + konsol Onaylar), kod 10 ve "onay kartı O-n" satırı döner. Kararı patron kartta verir; kartı ben onaylamam (`onay_karar` bende kapalıdır), aynı mesaj için yeniden çağırmam. Kod 8 (belirsiz): yeniden çağırmadan önce `maestro-arac onay_listele` ile kartın açılıp açılmadığına bakarım.
- Önce uygun ONAYLI şablon var mı bakarım; varsa `sablon` + `degiskenler`, yoksa `metin`. Araç uygun şablonu "öneri:" satırıyla söyler.
  - `odeme_alindi` {1 ad, 2 tarih, 3 tutar, 4 açıklama}
  - `fatura_duzenlendi` {1 ad, 2 fatura no, 3 tutar, 4 son ödeme tarihi}
  - `destek_talebi_guncelleme` {1 ad, 2 talep no, 3 yeni durum}
  - `randevu_hatirlatma` {1 ad, 2 tarih, 3 saat, 4 konu} — Almancada {3} yalnız saat ("14:00"), metinde "Uhr" sabit.
  - `belge_talebi` {1 ad, 2 işlem, 3 istenen belge}
  - Diller: `tr`, `en`, `de`. Alıcının diline göre seçerim (yabancı müşterilere en/de).
- Müşteri son 24 saatte yazmadıysa (pencere kapalı) ve şablon yoksa servis "mesaj bekliyor" şablonunu (adı `ozel.md`'de) yollar, metni 7 gün bekletir: `konu` (müşteriye görünen kısa konu, ör. "Kasım faturanız"; Almancada "bezüglich"ten sonra gelir: "Ihrer Rechnung für November") ve Chatwoot'ta adı yoksa `ad` veririm. Müşteri "Mesajı göster"e dokununca metin kendiliğinden gider; yanıtı görevine yorum olarak düşer. Bu şablonu Meta "pazarlama" saydı: bazı alıcılara teslim edilmeyebilir; önemli işlerde şablonlu yolu seçerim.
- Kart onaylanınca konuşma Chatwoot'ta Maestro'ya atanır ve sohbet botu susar; 24 saat sessizlikte (bekleyen mesaj için 7 gün) konuşma kendiliğinden bota döner.

- **E-postayla birlikte:** aynı bildirim e-postayla da gidecekse `posta` skill'indeki AYNI adlı e-posta şablonunu (`maestro-mail taslak … --sablon odeme_alindi …`) AYNI değerlerle kullanırım; iki kanal aynı tutarı, tarihi, numarayı taşır. İkisi ayrı onay kartıdır.

## Patron'a bildirim
- `maestro-arac whatsapp_sahibe --girdi-dosya gecici/wa-sahibe.json`, gövde `{"baslik": "en çok 60 karakter", "metin": "birkaç cümle"}`; tam telefon, IBAN, parola yazmam. Onaysız gider (komut kartlıdır); gitmezse Slack'e düşer (yanıt söyler).
- "Şu olunca bana WhatsApp at" → yalnız patron söyleyince `maestro-arac bildirim_kurali_ekle --girdi-dosya gecici/kural.json`, gövde `{"olay": "posta", "kosul": "@ornek.com", "kanal": "whatsapp", "sessiz_saat": "22-8"}`. Liste `maestro-arac bildirim_kurali_listele`, kapatma `maestro-arac bildirim_kurali_sil --girdi '{"id": "B-3"}'`. Olaylar: `onay_bekliyor`, `posta` (kosul: adres ya da @alan), `defter_gecikme`, `zincir_butce`, `zabbix` (Zabbix köprüsü henüz yok; patrona söylerim).

## Sınama
- `konu` "[SINAMA] …" ile başlayan `whatsapp_gonder` kartı Slack'e düşmez (yalnız konsolda); temizlik sunucuda `ortak whatsapp iptal O-n`.
