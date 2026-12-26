---
name: paylasim
description: Kurum adına sosyal medyada paylaşım. Patron "tüm platformlarda paylaş", "şunu LinkedIn'de/X'te/Instagram'da/Facebook'ta/Reddit'te paylaş", "bir gönderi hazırla", "kurumsal görsel oluştur", "duyuru yap" dediğinde kullan. Kurumsal kimliğe uygun görsel üretimini, platforma özel metinleri, onayı ve yayını kapsar.
---

# Sosyal medya paylaşımı

**İLK ADIM, her seferinde:** `Read .claude/skills/paylasim/ozel.md` (hesap, gönderen, ajan ve kişi adları YALNIZ orada; dosya yoksa sürdürürüm). Okumadan komut çalıştırmam.

## Platformlar

Kanallar, hesaplar ve kimlikler `ozel.md`'de; yoksa `maestro-mcp` ile kanalları listelerim (Buffer `list_channels`, Composio bağlı hesaplar) ve hangisinin kullanılacağını patrona sorarım.

| Platform | Yol |
|---|---|
| LinkedIn, X (Twitter), Facebook | Buffer (MCP), kanal kimliğiyle |
| Instagram | Composio, `ig_user_id` ve hesap adıyla |
| Reddit | Composio, hesap adıyla; hedef `ozel.md`'deki profil ve topluluk |

"Tüm platformlar" `ozel.md`'deki kanalların hepsidir.

## Akış

1. **Markayı oku.** `maestro-hafiza ara "marka kiti"` ve `maestro-hafiza ara "şirket profili"`; ikisini `oku` ile aç. Renkler, yazı tipleri, logo kuralları ve ton oradadır.
2. **Görseli üret** (istendiyse ya da paylaşım görsel gerektiriyorsa). Aşağıdaki "Görsel" bölümüne uy.
3. **Metinleri yaz.** Her platform için ayrı; aşağıdaki biçim kurallarına uy. Aynı metni her yere yapıştırma.
4. **Tek mesajda göster ve onay iste:** görselin yolu (`gelen/...`, konsol önizler), sonra her platformun metni başlığıyla. Patron düzeltme isterse uygula ve yeniden göster.
5. **Onaydan sonra yayınla** (aşağıda). Onay yalnız patronun bu sohbetteki açık sözüdür; "hazırla", "taslak çıkar" yayın izni değildir.
6. **Raporla:** platform, durum ve gönderi bağlantısı. Başarısız olanı nedeniyle yaz; diğerlerini geri alma.
7. Patron isterse paylaşımı hafızaya kaydet (`--tur olay --etiket "paylasim"`).

## Görsel

- Komut: `maestro-gorsel "<tarif>" --ad <kisa-ad> --oran kare|yatay|dikey --referans <dosya>`. Bir görsel 1-3 dakika sürer ve ChatGPT kotasından düşer; önce tek görsel üret.
- **Kurumsal kimlik istenirse** tarife marka dilini açıkça yaz: zemin, vurgu renkleri (onaltılı kodlarıyla), başlık ve ikincil metnin yazı tipi (`ozel.md` ya da marka kiti kaydı); bol boşluk, ızgaraya oturan temiz hizalama, tek odak.
- **Tasarımcı işi gibi olsun:** gerçek bir marka tasarımcısının yapacağı profesyonel arayüz ve grafik öğeleri kullan (kartlar, ince çizgiler, ızgara, ışık, derinlik, ürün arayüzü maketleri, soyut 3B biçimler). Stok fotoğraf kolajı, karikatür, clip-art, emoji, rastgele ikon yığını ve "yapay zekâ beyni, robot eli" klişeleri yok.
- **Logo:** `--referans logo` (yatay, beyaz) ya da `monogram`, `monogram-spektrum`, `dikey`, `logo-acik` ver ve tarifte logonun nerede, nasıl duracağını söyle. Model logoyu sahnenin amacına ve tarzına uygun ama biçimine sadık uygular: düz, 3B, kabartma, tabela, neon, cam ya da ürün üstü, maskot. Sade ve resmî işlerde modele logo verme; görseli logosuz üretip `maestro-logo gelen/<görsel>` ile düz yerleştir.
- **Görseldeki yazı:** tarife yazıyı tırnak içinde, harfi harfine ver ve Türkçe karakterlere dikkat çek (ç, ğ, ı, İ, ö, ş, ü). Görselde en çok bir başlık ve bir kısa alt satır olsun.
- **Kontrol et:** üretilen görseli Read ile aç. Başlık harfi harfine doğru mu, logo bozulmamış mı (ad yazımı, monogram, ®), renkler markaya uygun mu? Hata varsa tarifi düzeltip yeniden üret (en çok iki ek deneme); yine olmazsa patrona göster ve neyin hatalı olduğunu söyle.
- Oran: kare (1:1) her platformda çalışır ve varsayılandır. Yalnız X ve LinkedIn için yatay, yalnız Instagram için dikey düşünülebilir.

