# Doğal sesli konuşma araştırması (Maestro sesli asistan)

Kaynaklar Aralık 2026'da okundu. Kapsam: sıra alma, araya girme, ara sesler, sese hazırlama (metin normalizasyonu), anlamama onarımı, ölçüm.

**Kaynak etiketleri.** `[okundu]`: sayfa açıldı ve içeriği çıkarıldı (çoğunda hedefli çıkarım, tam sayfa okuması değil). `[özet]`: yalnız arama özetinden. `[genel]`: genel bilgi. "Doğrulanamadı": kaynağa ulaşılamadı veya sayfada yok.

**Okunamayanlar.** Pipecat Smart Turn dil listesi, ElevenLabs WebSocket TTS parametre ayrıntıları ve çok bağlamlı WebSocket sayfası, Vapi `acknowledgementPhrases` ve `numWords` varsayılanları, Alexa tasarım kılavuzunun çok kipli (ekran) sayfası (404), Google Conversation Design üslup sayfası (404), NeMo-text-processing dil listesi (README'de yok), Apple/Siri yönergeleri (araştırılmadı). Ürünlerin (ChatGPT, Grok, Gemini Live, Claude sesli kip, Alexa+, Sesame, Hume, Moshi, Siri) iç davranışları birincil kaynaktan doğrulanamadı.

---

## 1. Temel bulgular

**İnsan sıra arası boşluğu.** Stivers ve ark. (PNAS, 2009): 10 dilde tepkilerin tepe noktası sorunun bitişinden sonra yaklaşık 200 ms içinde; dillerin ortalama boşlukları birbirinden en çok 250 ms farklı. [okundu: arama özeti] https://www.pnas.org/doi/10.1073/pnas.0903616106

Ardışık hatta (VAD, tanıma, LLM, TTS) ilk sesi 200 ms'de çıkaramayız. Hedef "hızlı ama bölmeyen" aralık; aralık bir öneridir, kaynağa dayanmaz.

**Sessizlik tabanlı uç nokta varsayılanları.**

| Kaynak | Değer |
|---|---|
| OpenAI `server_vad` örnek yapılandırma | `threshold 0.5`, `prefix_padding_ms 300`, `silence_duration_ms 500` [okundu] |
| OpenAI `semantic_vad` | `eagerness`: `auto` = `medium`; `low` kullanıcıya zaman tanır, `high` olabildiğince erken parçalar [okundu]. Azami bekleme saniyeleri sayfada görülmedi: doğrulanamadı |
| LiveKit | `endpointing.min_delay 0.5 s`, `max_delay 3.0 s`, `mode fixed` (Python'da `dynamic`) [okundu] |
| Vapi | `waitSeconds 0.4`, noktalama yoksa 1.5 s, sayı sürüyorsa 0.5 s [okundu] |
| Pipecat | `user_speech_timeout 0.6 s`, güvenlik ağı `user_turn_stop_timeout 5.0 s` [okundu] |
| Deepgram Flux | `eot_threshold 0.7` (0.5–1.0), `eager_eot_threshold` varsayılan kapalı (0.3–0.9), `eot_timeout_ms 5000` [okundu] |

**Anlamsal uç nokta.** LiveKit tur algılayıcısı VAD'in üstüne bağlam ekler. Metin modeli Qwen2.5-0.5B tabanlı, 396 MB, tur başına yaklaşık 50–160 ms; çok kipli sürüm sesin tonunu ve ritmini de kullanır. İkisinin de desteklediği diller arasında **Türkçe var** [okundu]. https://docs.livekit.io/agents/logic/turns/turn-detector/

`preemptive_generation` LiveKit'te varsayılan açık (uç nokta kesinleşmeden LLM hazırlanır, transkript değişirse iptal); `preemptive_tts` varsayılan kapalı (boşa hesaplama) [okundu]. Pipecat'te `EagerUserTurnStopStrategy`, Deepgram'da `EagerEndOfTurn` ve `TurnResumed` aynı fikir [okundu]. Pipecat Smart Turn'ün Türkçe desteği doğrulanamadı.

**Araya girme ve yanlış kesintinin geri alınması.**
- LiveKit [okundu]: Ses çalarken VAD konuşma görürse ajan duraklar. Transkript boşsa "yanlış kesinti"; `false_interruption_timeout` (varsayılan 2.0 s) sessizlik sonrası ajan **kaldığı yerden devam eder** (`resume_false_interruption`). `min_duration` varsayılan 0.5 s, `min_words` varsayılan 0. Gerçek kesintide geçmiş **kullanıcının duyduğu kısma kadar kırpılır**.
- LiveKit uyarlamalı kesinti [okundu]: ses modeli geri bildirimi ("uh-huh", "okay", "right", kısa onay, tesadüfi ses, arka plan) gerçek kesintiden ayırır. `backchannel_boundary` varsayılan (1.0, 1.0) s (konuşmanın ilk ve son 1 s'si için soğuma). STT hattında yalnız geri bildirim parçası atılır, turun geri kalanı korunur; gerçek zamanlı modelde tur tümden atılır. Hizmet yoksa VAD'e düşer.
- OpenAI Realtime [okundu]: WebSocket'te istemci çalmayı durdurur, kuyruğu atar, duyulan ms'yi `conversation.item.truncate` (`audio_end_ms`) ile bildirir. Sunucu duyulmayan sesi ve metni siler ama metin-ses hizalaması kusursuz değildir. WebRTC/SIP'te sunucu çalınan miktarı bilir ve kendisi kırpar. VAD kesince yanıt `cancelled` biter.
- Pipecat [okundu]: `MinWordsUserTurnStartStrategy` bot konuşurken en az `min_words` sözcük ister, konuşmuyorken 1; `KrispVivaIPUserTurnStartStrategy` Krisp kesinti tahmini ile geri bildirimi ayırır.
- Vapi [okundu]: `voiceSeconds 0.2`, `backoffSeconds 1`, `numWords` ve kabul/kesme ifade listeleri alanları (varsayılanlar sayfada yok).
- Retell [özet]: Interruption Sensitivity (0–1), düşük değer arka plan konuşmasına dayanıklı. https://docs.retellai.com/build/handle-background-noise
- ElevenLabs Agents [okundu]: `turn_timeout` 1–30 s; `turn_eagerness` eager/normal/patient; kesinti istemci olayı. **Soft timeout**: LLM uzun sürerse tek seferlik dolgu; varsayılan kapalı (-1), aralık 0.5–8.0 s, **önerilen 3.0 s**, isteğe bağlı LLM üretimi dolgu. https://elevenlabs.io/docs/eleven-agents/customization/conversation-flow

**Dolgu sözleri araştırması** [özet]: arXiv 2507.22352: gecikme algıyı ve güveni bozar; doğal dolgu **4.0 s ve 6.5 s** gecikmede algılanan süreyi iyileştirir, genel deneyimi/güveni onarmaz; katılımcılar yine hızlı yanıtı tercih eder; basit dolgular algılanan zekâyı düşürebilir. https://arxiv.org/html/2507.22352v1 ; ACM "Please Let Me Think" (N=90) sözlü dolgular algılanan beklemeyi kısaltır [özet]. https://dl.acm.org/doi/10.1145/3716553.3750792

**Onarım** [okundu] Google Conversation Design: no-match'te aynı soruyu kelimesi kelimesine tekrarlama, özür + kısaltılmış tekrar, ikinci seviyede örnek/seçenek; no-input'ta "duymadım" deme, soruyu benzer kısa biçimde yeniden kur; üst üste en çok 3 hata (veya 2 toplama denemesi) sonrası nazik çıkış. https://developers.google.com/assistant/conversation-design/errors

**OpenAI Realtime komut kılavuzu** [okundu]: tur başına 2–3 cümle; tekrarı önlemek için çeşitlendirme kuralı; belirsiz sesde netleştirme; araç çağrısıyla aynı anda tek kısa cümle; örnek ifadeleri "hep aynısını kullanma" uyarısıyla ver; dili kilitle; **sayı ve kimlikleri tek tek rakam olarak okut, geri tekrarla, düzeltmeden sonra yeniden onayla**; para doğal oku. https://developers.openai.com/cookbook/examples/realtime_prompting_guide

---

## (A) Sistem karşılaştırma tablosu

| Ürün/çerçeve | Uç nokta yöntemi | Kesinti kuralı | Kesinti sonrası davranış | Kaynak |
|---|---|---|---|---|
| OpenAI Realtime | `server_vad` (0.5 / 300 ms / 500 ms) veya `semantic_vad` (eagerness) | `interrupt_response` aç/kapa; STT'siz geri bildirim ayırımı yok | WebRTC'de sunucu kırpar; WebSocket'te `conversation.item.truncate`; yanıt `cancelled` | [okundu] |
| LiveKit Agents | Tur algılayıcı (ses+metin, Türkçe dahil) + `min_delay 0.5 / max_delay 3.0` | VAD + `min_duration 0.5`, `min_words 0`; uyarlamalı ses modeli; `backchannel_boundary` (1,1) s | Yanlış kesintide 2.0 s sonra kaldığı yerden devam; gerçek kesintide duyulana kırpma | [okundu] |
| Pipecat | VAD `stop_secs`, `SpeechTimeout 0.6`, Smart Turn, Eager, LLM tur işareti | `MinWords`, Krisp kesinti tahmini, VAD | Otomatik "devam" doğrulanamadı | [okundu] |
| Vapi | `waitSeconds 0.4`, noktalamasız 1.5, sayı 0.5 | `voiceSeconds 0.2`, `backoffSeconds 1`, `numWords`, ifade listeleri | Kesintiden sonra ≥ 1 s sessizlik | [okundu] |
| Retell | Ayar tabanlı; ayrıntı doğrulanamadı | Hassasiyet 0–1 | Doğrulanamadı | [özet] |
| ElevenLabs Agents | `turn_timeout` 1–30 s, `turn_eagerness` | Kesinti aç/kapa (istemci olayı) | Doğrulanamadı | [okundu] |
| Deepgram Flux | STT içinde `eot_threshold 0.7`, `eager_eot_threshold` | - | `TurnResumed` eager tahmini geri alır | [okundu] |
| ChatGPT sesli kip, Grok, Claude sesli kip, Alexa+, Siri | İç yöntemler yayımlanmamış: doğrulanamadı | Doğrulanamadı | Kullanıcı şikâyetleri (duraklarken kesme, hoparlörde kendi sesine tepki) [genel], tek tek kaynaklanmadı | - |
| Gemini Live | Sunucu VAD (duyarlılık, sessizlik süresi) | Faaliyet işleme ile kesinti açılıp kapanabiliyor | Doğrulanamadı | [özet/genel] |
| Hume EVI | Sesin tonuna dayalı uç nokta ve kesinti olayı | Doğrulanamadı | Doğrulanamadı | [genel] |
| Moshi (Kyutai) | Tur kavramı yok, tam çift yönlü, teorik gecikme yaklaşık 160 ms | Model geri bildirimi/kesintiyi kendisi ayırır | Doğal | [özet/genel] |
| Sesame (CSM/Maya) | Doğrulanamadı | Doğrulanamadı | Doğrulanamadı | - |

Çıkarım: ortak desen **üç kademe**: (1) VAD ile hızlı şüphe, (2) sözcük sayısı veya ses modeliyle doğrulama, (3) yanlış alarmda geri alma. Bugünkü kuralımız (yalnız durdurma sözleri ve çift alkış) bu kademelerin hiçbirini içermiyor.

---

## (B) Ardışık boru hattımız için somut öneri seti

### B0. Hedef mimari ve davranış kuralları (tek sayfa)

Amaç: tanıma → LLM → TTS hattında her ürünün **en güvenilir** fikrini birleştirmek.

| Fikir | Kaynak ürün/çerçeve | Maestro'da nasıl uygulanır |
|---|---|---|
| Kesinti sonrası bağlamı **duyulan yere kadar kırp** | OpenAI `conversation.item.truncate` [okundu]; LiveKit [okundu] | Çalma konumu → karakter/cümle; mesaja `[kesildi]` notu |
| Yanlış kesintide **kaldığı yerden devam** | LiveKit `resume_false_interruption`, 2.0 s [okundu] | Önce kıs (ducking), 1.2 s içinde söz yoksa geri aç |
| Geri bildirimi (hı hı) gerçek kesintiden ayır | LiveKit uyarlamalı kesinti; Pipecat MinWords; Krisp IP [okundu] | Türkçe sözcük listesi + süre + "soru sonrası evet = cevap" istisnası |
| Kesinti sonrası kısa sessizlik | Vapi `backoffSeconds 1` [okundu] | Kesintiden sonra asistan 600–1000 ms kendiliğinden konuşmaz |
| Uç noktayı anlamsal sınıfla ver; erken başlat, geri al | LiveKit tur algılayıcı, `preemptive_generation`; Pipecat Eager; Deepgram EagerEndOfTurn [okundu] | Sınıflayıcı + 350 ms spekülatif LLM; TTS uç nokta kesinleşene kadar tutulur |
| Tek kısa **önsöz** + araç çağrısı | OpenAI kılavuzu [okundu]; ElevenLabs soft timeout 3.0 s önerisi [okundu] | LLM kendi önsözünü yazar, sabit "Bakıyorum." yok |
| Hata onarımı: hedefli soru, 3 hata sınırı, kelimesi kelimesine tekrar yok | Google Conversation Design [okundu] | B6 |
| Sayı/kimlik okuma ve **geri tekrarla onay** | OpenAI kılavuzu [okundu] | Gerekli olduğunda küçük gruplarla oku, "doğru mu?" sor |
| Konuşma ve ekran **iki kanal**: sesle kısa, ayrıntı görsele | Alexa kartları, Echo Show, Google rich response [genel; ilgili Alexa/Google sayfaları 404, doğrulanamadı] | B5 + (F) bölümü: `[[EKRAN]]` kanalı |
| Okunuşu açık yönet: sayı, kısaltma, harf harf, takma ad | Alexa SSML `say-as`, `sub`, `phoneme` [okundu]; ElevenLabs alias sözlüğü ve normalleştirme [okundu] | Deterministik Türkçe süzgeç + alias sözlüğü |
| Gürültüde eşik yükselt | OpenAI `threshold` ve LiveKit örnek 0.7 [okundu] | Pi'de eşik ve dar kip |
| Tamamen çift yönlü doğal geri bildirim | Moshi [özet] | Hedef değil (ardışık hat); yalnız görsel işaret |

**Davranış kuralları (özet).**
1. Asistan kısa konuşur; ilk cümle sonuçtur.
2. Okunamayan her şey ekrana/Slack'e gider, sesle yalnız ne olduğu söylenir.
3. Kesilince hemen kısılır, kesin kesinti doğrulanırsa susar, değilse devam eder.
4. Anlamazsa hedefli sorar, aynı soruyu iki kez aynı sözlerle sormaz.
5. Bekletiyorsa bağlama uygun tek kısa cümle söyler, tur başına ≤ 3.
6. Hiçbir yan etkili iş "tamam" cümlesinden önce yapılmış sayılmaz; sonuç net söylenir.

### B1. Uç nokta (Türkçe)

Türkçe fiili sonda olduğu için cümle bitmeden uzun duraklama yaygın. Salt sessizlik süresi riskli.

| Sınıf | İşaret (kısmi transkriptin sonu) | Bekleme (VAD sessizliğinden sonra) |
|---|---|---|
| Tam görünür | Çekimli fiil veya emir ("aç", "kapat", "gönderdim"), soru eki, tek kelime komut | 500 ms |
| Belirsiz | İsim/sıfat, noktalama yok | 900 ms |
| Eksik işareti | Bağlaç/edat ("ama", "ve", "çünkü", "ki", "için", "gibi", "ile", "yani", "ya da"), ulaç ("-ıp/-arak"), koşul eki, sürüyen liste | 1500 ms |
| Dolgu | "ııı", "şey", "yani…", "hmm", "ee" ile bitiş | 2500 ms, tavan 3000 ms |
| Rakam dizisi sürüyor | Sonu rakam | 1000 ms |
| Durdurma komutu | "dur", "iptal", "sus" | Anında |

- Spekülatif LLM: "tam görünür" sınıfta 350 ms'de başlat; **TTS'i 500 ms dolana kadar tutma**; konuşma sürerse iptal. Yan etkili araçları spekülatif turda çağırma.
- "Hâlâ benim sıram": asistan başladıktan sonra 1.5 s içinde kullanıcı devam ederse (bağlaçla veya eksik cümleyle başlıyorsa) yanıtı iptal et, iki transkripti birleştir.
- Uyarlama: oturumda iki kez 1.2 s üstü duraksama olduysa tüm beklemelere +200 ms. (LiveKit `dynamic` modu aynı fikir [okundu].)
- Doğrulanamayan: Türkçe için en iyi eşikler. Bunlar başlangıç değerleri; kayıtla ayarlanmalı.

### B2. Araya girme kuralları

Üç kademe (web penceresi; tarayıcıda yankı giderme var):
1. **Şüphe:** ses çalarken VAD ≥ 120 ms konuşma görür ve enerji yankı tahmininin üstündeyse sesi %25'e indir (80 ms'de). TTS akışını durdurma, tamponu tut.
2. **Doğrulama (700 ms içinde):** ara transkriptte ≥ 2 sözcük ve hepsi geri bildirim listesinde değilse, veya kesme listesinden tek sözcük varsa, veya konuşma ≥ 1200 ms sürüp liste dışıysa → dur (120 ms sönümle), tamponu at, dinle.
3. **Geri alma:** yalnız geri bildirim sözcüğü, sözcüksüz ses (öksürük, gülme) veya boş transkript varsa 1.2 s sonra sesi 300 ms'de geri aç, kaldığın yerden devam et (LiveKit varsayılanı 2.0 s [okundu]).

**Geri bildirim listesi (kesmez):** hı hı, hıhı, hı, evet, tamam, peki, anladım, aynen, tabii, olur, doğru, ha, he, hmm, ııı, öyle mi, güzel, iyi, tamamdır, ya, tamam tamam. Kural: ≤ 2 sözcük, tamamı listede, toplam ≤ 700 ms.

**Kesme listesi:** dur, bekle, bir dakika, bir saniye, sus, yeter, hayır, yok, iptal, pardon, dinle, Maestro, Sensei. Çift alkış kalsın.

**İstisnalar:** asistanın son cümlesi bir soruysa "tamam/evet" **cevaptır**, kesinti sayma. Aynı geri bildirim sözcüğü art arda ("tamam tamam") veya emirle birleşirse ("tamam dur") kes. Rakam okurken "hı hı" kesmez ama "tekrar", "yavaş" komuttur.

**Eşikler (başlangıç):** `min_duration 0.6 s`, `min_words 2` (kesme listesi hariç). LiveKit varsayılanları 0.5 s ve 0 [okundu].

**Kesinti sonrası bağlam:** geçmişe asistan mesajını yalnız çalınan kısım kadar yaz. Çalma konumunu `AudioContext` ile ölç, ElevenLabs karakter zaman damgalarıyla eşle (damga ayrıntıları bu oturumda doğrulanamadı); yoksa cümle bazında kırp, kısmi cümleyi karakter oranıyla. Mesaja `[kullanıcı sözünü kesti; söylenmemiş kısım: "…"]` ekle ki "devam et" çalışsın. Kesintiden sonra yanıtın başında kalıp özür yok.

### B3. Raspberry Pi 5: yankı giderme yokken güvenli kip

1. **Metin eşleştirmeli yankı süzgeci:** kullanıcı transkriptini asistanın son 10 s içinde çaldığı metinle bulanık karşılaştır; benzerlik ≥ 0.6 ise yankı say [genel].
2. **Yankı kuyruğunu ölç:** açılışta kısa ton çal, mikrofonda sönümü kaydet; 800 ms yerine ölçülen değeri kullan.
3. **Yazılım yankı giderme dene:** PipeWire/PulseAudio WebRTC yankı giderme modülü (Pi 5 + USB kart; doğrulanamadı, denenmeli) [genel].
4. **Donanım:** yankı giderme donanımlı USB konferans hoparlörü (en güvenilir).
5. **Dar kip:** ses çalarken mikrofon yalnız yerel anahtar sözcük algılayıcısına açık (dur, Maestro, Sensei); STT'ye gitmez.
6. Pi'de ducking açık olsa da doğrulama yalnız kesme listesi ve çift alkış; yanlış alarm yerine kaçırılmış kesinti tercih edilir.
7. Pi'de yanıtlar 1–2 cümle.
8. LED/ekran ile dinliyor, düşünüyor, konuşuyor durumları.

### B4. Ara söz politikası

| Süre (kullanıcı sustu → ilk ses) | Eylem |
|---|---|
| 0–1.2 s | Hiçbir şey |
| LLM araç çağrısı başlattı | LLM'in kendi önsöz cümlesi varsa onu seslendir (tek kısa cümle, ≤ 6 sözcük); yoksa 1.5 s sonra kategori ara sözü |
| 2.5 s (araçsız yavaş LLM) | Tek kısa dolgu ("Bir saniye.") (ElevenLabs soft timeout önerisi 3.0 s [okundu]) |
| +6 s | İlerleme: "Hâlâ bakıyorum." |
| +12 s | Durum ve seçenek: "Bu biraz uzadı. Beklememi ister misin?" |
| +25 s | İptal öner |

Tur başına en çok 3 ara söz; ilk cümle hazırsa ara söz yok. Kategori başına ≥ 6 varyant, son 4 kullanımda tekrar yok. Kategoriler: okuma ("Bakayım."), arama ("Araştırıyorum, bir iki saniye."), yazma/yan etkili ("Yapıyorum." + bitince net "Gönderdim."), yavaş sistemler ("Sunucuya soruyorum."). Karakter: kâhya "Hemen bakıyorum efendim."; zıpır "Dur bi' bakayım!". 5–19 s araç gecikmesi asıl sorun: paralel çağrı, küçük model ile araç seçimi, önbellek. Asistanın dinlerken "hı hı" üretmesi önerilmez (Pi'de kendi sesini kullanıcı sanma riski); yalnız görsel işaret.

### B5. Yanıt biçimi kuralları (LLM talimatı) ve iki karakter

1. İlk cümle sonucu söylesin.
2. Varsayılan 1–3 cümle; istenirse uzun, 4. cümleden sonra "devam edeyim mi?".
3. Cümleler kısa, ortalama 12–15 sözcük; tek cümlede ikiden fazla bilgi yok.
4. Liste, madde işareti, tablo, markdown, emoji, parantez yok; birden çok öğe "üç şey var: önce …, sonra …" diye sayılır.
5. Sayı, tarih, saat, para, birim yazıyla ve söylenecek biçimde (ayrıntı (F) bölümünde).
6. Okunamayan şeyleri (bağlantı, kimlik, yol, komut, JSON, uzun sayı) **söyleme**; `[[EKRAN]]` bloğuna yaz, sesle ne olduğunu söyle ((F) bölümü).
7. İngilizce/özel adları Türkçe okunduğu gibi yaz.
8. Noktalama ritimdir; üç nokta ve tire çok az.
9. Dolgu ve yumuşatıcı ölçülü; her yanıtta aynı açılış yok.
10. Emin değilsen tek kısa ifadeyle söyle.
11. Eylem sonucunu net söyle; başarı ve başarısızlık aynı cümle kalıbında olmasın.
12. Gerekirse soruyla bitir; soru son cümlede (kullanıcının "evet"i cevap sayılsın).
13. Anlamadığında hedefli soru sor.
14. Araç çağırmadan önce tek kısa önsöz cümlesi.
15. Kesintiden sonra "devam et" denirse söylenmemiş kısımdan devam et.
16. Kişilik tutarlı.

**Sakin kâhya:** resmî ama sıcak, "efendim" ölçülü, ünlem yok, hata durumunda sakin ve çözüm odaklı. **Zıpır yardımcı:** enerjik, en çok bir ünlem, günlük dil, bilgi önce gelir; ciddi hata ve güvenlik konularında hemen sakinleşir.

### B6. Anlamama onarımı

1. Hedefli soru: "Hangi ışık?" (Google: kısaltılmış tekrar, kelimesi kelimesine değil [okundu]).
2. Yansıtma ve onay: yan etkili işlerde "Salon ışığını kapatıyorum, doğru mu?"
3. Düşük riskte en olası yorumu yap, geri alınabilir kıl: "Kapattım, yanlışsa söyle."
4. Aynı konuda 2 başarısızlıktan sonra seçenek sun; 3. başarısızlıkta nazikçe çık ve başka yol söyle [okundu].
5. Giriş yoksa "duymadım" deme; soruyu kısa ve farklı sözlerle bir kez daha sor [okundu].
6. Scribe sözcük güven puanı var mı: doğrulanamadı; varsa düşük güvenli emirlerde yansıtmayı zorunlu kıl.
7. Gürültülü ortamda eşiği yükselt (OpenAI/LiveKit örneği `threshold 0.7` [okundu]) ve "Daha yakından söyler misin?" de.

---

## 4. Sese hazırlama (metin normalizasyonu ve iki kanallı tasarım)

Gözlem: asistan "he te te pe se iki nokta slaş slaş…" diye bağlantıyı, UUID'yi 16 harf-rakam olarak okuyor. Bu, TTS'in tam olarak ne yapacağını bildiğimiz bir hatadır: ElevenLabs belgesinin kendi örneği `elevenlabs.io/docs` → "eleven labs dot io slash docs" [okundu]. Yani ham bağlantıyı TTS'e vermek, sembolleri sözlü olarak okutmak demektir.

### 4.1. Ürünlerin ve yönergelerin yaklaşımı

**Alexa [okundu]:** SSML `say-as` değerleri: `characters`/`spell-out` (harf harf), `cardinal`/`number`, `ordinal`, `digits` (rakam rakam), `fraction`, `unit`, `date` (format özelliği), `time` (süre), `telephone` (7 veya 10 haneli, dahili), `address`, `expletive`. `<sub alias="...">` bir sözcüğü başka bir sözcük gibi okutur (kısaltmalar için). `<phoneme>` fonetik okunuş verir. Okunamayan Unicode karakterler SSML'de yasak. Alexa tasarım kılavuzunun çok kipli sayfası 404 verdi: "sesle kısa, ayrıntı karta" kalıbı için birincil kaynak okunamadı (kalıp [genel]).

**Google [okundu kısmen]:** Conversation Design hata yönetimi sayfası okundu (B6). Üslup/uzun sayı/bağlantı kuralları sayfası 404: doğrulanamadı. Google SSML (`say-as`, `sub`) Alexa ile benzer [genel].

**OpenAI [okundu]:** Realtime komut kılavuzunda kimlik/telefon **tek tek rakam, gruplu, geri tekrarla ve onayla**; para doğal; tur başına 2–3 cümle. "URL okuma" türü açık kural bulunamadı: doğrulanamadı.

**ElevenLabs [okundu]:** Metin normalleştirme varsayılan açık. API'de `apply_text_normalization`: `auto` (sistem karar verir), `on` (her zaman), `off` (atla). `apply_language_text_normalization` yalnız Japonca ve gecikmeyi çok artırabilir. `optimize_streaming_latency` 4 normalleştiriciyi kapatır. En iyi uygulamalar sayfası sayıların, para, tarih, saat, telefon, kısaltma, birim, URL'nin **LLM komutu veya düzenli ifade ile** açık okunuşa çevrilmesini öneriyor. Telaffuz için alias sözlüğü (.pls/.txt, büyük/küçük harfe duyarlı, ilk eşleşme) ve v2 modellerinde phoneme etiketi. Önemli sonuç: ElevenLabs'in normalleştiricisinin Türkçe sayı, saat, para okunuşundaki kalitesi **doğrulanamadı**; kendi Türkçe süzgecimiz gerekli.

**Apple/Siri:** SiriKit, AVSpeechSynthesizer ve Apple konuşma tasarım yönergeleri bu oturumda araştırılmadı: doğrulanamadı. (AVSpeech'in `AVSpeechSynthesisIPANotationAttribute` benzeri okunuş ipuçları sunduğu [genel], teyit edilmedi.)

**Açık kaynak TN [okundu kısmen]:**
- **NVIDIA NeMo-text-processing** (WFST/Pynini; ASR ve TTS için TN/ters TN): GitHub README'sinde dil listesi yok, Türkçe desteği **doğrulanamadı**. Sparrowhawk ile ilişkisi README'de geçmiyor [genel: Sparrowhawk Google'ın WFST tabanlı TN'si].
- **num2words** [okundu]: dil listesinde **`tr` (Turkish) var**. Desteklenen dönüşüm türleri (kardinal/sıra/yıl/para) bu sayfadan doğrulanamadı; kullanmadan önce `num2words(3, lang='tr', to='ordinal')` ve `to='currency'` ile denenmeli.
- Hazır, güvenilir Türkçe TN (tarih, saat, para, birim) kütüphanesi bulunamadı. Pratik çözüm: num2words (sayılar) + kendi kural tablomuz.

### 4.2. Karar çerçevesi: söyle, özetle, hiç söyleme

Her tür için üç seçenek:
- **Söyle (nasıl):** kısa ve doğal okunuyorsa (sayı, saat, para, ölçülü sürüm).
- **Özetle:** anlamı söyle, ham değeri değil ("bir bağlantı", "alan adı github nokta com").
- **Hiç söyleme + görsel kanala yolla:** kimlik, token, yol, komut, JSON, tablo, uzun bağlantı. Sesle "ekranda/Slack'te" de.

Kimlik, UUID, hash, token, parola: **hiç okuma** (güvenlik açısından da ekranda kalsın). Gerekirse "sonu a-bir-dokuz-f ile biten" gibi son 3–4 karakter ile ayırt et.

### 4.3. İki kanallı tasarım

Alexa kartları, Echo Show ve Google rich response'ın kalıbı (sesle kısa cümle, ayrıntı görselde) [genel; birincil sayfalar okunamadı]. Maestro'da: ekranlı cihaz penceresi, konsol ve Slack var.

- LLM çıktısında iki kanal: konuşulacak metin ve `[[EKRAN]] ... [[/EKRAN]]` bloğu. TTS hattı bloğu sese vermez; yerel pencerede ekrana, konsola veya (onaylı kanalda) Slack'e yollar.
- Sesli cümle kalıbı: "Bağlantıyı ekrana gönderdim." / "Kimliği ekrana yazdım." / "Ayrıntıyı Slack'e düştüm." Slack kanalına yazılanı başkaları da görür: onay kuralı geçerli.
- Ekran yoksa (Pi): bloğu konsola/Slack'e yolla, sesle "Ayrıntıyı Slack'e yazdım." de; yolu olmayan cihazda "ekranı olan cihazda gösterebilirim" de.

### 4.4. Nerede yapılmalı: LLM mi, süzgeç mi, ikisi mi

**İkisi birden.** Tek başına hiçbiri yetmez.

| Katman | Ne yapar | Hata türü |
|---|---|---|
| 1. LLM talimatı (sesli turda böyle yaz) | Anlamlı özet, doğal Türkçe, `[[EKRAN]]` ayrımı, "bağlantıyı ekrana gönderdim" gibi cümleler | LLM unutur (özellikle uzun bağlamda, araç sonuçlarını papağan gibi tekrarlarken) |
| 2. Deterministik süzgeç (TTS'e girmeden hemen önce, cümle başına) | Güvenlik ağı: kalan URL, UUID, e-posta, yol, kod, markdown, emoji, sayı/saat/para/birim normalleştirme | Yanlış pozitif (örn. "2.5" sürüm mü sayı mı; "a.b" cümle sonu mu alan adı mı) ve yanlış okunuş |
| 3. Alias sözlüğü (ElevenLabs pronunciation dictionary veya kendi tablomuz) | Kısaltma ve yabancı adlar | Sözlük eskir, büyük/küçük harf duyarlılığı |
| 4. Günlük ve ölçüm | Süzgecin yakaladıkları sayılır; LLM'in kaçırma oranı izlenir | - |

Süzgecin amacı **LLM'in unuttuğu şeyi yakalamak**: süzgeç bir şey düşürdüyse günlüğe yaz ve (varsa) LLM komutunu düzelt. Yanlış pozitifi azaltmak için süzgeç yalnız "çok açık" desenleri değiştirir; belirsiz olanı olduğu gibi bırakır.

### 4.5. Süzgeç sırası ve düzenli ifade/kural listesi

Sıra önemli: önce kaldır/özetle (güvenlik), sonra sayı/zaman/birim, en son noktalama temizliği.

1. Kod bloğu ve satır içi kod: ``` ```...``` ``` ve `` `...` `` → atla; yerine bir kez "kod ekranda" (cümle başına en çok bir kez).
2. Markdown: `^#{1,6}\s`, `\*\*|__|\*|_` (kelime çevresi), `^\s*[-*]\s` → sil; bağlantı biçimi `\[(.+?)\]\((.+?)\)` → yalnız etiket.
3. URL: `https?://[^\s)]+|www\.[^\s)]+` → alan adını al (`host`), ana alan adı: "github nokta com" (en çok 2 etiket), tam bağlantı `[[EKRAN]]`'a; cümle "Bağlantıyı ekrana gönderdim." (ya da alan adıyla: "Github bağlantısını ekrana gönderdim.").
4. E-posta: `[\w.+-]+@[\w-]+(\.[\w-]+)+` → kısa ise "ad, et, alan nokta com" kalıbıyla bir kez; uzunsa "e-posta adresini ekrana yazdım".
5. UUID: `\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b` → "kimlik" (ekrana); uzun hex `\b[0-9a-fA-F]{16,}\b` ve token benzeri `\b[A-Za-z0-9_\-]{24,}\b` (en az bir rakam ve harf) → "kod/anahtar" (ekrana, asla sesle).
6. Dosya yolu: `[A-Za-z]:\\[^\s]+|(?:/[\w.\-]+){2,}` → "… klasöründeki dosya" (son parça adı okunabilirse "config nokta json dosyası"); tam yol ekrana.
7. Komut ve komut satırı (başında `$`, `sudo`, `docker`, `npm`, `git` vb.) → "komutu ekrana yazdım."
8. JSON/XML/tablo (`{`, `}` yoğun veya `|---`) → "N kayıt var, ayrıntı ekranda." (N sayılabiliyorsa).
9. IP: `\b\d{1,3}(\.\d{1,3}){3}(:\d+)?\b` → varsayılan "sunucu adresi ekranda"; ad biliniyorsa rolü söyle ("srv bir"). Zorunluysa 4 grup + "nokta".
10. Telefon: `\+?\d[\d\s\-()]{8,}` → 3-3-2-2 gibi gruplayıp sayı sayı oku veya ekrana (bölüm F).
11. IBAN: `\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b` → hiç söyleme; "son dört hane bir üç iki altı".
12. Sürüm: `\bv?\d+(\.\d+){1,3}\b` (öncesinde "sürüm" veya `v` varsa) → "yirmi altı nokta sekiz nokta iki".
13. Tarih: `\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b`, ISO `\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?Z?)?` → "iki bin yirmi altı yılı on iki Aralık" veya bağıl ("bugün", "dün").
14. Saat: `\b([01]?\d|2[0-3]):([0-5]\d)\b` → "on dört otuz"; "00" dakikada "on dört"; ":15", ":30" konuşma biçimleri ("on dört buçuk") opsiyonel.
15. Yüzde: `%\s?(\d+([.,]\d+)?)|(\d+)\s?%` → "yüzde yirmi".
16. Para: `(\d[\d.,]*)\s?(₺|TL|TRY|€|EUR|\$|USD)` → "bin iki yüz elli lira", "kırk beş euro", "yüz dolar"; kuruşlar "altmış beş kuruş".
17. Birim: `(\d+([.,]\d+)?)\s?(GB|MB|KB|TB|ms|s|sn|dk|saat|°C|km|m|kg|W|MHz|GHz|Mbps)` → sayı + okunuş ("üç buçuk gigabayt", "elli milisaniye", "yirmi iki derece").
18. Ondalık: `(\d+),(\d+)` (TR yazımı) → "üç virgül beş"; `(\d+)\.(\d+)` (nokta ondalık, sürüm değilse) → "üç nokta beş" yerine "üç virgül beş" (Türkçe konuşma).
19. Binlik ayırıcı: `\d{1,3}(\.\d{3})+` → sayı olarak oku ("bin iki yüz otuz dört").
20. Sıra sayı: `\b(\d+)\.\s` + büyük harf/ay adı → "birinci", "üçüncü" (num2words tr ordinal; doğrulanmalı).
21. Kısaltmalar: sözlük tablosu (API, DNS, CPU, GB, SSH, HTTP, URL, UUID, CSV, SMTP...) → okunuş.
22. Parantez içi: `\([^)]*\)` → kısa ve anlamlıysa cümleye kat, değilse at.
23. Emoji: `[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]` → sil.
24. Çoklu boşluk ve satır sonu → tek boşluk; cümle sonu işareti yoksa nokta ekle.

Not: kural 18'de "3.5" hem ondalık hem sürüm olabilir; öncesinde "sürüm"/`v`/üç nokta yoksa ondalık say, ve yanlış pozitifleri günlüğe yaz.

**Ek katman:** LLM tarafı komutu: "Konuşma metninde bağlantı, kimlik, yol, komut, JSON yazma. Bunlar için `[[EKRAN]]` kullan." Süzgeç LLM'i yakalarsa günlüğe `norm_hit` olarak yaz; oranı (F) tablosunun en çok isabet alan türlerine göre izle.

---

## (F) Sese hazırlama kuralları

Karar: **S** = söyle, **Ö** = özetle, **H** = hiç söyleme (görsel kanala yolla). Kaynak sütunu: dayanak/gerekçe.

| # | Tür | Örnek girdi | Söylenecek metin | Karar | Kaynak / gerekçe |
|---|---|---|---|---|---|
| 1 | Tam URL | `https://github.com/ubden/maestro/pull/42` | "Github'daki çekme isteği bağlantısını ekrana gönderdim." | Ö + ekran | ElevenLabs örneği ham URL'yi sembol sembol okuyor [okundu]; ekran kanalı [genel] |
| 2 | Kısa alan adı | `yayin.ornek.com` | "yayın nokta örnek nokta kom" yerine "Yayın paneli" (bilinen ad) | Ö | Bilinen adlar alias ile [okundu: alias sözlüğü] |
| 3 | Alan adı (adı bilinmiyor) | `example.com/sayfa` | "example nokta com sitesi" | S (alan adı) | Yalnız alan adı, yol atılır |
| 4 | E-posta (kısa) | `ahmet@example.com` | "ahmet, et, example nokta com" | S (bir kez) | Alexa `characters`/ayrıştırma mantığı [okundu]; kısa ve tek |
| 5 | E-posta (uzun) | `muhasebe.fatura.2026@sirket-adi.com.tr` | "E-posta adresini ekrana yazdım." | H | Uzun adres sesle verimsiz |
| 6 | UUID | `3f2a9c1e-8b7d-4e21-9a54-0c6d1f7b2e88` | "Kimliği ekrana yazdım." | H | Kullanıcı gözlemi; OpenAI yalnız kısa kimlikleri tek tek okutur [okundu] |
| 7 | Ayırt etmek için UUID sonu | aynı | "Sonu sekiz sekiz ile biten kayıt." | Ö | Son 2–4 karakter yeter |
| 8 | Hash / commit | `a1b2c3d4e5f6a7b8c9d0` | "Kodu ekrana yazdım." | H | Okunamaz ve işe yaramaz |
| 9 | Token / API anahtarı | `sk-live-9f8e...` | "Anahtarı hiçbir yere yazmadım ve söylemiyorum." | H (güvenlik) | gizli değer yanıtta yinelenmez |
| 10 | Dosya yolu | `C:\Users\deniz\.claude\services.json` | "Servisler dosyası, kullanıcı klasöründe." / yol ekranda | Ö + ekran | Yol sesle okunmaz |
| 11 | Komut | `docker compose up -d` | "Komutu ekrana yazdım." | H | Kod ve komut sesle okunmaz |
| 12 | Kod/JSON | `{"ok":true,"count":3}` | "Üç kayıt döndü, ayrıntı ekranda." | Ö + ekran | Tablo/JSON özetlenir |
| 13 | Tablo | 12 satırlık liste | "On iki kayıt var; ilk üçü şunlar: …" ve tamamı ekranda | Ö + ekran | Alexa kartı kalıbı [genel] |
| 14 | Telefon | `0532 123 45 67` | "sıfır beş yüz otuz iki, yüz yirmi üç, kırk beş, altmış yedi" | S (gruplu) | OpenAI: kimlik/telefon gruplu, geri tekrarla [okundu] |
| 15 | Telefon (onay) | aynı | Okuyup "Doğru mu?" | S + onay | OpenAI [okundu] |
| 16 | IBAN | `TR33 0006 1005 1978 6457 8413 26` | "Son dört hane yirmi altı; tamamı ekranda." | Ö + ekran | Uzun dizi sesle okunmaz |
| 17 | Uzun sayı (seri no) | `1234567890123` | "Seri numarası ekranda; sonu sıfır bir iki üç." | Ö + ekran | Gruplama veya ekran |
| 18 | Sayı | `1.234` | "bin iki yüz otuz dört" | S | num2words `tr` [okundu]; binlik nokta |
| 19 | Ondalık | `3,5` / `3.5` | "üç virgül beş" | S | Türkçe konuşma biçimi |
| 20 | Yüzde | `%20` | "yüzde yirmi" | S | ElevenLabs "100% → one hundred percent" [okundu] |
| 21 | Para | `1.250 TL` | "bin iki yüz elli lira" | S | ElevenLabs para örneği [okundu] |
| 22 | Para (kuruş) | `45,60 ₺` | "kırk beş lira altmış kuruş" | S | Aynı |
| 23 | Birim | `3,5 GB` | "üç buçuk gigabayt" | S | ElevenLabs `100km → one hundred kilometers` [okundu]; Alexa `unit` [okundu] |
| 24 | Süre | `250 ms` | "iki yüz elli milisaniye" | S | Birim tablosu |
| 25 | Sıcaklık | `22°C` | "yirmi iki derece" | S | Birim tablosu |
| 26 | Saat | `14:30` | "on dört otuz" | S | ElevenLabs saat örneği [okundu]; Alexa `time` süre içindir, saat için kendi kural |
| 27 | Tarih | `2026-12-01` | "bir Aralık iki bin yirmi altı" | S | ElevenLabs tarih örneği [okundu]; Alexa `date` [okundu] |
| 28 | Tarih bağıl | `2026-11-30` (dün) | "dün" | Ö | Konuşmada bağıl söz doğal |
| 29 | Zaman damgası | `2026-12-01T14:30:05Z` | "bugün saat on dört otuzda" | Ö | Saniye ve zaman dilimi atılır |
| 30 | IP | `203.0.113.65` | "Birinci sunucu" (adı biliniyorsa) / adres ekranda | Ö + ekran | Okunması 12 hane |
| 31 | Port | `:8080` | "sekiz bin seksen numaralı port" | S | Kısa sayı |
| 32 | Sürüm | `v26.8.2` | "yirmi altı nokta sekiz nokta iki" | S | Yalnız kısa sürüm |
| 33 | Sıra sayı | `3.` | "üçüncü" | S | num2words ordinal (doğrulanmalı) |
| 34 | Kısaltma | `API`, `DNS`, `CPU` | "ey pi ay" veya "api", "de en es", "si pi yu" | S (alias) | ElevenLabs alias sözlüğü [okundu]; Alexa `sub` [okundu] |
| 35 | Birim kısaltması | `GB` tek başına | "gigabayt" | S | Birim tablosu |
| 36 | Harf harf | `SSH`, `USB` | "es es he", "yu es be" | S | Alexa `characters` [okundu] |
| 37 | Yabancı terim | `Portainer` | "Portayner" (Türkçe okunuşu yazılır) | S (alias) | ElevenLabs alias/phonetic [okundu] |
| 38 | Yabancı terim (yaygın) | `Docker` | "Dokır" yerine "Docker" bırak, alias ile | S | Alias [okundu] |
| 39 | Emoji | `✅ Tamam` | "Tamam." | S (emoji düşer) | Sesle okunmaz |
| 40 | Markdown | `**önemli**` | "önemli" | S | İşaret düşer |
| 41 | Madde işareti | `- bir\n- iki` | "İki şey var: bir, iki." | S | Listeyi sayma biçimi [genel] |
| 42 | Parantez ayrıntı | `kurulu (sürüm 2)` | "kurulu, sürüm iki" veya düşer | Ö | Çok parantez algıyı bozar |
| 43 | Adres | `Atatürk Cd. No:12` | "Atatürk Caddesi, numara on iki" | S | Alexa `address` [okundu]; kısaltma açılır |
| 44 | Soru-cevap onayı | kimlik düzeltildi | tekrar oku, "Doğru mu?" | S + onay | OpenAI [okundu] |

---

## (C) Öncelikli iş listesi

Büyüklük: S saatler, M gün, L hafta. Etki: Y/O/D. Donanım: H gerekir.

| # | İş | Büyüklük | Etki | Donanım |
|---|---|---|---|---|
| 1 | Her turda zaman damgalı olay günlüğü | S | Y | – |
| 2 | Ara sözü LLM'in kendi önsöz cümlesine bağla (sabit "Bakıyorum." yerine) | S | Y | – |
| 3 | Kategoriye göre ara söz havuzu (≥ 6 varyant, tekrar yok, tur başına ≤ 3) | S | Y | – |
| 4 | Yanıt biçimi komutu (B5) ve iki karakter bloğu | S | Y | – |
| 5 | **Sese hazırlama süzgeci** ((F) tablosu + 4.5 kural listesi) TTS'ten önce | M | Y | – |
| 6 | **`[[EKRAN]]` iki kanallı çıktı** ve ekranlı pencere/konsol/Slack yönlendirmesi | M | Y | – |
| 7 | LLM komutuna "okunamayanı söyleme" kuralları ve örnekleri | S | Y | – |
| 8 | Süzgeç isabet günlüğü (`norm_hit`) ve izleme | S | O | – |
| 9 | Alias sözlüğü (kısaltma ve yabancı ad) ElevenLabs sözlüğüne yükleme | S | O | – |
| 10 | Türkçe geri bildirim ve kesme listeleri, soru-sonrası "evet" istisnası | S | Y | – |
| 11 | Duyulan yere kadar kırpma ve "söylenmemiş kısım" notu | M | Y | – |
| 12 | Üç kademeli kesinti (ducking, doğrulama, geri alma) web penceresinde | M | Y | – |
| 13 | Uç nokta sınıflayıcı ve değişken bekleme süreleri | M | Y | – |
| 14 | Spekülatif LLM başlatma (350 ms), TTS tutma, iptal | M | Y | – |
| 15 | "Hâlâ benim sıram" birleştirme | M | Y | – |
| 16 | Pi: metin eşleştirmeli yankı süzgeci | S | Y | – |
| 17 | Pi: yankı kuyruğu ölçümü | S | O | – |
| 18 | Pi: yerel anahtar sözcük ile dar kip | M | Y | – |
| 19 | Pi: yazılım yankı giderme denemesi | M | Y | – |
| 20 | Pi: yankı giderme donanımlı USB konferans hoparlörü | S | Y | H |
| 21 | TTS parçalama: kısa ilk parça, sonrakiler tam cümle, bağlam ile prozodi | M | O | – |
| 22 | Araçlı turlarda gecikme analizi ve hızlandırma (5–19 s) | L | Y | – |
| 23 | Hedefli onarım soruları ve 3 hata kuralı | S | O | – |
| 24 | LED/ekran durum göstergesi | S | O | H (Pi) |
| 25 | Oturum içi uyarlamalı bekleme | S | O | – |
| 26 | Ses tabanlı uç nokta modeli denemesi (LiveKit/Smart Turn, Türkçe) | L | O | – |
| 27 | Uyarlamalı kesinti sınıflayıcısı | L | O | – |
| 28 | Yeniden oynatma ve A/B test düzeneği | L | Y | – |
| 29 | Türkçe TN için num2words `tr` doğrulama testleri (kardinal, sıra, para) | S | O | – |
| 30 | Uzun yanıtlarda "devam edeyim mi?" kontrol noktası | S | D | – |

Önerilen sıra: 1–10 (hızlı kazanımlar: sese hazırlama dahil), sonra 11–15, paralelde Pi için 16–19.

---

## (D) Ölçüm planı

**Olaylar (ms zaman damgalı):** `vad_start`, `vad_end`, `interim_transcript`, `final_transcript`, `endpoint_decision`, `llm_request`, `llm_first_token`, `tool_start`, `tool_end`, `tts_first_byte`, `audio_first_sample`, `filler_played`, `duck_start`, `duck_restore`, `barge_in_confirmed`, `playback_stop`, `heard_text_cut_position`, `user_repeat_detected`, `repair_prompt`, `echo_filter_drop`, `norm_hit` (tür, kural), `screen_handoff` (kanal).

| Metrik | Tanım | Hedef (öneri, kaynaksız) |
|---|---|---|
| Sıra arası gecikme | `vad_end` → `audio_first_sample` | Araçsız medyan ≤ 1.2 s, p90 ≤ 2.0 s (insan boşluğu ~200 ms [okundu özet]) |
| Araçlı tur ilk ses | aynı | Önsöz ≤ 2 s; asıl yanıt p90 ≤ 8 s |
| Kesintiye tepki | kullanıcı `vad_start` → ses kısıldı | ≤ 150 ms; tam durma ≤ 500 ms |
| Yanlış kesinti | doğrulanmadan geri alınan / tüm ducking | ≤ %15 (ducking ucuz); tam durmada ≤ %3 |
| Erken kesme | kullanıcı 1.5 s içinde devam eden tur / tüm tur | ≤ %5 |
| Yanıt uzunluğu | konuşulan süre | Medyan ≤ 8 s, p90 ≤ 20 s |
| Tekrar oranı | 30 s içinde aynı isteğin yinelenmesi | ≤ %5 |
| Ara söz sıklığı | tur başına | Ort. ≤ 0.5, hiçbir turda > 3 |
| Yankı süzgeci | Pi'de düşürülen transkript | Yanlış düşürme ≤ %1 |
| Onarım başarısı | hedefli sorudan sonra ilk denemede doğru | ≥ %70 |
| **Okunmaması gereken şeyin sese kaçması** | TTS'e giden metinde URL/UUID/yol/komut deseni sayısı / tur | **0 hedef**; süzgeç yakaladıysa `norm_hit` olarak sayılır, LLM kaçırma oranı ≤ %5 |
| Ekran devri oranı | `screen_handoff` olan turlar / okunması gereken veri olan turlar | ≥ %95 |

Hedefler başlangıç tahminidir. İlk iki hafta veriyi toplayıp kendi medyan ve p90 değerlerimize göre güncelleyin.

---

## (E) Kaçınılacak tuzaklar

1. Yalnız sessizlik eşiğini kısaltmak (Türkçe'de fiil sonda; sürekli bölme).
2. Kesintiyi tamamen kapatmak veya yalnız komuta bağlamak.
3. Ducking'i durdurma sanmak; tamponu 2 s'den uzun tutmamak.
4. Duyulmayan metni bağlamda bırakmak (OpenAI ve LiveKit kırpıyor [okundu]); metin-ses hizalaması kusursuz değil, cümle düzeyi yeter [okundu].
5. "tamam" ve "evet"i körü körüne geri bildirim saymak (asistan soru sorduysa cevaptır).
6. Pi'de yankıyı yalnız zamanlamayla engellemek.
7. Her turda aynı ara söz; dolgu kısa gecikmede de gereksiz [özet].
8. Sonuç gelmeden "gönderdim" demek.
9. Spekülatif turda yan etkili araç çalıştırmak.
10. TTS'te çok sayıda `<break>` veya üç nokta (v3/v4 SSML break desteklemiyor; kararsızlık [okundu]).
11. **Rakamları, kısaltmaları, bağlantıları ve kimlikleri TTS'in normalleştirmesine bırakmak.** ElevenLabs normalleştirme varsayılan açık ama Türkçe kalitesi doğrulanamadı ve ham URL'yi sembol sembol okur [okundu]. `apply_language_text_normalization` yalnız Japonca ve gecikmeli [okundu]. `optimize_streaming_latency` 4 normalleştiriciyi kapatır [okundu]: akış gecikmesi ayarı açıksa süzgeç tek güvenceniz olur.
12. **Süzgeçte aşırı agresif düzenli ifade:** "2.5" sürüm mü ondalık mı, cümle sonu "a.b" alan adı mı; belirsiz olanı olduğu gibi bırak, günlüğe yaz.
13. **Süzgece güvenip LLM komutunu bırakmak** (veya tersi): LLM unutur, süzgeç yanlış pozitif verir; ikisi birlikte.
14. **Kimlik ve anahtarı ekrana yazarken Slack'e gizli değer sızdırmak:** `[[EKRAN]]` blokları Slack'e giderken token/anahtar içeriyorsa maskele; başkalarının gördüğü kanala yazmadan önce onay al.
15. Yanıt uzunluğunu sert "en çok üç cümle" yapmak.
16. Hedefleri ve eşikleri kaynaksız sabitlemek; B bölümündeki sayılar başlangıç değeridir.
17. Gürültüde eşiği düşürmek.
18. Dinlerken asistana "hı hı" söyletmek (yankı giderme zayıfken).

---

## Kaynaklar

- Stivers ve ark. 2009, PNAS: https://www.pnas.org/doi/10.1073/pnas.0903616106 [arama özeti]
- OpenAI Realtime VAD: https://developers.openai.com/api/docs/guides/realtime-vad [okundu]
- OpenAI Realtime konuşmalar: https://developers.openai.com/api/docs/guides/realtime-conversations [okundu]
- OpenAI Realtime komut kılavuzu: https://developers.openai.com/cookbook/examples/realtime_prompting_guide [okundu]
- LiveKit turlar: https://docs.livekit.io/agents/logic/turns/ [okundu, tam sayfa]
- LiveKit tur seçenekleri: https://docs.livekit.io/reference/agents/turn-handling-options/ [okundu]
- LiveKit uyarlamalı kesinti: https://docs.livekit.io/agents/logic/turns/adaptive-interruption-handling/ [okundu]
- LiveKit tur algılayıcı: https://docs.livekit.io/agents/logic/turns/turn-detector/ [okundu]
- LiveKit ayar kılavuzu: https://docs.livekit.io/agents/logic/turns/tuning/ [okundu]
- Pipecat kullanıcı tur stratejileri: https://docs.pipecat.ai/api-reference/server/utilities/turn-management/user-turn-strategies [okundu]
- Vapi konuşma yapılandırması: https://docs.vapi.ai/customization/speech-configuration [okundu]
- Retell gürültü ve kesinti: https://docs.retellai.com/build/handle-background-noise [özet]
- ElevenLabs konuşma akışı: https://elevenlabs.io/docs/eleven-agents/customization/conversation-flow [okundu]
- ElevenLabs TTS en iyi uygulamalar: https://elevenlabs.io/docs/overview/capabilities/text-to-speech/best-practices [okundu]
- ElevenLabs Create speech (apply_text_normalization): https://elevenlabs.io/docs/api-reference/text-to-speech/convert [okundu]
- Deepgram Flux: https://developers.deepgram.com/docs/flux/configuration [okundu]
- Google Conversation Design hatalar: https://developers.google.com/assistant/conversation-design/errors [okundu]
- Alexa SSML başvurusu: https://developer.amazon.com/en-US/docs/alexa/custom-skills/speech-synthesis-markup-language-ssml-reference.html [okundu]
- num2words: https://github.com/savoirfairelinux/num2words [okundu; `tr` dil listesinde]
- NVIDIA NeMo-text-processing: https://github.com/NVIDIA/NeMo-text-processing [açıldı; dil listesi yok, Türkçe doğrulanamadı]
- Dolgu araştırması: https://arxiv.org/html/2507.22352v1 ; https://dl.acm.org/doi/10.1145/3716553.3750792 [özet]

**Doğrulanamayanların kısa listesi:** ChatGPT/Grok/Claude sesli kip/Alexa+/Siri/Sesame/Hume iç davranışları; Gemini Live ayar adları; Moshi sayıları; Pipecat Smart Turn Türkçe; ElevenLabs WebSocket `chunk_length_schedule`, `flush`, önceki/sonraki metin ve karakter zaman damgası; Scribe sözcük güveni; OpenAI `eagerness` azami bekleme saniyeleri; Vapi `numWords` ve ifade listesi varsayılanları; Alexa çok kipli tasarım ve Google üslup sayfaları (404); NeMo ve Sparrowhawk Türkçe desteği; num2words `tr` para/sıra/yıl çıktıları; ElevenLabs'in Türkçe sayı/saat/para normalleştirme kalitesi; Pi 5'te PipeWire yankı giderme başarısı. Uygulamadan önce kendi ortamımızda sınayın.
