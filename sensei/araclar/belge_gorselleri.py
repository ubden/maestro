"""belgeler/gorseller içindeki sensei-*.png görsellerini uydurma veriyle üretir (Pi gerekmez; Linux ya da WSL).

Kullanım (sensei/ içinde): python3 araclar/belge_gorselleri.py ../belgeler/gorseller
Gerekenler: python3-pil, python3-numpy, fonts-jetbrains-mono. Üç önizleme aracını geçici dizine koşar, aşağıdaki
dosyaları seçip adlandırır. Üretilen görsele yayımlamadan önce bakın.
"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ayar_onizleme  # noqa: E402
import onizleme  # noqa: E402
import uyari_onizleme  # noqa: E402
from sensei import tema  # noqa: E402

GORSELLER = {
    "sensei-dinliyor": "sayfa/1-yuz-dinliyor",
    "sensei-konusuyor": "sayfa/1-yuz-konusuyor",
    "sensei-saat": "sayfa/2-bekleme",
    "sensei-sistem": "sayfa/3-sistem",
    "sensei-maestro": "sayfa/4-maestro",
    "sensei-ayarlar": "ayar/02-menu",
    "sensei-wifi": "ayar/03-tarama",
    "sensei-uyari": "uyari/duyuru-kritik-kasli-onizleme",
}


def main(argv=None):
    arg = sys.argv[1:] if argv is None else argv
    if len(arg) != 1 or not os.path.isdir(arg[0]):
        print("Kullanım: python3 araclar/belge_gorselleri.py <var olan klasör>", file=sys.stderr)
        return 2
    # tema.font yazı tipi yoksa sessizce DejaVu'ya düşer: görseller cihazdakine benzemez
    if not os.path.exists(os.path.join(tema.YAZI_KLASORU, "JetBrainsMonoNL-Regular.ttf")):
        print("JetBrains Mono yok: sudo apt install fonts-jetbrains-mono", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as g:
        onizleme.ciz_hepsi(os.path.join(g, "sayfa"))
        ayar_onizleme.ciz_hepsi(os.path.join(g, "ayar"))
        uyari_onizleme.ciz_hepsi(os.path.join(g, "uyari"))
        for ad, kaynak in GORSELLER.items():
            shutil.copyfile(os.path.join(g, kaynak + ".png"), os.path.join(arg[0], ad + ".png"))
            print(os.path.join(arg[0], ad + ".png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