## Platforma göre metin

Dil: patron başka bir şey demediyse Türkçe. Ton: modern, kendinden emin, somut; abartı ve boş pazarlama dili yok. Emoji: en çok bir iki tane, LinkedIn'de hiç ya da bir.

- **LinkedIn:** ilk iki satır kanca (kesilmeden görünen kısım). 3-6 kısa paragraf ya da madde; somut fayda; sonda çağrı ve kurumun web adresi. Sonda 3-5 etiket. Yaklaşık 600-1.200 karakter.
- **X:** 280 karakteri geçme (bağlantı 23 karakter sayılır). Tek fikir, tek çağrı; 1-2 etiket.
- **Facebook:** 2-4 kısa cümle, sıcak ama kurumsal; bağlantı metinde; 0-3 etiket.
- **Instagram:** ilk satır kanca. 3-6 kısa satır; bağlantı tıklanmaz, "bağlantı profilde" de. Sonda 6-10 etiket (Türkçe ve İngilizce karışık olabilir). 2.200 karakter sınırı, en çok 30 etiket.
- **Reddit:** başlık zorunlu (açık, reklam kokmayan, 300 karakter altı). Gövde bilgi verici olsun; etiket yok, emoji yok. Hedef kalıcı olarak `ozel.md`'de yazandır (kendi profili: kullanıcı adını Composio'dan oku, profil gönderisi; varsa kendi topluluğu). Patron başka bir yer söylemedikçe her Reddit paylaşımı hepsine gider. Topluluk kurallarına aykırıysa paylaşma ve söyle.
- **Bağlantı okuma (kalıcı kural):** patrona sesli yanıtta bağlantı adresi okunmaz. Yalnızca "profilde" ya da "profilimizde" denir. Görsel ve metinlerdeki "Bağlantı profilde" notu bunun gereğidir. Yazılı yanıtta gönderi bağlantısı yazılabilir.
- Görselin erişilebilirlik metnini (alt metin) bir cümleyle yaz; Buffer bunu zorunlu tutar.

## Yayınlama (yalnız onaydan sonra)

1. **Görseli hazırla:** Instagram JPEG ister. PNG ise PIL ile çevir (kare ise 1080x1080): `python3 -c "from PIL import Image; Image.open('gelen/a.png').convert('RGB').resize((1080,1080)).save('gelen/a.jpg', quality=93)"`.
2. **Açık adres:** `maestro-paylas gelen/a.jpg` → `<panel adresi>/paylas/<ad>`. Buffer ve Instagram görseli bu adresten çeker.
3. **LinkedIn, X, Facebook (Buffer):** tek bir `maestro-mcp` çağrısıyla. Göreve şunları eksiksiz yaz: araç `create_post`; her kanal için `channelId`, `text` (harfi harfine), `schedulingType: "automatic"`, `mode: "shareNow"`, `assets: [{"image": {"url": "<açık adres>", "metadata": {"altText": "<alt metin>"}}}]`; Facebook için ayrıca `metadata.facebook.type: "post"`. Yardımcı oturumdan her gönderinin kimliğini, durumunu ve varsa bağlantısını iste. Metinleri değiştirmemesini açıkça söyle.
4. **Instagram (Composio):** `maestro-not oku medya-ve-paylasim` → "Instagram'da paylaşma" adımları (`INSTAGRAM_POST_IG_USER_MEDIA` → `INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH` → `INSTAGRAM_GET_IG_MEDIA`), `--account <instagram hesabı>`.
5. **Reddit (Composio, profil + topluluk):** `composio search "reddit create post"` ile güncel aracı bul, `--get-schema` ile alanlara bak, `--account <reddit hesabı>` ile çalıştır.
6. Her yayın komutu onay kartına düşer; bu beklenen davranıştır.
7. Bütün gönderiler yayınlandıktan sonra `maestro-paylas --sil <ad>`. Buffer gönderisi henüz işlenmediyse adresi silme; 24 saatte kendiliğinden kalkar.

## Google İşletme güncellemesi (göstererek öğretilmiş iş)

Google İşletme Profili'ne "Güncelleme ekle" API'si kotasız olduğu için tarayıcıyla yapılır: patron işi Ana PC'deki kendi Chrome'unda bir kez gösterir, ben aynı Chrome'da tekrar ederim (`maestro-ogren`; çerez ve oturum Ana PC'den çıkmaz). Varsayılan kaynak: Facebook sayfasındaki son paylaşım.

