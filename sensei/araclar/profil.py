"""Kare maliyetini aşamalara böler (fb'ye yazmaz). Pi'de: python3 araclar/profil.py [sayfa_no]"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402

from sensei import tema  # noqa: E402
from sensei.ayar import yukle  # noqa: E402
from sensei.sayfalar import sayfalari_olustur  # noqa: E402
from sensei.sayfalar.temel import Baglam, ekran_koseleri, sayfa_noktalari, ust_serit  # noqa: E402
from sensei.veri import AgIzleyici, Durum, GucIzleyici, SistemOlcer  # noqa: E402


class SahteCerceve:
    """cerceve.Cerceve.paketle ile aynı hesap; fb açmaz."""
    def paketle(self, rgb):
        r = rgb[..., 0].astype(np.uint16)
        g = rgb[..., 1].astype(np.uint16)
        b = rgb[..., 2].astype(np.uint16)
        return (((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)).astype("<u2", copy=False)


def main():
    no = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    ayar = yukle()
    durum = Durum()
    durum.maestro_bagli, durum.maestro_surum = True, "0.7.6"
    AgIzleyici(durum).olc()
    GucIzleyici(durum).olc()
    sistem = SistemOlcer()
    sayfalar = sayfalari_olustur()
    sayfa = sayfalar[no]
    zemin = tema.zemin_olustur(480, 320)
    c = SahteCerceve()
    onceki = None
    toplam = {"kopya": 0, "serit": 0, "sayfa": 0, "noktalar": 0, "asarray": 0, "paketle": 0, "fark": 0}
    N = 30
    for i in range(N + 1):
        simdi = time.time() + i  # her karede bir saniye ilerlet
        b = Baglam(simdi, time.localtime(simdi), durum, sistem, ayar, 480, 320, no, len(sayfalar))
        t = [time.perf_counter()]
        img = zemin.copy()
        d = tema.Cizici(img)
        t.append(time.perf_counter())
        ust_serit(d, 480, sayfa.baslik, sayfa.sag_baslik(b))
        t.append(time.perf_counter())
        sayfa.ciz(img, d, b)
        t.append(time.perf_counter())
        ekran_koseleri(d, 480, 320)
        sayfa_noktalari(d, 480, 320, no, len(sayfalar))
        t.append(time.perf_counter())
        a = np.asarray(img)
        t.append(time.perf_counter())
        v = c.paketle(a)
        t.append(time.perf_counter())
        if onceki is not None:
            (v != onceki).any(axis=1)
        onceki = v
        t.append(time.perf_counter())
        if i == 0:
            continue  # ısınma (yazı tipi yükleme, saat katmanı)
        for k, (a0, a1) in zip(toplam, zip(t, t[1:])):
            toplam[k] += (a1 - a0) * 1000
    print(f"sayfa={sayfa.ad} ortalama ms/kare:",
          {k: round(v / N, 2) for k, v in toplam.items()}, "toplam:", round(sum(toplam.values()) / N, 2))


if __name__ == "__main__":
    main()
