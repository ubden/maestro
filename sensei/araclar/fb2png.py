"""/dev/fb0 ham dökümünü PNG'ye çevirir (doğrulama aracı, Windows'ta da çalışır).

sensei kodundan BAĞIMSIZ yazıldı: piksel biçimi fbset çıktısından (rgba 5/11,6/5,5/0,
küçük uçlu 16 bit) elle çözülür. Böylece arayüzün paketleme hatası burada gizlenmez.

Kullanım: python araclar/fb2png.py fb.raw cikti.png [--olcek 2]
"""

import argparse

import numpy as np
from PIL import Image


def main():
    p = argparse.ArgumentParser()
    p.add_argument("girdi")
    p.add_argument("cikti")
    p.add_argument("--gen", type=int, default=480)
    p.add_argument("--yuk", type=int, default=320)
    p.add_argument("--stride", type=int, default=960)
    p.add_argument("--olcek", type=int, default=1)
    a = p.parse_args()
    veri = open(a.girdi, "rb").read()
    gerek = a.yuk * a.stride
    if len(veri) < gerek:
        raise SystemExit(f"döküm kısa: {len(veri)} < {gerek} bayt")
    v = np.frombuffer(veri[:gerek], dtype="<u2").reshape(a.yuk, a.stride // 2)[:, :a.gen].astype(np.uint32)
    r = (v >> 11) & 0x1F
    g = (v >> 5) & 0x3F
    b = v & 0x1F
    rgb = np.dstack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)]).astype(np.uint8)
    img = Image.fromarray(rgb, "RGB")
    if a.olcek > 1:
        img = img.resize((a.gen * a.olcek, a.yuk * a.olcek), Image.NEAREST)
    img.save(a.cikti)
    print(f"{a.cikti}: {a.gen}x{a.yuk} (ölçek {a.olcek}), {len(veri)} bayt döküm")


if __name__ == "__main__":
    main()
