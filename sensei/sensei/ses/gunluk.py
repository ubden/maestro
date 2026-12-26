"""Tur günlüğü: her sesli/yazılı tur (ve yanlış uyanma) için tek satır JSON (~/.local/state/sensei/turlar.jsonl).

Gizlilik: söz METNİ ve yanıt metni YAZILMAZ; yalnız uzunluklar ve süreler. Dosya EN_COK_BAYT'ı (5 MB) aşınca
turlar.jsonl.1'e döner (tek eski kopya; toplam ~10 MB). Yazılamazsa istemci durmaz (bir kez günlüğe yazar).

Alanlar (olmayan null):
  zaman          ISO 8601 (yerel, saat dilimli)          tur          sesli | yazili | uyandirma
  uyandirma      alkis | sozcuk | elle | null            soz_uzunluk  karakter sayısı
  soz_sure_sn    sözün ses süresi (STT; şimdilik null)   panelde_sn   söz → panelde görünmesi (yankı)
  ilk_ses_sn     söz → ilk sesin çalmaya başlaması        toplam_sn    turun tamamı
  sonuc          bitti | sigorta | sessizlik | yanki_yok | reddedildi | koptu | bilet | baglanti | cift | ...
  hata           kısa hata (söz içermez)                  yanlis_uyanma  true: uyandı ama söz gelmedi / doğrulanmadı
  karakter       maestro | sensei | null                  kart, sira, yeniden_baglanti, ses_sayisi
"""

import json
import os
import time

EN_COK_BAYT = 5 * 1024 * 1024


def varsayilan_yol():
    kok = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.environ.get("SENSEI_TUR_GUNLUGU") or os.path.join(kok, "sensei", "turlar.jsonl")


def _iso(an):
    lt = time.localtime(an)
    ofs = lt.tm_gmtoff
    return time.strftime("%Y-%m-%dT%H:%M:%S", lt) + f"{'+' if ofs >= 0 else '-'}{abs(ofs) // 3600:02d}:" \
                                                     f"{abs(ofs) % 3600 // 60:02d}"


class TurGunlugu:
    def __init__(self, yol=None, en_cok_bayt=EN_COK_BAYT, saat=time.time, kayit=None):
        self.yol = yol or varsayilan_yol()
        self.en_cok_bayt = en_cok_bayt
        self.saat = saat
        self.kayit = kayit or (lambda m: print(m, flush=True))
        self.yazilan = 0
        self._hata_yazildi = False

    def yaz(self, **alanlar):
        """Bir satır yazar. 'soz' ya da 'metin' adlı alan verilirse reddedilir (gizlilik)."""
        if any(k in alanlar for k in ("soz", "metin", "yanit")):
            raise ValueError("tur günlüğüne söz/yanıt metni yazılmaz")
        satir = {"zaman": _iso(self.saat())}
        satir.update(alanlar)
        veri = json.dumps(satir, ensure_ascii=False, separators=(",", ":")) + "\n"
        try:
            os.makedirs(os.path.dirname(self.yol), mode=0o700, exist_ok=True)
            try:
                if os.path.getsize(self.yol) + len(veri.encode("utf-8")) > self.en_cok_bayt:
                    os.replace(self.yol, self.yol + ".1")
            except FileNotFoundError:
                pass
            fd = os.open(self.yol, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(veri)
            self.yazilan += 1
            return True
        except OSError as e:
            if not self._hata_yazildi:
                self._hata_yazildi = True
                self.kayit(f"tur günlüğü yazılamadı ({self.yol}): {e}")
            return False


def tur_satiri(sonuc, tur="yazili", uyandirma=None, soz_sure_sn=None, yanlis_uyanma=False):
    """SesIstemcisi.Sonuc → günlük alanları (metinsiz)."""
    return {
        "tur": tur, "uyandirma": uyandirma, "soz_uzunluk": len(sonuc.soz or ""), "soz_sure_sn": soz_sure_sn,
        "panelde_sn": sonuc.yanki_sn, "ilk_ses_sn": sonuc.ilk_ses_sn, "toplam_sn": sonuc.sure_sn,
        "sonuc": sonuc.neden or None, "hata": (sonuc.hata or None) and sonuc.hata[:160],
        "yanlis_uyanma": bool(yanlis_uyanma), "karakter": getattr(sonuc, "karakter", None) or None,
        "kart": len(sonuc.kartlar), "sira": sonuc.sira, "yeniden_baglanti": sonuc.yeniden_baglanti,
        "ses_sayisi": len(sonuc.sesler),
    }
