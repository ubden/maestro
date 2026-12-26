"""Ayar dosyası: ~/sensei/ayar.json (yoksa varsayılanlar).

Dosyada yalnız varsayılandan farklı olan anahtarlar tutulur; böylece ileride
varsayılan değişirse eski dosya onu ezmez.

Komut satırından tek anahtar (kur.sh de bunu kullanır; servis kullanıcısıyla):
  python3 -m sensei.ayar koy maestro_saglik_url https://maestro.example.com/pwa/ajan/saglik
  python3 -m sensei.ayar koy hitap "Ayşe Hanım" --yoksa      # yalnız dosyada bu anahtar yoksa
Boş değer ("") metin ayarını varsayılana döndürür. Ekran servisi ayarı açılışta okur.
"""

import copy
import ipaddress
import json
import os
import sys
import threading
import urllib.parse

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # ~/sensei
AYAR_YOLU = os.environ.get("SENSEI_AYAR", os.path.join(KOK, "ayar.json"))

VARSAYILAN = {
    # Panel renk sırası. Renk sınamasında KIRMIZI yazan şerit mavi görünüyorsa "BGR" yap.
    "renk_sirasi": "RGB",
    # Panel renkleri ters (negatif) gösteriyorsa true.
    "renk_ters": False,
    # Her açılışta kısa renk sınaması gösterilsin mi, kaç saniye.
    "acilista_renk_sinamasi": True,
    "renk_sinamasi_sn": 6,
    # Maestro sağlık ucu (kimlik gerektirmez), ör. "https://maestro.example.com/pwa/ajan/saglik". Boş: Maestro
    # yoklanmaz, ekranda "TANIMLI DEĞİL" yazar; SENSEI Maestro'suz da çalışır.
    "maestro_saglik_url": "",
    "maestro_aralik_sn": 30,
    "maestro_zaman_asimi_sn": 5,
    # Dokunmatik dönüşüm matrisi: {"matris": [[a,b,c],[d,e,f]], "hata_px": .., "tarih": ..}
    # ekran_x = a*ham_x + b*ham_y + c ; ekran_y = d*ham_x + e*ham_y + f
    "dokunmatik": None,
    # Bu kadar saniye basılı tutmak kalibrasyonu başlatır.
    "uzun_basma_sn": 3.0,
    # Elle sayfa değiştirildikten sonra bu kadar saniye dokunulmazsa ana sayfaya (yüz) dönülür ve
    # yüz/saat döngüsü yeniden başlar. 0 = kapalı (elle seçilen sayfa kalır).
    "bekleme_donus_sn": 120,
    # Yüz dinlenirken (uyku) ekranda ne görünür: "yuz" yalnız yüz (varsayılan: otomatik sayfa geçişi kapalı),
    # "yuz_saat" süreli gidip gelme (yuz_dongu_yuz_sn yüz, yuz_dongu_saat_sn saat; saat 0 = hep yüz),
    # "saat" yalnız saat (yüz uyuduktan 20 sn sonra). Ayarlar sayfasından değişir, yeniden başlatma gerekmez.
    "yuz_dongu_kip": "yuz",
    "yuz_dongu_yuz_sn": 10,
    "yuz_dongu_saat_sn": 5,
    # Göz ayrıntıları (sensei/goz.py AYAR): false yapılınca kapanır.
    "goz_parilti": True,       # gözün iç üst köşesinde ışık yansıması
    "goz_kas": True,           # güçlü ifadelerde (şaşkın, meraklı, üzgün/hata) kısa süreli kaş
    "goz_paralaks": True,      # bakılan yöndeki göz büyür, öteki küçülür
    "goz_nefes": True,         # uyanıkken göz boyu ±1 px salınım
    "goz_mikro_sakkad": True,  # 1-2 piksellik küçük bakış sıçramaları
    "goz_halka": True,         # göz kenarında koyu halka
    # Replikler (sensei/replik.py; havuz sensei/replikler.json, yoksa koda gömülü yedek): yüz beklerken altyazıda
    # ara sıra kısa söz. Aralık ve süre [en az, en çok] sn (~30 sn'de bir); gece [başlangıç,
    # bitiş) saat aralığında replikler replik_gece_carpani kat seyrek (1 = gece kuralı kapalı, 0 = gece hiç
    # replik yok: "gece sessizliği"; [] = gece kuralı yok).
    "replik": True,
    # Repliklerdeki hitap ({hitap}, {Hitap}): ör. "efendim" ya da "Ayşe Hanım". Boş: hitaplı replikler atlanır.
    # Değişince ekran servisi yeniden başlatılır.
    "hitap": "",
    # 0.7.1: mikrofon duyarlılığı (ayarlar → SES): dusuk | orta | yuksek = USB mikrofonun ALSA "Mic" kazancı 8 / 12 / 16
    # (16 adımda; 12 ≈ +17,9 dB). Ses istemcisi mikrofonu her açışta uygular.
    "mik_duyarlilik": "orta",
    # 0.7.1: dinleme penceresi (sn): "Sensei"/dokunuştan ve her yanıttan sonra hitapsız söz bu kadar sn kabul edilir.
    "dinleme_pencere_sn": 40,
    "replik_aralik_sn": [25, 40],
    "replik_sure_sn": [6, 8],
    "replik_ilk_sn": [15, 30],
    "replik_gece": [0, 7],
    "replik_gece_carpani": 1,
    # Duyuru (sensei-duyur) gece sessiz saati [başlangıç, bitiş) cihaz saatiyle: bu aralıkta bilgi/uyarı yalnız listeye
    # düşer, ekranı uyandırmaz; kritik her zaman gösterilir. [] = kapalı.
    "duyuru_sessiz_saat": [23, 8],
    # Zamanlayıcı/alarm zili: 16 bit mono WAV yolu; null ya da dosya yoksa sentetik bip (hoparlör varsa çalar).
    "zil_dosyasi": None,
}

