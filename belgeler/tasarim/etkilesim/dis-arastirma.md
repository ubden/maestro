# Sohbette etkileşimli ve proaktif arayüz: dış araştırma

Kaynaklar Aralık 2026'da okundu ve köşeli ayraçla anılır ([D1] gibi); tam URL listesi en sondadır. "Doğrulanamadı" yazan yerler resmî kaynakta bulunamadı.

## Özet

1. İki ürün de var. "Claude Duet" Anthropic'in ayrı uygulaması: 21.10.2026'da araştırma önizlemesi, 10.12.2026'da genel kullanım [D1]. "ChatGPT Dot" diye anılan ürün OpenAI'nin "dots" ürünü: 29.09.2026'da duyuruldu, ChatGPT içinde "your dot" diye geçer [O1].
2. İkisinin ortak kalıbı şu: tek bir süregiden konuşma, yanında ayrı bir Görevler / Activity görünümü. Görev durumları "incelemeye hazır", "girdi bekliyor", "önerilen", "duraklatıldı" gibi. Sabah özeti var. Okuma ve taslak hazırlama serbest, gönderme ve ödeme onaya bağlı, bazı işler onayla bile yasak. Tarayıcıyı devralma ve gizli oturum açma isteği de var [D1][D3][O2][O3].
3. Açık standartlar iki aileye ayrılıyor. Birinci aile HTML'i yalıtılmış çerçevede (sandbox iframe) çalıştırır: MCP Apps, OpenAI Apps SDK. İkinci aile bildirimsel JSON ile izinli bileşen kataloğu kullanır: A2UI, ChatKit widget'ları, Adaptive Cards, Slack Block Kit. AG-UI ise bunları taşıyan olay akışı protokolü [M1][A2][G1].
4. React kullanmayan küçük vanilya-JS konsol için en iyi ödünç malzeme şunlar:
   - A2UI / ChatKit tarzı küçük bir izinli katalog;
   - "eylem olayı sunucuya gider" modeli (ChatKit `action`);
   - AG-UI'nin olay adları ve "interrupt / resume" kavramı.
   iframe gerekmez [A1][C1][G1].
5. Claude Agent SDK iki kartı zaten hazır veriyor: `AskUserQuestion` (1–4 soru, 2–4 seçenek) ve `canUseTool` onayı. Görev araçları (`TaskCreate` / `TaskUpdate`) ise yeni modellerde varsayılan olarak kapalı; açmak gerekir [K1][K2].
6. Kartı araç çağrısıyla üretmek, metne gömülü bloktan daha sağlam: şema doğrulanır, sesli çıktıda kolayca atlanır, onay akışına bağlanır. Metne gömülü blok yalnız salt gösterim için uygun [K3][A1][V1].
7. Telefon, e-posta, URL ve komut eylemleri istemcide, sıfır token ile çıkarılmalı. Eylemin kendisi her durumda sunucudan geçmeli. Yanlış pozitifi azaltmak için libphonenumber'ın `VALID` / `STRICT_GROUPING` düzeyleri var [E4][E5].
8. Model düğme önerebilir, ama düğmenin anlamını sunucu belirlemeli. Önlemler: izinli eylem türleri, sunucuda yeniden doğrulama, imzalı ya da tek kullanımlık onay (AI SDK bunu yapıyor) [V1][W1][W4][W5].
9. Kod bloğu için sözdizimi vurgulama boyutları (gzip): Prism çekirdeği yaklaşık 2 KB, highlight.js "common" yaklaşık 41 KB, Shiki web paketi yaklaşık 695 KB. Küçük konsol için Prism ya da vurgulamasız blok + kopyala düğmesi yeterli [H1][H2][H3].

---

## 1. İki ürün: Claude Duet ve OpenAI dots

### 1.1 Claude Duet (Anthropic)
- **Nedir:** Ayrı bir uygulama: iOS, Android, Mac ve claude.ai/duet. Varsayılan model Opus 5.5. Kullanıcının Claude hafızasını, becerilerini ve bağlayıcılarını devralır [D1][D2][D3].
- **Proaktiflik:**
  - Her sabah kısa bir özet gönderir.
  - Bağlı uygulamaları "birkaç saatte bir" kontrol eder. Sürekli kontrol etmeme gerekçesi plan kotasını hızla tüketmemek.
  - Kullanıcı hangi konuda ve ne sıklıkla haber almak istediğini söyleyebilir [D1].
- **Arayüz öğeleri:**
  - Üstte "Chat / Tasks / Make" sekmeleri [D2]. Bu öğeler ürün sayfasındaki canlandırmada görülüyor.
  - Görevler grupları: "Ready for review", "Needs input · Send the reply as drafted?", "Suggested" (bir "Start" düğmesiyle) ve "Add a task…" alanı [D2].
  - Sohbet içinde "Start / Hide" düğmeli eylem kartları [D2].
  - Konu kanalları: "Everything", "Meeting prep", "New channel" [D2].
  - "Computers" bölümü: bağlı bilgisayar ve "Claude's own computer · Always on" [D2].
