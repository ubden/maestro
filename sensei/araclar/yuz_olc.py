"""Ekranın canlı ölçümü (Pi'de, servis çalışırken): kare hızı, kare başına satır/bayt, SPI trafiği, CPU.

Kullanım (depo kökünde):
  python3 araclar/yuz_olc.py --durum konusuyor --sure 30    # yuz_dene ile durumu sürer ve ölçer
  python3 araclar/yuz_olc.py --sayfa bekleme --sure 60      # sayfaya geçer, hiçbir şey göndermeden ölçer

Kaynaklar: denetim `durum` (kare sayısı, cerceve istatistiği, çizim süresi), /proc/<pid>/stat
(servis sürecinin CPU'su), /sys/bus/spi/devices/spi0.0/statistics/bytes_tx (panele giden bayt).
"""

import argparse
import json
import os
import subprocess
import sys
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)

from sensei.denetim import gonder  # noqa: E402

SPI = "/sys/bus/spi/devices/spi0.0/statistics/bytes_tx"


def sistem_cpu():
    """/proc/stat: (meşgul, toplam) jiffy; bütün çekirdekler (SPI'yi süren çekirdek iş parçacıkları dahil)."""
    with open("/proc/stat") as f:
        alan = [int(v) for v in f.readline().split()[1:]]
    bos = alan[3] + alan[4]                      # idle + iowait
    return sum(alan) - bos, sum(alan)


def anlik(pid):
    d = json.loads(gonder("durum"))
    with open(f"/proc/{pid}/stat") as f:
        alan = f.read().rsplit(")", 1)[1].split()
    cpu = (int(alan[11]) + int(alan[12])) / os.sysconf("SC_CLK_TCK")
    with open(SPI) as f:
        spi = int(f.read())
    return {"t": time.monotonic(), "kare": d["kare"], "ist": d["cerceve_istatistik"],
            "ciz": d["ciz_ms_toplam"], "cpu": cpu, "spi": spi, "sayfa": d["sayfa"], "yuz": d["yuz"]["durum"],
            "sistem": sistem_cpu(), "goz": "{ifade}/{ruh}".format(**(d.get("goz") or {"ifade": "?", "ruh": "?"}))}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--durum", help="yuz_dene ile sürülecek yüz durumu")
    p.add_argument("--sayfa", help="ölçümden önce bu sayfaya geç (elle seçim sayılır)")
    p.add_argument("--sure", type=float, default=30)
    p.add_argument("--isinma", type=float, default=3)
    a = p.parse_args()
    pid = subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", "sensei-ekran"],
                                  text=True).strip()
    deneme = None
    if a.sayfa:
        gonder(f"sayfa {a.sayfa}")
    if a.durum:
        deneme = subprocess.Popen(
            [sys.executable, "-m", "sensei.yuz_dene", "--durum", a.durum, "--sure", str(a.sure + a.isinma + 1)],
            cwd=KOK, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(a.isinma)
    x = anlik(pid)
    time.sleep(a.sure)
    y = anlik(pid)
    if deneme:
        deneme.wait(timeout=30)
    dt = y["t"] - x["t"]
    fark = {k: y["ist"][k] - x["ist"][k] for k in y["ist"]}
    kare = y["kare"] - x["kare"]
    degisen = fark["tam_kare"] + fark["kismi_kare"]
    cpu = 100 * (y["cpu"] - x["cpu"]) / dt
    spi = y["spi"] - x["spi"]
    sonuc = {
        "olcum": a.durum or a.sayfa or "o anki ekran",
        "sayfa": f"{x['sayfa']}→{y['sayfa']}",
        "yuz": f"{x['yuz']}→{y['yuz']}",
        "goz": f"{x['goz']}→{y['goz']}",
        "sure_sn": round(dt, 1),
        "kare": kare,
        "kare_sn": round(kare / dt, 2),
        "degisen_kare": degisen,
        "degisen_kare_sn": round(degisen / dt, 2),
        "tam_kare": fark["tam_kare"],
        "esik_asimi": fark["esik_asimi"],
        "tam_kare_orani": round(fark["tam_kare"] / degisen, 4) if degisen else None,
        "kismi_karede_ort_satir": round(fark["satir"] / fark["kismi_kare"], 1) if fark["kismi_kare"] else None,
        "fb_bayt_kare": round(fark["bayt"] / degisen) if degisen else 0,
        "spi_bayt_sn": round(spi / dt),
        "spi_bayt_kare": round(spi / degisen) if degisen else None,
        "cpu_yuzde": round(cpu, 2),
        # bütün sistem, 4 çekirdeğin toplamına göre % (başka süreçler de dahil; kıyas için aynı anda boşta ölç)
        "sistem_cpu_yuzde": round(100 * (y["sistem"][0] - x["sistem"][0])
                                  / max(1, y["sistem"][1] - x["sistem"][1]), 2),
        "ciz_ms_ort": round((y["ciz"] - x["ciz"]) / kare, 2) if kare else None,
    }
    print(json.dumps(sonuc, ensure_ascii=False))


if __name__ == "__main__":
    main()
