# İnceleme kuralları (ubden-codepilot)

Bu depo Maestro'dur: Raspberry Pi'de çalışan panel ve konsol (`sunucu/pi/`), posta ve Slack araçları (`sunucu/posta/`,
`sunucu/pi/slack/`), merkez ve Windows ajanı (Go), tasarım ve araştırma belgeleri (`belgeler/`). Ana daldaki kod Pi'ye
kendiliğinden kurulmaz: sahibi `maestro-guncelle` ile kurar.

## Nelere bakılır
- **Gizli değer** (belirteç, anahtar, parola) hiçbir dosyada düz metin olamaz: her zaman engelleyici.
- **Konsol arayüzü** (`sunucu/pi/panel/static/`): sınamalar tarayıcı kullanmaz, kaynak METNİNİ tarar
  (`sunucu/posta/*.test.mjs`, `sunucu/posta/test_panel_*.py`). Kimlik, sınıf, betik satırı sırası ve boşluksuz CSS
  satırları sözleşmedir. Sınamayı silen ya da gevşeten değişiklik engelleyicidir; bilerek değişen satır aynı
  commit'te sınamasıyla güncellenir.
- **Konsol tasarımı**: belirtim `belgeler/tasarim/konsol.md`. Özellik kaybı engelleyicidir. "Ek A" tuzakları denetlenir:
  `header`'ın doğrudan çocukları, `#sahne` içine yeni öğe konmaması, her yeni kabuk öğesi için masa gizleme kuralı,
  `app.js`'in zorunlu kimlikleri, yeni statik dosya açılmaması.
- **Masa penceresi ve TV**: masa yalnız `index.html` satır içi stilini alır; `app.js` ve `parti.js` TV ile ortaktır,
  TV'nin görünümü değişmemelidir.
- **Arayüz kodu**: `innerHTML`, `eval`, satır içi olay işleyicisi, dış adres ve yeni çalışma zamanı bağımlılığı
  engelleyicidir. Canlandırma yalnız `transform` / `opacity`.
- **Panel sunucusu** (`sunucu/pi/panel/*.py`): yeni uç kimlik denetiminin arkasında mı, girdi doğrulanıyor mu, masa
  izin listesi genişliyor mu, günlüğe gizli değer yazılıyor mu.
- **Kurulum haritası ve güncelleyici**: yeni hedef, birim ya da kip değişikliği güven sınırını etkiler.

## Seviye
`.github/inceleme.yml` içindeki derin yollar ve inceleme kurallarının kendisi (`REVIEW.md`, `.github/inceleme.yml`,
`.github/ubden-inceleme/**`) **derin** sayılır: derin inceleme yapılır. Kusursuz inceleme (onay, güven 5/5,
açık bulgu yok, CI yeşil) derin seviyede de kendiliğinden birleşir; bu yüzden güven 5/5 yalnız gerçekten doğrulanmış değişikliğe verilir.

## Bulgu sayılmaz
- Üslup, adlandırma, biçim; Türkçe ad ve yorum tercihi.

```yoksay
cikti/**
```