- **Görevler sekmesinin işleyişi [D3]:**
  - Kullanıcıyla paylaşılan bir yapılacaklar listesi: etkin işler, sonraya saklananlar, geçmiş.
  - Girdi bekleyen görev vurgulanır.
  - Önerilen bir görev kabul edilince iş hemen başlar.
  - Görev bitince ya da karar gerekince ana konuşmaya ileti düşer.
  - Bitmiş dosyalar "Make" sekmesinde durur.
- **Arka planda çalışma:**
  - Kendi bulut sanal makinesi ve tarayıcısı vardır. İş bitince ya da inceleme gerekince bildirim gelir.
  - Kullanıcı tarayıcıyı izleyebilir ve istediği an devralabilir [D1][D3].
- **Onay modeli:**
  - Okuma, arama ve taslak hazırlama sormadan yapılır.
  - E-posta gönderme ve satın alma gibi önemli işlerde sorar. Ama zamanlanmış görevlerde her zaman sormaz.
  - Menkul kıymet alım satımı ve hesaplar arası para aktarımı onayla bile yapılamaz.
  - Eylemleri Claude Code'un "auto mode" sınıflandırıcısı onaylar.
  - Ayrı bir hassas bilgi sınıflandırıcısı kart numarası ve kimlik numarası paylaşımını reddeder.
  - Satın almada önce ürün onaylanır, sonra Link harcamayı ayrıca onaylatır. Ödeme tek kullanımlık sanal kartla yapılır [D1][D2][D3].
- **Erişim:** Pro, Max, Ultra ve Team planlarında var. AEA, Birleşik Krallık ve İsviçre'de yok (Türkiye'deki durumu ayrıca bakılmadı) [D1].

### 1.2 OpenAI dots ("ChatGPT Dot")
- **Nedir:**
  - Her kullanıcının adlandırıp görünümünü seçtiği, sürekli açık bir ajan; tanıtıcısı `@ad-dot` biçiminde.
  - GPT-6 Astra üzerinde çalışır; 3.11.2026'dan beri GPT-6.1 Terra'yı da kullanır.
  - Kendi bulut bilgisayarı ve tarayıcısı var. 4.000'den fazla uygulamaya bağlanabilir.
  - Kullanıcı ona ChatGPT, Slack ve Teams'ten yazabilir ya da sesli arama yapabilir [O1][O2].
- **Arayüz öğeleri:**
  - **Activity görünümü:** Görevin ilerlemesi, dosyaları ve sonuçları burada. Ajan bir karar, uygulama bağlantısı, oturum açma ya da onay bekliyorsa istek açılıp yanıtlanır [O3].
  - **Scheduled görünümü:** Yinelenen işler burada yönetilir [O3].
  - **Ayrı konuşmalar:** Bulutta başlatılan işler masaüstü, web ve mobilde ayrı konuşma olarak görünür [O2].
  - **Bilgisayarı devralma:** "Take over" ile alınır, "Return control" ile geri verilir [O2].
  - **Oturum açma isteği kartı:**
    - "Take over to sign in / Not now / Sign in" düğmeleri ve isteğe bağlı "Save to Passwords" seçeneği var.
    - Kullanıcı adı ve parola özel bir formla girilir, konuşmanın dışında doğrudan tarayıcıya gider [O2].
- **Durdurma:** Üç ayrı işlem var [O3]:
  - "Pause" yalnız ana görevi durdurur.
  - Alt görevler Activity'den tek tek durdurulur.
  - Zamanlanmış işler Scheduled'dan iptal edilir.
  - Durdurmak, tamamlanmış eylemleri geri almaz.
- **Onay modeli:**
  - Hesaplara etki eden ya da bilgi paylaşan her eylemi önce "auto-review" denetler. Sonuç üç türlüdür: ajan devam eder, onay ister ya da adımı kullanıcıya bırakır. Örneğin parolayı her zaman kullanıcı kendisi değiştirir.
  - Kullanıcının tanımlayabildiği dört kural türü var: sormadan yap / ben deyince yap / önce sor / bana devret.
  - "Taslak hazırla" talimatı gönderme izni vermez.
  - Kendiliğinden yaptığı "proaktif araştırma" yalnız okuma araçlarıyla yapılır.
  - Ödemeler biyometrik onay ister [O1][O3].

### 1.3 Ürün ekranlarıyla benzerlik
| Ekrandaki öğe | En yakın resmî karşılık | Kesinlik |
|---|---|---|
| Görevler paneli, "Durduruldu", "Sohbeti aç", "X bağlantısı bekleniyor" | dots Activity: "app connection" bekleme, Pause, ayrı konuşma [O2][O3]; Duet Tasks [D3] | Benzer; birebir doğrulanamadı |
| Seçim kartı ve "tarayıcıda oturum açmayı tamamla" | dots oturum açma isteği / Take over [O2]; Agent SDK `AskUserQuestion` [K1] | Benzer |
| E-posta taslağı kartı, "Gönder" | Duet: "Needs input · Send the reply as drafted?" [D2]; e-posta taslağını hazırlayıp inceletme [D2] | "Kısalt" / "Üslubuma uyarla" çipleri doğrulanamadı |
| Çok ajanlı ilerleme kartı | dots: paralel arka plan ajanları [O2]; Duet: "Coordinate all your Claude work" [D2] | Kart biçimi doğrulanamadı |

