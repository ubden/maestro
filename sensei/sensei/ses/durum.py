"""Ses istemcisinin durum makinesi ve ekrandaki yüzü süren YuzSurucu.

Durumlar ve yüz karşılıkları (yüz sözleşmesi: sensei/yuz.py, GELISTIRME.md "Yüz sözleşmesi"):

  uyku       uyku        bekliyor (etkin uç başka yerde ya da boş; yalnız yerel uyandırma)
  hazir      dinliyor    (0.3.0) SENSEI etkin uç: mikrofon açık, konuşma bekleniyor (mikrofon düzeyi ince dalga)
  dinliyor   duyuyor     kullanıcı konuşuyor (canlı altyazı "Siz: …")
  anliyor    anliyor     söz bitti; bağlanılıyor, söz Maestro'ya gidiyor (sözümüzün yankısı bekleniyor)
  dusunuyor  dusunuyor   Maestro çalışıyor (yanıt metni soluk altyazı)
  konusuyor  konusuyor   yanıt sesi çalıyor (zarf yüzün çerçeve dalgasını sürer; 0.3.0'dan beri ağız yok)
  onay       onay        Maestro bir onay kartında bekliyor; SENSEI onaylamaz ("konsoldan/Slack'ten onaylayın";
                         ileti verilirse uyarı satırı o olur: panelin söylediği cümle)
  hata       hata        kısa süre gösterilir, sonra uyku
  mik_yok    mik_yok     mikrofon yok (bir kez gösterilir; ekran 20 sn sonra önceki sayfaya döner)

Geçişler GECISLER tablosundadır; "uyku" ve "hata" her durumdan gidilebilir. Tabloda olmayan geçiş
GecersizGecis yükseltir (istemcinin mantık hatası: sınamalar yakalar).
"""

import json
import queue
import threading
import time

from .. import yuz as yz
from ..ses_etiketi import etiketsiz

DURUMLAR = ("uyku", "hazir", "dinliyor", "anliyor", "dusunuyor", "konusuyor", "onay", "hata", "mik_yok")
YUZ_KARSILIGI = {"uyku": "uyku", "hazir": "dinliyor", "dinliyor": "duyuyor", "anliyor": "anliyor", "dusunuyor": "dusunuyor",
                 "konusuyor": "konusuyor", "onay": "onay", "hata": "hata", "mik_yok": "mik_yok"}
GECISLER = {
    "uyku": {"dinliyor", "anliyor", "mik_yok", "konusuyor"},   # konusuyor: yanıt ekranda (etkin uç bu arada gittiyse de)
    "hazir": {"dinliyor", "anliyor", "dusunuyor", "konusuyor", "onay", "mik_yok"},
    "dinliyor": {"anliyor", "mik_yok"},
    "anliyor": {"dinliyor", "dusunuyor", "konusuyor", "onay"},
    "dusunuyor": {"konusuyor", "onay", "dinliyor", "anliyor"},
    "konusuyor": {"dusunuyor", "onay", "dinliyor", "anliyor"},
    "onay": {"anliyor", "dusunuyor", "konusuyor", "dinliyor"},
    "hata": {"mik_yok", "dinliyor"},
    "mik_yok": {"dinliyor"},
}
HER_YERDEN = {"uyku", "hata", "hazir"}   # hazir (0.3.0): etkin uçken tur bitince ya da kesilince dinlemeye dönülür
UYANIK_KALMA_SN = 60.0      # uyanık durumda bu kadar komut gitmediyse "yuz {}" (ekranın BAYAT_SN'si 300)
SATIR_SINIRI = 4096
ZARF_PARCA = 400            # bir yuz komutundaki en çok zarf örneği (40 sn; metinle birlikte 4096 bayta sığar)

assert set(YUZ_KARSILIGI.values()) == set(yz.DURUMLAR)


class GecersizGecis(Exception):
    pass


