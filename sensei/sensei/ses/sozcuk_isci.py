"""SENSEI yerel sözcük işçisi (0.7.0): whisper.cpp tiny ile kısa ses parçasını yazıya döken KALICI süreç.

Ses istemcisi (sensei/ses/sozcuk.py WhisperIsci) bunu pywhispercpp kurulu sanal ortamın python'uyla, düşük öncelikte
(`nice`) başlatır; model bir kez yüklenir, sonra her istek yalnız döküm süresi kadar sürer. Bu betik sensei paketini
İÇE AKTARMAZ (yalnız standart kütüphane + numpy + pywhispercpp): `<venv>/bin/python -I sozcuk_isci.py <model> [iş parçacığı]`.

Ayarlar Maestro Pi'deki maestro-uyan (sunucu/pi/uyan/uyan.py) ile aynıdır: tiny, tr, single_segment, no_context,
suppress_blank, temperature 0, audio_ctx 256, max_tokens 12; 1,1 sn'den kısa ses sıfırla doldurulur.

Sözleşme (ikili, stdin/stdout):
  istek   tek satır JSON {"no": <int>, "bayt": <int>}\\n ardından tam `bayt` uzunluğunda 16 kHz tek kanal s16le PCM
  yanıt   tek satır JSON {"no", "metin", "sure"} (sure: döküm, sn) ya da {"no", "hata"}
  açılış  ilk satır {"hazir": true, "yukleme_sn", "isinma_sn", "surum"} ya da {"hazir": false, "hata"}
stdin kapanınca çıkar. Asıl stdout yalnız bu sözleşmeye ayrılır; Python ve whisper.cpp'nin yazdıkları stderr'e gider
(istemci stderr'i okur ve atar). Metin bu süreçte hiçbir yere yazılmaz; istemci de günlüğe metni değil uzunluğunu yazar.
"""

import json
import os
import sys
import time

EN_AZ_ORNEK = 17600          # whisper en az ~1 sn ister (maestro-uyan ile aynı)
EN_COK_BAYT = 16000 * 2 * 8  # en çok 8 sn ses (istemci ~1,8 sn yollar)
DOKUM = dict(language="tr", single_segment=True, no_context=True, suppress_blank=True, temperature=0.0,
             audio_ctx=256, max_tokens=12)


def main(argv):
    cikis = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)                               # C katmanı dahil başka her çıktı stderr'e
    sys.stdout = sys.stderr
    giris = sys.stdin.buffer

    def yaz(o):
        cikis.write((json.dumps(o, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))

    if len(argv) < 2:
        yaz({"hazir": False, "hata": "kullanım: sozcuk_isci.py <model> [iş parçacığı]"})
        return 2
    model_yolu = argv[1]
    is_parcacigi = max(1, min(4, int(argv[2]))) if len(argv) > 2 else 2
    t0 = time.monotonic()
    try:
        import numpy as np
        from pywhispercpp.model import Model
        try:
            from importlib.metadata import version
            surum = version("pywhispercpp")
        except Exception:                       # noqa: BLE001
            surum = "?"
        if not os.path.isfile(model_yolu):
            raise FileNotFoundError(model_yolu)
        model = Model(model_yolu, n_threads=is_parcacigi, print_realtime=False, print_progress=False,
                      redirect_whispercpp_logs_to=None)
        yukleme = time.monotonic() - t0
        t1 = time.monotonic()
        model.transcribe(np.zeros(EN_AZ_ORNEK, dtype=np.float32), **DOKUM)    # ısınma: ilk döküm yavaş
        isinma = time.monotonic() - t1
    except Exception as e:                      # noqa: BLE001 — her yükleme hatası istemciye bildirilir
        yaz({"hazir": False, "hata": f"{type(e).__name__}: {e}"[:200]})
        return 3
    yaz({"hazir": True, "yukleme_sn": round(yukleme, 3), "isinma_sn": round(isinma, 3), "surum": surum,
         "is_parcacigi": is_parcacigi})
    while True:
        satir = giris.readline()
        if not satir:
            return 0
        no = None
        try:
            istek = json.loads(satir)
            no = istek.get("no")
            n = int(istek.get("bayt") or 0)
            if not 0 < n <= EN_COK_BAYT or n % 2:
                raise ValueError(f"geçersiz uzunluk {n}")
            pcm = giris.read(n)
            if len(pcm) < n:
                return 0
            ses = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
            if len(ses) < EN_AZ_ORNEK:
                ses = np.concatenate([ses, np.zeros(EN_AZ_ORNEK - len(ses), dtype=np.float32)])
            t = time.monotonic()
            parcalar = model.transcribe(ses, **DOKUM)
            metin = " ".join(" ".join(p.text for p in parcalar).split())
            yaz({"no": no, "metin": metin[:160], "sure": round(time.monotonic() - t, 3)})
        except Exception as e:                  # noqa: BLE001 — tek istek hatası süreci düşürmesin
            yaz({"no": no, "hata": f"{type(e).__name__}: {e}"[:160]})


if __name__ == "__main__":
    sys.exit(main(sys.argv))
