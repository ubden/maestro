"""ZamanYoneticisi: kalıcı zamanlayıcı/alarm/hatırlatma mantığı (Pillow'suz, ekransız; saatler enjekte edilebilir).

Ekran servisi her döngüde adim() çağırır; dönen olaylar:
  {"olay": "cal", "kayit", "ates_id", "planlanan_utc", "gec_sn", "kalan_sn"}   çal (uyarı perdesi + zil)
  {"olay": "kacti", "kayit", "planlanan_utc"}                                  kaçtı: yalnız bildir
  {"olay": "bilgi", "metin"}                                                    günlük/ekran notu (saat eşitlenmedi …)
Çalma bitince ekran cal_bitti(ates_id, "sustu" | "zaman_asimi") çağırır.

Kurallar
- Saklama UTC (epoch sn). Zamanlayıcı mutlak süredir: bu süreçte kurulanların bitişi time.monotonic() ile de tutulur;
  duvar saati ileri/geri alınırsa (NTP, elle) bitiş monotonik saate göre düzeltilir (kalan süre korunur). Alarm ve
  hatırlatma yerel DUVAR saatidir ("07:00"): saat dilimi ya da yaz saati değişince sonraki an yerel saatten yeniden
  hesaplanır; duvar saati geri alınınca aynı an iki kez çalmaz (tek ateşleme kimliği), ileri alınınca geçilen an
  kaçırma kuralına girer.
- Açılış: sistem saati eşitlenene kadar (systemd-timesyncd "synchronized" ya da timedatectl NTPSynchronized=yes) en
  çok `bekleme_sn` beklenir; bu sürede yalnız bu süreçte kurulan zamanlayıcılar (monotonik) çalar. Sonra kaçanlar:
    zamanlayıcı  TOLERANS["zamanlayici"] (60 sn) içinde kaçtıysa çalar, daha eskiyse "kaçtı" (kacirma=yakala ise geç çalar)
    alarm        10 dk içinde kaçtıysa çalar (geç), daha eskiyse yalnız bildirilir (kacirma=yakala ise yine çalar)
    hatırlatma   10 dk içinde çalar; daha eskiyse kacirma'ya göre (varsayılan yakala: geç gösterilir)
  Tekrarlı kayıt kaçtıysa bir kez bildirilir/çalar ve şimdiden sonraki ilk ana ilerler (ara günler toplanmaz).
- Servis çalarken yeniden başladıysa (bekçi) çalan ateşleme CAL_SN dolmadıysa kalan süresiyle yeniden çalar.
"""

import math
import os
import subprocess
import time
from datetime import date, datetime, timedelta, timezone

from . import ayristir as ay
from .depo import Depo

CAL_SN = 120.0                      # çalma bu kadar sürer; dokunulmazsa susar, "kaçtı" sayılır
TOLERANS = {"zamanlayici": 60.0, "alarm": 600.0, "hatirlatma": 600.0}
KACIRMA_VARSAYILAN = {"zamanlayici": "atla", "alarm": "atla", "hatirlatma": "yakala"}
SICRAMA_SN = 2.0                    # duvar saati ile monotonik saat farkı bu kadar değişirse saat atlamış sayılır
TZ_DENETIM_SN = 60.0                # saat dilimi / yaz saati denetimi aralığı
ESITLEME_DENETIM_SN = 5.0
BEKLEME_SN = 90.0                   # açılışta saat eşitlenmesini en çok bekleme
EN_COK_BEKLEYEN = 50
ETIKET_EN_COK = 40
OLUSTURAN_EN_COK = 24


def saat_esitlendi():
    """Sistem saati NTP ile eşitlendi mi (systemd-timesyncd bayrağı ya da timedatectl)."""
    if os.path.exists("/run/systemd/timesync/synchronized"):
        return True
    try:
        p = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True,
                           text=True, timeout=5)
        return p.stdout.strip() == "yes"
    except (OSError, subprocess.SubprocessError):
        return False


def temiz_etiket(metin, en_cok=ETIKET_EN_COK):
    """Etiket: yazdırılabilir, tek boşluklu, en çok `en_cok` karakter. Denetim karakteri varsa ValueError."""
    s = str(metin or "")
    if any(not c.isprintable() for c in s):
        raise ValueError("etikette denetim karakteri var")
    s = " ".join(s.split())
    if len(s) > en_cok:
        raise ValueError(f"etiket çok uzun ({len(s)} > {en_cok})")
    return s


def _yerel_an(gun, sa, dk):
    """Yerel tarih + saat → epoch (yaz saati geçişini time.mktime çözer)."""
    return time.mktime(datetime(gun.year, gun.month, gun.day, sa, dk).timetuple())


