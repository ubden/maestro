"""Ses istemcisinin ayarları: ~/sensei/ayar.json içindeki "ses" nesnesi (yoksa varsayılanlar).

Örnek (yalnız değiştirilen anahtarlar yazılır):
  {"ses": {"en_uzun_oturum_sn": 240, "hoparlor": "plughw:CARD=Speaker,DEV=0"}}

Geçersiz değer (yanlış tür, aralık dışı) varsayılana döner ve uyarı listesine yazılır; bozuk dosya
istemciyi durdurmaz.
"""

from .. import ayar as ana_ayar

VARSAYILAN = {
    # Uyandırma sözcüğü (eski kip). Etkin uç kipinde yerel_sozcuk (aşağıda) "Sensei" ve "Maestro"yu tanır.
    "uyandirma_sozcugu": "sensei",
    # Ajanın yerel masa bileti soketi (Maestro ajan/masayerel).
    "masa_soketi": "/run/maestro-ajan/masa.sock",
    # Sigorta: bir konuşmanın (masa WebSocket'inin) en uzun açık kalma süresi. Dolunca bağlantı kapanır;
    # Maestro işi sürdürür, yanıt konsolda ve telefon bildiriminde görünür.
    "en_uzun_oturum_sn": 300,
    # Maestro'dan hiç olay gelmezse (onay beklenmiyorken) bu kadar sn sonra "yanıt vermedi" hatası.
    "sessizlik_sn": 120,
    # Söz gönderildikten sonra kendi sözümüzün panelde görünmesi (kullanici yankısı) en çok bu kadar beklenir.
    "yanki_bekleme_sn": 90,
    # Panel meşgulse sözü sıraya alır ve masa_sira {n} bildirir: yankı beklemesi önündeki her iş için bu kadar uzar
    # (sıradayken oturum sigortası işlemez; sigorta tur başlayınca baştan sayılır).
    "sira_bekleme_sn": 120,
    # Yanıt seslendirilsin mi (panel TTS'i; ses yalnız turu başlatan bağlantıya, yani SENSEI'ye gider).
    "sesli_yanit": True,
    # true: bağlanınca masa_merhaba (karşılamasız) gönderilir; panel bekleyen onay kartlarını bu bağlantıya
    # SESLE okur (her okuma TTS harcar). SENSEI kartı yine onaylayamaz. Varsayılan kapalı: kart yalnız ekranda.
    "kart_sesli_oku": False,
    # ALSA aygıtları; null: kendiliğinden bul (HDMI çıkışları hoparlör sayılmaz).
    # Örnek: "plughw:CARD=Device,DEV=0". arecord -l / aplay -l ile bakılır.
    "mikrofon": None,
    "hoparlor": None,
    # Hata yüzü bu kadar sn gösterilir, sonra uyku.
    "hata_gosterim_sn": 6,
    # Uyandırma (sensei/ses/uyan.py; 0.2.0). Alkış: çift alkış algılayıcısı (hassasiyet 1 seçici … 10 kolay).
    # 0.3.0 (etkin uç): çift alkış SENSEI'yi etkin uç yapar (dinleme buraya gelir); Maestro başka uçta konuşurken
    # sesini keser. Yanlış tetiklemeye karşı muhafazakâr: varsayılan hassasiyet 3 (eskiden 5).
    "uyandirma_alkis": True,
    "alkis_hassasiyet": 3,
    # Gece sessiz saatinde (ayar.json duyuru_sessiz_saat, varsayılan 23-08) alkış dinlensin mi. Sessiz kipte hep kapalı;
    # dokunma her zaman açık.
    "alkis_gece": False,
    # "Sensei" sözcüğü, ESKİ kip (etkin_uc false; uyan.py): VAD kapısı + whisper.cpp doğrulaması. Etkin uç kipinde
    # (varsayılan) bunun yerine "yerel_sozcuk" geçerlidir.
    "uyandirma_sozcuk": True,
    "whisper_ikili": None,          # null: PATH / ~/.local/bin/whisper-cli (yalnız eski kip)
    # pywhispercpp kurulu sanal ortamın python'u; null: ~/.local/share/sensei/venv/bin/python (0.7.0)
    "whisper_python": None,
    "whisper_model": None,          # null: ~/.local/share/sensei/modeller/ggml-tiny.bin
    "silero_model": None,           # null: ~/.local/share/sensei/modeller/silero_vad.onnx (yoksa enerji VAD'i)
    # 0.7.0 yerel uyandırma sözcüğü (etkin uç kipi; sensei/ses/sozcuk.py). true: takip penceresi dışında ses BULUTA
    # GİTMEZ; "Sensei, …" / "Maestro, …" cihazda (Silero VAD + whisper tiny, kalıcı işçi süreç) tanınır, aynı parça
    # buluta aktarılır. Model ya da sanal ortam yoksa sözcük kapalı kalır (dokunma ve alkış sürer; pencere dışında yine
    # bulut yok). false: 0.6.2 davranışı (pencere dışında da konuşma buluta gider, yalnız hitaplı söz tur olur).
    "yerel_sozcuk": True,
    "yerel_sozcuk_maestro": True,   # "Maestro, …" de uyandırır (false: yalnız "Sensei")
    # Gece sessiz saatinde (duyuru_sessiz_saat) ve sessiz kipte de sözcük dinlensin mi (alkıştan bağımsız)
    "yerel_sozcuk_sessizde": True,
    # Yerel uyanıştan sonraki ilk söz bulutun dökümünde de hitapla başlamazsa atılır, pencere kapanır (yanlış uyanma
    # odadaki konuşmayı tura çevirmesin). false: yerel karar yeter.
    "yerel_sozcuk_teyit": True,
    "whisper_is_parcacigi": 3,      # işçinin iş parçacığı (SENSEI'de 1,8 sn parça: 2 → 1,1 sn, 3 → 0,95 sn, 4 → 0,80 sn)
    "vad_esik_db": 12.0,            # enerji VAD'i: gürültü tabanının bu kadar dB üstü konuşma
    # Televizyon açıkken: VAD eşiği bu kadar yükselir, alkış hassasiyeti 2 düşer, "sensei" yalnız ilk sözcükse.
    "tv_kipi": False,
    "tv_esik_db": 8.0,
    # Uyanıştan sonra dinleme penceresi (STT gelene dek: bu sürede konuşma yoksa yanlış uyanma sayılır).
    "dinleme_sn": 5,
    # Tur günlüğü (~/.local/state/sensei/turlar.jsonl; söz metni yazılmaz).
    "tur_gunlugu": True,
    # 0.3.0 etkin uç (Maestro panelinin "aynı anda yalnız bir cihaz dinler" düzeni; sensei/ses/etkin.py). false: eski
    # servis (uyandırma hattı, STT yok).
    "etkin_uc": True,
    # Yerel ses algılayıcı (indirmesiz; televizyondakiyle aynı): tabanın bu kadar dB üstü ve bu düzeyin üstü konuşma.
    "dinleme_esik_db": 10.0,
    "dinleme_min_dbfs": -52.0,
    # Konuşma tanıma (ElevenLabs) bağlantısı bu kadar sn sessizlikte kapanır (gereksiz bulut kullanımı yok).
    "stt_bosta_sn": 10,
    # Takip penceresi (konsolun TAKIP_MS karşılığı): yerel uyandırmadan (dokunma, alkış, istek, hitap devri) ve her
    # yanıttan sonra bu kadar sn hitapsız söz de tura gider; pencere dışında SENSEI etkin uç olsa da yalnız "Sensei, …" /
    # "Maestro, …" ile başlayan söz gider (yoksa odadaki konuşma tur oluyordu).
    # 0.7.1: 40 sn. Ayarlar → SES'ten (ayar.json
    # "dinleme_pencere_sn": 20/40/60) ya da Maestro'nun sensei-ayar köprüsünden seçilir; o varsa bunun yerine geçer.
    "takip_sn": 40,
    # Ses verme (0.7.0; hoparlör takılı olmasa da varmış gibi). true: SENSEI panele her zaman "ses verebilirim" der; panel yanıt sesini (SENSEI'nin kendi ElevenLabs sesi)
    # buraya yollar. Çıkış aygıtı her çalmada kendiliğinden seçilir (USB ses kartı; HDMI hariç); aygıt yoksa ses sessizce
    # atlanır (yüz ve altyazı sürer), adaptör takılınca yeniden başlatmadan ona çalınır. false: 0.6 davranışı (ses yok).
    "hoparlor_ac": True,
    # 0.7.1: kendi sesimiz gerçekten çalarken mikrofon dinlemez; son parça bittikten bu
    # kadar ms sonra (hoparlör yankısı / oda) yeniden dinler.
    "calma_kuyruk_ms": 400,
    # Yerel denetim soketi (ekrandaki mikrofon düğmesi buraya yazar; python3 -m sensei.ses.komut).
    "ses_soketi": "/run/sensei/ses.sock",
}

