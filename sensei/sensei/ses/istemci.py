"""Bir konuşma turunu baştan sona yürüten ses istemcisi.

soz_isle(metin) (söz STT'den ya da tanı komutundan gelir):

  anliyor ─ bilet soketi açılır, bilet alınır ─ masa WebSocket'i (401: yeni bilet, bir kez) ─ gorunur:false ─
  [kart_sesli_oku: masa_merhaba] ─ kullanici{metin, sesli} ─ kendi sözümüzün yankısı → dusunuyor ─ delta: altyazı ─
  ses: mp3 çözülür, çalınır → konusuyor (zarf yüzün çerçeve dalgasını sürer) ─ onay kartı → onay (yalnız gösterilir)
  ─ bitti + son ses çalındı → masa_kapat, WebSocket ve bilet soketi kapanır → uyku.
  Maestro meşgulse panel masa_sira {n} yollar: altyazıda "Sırada…", yankı beklemesi n × sira_bekleme_sn uzar.
  Panelin sabit cümlesi (masa_soylendi {kod, metin}) altyazı olur (onay durumunda uyarı satırı; ses masa="soyle"
  gelirse çalarken o cümle görünür).

Sigortalar (ayar): en_uzun_oturum_sn (WebSocket'in en uzun açık kalışı; söz sıradayken işlemez, tur başlayınca
baştan sayılır), yanki_bekleme_sn (söz panelde görünmezse), sessizlik_sn (Maestro hiç olay yollamazsa; onay
beklenirken işlemez). Bağlantı tur sürerken koparsa (4011 ya da başka) yeni biletle bir kez yeniden bağlanılır.

Uyandırma bu sürümde yok: calistir() mikrofonu denetler (yoksa mik_yok), sonra Uyandirici arayüzünü bekler.
"""

import asyncio
import time
from dataclasses import dataclass, field

import aiohttp

from . import ayar as ses_ayar
from .baglanti import BaglantiHatasi, MasaBaglantisi
from .bilet import BiletHatasi, YerelMasa
from .durum import ZARF_PARCA, DurumMakinesi, GecersizGecis
from .tur import TurIzleyici
from .uc import ZARF_ADIM, AlsaYakalayici, SesUcuHatasi, mikrofon_bul, mp3_coz

ALTYAZI_ARALIK_SN = 0.3     # yanıt metni ekrana en çok bu sıklıkla gider (ekran altyazıyı ≤4/sn yeniler)
TIK_SN = 0.5
BILET_DENETIM_SN = 60       # bu aralıkla bilet_al(): ömrü azaldıysa yeniler (açık WebSocket kapanmaz)


@dataclass
class Sonuc:
    soz: str
    neden: str = ""             # bitti | sigorta | sessizlik | yanki_yok | reddedildi | koptu | bilet | baglanti
    hata: str = ""
    yanit: str = ""
    sesler: list = field(default_factory=list)
    kartlar: list = field(default_factory=list)
    panel_hatalari: list = field(default_factory=list)
    sure_sn: float = 0.0
    yanki_sn: object = None     # söz → yankısı (sn)
    ilk_ses_sn: object = None   # söz → ilk sesin çalmaya başlaması (sn)
    yeniden_baglanti: int = 0
    yok_sayilan: int = 0
    sira: object = None         # masa_sira: söz sıraya girdiyse önündeki iş sayısı
    karakter: str = ""          # turu yanıtlayan karakter (hitapla devir): maestro | sensei | ""
    cift: object = None         # masa_cift: {"kazandi", "neden"} (iki cihaz aynı sözü duydu)
    soylenen: list = field(default_factory=list)     # panelin sabit cümleleri (masa_soylendi)
    durumlar: list = field(default_factory=list)
    gonderilen: list = field(default_factory=list)   # masa WebSocket'ine giden ileti türleri

    @property
    def basarili(self):
        return self.neden == "bitti" and not self.hata

    def ozet(self):
        d = dict(self.__dict__)
        d["basarili"] = self.basarili
        return d


class Uyandirici:
    """Uyandırma arayüz noktası. bekle(yakalayici) kullanıcı uyandırınca döner (ör. "sensei" sözü ya da çift
    alkış). Bu sürümde uygulaması yok (plan: Silero VAD + whisper.cpp, çift alkış)."""

    yok = False

    def __init__(self, sozcuk="sensei"):
        self.sozcuk = sozcuk

    async def bekle(self, yakalayici):
        raise NotImplementedError


