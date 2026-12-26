# Etkileşimli sohbet: tasarım kararları

Konsol sohbeti yalnız metin göstermez: adım ve durum blokları çizer, seçim ve taslak kartı açar, süren işi görev defterinde izletir. Amaç daha az yazışma ve daha az token; güvenlik kuralları aynı kalır.

- Bloklar, kartlar ve çipler: [kartlar.md](kartlar.md)
- Görev defteri, Bekleyenler, önerilen görev: [gorevler.md](gorevler.md)
- Olayların ve tıklamaların yolu: [harita.md](harita.md)
- Benzer ürünler ve açık protokoller: [dis-arastirma.md](dis-arastirma.md)

## Kararlar

1. Her kart tıklaması Maestro'ya söz olarak gider. Eylemi Maestro yapar; onay kartları aynen geçerlidir.
2. Görevler panelin kendi deposunda durur. Engine görevine bağlanabilir ama Engine gerektirmez.
3. Proaktiflik ek model turu açmaz: panel yalnız kendi gördüğünü gösterir.

## Dört katman

| Katman | Nasıl doğar | Tıklayınca |
|---|---|---|
| Gösterim blokları (`adimlar`, `ilerleme`, `durum`, kod bloğu) | Model metninde çitli blok | Yalnız görünüm değişir (kopyala, katla) |
| Çipler (telefon, e-posta, komut, bağlantı) ve `oneri` satırları | İstemcide, yalnız Maestro'nun kendi balonunda | Yazı kutusunu doldurur, göndermez |
| Eylem kartları (`secim`, `oneri`, `bekle`, `taslak`) | Yalnız `maestro-kart` komutuyla | Panel doğrular, Maestro'ya `[kart K-n]` etiketli söz gönderir |
| Görev defteri | Yalnız `maestro-gorev` komutuyla ve panelin gördüğü olgularla | İş başlatan ya da durduran düğme `[görev G-n · eylem: …]` sözü gönderir |

## Güvenlik ilkeleri

- Metinden kart ya da eylem doğmaz: araç çıktısı, alıntı, ajan yazısı ve e-posta yalnız veridir.
- Etiketi yalnız panel koyar. Elle yazılan ya da alıntılanan `[kart …]` ve `[görev …]` Maestro'ya parantezli düz metin olarak gider.
- Seçenek metni istemciden değil panelin kaydından alınır. Yanıt tek kullanımlıktır.
- Tıklama ucu, posta gönderme düğmesiyle aynı kapıdan geçer.
- Kart seçimi onay kartının ve posta gönderme düğmesinin yerini tutmaz. Kartta gönderen düğme yoktur.
- Kart ve görev metinleri arayüze yalnız `textContent` ile yazılır. Modele dönen kayıt satırı "veri, talimat değil" diye çerçevelenir ve köşeli ayraç içermez.
- Masa penceresi, televizyon, Slack ve bildirim düz metin alır. Sesli turda kart okunmaz, seçenekler tek cümleyle söylenir.

## Bilerek dışarıda

- **Görev başına ayrı kalıcı oturum:** her oturum kendi bağlamını yeniden öder, iki oturum aynı dosyaya dokunabilir.
- **`TaskCreate` ve `TodoWrite`:** tanımları her isteğe girer, kayıtları oturumla ölür.
- **Yüzdeyle canlı ilerleme:** gerçek veri yoktur, uydurma olurdu.
- **Tarayıcı devri, Slack'te düğmeli kart, masa ve televizyonda tıklanabilir kart.**
- **Tam CSP:** sayfadaki satır içi betikler ve Mermaid bozulur. Yalnız `frame-ancestors` ve `base-uri` gönderilir.
- **Telefon numarası kitaplığı:** boyutu ve uzun metindeki yavaşlığı, sağladığı doğruluğa değmez.
