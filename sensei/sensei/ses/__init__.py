"""SENSEI ses istemcisi: Maestro'nun masa akışına tarayıcısız bağlanan sesli asistan.

Parçalar:

  bilet.py     ajanın yerel masa bileti soketi (/run/maestro-ajan/masa.sock; Maestro ajan/masayerel/BENIOKU.md)
  baglanti.py  biletle masa WebSocket'i (wss://<tünel>/ws, X-Maestro-Bilet) ve STT jetonu ucu
  tur.py       masa olaylarını bu istemcinin konuşma turu açısından yorumlar (ağsız, saf mantık)
  durum.py     durum makinesi (uyku → dinliyor → anlıyor → düşünüyor → konuşuyor → onay | hata | mik_yok)
               ve ekrandaki yüzü denetim soketiyle süren YuzSurucu
  uc.py        ses uçları: soyut yakalama/çalma, sahte (WAV dosyası / diske yazan) ve ALSA uygulaması
               (arecord/aplay/mpg123), mp3 çözme ve ses zarfı (yüzün çerçeve dalgası)
  istemci.py   bir konuşma turunu baştan sona yürüten SesIstemcisi; "en uzun oturum" sigortası;
               uyandırma için yalnız arayüz noktası (Uyandirici; uygulaması yok)
  dene.py      tanı: python3 -m sensei.ses.dene --metin "…"
  alkis.py     çift alkış algılayıcısı (Maestro ajan/ses/algilayici.go'nun numpy karşılığı; 0.2.0)
  uyan.py      uyandırma hattı: alkış + VAD kapısı + whisper sözcük doğrulayıcı arayüzü (0.2.0; donanımsız sınandı)
  tani.py      donanım tanısı: python3 -m sensei.ses.tani (USB, güç, ALSA, kayıt düzeyi; 0.2.0)
  gunluk.py    tur günlüğü ~/.local/state/sensei/turlar.jsonl (söz metni yazılmaz; 0.2.0)
  etkin.py     (0.3.0) etkin uç istemcisi: kalıcı dinleme bağlantısı (/ws?dinleme=1, uç iletileri), yerel uyandırma
               (dokunma, çift alkış), etkinken indirmesiz tanıma zinciri, yerel kapı, yanıtın ekranda sayfa sayfa gösterimi
  stt.py       (0.3.0) yerel enerji VAD'i (televizyonun YerelVad'ı), ElevenLabs gerçek zamanlı tanıma istemcisi, belirteç
  kapi.py      (0.3.0) yerel yarı çift yönlü kapı (durdurma/hitap sözleri), söz biriktirme kuralları
  komut.py     (0.3.0) yerel denetim soketi /run/sensei/ses.sock ve python3 -m sensei.ses.komut
  sozcuk.py    (0.4.0) yerel uyandırma sözcüğü: hitap eşleme, Silero/enerji konuşma kapısı, parça → denetim → uyanış,
               kalıcı whisper işçisinin istemcisi (pencere dışında ses buluta gitmez)
  sozcuk_isci.py (0.4.0) işçi süreç: pywhispercpp sanal ortamında whisper tiny (sensei paketini içe aktarmaz)
  __main__.py  servis: python3 -m sensei.ses (Type=notify + bekçi; 0.6.0'dan beri etkin)

Kurallar (Maestro tarafının sözleşmesinden): bilet ve tanıma belirteci gizlidir (günlüğe, ekrana, URL'ye yazılmaz;
belirteç yalnız ElevenLabs adresinin sorgusunda); 0.3.0'dan beri etkin uç için TEK kalıcı dinleme bağlantısı açık kalır
(panel bu bağlantıyı "görünür" saymaz, Claude oturumunu açık tutmaz, ses veremeyen uca ses yollamaz); bağlanınca
{"t":"gorunur","v":false} gider; SENSEI hiçbir onay kartını onaylamaz ya da reddetmez (onay_yanit hiç gönderilmez);
söz ve yanıt metni günlüğe yazılmaz (yalnız sözcük sayısı/uzunluk).
"""

SURUM = "0.4.3"
KULLANICI_AJANI = f"SENSEI-ses/{SURUM}"
