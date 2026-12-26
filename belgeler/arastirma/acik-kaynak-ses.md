# Açık kaynak ses asistanı projelerinden öğrenilenler (doğal konuşma üretimi ve algılama)

Kaynaklar Aralık 2026'da okundu. Kapsam: yalnız etkin, yıldızlı, yaygın açık kaynak projeler (depo, kaynak kod, sürüm notu, issue). Karşılaştırılan yapı Maestro'nunki: mikrofon, VAD, akışlı STT, LLM (Claude, araç çağrılı), cümle cümle TTS (ElevenLabs), hoparlör; Türkçe; tarayıcı (WebAudio, tarayıcı AEC) ve Raspberry Pi 5 (ayrı USB mikrofon ve hoparlör).

Okuma işaretleri: [okundu: yol] = depo ya da dosya açılıp okundu (yol depo köküne göredir). [özet] = yalnız özetten/forum yazısından, kaynak kodla doğrulanmadı. [denendi] = kod çalıştırıldı. Yıldız ve tarihler araştırma sırasında GitHub API'den alındı; bugün farklı olabilir; katkıcı sayıları API sayfalamasından çıkarıldığı için "≈" ile verilir.

Ölçüt: >= ~3.000 yıldız ve son 6 ayda etkin. Altında kalan yalnız alanında fiilî standartsa, gerekçesiyle alındı.

---

## Özet (10 madde)