---

## 2. Sohbette üretken arayüz: açık protokoller ve kalıplar

| Ad | Veri biçimi | Öğeler | Etkileşim nasıl döner | Güvenlik | Lisans |
|---|---|---|---|---|---|
| MCP Apps (SEP-1865) | `ui://` kaynağı, `text/html;profile=mcp-app` | Serbest HTML/JS | postMessage üzerinden JSON-RPC: araç çağrısı, ileti gönderme, model bağlamını güncelleme | Yalıtılmış iframe, önceden bildirilen şablon, kayda geçirilebilir iletiler, kullanıcı onayı, CSP varsayılanı dışa kapalı | GitHub "Other" görünüyor; doğrulanamadı [M1][M2] |
| MCP-UI | MCP Apps'in öncülü; uyumluluk katmanı var | - | - | - | Apache-2.0 [M3] |
| OpenAI Apps SDK | MCP aracı + widget; `window.openai` köprüsü | Serbest bileşen | `callTool`, `sendFollowUpMessage`, `setWidgetState` | Konuşma kaydına yalnız `structuredContent` / `content` girer | - [P1] |
| ChatKit widget'ları | JSON widget ağacı | Card, ListView, Form, Button, Text, Select… | `ActionConfig {type, payload, handler}` sunucunun `action` yöntemine ya da istemciye gider | "Eylemleri ve yüklerini güvenilmez veri say" | chatkit-js Apache-2.0 [C1][C2][C3] |
| AG-UI | Tek bir JSON olay akışı | Görsel bileşen tanımlamaz; Run / Step / Text / ToolCall / State / Activity / Subagent olayları | Ön yüz araçları; `RunFinished` içinde `outcome: interrupt` gelir, sürdürme yeni bir koşuda `resume` ile yapılır | Protokol düzeyinde | MIT [G1][G2] |
| A2UI (Google) | Bildirimsel JSON mesajları; isteğe bağlı kısa DSL | Katalogdaki bileşenler (Card, Button, TextField…) ve uygulamaya özel bileşenler | `action` mesajı `{name, surfaceId, sourceComponentId, context}` taşır; yerel durum ajana gitmez | Kod değil veri; katalog dışı bileşen çizilmez | Apache-2.0 [A1][A2][A3] |
| Vercel AI SDK | Türlü araç parçaları (`tool-<ad>`) | Parça durumları: input-streaming, output-available, approval-requested, output-denied… | `addToolOutput` / onay yanıtı; ardından otomatik yeniden gönderim | Onaylar imzalanabilir (`experimental_toolApprovalSecret`) | GitHub "Other"; doğrulanamadı [V1][V2] |
| Adaptive Cards | JSON kart şeması | `Input.ChoiceSet`, metin, `Action.Execute`… | `Action.Execute` bota gider; bot metin ya da yeni kart döndürür | Bildirimsel | MIT [AC1][AC2] |
| Slack Block Kit | JSON blokları | Düğme, menü, metin girişi; onay penceresi nesnesi | `block_actions` yükü uygulamaya gider; ayrıca ileti kısayolları var | Onay penceresi (title / text / confirm / deny) | - [S1][S2][S3] |
| assistant-ui | React bileşenleri | Sohbet arayüzü | - | - | MIT; React gerektirir [AU] |

**Önemli ayrıntılar:**
- **MCP Apps:**
  - Araç tanımındaki `_meta.ui.resourceUri` alanı bir arayüz kaynağını gösterir. Host bu kaynağı çeker ve yalıtılmış iframe'de çizer [M1].
  - Bir araç yalnız arayüze açık tutulabilir (`visibility: ["app"]`). Böyle bir araç modelin araç listesinde görünmez [M2].
  - Claude, ChatGPT, Goose ve VS Code (Insiders) destekliyor [M1].
- **A2UI:**
  - Bileşen listesi düz ve ID'lidir. Bu yüzden model arayüzü parça parça ve akış hâlinde üretebilir.
  - Arayüz yapısı ile veri ayrıdır: `updateComponents` ve `updateDataModel` [A1][A2].
  - Model çıktısında `<a2ui>…</a2ui>` arasında kısa bir DSL kullanılır. Sunucudaki derleyici bu çıktıyı akarken katalogla doğrular [A1].
- **ChatKit:**
  - Form içindeki alanların değerleri eylem yükünün içine eklenir.
  - Sunucu, kullanıcının ne yaptığını modele göstermek için gizli bir bağlam ögesi ekleyebilir (`HiddenContextItem`).
  - Yükleme gösterimi ayarlanabilir: düğümün kendisi, tüm kart ya da hiçbiri [C1].

**Küçük vanilya-JS konsol için ne ödünç alınır?** (Bu bölüm kaynaklardan çıkarılmış önerimdir.)
- A2UI'nin "katalog + JSON şema + düz bileşen listesi + `action` mesajı" fikri ve ChatKit'in `ActionConfig {type, payload}` şeması alınabilir. Her ikisi de React'sız, 8–12 bileşenlik bir işleyiciyle uygulanabilir.
- AG-UI'den olay adları ve interrupt / resume modeli alınabilir; tam protokolü uygulamak gerekmez.
- MCP Apps'i barındırmak (iframe, CSP, JSON-RPC köprüsü) üçüncü taraf MCP sunucularının arayüzünü göstermek için anlamlı. Kendi kartlarımız için gereksiz yük.