_kilit = threading.Lock()


def _dosyayi_oku():
    try:
        with open(AYAR_YOLU, encoding="utf-8") as f:
            veri = json.load(f)
        return veri if isinstance(veri, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:  # bozuk dosya arayüzü durdurmasın
        print(f"ayar.json okunamadı, varsayılanlar kullanılıyor: {e}", flush=True)
        return {}


def yukle():
    ayar = copy.deepcopy(VARSAYILAN)
    ayar.update(_dosyayi_oku())
    return ayar


def kaydet(degisiklikler):
    """Verilen anahtarları dosyaya işler (diğerlerine dokunmaz). Atomik yazar."""
    with _kilit:
        mevcut = _dosyayi_oku()
        for anahtar, deger in degisiklikler.items():
            if deger is None or deger == VARSAYILAN.get(anahtar, object()):
                mevcut.pop(anahtar, None)
            else:
                mevcut[anahtar] = deger
        gecici = AYAR_YOLU + ".gecici"
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(mevcut, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())      # elektrik kesilirse yarım dosya kalmasın (yazıp sonra adını değiştir)
        os.replace(gecici, AYAR_YOLU)


# ---------------------------------------------------------------- komut satırı

HITAP_EN_COK = 20
ADRES_EN_COK = 300


def _adres_denetle(deger):
    """Boş ya da https adresi; düz http yalnız bu cihaza ya da özel ağdaki bir IP'ye."""
    if not deger:
        return deger
    if len(deger) > ADRES_EN_COK or any(c.isspace() or not c.isprintable() for c in deger):
        raise ValueError("adres geçersiz (boşluk, denetim karakteri ya da çok uzun)")
    try:
        u = urllib.parse.urlsplit(deger)
        konak, _ = u.hostname, u.port
    except ValueError:
        raise ValueError("adres çözülemedi") from None
    if u.scheme not in ("https", "http") or not konak or "@" in u.netloc:
        raise ValueError("adres https:// ile başlamalı (kullanıcı adı ve parola içeremez)")
    if u.scheme == "http" and konak != "localhost":
        try:
            ip = ipaddress.ip_address(konak)
        except ValueError:
            ip = None
        if ip is None or not (ip.is_loopback or ip.is_private):
            raise ValueError("http:// yalnız bu cihaz ya da özel ağdaki bir IP için; ötekiler https://")
    return deger


def _hitap_denetle(deger):
    deger = deger.strip(" ")
    if len(deger) > HITAP_EN_COK:
        raise ValueError(f"hitap en çok {HITAP_EN_COK} harf")
    if any(not c.isprintable() or c in "{}" for c in deger):
        raise ValueError("hitap denetim karakteri ve süslü parantez içeremez")
    return deger


_DENETIM = {"maestro_saglik_url": _adres_denetle, "hitap": _hitap_denetle}
_EVET = ("true", "evet", "1")
_HAYIR = ("false", "hayir", "hayır", "0")


def deger_coz(anahtar, metin):
    """Komut satırındaki metin → varsayılanın türünde değer. Uygunsuzsa ValueError."""
    if anahtar not in VARSAYILAN:
        raise ValueError(f"bilinmeyen anahtar: {anahtar}")
    vars_ = VARSAYILAN[anahtar]
    if isinstance(vars_, bool):
        if metin.lower() not in _EVET + _HAYIR:
            raise ValueError(f"{anahtar}: true ya da false olmalı")
        return metin.lower() in _EVET
    if isinstance(vars_, (int, float)):
        try:
            deger = type(vars_)(metin)
        except ValueError:
            raise ValueError(f"{anahtar}: sayı olmalı") from None
        if deger != deger or deger in (float("inf"), float("-inf")):
            raise ValueError(f"{anahtar}: sayı olmalı")
        return deger
    if isinstance(vars_, str):
        return _DENETIM.get(anahtar, str)(metin)
    if anahtar == "zil_dosyasi":
        return metin or None
    try:                                        # liste, nesne ya da null: JSON
        deger = json.loads(metin)
    except ValueError:
        raise ValueError(f"{anahtar}: JSON olmalı, ör. {json.dumps(vars_)}") from None
    if vars_ is not None and type(deger) is not type(vars_):
        raise ValueError(f"{anahtar}: JSON olmalı, ör. {json.dumps(vars_)}")
    return deger


def main(argv=None):
    arg = list(sys.argv[1:] if argv is None else argv)
    yoksa = "--yoksa" in arg
    if yoksa:
        arg.remove("--yoksa")
    if len(arg) != 3 or arg[0] != "koy":
        print("Kullanım: python3 -m sensei.ayar koy ANAHTAR DEĞER [--yoksa]", file=sys.stderr)
        return 2
    anahtar = arg[1]
    try:
        deger = deger_coz(anahtar, arg[2])
    except ValueError as e:
        print(f"ayar yazılmadı: {e}", file=sys.stderr)
        return 2
    if yoksa and anahtar in _dosyayi_oku():
        print(f"{anahtar}: dosyada var, dokunulmadı")
        return 0
    try:
        kaydet({anahtar: deger})
    except OSError as e:
        print(f"{AYAR_YOLU} yazılamadı: {type(e).__name__}", file=sys.stderr)
        return 1
    print(f"{anahtar}: yazıldı")
    return 0


if __name__ == "__main__":
    sys.exit(main())