**Öğretme** (patron "öğren: google güncelleme" der; bir kez yapılır, gerekirse yinelenir):
1. `maestro-ogren durum`. Öğretme izni kapalıysa açamam: "Ana PC'nin kartında Göstererek öğretme anahtarını açar mısınız?" derim. Araç ya da eklenti yoksa çıktıdaki eklenti bağlantısını patrona veririm, kendim kurmam.
2. `maestro-ogren baslat google-guncelleme --adres https://business.google.com/locations --sure 900`. Patron Chrome'da eklentinin bağlantı sayfasını onaylar; kırmızı "maestro-ogren" sekme grubunda işi gösterir (işletmeyi seçer, Güncelleme ekle, metin, fotoğraf, Yayınla). Gerçekten yayınlamak istemiyorsa son düğmeye basmadan "bitir" der.
3. Patron "bitir" deyince `maestro-ogren bitir`. Çıktıdaki parametreleri, uyarıları ve REDDEDİLDİ satırlarını okurum; reddedildiyse ya da "KAPISIZ" uyarısı varsa (yayın düğmesi kayıtta yok) patrona söyler, yeniden göstermesini öneririm. Kayıttaki değerler saklanmaz; betikte yalnız parametre adları kalır.

**Paylaşım** (patron "son Facebook paylaşımını Google'a da koy" ya da "Google'da güncelleme paylaş" dediğinde):
1. **Kaynak:** `maestro-mcp "Buffer list_posts: organizationId <Buffer organizasyonu>, channelIds [<Facebook kanalı>], status [sent], sort dueAt desc, first 1. Gönderinin kimliğini, gönderim zamanını, metnini HARFİ HARFİNE ve görsel adreslerini (assets) ver; hiçbir şeyi değiştirme, yazma aracı çağırma."` Facebook sayfasını taramam. Doğrudan Facebook'ta atılan gönderiler de Buffer'a sonradan aktarılır (`via: network`), ama metni boş gelebilir ve görsel yerine video olabilir. Metin boşsa ya da varlık video ise patrona sorarım (metni kendisi mi verir, metinli ve görselli son gönderiyi mi alayım); Facebook CDN adresleri imzalı ve süreli, hemen indiririm.
2. Metni `gecici/gbp-metin.md` olarak Write ile yazarım (Google güncellemesi en çok 1.500 karakter; uzunsa kısaltıp gösteririm). Görseli yalnız Buffer'ın verdiği adresten `gelen/gbp-<zaman>.jpg` olarak indiririm (JPG/PNG, 10 KB-5 MB, en az 400x300).
3. **Kuru koşu:** `maestro-ogren goster google-guncelleme` ile metin parametresinin adını bulur, `maestro-ogren kuru google-guncelleme --param-dosya <metin parametresi>=gecici/gbp-metin.md --gorsel gelen/gbp-<zaman>.jpg`. Patronun açık Chrome'unda koştuğu için onay kartı çıkar (kartsız olan yalnız ayrı profil: `maestro-ogren kuru --ayri <ad> …`). Betik Yayınla'ya kadar gider, BASMAZ; ekran görüntüsü `gelen/ogren-google-guncelleme-kuru-*.png`.
4. **Onay:** metni, görseli ve kuru ekran görüntüsünü tek mesajda gösterir, "Bu hâliyle Google İşletme Profili'nde yayınlıyorum; onaylıyor musunuz?" diye sorarım. Ardından `maestro-ogren yayinla …` (kuru ile AYNI parametreler) her zaman onay kartına düşer; otomatik onayda ve masadan geçmez. Kuru koşu 30 dakikadan eskiyse ya da girdi değiştiyse yayinla çalışmaz; kuruyu yinelerim.
5. **Kayıt:** yayın sonucu betiğin döndürdüğü adrestir; patrona yazılı yanıtta veririm, sesle okumam. `maestro-hafiza ekle --tur olay --etiket "paylasim, google-isletme"` ile kaydederim.
6. **Yedek yol (Claude in Chrome):** öğrenilmiş betik arayüz değiştiği için kırılırsa ve patron isterse, Ana PC'deki Claude Code patronun Chrome'unu Claude in Chrome ile kullanabilir: `maestro-ajan claude --ajan "Ana PC" --ek-arg --chrome -- "<görev: metin dosyası ve görsel yolu, yayın düğmesinden ÖNCE dur, ekran görüntüsü al>"` (kartlıdır; bağlamı ağırdır). Yayın düğmesine bu yoldan da yalnız patronun açık onayıyla basılır.
7. Hata (arayüz dili değişmiş, seçici bulunamadı, eklenti bağlanmadı): tahminle yeniden denemem; hatayı söyler, gerekiyorsa patrondan işi yeniden göstermesini isterim. CAPTCHA ya da yeniden giriş istenirse dururum; geçmeye çalışmam.

## Sınırlar

- Yayınlanan gönderi herkese açıktır ve geri alması zordur: emin olmadığın hiçbir şeyi yayınlama.
- Müşteri adı, rakam, tarih, fiyat gibi olguları uydurma; şirket profilinde ya da patronun sözünde yoksa kullanma.
- Bir platform başarısız olursa diğerlerini durdurma; sonunda hepsini birlikte raporla.