---

## 3. Model çıktısından etkileşimli blok üretmenin iki yolu

### (a) Metne gömülü bildirimsel blok (çitli blok ya da özel etiket)
- **Artıları:**
  - Tek geçişte üretilir.
  - Model düzeni serbestçe kurar.
  - Geçmiş yeniden çizilirken blok metnin içinde zaten durur.
  - A2UI bu yolu üretimde kullanıyor: sınır etiketleri, akış sırasında ayrıştırma, katalog doğrulaması ve geçersiz çıktının hemen bildirilmesi [A1].
- **Eksileri:**
  - Akış sırasında blok yarım kalır. Ya kapanış beklenir (arada yer tutucu gösterilir) ya da kısmi ayrıştırma yapılır.
  - JSON bozuk gelebilir. Bu durumda onarım denenir ya da ham kod bloğu gösterilir.
  - JSON çok token harcar. A2UI bu yüzden "kompakt bir çıkarım biçimi" kullanıyor [A1].
  - Sesli çıktıda bu bloklar ayıklanmalı.
  - En önemlisi: istem enjeksiyonuyla modele eylemli blok ürettirilebilir. Bu yüzden eylem anlamı sunucuda çözülmeli (bkz. 6).

### (b) Araç çağrısıyla kart üretme
- **Artıları:**
  - Girdi şemayla doğrulanır.
  - Kart metinden ayrı durur; seslendirmede atlamak kolaydır.
  - Kayıtta `tool_use` ve `tool_result` olarak yapılandırılmış tutulur.
  - Onay ve soru akışına doğrudan bağlanır [K1][V1].
- **Eksileri:** Fazladan bir tur oluşur. Model aracı gereğinden sık kullanabilir.
- **Akışta davranış:**
  - Claude API araç girdisini `input_json_delta` olarak, parça parça JSON dizgesi hâlinde akıtır. Son `tool_use.input` her zaman bir nesnedir [K3].
  - "Fine-grained" akışta sunucu girdiyi doğrulamaz; biriken metin geçersiz JSON olabilir [K4].
  - Uygulama önerisi: kartı `content_block_stop` gelince çizmek, o ana kadar iskelet göstermek.

### Claude Agent SDK'da soru, onay ve görev listesi
- **Ortak giriş noktası:** Araç onayı da `AskUserQuestion` da `canUseTool` geri çağrısını tetikler. Yanıt gelene kadar çalışma durur [K1].
- **Soru biçimi [K1]:**
  - Her soruda `question`, en çok 12 karakterlik bir `header`, 2–4 seçenekten oluşan `options` (`label` + `description`) ve `multiSelect` bulunur.
  - TypeScript'te seçeneklere `preview` (markdown ya da html) eklenebilir. HTML önizlemelerde SDK `<script>`, `<style>` ve `<!DOCTYPE>` kullanımını reddeder.
- **Yanıt biçimi [K1]:**
  - `answers` nesnesi soru metnini seçilen etiketle eşler.
  - "Diğer" seçeneğinde kullanıcının yazdığı metin doğrudan yanıt olur.
  - Kullanıcı kartı kapatıp serbest yazarsa bu metin `response` alanına konur.
- **Sınırlar [K1]:**
  - Alt ajanlarda (subagent) `AskUserQuestion` yok.
  - Bir çağrıda 1–4 soru sorulabilir.
  - Uzun beklemede süreç açık tutulmaz: bunun yerine `PreToolUse` kancası `defer` döndürür, iş kalıcı oturumdan sonra sürdürülür.
  - Dışarı bildirim göndermek için `PermissionRequest` kancası var.
- **Görev listesi [K2]:**
  - `TaskCreate` / `TaskUpdate` (ya da `TodoWrite`) çağrıları akışta `tool_use` blokları olarak görünür.
  - Durumlar: pending → in_progress → completed; silinen görev `deleted` olur.
  - Bu araçlar varsayılan olarak yalnız Opus 4.7, Sonnet 4.6, Haiku 4.5 ve daha eski modellerde açık. Diğer modellerde `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` ya da `allowedTools` ile açılmalı.
  - Arka plan işleri ve alt ajanlar için ayrıca `SDKTaskNotificationMessage` gelir.
- **Üçüncü taraf arayüzler:**
  - AG-UI'nin paket listesinde `@ag-ui/claude-agent-sdk` entegrasyonu var [G2]. Soru ve görev olaylarını nasıl eşlediği doğrulanamadı.
  - Vercel AI SDK araç parçalarını durumlarına göre kart olarak çizer [V1].

---

## 4. Bağlama duyarlı akıllı eylemler

