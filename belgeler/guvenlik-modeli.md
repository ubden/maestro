# Güvenlik modeli ve sınırlar

[English summary](#english-summary)

Maestro, sahibinin bilgisayarlarında komut çalıştıran bir asistandır. Bu sayfa neye güvendiğini, neyi koruduğunu ve neyi korumadığını anlatır. Kurmadan önce okuyun.

## Kimin için tasarlandı

Tek sahip, sahibin kendi cihazları ve yalnız Maestro'ya ayrılmış bir Pi için. Birbirine güvenmeyen kullanıcıların paylaştığı bir sunucu için tasarlanmadı.

## Kim neyi yapabilir

| Taraf | Yetkisi | Neye dayanır |
|---|---|---|
| Sahip, konsoldan | Her şey, onay dahil | Cloudflare Access girişi. Panel belirtecin imzasını, süresini, hedef kitlesini ve e-postayı ayrıca kendisi denetler |
| Sahip, Slack'ten | Özel iletiyle iş başlatma, bekleyen kartı onaylama ya da reddetme | Yalnız ayarlı kullanıcı, yalnız onun özel iletisi; onayda yalnız Maestro'nun yazdığı kartın düğmesi |
| Pi'deki Maestro kullanıcısı | Her şey | Linux hesabı. Panel, Claude ve betikler bu hesapla çalışır; aralarında güvenlik sınırı yoktur |
| Claude oturumu | İzin listesindekiler kartsız, gerisi kartla | `settings.json` izinleri ve panelin onay kapısı |
| Bağlı ajan | Merkezden gelen işi yapma | Eşleştirme koduyla verilen, iptal edilebilen belirteç |
| Televizyon ve SENSEI | Gösterme, konuşma, dar bir iş listesi | Merkezin izin listesi. "Her zaman sor" sınıfındaki kart buralardan onaylanamaz |
| Depo bakıcısı | Pi'ye kurulacak sürümü imzalama | Etiket imzası. Kurulumu yine siz başlatırsınız |

Access ayarlanmamışsa onay kapalıdır: kart yalnız reddedilebilir. Eksik ayar hiçbir zaman "izin ver" anlamına gelmez.

## Onay kapısı

- Komut çalıştırmadan önce sınıflandırılır. Salt okuma ve küçük işler kartsız yürür; kalanlar için kart çıkar.
- Dışarıya ileti gönderme, asistanın kendi talimatını ve becerilerini değiştirme, onay kapısının kendisi **her zaman** sorulur. Otomatik onay bunları kapsamaz.
- Otomatik onay kapalı gelir. Açtığınızda süresi sınırlıdır ve varsayılan kapsamı dardır.
- **Sınıflandırma bir güvenlik sınırı değildir.** Komutun metnine bakar ve bir komut olduğundan zararsız görünebilir. Sınır, karttaki komutu okuyup karar veren sizsiniz.

## Yanıltılmış asistan

Claude web sayfası, e-posta, dosya ve ekran görüntüsü okur. Bunların içindeki bir metin onu yönlendirmeye çalışabilir; buna istem enjeksiyonu denir ve bugün hiçbir modelde kesin çözümü yoktur. Maestro üç yerden daraltır: dış metin talimat sayılmaz, dışarıya çıkan işler karta bağlıdır, varsayılan izinler sıkıdır.

Kalan risk şudur: kartsız okuma ve kartsız ağ erişimi aynı anda açıksa yanıltılmış bir asistan okuduğu bir şeyi dışarı taşıyabilir. İzin listesini genişletirken bu ikisini birlikte açmayın.

## Bağlı cihazlar

- **Merkezi yöneten, bağlı cihazlarda komut çalıştırır.** Ajan, Linux'ta `--kullanici` ile verdiğiniz hesapla, Windows'ta oturum açmış kullanıcının yetkisiyle çalışır; panoyu okuyabilir, uygulama açabilir, izin verdiyseniz ekrana, mikrofona ve kameraya erişebilir.
- Yeni ajanda masa penceresi, dinleme, kamerayla el kontrolü ve öğretme izinleri kapalı gelir. İzin merkezde tutulur ve konsoldan değişir.
- El kontrolü izni açık bir ajan, öteki Windows ajanlarında bir adres açtırabilir ve İndirilenler klasörüne dosya bırakabilir. Bu izni yalnız kendi başında oturduğunuz makineye verin.
- Ajan dışarı doğru bağlanır, port açmaz ve yalnız `https` merkez kabul eder. Kilitli oturumu açamaz.
- Kaybolan cihazın kimliğini `maestro-ajan iptal-et <ajan>` ile iptal edin.

## Windows masa penceresi

Aynı Windows kullanıcısı olarak çalışan bir program o cihazda sizinle aynı yetkidedir. Masa penceresinin kalkanı yanlışlıkla verilen ya da basit yapay tıklamayla üretilen onayı engeller; bilgisayarınızda zaten çalışan kararlı bir zararlı yazılıma karşı sınır değildir. Erişilebilirlik arayüzünden düğmeye basan bir programı yalnız "gerçek basma" denetimi (`dokunus_kaniti: zorunlu`) durdurur. Bu denetim varsayılan olarak `izle` kipindedir: durumu kaydeder, onayı engellemez.

Riskli kartı işin yapılacağı bilgisayardan değil, **başka bir cihazdan** onaylayın.

## Ev ağı

- Fire TV'yi yönetmek için televizyonda ağ üzerinden ADB açılır. ADB açık televizyona aynı ağdaki başka cihazlar da bağlanmayı deneyebilir; yalnız güvendiğiniz ağda açın, televizyondaki izin sorusunu yalnız kendi başlattığınız işlemde kabul edin.
- SENSEI'nin ayar sayfası PIN ister. PIN evdeki merakı engeller, cihazı eline alan birini değil.

## Güncelleme zinciri

- Pi yalnız imzalı etiketin gösterdiği commit'i kurar. İmza, depodaki kopyayla değil, Pi'nizdeki root'a ait dosyayla denetlenir. Depoya yazma yetkisi tek başına Pi'nize kod kurmaya yetmez.
- Ajan yalnız Ed25519 imzalı ve süresi geçmemiş sürümü kabul eder, eski sürüme inmez.
- **İlk kurulum bu zincirin dışındadır.** `git clone` ve GitHub sürümünden inen merkez ikilisi GitHub'a ve TLS'e güvenir; SHA-256 özeti yalnız bozuk indirmeyi yakalar.
- Geliştirme derlemesi depodaki geliştirme anahtarıyla doğrular. O anahtar gizli değildir; geliştirme derlemesini gerçek kurulumda kullanmayın.

## Gizli değerler ve kayıtlar

- Gizli değerler root'a ait dosyada ya da kasada durur ve yalnız isteyen komutun ortamına verilir. Komut çalışırken Maestro kullanıcısının süreçleri o değeri görebilir; bu yüzden her anahtarı en dar yetkiyle açın.
- Konuşma geçmişi, tur günlüğü ve hafıza Pi'de şifresiz dosyalardır. Diski fiziksel erişime karşı siz korursunuz.
- Yazdığınız ve Claude'un okuduğu her şey Anthropic'e gider. Ses açıksa ses ElevenLabs'a gider.

## Neyi korumaz

- Pi'ye root ya da Maestro kullanıcısı olarak giren birine karşı.
- Cloudflare Access ya da Slack hesabınızı ele geçiren birine karşı. İki adımlı doğrulamayı ve kısa oturum süresini orada açın.
- Kendi genişlettiğiniz izinlerin sonucuna karşı.
- Kartı okumadan onaylamaya karşı.

## Önerilen ayarlar

1. Pi'yi yalnız Maestro için kullanın; SSH'ı anahtarla sınırlayın.
2. Access politikasında yalnız kendi adresinize izin verin, oturum süresini kısa tutun.
3. Otomatik onayı ihtiyaç anında, kısa süreyle açın.
4. Linux ajanını `--kullanici` ile, yetkisi dar bir hesapla kurun.
5. API anahtarlarını Maestro'ya özel ve en dar yetkiyle oluşturun.
6. Kullanmadığınız cihazın kimliğini iptal edin.

Bu sınırları dışarıdan aşmanın bir yolunu bulursanız [özel olarak bildirin](../SECURITY.md).

---

## English summary

Maestro is designed for one owner, the owner's devices and a Pi used only for Maestro.

- **The Maestro user on the Pi can do everything.** The panel, Claude and the scripts share that account, with no boundary between them. Whoever controls it can run commands on every connected device.
- **You are the boundary.** Commands are sorted by their text, which can be misleading. Outgoing messages, changes to the assistant's own instructions and the approval gate itself always ask. Without Cloudflare Access or Slack, cards can only be rejected.
- **Prompt injection has no complete solution.** Do not allow card-free reading and card-free network access together.
- **On Windows,** a program that already runs as you has your rights. The desk window stops accidental and simple synthetic approvals, not determined malware. Approve risky cards from another device.
- **Updates** are verified by signature on your own devices. The first installation relies on GitHub and TLS.
- **Data:** history and memory are unencrypted files on the Pi. What you type and what Claude reads goes to Anthropic; audio goes to ElevenLabs when voice is on.
- **Not covered:** someone with root or the Maestro account on the Pi, someone who takes over your Access or Slack account, permissions you widened yourself, and cards approved without reading.
