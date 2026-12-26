"""Ses donanımı tanısı: python3 -m sensei.ses.tani [--cal] [--sure 5] [--json] [--ayrinti]

Mikrofon ve hoparlör takılınca tek komut; şunları koşar ve yorumlar:
  USB ağacı (lsusb -t), son çekirdek iletileri (usb/snd), güç (get_throttled, EXT5V_V, usb_max_current_enable),
  ALSA kartları (/proc/asound/cards, arecord -l, aplay -l), USB ses akışlarının örnekleme hızları
  (/proc/asound/card*/stream0), paketler (alsa-utils, mpg123, numpy, scipy, aiohttp, onnxruntime, pipewire) ve
  uyandırma dosyaları (whisper-cli, ggml-tiny.bin, silero_vad.onnx).
Mikrofon varsa --sure sn (varsayılan 5) kayıt alır (yalnız bellekte; diske yazmaz) ve ölçer: RMS, tepe, kırpılma
oranı, gürültü tabanı (100 ms pencerelerin %10'luk dilimi), DC kayması, konuşma payı (%90'lık dilim).
Hoparlör varsa ses ÇALMAZ; yalnız --cal verilirse 1 sn 440 Hz (-12 dBFS) deneme sesi çalar.
Sonunda "HAZIR" ya da eksikler listesi ve önerilen ayar.json ses aygıtları.

Çıkış: 0 hazır (mikrofon ve hoparlör var, kritik eksik yok), 1 eksik var, 2 kullanım hatası.
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np

from . import uc
from .uyan import varsayilan_model_yollari
from ..veri import guc_coz

PAKETLER = ("alsa-utils", "mpg123", "python3-numpy", "python3-aiohttp", "python3-scipy", "python3-onnxruntime",
            "pipewire", "wireplumber", "usbutils")
GEREKLI_PAKET = ("alsa-utils", "mpg123", "python3-numpy", "python3-aiohttp")
EXT5V_ESIK = 4.95
KIRPILMA_ESIK = 0.001          # örneklerin %0,1'i tam ölçekteyse kazanç çok yüksek
SESSIZ_DBFS = -70.0            # bütün kayıt bundan sessizse mikrofon kapalı/sessiz olabilir


def _komut(argv, sure=10):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=sure)
        return p.returncode, (p.stdout or "") + (p.stderr if p.returncode else "")
    except FileNotFoundError:
        return 127, f"{argv[0]}: yok"
    except (OSError, subprocess.SubprocessError) as e:
        return 1, f"{argv[0]}: {type(e).__name__}"


def _oku(yol):
    try:
        with open(yol, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def cekirdek_iletileri(n=40):
    for argv in (["dmesg"], ["sudo", "-n", "dmesg"], ["journalctl", "-k", "-n", str(n), "--no-pager", "-q"]):
        kod, cikti = _komut(argv)
        if kod == 0 and cikti.strip():
            return cikti.strip().splitlines()[-n:]
    return []


def akis_hizlari(kok="/proc/asound"):
    """USB ses akışları: {kart: {"calma": [hızlar], "yakalama": [hızlar]}} (stream0 'Rates:' satırları)."""
    sonuc = {}
    for yol in sorted(glob.glob(os.path.join(kok, "card*", "stream*"))):
        kart = os.path.basename(os.path.dirname(yol))
        yon = None
        for satir in _oku(yol).splitlines():
            s = satir.strip()
            if s.startswith("Playback:"):
                yon = "calma"
            elif s.startswith("Capture:"):
                yon = "yakalama"
            elif s.startswith("Rates:") and yon:
                hizlar = [int(x) for x in re.findall(r"\d+", s)]
                sonuc.setdefault(kart, {}).setdefault(yon, [])
                sonuc[kart][yon] = sorted(set(sonuc[kart][yon]) | set(hizlar))
    return sonuc


def paketler():
    durum = {}
    for p in PAKETLER:
        kod, cikti = _komut(["dpkg-query", "-W", "-f", "${Status} ${Version}", p])
        durum[p] = cikti.split()[-1] if kod == 0 and "install ok installed" in cikti else None
    return durum


def uyandirma_dosyalari():
    whisper = shutil.which("whisper-cli") or next((y for y in (os.path.expanduser("~/.local/bin/whisper-cli"),
                                                               "/usr/local/bin/whisper-cli") if os.path.exists(y)), None)
    model = next((y for y in varsayilan_model_yollari() if os.path.exists(y)), None)
    silero = os.path.expanduser("~/.local/share/sensei/modeller/silero_vad.onnx")
    return {"whisper_cli": whisper, "whisper_model": model,
            "silero_model": silero if os.path.exists(silero) else None}


def guc():
    _, t = _komut(["vcgencmd", "get_throttled"])
    _, v = _komut(["vcgencmd", "pmic_read_adc", "EXT5V_V"])
    _, u = _komut(["vcgencmd", "get_config", "usb_max_current_enable"])
    kod = None
    m = re.search(r"0x[0-9a-fA-F]+", t)
    if m:
        kod = int(m.group(0), 16)
    volt = None
    m = re.search(r"=([\d.]+)V", v)
    if m:
        volt = float(m.group(1))
    usb = None
    m = re.search(r"=(\d+)", u)
    if m:
        usb = int(m.group(1))
    simdi, gecmis = guc_coz(kod)
    return {"throttled": t.strip().split("=")[-1] if t else None, "simdi": simdi, "gecmis": gecmis, "ext5v": volt,
            "usb_max_current_enable": usb}


def olc(pcm, hiz=uc.YAKALAMA_HIZI):
    """s16le mono PCM → düzey ölçüleri (dBFS)."""
    a = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float64)
    if a.size == 0:
        return {"ornek": 0}
    x = a / 32768.0

    def db(v):
        return round(20 * np.log10(v), 1) if v > 1e-9 else -120.0
    n = max(1, int(hiz * 0.1))
    k = len(x) // n
    pencere = np.sqrt((x[: k * n].reshape(k, n) ** 2).mean(axis=1)) if k else np.array([np.sqrt((x ** 2).mean())])
    return {
        "ornek": int(a.size), "sure_sn": round(a.size / hiz, 2),
        "rms_dbfs": db(float(np.sqrt((x ** 2).mean()))),
        "tepe_dbfs": db(float(np.abs(x).max())),
        "kirpilma_orani": round(float((np.abs(a) >= 32766).mean()), 5),
        "gurultu_tabani_dbfs": db(float(np.percentile(pencere, 10))),
        "konusma_payi_dbfs": db(float(np.percentile(pencere, 90))),
        "dc": round(float(x.mean()), 5),
    }


def kayit_al(aygit, sure):
    """arecord ile `sure` sn kayıt (bellekte). Döner: (pcm, hata)."""
    argv = ["arecord", "-q", "-D", aygit, "-f", "S16_LE", "-r", str(uc.YAKALAMA_HIZI), "-c", "1", "-t", "raw",
            "-d", str(int(sure))]
    try:
        p = subprocess.run(argv, capture_output=True, timeout=sure + 10)
    except FileNotFoundError:
        return b"", "arecord yok (apt install alsa-utils)"
    except subprocess.TimeoutExpired:
        return b"", "arecord zaman aşımı"
    if p.returncode != 0 or not p.stdout:
        return p.stdout, (p.stderr.decode("utf-8", "replace").strip().splitlines() or ["kayıt yok"])[-1][:160]
    return p.stdout, ""


def ton_cal(aygit, hz=440.0, sure=1.0, dbfs=-12.0):
    t = np.arange(int(uc.CALMA_HIZI * sure)) / uc.CALMA_HIZI
    kenar = np.minimum(1.0, np.minimum(t, t[::-1]) / 0.02)
    x = (10 ** (dbfs / 20)) * np.sin(2 * np.pi * hz * t) * kenar
    pcm = (x * 32767).astype("<i2").tobytes()
    try:
        p = subprocess.run(["aplay", "-q", "-D", aygit, "-t", "raw", "-f", "S16_LE", "-r", str(uc.CALMA_HIZI), "-c",
                            "1", "-"], input=pcm, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as e:
        return f"çalınamadı: {type(e).__name__}"
    return "çalındı" if p.returncode == 0 else f"aplay hata ({p.returncode}): " + \
        p.stderr.decode("utf-8", "replace").strip()[:160]


def tani(cal=False, sure=5.0, ayrinti=False):
    from . import ayar as ses_ayar
    ayar, _ = ses_ayar.yukle()
    r = {"usb": _komut(["lsusb", "-t"])[1].strip().splitlines(), "guc": guc(),
         "kartlar": _oku("/proc/asound/cards").strip().splitlines(),
         "arecord_l": _komut(["arecord", "-l"])[1].strip().splitlines(),
         "aplay_l": _komut(["aplay", "-l"])[1].strip().splitlines(), "akislar": akis_hizlari(),
         "paketler": paketler(), "uyandirma": uyandirma_dosyalari()}
    cek = cekirdek_iletileri()
    r["cekirdek"] = cek if ayrinti else [s for s in cek if re.search(r"usb|snd|audio|uac", s, re.I)][-15:]
    aygitlar = uc.aygitlari_oku()
    r["aygitlar"] = [{"alsa": a.alsa, "ad": a.ad, "calma": a.calma, "yakalama": a.yakalama, "hdmi": a.hdmi}
                     for a in aygitlar]
    mik = uc.mikrofon_bul(ayar["mikrofon"], aygitlar)
    hop = uc.hoparlor_bul(ayar["hoparlor"], aygitlar)
    r["mikrofon"], r["hoparlor"] = mik, hop
    eksik, uyari = [], []
    if mik:
        pcm, hata = kayit_al(mik, sure)
        r["kayit"] = olc(pcm) if pcm else None
        if hata:
            eksik.append(f"mikrofon açılamadı ({mik}): {hata}")
        elif r["kayit"]:
            k = r["kayit"]
            if k["kirpilma_orani"] > KIRPILMA_ESIK:
                uyari.append(f"kırpılma %{k['kirpilma_orani'] * 100:.2f}: mikrofon kazancı yüksek (alsamixer)")
            if k["tepe_dbfs"] < SESSIZ_DBFS:
                uyari.append("kayıt neredeyse sessiz: mikrofon kapalı (mute) ya da kazanç çok düşük")
            if k["gurultu_tabani_dbfs"] > -45:
                uyari.append(f"gürültü tabanı yüksek ({k['gurultu_tabani_dbfs']} dBFS): alkış/VAD eşikleri zorlanır")
    else:
        eksik.append("mikrofon yok (ALSA'da yakalama aygıtı yok; USB mikrofon takılı mı? lsusb)")
    if hop:
        r["cal"] = ton_cal(hop) if cal else "çalınmadı (--cal ile 1 sn 440 Hz)"
    else:
        eksik.append("hoparlör yok (HDMI dışında çalma aygıtı yok; USB hoparlör takılı mı?)")
    g = r["guc"]
    if g["simdi"]:
        eksik.append("güç: ŞU AN " + ", ".join(g["simdi"]) + " (adaptör yetersiz; USB ses aygıtı kopabilir)")
    elif g["gecmis"]:
        uyari.append("güç: açılıştan beri " + ", ".join(g["gecmis"]))
    if g["ext5v"] is not None and g["ext5v"] < EXT5V_ESIK:
        uyari.append(f"5 V giriş {g['ext5v']:.2f} V (< {EXT5V_ESIK}): 27 W adaptör önerilir")
    if g["usb_max_current_enable"] == 0:
        uyari.append("usb_max_current_enable=0: 5V/5A adaptör algılanmazsa USB'ye toplam 600 mA")
    for p in GEREKLI_PAKET:
        if not r["paketler"].get(p):
            eksik.append(f"paket eksik: {p} (sudo apt install {p})")
    u = r["uyandirma"]
    py = ayar.get("whisper_python")
    u["whisper_python"] = py if py and os.access(py, os.X_OK) else None
    if not (u["whisper_cli"] or u["whisper_python"]) or not u["whisper_model"]:
        uyari.append("\"sensei\" sözcüğü doğrulanamaz (whisper-cli ya da pywhispercpp ve ggml-tiny.bin yok): yalnız "
                     "çift alkışla uyanır")
    if not u["silero_model"]:
        uyari.append("Silero VAD modeli yok: basit enerji VAD'i kullanılır")
    r["eksik"], r["uyari"] = eksik, uyari
    r["hazir"] = not eksik
    oneri = {}
    if mik:
        oneri["mikrofon"] = mik
    if hop:
        oneri["hoparlor"] = hop
    r["onerilen_ayar"] = {"ses": oneri} if oneri else None
    return r


def yazdir(r):
    def baslik(s):
        print(f"\n== {s}")
    baslik("USB ağacı (lsusb -t)")
    for s in r["usb"][:20]:
        print("  " + s)
    baslik("Güç")
    g = r["guc"]
    print(f"  get_throttled={g['throttled']}  şu an: {', '.join(g['simdi'] or []) or 'sorun yok'}  "
          f"açılıştan beri: {', '.join(g['gecmis'] or []) or 'yok'}")
    print(f"  EXT5V_V={g['ext5v']} V  usb_max_current_enable={g['usb_max_current_enable']}")
    baslik("ALSA kartları")
    for s in r["kartlar"] or ["(yok)"]:
        print("  " + s)
    baslik("Aygıtlar (HDMI hoparlör sayılmaz)")
    for a in r["aygitlar"] or [{"alsa": "(yok)", "ad": "", "calma": False, "yakalama": False, "hdmi": False}]:
        print(f"  {a['alsa']:<32} {a['ad'][:24]:<24} {'çalma ' if a['calma'] else ''}"
              f"{'yakalama ' if a['yakalama'] else ''}{'(HDMI)' if a['hdmi'] else ''}")
    if r["akislar"]:
        baslik("USB ses akışları: örnekleme hızları")
        for kart, d in r["akislar"].items():
            print(f"  {kart}: çalma {d.get('calma') or '-'}  yakalama {d.get('yakalama') or '-'}")
    if r["cekirdek"]:
        baslik("Çekirdek iletileri (usb/snd)")
        for s in r["cekirdek"]:
            print("  " + s[:150])
    baslik("Paketler")
    print("  " + "  ".join(f"{p}={v or 'YOK'}" for p, v in r["paketler"].items()))
    u = r["uyandirma"]
    print(f"  whisper-cli: {u['whisper_cli'] or 'yok'}  pywhispercpp python: {u.get('whisper_python') or 'yok'}  "
          f"model: {u['whisper_model'] or 'yok'}  silero: {u['silero_model'] or 'yok'}")
    baslik("Mikrofon")
    print(f"  {r['mikrofon'] or 'YOK'}")
    if r.get("kayit"):
        k = r["kayit"]
        print(f"  {k['sure_sn']} sn kayıt: RMS {k['rms_dbfs']} dBFS, tepe {k['tepe_dbfs']} dBFS, kırpılma "
              f"%{k['kirpilma_orani'] * 100:.3f}, gürültü tabanı {k['gurultu_tabani_dbfs']} dBFS, konuşma payı "
              f"{k['konusma_payi_dbfs']} dBFS, DC {k['dc']}")
    baslik("Hoparlör")
    print(f"  {r['hoparlor'] or 'YOK'}" + (f"  deneme sesi: {r['cal']}" if r.get("cal") else ""))
    baslik("ÖZET")
    if r["hazir"]:
        print("  HAZIR: mikrofon ve hoparlör var.")
    for e in r["eksik"]:
        print(f"  EKSİK: {e}")
    for w in r["uyari"]:
        print(f"  uyarı: {w}")
    if r["onerilen_ayar"]:
        print("  Önerilen ~/sensei/ayar.json (yalnız bu anahtarlar; var olan ayarlar korunarak eklenir):")
        print("    " + json.dumps(r["onerilen_ayar"], ensure_ascii=False))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m sensei.ses.tani", description="SENSEI ses donanımı tanısı")
    p.add_argument("--cal", action="store_true", help="hoparlör varsa 1 sn 440 Hz deneme sesi çal (varsayılan çalmaz)")
    p.add_argument("--sure", type=float, default=5.0, help="mikrofon kaydı, sn (1..30; varsayılan 5)")
    p.add_argument("--json", action="store_true", help="JSON çıktı")
    p.add_argument("--ayrinti", action="store_true", help="çekirdek iletilerinin tamamı (son 40)")
    a = p.parse_args(argv)
    if not 1 <= a.sure <= 30:
        p.error("--sure 1..30")
    r = tani(a.cal, a.sure, a.ayrinti)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        yazdir(r)
    sys.exit(0 if r["hazir"] else 1)


if __name__ == "__main__":
    main()