### Platformlar ne yapıyor
- **Apple:** `NSDataDetector` doğal dil metninde tarih, adres, bağlantı, telefon ve ulaşım bilgisi bulur. Her sonuç kendi türüne göre alan taşır: telefon numarası, URL, tarih, saat dilimi [E1].
- **Android Smart Linkify [E2][E3]:**
  - İki sinir ağıyla çalışır. Önce aday varlıklar üretilip puanlanır, çakışanlardan düşük puanlı olan atılır. Sonra ikinci ağ türü belirler: telefon, adres ya da "varlık değil".
  - API her varlık türü için ayrı bir güven puanı verir.
- **libphonenumber [E4][E5]:**
  - `findNumbers` metinde numara arar.
  - Dört katılık düzeyi var: `POSSIBLE` < `VALID` < `STRICT_GROUPING` < `EXACT_GROUPING`. Son ikisi, +1 dışındaki bölgelerde kapsamı düşürebilir.
  - JS uyarlaması `libphonenumber-js` yaklaşık 110 KB ve MIT lisanslı. `findPhoneNumbersInText(text, 'TR')` başlangıç ve bitiş konumlarını döndürür. Çok uzun metinde arayüzü saniyelerce dondurabilir [E4][E6].
- **URL ve e-posta:** `linkifyjs` (MIT) [E7].
- **Slack:** İleti kısayollarıyla bir iletiye eylem eklenebilir [S3].
- **Gmail akıllı çipleri ve Teams ileti eylemleri:** Bu çalışmada okunmadı; doğrulanamadı.

### Maestro için öneri (çıkarım)
- **Telefon ve e-posta:**
  - Algılama istemcide, sıfır tokenla yapılır: kod bloklarının ve bağlantıların dışında, varsayılan ülke TR, düzey `VALID`.
  - Eylem satır içi küçük bir simgedir ya da tıklayınca açılan bir menüdür. "WhatsApp gönder" ya da "e-posta yaz" seçilince taslak kartı açılır, gönderim doğrudan yapılmaz.
- **Kabuk / PowerShell bloğu:**
  - Dil etiketinden (`bash`, `powershell`, `ps1`) tanınır.
  - "Şu cihazda çalıştır" komutu olduğu gibi gösterir, cihaz seçtirir ve sunucuda onay sınıfına göre yürütür.
- **Model ne zaman devreye girer:** Yalnız belirsiz varlıklarda (adres, takip numarası, tarih) ya da "ne yapılsın?" önerisinde. O zaman da öneri bir araç çağrısıyla gelir.
- **Yanlış pozitifi azaltmak:**
  - Sipariş numarası, IBAN ve TC kimlik numarası gibi uzun sayı dizilerini dışla.
  - En kısa uzunluk sınırı koy.
  - Kullanıcının kapattığı önerinin bir daha çıkmasını engelle.

---

## 5. Görev, adım ve ilerleme arayüzü; bildirim yorgunluğu

### Görev ve adım gösterimi
- **Ürün örnekleri:**
  - Duet: incelemeye hazır / girdi bekliyor / önerilen grupları; görev eklenince iş başlar; sonuç ana konuşmaya ileti olarak düşer [D2][D3].
  - dots: Activity'de görev ayrıntısı ve bekleyen istekler; Pause, görev bazında durdurma ve zamanlama iptali ayrı ayrı; bulut işleri ayrı konuşma [O2][O3].
- **Ayrıntı düzeyleri:**
  - AG-UI'de StepStarted / StepFinished olayları adım düzeyini verir [G1].
  - "Activity" olaylarının snapshot / delta yapısı, mesajlar arasındaki ilerlemeyi göstermek için uygun [G1].
  - Alt ajan olayları (SubagentStarted / Finished / Error) çok ajanlı ilerleme kartının veri kaynağı olabilir [G1].
- **İnsan girdisi beklerken:** Koşu `outcome: interrupt` ile biter. Kullanıcı yanıt verince yeni koşu `resume` ile başlar [G1]. Agent SDK'daki karşılığı `canUseTool` beklemesi ya da `defer` [K1].

### Proaktif özet kartı ("günün özeti")
- Duet'in sabah özetinde şunlar var: öncelikler, hızlı kararlar, toplantı hazırlığı. Kartta "Start / Hide" düğmeleri bulunuyor [D2].
- dots'ta güncellemelerin hangi kanala gideceği ayarlanabilir: "rutin ilerleme ChatGPT'de, kararlar Slack'te" [O2].

### Bildirim yorgunluğunu önleme
- **Apple'ın dört kesme düzeyi:**
  - Passive: ekranı yakmaz.
  - Active.
  - Time Sensitive: odak modunu deler.
  - Critical: zil sesini de deler.
  - [N1]
- **Microsoft'un insan–yapay zekâ ilkeleri:** "Hizmeti bağlama göre zamanla" (G3) ve "Kolay reddetmeyi destekle" (G8) [N2].
- **Ürün pratiği [N3]:**
  - Rutin işler özet (digest) olarak toplanır.
  - Belli bir zaman penceresinde bildirim sayısı sınırlanır.
  - Sessiz saatlerde acil olmayanlar bekletilir.
  - Önem katmanları kullanılır; yalnız "kritik" olan sınırları deler.
