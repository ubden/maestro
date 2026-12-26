"""Sayfa kaydı.

Yeni sayfa eklemek: bu klasöre temel.Sayfa'dan türeyen bir modül yaz (ad, baslik, ciz),
aşağıdaki listeye ekle. Sıra, kaydırma sırasıdır; ilk sayfa ana ekrandır (yüz). Dinlenirken ne görüneceğini
döngü kipi belirler (yuz.Yonlendirici; varsayılan yalnız yüz). Son sayfa PIN korumalı ayarlar (sayfalar/ayar.py).
"""

from .ayar import Ayar
from .bekleme import Bekleme
from .maestro import Maestro
from .sistem import Sistem
from .yuz import Yuz


def sayfalari_olustur():
    return [Yuz(), Bekleme(), Sistem(), Maestro(), Ayar()]