1. Uç nokta için en olgun açık uygulama Pipecat'te: VAD (Silero) + Smart Turn v3 (ses tabanlı, 8 MB ONNX, 23 dil, Türkçe dahil; kendi test kümesinde Türkçe doğruluk %97,10) + konuşma sonrası zaman aşımı. LiveKit'in yeni ses tabanlı tur dedektörü de Türkçe destekliyor ama yerel "v1-mini" modeli özel lisanslı derlenmiş paket.
2. Pipecat'in 1.17'deki en ilginç parçası modelden bağımsız: LLM'in her cevabı ● / ◐ / ○ işaretiyle başlatması (tam / kısa bekle / uzun bekle). Maestro zaten Claude kullanıyor; bu yaklaşım Türkçe için ek model gerektirmeden "kullanıcı cümlesini bitirdi mi" kararını LLM'e verir. Fikir olarak alınabilir, kod bağımlılığı gerekmez.
3. Araya girme için en iyi "yanlış kesintiyi geri alma" LiveKit'te: kullanıcı sesi algılanınca ses çıkışı durdurulmaz, DURAKLATILIR; 2 sn içinde gerçek söz çıkmazsa kaldığı yerden devam eder (`resume_false_interruption`, `false_interruption_timeout=2.0`). Bu mantık kütüphaneden bağımsız olarak uygulanabilir.
4. Bağlamı "duyulan yere" kırpma iki projede de var: LiveKit `forwarded_text`/`synchronized_transcript`, Pipecat `WordCompletionTracker` + `_AssistantTurnInterruptedFrame`. Unmute basit yol seçmiş: kesilen asistan mesajının sonuna "—" ekliyor.
5. Yankı: tarayıcıda `getUserMedia` AEC'i yeterli (Hugging Face speech-to-speech ve RealtimeVoiceChat tarayıcı istemcisi de bunu kullanıyor). Pi'de gerçek çözüm WebRTC AEC3'tür; iki farklı kaynak yöntem veriyor: (a) kendi işlemimizde `process_reverse_stream` + `set_stream_delay_ms` (LiveKit console modu), (b) PulseAudio/PipeWire `echo-cancel` modülü (Linux Voice Assistant belgesi). AYRI USB mik+hoparlörde saat kayması (clock drift) düzeltilmiyor; bunu HF speech-to-speech belgesi açıkça "sınır" diye yazıyor. İki proje (LiveKit 3,0 sn, Unmute 3 sn; aynı gerekçe) AEC ısınma süresi boyunca VAD ile araya girmeyi kapatıyor.
6. Sese uygun metin: LiveKit `filter_markdown`/`filter_emoji` varsayılan açık; Pipecat `StripMarkdown` + `VoiceFormatter`. Pipecat'in sayı/para/tarih genişletmesi `lang="en"` SABİT (Türkçe için kullanılamaz). NVIDIA NeMo-text-processing'de Türkçe YOK. `num2words` Türkçe var ama kelimeleri BOŞLUKSUZ birleştiriyor ("binikiyüzotuzdört") [denendi]; boşluk eklemeden TTS'e verilmemeli.
7. Uyandırma: openWakeWord eğitimi İngilizce'ye kilitli (geliştiricisi bir issue'da söylüyor), Porcupine'in dil listesinde Türkçe yok, microWakeWord "ileri kullanıcı" aşamasında. Türkçe özel ad için ilk akılcı yol: STT çıktısında uyandırma ifadesi eşleştirme (Pipecat `WakePhraseUserTurnStartStrategy`), tarayıcıda zaten tuşla/UI ile başlatma.
8. Yerel Türkçe STT: Whisper ailesi dışında olgun seçenek yok. Parakeet v3, Canary, SenseVoice, Moonshine'un STT'sinde Türkçe yok; Vosk'ta Türkçe küçük model var (35 MB, kalite ölçümü bulunamadı). Pi 5'te Whisper small ~8-10 sn / 30 sn pencere: sohbet için yavaş.
9. Yerel Türkçe TTS: tek Piper sesi `tr_TR-dfki-medium` ve veri kümesi lisansı CC BY-NC-SA (ticari değil). Chatterbox Multilingual (MIT) Türkçe içeriyor ama 0,5 B parametre, Pi 5 için uygun değil. ElevenLabs'ta kalmak mantıklı; yerel TTS yalnız çevrimdışı yedek olabilir.
10. Türkçe'ye özgü tuzaklar: büyük/küçük harf (İ/ı) hatası LiveKit'in `text_transforms.replace` işlevinde hata veriyordu (açık PR #8057); cümle bölücülerin kısaltma ve "3." sıra sayısı listeleri İngilizce odaklı (stream2sentence, sentencex için Türkçe kural desteği doğrulanamadı).

---

## (A) Proje tablosu

Sütunlar: ad | yıldız | son etkinlik (son push / son sürüm) | lisans | Maestro'ya yararı | karar.

### Çerçeveler

| Proje | Yıldız | Son etkinlik | Lisans | Maestro'ya yararı (tek cümle) | Karar |
|---|---|---|---|---|---|
| livekit/agents | 15.426 | 2026-12-01; v1.9.0 (2026-11-25); ≈461 katkıcı | Apache-2.0 | Uç nokta, false-interruption geri alma, AEC ısınma, TTS metin filtreleri için en ayrıntılı referans uygulama. | Derin incele (fikir + küçük parçalar) |
| pipecat-ai/pipecat | 17.554 | 2026-12-01; v1.17.0 (2026-11-22); ≈390 katkıcı | BSD-2-Clause | Tur başlatma/bitirme stratejileri, LLM tur işaretleri, WordCompletionTracker, ses biçimlendirici; Anthropic LLM hizmeti var. | Derin incele (en çok fikir buradan) |
| pipecat-ai/smart-turn | 1.692 (eşik altı; Pipecat'in resmi modeli, fiilî standart açık ses-tabanlı tur modeli) | 2026-11-09 | BSD-2-Clause | Türkçe dahil 23 dil, 8 MB int8 ONNX, CPU'da ~12 ms; VAD sessizliğinden sonra çalışır. | Derin incele; kütüphane olarak kullanılabilir |
| huggingface/speech-to-speech | 13.828 | 2026-12-01; v1.1.0 (2026-10-24); ≈88 katkıcı | Apache-2.0 | "Yumuşak biten tur yeniden açılır" (speculative reopen) + Smart Turn + CancelScope kuşak sayacı + AEC3 istemcisi. | Derin incele (araya girme ve yeniden açma tasarımı) |
| KoljaB/RealtimeSTT | 10.262 | 2026-11-11; v1.2.0; ≈28 katkıcı | Apache-2.0 | faster-whisper tabanlı VAD+STT+uyandırma; "önizleme transkripti" fikri. İngilizce ağırlıklı. | Yalnız fikir |
| KoljaB/RealtimeVoiceChat | 3.882 | 2026-11-12 | Apache-2.0 | Noktalamaya göre dinamik bekleme süresi tablosu; tek kişilik demo. | Yalnız fikir |
| KoljaB/RealtimeTTS | 4.061 | 2026-11-18 | Apache-2.0 | ElevenLabs dahil çoklu TTS motoru, akış cümle bölme (stream2sentence). | Yalnız fikir |
| TEN-framework/ten-framework | 11.250 | 2026-12-01; 0.11.77 (2026-11-24); ≈90 katkıcı | Apache-2.0 + ek koşullar (Agora ile rekabet yasağı) | Çerçeve; Maestro'nun kendi boru hattı var, taşıma gerekmez. | Elendi (lisans koşulu, bağımlılık yükü) |
| TEN-framework/ten-vad | 2.325 | 2026-12-01 | Apache-2.0 + ek koşullar | Silero'dan küçük/hızlı iddialı VAD; lisansta rekabet maddesi. | Elendi (lisans) |
| TEN-framework/ten-turn-detection | 628 | 2026-11-04 | Apache-2.0 + ek koşullar | Qwen2.5-7B tabanlı, yalnız İngilizce+Çince: finished/unfinished/wait sınıfları fikri. | Elendi (7B, Türkçe yok) |
| kyutai-labs/unmute | 1.564 | 2026-09-09; ≈12 katkıcı | MIT | STT'nin "pause_prediction" çıktısıyla uç nokta ve araya girme; kesilen mesaja "—" ekleme. Türkçe desteği doğrulanamadı. | Yalnız fikir |
| kyutai-labs/moshi | 11.626 | 2026-09-09 | Apache-2.0 | Uçtan uca tam çift yönlü model; LLM (Claude) boru hattına uymuyor. | Elendi (mimari uyumsuz) |
| fixie-ai/ultravox | 4.588 | son push 2025-12-12 (~11,5 ay) | MIT | Ses girdili LLM; Claude kullanıyoruz. | Elendi (etkin değil, uyumsuz) |
| vocodedev/vocode-core | 3.808 | son push 2024-11-15 | MIT | - | Elendi (terk edilmiş) |
| bolna-ai/bolna | 839 | 2026-12-01 | MIT | Telefon odaklı. | Elendi (eşik altı) |
| home-assistant/core (Assist) | 92.613 | 2026-12-01 | Apache-2.0 | `assist_pipeline/vad.py` `VoiceCommandSegmenter`: sessizlik 0,7 sn, konuşma 0,3 sn, zaman aşımı 15 sn, sıfırlama 1,0 sn. Yarı çift yönlü (araya girme yok). | Yalnız fikir (eşik değerleri) |
| OHF-Voice/linux-voice-assistant | 733 (eşik altı; rhasspy/wyoming-satellite'ın resmî halefi) | 2026-11-30 | Apache-2.0 | Pi için uygulanabilir AEC kurulumu (PulseAudio/PipeWire modülü), mikrofon ses seviyesi, "stop word", wake word (microWakeWord/openWakeWord). | Derin incele (Pi kurulumu) |
| rhasspy/wyoming-satellite | 1.241 | arşivlendi (son push 2026-01-24) | MIT | - | Elendi (arşiv; halefi LVA) |
| rhasspy/rhasspy3 | 384 | arşiv, 2023-12-26 | MIT | - | Elendi (ölü) |
| HeyWillow/willow | 3.149 | son anlamlı iş 2026-07/08 (yalnız CI/dependabot) | Apache-2.0 | ESP32-S3-BOX donanımı; Pi kurulumuna uymuyor. | Elendi (etkin geliştirme yok) |
| OpenVoiceOS/ovos-core | 304 | 2026-11-27 | Apache-2.0 | - | Elendi (eşik altı) |

### VAD / uç nokta

| Proje | Yıldız | Son etkinlik | Lisans | Maestro'ya yararı | Karar |
|---|---|---|---|---|---|
| snakers4/silero-vad | 10.810 | 2026-11-26; v6.3 (2026-11-23); ≈59 katkıcı | MIT | 6000+ dilde eğitildi (iddia), 8/16 kHz, 32 ms çerçeve başına <1 ms tek CPU iş parçacığı; Pipecat, LiveKit, openWakeWord, HF s2s hepsi bunu kullanıyor. | Derin incele; temel VAD (Pi) |
| ricky0123/vad | 2.086 (eşik altı; tarayıcı Silero'nun fiilî standardı) | 2026-09-12 | ISC | Tarayıcıda WASM/ONNX Silero; v5/v6/legacy model seçimi, `getUserMedia` AEC/NS/AGC açık. | Derin incele (tarayıcı VAD) |
| wiseman/py-webrtcvad | 2.502 | son push 2024-07-04 | belirsiz (NOASSERTION) | - | Elendi (eski, Silero'dan zayıf) |
| TEN VAD / Smart Turn | yukarıda | | | | |
| LiveKit turn detector (model kartı: livekit/turn-detector) | HF beğeni 174 | 2026-02-11 | "LiveKit Model" özel lisans | Metin tabanlı EOU modeli, Türkçe dahil dil listesi; eski eklenti kullanımdan kaldırıldı. | Yalnız fikir (lisans, kullanımdan kalkan yol) |

### Uyandırma

| Proje | Yıldız | Son etkinlik | Lisans | Maestro'ya yararı | Karar |
|---|---|---|---|---|---|
| dscripka/openWakeWord | 2.982 (HA ekosisteminin fiilî standardı) | son push 2025-12-30 (~11 ay) | kod Apache-2.0; hazır modeller CC BY-NC-SA 4.0 | Sentetik veriyle <1 saatte özel kelime (Colab); Pi 3'te tek çekirdekte 15-20 model. Eğitim hattı yalnız İngilizce. | Yalnız fikir; Türkçe için doğrudan kullanılamaz |
| OHF-Voice/micro-wake-word | 983 | 2026-07-06 | Apache-2.0 | ESP32 sınıfı küçük model; eğitimi "çok zor" diyor. | Elendi (eşik altı, zor) |
| k2-fsa/sherpa-onnx (KWS) | 16.364 | 2026-12-01; v2.0.3; ≈307 katkıcı | Apache-2.0 | ONNX'te STT/TTS/VAD/KWS tek paket, Pi dahil birçok platform ve WASM. Türkçe KWS kanıtı bulunamadı. | Derin incele (altyapı); KWS için doğrulanamadı |
| Picovoice/porcupine | 5.032 | 2026-12-01 | sarmalayıcı Apache-2.0; motor kapalı, AccessKey gerekir | Dil listesi: İngilizce, Çince, Fransızca, Almanca, İtalyanca, Japonca, Korece, Portekizce, İspanyolca; Türkçe yok. | Yalnız karşılaştırma |

### Konuşma tanıma (STT)

| Proje | Yıldız | Son etkinlik | Lisans | Türkçe | Karar |
|---|---|---|---|---|---|
| ggml-org/whisper.cpp | 55.740 | 2026-12-01 | MIT | Whisper'ın tr'si | Derin incele (Pi için tek yerel yol) |
| SYSTRAN/faster-whisper | 27.150 | 2026-11-25 | MIT | Whisper'ın tr'si | Derin incele (sunucu/GPU) |
| ufal/whisper_streaming | 3.681 | 2025-11-12 | MIT | Whisper tabanlı | Yalnız fikir (LocalAgreement); README kendisi "SimulStreaming ile değiştirildi" diyor |
| ufal/SimulStreaming | 698 | 2026-11-29 | MIT | Whisper tabanlı; "GPU ≥10 GB önerilir" | Yalnız fikir (AlignAtt) |
| k2-fsa/sherpa-onnx | 16.364 | 2026-12-01 | Apache-2.0 | Çalışma zamanı olarak güçlü; Türkçe model kanıtı yok | Altyapı olarak izle |
| alphacep/vosk-api | 15.302 | 2026-11-30 | Apache-2.0 | `vosk-model-small-tr-0.3` (35,1 MB) mevcut; kalite sayısı bulunamadı | Yedek aday; doğrulanamadı |
| FunAudioLLM/SenseVoice (QwenAudio/SenseVoice) | 9.847 | 2026-09-30 | MIT; model kartı "other" | Yok (zh/en/ja/ko/yue) | Elendi (Türkçe yok) |
| NVIDIA-NeMo (Parakeet/Canary) | 18.801 | 2026-12-01 | Apache-2.0 (kod); modeller CC-BY-4.0 | parakeet-tdt-0.6b-v3 ve canary-1b-v2 listelerinde Türkçe YOK (25 Avrupa dili: bg,hr,cs,da,nl,en,et,fi,fr,de,el,hu,it,lv,lt,mt,pl,pt,ro,sk,sl,es,sv,ru,uk) | Elendi (Türkçe yok) |
| moonshine-ai/moonshine | 11.644 | 2026-11-10 | MIT (eski çok dilli akışsız modeller ticari olmayan) | STT: en, es, de, zh, ja, ko, vi, tl, uk, ar; Türkçe STT yok | Elendi (STT için); TTS tarafı Piper/Kokoro sarmalayıcı |

### TTS ve sese uygun metin

| Proje | Yıldız | Son etkinlik | Lisans | Türkçe | Karar |
|---|---|---|---|---|---|
| rhasspy/piper | 11.340 | arşivlendi 2025-08-26 | MIT | - | Elendi (arşiv; halefi aşağıda) |
| OHF-Voice/piper1-gpl | 6.490 | 2026-11-30 | GPL-3.0 (espeak-ng gömülü) | Tek ses `tr_TR-dfki-medium`; veri lisansı CC BY-NC-SA 4.0 | Yalnız çevrimdışı deneme; ticari kullanıma uygun değil |
| coqui-ai/TTS | 46.290 | son push 2024-08-16 | MPL-2.0 (XTTS-v2 ağırlıkları "other"/CPML) | XTTS-v2 Türkçe destekler (model kartı dil listesi okunmadı) | Elendi (şirket kapandı); çatal idiap/coqui-ai-TTS 2.357 yıldız, 2026-12-01 etkin, yalnız izle |
| hexgrad/kokoro | 10.507 | son push 2025-08-06 | Apache-2.0 | Model kartı yalnız "en"; README dil kodlarında Türkçe yok | Elendi (Türkçe yok) |
| myshell-ai/MeloTTS | 7.740 | 2024-12-24 | MIT | README'de Türkçe yok | Elendi |
| fishaudio/fish-speech | 33.952 | 2026-11-14 | Fish Audio Community/Research License (ticari değil) | S2-pro model kartı dil listesinde "tr" var | Elendi (lisans) |
| SWivid/F5-TTS | 15.705 | 2026-11-26 | kod MIT; hazır modeller CC-BY-NC | Türkçe kanıtı yok | Elendi (lisans) |
| resemble-ai/chatterbox | 28.308 | 2026-11-04 | MIT | Multilingual V3 (0,5 B) listesinde "tr" var | Yalnız fikir; Pi için ağır (GPU gerekir) |
| 2noise/ChatTTS | 40.053 | 2026-04-10 | AGPL-3.0 | zh/en | Elendi |
| NVIDIA/NeMo-text-processing | 520 | 2026-11-30 | Apache-2.0 | TN dilleri: ar de en es fr hi hu hy it ja ko pt ru rw sv vi zh. Türkçe YOK | Elendi (Türkçe yok) |
| google/sparrowhawk | 216 | 2018 (arşiv) | Apache-2.0 | - | Elendi (ölü) |
| savoirfairelinux/num2words | 973 | v0.5.14 (2024-12-16) | LGPL-2.1 | `tr` var (cardinal, ordinal, year, currency) ama çıktı boşluksuz | Kütüphane olarak sarmalayıp kullan (boşluk ekleyerek); LGPL notu |
| espeak-ng/espeak-ng | 7.077 | 2026-11-19 | GPL-3.0 | `tr_rules`, `tr_list` kaynak sözlükleri var (Türkçe fonem kuralları) | Yalnız Piper ile birlikte gelir; ayrıca gerekmez |

### Yankı giderme / ses ön işleme

| Proje | Yıldız | Son etkinlik | Lisans | Maestro'ya yararı | Karar |
|---|---|---|---|---|---|
| WebRTC audio processing (AEC3), freedesktop `pulseaudio/webrtc-audio-processing` (v2.1, 2025-01; son etkinlik 2026-05) | GitLab'da 11 yıldız (sayı temsil etmez; Chromium'un AEC3'ü, PulseAudio ve PipeWire içinde) | | BSD-3-Clause tarzı (tonarino sarmalayıcısı BSD-3) | Yankı gidermenin fiilî standardı; LiveKit `rtc.AudioProcessingModule`, HF s2s `pywebrtc-audio` bunu kullanıyor. | Derin incele (Pi için ana yol) |
| strands-labs/pywebrtc-audio | 25 (düşük; ama HF s2s buna bağlı) | 2026-09-03 | belirsiz | AEC3 Python bağlaması | Yalnız fikir/yedek; küçük proje riski |
| rhasspy/webrtc-noise-gain | 36 | 2026-05-28 | - | Yalnız gürültü bastırma+AGC (AEC değil); LVA bunu kullanıyor | Yalnız fikir |
| xiph/speexdsp | 750 | 2026-12-01 | BSD tarzı | Eski AEC; LVA yorumuna göre WebRTC AEC'den kötü | Yalnız karşılaştırma |
| xiph/rnnoise | 5.988 | son push 2025-02-22 | BSD-3 | Gürültü bastırma, yankı değil | Yalnız fikir |
| Rikorose/DeepFilterNet | 5.146 | 2026-11-06 | MIT/Apache (README) | Gürültü bastırma (LADSPA/PipeWire filtresi), yankı değil | Yalnız fikir |
| SaneBow/PiDTLN | 102 | 2022-01-03 | MIT | Pi için DTLN-aec denemesi | Elendi (terk) |
| respeaker/usb_4_mic_array | 207 | 2025-08-11 | Apache-2.0 | Donanım AEC'li dizi mikrofon firmware araçları | Yalnız donanım seçeneği notu |

---

## (B) Konu başına "en güvenilir uygulama kimde"

| Konu | Önerilen | Neden (kanıt) | İkinci seçenek |
|---|---|---|---|
| Uç nokta (VAD + anlamsal) | Pipecat + Smart Turn v3, ve LLM işaret protokolü | Varsayılan strateji VAD başlat + `TurnAnalyzerUserTurnStopStrategy(LocalSmartTurnAnalyzerV3)` [okundu: src/pipecat/turns/user_turn_strategies.py]; Smart Turn Türkçe 966 örnek, doğruluk %97,10, FP %1,66, FN %1,24 [okundu: Daily blogu]; LLM işaretleri ●/◐/○ [okundu: src/pipecat/turns/user_turn_completion.py]. | LiveKit `TurnDetector` (Türkçe listede; ancak yerel mini model özel lisans) |
| Araya girme | LiveKit | Ses duraklat, 2 sn sonra yanlışsa sürdür; min_duration 0,5, min_words ayarı, `aec_warmup_duration` 3,0 [okundu: livekit-agents/livekit/agents/voice/turn.py, agent_activity.py `_interrupt_by_audio_activity`, agent_session.py:120]. | Pipecat `MinWordsUserTurnStartStrategy` (bot konuşurken N sözcük, değilse 1) |
| Yanlış kesinti geri alma | LiveKit `_pause_enabled` / `_update_paused_speech` / `_on_false_interruption` | Çalmayı duraklatır, geri alınca kaldığı yerden sürer [okundu: agent_activity.py:2711-2724, 5501, 5571]. | HF speech-to-speech yumuşak biten turu yeniden açma (`--speculative_reopen_ms 800`) ve kuşak sayacı iptali |
| Bağlamı duyulan yere kırpma | Pipecat `WordCompletionTracker` + TTS kelime zaman damgası; LiveKit `synchronized_transcript` | İki proje de TTS'in raporladığı konuşulan sözcükleri bağlama yazıyor [okundu: src/pipecat/utils/context/word_completion_tracker.py; agent_activity.py:3759-3810]. Maestro'da ElevenLabs karakter hizalaması var; aynı iş yapılabilir. | Unmute: kesik mesaja "—" ekle (basit) [okundu: unmute/llm/llm_utils.py] |
| Yankı (Pi, ayrı USB) | WebRTC AEC3, referans sinyali kendi oynatma tamponundan | LiveKit konsol modu 10 ms'lik oynatma çerçevelerini `process_reverse_stream`'e veriyor ve `set_stream_delay_ms(girdi+çıktı gecikmesi)` ayarlıyor, "konsol modunda gecikme ayarı sık hata verir" notuyla [okundu: livekit-agents/livekit/agents/cli/_legacy.py:355, 699-705, 770-790]; HF s2s `pywebrtc-audio` AEC3, 16 veya 24 kHz eşit olmalı, saat kayması düzeltilmiyor, AEC varken `--block-mic-during-playback` ile birlikte kullanılamaz [okundu: docs/echo-cancellation.md]. | PulseAudio `module-echo-cancel aec_method=webrtc` veya PipeWire `libpipewire-module-echo-cancel` [okundu: linux-voice-assistant docs/features.md] |
| Yankı (tarayıcı) | `getUserMedia({echoCancellation, noiseSuppression, autoGainControl})` + ısınma süresince araya girmeyi kapatma | HF s2s demo ve RealtimeVoiceChat istemcisi bunu açıyor; Unmute yorumu "en azından Mac'te AEC'in devreye girmesi zaman alıyor, ASR TTS'i duyup botu kesebilir" [okundu: unmute/unmute_handler.py:60-65]. | Yarı çift yönlü kapılama (HF `--block-mic-during-playback`, araya girmeyi kaybettirir) |
| Sese uygun metin | Pipecat `StripMarkdown` + LiveKit `filter_markdown/filter_emoji` mantığı; sayı ve tarih kuralı Maestro'da yazılmalı | Her ikisi akışlı, bölünmüş parça sınırlarında çalışır [okundu: pipecat/utils/text/transforms/strip_markdown.py; livekit voice/transcription/filters.py:103]. Sayı/para/tarih dönüşümleri İngilizce sabit [okundu: transforms/numbers.py, currency.py, dates.py `lang="en"`]. | num2words `tr` + elle boşluk ve ek (-'inci, para birimi) kuralları [denendi] |
| Uyandırma | Pipecat `WakePhraseUserTurnStartStrategy` (STT metni eşleştirme); donanım gerekirse Pi'de LVA'nın yaklaşımı | Türkçe için hazır sözcük modeli yok; openWakeWord eğitimi İngilizce'ye bağlı [okundu: README "Language Support"; issue #181]. | openWakeWord ile İngilizce biçimli yazım ("hey maestro" benzeri) denemesi, doğrulanamadı |
| Yerel Türkçe STT | whisper.cpp / faster-whisper large-v3 (sunucuda) | Whisper large-v3 Common Voice TR'de ~%11,6 WER (bağımsız çalışma, [özet]); Pi 5'te small 8-10 sn/pencere [okundu: whisper.cpp tartışma #89]. | Vosk `small-tr-0.3` (hafif, kalite bilinmiyor) |
| Yerel Türkçe TTS | Yok (ticari kullanıma uygun, Pi 5'te çalışan açık seçenek bulunamadı) | Piper tek Türkçe ses ve veri lisansı ticari olmayan [okundu: HF `tr_TR/dfki/medium/MODEL_CARD`]; diğer Türkçe destekliler ya GPU ya ticari olmayan lisans. | Chatterbox Multilingual (MIT, GPU) |

---

## Ayrıntılı bulgular (istenen 7 başlık)

### 1. Uç nokta ve sıra alma

**Pipecat** (src/pipecat/...):
- VAD varsayılanları: `confidence 0.7`, `start_secs 0.2`, `stop_secs 0.2`, `min_volume 0.6` [okundu: audio/vad/vad_analyzer.py:25-28].
- Smart Turn analizörü: `STOP_SECS = 3` (en kötü durum sessizlik tavanı), `PRE_SPEECH_MS = 500`, `MAX_DURATION_SECONDS = 8` [okundu: audio/turn/smart_turn/base_smart_turn.py:27-29]. Model VAD 200 ms sessizlik görünce çalışır; yeni konuşma gelirse TÜM turu yeniden değerlendirir, yalnız yeni parçayı değil [okundu: smart-turn README].
- `SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=0.6)`: VAD durduktan sonra iki zamanlayıcı (kullanıcı geri dönebilir penceresi ve STT gecikme emniyeti); iki zamanlayıcı ve en az bir transkript gerekir [okundu: turns/user_stop/speech_timeout_user_turn_stop_strategy.py].
- Varsayılan stratejiler: başlat = [VAD, Transcription]; durdur = [Smart Turn v3 analizörü] [okundu: turns/user_turn_strategies.py]. Başlatma `FIRST` (ilk karar veren), durdurma `ALL` (hepsi onaylamalı).
- LLM tabanlı tur tamamlama: sistem istemine eklenen protokol, cevabın ilk karakteri `●` (tam; cevabı konuşulur), `◐` (kısa bekleme: cümle yarım), `○` (uzun bekleme: "bir saniye", düşünüyor). Zaman aşımları `incomplete_short_timeout=5.0`, `incomplete_long_timeout=10.0`; sonra LLM'e "kullanıcıyı nazikçe devam etmeye çağır" istemi gider [okundu: turns/user_turn_completion.py:188-189]. İşaretler "her büyük belirteçleyicide tek belirteç" olduğu için seçilmiş; "dil ne olursa olsun" yazıyor.
- Eager/spekülatif cevap: STT "erken tur sonu" tahmini yaparsa LLM hemen başlar, tahmin geri çekilirse `UserTurnResponseCancelFrame` ile yanıt atılır (`EagerUserTurnStopStrategy`, `SpeculationGate`: açık/tutuyor/atıyor) [okundu: turns/user_stop/eager_user_turn_stop_strategy.py, turns/speculation_gate.py].
- Boşta kalma: `user_idle_timeout`, `user_waiting_timeout` [okundu: turns/user_idle_controller.py].

**LiveKit** (livekit-agents/livekit/agents/voice/turn.py):
- Endpointing: `mode fixed`, `min_delay 0.5`, `max_delay 3.0`; akışlı STT için 0,3 / 2,5; `dynamic` mod üstel ortalama (`alpha 0.9`) [okundu].
- Ön üretim (preemptive generation): varsayılan açık, yalnız LLM (`preemptive_tts False`), `max_speech_duration 10.0`, `max_retries 3` [okundu].
- Silero eklentisi: `min_speech_duration 0.05`, `min_silence_duration 0.55`, `prefix_padding_duration 0.5`, `activation_threshold 0.5` [okundu: livekit-plugins-silero/.../vad.py:63-68].
- Tur dedektörü (yeni): ses + son asistan mesajı okuyan çok kipli model; 14 dil, Türkçe dahil; tam sürüm LiveKit Inference (bulut), yerel `v1-mini` yalnız sesle çalışır, 310-340 MB bellek, CPU'da; "t3/t4g gibi kredili örneklerde zaman aşımı" uyarısı [okundu: docs.livekit.io turn-detector]. Yerel model `livekit-local-inference` paketi; PyPI lisansı `Apache-2.0 AND LicenseRef-LiveKit-Model` [okundu: PyPI meta]. Eski metin tabanlı eklenti "deprecated" [okundu: livekit-plugins-turn-detector/README.md].
- Dil başı `unlikely_threshold` eşikleri ayarlanabilir [okundu: inference/eot/languages.py].

**Diğerleri**:
- Home Assistant `VoiceCommandSegmenter`: `speech_seconds 0.3`, `silence_seconds 0.7`, `timeout_seconds 15.0`, `reset_seconds 1.0` [okundu: homeassistant/components/assist_pipeline/vad.py].
- HF speech-to-speech: `min_speech_ms 384`, `min_silence_ms 64`, `speculative_reopen_ms 800`, `smart_turn_incomplete_delay_ms 600`, `smart_turn_max_wait_ms 2000`, `min_speech_continuation_ms 192` (önerilen eşleşme 384/192); tur izleyici durumları `LISTENING`, `SOFT_ENDED`, `ANSWERING`, `CLOSED` [okundu: README "VAD Parameters", "Smart Turn endpointing"].
- Unmute: STT'nin `pause_prediction` değeri >0,6 ise duraklama (tur biter), bot konuşurken <0,4 ise STT-VAD araya girme [okundu: unmute/unmute_handler.py:340-358, 372-390]; 7 sn sessizlikte `USER_SILENCE_MARKER` [okundu: :57].
- RealtimeVoiceChat: cümle bitti sınıflandırıcısına (`KoljaB/SentenceFinishedClassification`, İngilizce) göre bekleme süresi: noktalama 0,39 / ünlem 0,35 / soru 0,33 / üç nokta 2,3 / bilinmeyen 1,25 sn (hızlı), "çok yavaş" ayarda 0,9 / 0,8 / 0,8 / 3,0 / 1,9 [okundu: code/turndetect.py:245-295].
- Smart Turn bilinen sorun: Hintçe kısa ifadelerde ("theek hai", "haan", "hmm") erken bitirme (issue #18) [okundu: GitHub issue listesi]; Türkçe "tamam", "evet", "hı hı" için benzer risk, ölçülmeli.

Türkçe anlamsal tur desteği: Smart Turn v3 (tr: 966 test örneği, %97,10) [okundu: Daily blogu]; LiveKit TurnDetector (tr listede) [okundu: LiveKit belgesi]; TEN Turn Detection yalnız en/zh [okundu: README]; LLM işareti yöntemi dil bağımsız.

### 2. Araya girme

**Ne sayılır / sayılmaz**:
- LiveKit: `min_duration 0.5` sn konuşma, `min_words` (yalnız STT varsa; `split_words` ile; kodda "çok dilli bölme için TODO" notu), `backchannel_boundary (1.0, 1.0)` sn; adaptif model "uh-huh/tamam/evet" gibi geri bildirimleri ayırır ama LiveKit Cloud API anahtarıyla uzak model çağırır (yerel değil) [okundu: voice/turn.py `InterruptionOptions`, docs adaptive-interruption].
- Pipecat: `MinWordsUserTurnStartStrategy(min_words=N)`: bot konuşmuyorsa 1 sözcük yeter, konuşuyorsa N sözcük şart; ara (interim) transkriptler de sayılır [okundu: turns/user_start/min_words_user_turn_start_strategy.py]. Sözcük sayımı Çince/Japonca için karakter başına [okundu: utils/text/word_count.py]. `user_mute` stratejileri: ilk bot konuşması bitene kadar, fonksiyon çağrısı sürerken, her zaman susturma [okundu: turns/user_mute/].
- HF s2s: `--barge_in_ms` ve `--barge_in_min_confident_speech_ms` asistan konuşurken ayrı, daha yüksek eşik [okundu: README].

**Yanlış kesintide devam**:
- LiveKit: kullanıcı sesi = `audio_output.pause()` + 2,0 sn `false_interruption_timeout`; zamanlayıcı dolarsa `_on_false_interruption` konuşmayı kaldığı yerden sürdürür; gerçek (final) transkript gelirse duraklatılan söz kesin iptal edilir [okundu: voice/agent_activity.py:2710-2724, 5501-5513, 5571-5580].
- HF s2s: turu "yumuşak bitmiş" işaretleyip 800 ms cevap vermeden bekler; konuşma sürerse tur yeni revizyon olarak yeniden açılır, birikmiş ses yeniden gönderilir, eski işin çıktısı atılır [okundu: README].

**Bağlamı duyulan yere kırpma**:
- LiveKit: `playback_ev.synchronized_transcript` varsa o, yoksa `text_out.text`; bağlama `forwarded_text` olarak eklenir [okundu: agent_activity.py:3759-3810, 4353-4377].
- Pipecat: Asistan toplayıcı kesintide `_AssistantTurnInterruptedFrame`'i kuyruğun SONUNA koyar; böylece kullanıcının zaten duyduğu sözcükler bağlama eklendikten sonra tur kapanır [okundu: processors/aggregators/llm_response_universal.py:2263-2285].
- HF s2s: `CancelScope` kuşak (generation) sayacı: iptalde sayaç artar, eski kuşağın LLM/TTS çıktısı "bayat" sayılır ve gönderim döngüsünde atılır [okundu: api/openai_realtime/README.md "Interruption Handling"].
- Unmute: kesintide asistan mesajına `INTERRUPTION_CHAR = "—"` eklenir; yalnız em-dash kalırsa mesaj düşer [okundu: unmute/llm/llm_utils.py:12-32].

### 3. Yankı

- LiveKit: oturum `aec_warmup_duration=3.0` sn: ajan konuşmaya başladıktan sonra bu süre kullanıcı sesiyle araya girme kapalı ("AEC hazır olmadan yankıyla kesilmesin") [okundu: agent_session.py:120, 548-556, `_interrupt_by_audio_activity` içinde kontrol].
- LiveKit yerel konsol AEC: `rtc.AudioProcessingModule(echo_cancellation=True, noise_suppression=True, high_pass_filter=True, auto_gain_control=True)`; oynatma callback'inde 240 örneklik (24 kHz'de 10 ms) çerçeveler `process_reverse_stream`'e; gecikme `set_stream_delay_ms` ile; kod yorumu: "konsol modunda akış gecikmesi ayarı sık hata verir, sessizce devam ediyoruz" [okundu: cli/_legacy.py:355-360, 699-705, 770-790].
- Unmute: ilk 3 sn VAD ile araya girme kapalı (`UNINTERRUPTIBLE_BY_VAD_TIME_SEC = 3`); yalnız ASR sözcüğü kesebilir [okundu: unmute_handler.py:60-65, 354-358].
- HF s2s: `--echo-cancellation` (pywebrtc-audio, AEC3), gürültü bastırma ve kazanç denetimi KAPALI, yüksek geçiren filtre açık; Windows'ta WASAPI; ayrı işlemde ses; 16/16 veya 24/24 kHz; AYRI giriş/çıkış cihazlarında saat kayması düzeltilmez; konuşurken AEC kullanıcı sesini de kısabilir; `--local_audio_block_mic_during_playback` ile birlikte kullanılmaz (o, araya girmeyi kapatır) [okundu: docs/echo-cancellation.md].
- Linux Voice Assistant: PulseAudio `pactl load-module module-echo-cancel source_name=aec_mic aec_method=webrtc` veya PipeWire echo-cancel modülü, sonra `AUDIO_INPUT_DEVICE="aec_mic"`; ayrı mikrofon/hoparlör için `source_master`/`sink_master` (veya `capture.props`/`playback.props` düğüm adları); AEC'li 2 kanallı kayıt (mikrofon + referans) seçeneği [okundu: docs/features.md, breaking_change.md].
- Topluluk deneyimi (LVA #259 yorumları, [özet]): Pulse'ta WebRTC AEC "Speex'ten çok iyi" ama ARM'de belli bir ses seviyesinin üstünde "çöküyor"; AEC'nin uyandırma doğruluğuna katkısı NS+AGC'den yüksek; VoicePE/ReSpeaker-Lite gibi ürünlerde NS yalnız uyandırmaya, ASR'ye yalnız AGC gidiyor. Bunlar forum yorumudur, kodla doğrulanmadı.
- Tarayıcı: RealtimeVoiceChat `echoCancellation: true, noiseSuppression: true` (AGC yorum satırı) [okundu: code/static/app.js:98-100]; ricky0123/vad `echoCancellation, autoGainControl, noiseSuppression` açık [okundu: packages/web/src/real-time-vad.ts]; HF demo aynı [okundu: demo/main.js:1268-1270].
- Metin eşleştirme ile yankı bastırma: incelenen hiçbir projede yankı için metin eşleştirme bulunmadı. RealtimeVoiceChat'taki `text_similarity.py` (SequenceMatcher, eşik 0,95/0,96) yankı için değil, aynı kullanıcı cümlesini çift işlememek için kullanılıyor [okundu].

### 4. TTS'e giden metin

- LiveKit: `DEFAULT_TTS_TEXT_TRANSFORMS = ["filter_markdown", "filter_emoji"]`; `filter_markdown` akışlı, belirsiz sınırlarda tampon tutar (yıldız, alt çizgi, ters tırnak, `[..](..)` bağlantı, `~~`) [okundu: agent_session.py:402, voice/transcription/filters.py]. `text_transforms.replace` ile telaffuz sözlüğü yapılır; Türkçe `İ/ı` büyük-küçük harf eşlemesinde `KeyError` verdiği için açık PR #8057 var (henüz birleşmedi) [okundu: PR gövdesi].
- LiveKit cümle bölücü: `min_sentence_len=20` karakter, `stream_context_len=10` [okundu: tokenize/basic.py:39-40]; blingfire seçeneği.
- Pipecat: `MarkdownTextFilter` 1.14.0'dan beri KULLANIMDAN KALKTI; yerine `strip_markdown` (`StripMarkdown(strip_urls=True)`): kalın/italik, kod, başlık, madde işareti, alıntı, yatay çizgi kaldırılır; bağlantı yalnız etiketine indirgenir; üstü çizili metin tamamen silinir; rakam arası `*` korunur [okundu: utils/text/markdown_text_filter.py, transforms/strip_markdown.py]. Kod/tablo blokları için ayrı metin türü + `skip_text_types` önerilir (bağlamda kalır, sese gitmez).
- Pipecat `VoiceFormatter`: markdown, URL, telefon (rakam rakam), kısaltma ("API" → "A P I"), para birimi, sayılar, yüzde, birimler, e-posta, tarih, özel değiştirmeler; sayılar `num2words(..., lang="en")` ile SABİT İngilizce [okundu: transforms/voice_formatter.py, numbers.py:67-71, currency.py:52-78, dates.py:50]. Türkçe için kullanılamaz; yalnız yapı fikri.
- Pipecat cümle toplama: `match_endofsentence` `sentencex` (dil kodu geçirilir, bilinmeyen kodlarda yedek), liste işaretlerini ("1. ") bölmeden korur, çıkarım için 1 karakter ileri bakış; belirsiz noktalama için tek parça tam metin gerekir [okundu: utils/string.py:145-202, utils/text/simple_text_aggregator.py]. sentencex Türkçe kuralları doğrulanamadı.
- Pipecat TTS yazıları: seslendirilen biçim, kullanıcıya gösterilen biçim ve LLM'in kendi biçimi ayrı tutulur (`tts_text`, `user_facing_text`, `llm_text`) [okundu: word_completion_tracker.py başlığı]. Maestro için: LLM metni bağlamda kalır, TTS'e giden temizlenmiş metin, kırpma "duyulan" metne göre yapılır.
- stream2sentence (RealtimeTTS'in bağımlılığı; 91 yıldız, tek başına eşik altı): `minimum_first_fragment_length=10` karakter, `minimum_later_fragment_length`, `quick_yield_*` seçenekleri, ayırıcılar `.?!;:,\n…)]}。！？؟।۔-`, `force_first_fragment_after_words=30`, kısaltma/ön ek listeleri İngilizce; HOLD/REJECT/SPLIT sınır dedektörü [okundu: stream2sentence/stream2sentence.py:442-460, quick_yield_boundary.py]. Fikir: ilk parça kısa, sonrakiler uzun.
- Moonshine TTS belgesi: "ilk parça cümleden kısa, parçalar yanıt ilerledikçe büyür, Kokoro alt-cümle parçaları çapraz geçişle birleştirilir" [okundu: docs/using/text-to-speech.md].
- Sayı normalizasyonu Türkçe: `num2words` `tr` var [denendi, v0.5.14]: `1234` → "binikiyüzotuzdört", `3` sıra → "üçüncü", `2026` yıl → "ikibinyirmialtı", `1250.5` para → "binikiyüzelli lira elli kuruş" (boşluksuz, "liraellikuruş" biçimine kadar yapışık), `3.14` → "üçvirgülondört", `ordinal_num 15` → "15inci" (yanlış). Yani TTS'e vermeden önce kendi boşluklama/ek (-'inci, -'te) kuralımız şart.
- NeMo-text-processing: Türkçe yok [okundu: dizin listesi]. Sparrowhawk 2018'de arşivlendi. espeak-ng'de Türkçe sözlük kuralları var ama TTS'imiz ElevenLabs.
- Türkçe cümle bölme tuzakları (kodda doğrulanan: İngilizce kısaltma listeleri; Türkçe için çıkarım): "3. gün", "Dr.", "Prof.", "vb.", "vs.", "örn.", "Sn.", saat "14.30", binlik ayraç "1.250,50" nokta/virgül. Bu liste projelerden gelmiyor, bu araştırmanın değerlendirmesidir.

### 5. Uyandırma sözcüğü

- openWakeWord: sentetik (Piper) veriyle özel sözcük, Colab ile "1 saatten kısa"; birkaç bin sentetik örnek, ~30.000 saat negatif veri; hedef FA <0,5/saat, FR <%5; Dinner Party Corpus (~5,5 sa) ile ölçüm; Silero VAD ile eşleştirme (`vad_threshold`) ve Speex gürültü bastırma seçenekleri [okundu: README]. Hazır modeller İngilizce ve CC BY-NC-SA; eğitim hattı İngilizce metin varsayar (olumsuz karşı örnek üretimi vb.), geliştiricisi başka dil için "ana dil konuşanlarla birlikte yapılması gerekir" diyor [okundu: README "Language Support", issue #181]. Türkçe için bildirilmiş deneyim bulunamadı (issue ve tartışma aramasında "Turkish" sonucu yok).
- microWakeWord: "erken sürüm, iyi model eğitmek çok zor", Piper sample generator ile veri [okundu: README].
- Porcupine: dil listesi Türkçe içermiyor; ek diller "ticari müşteriler için duruma göre" [okundu: README].
- Linux Voice Assistant: wake word motoru microWakeWord veya openWakeWord; ayrı "stop" uyandırma sözcüğü (yalnız yanıt/duyuru/zamanlayıcıyı durdurur, medya çalarını durdurmaz) [okundu: docs/features.md, issue #259].
- Pipecat: `WakePhraseUserTurnStartStrategy(phrases, timeout=10.0 | single_activation)` STT metninde ifade arar, uyanık süre zaman aşımı [okundu]. Türkçe ad için akılcı ilk adım; maliyet: STT her an açık (bulut STT için sürekli ücret) ya da Pi'de yerel küçük STT.
- Sherpa-onnx KWS: README anahtar sözcük yakalamayı listeliyor; Türkçe model/örnek kanıtı bulunamadı [okundu: README; kanıt yok].

### 6. Pi 5'te çalıştığı gösterilmiş bileşenler ve ölçülen maliyet

| Bileşen | Ölçüm | Kaynak |
|---|---|---|
| whisper.cpp (4 iş parçacığı, NEON) | tiny encode 1106 ms, base 2480 ms, small 8308 ms, medium 26.4 s (30 sn pencere başına) | [okundu: ggml-org/whisper.cpp tartışma #89, BCM2712 satırları] |
| Moonshine Tiny/Small/Medium Streaming (İngilizce) | 237 / 527 / 802 ms; Whisper Small aynı tabloda 10.397 ms, Whisper Tiny 5.863 ms | [okundu: moonshine docs/moonshine-vs-whisper.md] |
| Silero VAD | 30+ ms'lik parça başına tek CPU iş parçacığında <1 ms (Pi 5'te ölçülmedi) | [okundu: silero-vad README] |
| openWakeWord | Pi 3 tek çekirdekte 15-20 model aynı anda gerçek zamanlı | [okundu: README] |
| Smart Turn v3 | modern CPU 12 ms, düşük maliyetli bulut CPU ~60 ms; Pi 5 ölçümü kaynakta YOK (tahmin: Graviton sınıfına yakın, ölçülmeli) | [okundu: Daily blogu] |
| LiveKit v1-mini tur dedektörü | 310-340 MB bellek; kredili CPU'da zaman aşımı | [okundu: LiveKit belgesi] |
| Piper tr_TR-dfki-medium | 63,2 MB ONNX; Pi 5 hızı için ölçüm bulunamadı | [okundu: HF dosya listesi] |

Sonuç: Pi 5'te güvenle yerel çalışacaklar VAD, uyandırma (İngilizce), Smart Turn (ölçüm sonrası), AEC3. STT ve TTS bulutta kalmalı.

### 7. Bilinen eksikler ve sık şikâyetler (depo/issue kaynaklı)

- Pipecat: MarkdownTextFilter'ın kaldırılması, `UserTurnStrategies` birleştirme kuralları ve Smart Turn stratejilerinin sık değişmesi; 1.17'de eski `user_turn_completion_mixin` modülü kullanımdan kalktı [okundu: CHANGELOG, kaynak].
- LiveKit: adaptif araya girme LiveKit Cloud anahtarı ister; yerel tur dedektörü ve eski eklenti arasında geçiş; açık PR'ler (#8057 Türkçe harf hatası) [okundu].
- Smart Turn: açık issue'lar: giriş biçimi (14 yorum), kısa Hintçe ifadelerde erken bitirme (5), 8 kHz telefon bandı ölçümü yok (4), WebGPU'da nicemlenmiş model hatası (6) [okundu: issue listesi].
- Chatterbox: açık issue'lar "gecikmeyi azaltma" (31 yorum), "yeni diller" (23) [okundu].
- openWakeWord: yalnız İngilizce, hazır modeller ticari olmayan [okundu].
- LVA: "stop word" tam durdurmuyor, TV sohbetinde sürekli tetiklenme (#259, 91 yorum) [okundu].
- HF s2s: AEC'nin kullanıcı sesini kısması, saat kayması [okundu: docs].

---

## (C) Benimsenebilecek somut parçalar

Boyut: S = <1 gün, M = 1-3 gün, L = 1+ hafta.

### Tarayıcı

| Parça | Kaynak | Biçim | Boyut | Not |
|---|---|---|---|---|
| Tarayıcı VAD (Silero WASM) | ricky0123/vad | Kütüphane (ISC) | S | `positiveSpeechThreshold 0.3`, `negativeSpeechThreshold 0.25`, `redemptionMs 1400`, `preSpeechPadMs 800`, `minSpeechMs 400` kaynak varsayılanları; sohbet için `redemptionMs` kısaltılıp Smart Turn'e devredilmeli. Model v5/v6 seçimi var. |
| `getUserMedia` AEC/NS/AGC + AEC ısınma kapısı (3 sn) | LiveKit/Unmute fikri | Fikir | S | Ajan konuşmaya başlayınca ilk ~3 sn yalnız STT sözcüğüyle (VAD ile değil) araya girme. |
| Duraklat-sonra-iptal (false interruption) | LiveKit | Fikir | M | WebAudio çıkış düğümünü duraklat (`AudioContext.suspend` veya kazancı düşür), 2 sn içinde final sözcük gelmezse devam; gelirse iptal. |
| Bağlam kırpma (duyulan metin) | LiveKit/Pipecat | Fikir | M | ElevenLabs karakter hizalamasıyla oynatılan sürenin karşılığı metin; sonuna "—" (Unmute) opsiyonel. |
| LLM tur işaretleri ●/◐/○ | Pipecat | Fikir (istemi kopyala, Claude'a uyarla) | M | `USER_TURN_COMPLETION_INSTRUCTIONS` metnini Türkçe örneklerle yeniden yaz; Claude akışında ilk karakter okunur; ◐ ise 5 sn, ○ ise 10 sn sonra "devam et" istemi. |
| Smart Turn v3 WASM/ONNX | pipecat-ai/smart-turn | Kütüphane (BSD-2) | M-L | Tarayıcıda ONNX Runtime Web ile 8 MB model mümkün, ancak issue "WebGPU'da nicemlenmiş model hatası" var; CPU/WASM yolu denenmeli. Ya da sunucuda çalıştır. |
| Markdown/emoji temizliği | LiveKit `filter_markdown` mantığı | Fikir | S | Akışlı, sınırda tampon tutan temizleyici; mevcut kodla karşılaştırın. |

### Raspberry Pi 5

| Parça | Kaynak | Biçim | Boyut | Not |
|---|---|---|---|---|
| Silero VAD (ONNX) | snakers4/silero-vad | Kütüphane (MIT) | S | 16 kHz, 32 ms çerçeve. |
| WebRTC AEC3 | WebRTC APM (LiveKit `rtc.AudioProcessingModule`, `pywebrtc-audio`, PulseAudio/PipeWire modülü) | Kütüphane veya OS modülü (BSD) | M | Kendi sürecimizde oynatıyorsak referansı biz veririz (10 ms çerçeve + gecikme); aksi halde PipeWire `echo-cancel`. ÖNEMLİ: ayrı USB cihazlarda saat kayması riski; mümkünse tek USB konferans mikrofon/hoparlör (aynı klok) veya XMOS/ReSpeaker sınıfı donanım AEC. |
| Araya girme mantığı | LiveKit + HF s2s | Fikir | M | Duraklat/devam + kuşak sayacı iptali (`CancelScope` benzeri). |
| Smart Turn v3 | pipecat-ai/smart-turn | Kütüphane (BSD-2) | M | Ölçüm gerekir; 8 MB int8. |
| "Stop" kelimesi | LVA mantığı | Fikir | M | İngilizce microWakeWord/openWakeWord ile "stop" yalnız konuşmayı durdurur (medyayı değil); Türkçe "dur" modeli yok. |
| Uyandırma | STT metin eşleştirme (Pipecat fikri) | Fikir | M | Türkçe için hazır model yok; ya da düğme/PTT. |
| Türkçe sayı/tarih/para normalizasyonu | num2words `tr` + kendi sarmalayıcı | Kütüphane (LGPL-2.1; dinamik kullanım) | M | Boşluk, ek, ondalık ve binlik ayraç kuralları; birim testi. LGPL: kütüphaneyi değiştirmeden kullanıp bağlantılı dağıtmak serbest; yine de hukuk gözden geçirme. |

Lisans engelleri: TEN VAD/framework (Agora rekabet koşulu), LiveKit yerel tur modeli (özel model lisansı), openWakeWord hazır modelleri (CC BY-NC-SA), Piper Türkçe sesi (CC BY-NC-SA veri), Fish Speech / F5-TTS ağırlıkları (ticari olmayan), XTTS-v2 (CPML), piper1-gpl ve espeak-ng (GPL-3.0; ağ üzerinden kullanımda sorun yok ama gömmede GPL), num2words LGPL.

---

## (D) Denetim soruları

Ses yolunu değiştirirken bu soruları sorun.

1. Uç nokta kararı yalnız VAD sessizliği mi, yoksa anlamsal (ses modeli veya LLM işareti) bir ikinci katman var mı?
2. "Hımm", "şey", "yani" gibi dolgu sözcüklerden ve cümle ortası duraklamadan sonra yeniden konuşma, mevcut turu yeniden AÇIYOR mu (HF `speculative_reopen_ms 800` ve Pipecat "tüm turu yeniden çalıştır")?
3. VAD durduktan sonra STT final gelmeden LLM başlatılıyor mu (ön üretim) ve kullanıcı devam edince o üretim atılıp yeniden başlatılıyor mu (LiveKit `max_retries 3`, `max_speech_duration 10`)?
4. Kullanıcı "bir saniye", "dur bir düşüneyim" dediğinde ajan 10 sn susuyor mu; sonra nazik bir "devam" istemi atıyor mu (○ davranışı)?
5. Ajan konuşurken kullanıcı sesi algılanınca çıkış DURAKLATILIYOR mu, yoksa hemen iptal mi? Yanlış alarmda (2 sn içinde söz yoksa) kaldığı yerden devam ediyor mu?
6. Araya girme için en az sözcük/süre eşiği var mı (LiveKit 0,5 sn, Pipecat N sözcük)? "Tamam", "evet", "hı hı" geri bildirimleri ajanı kesiyor mu?
7. Ajan konuşmasının ilk ~3 saniyesinde VAD ile araya girme kapalı mı (AEC ısınma)? Tarayıcıda ve Pi'de ayrı ayrı?
8. Kesintide konuşma bağlamına yalnız KULLANICININ DUYDUĞU metin yazılıyor mu? Hizalama ElevenLabs karakter zaman damgasından mı, yoksa tahminle mi? İptal edilen cümlenin kuyruktaki ses parçaları atılıyor mu (kuşak sayacı)?
9. Eski kuşağın geç gelen TTS ses parçası yeni cevabın içine karışabiliyor mu?
10. Pi'de AEC var mı? Referans sinyali hoparlöre giden aynı tampondan mı; gecikme ayarı (`stream delay`) yapılıyor mu; mikrofon ve hoparlör aynı USB klokunda mı?
11. AEC açıkken "mikrofonu oynatma sırasında kapat" (yarı çift yönlü) ile birlikte mi çalışıyor? (HF: ikisi birlikte kullanılamaz, araya girmeyi öldürür.)
12. Tarayıcıda `echoCancellation/noiseSuppression/autoGainControl` açık mı ve oynatma, AEC'nin referans yolu üzerinden (aynı `AudioContext`/`<audio>`) mı çalınıyor?
13. TTS'e giden metinden markdown, bağlantı, emoji, kod bloğu, üstü çizili metin ayıklanıyor mu; bu ayıklama akışlı ve parça sınırlarında güvenli mi (`**kalın` iki parçaya bölününce)?
14. Sayılar, saatler, tarihler, para ve yüzdeler Türkçe okunuşa çevriliyor mu (kendi kuralı ya da num2words `tr` + boşluklama)? "3. gün", "14.30", "1.250,50 TL" ve "%15" test edildi mi?
15. Türkçe büyük/küçük harf (İ/ı, I/i) hataları var mı: `lower()`/`upper()` yerine locale-bilinçli eşleme, regex IGNORECASE ve sözlükte "İ" (LiveKit PR #8057 örneği)?
16. Cümle bölücü Türkçe kısaltmalarda ("Dr.", "Prof.", "vb.", "vs.", "örn.", "Sn.") ve sıra sayılarında ("3.") yanlış bölüyor mu? İlk TTS parçası ne kadar kısa (stream2sentence 10 karakter, LiveKit 20 karakter, sonra büyüyen)?
17. Ardışık cümleler arasında ilk-ses-gecikmesi ölçülüyor mu; ilk cümle için "kısa ilk parça, sonra uzun" politikası var mı?
18. Uyandırma/başlatma: Türkçe özel ad için çözüm ne (düğme, STT metin eşleştirme, İngilizce biçimli yazım)? Yanlış uyanma saatlik sayılıyor ve kayda alınıyor mu?
19. Pi 5'te her bileşenin (VAD, Smart Turn, AEC, uyandırma) CPU/bellek ve gecikme ölçümü var mı? Bulut STT/TTS kopunca davranış tanımlı mı?
20. Kullanıcı hiç konuşmayınca (boşta kalma) ve LLM araç çağrısı sürerken mikrofon/araya girme davranışı tanımlı mı (Pipecat `user_idle`, `user_mute` stratejileri: fonksiyon çağrısı sırasında susturma)?

---

## (E) Doğrulanamayanlar ve yöntem notu

Doğrulanamadı / kanıt bulunamadı:
- Smart Turn v3'ün Raspberry Pi 5'teki çalışma süresi (kaynakta Pi ölçümü yok; yalnız modern CPU 12 ms ve AWS örnekleri).
- LiveKit yerel `v1-mini` tur dedektörünün Türkçe doğruluğu (belgede dil listesinde; sayı yok) ve Pi 5'te çalışıp çalışmadığı (kaynak derlenmiş paket, mimari desteği kontrol edilmedi).
- Smart Turn'ün Türkçe için ayrıntılı hata türü (kısa "tamam/evet" gibi geri bildirimlerde davranış) ölçümü; yalnız toplam (%97,10) var.
- sentencex'in Türkçe kural desteği ve Türkçe kısaltma listesi.
- Unmute (Kyutai STT) Türkçe desteği (README dil bilgisi okunamadı); Moshi İngilizce/Fransızca varsayımı kanıtlanmadı.
- Vosk `small-tr-0.3`'ün WER değeri; sherpa-onnx'te Türkçe STT/KWS modeli; Piper dışında Türkçe yerel TTS'in Pi 5 hızı.
- TEN framework, Pipecat, LiveKit için üretimde kullanan kurum listeleri: depo README'lerinde kanıt bulunamadı.
- XTTS-v2'nin Türkçe desteği model kartı dil alanında okunmadı (alan boş geldi); tabloda bu yüzden "okunmadı" yazar.
- LiveKit'in `AdaptiveInterruptionDetector` modelinin yerelde çalıştırılabilir bir sürümü: bulunamadı (bulut anahtarı ister).
- Home Assistant Assist'in araya girme/yankı davranışı: yarı çift yönlü varsayımı kodla doğrulanmadı.
- Porcupine'in Türkçe özel anahtar sözcük eğitimi (İngilizce modelle yazım yaklaşımı) denenmedi, yazılmadı.

Yöntem: GitHub API (`gh api`) ile yıldız, push tarihi, lisans, sürüm ve katkıcı sayısı; seçili depoları `--depth 1` klonlayıp kaynak koddan değerler alındı (`livekit/agents`, `pipecat-ai/pipecat`, `pipecat-ai/smart-turn`, `KoljaB/RealtimeSTT`, `KoljaB/RealtimeVoiceChat`, `KoljaB/stream2sentence`, `huggingface/speech-to-speech`, `kyutai-labs/unmute`, `OHF-Voice/linux-voice-assistant`, `rhasspy/wyoming-satellite`, `dscripka/openWakeWord`, `OHF-Voice/micro-wake-word`, `TEN-framework/ten-turn-detection`, `NVIDIA/NeMo-text-processing`); Hugging Face API ile model kartı dil listeleri; LiveKit ve Daily belgeleri; `num2words` 0.5.14 yerel denemesi. Web araması yalnızca Whisper Türkçe WER için genel bir sorguydu (kişi/proje bilgisi gönderilmedi); oradaki sayılar [özet] kabul edilmelidir: Whisper large-v3 Common Voice Türkçe ~%11,6 WER ve ISSAI setinde ~%18,8 WER (bir akademik makale), Whisper turbo'nun Türkçe'de belirgin kötüleştiği (forum paylaşımı).

Yıldız eşiğinin altındaki ama alındığı için gerekçesi yazılanlar: pipecat-ai/smart-turn (Pipecat'in resmî modeli, tek açık ses-tabanlı tur dedektörü), OHF-Voice/linux-voice-assistant (HA'nın resmî Pi uydusu), ricky0123/vad (tarayıcı Silero'nun fiilî standardı), openWakeWord (HA ekosisteminin fiilî uyandırma standardı; ancak son 6 ayda push yok, bu yüzden "yalnız fikir").