def yuz_satirlari(alanlar):
    """yuz komut satırları (4096 bayt sınırı). Metin ile uzun zarf sığmazsa iki satıra bölünür; tek başına
    sığmayan zarf kırpılır."""
    def satir(a):
        return "yuz " + json.dumps(a, ensure_ascii=False, separators=(",", ":"))
    s = satir(alanlar)
    if len(s.encode("utf-8")) < SATIR_SINIRI:
        return [s]
    if "zarf" in alanlar and "metin" in alanlar:
        a1 = {k: v for k, v in alanlar.items() if k != "metin"}
        a2 = {"metin": alanlar["metin"]}
        return yuz_satirlari(a1) + yuz_satirlari(a2)
    if "zarf" in alanlar:
        a = dict(alanlar)
        while len(satir(a).encode("utf-8")) >= SATIR_SINIRI and a["zarf"]:
            a["zarf"] = a["zarf"][: len(a["zarf"]) * 3 // 4]
        return [satir(a)]
    if "metin" in alanlar:
        a = dict(alanlar)
        a["metin"] = a["metin"][-yz.METIN_EN_COK:]
        while len(satir(a).encode("utf-8")) >= SATIR_SINIRI and a["metin"]:
            a["metin"] = a["metin"][max(1, len(a["metin"]) // 4):]
        return [satir(a)]
    return [s]


class YuzSurucu:
    """Ekran servisinin denetim soketine yuz/olay komutlarını sırayla yollar (ayrı iş parçacığında: olay
    döngüsü beklemez). Ekran kapalıysa komut düşer, bir kez günlüğe yazılır; istemci çalışmayı sürdürür.

    gonderici(satir) -> yanıt metni (varsayılan sensei.denetim.gonder). gonderici=None: hiçbir şey gönderilmez
    (yalnız kaydedilir; --ekransiz)."""

    def __init__(self, gonderici="varsayilan", kayit=print, saat=time.monotonic):
        if gonderici == "varsayilan":
            from ..denetim import gonder as gonderici
        self.gonderici = gonderici
        self.kayit = kayit
        self.saat = saat
        self.son_gonderim = -1e9
        self.gonderilen = []             # gönderilen satırlar (son 200; sınama ve tanı)
        self.hatalar = 0
        self._ekran_yok_yazildi = False
        self._kuyruk = queue.Queue()
        self._is = None

    def _baslat(self):
        if self._is is None or not self._is.is_alive():
            self._is = threading.Thread(target=self._calis, name="yuz-surucu", daemon=True)
            self._is.start()

    def _calis(self):
        while True:
            satir = self._kuyruk.get()
            try:
                if satir is None:
                    return
                self._gonder(satir)
            finally:
                self._kuyruk.task_done()

    def _gonder(self, satir):
        if self.gonderici is None:
            return
        try:
            cevap = self.gonderici(satir)
        except OSError as e:
            self.hatalar += 1
            if not self._ekran_yok_yazildi:
                self._ekran_yok_yazildi = True
                self.kayit(f"ekran servisine ulaşılamadı ({type(e).__name__}); yüz güncellenmiyor")
            return
        self._ekran_yok_yazildi = False
        if cevap and '"hata"' in cevap:
            self.hatalar += 1
            self.kayit(f"ekran komutu reddetti: {cevap[:200]}")

    def _yolla(self, satirlar):
        for s in satirlar:
            self.gonderilen.append(s)
            del self.gonderilen[:-200]
            self._kuyruk.put(s)
        self.son_gonderim = self.saat()
        self._baslat()

    def yuz(self, **alanlar):
        """yuz komutu. Alanlar sensei/yuz.py sözleşmesi: durum, metin, zarf, bas, ileti. Metin ve iletideki ses etiketleri
        ([laughs]) ekrana yazılmaz; zarf ve bas dokunulmaz."""
        for k in ("metin", "ileti"):
            if isinstance(alanlar.get(k), str):
                alanlar[k] = etiketsiz(alanlar[k])
        self._yolla(yuz_satirlari(alanlar))

    def dinleme(self, **alanlar):
        """dinleme komutu (0.3.0; ekranın mikrofon göstergesi ve pasif satırı; sözleşme sensei/yuz.py ayristir_dinleme)."""
        self._yolla(["dinleme " + json.dumps(alanlar, ensure_ascii=False, separators=(",", ":"))])

    def ekran_durumu(self):
        """Ekranın şu anki yüz durumu (`yuz {}` yanıtı; eşzamanlı, kısa): "uyku" | … | None (ekran yok/yanıt bozuk).
        Başka bir komut (sensei-soyle) yüzü değiştirdiyse istemci kendi durumunu yeniden kurabilsin diye."""
        if self.gonderici is None:
            return None
        try:
            c = json.loads(self.gonderici("yuz {}") or "{}")
        except (OSError, ValueError):
            return None
        return c.get("durum") if isinstance(c, dict) else None

    def olay(self, tur, metin, zaman=None):
        """Maestro sayfasındaki "son olaylar"a kayıt (tur: kullanici|maestro|onay|hata|bilgi)."""
        metin = " ".join(etiketsiz(str(metin)).split())[: yz.OLAY_METIN_EN_COK]
        if not metin:
            return
        a = {"tur": tur, "metin": metin, "zaman": time.time() if zaman is None else zaman}
        self._yolla(["olay " + json.dumps(a, ensure_ascii=False, separators=(",", ":"))])

    def bosalt(self, sure=5.0):
        """Kuyruktaki komutların gitmesini bekler (çıkışta)."""
        son = time.monotonic() + sure
        while self._kuyruk.unfinished_tasks and time.monotonic() < son:
            time.sleep(0.02)


class DurumMakinesi:
    """İstemcinin durumu. Her geçiş yüze bir `yuz` komutu olarak gider (durum değişince ekran verilmeyen
    alanları temizler; bu yüzden geçişte metin/ileti yeniden verilir)."""

    def __init__(self, surucu=None, saat=time.monotonic, izle=None):
        self.surucu = surucu
        self.saat = saat
        self.izle = izle                  # izle(durum, alanlar): tanı çıktısı
        self.durum = "uyku"
        self.gecmis = []                  # (an, durum)

    def gecebilir(self, yeni):
        return yeni == self.durum or yeni in HER_YERDEN or yeni in GECISLER[self.durum]

    def gec(self, yeni, **alanlar):
        """Durumu değiştirir (aynı durumsa yalnız alanları günceller). Döner: durum değişti mi."""
        if yeni not in DURUMLAR:
            raise ValueError(f"bilinmeyen durum: {yeni!r}")
        if not self.gecebilir(yeni):
            raise GecersizGecis(f"{self.durum} → {yeni}")
        degisti = yeni != self.durum
        if degisti:
            self.durum = yeni
            self.gecmis.append((self.saat(), yeni))
            del self.gecmis[:-500]
            gonder = {"durum": YUZ_KARSILIGI[yeni]}
        else:
            gonder = {}
        gonder.update({k: v for k, v in alanlar.items() if v is not None})
        if self.surucu is not None and (degisti or gonder):
            self.surucu.yuz(**gonder)
        if self.izle is not None and degisti:
            self.izle(yeni, alanlar)
        return degisti

    def guncelle(self, **alanlar):
        """Durumu değiştirmeden metin/zarf/ileti günceller."""
        alanlar = {k: v for k, v in alanlar.items() if v is not None}
        if alanlar and self.surucu is not None:
            self.surucu.yuz(**alanlar)

    def uyanik_tut(self):
        """Uyanık durumda uzun süre komut gitmediyse "hâlâ buradayım" (ekran 5 dk'da kendiliğinden uyur)."""
        if self.surucu is None or self.durum in ("uyku", "mik_yok"):
            return False
        if self.saat() - self.surucu.son_gonderim >= UYANIK_KALMA_SN:
            self.surucu.yuz()
            return True
        return False