_ARALIK = {
    "en_uzun_oturum_sn": (10, 3600),
    "sessizlik_sn": (10, 1800),
    "yanki_bekleme_sn": (5, 1800),
    "sira_bekleme_sn": (0, 1800),
    "hata_gosterim_sn": (0, 120),
    "alkis_hassasiyet": (1, 10),
    "vad_esik_db": (3, 40),
    "tv_esik_db": (0, 30),
    "dinleme_sn": (1, 30),
    "dinleme_esik_db": (3, 30),
    "dinleme_min_dbfs": (-80, -20),
    "stt_bosta_sn": (3, 120),
    "takip_sn": (5, 300),
    "whisper_is_parcacigi": (1, 4),
    "calma_kuyruk_ms": (0, 3000),
}
_YOL_ANAHTARLARI = ("mikrofon", "hoparlor", "whisper_ikili", "whisper_python", "whisper_model", "silero_model",
                    "ses_soketi")


def coz(ham):
    """Ham "ses" nesnesi → (ayar sözlüğü, uyarılar). Bilinmeyen anahtar uyarı verir, alınmaz."""
    ayar, uyarilar = dict(VARSAYILAN), []
    if ham is None:
        return ayar, uyarilar
    if not isinstance(ham, dict):
        return ayar, ["ayar.json 'ses' bir nesne değil; varsayılanlar kullanılıyor"]
    for anahtar, deger in ham.items():
        if anahtar not in VARSAYILAN:
            uyarilar.append(f"bilinmeyen ses ayarı: {anahtar}")
            continue
        vars_ = VARSAYILAN[anahtar]
        if anahtar in _ARALIK:
            alt, ust = _ARALIK[anahtar]
            if isinstance(deger, bool) or not isinstance(deger, (int, float)) or not alt <= deger <= ust:
                uyarilar.append(f"{anahtar} {alt}..{ust} arası sayı olmalı; varsayılan {vars_}")
                continue
        elif isinstance(vars_, bool):
            if not isinstance(deger, bool):
                uyarilar.append(f"{anahtar} true/false olmalı; varsayılan {vars_}")
                continue
        elif anahtar in _YOL_ANAHTARLARI:
            if deger is not None and (not isinstance(deger, str) or not deger.strip()):
                uyarilar.append(f"{anahtar} metin (ALSA aygıt adı / dosya yolu) ya da null olmalı")
                continue
        elif not isinstance(deger, str) or not deger.strip():
            uyarilar.append(f"{anahtar} boş olmayan metin olmalı; varsayılan {vars_}")
            continue
        ayar[anahtar] = deger.strip() if isinstance(deger, str) else deger
    return ayar, uyarilar


def yukle():
    """~/sensei/ayar.json → (ayar, uyarılar)."""
    return coz(ana_ayar.yukle().get("ses"))