class UyandirmaYok(Uyandirici):
    yok = True


class SesIstemcisi:
    def __init__(self, ayar=None, surucu=None, calici=None, *, masa_fabrikasi=YerelMasa,
                 baglanti_fabrikasi=MasaBaglantisi, cozucu=mp3_coz, izle=None, kaydedici=None, saat=time.monotonic,
                 mikrofon_bulucu=None, gunluk=None, yakalayici_fabrikasi=None):
        self.ayar = dict(ses_ayar.VARSAYILAN, **(ayar or {}))
        self.surucu = surucu
        self.calici = calici
        self.masa_fabrikasi = masa_fabrikasi
        self.baglanti_fabrikasi = baglanti_fabrikasi
        self.cozucu = cozucu
        self.izle = izle or (lambda metin: None)
        self.kaydedici = kaydedici
        self.saat = saat
        self.mikrofon_bulucu = mikrofon_bulucu or (lambda: mikrofon_bul(self.ayar["mikrofon"]))
        self.gunluk = gunluk                    # gunluk.TurGunlugu ya da None (tur günlüğü; söz metni yazılmaz)
        self.yakalayici_fabrikasi = yakalayici_fabrikasi or AlsaYakalayici
        self.durum = DurumMakinesi(surucu, saat, izle=lambda d, a: self.izle(f"durum → {d}"))
        self.gecersiz_gecis = []
        self._tur_sifirla()

    # ------------------------------------------------------------ yardımcılar

    def _tur_sifirla(self):
        self._bekleyen_ses = 0
        self._caliyor = False
        self._son_olay = self.saat()
        self._reddedildi = None
        self._tur_hatali = False
        self._altyazi_metin = ""
        self._son_altyazi = -1e9
        self._altyazi_zamanlayici = None
        self._zarf, self._bas = (), None
        self._baglanti = None
        self._sira = 0              # masa_sira n (0: sıra yok)
        self._tur_bas = None        # yankının geldiği an (sıradaysa sigorta buradan sayılır)
        self._soylenen = {}         # kod -> panel cümlesi
        self._karakter = ""         # turu yanıtlayan karakter (yankıdaki "karakter"; ses başlığı da söyleyebilir)
        self._cift_kaybetti = False  # masa_cift kazandi=false: tur başka cihazda, sessizce bırakılır

    def _ses_metni(self, o, iz):
        """Çalan sesin altyazısı: panelin sabit cümlesiyse o cümle, değilse yanıt metni."""
        if o.get("masa") == "soyle" and self._soylenen.get(str(o.get("kod") or "")):
            return self._soylenen[str(o.get("kod") or "")]
        return self._yanit_metni(iz)

    def _gec(self, yeni, **alan):
        try:
            return self.durum.gec(yeni, **alan)
        except GecersizGecis as e:
            self.gecersiz_gecis.append(str(e))
            self.izle(f"! geçersiz geçiş yok sayıldı: {e}")
            return False

    def _olay(self, tur, metin):
        if self.surucu is not None:
            self.surucu.olay(tur, metin)

    @staticmethod
    def _yanit_metni(iz):
        return (iz.yanit or "")[-600:] or None

    def _altyazi(self, metin):
        """Yanıt metni ekrana (dusunuyor: soluk, konusuyor: camgöbeği); en çok ALTYAZI_ARALIK_SN'de bir."""
        self._altyazi_metin = metin
        bekle = self._son_altyazi + ALTYAZI_ARALIK_SN - self.saat()
        if bekle <= 0:
            self._altyazi_gonder()
        elif self._altyazi_zamanlayici is None:
            self._altyazi_zamanlayici = asyncio.get_running_loop().call_later(bekle, self._altyazi_gonder)

    def _altyazi_gonder(self):
        self._altyazi_zamanlayici = None
        self._son_altyazi = self.saat()
        if self.durum.durum in ("dusunuyor", "konusuyor") and self._altyazi_metin:
            self.durum.guncelle(metin=self._altyazi_metin[-600:])

    # ------------------------------------------------------------ tur

    async def soz_isle(self, metin, tur="yazili", uyandirma=None, soz_sure_sn=None):
        """Bir turu yürütür. tur/uyandirma/soz_sure_sn yalnız tur günlüğü içindir (sesli | yazili; alkis | sozcuk)."""
        soz = " ".join(str(metin).split())[:8000]
        if not soz:
            raise ValueError("boş söz")
        s = await self._soz_isle(soz)
        if self.gunluk is not None:
            from .gunluk import tur_satiri
            self.gunluk.yaz(**tur_satiri(s, tur, uyandirma, soz_sure_sn))
        return s

    async def _soz_isle(self, soz):
        self._tur_sifirla()
        t0 = self.saat()
        s = Sonuc(soz=soz)
        ilk_durum = len(self.durum.gecmis)
        self._gec("anliyor", metin=soz)
        self._olay("kullanici", soz)
        try:
            async with self.masa_fabrikasi(self.ayar["masa_soketi"]) as masa:
                b = await masa.bilet_al()
                self.izle(f"bilet alındı: {b.ad or '?'} {b.ajan_id}, ömür {b.sure_sn} sn, tünel {b.tunel}")
                await self._konus(masa, b, soz, s, t0)
        except BiletHatasi as h:
            s.neden, s.hata = "bilet", f"Maestro bileti alınamadı: {h.neden}"
        except BaglantiHatasi as h:
            s.neden, s.hata = "baglanti", f"Maestro'ya bağlanılamadı: {h.neden}"
        if self._altyazi_zamanlayici is not None:
            self._altyazi_zamanlayici.cancel()
            self._altyazi_zamanlayici = None
        s.sure_sn = round(self.saat() - t0, 2)
        if s.hata:
            self.izle(f"hata: {s.hata}")
            await self._hata_goster(s.hata)
        else:
            if s.neden == "sigorta":
                self._olay("bilgi", f"Oturum sınırı ({self.ayar['en_uzun_oturum_sn']} sn) doldu; Maestro sürüyorsa "
                                    "yanıt konsolda ve bildirimde")
            self._gec("uyku")
        s.durumlar = [d for _, d in self.durum.gecmis[ilk_durum:]]
        return s

    async def _hata_goster(self, metin):
        self._gec("hata", ileti=metin[:160])
        self._olay("hata", metin)
        await asyncio.sleep(self.ayar["hata_gosterim_sn"])
        self._gec("uyku")

    async def _baglan(self, masa, bilet):
        """Masa WebSocket'i; tünel 401 verirse yeni biletle bir kez daha."""
        for deneme in (1, 2):
            b = self.baglanti_fabrikasi(bilet.tunel)
            try:
                await b.ac(bilet.bilet)
            except BaglantiHatasi as h:
                if h.kod == "yetkisiz" and deneme == 1:
                    self.izle("tünel bileti reddetti (401): yeni bilet alınıyor")
                    bilet = await masa.yeni_bilet()
                    continue
                raise
            self.izle(f"masa WebSocket'i açıldı: {b.ws_adres}")
            return b

    async def _konus(self, masa, bilet, soz, s, t0):
        iz = TurIzleyici(bilet.ajan_id, soz)
        kuyruk = asyncio.Queue()
        b = self._baglanti = await self._baglan(masa, bilet)
        cal_gorev = asyncio.create_task(self._calma_dongusu(kuyruk, iz, s, t0))
        okuma = None
        yeniden_hakki = 1
        try:
            await b.gorunmez()
            if self.ayar["kart_sesli_oku"]:
                await b.merhaba(karsilama=False)
            soz = await b.soz_gonder(soz, self.ayar["sesli_yanit"])
            gonderim = self.saat()
            self.izle(f"→ söz gönderildi (sesli={'evet' if self.ayar['sesli_yanit'] else 'hayır'})")
            okuma = asyncio.create_task(self._oku(b, iz, kuyruk, s, t0, gonderim))
            son_bilet_denetimi = self.saat()
            while True:
                if okuma.done():
                    await asyncio.sleep(TIK_SN)
                else:
                    await asyncio.wait({okuma}, timeout=TIK_SN)
                simdi = self.saat()
                if iz.bitti and not iz.acik_tur and self._bekleyen_ses == 0:
                    s.neden = "bitti"
                    break
                if self._cift_kaybetti:             # aynı söz başka cihazda tur oldu: hatasız, sessizce bırak
                    s.neden = "cift"
                    break
                if self._reddedildi:
                    s.neden, s.hata = "reddedildi", f"Maestro sözü almadı: {self._reddedildi}"
                    break
                if okuma.done():
                    kod = b.kapanis_kodu
                    hata = None if okuma.cancelled() else okuma.exception()
                    if hata is not None and not isinstance(hata, (ConnectionError, OSError, aiohttp.ClientError)):
                        self.izle(f"! olay okuma görevi hata verdi: {hata!r}")
                        s.neden, s.hata = "ic_hata", f"İç hata: {type(hata).__name__}"
                        break
                    if iz.bitti and not iz.acik_tur:
                        continue                    # tur bitti; kalan ses çalınıyor
                    if iz.bizim and yeniden_hakki > 0:
                        yeniden_hakki -= 1
                        s.yeniden_baglanti += 1
                        self.izle(f"masa bağlantısı kapandı (kod {kod}); yeni biletle yeniden bağlanılıyor")
                        self._olay("bilgi", f"Maestro bağlantısı koptu (kod {kod}), yeniden bağlanıldı")
                        s.gonderilen += b.gonderilen
                        await b.kapat("yeniden")      # WebSocket zaten kapalı; HTTP oturumu kapanır
                        bilet = await masa.yeni_bilet()
                        b = self._baglanti = await self._baglan(masa, bilet)
                        iz.yeniden_baglandi()
                        await b.gorunmez()
                        self._son_olay = self.saat()
                        okuma = asyncio.create_task(self._oku(b, iz, kuyruk, s, t0, gonderim))
                        continue
                    s.neden = "koptu"
                    s.hata = "Maestro bağlantısı koptu" + (f" (kod {kod})" if kod else "")
                    break
                sigorta_bas = t0 if not self._sira else self._tur_bas     # sıradayken (yankı yok) sigorta işlemez
                if sigorta_bas is not None and simdi - sigorta_bas >= self.ayar["en_uzun_oturum_sn"]:
                    s.neden = "sigorta"
                    self.izle(f"sigorta: en uzun oturum ({self.ayar['en_uzun_oturum_sn']} sn) doldu")
                    break
                yanki_sinir = self.ayar["yanki_bekleme_sn"] + self._sira * self.ayar["sira_bekleme_sn"]
                if not iz.bizim and simdi - gonderim >= yanki_sinir:
                    s.neden = "yanki_yok"
                    s.hata = ("Söz sırada bekledi, sırası gelmedi" if self._sira
                              else "Söz Maestro'da görünmedi (panel meşgul ya da söz ulaşmadı)")
                    break
                if (iz.bizim and not iz.kartlar and self._bekleyen_ses == 0
                        and simdi - self._son_olay >= self.ayar["sessizlik_sn"]):
                    s.neden, s.hata = "sessizlik", f"Maestro {self.ayar['sessizlik_sn']} sn yanıt vermedi"
                    break
                if simdi - son_bilet_denetimi >= BILET_DENETIM_SN:
                    son_bilet_denetimi = simdi
                    try:
                        await masa.bilet_al()
                    except BiletHatasi as h:
                        self.izle(f"bilet yenilenemedi: {h.neden}")
                self.durum.uyanik_tut()
        finally:
            if self._bekleyen_ses and self.calici is not None:
                await self.calici.kes()
            kuyruk.put_nowait((None, None))
            if s.neden != "bitti":
                cal_gorev.cancel()
            try:
                await asyncio.wait_for(cal_gorev, 5)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
            await b.kapat(s.neden or "bitti")
            if okuma is not None:
                try:
                    await asyncio.wait_for(okuma, 3)
                except (asyncio.CancelledError, asyncio.TimeoutError, BaglantiHatasi):
                    pass
            s.gonderilen += b.gonderilen
            s.yanit = iz.tum_yanit
            s.panel_hatalari = list(iz.panel_hatalari)
            s.yok_sayilan = iz.yok_sayilan
        if s.neden == "bitti" and self._tur_hatali and not s.hata:
            s.hata = "Maestro turu hatayla bitti" + (f": {iz.panel_hatalari[-1]}" if iz.panel_hatalari else "")
        self.izle(f"masa bağlantısı kapandı ({s.neden})")

    async def _oku(self, b, iz, kuyruk, s, t0, gonderim):
        async for o in b.olaylar():
            self._son_olay = self.saat()
            if self.kaydedici is not None:
                self.kaydedici(o)
            for e in iz.isle(o):
                self._eylem(e, iz, kuyruk, s, t0, gonderim)

    def _eylem(self, e, iz, kuyruk, s, t0, gonderim):
        tur = e[0]
        if tur == "tur_basladi":
            s.yanki_sn = round(self.saat() - gonderim, 2)
            self._tur_bas = self.saat()
            self.izle(f"← sözümüz panelde ({s.yanki_sn} sn); Maestro çalışıyor")
            if not iz.kartlar and not self._caliyor:
                self._gec("dusunuyor", metin=iz.soz[-600:])
        elif tur == "dusunuyor":
            if not iz.kartlar and not self._caliyor and self.durum.durum != "dusunuyor":
                self._gec("dusunuyor", metin=self._yanit_metni(iz))
        elif tur in ("yanit", "ara_soz"):
            if tur == "ara_soz":
                self.izle(f"← ara söz ({len(e[1])} harf)")
            self._altyazi(e[1])
        elif tur == "yabanci_ses":
            # başka cihazın SENSEI'ye hitap eden turu: panel sesi bu cihaza yolladı; konuşma olarak çalınır
            _, o, metin = e
            o = dict(o, _altyazi=metin or None)
            self._bekleyen_ses += 1
            kuyruk.put_nowait((o, asyncio.ensure_future(self.cozucu(o["veri"]))))
            self.izle(f"← başka cihazın SENSEI turunun sesi bize geldi: {len(o['veri'])} bayt")
        elif tur == "ses":
            o = e[1]
            self._bekleyen_ses += 1
            kuyruk.put_nowait((o, asyncio.ensure_future(self.cozucu(o["veri"]))))
            self.izle(f"← ses #{o.get('sira')}{' (' + o['masa'] + ')' if o.get('masa') else ''}: "
                      f"{len(o['veri'])} bayt")
        elif tur == "onay":
            _, kimlik, konu = e
            s.kartlar.append(konu)
            self.izle(f"← onay kartı (SENSEI onaylamaz; {len(konu)} harf)")
            self._olay("onay", konu)
            self._gec("onay", metin=konu)
        elif tur == "onay_kapandi":
            _, kimlik, karar = e
            self.izle(f"← onay kartı kapandı: {karar or '?'}")
            if iz.kartlar:
                self._gec("onay", metin=next(reversed(iz.kartlar.values())))
            elif self._caliyor:
                self._gec("konusuyor", metin=self._yanit_metni(iz), zarf=list(self._zarf_kalan()) or None,
                          bas=round(self._bas, 3) if self._zarf else None)
            elif iz.acik_tur:
                self._gec("dusunuyor", metin=self._yanit_metni(iz))
            elif not iz.bizim:
                self._gec("anliyor", metin=iz.soz[-600:])
        elif tur == "sirada":
            n = e[1]
            self._sira = s.sira = n
            ek = n * self.ayar["sira_bekleme_sn"]
            self.izle(f"← Maestro meşgul: söz sırada (önünde {n} iş); yankı beklemesi +{ek} sn")
            self._olay("bilgi", f"Maestro meşgul: söz sırada (önünde {n} iş)")
            if self.durum.durum == "anliyor":
                self.durum.guncelle(metin=f"Sırada… önümde {n} iş var")
        elif tur == "soylendi":
            _, kod, metin = e
            self._soylenen[kod] = metin
            s.soylenen.append(metin)
            self.izle(f"← panel sözü ({kod or '?'}; {len(metin)} harf)")
            self._olay("maestro", metin)
            if self.durum.durum == "onay":
                self.durum.guncelle(ileti=metin[:160])      # onay ekranının uyarı satırı bu cümle olur
            elif self.durum.durum in ("anliyor", "dusunuyor", "konusuyor"):
                self.durum.guncelle(metin=metin[:600])
        elif tur == "karakter":
            self._karakter = s.karakter = e[1]
            self.izle(f"← yanıtı veren karakter: {e[1]}")
            if self.durum.durum not in ("uyku", "mik_yok"):
                self.durum.guncelle(karakter=e[1])
        elif tur == "cift":
            _, kazandi, neden, metin = e
            s.cift = {"kazandi": kazandi, "neden": neden}
            if kazandi:
                self.izle(f"← çift söz: başka cihazın turu bize geçti ({neden})")
            else:
                self._cift_kaybetti = True
                self.izle(f"← çift söz: tur başka cihazda ({neden}); sessizce bırakılıyor")
                self._olay("bilgi", metin or "Bu söz başka bir cihazda da duyuldu; orada yanıtlanıyor")
        elif tur == "panel_hatasi":
            self.izle(f"← panel hatası ({len(e[1])} harf)")
            self._olay("hata", e[1])
        elif tur == "reddedildi":
            self.izle(f"← panel sözü reddetti ({len(e[1])} harf)")
            self._reddedildi = e[1]
        elif tur == "tur_bitti":
            self.izle(f"← tur bitti{' (hatalı)' if e[1] else ''}")
            self._tur_hatali = self._tur_hatali or e[1]
            if iz.tum_yanit.strip():
                self._olay("maestro", iz.tum_yanit.strip()[-300:])

    def _zarf_kalan(self):
        """Çalan sesin zarfı (ilk parça, özgün bas ile: ekran konumu bas'tan hesaplar). Onaydan konuşmaya
        dönerken yeniden gönderilir (durum değişince ekran zarfı siler)."""
        if not self._zarf or self._bas is None:
            return ()
        return self._zarf[:ZARF_PARCA]

    async def _calma_dongusu(self, kuyruk, iz, s, t0):
        while True:
            o, gorev = await kuyruk.get()
            if o is None:
                return
            self._caliyor = True
            zarf_gorevi = None
            try:
                ses = await gorev
                kayit = {"sira": o.get("sira"), "masa": o.get("masa"), "bayt": len(ses.mp3),
                         "sure_sn": round(ses.sure_sn, 2), "zarf": len(ses.zarf), "hata": ses.hata}
                s.sesler.append(kayit)
                if ses.hata:
                    self.izle(f"  ses çözülemedi: {ses.hata}")

                def basladi(bas, ses=ses):
                    nonlocal zarf_gorevi
                    if s.ilk_ses_sn is None:
                        s.ilk_ses_sn = round(bas - t0, 2)
                    self._zarf, self._bas = ses.zarf, bas
                    karakter = o.get("karakter") if o.get("karakter") in ("maestro", "sensei") else self._karakter
                    if not iz.kartlar:
                        self._gec("konusuyor", metin=o.get("_altyazi") or self._ses_metni(o, iz),
                                  zarf=list(ses.zarf[:ZARF_PARCA]), bas=round(bas, 3), karakter=karakter or None)
                    if len(ses.zarf) > ZARF_PARCA:
                        zarf_gorevi = asyncio.ensure_future(self._zarf_parcalari(ses.zarf, bas))
                    self._tts_bildir("basladi", bas)
                    self.izle(f"  çalınıyor: {ses.sure_sn:.2f} sn, zarf {len(ses.zarf)} örnek")

                if self.calici is None:
                    basladi(self.saat())
                else:
                    try:
                        await self.calici.cal(ses, basladi, etiket=o.get("masa") or "yanit")
                    except SesUcuHatasi as h:
                        kayit["hata"] = str(h)
                        self.izle(f"  ses çalınamadı: {h}")
                self._tts_bildir("bitti", self.saat())
            finally:
                if zarf_gorevi is not None:
                    zarf_gorevi.cancel()
                self._zarf, self._bas = (), None
                self._bekleyen_ses -= 1
                if self._bekleyen_ses == 0:
                    self._caliyor = False
                    self._calma_bitti(iz)

    def _calma_bitti(self, iz):
        if iz.kartlar:
            return
        if iz.acik_tur:
            self._gec("dusunuyor", metin=self._yanit_metni(iz))
        elif not iz.bizim:
            self._gec("anliyor", metin=iz.soz[-600:])

    async def _zarf_parcalari(self, zarf, bas):
        for i in range(ZARF_PARCA, len(zarf), ZARF_PARCA):
            hedef = bas + i * ZARF_ADIM - 0.05
            await asyncio.sleep(max(0.0, hedef - self.saat()))
            if self.durum.durum == "konusuyor":
                self.durum.guncelle(zarf=list(zarf[i:i + ZARF_PARCA]), bas=round(bas + i * ZARF_ADIM, 3))

    def _tts_bildir(self, olay, an):
        b = self._baglanti
        if b is None or not b.acik:
            return

        async def yolla():
            try:
                await b.tts_bildir(olay, an * 1000)
            except BaglantiHatasi:
                pass
        asyncio.ensure_future(yolla())

    # ------------------------------------------------------------ servis

    async def calistir(self, uyandirici=None, mik_denetim_sn=30.0):
        """Servis döngüsü: mikrofon yoksa mik_yok (bir kez gösterilir, sonra aralıkla yeniden bakılır);
        varsa uyandırmayı bekler. Uyandırma bu sürümde yok: istemci uyku durumunda bekler."""
        uyandirici = uyandirici or UyandirmaYok(self.ayar["uyandirma_sozcugu"])
        if self.surucu is not None:
            self.surucu.yuz()                 # ekran "ses istemcisi bağlandı" bilsin (durum değişmez)
        yok_yazildi = False
        while True:
            aygit = self.mikrofon_bulucu()
            if aygit is None:
                if self.durum.durum != "mik_yok":
                    self.izle("mikrofon bulunamadı (ALSA'da yakalama aygıtı yok)")
                    self._gec("mik_yok", ileti="USB mikrofon takılı değil ya da tanınmadı")
                    self._olay("bilgi", "Ses istemcisi: mikrofon bulunamadı")
                await asyncio.sleep(mik_denetim_sn)
                continue
            if self.durum.durum == "mik_yok":
                self._gec("uyku")
                self._olay("bilgi", f"Ses istemcisi: mikrofon bulundu ({aygit})")
                self.izle(f"mikrofon bulundu: {aygit}")
            if uyandirici.yok:
                if not yok_yazildi:
                    yok_yazildi = True
                    self.izle(f"uyandırma bu sürümde yok (sözcük ayarı: {uyandirici.sozcuk!r}); uyku durumunda bekleniyor")
                await asyncio.sleep(mik_denetim_sn)
                continue
            not_ = getattr(uyandirici, "baslangic_notu", lambda: "")()
            if not_:
                self._olay("bilgi", not_)
            yakalayici = self.yakalayici_fabrikasi(aygit)
            try:
                await yakalayici.ac()
            except SesUcuHatasi as h:                   # DENENMEDİ: gerçek mikrofonla
                self.izle(f"mikrofon açılamadı ({aygit}): {h}")
                await asyncio.sleep(mik_denetim_sn)
                continue
            self.izle(f"dinleniyor: {aygit} (uyandırma: {uyandirici.ozet() if hasattr(uyandirici, 'ozet') else '?'})")
            try:
                while True:
                    uyanis = await uyandirici.bekle(yakalayici)
                    if uyanis is None:
                        self.izle("mikrofon akışı bitti; yeniden bakılacak")
                        break
                    await self.uyandi(uyanis, uyandirici, yakalayici)
            finally:
                await yakalayici.kapat()

    async def uyandi(self, uyanis, uyandirici, yakalayici=None, dinleme_sn=None):
        """Uyandırıldı (çift alkış ya da "sensei"): yüz dinler. STT akışı bu sürümde yok: dinleme penceresi boyunca
        kareler okunur (borunun dolup eski ses birikmesin), konuşma gelmezse yanlış uyanma sayılır, sonra uyku.
        Sonraki aşama: bu pencerede STT (ElevenLabs gerçek zamanlı) → söz → soz_isle(soz, "sesli", uyanis.tur)."""
        dinleme_sn = self.ayar["dinleme_sn"] if dinleme_sn is None else dinleme_sn
        self.izle(f"uyandı: {uyanis.tur} {uyanis.ayrinti}")
        self._olay("bilgi", f"Uyandırıldı ({'çift alkış' if uyanis.tur == 'alkis' else 'sensei'})")
        self._gec("dinliyor", metin="")
        konusma = False
        vad = getattr(uyandirici, "vad", None)
        son = self.saat() + dinleme_sn
        while yakalayici is not None and self.saat() < son:
            kare = await yakalayici.kare()
            if kare is None:
                break
            if vad is not None:
                import numpy as np
                x = np.frombuffer(kare[: len(kare) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0
                if vad.kare(x) in ("basladi", "suruyor"):
                    konusma = True
        if yakalayici is None:
            await asyncio.sleep(dinleme_sn)
        yanlis = yakalayici is not None and not konusma
        if yanlis and hasattr(uyandirici, "yanlis_isaretle"):
            uyandirici.yanlis_isaretle("ardından konuşma gelmedi")
        if self.gunluk is not None:
            self.gunluk.yaz(tur="uyandirma", uyandirma=uyanis.tur, soz_uzunluk=0, soz_sure_sn=None, panelde_sn=None,
                            ilk_ses_sn=None, toplam_sn=round(self.saat() - uyanis.an, 2), sonuc="stt_yok",
                            hata=None, yanlis_uyanma=yanlis, karakter=None)
        if hasattr(uyandirici, "sifirla"):
            uyandirici.sifirla()
        self._gec("uyku")
        return yanlis
