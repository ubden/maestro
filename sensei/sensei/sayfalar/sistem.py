"""Sistem sayfası: cihaz, ağ, kaynaklar (sıcaklık, işlemci, bellek, disk), güç."""

from .. import tema
from ..veri import guc_coz, sinyal_seviyesi, sure_metni
from .temel import Sayfa


def _satir(d, x, y, anahtar, deger, deger_x, renk=tema.YAZI, maks=None):
    tema.yaz(d, (x, y), anahtar, tema.font(10), tema.SOLUK, 1.2)
    f = tema.font(12, "Medium")
    if maks:
        deger = tema.kisalt(deger, f, maks)
    d.text((deger_x, y), deger, font=f, fill=renk, anchor="ls")


def _esik_renk(oran, uyari, kotu):
    if oran is None:
        return tema.SOLUK
    if oran >= kotu:
        return tema.KOTU
    if oran >= uyari:
        return tema.UYARI
    return tema.VURGU


class Sistem(Sayfa):
    ad = "sistem"
    baslik = "SİSTEM"

    def ciz(self, img, d, b):
        s = b.sistem.olc()
        du = b.durum

        # CİHAZ
        x0, y0, x1, y1 = 6, 32, 236, 112
        surec = ""
        if s.get("surec_cpu") is not None and s.get("surec_mb") is not None:
            surec = f"ARAYÜZ %{s['surec_cpu']:.1f} · {s['surec_mb']:.0f} MB"
        tema.panel(d, x0, y0, x1, y1, "CİHAZ")
        bellek_gb = round(s["bellek_top_mb"] / 1024) if s.get("bellek_top_mb") else None
        model = s["model"] + (f" · {bellek_gb} GB" if bellek_gb else "")
        kx, vx, mx = x0 + 10, x0 + 80, x1 - x0 - 90
        _satir(d, kx, y0 + 36, "AD", s["ad"], vx, maks=mx)
        _satir(d, kx, y0 + 54, "MODEL", model, vx, maks=mx)
        _satir(d, kx, y0 + 72, "ÇALIŞMA", sure_metni(s.get("calisma_sn")), vx, maks=mx)

        # AĞ
        x0, x1 = 244, b.gen - 7
        tema.panel(d, x0, y0, x1, y1, "AĞ", du.arayuz or "bağlantı yok")
        kx, vx, mx = x0 + 10, x0 + 72, x1 - x0 - 82
        _satir(d, kx, y0 + 36, "IP", du.ip or "yok", vx, tema.YAZI if du.ip else tema.KOTU, mx)
        if du.wifi_dbm is not None:
            _satir(d, kx, y0 + 54, "WI-FI", du.wifi_ssid or "?", vx, maks=mx)
            seviye = sinyal_seviyesi(du.wifi_dbm)
            renk = tema.IYI if seviye >= 3 else (tema.UYARI if seviye == 2 else tema.KOTU)
            tema.yaz(d, (kx, y0 + 72), "SİNYAL", tema.font(10), tema.SOLUK, 1.2)
            tema.sinyal(d, vx, y0 + 72, seviye, renk)
            d.text((vx + 26, y0 + 72), f"{du.wifi_dbm} dBm", font=tema.font(12, "Medium"),
                   fill=tema.YAZI, anchor="ls")
        else:
            _satir(d, kx, y0 + 54, "WI-FI", "bağlı değil", vx, tema.KOTU, mx)

        # KAYNAKLAR
        x0, y0, x1, y1 = 6, 118, b.gen - 7, 214
        tema.panel(d, x0, y0, x1, y1, "KAYNAKLAR", surec)
        satirlar = []
        t = s.get("sicaklik")
        satirlar.append(("SICAKLIK", f"{t:.1f} °C" if t is not None else "?",
                         None if t is None else (t - 30) / 55, _esik_renk(t, 70, 80)))
        cpu = s.get("cpu")
        yuk = s.get("yuk") or (0, 0, 0)
        satirlar.append(("İŞLEMCİ", (f"%{cpu:.0f}" if cpu is not None else "?") + f" · yük {yuk[0]:.2f}",
                         None if cpu is None else cpu / 100, _esik_renk(cpu, 70, 90)))
        if s.get("bellek_top_mb"):
            oran = s["bellek_kul_mb"] / s["bellek_top_mb"]
            satirlar.append(("BELLEK", f"{s['bellek_kul_mb']:.0f} / {s['bellek_top_mb']:.0f} MB",
                             oran, _esik_renk(oran * 100, 80, 92)))
        oran = s["disk_kul_gb"] / s["disk_top_gb"] if s.get("disk_top_gb") else None
        satirlar.append(("DİSK", f"{s['disk_kul_gb']:.1f} / {s['disk_top_gb']:.0f} GB",
                         oran, _esik_renk(None if oran is None else oran * 100, 80, 92)))
        for i, (anahtar, deger, oran, renk) in enumerate(satirlar):
            y = y0 + 36 + i * 17
            _satir(d, x0 + 10, y, anahtar, deger, x0 + 92)
            if oran is not None:
                tema.cubuk(d, x0 + 262, y - 7, x1 - x0 - 274, 7, oran, renk)

        # GÜÇ
        x0, y0, x1, y1 = 6, 220, b.gen - 7, 296
        kod = du.guc_kod
        tema.panel(d, x0, y0, x1, y1, "GÜÇ", f"get_throttled {kod:#x}" if kod is not None else None)
        v = du.guc_ext5v
        if v is None:
            vrenk = tema.SOLUK
        elif v < 4.75:
            vrenk = tema.KOTU
        elif v < 4.95:
            vrenk = tema.UYARI
        else:
            vrenk = tema.YAZI
        _satir(d, x0 + 10, y0 + 36, "GİRİŞ 5V", f"{v:.2f} V" if v is not None else "?", x0 + 92, vrenk)
        cv = du.guc_cekirdek_v
        _satir(d, x0 + 200, y0 + 36, "ÇEKİRDEK", f"{cv:.3f} V" if cv is not None else "?", x0 + 272)
        simdi, gecmis = guc_coz(kod)
        f = tema.font(11, "Medium")
        if simdi is None:
            tema.led(d, x0 + 14, y0 + 51, tema.SOLUK, 3)
            d.text((x0 + 26, y0 + 55), "vcgencmd okunamadı", font=f, fill=tema.SOLUK, anchor="ls")
        else:
            if simdi:
                tema.led(d, x0 + 14, y0 + 51, tema.KOTU, 3)
                metin, renk = "ŞU AN: " + ", ".join(simdi), tema.KOTU
            else:
                tema.led(d, x0 + 14, y0 + 51, tema.IYI, 3)
                metin, renk = "ŞU AN: SORUN YOK", tema.YAZI
            d.text((x0 + 26, y0 + 55), tema.kisalt(metin, f, x1 - x0 - 40), font=f, fill=renk, anchor="ls")
            if gecmis:
                tema.ucgen(d, x0 + 8, y0 + 72, 11, tema.UYARI)
                metin, renk = "AÇILIŞTAN BERİ: " + ", ".join(gecmis), tema.UYARI
            else:
                tema.led(d, x0 + 14, y0 + 68, tema.IYI, 3)
                metin, renk = "AÇILIŞTAN BERİ: SORUN YOK", tema.YAZI
            d.text((x0 + 26, y0 + 72), tema.kisalt(metin, f, x1 - x0 - 40), font=f, fill=renk, anchor="ls")