def sonraki_an(sa, dk, gunler, sonra, gun_ofset=0):
    """`sonra`dan kesinlikle sonraki ilk yerel SS:DD (gunler: hafta günleri kümesi ya da None = her gün)."""
    bugun = date.fromtimestamp(sonra)
    for d in range(gun_ofset, gun_ofset + 15):
        g = bugun + timedelta(days=d)
        if gunler is not None and g.weekday() not in gunler:
            continue
        t = _yerel_an(g, sa, dk)
        if t > sonra + 0.5:
            return t
    raise ValueError("sonraki an bulunamadı")


def _tz_imza(simdi):
    lt = time.localtime(simdi)
    return lt.tm_gmtoff, lt.tm_zone


class ZamanYoneticisi:
    def __init__(self, depo=None, saat=time.time, mono=time.monotonic, esitlendi=saat_esitlendi,
                 bekleme_sn=BEKLEME_SN, kayit=None, tzset=time.tzset):
        self.depo = depo if depo is not None else Depo(saat=saat)
        self.saat = saat
        self.mono = mono
        self.esitlendi = esitlendi
        self.bekleme_sn = bekleme_sn
        self.kayit = kayit or (lambda m: print(m, flush=True))
        self.tzset = tzset
        self.hazir = False
        self.baslangic = mono()
        self.esitleme = None                  # "eşitlendi" | "beklenmedi" | None (bekleniyor)
        self._son_esitleme_denetimi = -math.inf
        self._mono_bitis = {}                 # zamanlayıcı kimliği → monotonik bitiş (bu süreçte kurulan)
        self._ofset = saat() - mono()
        self._tz = _tz_imza(saat())
        self._son_tz_denetimi = mono()
        self._kayitlar = []                   # bekleyenler (bellekte; değişince yenilenir)
        self._olaylar = []
        self.sicramalar = 0
        self._yenile()
        self.depo.temizle()
        for a in self.depo.calanlar():        # servis çalarken durmuş: kalan süresiyle yeniden çal
            gecen = saat() - a["ates_utc"]
            k = self.depo.al(a["zaman_id"])
            if k is not None and 0 <= gecen < CAL_SN:
                self._olaylar.append({"olay": "cal", "kayit": k, "ates_id": a["ates_id"],
                                      "planlanan_utc": a["planlanan_utc"], "gec_sn": a["gecikme_sn"],
                                      "kalan_sn": CAL_SN - gecen, "yeniden": True})
            else:
                self.depo.ates_bitir(a["ates_id"], "zaman_asimi")

    # ------------------------------------------------------------ yardımcılar
    def _yenile(self):
        self._kayitlar = self.depo.bekleyenler()

    def _bilgi(self, metin):
        self.kayit(f"zaman: {metin}")
        self._olaylar.append({"olay": "bilgi", "metin": metin})

    def _sonraki_tekrar(self, k, sonra):
        gunler = ay.tekrar_gunleri(k.tekrar)
        if gunler is None:
            return None
        sa, dk = (int(x) for x in k.yerel[-5:].split(":"))
        return sonraki_an(sa, dk, gunler, sonra)

    def _hazir_mi(self, mono):
        if self.hazir:
            return True
        if mono - self._son_esitleme_denetimi >= ESITLEME_DENETIM_SN:
            self._son_esitleme_denetimi = mono
            if self.esitlendi():
                self.hazir, self.esitleme = True, "esitlendi"
                self.kayit(f"zaman: sistem saati eşitli ({mono - self.baslangic:.0f} sn); bekleyen "
                           f"{len(self._kayitlar)} kayıt işleniyor")
                return True
        if mono - self.baslangic >= self.bekleme_sn:
            self.hazir, self.esitleme = True, "beklenmedi"
            self._bilgi(f"sistem saati {self.bekleme_sn:.0f} sn'de eşitlenmedi; zamanlayıcılar cihaz saatine göre "
                        "işleniyor")
            return True
        return False

    # ------------------------------------------------------------ kurma
    def kur_zamanlayici(self, sure_sn, etiket="", olusturan="", kacirma=None, tur="zamanlayici"):
        """Süreli kayıt: zamanlayıcı (geri sayım) ya da "şu kadar sonra" hatırlatma."""
        if tur not in ("zamanlayici", "hatirlatma"):
            raise ValueError(tur)
        if isinstance(sure_sn, bool) or not isinstance(sure_sn, (int, float)) or sure_sn != sure_sn:
            raise ValueError("süre sayı olmalı")
        sure_sn = float(sure_sn)
        if not 1 <= sure_sn <= ay.EN_UZUN_SN:
            raise ValueError("süre 1 sn ile 24 saat arasında olmalı")
        self._sinir()
        simdi, mono = self.saat(), self.mono()
        k = self.depo.ekle(tur, simdi + sure_sn, temiz_etiket(etiket), "yok",
                           kacirma or KACIRMA_VARSAYILAN[tur], temiz_etiket(olusturan, OLUSTURAN_EN_COK),
                           "", sure_sn)
        self._mono_bitis[k.id] = mono + sure_sn
        self._yenile()
        self.kayit(f"zaman: #{k.id} {tur} kuruldu: {ay.sure_metni(sure_sn)} sonra"
                   + (f" ({k.etiket})" if k.etiket else "") + (f" · {k.olusturan}" if k.olusturan else ""))
        return k

    def kur_alarm(self, sa, dk, tekrar="yok", etiket="", olusturan="", kacirma=None, tur="alarm", gun_ofset=0):
        if tur not in ("alarm", "hatirlatma"):
            raise ValueError(tur)
        if not (0 <= int(sa) <= 23 and 0 <= int(dk) <= 59):
            raise ValueError("geçersiz saat")
        tekrar = ay.tekrar_coz(tekrar)
        self._sinir()
        simdi = self.saat()
        sa, dk = int(sa), int(dk)
        if tekrar == "haftalik":
            ilk = sonraki_an(sa, dk, None, simdi, gun_ofset)
            tekrar = f"gunler:{date.fromtimestamp(ilk).weekday()}"
        gunler = ay.tekrar_gunleri(tekrar)
        an = sonraki_an(sa, dk, gunler, simdi, gun_ofset)     # "yarın 07:00 hafta içi": ilk an yarından
        yerel = f"{sa:02d}:{dk:02d}" if gunler is not None else \
            datetime.fromtimestamp(an).strftime("%Y-%m-%dT%H:%M")
        k = self.depo.ekle(tur, an, temiz_etiket(etiket), tekrar, kacirma or KACIRMA_VARSAYILAN[tur],
                           temiz_etiket(olusturan, OLUSTURAN_EN_COK), yerel)
        self._yenile()
        self.kayit(f"zaman: #{k.id} {tur} kuruldu: {datetime.fromtimestamp(an):%Y-%m-%d %H:%M} "
                   f"({ay.tekrar_adi(tekrar)})" + (f" ({k.etiket})" if k.etiket else ""))
        return k

    def _sinir(self):
        if len(self._kayitlar) >= EN_COK_BEKLEYEN:
            raise ValueError(f"en çok {EN_COK_BEKLEYEN} bekleyen kayıt olabilir")

    def iptal(self, kimlik=None):
        ids = self.depo.iptal(kimlik)
        for i in ids:
            self._mono_bitis.pop(i, None)
        self._yenile()
        if ids:
            self.kayit(f"zaman: iptal: {', '.join('#' + str(i) for i in ids)}")
        return ids

    def cal_bitti(self, ates_id, neden):
        """Çalma bitti: sustu (dokunuş, sustur komutu) | zaman_asimi (2 dk) | iptal."""
        sonuc = self.depo.ates_bitir(ates_id, neden)
        if sonuc:
            self._yenile()
        return sonuc

    # ------------------------------------------------------------ adım
    def adim(self):
        simdi, mono = self.saat(), self.mono()
        olaylar = []
        self._sicrama_denetle(simdi, mono)
        self._tz_denetle(simdi, mono)
        hazir = self._hazir_mi(mono)
        degisti = False
        for k in list(self._kayitlar):
            m = self._mono_bitis.get(k.id)
            if m is not None:
                vadesi = mono >= m
            else:
                vadesi = hazir and simdi >= k.sonraki_utc
            if not vadesi:
                continue
            olaylar += self._isle(k, simdi, mono_vade=m is not None)
            self._mono_bitis.pop(k.id, None)
            degisti = True
        if degisti:
            self._yenile()
        sonuc, self._olaylar = self._olaylar + olaylar, []     # bilgi notları (açılış, eşitleme) önce
        return sonuc

    def _isle(self, k, simdi, mono_vade=False):
        planlanan = k.sonraki_utc
        gec = 0.0 if mono_vade else max(0.0, simdi - planlanan)
        sonraki = self._sonraki_tekrar(k, max(simdi, planlanan))
        if gec <= TOLERANS[k.tur] or k.kacirma == "yakala":
            ates_id = self.depo.ates(k, planlanan, "caliyor", sonraki)
            if ates_id is None:
                return []
            if gec > 1.0:
                self.kayit(f"zaman: #{k.id} {gec:.0f} sn geç çalıyor")
            return [{"olay": "cal", "kayit": k, "ates_id": ates_id, "planlanan_utc": planlanan, "gec_sn": gec,
                     "kalan_sn": CAL_SN}]
        ates_id = self.depo.ates(k, planlanan, "kacti", sonraki)
        if ates_id is None:
            return []
        self.kayit(f"zaman: #{k.id} {k.tur} kaçtı ({gec / 60:.0f} dk önce bitmişti)")
        return [{"olay": "kacti", "kayit": k, "planlanan_utc": planlanan, "ates_id": ates_id}]

    def _sicrama_denetle(self, simdi, mono):
        ofset = simdi - mono
        fark = ofset - self._ofset
        if abs(fark) < SICRAMA_SN:      # yavaş kayma (NTP düzeltmesi) birikip sıçrama sanılmasın
            self._ofset = ofset
            return
        self._ofset = ofset
        self.sicramalar += 1
        self.kayit(f"zaman: duvar saati {'ileri' if fark > 0 else 'geri'} alındı ({fark:+.0f} sn)")
        for kimlik, bitis in self._mono_bitis.items():      # zamanlayıcı süresi korunur
            self.depo.guncelle(kimlik, sonraki_utc=simdi + (bitis - mono))
        if self._mono_bitis:
            self._yenile()

    def _tz_denetle(self, simdi, mono):
        if mono - self._son_tz_denetimi < TZ_DENETIM_SN:
            return
        self._son_tz_denetimi = mono
        try:
            self.tzset()
        except Exception:               # noqa: BLE001
            pass
        self.tz_yenile(simdi)

    def tz_yenile(self, simdi=None):
        """Saat dilimi/yaz saati değiştiyse alarm ve hatırlatmaların sonraki anını yerel saatten yeniden hesaplar."""
        simdi = self.saat() if simdi is None else simdi
        imza = _tz_imza(simdi)
        if imza == self._tz:
            return False
        eski, self._tz = self._tz, imza
        n = 0
        for k in self._kayitlar:
            if not k.yerel:                    # zamanlayıcı ve süreli hatırlatma mutlak süredir
                continue
            if "T" in k.yerel:
                g = datetime.strptime(k.yerel, "%Y-%m-%dT%H:%M")
            else:                              # tekrarlı: eski saat dilimindeki yerel TARİH korunur, saat aynı
                sa, dk = (int(x) for x in k.yerel.split(":"))
                d = datetime.fromtimestamp(k.sonraki_utc + eski[0], timezone.utc).date()
                g = datetime(d.year, d.month, d.day, sa, dk)
            yeni = time.mktime(g.timetuple())
            if abs(yeni - k.sonraki_utc) > 0.5:
                self.depo.guncelle(k.id, sonraki_utc=yeni)
                n += 1
        self._yenile()
        self.kayit(f"zaman: saat dilimi değişti ({eski[1]} {eski[0]:+d} → {imza[1]} {imza[0]:+d}); {n} alarm "
                   "yerel saate göre yeniden hesaplandı")
        return True

    # ------------------------------------------------------------ görünüm
    def kalan(self, k, simdi=None, mono=None):
        simdi = self.saat() if simdi is None else simdi
        mono = self.mono() if mono is None else mono
        m = self._mono_bitis.get(k.id)
        return (m - mono) if m is not None else (k.sonraki_utc - simdi)

    def etkin_zamanlayicilar(self):
        """Geri sayım bandı için: bekleyen zamanlayıcılar, en yakın önce [(kayıt, kalan sn)]."""
        simdi, mono = self.saat(), self.mono()
        z = [(k, self.kalan(k, simdi, mono)) for k in self._kayitlar if k.tur == "zamanlayici"]
        return sorted(z, key=lambda x: x[1])

    def sozluk(self, k, simdi=None, mono=None):
        kalan = self.kalan(k, simdi, mono)
        d = {"id": k.id, "tur": k.tur, "etiket": k.etiket, "durum": k.durum, "tekrar": k.tekrar,
             "tekrar_adi": ay.tekrar_adi(k.tekrar), "kacirma": k.kacirma, "olusturan": k.olusturan,
             "sonraki_utc": round(k.sonraki_utc, 3),
             "sonraki_yerel": datetime.fromtimestamp(k.sonraki_utc).strftime("%Y-%m-%d %H:%M:%S"),
             "kalan_sn": round(kalan, 1)}
        if k.sure_sn:
            d["sure_sn"] = k.sure_sn
        if k.yerel:
            d["saat"] = k.yerel[-5:]
        return d

    def liste(self):
        simdi, mono = self.saat(), self.mono()
        return [self.sozluk(k, simdi, mono) for k in sorted(self._kayitlar, key=lambda k: self.kalan(k, simdi, mono))]

    def ozet(self):
        return {"hazir": self.hazir, "esitleme": self.esitleme, "bekleyen": len(self._kayitlar),
                "sicrama": self.sicramalar, "tz": f"{self._tz[1]} {self._tz[0]:+d}", "db": self.depo.yol}