- **Onay yorgunluğu:** OWASP Agentic 2026 ASI09, "insanı onay isteğine boğmayı" (T10) bir risk sayıyor [W5]. Bu yüzden onay kartları azaltılmalı, düşük riskli işler kural ile önceden izinli olmalı (dots'un dört kural türü gibi) [O3].

---

## 6. Güvenlik ve güven

### Riskler
- **İstem enjeksiyonu:** Okunan bir e-posta ya da web sayfası, modelin sahte bir "Gönder" kartı üretmesine yol açabilir [W1].
- **Etiket ile eylem farkı:** Düğme metni bir şey söylerken altındaki eylem başka bir şey yapabilir.
- **Önizleme ile gönderilen farkı:** Kullanıcının onayladığı içerik ile gerçekte gönderilen içerik ayrışabilir.
- **Tek tıkla geri dönüşsüz eylem.**
- **Markdown ve görsellerin otomatik işlenmesi:**
  - Model ürettiği JS / Markdown tarayıcıda yorumlanırsa XSS oluşur [W2].
  - Markdown görselleri ve bağlantı önizlemeleri otomatik yüklenirse, URL'deki sorgu parametreleriyle konuşma verisi dışarı sızdırılabilir [W3].

### Önlemler ve dayanakları
- **OWASP LLM06 (Excessive Agency) [W4]:**
  - Ajanın erişebildiği eklentileri, işlevleri ve izinleri en aza indir.
  - "Komut çalıştır" gibi açık uçlu araçlar yerine dar kapsamlı araçlar kullan.
  - Eylemi kullanıcının kendi yetki bağlamında çalıştır.
  - Yüksek etkili işlerde insan onayı iste.
- **OWASP LLM01:** Ayrıcalıklı işlemler için insan onayı [W1].
- **OWASP LLM05 ve LLM10:2026:** Çıktıyı kodlayıp temizle. Görsel, bağlantı önizlemesi ve iframe otomatik işlenmesin. Gerekirse yalnız izin listesindeki kaynaklardan ya da bir sunucu vekili üzerinden yüklensin [W2][W3].
- **ASI09:** Çok adımlı onay ve "doğrulanmamış kaynak" gibi güven ipuçları kullan [W5].
- **Çerçevelerin kendi önlemleri:**
  - **ChatKit:** İstemciden gelen eylem ve yüklerini güvenilmez veri say [C1].
  - **AI SDK:** İstemci her turda tüm geçmişi gönderdiği için sahte bir onay uydurabilir. Bu yüzden sunucu, onayı kendisinin verdiğini kriptografik olarak doğrular (`experimental_toolApprovalSecret`) [V1].
  - **MCP Apps:** Arayüzden başlatılan araç çağrıları için kullanıcı onayı istenebilir; yalnız arayüze açık araçlar modele görünmez; ağ erişimi varsayılan olarak kapalıdır [M1][M2].
  - **A2UI:** Ajan kod değil veri gönderir ve yalnız katalogdaki bileşenleri kullanabilir [A2].
  - **Slack:** Riskli düğmelerde ayrı bir onay penceresi var [S1].
- **Ürünler:**
  - **Duet:** Eylemleri bir sınıflandırıcı denetler; bazı eylemler onayla bile yapılamaz; ödeme tek kullanımlık kartla yapılır [D1].
  - **dots:** Her eylem otomatik incelemeden geçer; parola değiştirme gibi işler her zaman kullanıcıya kalır; proaktif araştırma yalnız okuma araçlarıyla yapılır [O1][O3][O4].
  - **Anthropic'in beş ilkesi:** insan denetimi, kullanıcı değerleriyle uyum, güvenli etkileşim, şeffaflık, gizlilik [W6].

### Maestro için ilkeler (çıkarım)
1. **İzinli eylem türleri:** Kart yalnız sunucuda kayıtlı bir eylem türüne işaret eder, örneğin `whatsapp.taslak`. Düğme etiketi eylem türünden türetilir; modelin yazdığı etiket ancak alt yazı olabilir.
2. **Sunucuda yeniden doğrulama:** Tıklamada parametreler sunucuda yeniden doğrulanır: alıcı izin listesi, sahip kuralları, onay sınıfı.
3. **Önizleme gönderilecek şeyin kendisi:** Sunucu yükü özetler (hash) ve imzalar. Kart düzenlenirse yeni imza gerekir.
4. **Tek kullanımlık, süreli belirteç:** Her eylem bir kez ve kısa süre içinde çalıştırılabilir. Bu, çift tıklamayı ve sonradan yeniden oynatmayı önler.
5. **Onay sınıfları:**
   - serbest: okuma ve taslak;
   - tek dokunuş onay: iç kanallar;
   - açık onay ve özet: müşteriye giden ileti, güvenlik duvarı, silme, para;
   - yasak.
6. **Kaynağı işaretleme:** Kartta önerinin kaynağı (dış e-posta, web) ve güven düzeyi gösterilir.

---

## 7. Kod bloğu deneyimi

### Sözdizimi vurgulayıcılar
| Seçenek | Boyut | Lisans |
|---|---|---|
| Prism | Çekirdek ~2 KB (min + gzip); her dil 0,3–0,5 KB; tema ~1 KB [H1] | MIT |
| highlight.js | "common" paketi 39 dil, ~41 KB gzip. Bu rakam eski bir tartışmadan, güncel boyut doğrulanamadı [H2] | BSD-3-Clause |
| Shiki | web paketi 3,8 MB min / 695 KB gzip; full 6,4 MB / 1,2 MB. İnce taneli paket ve JS RegExp motoru daha küçük [H3][H4] | MIT |
| Vurgulamasız | 0 KB; yalnız dil etiketi ve kopyala düğmesi | - |

### Erişilebilirlik
Taşan, kaydırmalı `pre` öğesi klavyeyle odaklanabilmeli: `tabindex="0"` (axe kuralı `scrollable-region-focusable`) [H5].

### Önerilen davranışlar (çıkarım; kaynakla doğrulanmış API ayrıntısı içermez)
- Başlık şeridinde dil etiketi, "Kopyala" düğmesi ("Kopyalandı" geri bildirimi ekran okuyucuya canlı bölgeyle bildirilir), satır kaydırma aç/kapa.
- Uzun çıktı belli bir satır sayısından sonra katlanır ("tümünü göster").
- "Dosyaya kaydet" tarayıcıda indirme olarak yapılır.
- "Çalıştır" yalnız kabuk dilleri için görünür ve 6. bölümdeki onay akışından geçer.
- Akış sırasında kapanmamış blok düz metin olarak gösterilir; vurgulama kapanıştan sonra uygulanır.

---

## Küçük, bağımlılıksız bir web konsolu için önerilen yaklaşım

| | A. En yalın | B. Orta | C. Tam |
|---|---|---|---|
| **İçerik** | İstemci zenginleştirmesi: kod bloğu (Prism ya da vurgulamasız; kopyala, etiket, katlama) + telefon / e-posta / URL / komut çipleri. Çipler yalnız taslak kartı açar. Agent SDK'nın `AskUserQuestion` ve `canUseTool` istekleri seçim ve onay kartına dönüşür | A + 8–12 bileşenlik izinli kart kataloğu (seçim, e-posta / WhatsApp taslağı, onay, adım listesi, ilerleme, üç sayılık özet, dosya satırı, görev bağlantısı). Kart bir `kart_goster` aracıyla üretilir, sunucuda şemayla doğrulanıp imzalanır. Eylem olayı sunucunun `/eylem` ucuna gider, orada yeniden doğrulanır, modele gizli bağlam notu eklenir. Görevler paneli Task olaylarından (açılırsa) ya da kendi görev deposundan beslenir; duraklat / sürdür / iptal ayrı | B + iç olay protokolü AG-UI benzeri (Run / Step / Activity / Subagent, interrupt / resume). Proaktif sabah özeti ve bildirim politikası (önem eşiği, sessiz saat, özetleme, sıklık sınırı). Tarayıcı devri kartı, "cihazda çalıştır", çok ajanlı ilerleme. İsteğe bağlı MCP Apps barındırma (yalıtılmış iframe) |
| **Maliyet** | Düşük; ek token yok | Orta; araç tanımı ve kart girdisi başına az token; sunucuda eylem kayıt defteri | Yüksek; protokol, zamanlayıcı ve bildirim altyapısı, iframe güvenliği |
| **Risk** | Düşük. Yanlış pozitif çip; görev görünümü yok | Orta. Eylem güvenliği tasarımına bağlı; şema sürümleme; modelin aracı gereğinden sık kullanması | Yüksek. Karmaşıklık, bildirim ve onay yorgunluğu, dış HTML'in saldırı yüzeyi |

Önerilen sıra: A'yı hemen yapmak, B'ye eylem kayıt defteri ve imzalı onayla geçmek, C'den yalnız sabah özeti ve bildirim politikasını almak (çıkarım).

## Kaçınılacaklar
- Model çıktısındaki HTML'i `innerHTML` ile basmak; Markdown görsellerini ve bağlantı önizlemelerini otomatik yüklemek [W2][W3].
- Düğme etiketini ve eylemini modelin metninden almak.
- İstemciden gelen "onaylandı" bilgisine imzasız güvenmek [V1].
- Tek tıkla geri dönüşsüz gönderme, silme ya da ödeme. Önizlenen ile gönderilenin farklı olması.
- Her olayda bildirim göndermek; her küçük adım için onay istemek [W5][N3].
- Kart JSON'unu sesli okumak; akışta yarım JSON'u çizmeye çalışmak.
- Kabuk komutunu otomatik çalıştırmak; "cihazda çalıştır"ı onay sınıfı olmadan sunmak.
- Alt ajanlarda `AskUserQuestion`'a güvenmek; yeni modellerde Task olaylarının kendiliğinden geleceğini varsaymak [K1][K2].
- Kart çizmek için React tabanlı kütüphane ya da Shiki'nin tam paketini konsola eklemek [AU][H3].

## Doğrulanamayanlar
- Ürün ekranlarında görülen öğeler: "Kısalt" ve "Üslubuma uyarla" çipleri, "günün aracı" kartı, çok ajanlı ilerleme kartı, "19 sa. önce güncellendi" biçimi. Resmî sayfalarda birebir bulunamadı.
- MCP Apps (ext-apps) ve Vercel AI SDK'nın lisansları: GitHub "Other" gösteriyor; lisans metni okunmadı.
- highlight.js boyutu eski bir GitHub tartışmasından alındı; güncel değer ölçülmedi.
- AG-UI'nin Claude Agent SDK entegrasyonunun soru ve görev olaylarını nasıl eşlediği.
- Gmail akıllı çipleri ve Teams ileti eylemleri (kaynak okunmadı).
- Duet ve dots'un sayısal bildirim sınırları. Yalnız Duet için "birkaç saatte bir kontrol" bilgisi var.
- Duet ve dots'un Türkiye'de kullanılıp kullanılamadığı.

## Kaynaklar
- [D1] https://claude.com/resources/articles/claude-duet
- [D2] https://claude.com/product/claude-duet
- [D3] https://support.claude.com/en/articles/17631495-get-started-with-claude-duet
- [O1] https://openai.com/index/introducing-dots/
- [O2] https://learn.chatgpt.com/docs/dots (yönlendirme: https://developers.openai.com/codex/dots)
- [O3] https://learn.chatgpt.com/docs/dots/controls
- [O4] https://openai.com/index/how-we-build-safety-security-and-privacy-into-dots/
- [M1] https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/
- [M2] https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/draft/apps.mdx
- [M3] https://github.com/MCP-UI-Org/mcp-ui
- [P1] https://developers.openai.com/plugins/reference
- [C1] https://developers.openai.com/api/docs/guides/chatkit-actions
- [C2] https://developers.openai.com/api/docs/guides/chatkit-widgets
- [C3] https://github.com/openai/chatkit-js
- [G1] https://docs.ag-ui.com/concepts/events
- [G2] https://github.com/ag-ui-protocol/ag-ui (paket listesi: https://github.com/ag-ui-protocol/ag-ui/issues/1921)
- [A1] https://a2ui.org/concepts/overview/
- [A2] https://developers.googleblog.com/introducing-a2ui-an-open-project-for-agent-driven-interfaces/
- [A3] https://github.com/a2ui-project/a2ui
- [V1] https://ai-sdk.dev/docs/ai-sdk-ui/chatbot-tool-usage
- [V2] https://github.com/vercel/ai
- [AC1] https://learn.microsoft.com/en-us/microsoft-365/agents-sdk/adaptive-cards
- [AC2] https://github.com/microsoft/AdaptiveCards
- [S1] https://docs.slack.dev/reference/block-kit/composition-objects/confirmation-dialog-object
- [S2] https://docs.slack.dev/reference/interaction-payloads/block_actions-payload
- [S3] https://docs.slack.dev/interactivity/implementing-shortcuts
- [AU] https://github.com/assistant-ui/assistant-ui
- [K1] https://code.claude.com/docs/en/agent-sdk/user-input
- [K2] https://code.claude.com/docs/en/agent-sdk/todo-tracking
- [K3] https://platform.claude.com/docs/en/build-with-claude/streaming
- [K4] https://platform.claude.com/docs/en/agents-and-tools/tool-use/fine-grained-tool-streaming
- [E1] https://developer.apple.com/documentation/foundation/nsdatadetector
- [E2] https://research.google/blog/the-machine-learning-behind-android-smart-linkify/
- [E3] https://android.googlesource.com/platform/frameworks/base/+/master/core/java/android/view/textclassifier/TextClassifier.java
- [E4] https://github.com/google/libphonenumber
- [E5] https://github.com/google/libphonenumber/blob/7a77e5638a2ad6124b80459024fb56094cb7510b/cpp/src/phonenumbers/phonenumbermatcher.h
- [E6] https://www.npmjs.com/package/libphonenumber-js
- [E7] https://github.com/nfrasser/linkifyjs
- [N1] https://developer.apple.com/videos/play/wwdc2021/10091/
- [N2] https://www.microsoft.com/en-us/research/articles/guidelines-for-human-ai-interaction-eighteen-best-practices-for-human-centered-ai-design/
- [N3] https://www.courier.com/blog/how-to-reduce-notification-fatigue-7-proven-product-strategies-for-saas
- [W1] https://genai.owasp.org/llmrisk/llm01-prompt-injection/
- [W2] https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/
- [W3] https://genai.owasp.org/llm2026/llm102026-improper-output-handling/
- [W4] https://genai.owasp.org/llmrisk/llm062025-excessive-agency/
- [W5] https://genai.owasp.org/agentic-applications-2026/asi09-human-agent-trust-exploitation/
- [W6] https://www.anthropic.com/research/trustworthy-agents
- [H1] https://prismjs.com/
- [H2] https://github.com/highlightjs/highlight.js/issues/2846
- [H3] https://shiki.style/guide/bundles
- [H4] https://shiki.style/guide/regex-engines
- [H5] https://dequeuniversity.com/rules/axe/4.0/scrollable-region-focusable
- Lisanslar (GitHub depo bilgisi, 13.12.2026): a2ui Apache-2.0; ag-ui MIT; assistant-ui MIT; chatkit-js Apache-2.0; AdaptiveCards MIT; mcp-ui Apache-2.0; libphonenumber-js MIT; linkifyjs MIT; highlight.js BSD-3-Clause; Prism MIT; Shiki MIT; ext-apps ve vercel/ai "Other".
