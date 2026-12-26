"""Ana döngü: olaylar (dokunma, denetim komutu, sinyal) ve kare zamanlaması.

Her karede sayfa baştan çizilir (Pillow), Cerceve yalnız değişen pikselleri panele yollar.
Saat sayfasında saniyede tipik olarak yalnız saniye çubuğu ve sayaç (~16 satırlık bant) gider.
Kareler olağan durumda saniye başında gider; görünen sayfa aralik() ile daha kısa aralık
isterse (yüzde animasyon sürerken 0,08-0,1 sn, sıradaki göz olayına kadar) o aralıkla. Olay sonrası kare
hemen (en az EN_KISA_KARE_SN arayla). Hangi sayfanın görüneceğine yuz.Yonlendirici karar verir (yüz ana
sayfa; dinlenirken yüz/saat döngüsü; elle gezinme önceliklidir).

Dayanıklılık (0.5.1): ana döngünün her turu ayrı korunur. Hata veren tur günlüğe yazılır (aynı türden en çok
HATA_KAYIT_SN'de bir, yığınla), kısa beklenip sürülür; çerçeve yazımı G/Ç hatası verirse sonraki kare tam gider ve art
arda FB_YENIDEN_AC_HATA hatada aygıt yeniden açılır. DONGU_HATA_SINIRI tur art arda hata verirse süreç kontrollü
çıkar (çıkış CIKIS_DONGU_HATASI): systemd (Restart=on-failure) yeniden başlatır; sonsuz sessiz hata döngüsü olmaz.
Bir sayfanın çizim/kanca hatası yalnız o sayfayı bozar: ekrandaysa ana sayfaya (yüz) dönülür, yüzün kendisi
bozuksa "SAYFA HATASI" kutusu çizilir.
"""

import json
import math
import os
import signal
import queue
import subprocess
import sys
import threading
import time
import traceback
from collections import deque

import numpy as np

from . import SURUM, tema
from . import ayar as ayar_modulu
from . import duyuru as duyuru_modulu
from . import yuz as yuz_modulu
from .bekci import Bekci
from .cerceve import Cerceve
from .denetim import DenetimSunucusu
from .dokunma import Dokunmatik, donustur
from .sayfalar import sayfalari_olustur
from .sayfalar.kalibrasyon import Kalibrasyon
from .sayfalar.renk import RenkSinamasi
from .sayfalar.temel import Baglam, ekran_koseleri, nobet_ibaresi, sayfa_noktalari, ust_serit
from .uyari import COZULDU_SN, Uyari, UyariYoneticisi
from .veri import AgIzleyici, Durum, GucIzleyici, MaestroYoklayici, SistemOlcer
from .zaman import ayristir as zaman_ay

TAM_YENILEME_SN = 15 * 60     # SPI paraziti olursa diye arada bir tüm ekranı yeniden yaz
KAYDIRMA_ESIGI_PX = 60
KONUSMA_TAZE_SN = 60.0     # 0.7.1: yüz bu kadar sn güncellenmediyse "konuşuyor" sayılmaz (dokunuş kilidi olmasın)
ORTA_BASMA_SN = 1.0          # 0.6.0: yüzde bu kadar (ve uzun_basma_sn'den az) basılı tutmak dinlemeyi alır/bırakır
ORTA_BASMA_HAM = 300         # kalibrasyonsuz: ham dokunmatik biriminde (0..4095) en çok bu kadar kayma
DIKEY_KAYDIRMA_PX = 40        # listelerde (ayarlar) dikey sürükleme
EN_KISA_KARE_SN = 0.03        # olay sonrası hemen çizimde iki kare arası en az
YUZ_GUNCELLEME_SN = 0.25      # yüz metin/zarf güncellemesi en geç bu kadar sonra çizilir
DONDUR_EN_COK_SN = 600        # `dondur N` (bekçi sınaması) üst sınırı
SES_DURUMU_EN_COK = 2048      # `ses-durum` gövdesi (bayt)
TUR_AD = {"zamanlayici": "Zamanlayıcı", "alarm": "Alarm", "hatirlatma": "Hatırlatma"}
# dayanıklılık (0.5.1)
DONGU_HATA_SINIRI = 20        # art arda bu kadar tur hata verirse kontrollü çıkış (~35 sn; bekçi nabzı sürer)
DONGU_HATA_BEKLE_SN = (0.2, 2.0)  # hatalı turdan sonra bekleme: 0,2 sn'den ikiye katlanarak en çok 2 sn
HATA_KAYIT_SN = 60.0          # aynı türden hata (döngü, sayfa) en çok bu aralıkla yığınıyla günlüğe yazılır
FB_YENIDEN_AC_HATA = 3        # çerçeve yazımı art arda bu kadar G/Ç hatası verince aygıt yeniden açılır
CIKIS_DONGU_HATASI = 70       # kontrollü çıkış kodu (EX_SOFTWARE): Restart=on-failure yeniden başlatır


def log(*parca):
    print(*parca, flush=True)


class Uygulama:
    def __init__(self, secenek):
        self.secenek = secenek
        self.ayar = ayar_modulu.yukle()
        self.cerceve = Cerceve(secenek.aygit, self.ayar["renk_sirasi"], self.ayar["renk_ters"])
        self.gen, self.yuk = self.cerceve.gen, self.cerceve.yuk
        self.kuyruk = queue.Queue()
        self.durum = Durum()
        self.sistem = SistemOlcer()
        self.sayfalar = sayfalari_olustur()
        self.no = 0
        self.kip = "normal"           # normal | renk | kalibrasyon
        self.renk_bitis = 0.0
        self.renk = RenkSinamasi()
        self.kalibrasyon = None
        self.uzun_yoksay = False      # kalibrasyonu açan uzun basmanın bırakılışını sayma
        self.zemin = tema.zemin_olustur(self.gen, self.yuk)
        self.usr1 = 0
        self.son_tam = time.monotonic()
        self.son_etkinlik = time.monotonic()      # yalnız yüz sayfası yoksa (eski 120 sn kuralı)
        self.kare = 0
        # hata sayaçları (durum → "hata"): ana döngü turları, çerçeve G/Ç, sayfa başına çizim
        self.dongu_hata_ardisik = 0
        self.dongu_hata_toplam = 0
        self.dongu_son_hata = None
        self._son_dongu_kaydi = -math.inf
        self.fb_hata_ardisik = 0
        self.fb_hata_toplam = 0
        self.sayfa_hatalari = {}
        self._sayfa_hata_kaydi = {}
        self.cikis_kodu = 0
        self.denetim = None
        self.ciz_ms = 0.0
        self.son_yazilan = []
        self.maestro = None
        self.dokunmatik = None
        # yüz (sesli asistan durumu) ve son olaylar
        self.yuz = yuz_modulu.YuzDurumu()
        adlar = [s.ad for s in self.sayfalar]
        self.yuz_no = adlar.index("yuz") if "yuz" in adlar else None
        self.ana_no = self.yuz_no if self.yuz_no is not None else 0     # ana sayfa: yüz
        self.no = self.ana_no
        # sayfa yönlendirme: yüz ana sayfa; dinlenirken yüz/saat döngüsü; elle gezinme önceliklidir
        self.yon = yuz_modulu.Yonlendirici(
            self.yuz_no, adlar.index("bekleme") if "bekleme" in adlar else None, time.monotonic(),
            elle_sn=self.ayar.get("bekleme_donus_sn") or 0,
            yuz_sn=self.ayar.get("yuz_dongu_yuz_sn", yuz_modulu.YUZ_DONGU_SN),
            saat_sn=self.ayar.get("yuz_dongu_saat_sn", yuz_modulu.SAAT_DONGU_SN),
            kip=self.ayar.get("yuz_dongu_kip", "yuz"))
        self.dongu_kaydi = 0              # döngü geçişlerinden günlüğe yazılan (her döngü başında sıfır)
        self.kalibrasyon_donus = None     # kalibrasyon bitince dönülecek sayfa (ayarlardan başlatıldıysa)
        self.cikis = False                # ekranı yeniden başlat: döngü çıkar, systemd yeniden başlatır
        self._onceki_no = None            # son çizilen sayfa (ayrıldı kancası)
        for s in self.sayfalar:           # ayarlar sayfası uygulamanın eylemlerini kullanır
            bagla = getattr(s, "uygulamaya_bagla", None)
            if bagla:
                bagla(self)
        self.olaylar = deque(maxlen=yuz_modulu.OLAY_EN_COK)
        # zamanlayıcı/alarm (calistir'da kurulur: SQLite), uyarı perdesi (zil, duyuru), duyuru listesi, bekçi
        self.zaman = None
        self.zaman_hata = None
        self.uyarilar = UyariYoneticisi(kayit=log)
        self.duyurular = deque(maxlen=duyuru_modulu.LISTE_EN_COK)
        self.zil = None
        self.bekci = Bekci()
        self.dondur_sn = 0.0
        self.ses_durumu = None            # ses istemcisinin son bildirdiği (`ses-durum`): uyandırma sayaçları
        self.dinleme = yuz_modulu.DinlemeDurumu()   # 0.6.0: `dinleme` komutu (etkin uç, mikrofon göstergesi)
        from . import kip as _kip
        from . import nobet as nobet_modulu
        self.nobet = nobet_modulu.NobetDurumu(os.path.join(os.path.dirname(_kip.kip_yolu()), "nobet.json"))
        if self.nobet.yukle():                    # 0.6.1: servis yeniden başladı; bayatsa "bilinmiyor"/yok (ttl)
            log(f"nöbet durumu geri yüklendi: {self.nobet.ozet()}")
        self._duzey, self._duzey_istek, self._duzey_is = (None, 0.0), 0.0, None   # 0.7.1: ayarlar → SES
        self.mik_istek = {"son": None, "hata": None, "sayi": 0}   # 0.6.0: dokunarak dinleme isteği (ses.sock)
        self.yeniden_exec = False         # "ekranı yeniden başlat": süreç kendini yeniden yükler (execv)
        self._son_uyari = None            # son görünen perdenin kimliği (değişince sayfa/zil)
        self._son_zaman_hatasi = 0.0
        self.sessiz = None                # sensei-kip sessiz: {"bas", "bitis" (epoch | None), "kaynak"}
        self.kip_yolu = None              # /run/sensei/kip.json (calistir'da)
        # kare zamanlaması
        self.acil = False                 # olay sonrası hemen çizilsin
        self.son_kare_t = 0.0
        self.sonraki_kare = 0.0
        self.ciz_ms_toplam = 0.0
        self._son_cizilen = None

    # ------------------------------------------------------------ çalıştır
    def calistir(self):
        c = self.cerceve
        log(f"SENSEI ekran {SURUM}: {c.aygit} '{c.ad}' {c.gen}x{c.yuk} {c.bpp}bpp stride={c.stride} "
            f"kanallar={c.kanallar} renk_sirasi={c.renk_sirasi}")
        log(f"dokunmatik kalibrasyonu: {'var' if self.kalibre() else 'yok (dokun = sonraki sayfa)'}")
        a = self.ayar
        self.maestro = MaestroYoklayici(self.durum, a["maestro_saglik_url"], a["maestro_aralik_sn"],
                                        a["maestro_zaman_asimi_sn"])
        self.maestro.start()
        AgIzleyici(self.durum).start()
        GucIzleyici(self.durum).start()
        self.dokunmatik = Dokunmatik(self.kuyruk, float(a.get("uzun_basma_sn", 3.0)))
        self.dokunmatik.start()
        self.denetim = DenetimSunucusu(self.kuyruk, kayit=log, durum_bildir=self._denetim_durumu)
        self.denetim.start()
        self.zaman_kur()
        self.sessiz_yukle()

        signal.signal(signal.SIGTERM, self._sigterm)
        signal.signal(signal.SIGUSR1, self._sigusr1)

        if self.secenek.kalibre:
            self.kalibrasyonu_baslat()
        elif a.get("acilista_renk_sinamasi") and not self.secenek.renk_yok:
            self.renk_goster(int(a.get("renk_sinamasi_sn", 6)))

        try:
            try:
                self.gonder()
            except Exception as e:              # noqa: BLE001 — ilk kare olmadı: döngü yeniden dener ve sayar
                self._dongu_hatasi(e)
            self.bekci.hazir(f"SENSEI ekran {SURUM}")
            if self.bekci.etkin:
                log(f"bekçi: systemd'ye hazır bildirildi (nabız aralığı "
                    f"{self.bekci.aralik if self.bekci.aralik else '-'} sn)")
            while True:
                try:
                    self._dongu_turu()
                except Exception as e:          # noqa: BLE001 — tek tur bozulur, süreç değil (SystemExit geçer)
                    self._dongu_hatasi(e)
                    continue
                if self.dongu_hata_ardisik:
                    log(f"ana döngü düzeldi ({self.dongu_hata_ardisik} hatalı turdan sonra)")
                    self.dongu_hata_ardisik = 0
                    self.bekci.durum(f"SENSEI ekran {SURUM}")
        except SystemExit as e:
            if isinstance(e.code, int) and e.code:
                self.cikis_kodu = e.code
            log("SENSEI ekran durduruluyor" + (f" (çıkış {self.cikis_kodu})" if self.cikis_kodu else ""))
        finally:
            if self.zil is not None:
                self.zil.durdur()
            self.cerceve.kapat()
        if self.yeniden_exec:
            # Restart=on-failure 0 çıkışını yeniden başlatmaz ve StartLimitBurst sayılmasın: aynı PID'de yeniden yükle
            os.execv(sys.executable, [sys.executable, "-m", "sensei", *sys.argv[1:]])
        if self.cikis_kodu:
            sys.exit(self.cikis_kodu)         # sıfırdan farklı çıkış: systemd (Restart=on-failure) yeniden başlatır

    def _dongu_turu(self):
        """Ana döngünün bir turu: nabız, olaylar, zaman/uyarı adımı, zamanlayıcılar, gerekirse kare."""
        self.bekci.nabiz()
        hedef = self.sonraki_kare
        if self.acil:
            hedef = min(hedef, self.son_kare_t + EN_KISA_KARE_SN)
        bekle = max(0.0, hedef - time.monotonic())
        try:
            olay = self.kuyruk.get(timeout=bekle)
        except queue.Empty:
            olay = None
        while olay is not None:
            self.isle(olay)
            try:
                olay = self.kuyruk.get_nowait()
            except queue.Empty:
                olay = None
        while self.usr1:
            self.usr1 -= 1
            self.sayfa_degistir(+1)
        if self.dondur_sn:
            # bekçi sınaması: ana döngü bilerek takılır (nabız gitmez; systemd WatchdogSec sonra öldürür)
            n, self.dondur_sn = self.dondur_sn, 0.0
            log(f"dondur: ana döngü {n:.0f} sn donduruluyor (yalnız sınama; bekçi nabzı gitmeyecek)")
            time.sleep(n)
            log("dondur: döngü sürüyor (bekçi süreci öldürmedi)")
        if self.cikis:
            log("ekran yeniden başlatılıyor (ayarlardan istendi; süreç kendini yeniden yükler)")
            self.yeniden_exec = True
            raise SystemExit(0)
        self.zaman_adim()
        self.zamanlayicilar()
        simdi = time.monotonic()
        if simdi >= self.sonraki_kare or (self.acil and simdi >= self.son_kare_t + EN_KISA_KARE_SN):
            self.gonder()

    def _dongu_hatasi(self, e):
        """Bir tur hata verdi: say, sınırlı sıklıkla günlüğe yaz, kısa bekle. Art arda DONGU_HATA_SINIRI hatada
        SystemExit(CIKIS_DONGU_HATASI): sonsuz sessiz hata döngüsü yerine systemd yeniden başlatsın."""
        self.dongu_hata_ardisik += 1
        self.dongu_hata_toplam += 1
        n = self.dongu_hata_ardisik
        self.dongu_son_hata = f"{type(e).__name__}: {e}"[:200]
        simdi = time.monotonic()
        if n == 1 or simdi - self._son_dongu_kaydi >= HATA_KAYIT_SN:
            self._son_dongu_kaydi = simdi
            log(f"ana döngü hatası ({n}. art arda, toplam {self.dongu_hata_toplam}):\n"
                + "".join(traceback.format_exception(type(e), e, e.__traceback__)).rstrip())
            self.bekci.durum(f"SENSEI ekran {SURUM} · ana döngü hatası: {self.dongu_son_hata[:80]}")
        if n >= DONGU_HATA_SINIRI:
            log(f"ana döngü {n} tur art arda hata verdi (son: {self.dongu_son_hata}): kontrollü çıkılıyor "
                f"(çıkış {CIKIS_DONGU_HATASI}), systemd yeniden başlatacak")
            self.bekci.durum(f"SENSEI ekran {SURUM} · ana döngü hatası: yeniden başlatılıyor")
            raise SystemExit(CIKIS_DONGU_HATASI)
        time.sleep(min(DONGU_HATA_BEKLE_SN[1], DONGU_HATA_BEKLE_SN[0] * 2 ** (n - 1)))

    def _denetim_durumu(self, metin):
        """Denetim soketi iş parçacığının bildirimi (bağlanamadı / düzeldi) → systemd durum satırı (STATUS=)."""
        self.bekci.durum(f"SENSEI ekran {SURUM}" + (f" · {metin}" if metin else ""))

    def _sigterm(self, *_):
        raise SystemExit(0)

    def _sigusr1(self, *_):
        self.usr1 += 1

    # ------------------------------------------------------------ durum yardımcıları
    def kalibre(self):
        dm = self.ayar.get("dokunmatik")
        return bool(dm and dm.get("matris"))

    def baglam(self):
        simdi = time.time()
        mono = time.monotonic()
        return Baglam(simdi=simdi, lt=time.localtime(simdi), durum=self.durum, sistem=self.sistem,
                      ayar=self.ayar, gen=self.gen, yuk=self.yuk, no=self.no, toplam=len(self.sayfalar),
                      yuz=self.yuz, olaylar=tuple(self.olaylar), mono=mono,
                      son_dokunus=self.son_etkinlik, uyari=self.uyarilar.gorunum(mono), zaman=self.geri_sayim(),
                      duyurular=tuple(self.duyurular), sessiz=self.sessiz is not None,
                      dinleme=self.dinleme.gecerli(mono), mik_dokun=self.mik_dokun, yanit_dokun=self.yanit_dokun,
                      nobet=self.nobet.ibare(simdi), nobette=self.nobet.nobette(simdi))

    def sayfa_degistir(self, adim):
        self.elle_sayfa((self.no + adim) % len(self.sayfalar))

    def elle_sayfa(self, no):
        """Elle (dokunma, kaydırma, denetim komutu, SIGUSR1) sayfa seçimi: bekleme döngüsü durur."""
        simdi = time.monotonic()
        if no != self.no:
            # Sayfaya girişte hareketsizlik sayacını HEMEN sıfırla: yoksa ayarlar sayfası, ilk kare çizilmeden çalışan zaman
            # aşımı denetiminde eski dokunuş saatiyle "60 sn dokunulmadı" sayılıp anında kapanıyordu.
            acildi = getattr(self.sayfalar[no], "acildi", None)
            if acildi:
                acildi()
        self.no = no
        self.son_etkinlik = simdi
        self.yuz.elle_degisti(simdi)
        if self.yon.elle_secti(simdi):
            sure = self.yon.elle_sn
            log(f"elle gezinme ('{self.sayfalar[no].ad}'): bekleme döngüsü durdu"
                + (f", {sure:.0f} sn dokunulmazsa ana sayfaya (yüz) dönülür" if sure else ""))
        self.acil = True

    def kare_araligi(self):
        """Görünen sayfanın istediği kare aralığı (sn); None = saniye başında 1 Hz."""
        if self.kip != "normal":
            return None
        sayfa = self.sayfalar[self.no]
        aralik = getattr(sayfa, "aralik", None)
        if aralik is None:
            return None
        try:
            a = aralik(self.baglam())
        except Exception as e:                  # noqa: BLE001 — sayfa hatası yalnız o sayfayı bozar
            self._sayfa_hatasi(sayfa, e)
            return None
        return a if a and a < 1.0 else None

    def renk_goster(self, sn):
        self.kip = "renk"
        self.renk_bitis = time.monotonic() + sn

    def kalibrasyonu_baslat(self, donus=False):
        """donus=True: bitince (ya da iptal olunca) o anki sayfaya dönülür (ayarlardan başlatıldı)."""
        self.kalibrasyon = Kalibrasyon()
        self.kip = "kalibrasyon"
        self.kalibrasyon_donus = self.no if donus else None
        log("kalibrasyon kipi açıldı" + (f" (bitince '{self.sayfalar[self.no].ad}' sayfasına dönülür)" if donus else ""))

    # ------------------------------------------------------------ ayarlar sayfasının eylemleri
    def ayar_degistir(self, degisiklik):
        """ayar.json'a yazar (atomik) ve yeniden başlatmadan uygular. None = varsayılana dön."""
        for k, v in degisiklik.items():
            self.ayar[k] = ayar_modulu.VARSAYILAN.get(k) if v is None else v
        ayar_modulu.kaydet(degisiklik)
        self.ayar_uygula()
        log("ayar değişti: " + ", ".join(f"{k}={v}" for k, v in degisiklik.items()))
        self.acil = True

    def ayar_uygula(self):
        a = self.ayar
        self.yon.ayarla(elle_sn=a.get("bekleme_donus_sn") or 0, yuz_sn=a.get("yuz_dongu_yuz_sn", 10),
                        saat_sn=a.get("yuz_dongu_saat_sn", 5), kip=a.get("yuz_dongu_kip", "yuz"))
        # göz ayarları ve replikler her karede self.ayar'dan okunur (sayfalar/yuz.py)

    def ana_sayfaya_don(self):
        simdi = time.monotonic()
        self.no = self.ana_no
        self.son_etkinlik = simdi
        self.yon.ana(simdi)
        self.acil = True

    def ekrani_yeniden_baslat(self):
        self.cikis = True

    def cihaz_komutu(self, komut):
        """reboot | poweroff (polkit kuralı: sistem/50-sensei.rules). (başarılı mı, ileti)."""
        if komut not in ("reboot", "poweroff"):
            return False, "bilinmeyen komut"
        log(f"cihaz komutu (ayarlardan): systemctl {komut}")
        try:
            p = subprocess.run(["systemctl", komut], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as e:
            return False, type(e).__name__
        if p.returncode != 0:
            log(f"systemctl {komut} başarısız: {p.stderr.strip()[:200]}")
            return False, (p.stderr.strip().splitlines() or ["başarısız"])[-1][:60]
        return True, "tamam"

    def saat_dilimi(self):
        try:
            hedef = os.readlink("/etc/localtime")
            return hedef.split("zoneinfo/", 1)[1] if "zoneinfo/" in hedef else hedef
        except OSError:
            return ""

    def saat_dilimi_ayarla(self, tz):
        log(f"saat dilimi (ayarlardan): {self.saat_dilimi()} → {tz}")
        try:
            p = subprocess.run(["timedatectl", "set-timezone", tz], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as e:
            return False, type(e).__name__
        if p.returncode != 0:
            return False, (p.stderr.strip().splitlines() or ["başarısız"])[-1][:60]
        time.tzset()
        if self.zaman is not None:
            self.zaman.tz_yenile()
        return True, f"Saat dilimi: {tz}"

    # ------------------------------------------------------------ zamanlayıcı, alarm, duyuru (uyarı perdesi)
    def zaman_kur(self):
        """Zaman deposunu açar (SQLite). Açılamazsa zamanlayıcısız sürer (komutlar "depo" hatası verir)."""
        from .ses.uc import ZilCalici, zil_sesi
        from .zaman.yonetici import ZamanYoneticisi
        try:
            self.zaman = ZamanYoneticisi(kayit=log)
            o = self.zaman.ozet()
            log(f"zaman deposu: {o['db']} ({o['bekleyen']} bekleyen kayıt)")
        except Exception as e:                  # noqa: BLE001 — ekran zamanlayıcısız da çalışmalı
            self.zaman, self.zaman_hata = None, f"{type(e).__name__}: {e}"
            log(f"zaman deposu açılamadı, zamanlayıcılar kapalı: {self.zaman_hata}")
        self.zil = ZilCalici(ses=zil_sesi(self.ayar.get("zil_dosyasi")), kayit=log)

    # ------------------------------------------------------------ sessiz kip (sensei-kip)
    def sessiz_yukle(self):
        """Servis yeniden başladıysa (bekçi) /run/sensei/kip.json'daki sessiz kip sürer; süresi dolduysa silinir."""
        from .kip import kip_yolu
        self.kip_yolu = kip_yolu()
        try:
            with open(self.kip_yolu, encoding="utf-8") as f:
                v = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(v, dict) and v.get("sessiz") and (v.get("bitis") is None or v["bitis"] > time.time()):
            self.sessiz = {"bas": v.get("bas"), "bitis": v.get("bitis"), "kaynak": v.get("kaynak", "")}
            log(f"sessiz kip sürüyor (önceki süreçten): {self._sessiz_metni()}")

    def _sessiz_kaydet(self):
        if not self.kip_yolu:
            return
        try:
            if self.sessiz is None:
                os.unlink(self.kip_yolu)
            else:
                gecici = self.kip_yolu + ".gecici"
                with open(gecici, "w", encoding="utf-8") as f:
                    json.dump(dict(self.sessiz, sessiz=True), f)
                os.replace(gecici, self.kip_yolu)
        except FileNotFoundError:
            pass
        except OSError as e:
            log(f"sessiz kip kaydedilemedi: {e}")

    def _sessiz_metni(self):
        if not self.sessiz:
            return "kapalı"
        b = self.sessiz.get("bitis")
        return "süresiz" if b is None else time.strftime("%H:%M'e kadar", time.localtime(b))

    def sessiz_ayarla(self, acik, sure_dk=None, kaynak=""):
        if acik:
            simdi = time.time()
            self.sessiz = {"bas": simdi, "bitis": None if sure_dk is None else simdi + sure_dk * 60, "kaynak": kaynak}
            log(f"sessiz kip açıldı ({self._sessiz_metni()}{', ' + kaynak if kaynak else ''})")
        elif self.sessiz is not None:
            self.sessiz = None
            log("sessiz kip kapandı")
        self._sessiz_kaydet()
        self.acil = True

    def sessiz_durum(self):
        from .kip import durum_sozlugu
        return durum_sozlugu(self.sessiz)

    def sessiz_degistir(self):
        """Ayarlar sayfasındaki aç/kapa (süresiz)."""
        self.sessiz_ayarla(self.sessiz is None, kaynak="ekran")
        return self.sessiz is not None

    def sessiz_adim(self):
        if self.sessiz and self.sessiz.get("bitis") is not None and time.time() >= self.sessiz["bitis"]:
            log("sessiz kip süresi doldu: normal kip")
            self.sessiz_ayarla(False)

    def kip_komutu(self, govde):
        from . import kip as kip_modulu
        try:
            v = json.loads(govde)
            if not isinstance(v, dict):
                raise ValueError("JSON nesnesi bekleniyor")
            if v.get("islem") == "nobet":
                return self.nobet_komutu(v)
            d = kip_modulu.dogrula(v.get("islem"), v.get("sure_dk"))
        except ValueError as e:
            return json.dumps({"hata": str(e) or "geçersiz JSON", "kod": "dogrulama"}, ensure_ascii=False)
        if d["islem"] != "durum":
            self.sessiz_ayarla(d["islem"] == "sessiz", d["sure_dk"], "komut")
        return json.dumps(dict(self.sessiz_durum(), tamam=True), ensure_ascii=False)

    def nobet_komutu(self, v):
        """kip {"islem": "nobet", "durum": acik|duraklatildi|kapali|durum, "bas", "olay", "son", "neden", "ttl"} (0.6.1):
        evin nöbet kipi (doğruluk kaynağı Maestro paneli; sensei/nobet.py). Yeni hareket: kısa tepki perdesi."""
        from . import nobet as nobet_modulu
        if v.get("durum") == "durum":
            return json.dumps({"tamam": True, "nobet": self.nobet.ozet()}, ensure_ascii=False)
        try:
            a = nobet_modulu.dogrula(v.get("durum"), v.get("bas"), v.get("olay"), v.get("son"), v.get("neden"), v.get("ttl"))
        except ValueError as e:
            return json.dumps({"hata": str(e), "kod": "dogrulama"}, ensure_ascii=False)
        degisti, hareket = self.nobet.uygula(a)
        if degisti:
            log(f"nöbet: {self.nobet.gorunen() or 'kapalı'}" + (f" ({a['neden']})" if a["neden"] else ""))
        if hareket:
            saat = nobet_modulu.saat(a["son"])
            log(f"nöbet: hareket {saat} (olay {a['olay']})")
            self.uyarilar.ekle(Uyari("nobet", "nobet", f"Hareket: {saat}", "Kamera · ev nöbet kipinde",
                                     sure_sn=nobet_modulu.HAREKET_SN, kaynak="nobet"), self.yuz_bos())
            self._uyari_denetle()
            self.olaylar.append({"zaman": time.time(), "tur": "bilgi", "metin": f"Nöbet: hareket {saat}"})
        if degisti or hareket:
            self.acil = True
        return json.dumps({"tamam": True, "nobet": self.nobet.ozet(), "hareket": hareket}, ensure_ascii=False)

    def yuz_bos(self):
        """Yüz dinleniyor mu (ses istemcisinin turu ya da sensei-soyle sürmüyor): duyurular buna göre sıraya girer."""
        return self.yuz.durum in yuz_modulu.DINLENME

    def zaman_adim(self):
        if self.zaman is not None:
            try:
                for o in self.zaman.adim():
                    self._zaman_olayi(o)
            except Exception:                   # noqa: BLE001
                if time.monotonic() - self._son_zaman_hatasi > 60:
                    self._son_zaman_hatasi = time.monotonic()
                    log("zaman adımı hata verdi:\n" + traceback.format_exc())
        self.sessiz_adim()
        for u, neden in self.uyarilar.adim(self.yuz_bos()):
            self._uyari_bitti(u, neden)
        self._uyari_denetle()

    def _zil_basligi(self, k, o):
        etiket = k.etiket
        if k.tur == "zamanlayici":
            baslik = "Süre doldu" + (f": {etiket}" if etiket else "")
            alt = f"{zaman_ay.sure_metni(k.sure_sn or 0)} zamanlayıcı · dokunun, susar"
        else:
            saat = time.strftime("%H:%M", time.localtime(o["planlanan_utc"]))
            baslik = f"{TUR_AD[k.tur]}: {etiket or saat}"
            gec = o.get("gec_sn") or 0
            alt = saat + (f" · {gec / 60:.0f} dk geç" if gec >= 90 else "") + " · dokunun, susar"
        return baslik, alt

    def _zaman_olayi(self, o):
        if o["olay"] == "cal":
            k = o["kayit"]
            baslik, alt = self._zil_basligi(k, o)
            u = Uyari("zil", "zil", baslik, alt, sure_sn=o["kalan_sn"], kaynak="zaman", ates_id=o["ates_id"],
                      zaman_id=k.id)
            durum = self.uyarilar.ekle(u, self.yuz_bos())
            log(f"zaman: #{k.id} çalıyor: {baslik} ({durum})" + (" [yeniden başlatmadan sonra]" if o.get("yeniden")
                                                                 else ""))
            self.olaylar.append({"zaman": time.time(), "tur": "bilgi", "metin": baslik})
        elif o["olay"] == "kacti":
            k = o["kayit"]
            saat = time.strftime("%H:%M", time.localtime(o["planlanan_utc"]))
            ad = TUR_AD[k.tur] + (f" ({k.etiket})" if k.etiket else "")
            self.duyuru_ekle({"metin": f"Kaçırıldı: {ad}, {saat}'te çalacaktı (cihaz kapalı ya da saat yanlıştı)",
                              "siddet": "bilgi", "kaynak": "zaman", "sure": None})
        elif o["olay"] == "bilgi":
            self.olaylar.append({"zaman": time.time(), "tur": "bilgi", "metin": o["metin"][:300]})

    def _uyari_bitti(self, u, neden):
        if u.tur == "zil":
            sonuc = {"dokunus": "sustu", "sustur": "sustu", "iptal": "iptal"}.get(neden, "zaman_asimi")
            if self.zaman is not None and u.ates_id:
                self.zaman.cal_bitti(u.ates_id, sonuc)
            log(f"zaman: zil #{u.zaman_id} bitti: {neden}")
            if sonuc == "zaman_asimi":
                metin = f"Kaçtı: {u.baslik} ({zaman_ay.sure_metni(u.sure_sn or 0)} çaldı, dokunulmadı)"
                self.olaylar.append({"zaman": time.time(), "tur": "bilgi", "metin": metin[:300]})
                self.duyurular.append({"zaman": time.time(), "siddet": "bilgi", "kaynak": "zaman", "metin": metin,
                                       "durum": "liste", "kimlik": 0})
        elif u.tur == "nobet":
            log(f"nöbet tepkisi #{u.kimlik} bitti: {neden}")
        else:
            for d in self.duyurular:
                if d.get("kimlik") == u.kimlik and d.get("durum") != "cozuldu":
                    d["durum"] = "cozuldu" if neden == "cozuldu" else "kapandi"
            log(f"duyuru #{u.kimlik} kapandı: {neden}")
        self.acil = True

    def _uyari_denetle(self):
        """Görünen perde değişti mi: yeni perde yüz sayfasını getirir; zil sesi (hoparlör varsa) açılır/kapanır."""
        e = self.uyarilar.etkin
        kimlik = e.kimlik if e is not None else None
        if kimlik == self._son_uyari:
            return
        self._son_uyari = kimlik
        self.acil = True
        if e is not None:
            log(f"uyarı perdesi: #{e.kimlik} {e.siddet}" + (f" ({e.kaynak})" if e.kaynak else ""))
            self._yuze_gec()
        if self.zil is not None:
            if e is not None and e.tur == "zil":
                n = self.zil.baslat()
                if n != "zaten çalıyor":
                    log(f"zil: {n}")
            else:
                self.zil.durdur()

    def _yuze_gec(self):
        """Perde gelince yüz sayfasına geç: son 30 sn içinde elle gezinildiyse ya da ayarlar açıksa geçme."""
        if self.yuz_no is None or self.kip != "normal" or self.no == self.yuz_no:
            return
        simdi = time.monotonic()
        sayfa = self.sayfalar[self.no]
        if getattr(sayfa, "yuzu_engelle", False) and getattr(sayfa, "acik", False):
            return
        if simdi - self.son_etkinlik < yuz_modulu.ELLE_KORUMA_SN:
            return
        self.no = self.yuz_no
        self.yon.elle = False

    def uyari_dokun(self):
        """Yüz sayfasında perde görünürken dokunuş onu kapatır (zil susar). İşlendiyse True."""
        if self.kip != "normal" or self.no != self.yuz_no or self.uyarilar.etkin is None:
            return False
        biten = self.uyarilar.dokun()
        if biten:
            log(f"uyarı perdesi dokunuşla kapandı (#{biten[0].kimlik} {biten[0].siddet})")
            self._uyari_bitti(*biten)
        self._uyari_denetle()
        return True

    def duyuru_ekle(self, d):
        """Doğrulanmış duyuru (duyuru.dogrula) → çözülme, sessiz saat kuralı, perde ya da yalnız liste.
        Döner: (durum, kimlik)."""
        lt = time.localtime()
        kayit = {"zaman": time.time(), "siddet": d["siddet"], "kaynak": d["kaynak"], "metin": d["metin"], "kimlik": 0}
        if d.get("anahtar"):
            kayit["anahtar"] = d["anahtar"]
        if duyuru_modulu.cozulme_mi(d):
            sonuc = self._cozulme(d, kayit)
            if sonuc is not None:
                return sonuc
        sessiz = None
        if d["siddet"] != "kritik":
            if self.sessiz is not None:
                sessiz = "sessiz_kip"
            elif duyuru_modulu.sessiz_saat_mi(lt.tm_hour, self.ayar.get("duyuru_sessiz_saat")):
                sessiz = "sessiz_saat"
        if sessiz:
            kayit["durum"] = sessiz
            self.duyurular.append(kayit)
            log(f"duyuru ({d['siddet']}{', ' + d['kaynak'] if d['kaynak'] else ''}): {sessiz}, yalnız listeye")
            return sessiz, 0
        u = Uyari("duyuru", d["siddet"], d["kaynak"], d["metin"], sure_sn=d.get("sure"), kaynak=d["kaynak"],
                  anahtar=d.get("anahtar", ""))
        durum = self.uyarilar.ekle(u, self.yuz_bos())
        kayit.update(durum=durum, kimlik=u.kimlik)
        self.duyurular.append(kayit)
        log(f"duyuru #{u.kimlik} ({d['siddet']}{', ' + d['kaynak'] if d['kaynak'] else ''}, {len(d['metin'])} "
            f"karakter): {durum}; ses: {duyuru_modulu.duyuru_sesi(d['siddet'])}")
        self._uyari_denetle()
        return durum, u.kimlik

    def _cozulme(self, d, kayit):
        """Çözülme bildirimi: aynı kaynaktan aynı olayı anlatan duyuru perdelerini (görünen ve sıradaki) kapatır;
        görünen kapandıysa yüz birkaç saniye "çözüldü" gösterir (sakinleşen gözler), sonra normale döner (replikler
        kaldığı yerden sürer). Gece sessiz saati/sessiz kip bunu engellemez: ekran zaten perde için uyanıktı.
        Hiçbir perde eşleşmezse None: bildirim olağan duyuru gibi işlenir. Döner: ("cozuldu", görünüm kimliği | 0)."""
        biten, gorunum = self.uyarilar.coz(
            lambda u: duyuru_modulu.cozer_mi(d, u.metin, u.kaynak, u.anahtar),
            metin=duyuru_modulu.cozulme_gorunumu(d["metin"]), kaynak=d["kaynak"], bos=self.yuz_bos())
        if not biten:
            log(f"çözülme bildirimi ({d['kaynak'] or 'kaynaksız'}): eşleşen perde yok, olağan duyuru gibi işleniyor")
            return None
        for u, neden in biten:
            self._uyari_bitti(u, neden)
        kimlik = gorunum.kimlik if gorunum is not None else 0
        kayit.update(durum="cozuldu", kimlik=kimlik, kapatilan=[u.kimlik for u, _ in biten])
        self.duyurular.append(kayit)
        log(f"çözülme ({d['kaynak'] or 'kaynaksız'}): " + ", ".join(f"#{u.kimlik} {u.siddet}" for u, _ in biten)
            + " kapandı; " + (f"çözüldü görünümü #{kimlik} ({COZULDU_SN:.0f} sn)" if gorunum is not None
                              else "görünüm yok (perde sıradaydı ya da yüz meşgul)"))
        self._uyari_denetle()
        return "cozuldu", kimlik

    def geri_sayim(self):
        if self.zaman is None:
            return ()
        return tuple((k.etiket, kalan) for k, kalan in self.zaman.etkin_zamanlayicilar())

    # ayarlar sayfasının "Zamanlayıcılar" bölümü (eylemci arayüzü)
    def zaman_liste(self):
        return self.zaman.liste() if self.zaman is not None else []

    def zaman_kur_sure(self, sure_sn, etiket=""):
        if self.zaman is None:
            return False, "zaman deposu yok"
        try:
            k = self.zaman.kur_zamanlayici(sure_sn, etiket, olusturan="ekran")
        except ValueError as e:
            return False, str(e)
        self.acil = True
        return True, f"#{k.id} {zaman_ay.sure_metni(sure_sn)} kuruldu"

    def zaman_iptal(self, kimlik):
        if self.zaman is None:
            return []
        ids = self.zaman.iptal(kimlik)       # bekleyenler; çalan tek seferlik kayıt artık "bitti"dir, zili ayrıca kalkar
        if kimlik is None:
            biten = [(u, "iptal") for u, _ in self.uyarilar.sustur()]
        else:
            biten = self.uyarilar.zaman_iptal(set(ids) | {int(kimlik)})
        for u, _ in biten:
            self._uyari_bitti(u, "iptal")
        self._uyari_denetle()
        return sorted(set(ids) | {u.zaman_id for u, _ in biten})

    def zamanlayicilar(self):
        simdi = time.monotonic()
        if self.kip == "renk" and simdi >= self.renk_bitis:
            self.kip = "normal"
        if self.kip == "kalibrasyon":
            sonuc = self.kalibrasyon.denetle()
            if sonuc:
                log(f"kalibrasyon kipi kapandı: {sonuc}")
                self.kip = "normal"
                self.kalibrasyon = None
                donus, self.kalibrasyon_donus = self.kalibrasyon_donus, None
                if donus is not None:
                    self.elle_sayfa(donus)      # ayarlardan başlatıldı: ayarlar sayfasına dön
                else:
                    self.no = self.ana_no
                    self.son_etkinlik = simdi
                    self.yon.ana(simdi)
        sayfa = self.sayfalar[self.no]
        if self.kip == "normal" and hasattr(sayfa, "zaman_asimi"):
            try:
                asti = sayfa.zaman_asimi(simdi)
            except Exception as e:              # noqa: BLE001 — sayfa hatası: ana sayfaya düşülür
                self._sayfa_hatasi(sayfa, e)
                asti = False
            if asti:
                log(f"'{sayfa.ad}' sayfasında {getattr(sayfa, 'ZAMAN_ASIMI_SN', 60):.0f} sn dokunulmadı: "
                    "kilitlendi, ana sayfaya dönüldü")
                self.ana_sayfaya_don()
            else:
                self.yon.etkinlik(simdi)        # ayarlar açıkken genel "elle gezinme sonrası dönüş" işlemez
        if self.yuz_no is not None:
            tutuyor = getattr(self.sayfalar[self.yuz_no], "tutuyor", None)
            tut = self.no == self.yuz_no and self.kip == "normal" and bool(tutuyor and tutuyor())
            no, neden = self.yon.karar(self.no, self.yuz, simdi, tut=tut, etkin=self.uyarilar.etkin is not None)
            if neden == "bayat":
                log(f"yüz: uzun süre komut gelmedi (konuşuyorken {yuz_modulu.BAYAT_KONUSMA_SN:.0f}, diğerlerinde {yuz_modulu.BAYAT_SN:.0f} sn), uykuya geçildi")
                self.acil = True
            if no != self.no:
                ad = self.sayfalar[no].ad
                if neden == "donus":
                    log(f"yüz: {self.yuz.durum} durumunda {yuz_modulu.DONUS_SN:.0f} sn geçti, '{ad}' sayfasına dönüldü")
                elif neden == "ana":
                    self.dongu_kaydi = 0
                    log(f"{self.yon.elle_sn:.0f} sn dokunulmadı: ana sayfaya (yüz) dönüldü, bekleme döngüsü başladı")
                elif neden == "dongu":
                    # döngü geçişleri: her döngü başlangıcından sonra ilk 6'sı yazılır (günlüğü doldurmasın)
                    self.dongu_kaydi += 1
                    if self.dongu_kaydi <= 6:
                        log(f"döngü: '{ad}' ({self.yon.dongu.sure:.0f} sn)"
                            + (" (sonraki döngü geçişleri yazılmıyor)" if self.dongu_kaydi == 6 else ""))
                elif neden == "etkin":
                    self.dongu_kaydi = 0
                self.no = no
                self.acil = True
        else:   # yüz sayfası yoksa eski kural: başka sayfada dokunulmazsa ilk sayfaya dön
            donus = self.ayar.get("bekleme_donus_sn") or 0
            if self.kip == "normal" and self.no != 0 and donus and simdi - self.son_etkinlik > donus:
                self.no = 0
        if simdi - self.son_tam > TAM_YENILEME_SN:
            self.son_tam = simdi
            self.cerceve.gecersiz()

    # ------------------------------------------------------------ olaylar
    def isle(self, olay):
        tur = olay[0]
        try:
            if tur in ("dokunus", "uzun"):
                self.acil = True
            if tur == "dokunus":
                self.dokunus_isle(olay[1])
            elif tur == "uzun":
                if self.kip != "kalibrasyon":
                    log("uzun basma: kalibrasyon başlıyor")
                    self.uzun_yoksay = True
                    # ayarlar sayfasındaysa (kalibrasyon isteniyor) bitince oraya dönülür
                    self.kalibrasyonu_baslat(donus=hasattr(self.sayfalar[self.no], "zaman_asimi")
                                             and self.kip == "normal")
            elif tur == "komut":
                olay[2].put(self.komut_isle(olay[1]))
        except Exception:
            log("olay işlenemedi:\n" + traceback.format_exc())
            if tur == "komut":
                olay[2].put(json.dumps({"hata": "iç hata"}))

    def dokunus_isle(self, g):
        self.son_etkinlik = time.monotonic()
        self.yon.etkinlik(self.son_etkinlik)
        m = (self.ayar.get("dokunmatik") or {}).get("matris")
        ekran = donustur(m, g.orta) if m else None
        if self.kip == "normal" and getattr(self.sayfalar[self.no], "gizli_dokunus", False):
            log(f"dokunuş: (gizli) {g.sure * 1000:.0f} ms")   # PIN ya da parola: yer, tuşu ele verir
        else:
            log(f"dokunuş: ham={tuple(round(v) for v in g.orta)} n={g.ornek} {g.sure * 1000:.0f} ms"
                + (" uzun" if g.uzun else "") + (f" ekran=({ekran[0]:.0f},{ekran[1]:.0f})" if ekran else ""))
        if self.kip == "kalibrasyon":
            if g.uzun and self.uzun_yoksay:
                self.uzun_yoksay = False
                return
            sonuc = self.kalibrasyon.dokunus(g)
            if sonuc and sonuc[0] == "kaydet":
                _, matris, hata = sonuc
                kayit = {"matris": matris, "hata_px": round(hata, 2), "tarih": time.strftime("%Y-%m-%dT%H:%M:%S")}
                self.ayar["dokunmatik"] = kayit
                ayar_modulu.kaydet({"dokunmatik": kayit})
                log(f"kalibrasyon kaydedildi: hata ±{hata:.2f} px matris={matris}")
            return
        self.uzun_yoksay = False
        if g.uzun:
            return  # uzun basma kalibrasyonu açtı; bırakış sayfa çevirmez
        if self.kip == "renk":
            self.kip = "normal"
            return
        if self.uyari_dokun():
            return                   # yüzde zil/duyuru: dokunuş susturur (sayfa değişmez; kalibrasyonsuz da)
        if self.sensei_konusuyor():
            # 0.7.1: SENSEI konuşurken (ses ya da yanıt altyazısı) ekranın HERHANGİ bir yerine,
            # hangi sayfada olursa olsun dokunmak konuşmayı keser ve dinlemeye geçer (sayfanın düğmesine gitmez)
            self.sustur_dinle()
            return
        if self.orta_basma_mi(g, m):
            self.mik_dokun("basili_tutma")   # 0.6.0: yüzde 1-2,5 sn basılı tutmak dinlemeyi alır/bırakır (kalibrasyonsuz da)
            return
        if not m:
            self.sayfa_degistir(+1)  # kalibrasyonsuz yedek davranış
            return
        bx, by = donustur(m, g.bas)
        sx, sy = donustur(m, g.son)
        dx, dy = sx - bx, sy - by
        sayfa = self.sayfalar[self.no]
        if abs(dx) >= KAYDIRMA_ESIGI_PX and abs(dx) > 1.5 * abs(dy):
            serbest = getattr(sayfa, "kaydirma_serbest", None)
            if serbest is not None and not serbest():
                return      # ayarların alt ekranında (yazarken) yatay kaydırma sayfa değiştirmez
            self.sayfa_degistir(+1 if dx < 0 else -1)  # sola kaydır → sonraki
            return
        dikey = getattr(sayfa, "dikey_kaydir", None)
        if dikey is not None and abs(dy) >= DIKEY_KAYDIRMA_PX and abs(dy) > 1.5 * abs(dx):
            if dikey(dy):
                self.acil = True
                return
        self.ekran_dokun(*ekran)

    def orta_basma_mi(self, g, m):
        """Yüz sayfasında, yerinden oynamadan ORTA_BASMA_SN..uzun_basma_sn basılı tutuldu mu (dinleme düğmesi yerine;
        kalibrasyon gerektirmez: 3 sn uzun basma kalibrasyon, kısa dokunuş sayfa çevirme olarak kalır)."""
        if self.kip != "normal" or self.yuz_no is None or self.no != self.yuz_no:
            return False
        if not ORTA_BASMA_SN <= g.sure < float(self.ayar.get("uzun_basma_sn", 3.0)):
            return False
        if m:
            (bx, by), (sx, sy) = donustur(m, g.bas), donustur(m, g.son)
            return abs(sx - bx) < KAYDIRMA_ESIGI_PX / 2 and abs(sy - by) < KAYDIRMA_ESIGI_PX / 2
        return abs(g.son[0] - g.bas[0]) < ORTA_BASMA_HAM and abs(g.son[1] - g.bas[1]) < ORTA_BASMA_HAM

    def sensei_konusuyor(self):
        """SENSEI konuşuyor mu (yüz "konuşuyor"; ses istemcisi son KONUSMA_TAZE_SN içinde yüzü güncelledi: istemci düşerse
        dokunuşlar kilitlenmez)."""
        return (self.kip == "normal" and self.yuz.durum == "konusuyor"
                and time.monotonic() - self.yuz.son_mesaj < KONUSMA_TAZE_SN)

    def sustur_dinle(self):
        """SENSEI konuşurken dokunuş: ses istemcisine "sustur_dinle" (keser ve dinler; ayrı iş parçacığında)."""
        def gonder():
            try:
                from .ses.komut import gonder as ses_gonder
                cevap = ses_gonder({"islem": "sustur_dinle", "neden": "dokunma"}, sure=2.0)
                log(f"dokunuş: {cevap.get('sonuc') or cevap.get('hata') or cevap}")
            except OSError as e:
                log(f"dokunuş iletilemedi: ses istemcisi çalışmıyor ({type(e).__name__})")
        threading.Thread(target=gonder, name="sustur-dinle", daemon=True).start()

    yanit_dokun = sustur_dinle           # Baglam.yanit_dokun (yüz sayfası) eski adı

    def ses_duzey(self):
        """Ayarlar → SES: ses istemcisinin canlı mikrofon düzeyi (önbellekli; ayrı iş parçacığı sorar, ana döngü beklemez)."""
        simdi = time.monotonic()
        self._duzey_istek = simdi
        if not self._duzey_is or not self._duzey_is.is_alive():
            def sor():
                from .ses.komut import gonder as ses_gonder
                while time.monotonic() - self._duzey_istek < 2.0:
                    try:
                        self._duzey = (ses_gonder({"islem": "duzey"}, sure=1.0), time.monotonic())
                    except OSError:
                        self._duzey = (None, time.monotonic())
                    time.sleep(0.2)
            self._duzey_is = threading.Thread(target=sor, name="ses-duzey", daemon=True)
            self._duzey_is.start()
        d, an = self._duzey
        return d if d and simdi - an < 2.0 else None

    def ses_pencere(self, sn):
        """Ayarlar → SES / sensei-ayar: dinleme penceresi değişti; ses istemcisi sonraki pencerelerde kullanır."""
        def gonder():
            try:
                from .ses.komut import gonder as ses_gonder
                cevap = ses_gonder({"islem": "pencere", "deger": int(sn)}, sure=3.0)
                log(f"dinleme penceresi: {sn} sn ({'tamam' if cevap.get('tamam') else cevap.get('hata')})")
            except OSError as e:
                log(f"dinleme penceresi iletilemedi: ses istemcisi çalışmıyor ({type(e).__name__})")
        threading.Thread(target=gonder, name="ses-pencere", daemon=True).start()

    def ayar_komutu(self, govde):
        """ayar <json> (sensei-ayar; Maestro'nun maestro-sensei-ayar köprüsü): {"islem": "durum" | "pencere" | "duyarlilik",
        "deger"}. Yalnız bu iki ayar; uygulamanın kendi yazma yolu (ayar_degistir) ve ses istemcisine bildirim."""
        from . import ayarlar as ay
        try:
            v = json.loads(govde or "{}")
            if not isinstance(v, dict):
                raise ValueError("JSON nesnesi bekleniyor")
            islem = v.get("islem")
            if islem == "pencere":
                n = v.get("deger")
                if not isinstance(n, int) or isinstance(n, bool) or n not in ay.PENCERE_SN:
                    raise ValueError("pencere " + "/".join(str(x) for x in ay.PENCERE_SN) + " sn olmalı")
                self.ayar_degistir({"dinleme_pencere_sn": n})
                self.ses_pencere(n)
            elif islem == "duyarlilik":
                d = v.get("deger")
                if d not in [a for a, _, _ in ay.MIK_DUYARLILIK]:
                    raise ValueError("duyarlılık dusuk, orta ya da yuksek olmalı")
                self.ayar_degistir({"mik_duyarlilik": d})
                self.ses_duyarlilik(d)
            elif islem != "durum":
                raise ValueError("işlem durum, pencere ya da duyarlilik olmalı")
        except ValueError as e:
            return json.dumps({"tamam": False, "kod": "dogrulama", "hata": str(e)}, ensure_ascii=False)
        a = self.ayar
        ad, _, kazanc = ay.MIK_DUYARLILIK[ay.mik_duyarlilik_no(a)]
        return json.dumps({"tamam": True, "pencere_sn": int(a.get("dinleme_pencere_sn", 40)), "duyarlilik": ad,
                           "kazanc": kazanc}, ensure_ascii=False)

    def ses_duyarlilik(self, ad):
        """Ayarlar → SES: duyarlılık değişti (ayar.json'u ayar_degistir yazdı); ses istemcisi açık mikrofona hemen uygular."""
        def gonder():
            try:
                from .ses.komut import gonder as ses_gonder
                cevap = ses_gonder({"islem": "duyarlilik", "deger": ad}, sure=3.0)
                log(f"mikrofon duyarlılığı: {ad} ({cevap.get('kazanc') or cevap.get('hata')})")
            except OSError as e:
                log(f"mikrofon duyarlılığı iletilemedi: ses istemcisi çalışmıyor ({type(e).__name__})")
        threading.Thread(target=gonder, name="ses-duyarlilik", daemon=True).start()

    def mik_dokun(self, neden="dokunma"):
        """Dinlemeyi al/bırak isteğini ses istemcisinin yerel soketine (sensei/ses/komut.py) ayrı iş parçacığında iletir;
        ana döngü beklemez. Ses istemcisi çalışmıyorsa yüzde kısa bir not ve günlük."""
        self.mik_istek["sayi"] += 1
        self.mik_istek["son"] = round(time.time(), 1)

        def gonder():
            try:
                from .ses.komut import gonder as ses_gonder
                cevap = ses_gonder({"islem": "dokun", "neden": neden}, sure=2.0)
                self.mik_istek["hata"] = None if cevap.get("tamam") else str(cevap.get("hata") or "?")[:80]
                log(f"dinleme isteği ({neden}): {cevap.get('sonuc') or cevap.get('hata') or cevap}")
            except OSError as e:
                self.mik_istek["hata"] = f"ses istemcisi yok ({type(e).__name__})"
                log(f"dinleme isteği ({neden}) iletilemedi: ses istemcisi çalışmıyor ({type(e).__name__})")
                self.olaylar.append({"zaman": time.time(), "tur": "hata",
                                     "metin": "Dinleme isteği iletilemedi: ses istemcisi çalışmıyor"})
        threading.Thread(target=gonder, name="mik-dokun", daemon=True).start()

    def ekran_dokun(self, x, y):
        self.son_etkinlik = time.monotonic()
        self.yon.etkinlik(self.son_etkinlik)
        if self.kip == "renk":
            self.kip = "normal"
            return
        if self.kip != "normal":
            return
        if self.uyari_dokun():
            return
        if not self.sayfalar[self.no].dokun(x, y, self.baglam()):
            self.sayfa_degistir(+1)

    def komut_isle(self, metin):
        parca = metin.split()
        if not parca:
            return json.dumps({"hata": "boş komut"})
        k, arg = parca[0].lower(), parca[1:]
        govde = metin.strip().split(None, 1)[1] if len(parca) > 1 else ""
        cevap = {"tamam": True}
        if k == "durum":
            return json.dumps(self.durum_ozeti(), ensure_ascii=False)
        elif k == "yuz":
            return self.yuz_komutu(govde)
        elif k == "olay":
            return self.olay_komutu(govde)
        elif k == "zaman":
            return self.zaman_komutu(govde)
        elif k == "duyuru":
            return self.duyuru_komutu(govde)
        elif k == "ses-durum":
            return self.ses_durum_komutu(govde)
        elif k == "dinleme":
            return self.dinleme_komutu(govde)
        elif k == "mik":            # sınama: yüzdeki mikrofon düğmesine dokunmuş gibi (ses istemcisine iletilir)
            self.mik_dokun("denetim")
            return json.dumps({"tamam": True, "iletildi": True}, ensure_ascii=False)
        elif k == "kip":
            return self.kip_komutu(govde)
        elif k == "ayar":           # 0.7.1: sensei-ayar (dinleme penceresi, mikrofon duyarlılığı)
            return self.ayar_komutu(govde)
        elif k == "dondur":     # bekçi sınaması (yalnız yerel soket): yanıt gider, sonra ana döngü N sn takılır
            try:
                n = float(arg[0]) if arg else 0.0
            except ValueError:
                n = 0.0
            if not 0 < n <= DONDUR_EN_COK_SN:
                return json.dumps({"hata": f"dondur 1..{DONDUR_EN_COK_SN} sn"}, ensure_ascii=False)
            self.dondur_sn = n
            return json.dumps({"tamam": True, "dondur_sn": n, "bekci": self.bekci.ozet()}, ensure_ascii=False)
        elif k == "sayfa" and arg:
            hedef = arg[0].lower()
            adlar = [s.ad for s in self.sayfalar]
            if hedef in ("sonraki", "ileri"):
                self.sayfa_degistir(+1)
            elif hedef in ("onceki", "önceki", "geri"):
                self.sayfa_degistir(-1)
            elif hedef in adlar:
                self.elle_sayfa(adlar.index(hedef))
            elif hedef.isdigit() and 1 <= int(hedef) <= len(adlar):
                self.elle_sayfa(int(hedef) - 1)
            else:
                return json.dumps({"hata": f"bilinmeyen sayfa: {hedef}", "sayfalar": adlar}, ensure_ascii=False)
            self.kip = "normal" if self.kip == "renk" else self.kip
            cevap["sayfa"] = self.sayfalar[self.no].ad
        elif k == "renk":
            self.renk_goster(int(arg[0]) if arg and arg[0].isdigit() else 10)
        elif k == "renk-sirasi" and arg and arg[0].upper() in ("RGB", "BGR"):
            self.ayar["renk_sirasi"] = arg[0].upper()
            ayar_modulu.kaydet({"renk_sirasi": self.ayar["renk_sirasi"]})
            self.cerceve.ayarla(self.ayar["renk_sirasi"], self.ayar["renk_ters"])
            cevap["renk_sirasi"] = self.ayar["renk_sirasi"]
        elif k == "renk-ters" and arg and arg[0] in ("0", "1"):
            self.ayar["renk_ters"] = arg[0] == "1"
            ayar_modulu.kaydet({"renk_ters": self.ayar["renk_ters"]})
            self.cerceve.ayarla(self.ayar["renk_sirasi"], self.ayar["renk_ters"])
            cevap["renk_ters"] = self.ayar["renk_ters"]
        elif k == "kalibre":
            self.uzun_yoksay = False
            self.kalibrasyonu_baslat()
        elif k == "kalibre-sil":
            self.ayar["dokunmatik"] = None
            ayar_modulu.kaydet({"dokunmatik": None})
        elif k == "ayar-yukle":   # ayar.json elle değiştirildiyse: yeniden başlatmadan oku ve uygula
            self.ayar = ayar_modulu.yukle()
            self.cerceve.ayarla(self.ayar["renk_sirasi"], self.ayar["renk_ters"])
            self.ayar_uygula()
            log("ayar.json yeniden okundu (denetim ayar-yukle)")
            cevap["kalibre"] = self.kalibre()
            cevap["dongu"] = self.yon.ozet(time.monotonic())
        elif k == "iptal":  # renk sınaması ya da kalibrasyon kipinden çık (kayıt değişmez)
            self.kip = "normal"
            self.kalibrasyon = None
        elif k == "dokun" and len(arg) == 2:
            self.ekran_dokun(float(arg[0]), float(arg[1]))
            cevap["sayfa"] = self.sayfalar[self.no].ad
        elif k == "kaydir" and arg and arg[0] in ("sol", "sag", "sağ"):
            self.sayfa_degistir(+1 if arg[0] == "sol" else -1)
            cevap["sayfa"] = self.sayfalar[self.no].ad
        elif k == "replik":   # yüz görünür ve boşta-uyanıkken bir replik (deneme; gece kuralı bu kez işlemez)
            sayfa = self.sayfalar[self.yuz_no] if self.yuz_no is not None else None
            iste = getattr(sayfa, "replik_iste", None)
            if not iste or not iste(time.monotonic()):
                return json.dumps({"hata": "yüz sayfası henüz çizilmedi"}, ensure_ascii=False)
            cevap["replik"] = "sırada: yüz görünür ve boşta-uyanıkken çıkar"
        elif k == "yokla":
            self.maestro.simdi.set()
        elif k == "yenile":
            self.cerceve.gecersiz()
        else:
            return json.dumps({"hata": f"bilinmeyen komut: {metin}"}, ensure_ascii=False)
        try:
            self.gonder()  # komutun etkisi hemen ekrana gelsin
        except OSError:
            self.acil = True    # çerçeve G/Ç hatası (gonder saydı): komut yapıldı, kareyi ana döngü yeniden dener
        return json.dumps(cevap, ensure_ascii=False)

    def yuz_komutu(self, govde):
        """yuz <json>: sesli asistan durumu (sözleşme: sensei/yuz.py). Kare döngüye bırakılır (acil)."""
        if self.yuz_no is None:
            return json.dumps({"hata": "yüz sayfası yok"}, ensure_ascii=False)
        try:
            alanlar = yuz_modulu.ayristir_yuz(govde)
        except ValueError as e:
            return json.dumps({"hata": str(e), "durumlar": list(yuz_modulu.DURUMLAR)}, ensure_ascii=False)
        onceki, onceki_no = self.yuz.durum, self.no
        if self.kip == "normal" and getattr(self.sayfalar[self.no], "yuzu_engelle", False):
            self.yuz.uygula(alanlar, time.monotonic())      # ayarlar açık: yüz uyansa da sayfa değişmez
        else:
            # otomatik kipte (döngü) o anki sayfa elle seçilmedi: uykudan sonra ona dönülmez
            self.no = self.yuz.komut(alanlar, self.no, self.yuz_no, time.monotonic(), hatirla=self.yon.elle)
        if self.yuz.durum != onceki:
            log(f"yüz: {onceki} → {self.yuz.durum}"
                + (" (yüz sayfasına geçildi)" if self.no != onceki_no else ""))
        if self.no != onceki_no or (self.no == self.yuz_no and self.yuz.durum != onceki):
            self.acil = True
        elif self.no == self.yuz_no:
            # yalnız metin/zarf güncellemesi: kare hızı istemcinin gönderim hızına bağlı olmasın,
            # güncelleme en geç YUZ_GUNCELLEME_SN içinde ekrana gelsin
            self.sonraki_kare = min(self.sonraki_kare, self.son_kare_t + YUZ_GUNCELLEME_SN)
        return json.dumps({"tamam": True, "durum": self.yuz.durum, "sayfa": self.sayfalar[self.no].ad,
                           "duygu": self.yuz.duygu}, ensure_ascii=False)

    def zaman_komutu(self, govde):
        """zaman <json>: sensei-zaman (sensei/zaman/__main__.py). islem: kur | alarm | liste | iptal | sustur."""
        def hata(metin, kod="dogrulama"):
            return json.dumps({"hata": metin, "kod": kod}, ensure_ascii=False)
        try:
            v = json.loads(govde)
        except ValueError:
            return hata("geçersiz JSON")
        if not isinstance(v, dict):
            return hata("JSON nesnesi bekleniyor")
        islem = v.get("islem")
        if islem == "sustur":
            biten = self.uyarilar.sustur()
            for u, neden in biten:
                self._uyari_bitti(u, neden)
            self._uyari_denetle()
            if not biten:
                return hata("çalan zil yok", "yok")
            return json.dumps({"tamam": True, "sustu": len(biten)}, ensure_ascii=False)
        if self.zaman is None:
            return hata(f"zaman deposu kullanılamıyor ({self.zaman_hata})", "depo")
        z = self.zaman
        try:
            if islem == "kur":
                sure = v.get("sure_sn")
                if isinstance(v.get("sure"), str):
                    sure = zaman_ay.sure_coz(v["sure"])
                k = z.kur_zamanlayici(sure, v.get("etiket") or "", v.get("olusturan") or "",
                                      v.get("kacirma"), v.get("tur") or "zamanlayici")
            elif islem == "alarm":
                sa, dk, gun = v.get("saat"), v.get("dakika", 0), v.get("gun", 0)
                if isinstance(sa, str):
                    sa, dk, gun = zaman_ay.saat_coz(sa)
                if not all(isinstance(x, int) and not isinstance(x, bool) for x in (sa, dk, gun)) or gun not in (0, 1):
                    return hata("saat/dakika/gün tam sayı olmalı")
                k = z.kur_alarm(sa, dk, v.get("tekrar") or "yok", v.get("etiket") or "", v.get("olusturan") or "",
                                v.get("kacirma"), v.get("tur") or "alarm", gun)
            elif islem == "liste":
                return json.dumps({"tamam": True, "liste": z.liste(), "calan": self.uyarilar.caliyor(),
                                   "zaman": z.ozet()}, ensure_ascii=False)
            elif islem == "iptal":
                kimlik = None if v.get("hepsi") else v.get("kimlik")
                if kimlik is not None and (isinstance(kimlik, bool) or not isinstance(kimlik, int)):
                    return hata("kimlik tam sayı olmalı")
                if kimlik is None and not v.get("hepsi"):
                    return hata("kimlik ya da hepsi gerekli")
                ids = self.zaman_iptal(kimlik)
                if not ids and kimlik is not None:
                    return hata(f"#{kimlik} diye bekleyen ya da çalan kayıt yok", "yok")
                self.acil = True
                return json.dumps({"tamam": True, "iptal": ids}, ensure_ascii=False)
            else:
                return hata(f"bilinmeyen işlem: {islem!r}")
        except ValueError as e:
            return hata(str(e))
        self.acil = True
        return json.dumps({"tamam": True, "kayit": z.sozluk(k)}, ensure_ascii=False)

    def duyuru_komutu(self, govde):
        """duyuru <json>: sensei-duyur. Girdi ekranda da katı doğrulanır."""
        try:
            v = json.loads(govde)
            if not isinstance(v, dict):
                raise ValueError("JSON nesnesi bekleniyor")
            d = duyuru_modulu.dogrula(v.get("metin"), v.get("siddet", "bilgi"), v.get("sure"), v.get("kaynak") or "",
                                      v.get("anahtar") or "", v.get("cozuldu", False))
        except ValueError as e:
            return json.dumps({"hata": str(e) if str(e) else "geçersiz JSON", "kod": "dogrulama"}, ensure_ascii=False)
        durum, kimlik = self.duyuru_ekle(d)
        if self.sayfalar[self.no].ad == "maestro":
            self.acil = True
        cevap = {"tamam": True, "durum": durum, "kimlik": kimlik}
        if durum == "cozuldu":                  # _cozulme kaydı listeye son eklenen
            cevap["kapatilan"] = self.duyurular[-1].get("kapatilan", [])
        return json.dumps(cevap, ensure_ascii=False)

    def ses_durum_komutu(self, govde):
        """ses-durum <json>: ses istemcisinin kısa durumu (uyandırma sayaçları, doğrulayıcı); `durum`da görünür."""
        if len(govde.encode("utf-8")) > SES_DURUMU_EN_COK:
            return json.dumps({"hata": "çok uzun"}, ensure_ascii=False)
        try:
            v = json.loads(govde)
        except ValueError:
            return json.dumps({"hata": "geçersiz JSON"}, ensure_ascii=False)
        if not isinstance(v, dict):
            return json.dumps({"hata": "JSON nesnesi bekleniyor"}, ensure_ascii=False)
        self.ses_durumu = dict(v, alindi=round(time.time(), 1))
        return json.dumps({"tamam": True}, ensure_ascii=False)

    def dinleme_komutu(self, govde):
        """dinleme <json>: ses istemcisinin dinleme durumu (0.6.0; yuz.ayristir_dinleme). Mikrofon göstergesi her sayfada,
        pasif satır ve düğme yüz sayfasında. Değişince kare hemen çizilir."""
        if len(govde.encode("utf-8")) > SES_DURUMU_EN_COK:
            return json.dumps({"hata": "çok uzun"}, ensure_ascii=False)
        try:
            a = yuz_modulu.ayristir_dinleme(govde)
        except ValueError as e:
            return json.dumps({"hata": str(e)}, ensure_ascii=False)
        simdi = time.monotonic()
        onceki = self.dinleme.gecerli(simdi)
        self.dinleme.uygula(a, simdi)
        if a.get("pencere"):
            self.acil = True                        # 0.7.1: pencerenin kalan süresi (halka) hemen çizilsin
        if {k: v for k, v in a.items() if not k.startswith("pencere")} != \
                {k: v for k, v in onceki.items() if not k.startswith("pencere")}:
            log(f"dinleme: mik={a['mik']} uç={a['uc']}" + (f" ({a['yer']})" if a["yer"] else "")
                + (f" ses={a['ses']}" if a["ses"] else ""))
            self.acil = True
        return json.dumps({"tamam": True}, ensure_ascii=False)

    def olay_komutu(self, govde):
        """olay <json>: Maestro sayfasındaki son olaylara ekler (son 20, yalnız bellekte)."""
        try:
            o = yuz_modulu.ayristir_olay(govde)
        except ValueError as e:
            return json.dumps({"hata": str(e), "turler": list(yuz_modulu.OLAY_TURLERI)}, ensure_ascii=False)
        self.olaylar.append(o)
        if self.sayfalar[self.no].ad == "maestro":
            self.acil = True
        return json.dumps({"tamam": True, "olay_sayisi": len(self.olaylar)}, ensure_ascii=False)

    def durum_ozeti(self):
        cpu_sn, yas, rss = self.sistem.surec_toplam()
        dm = self.ayar.get("dokunmatik") or {}
        return {
            "surum": SURUM,
            "kip": self.kip,
            "sayfa": self.sayfalar[self.no].ad,
            "sayfalar": [p.ad for p in self.sayfalar],
            "kare": self.kare,
            "kare_araligi": self.kare_araligi(),
            "son_ciz_ms": round(self.ciz_ms, 2),
            "ciz_ms_toplam": round(self.ciz_ms_toplam, 1),
            "son_yazilan": self.son_yazilan,
            "surec_cpu_sn": cpu_sn,
            "surec_yas_sn": None if yas is None else round(yas, 1),
            "surec_ort_cpu_yuzde": round(100 * cpu_sn / yas, 2) if cpu_sn is not None and yas else None,
            "surec_rss_mb": None if rss is None else round(rss, 1),
            "cerceve": self.cerceve.bilgi(),
            "cerceve_istatistik": self.cerceve.istatistik,
            "dokunmatik": self.dokunmatik.bilgi if self.dokunmatik else None,
            "dokunmatik_kalibre": self.kalibre(),
            "dokunmatik_hata_px": dm.get("hata_px"),
            "kalibrasyon": self.kalibrasyon.ozet() if self.kalibrasyon else None,
            "yuz": self.yuz.ozet(),
            "goz": self._goz_ozeti(),
            "dongu": self.yon.ozet(time.monotonic()),
            "ayar": self._ayar_ozeti(),
            "olaylar": list(self.olaylar),
            "zaman": dict(self.zaman.ozet(), liste=self.zaman.liste()) if self.zaman is not None
            else {"hata": self.zaman_hata},
            "uyari": self.uyarilar.ozet(),
            "zil": None if self.zil is None else {"caliyor": self.zil.caliyor, "not": self.zil.son_not},
            "duyurular": list(self.duyurular),
            "ses": self.ses_durumu,
            "dinleme": dict(self.dinleme.ozet(time.monotonic()), istek=dict(self.mik_istek)),
            "nobet": self.nobet.ozet(),
            "sessiz": self.sessiz_durum(),
            "bekci": self.bekci.ozet(),
            "hata": {"dongu_ardisik": self.dongu_hata_ardisik, "dongu_toplam": self.dongu_hata_toplam,
                     "dongu_son": self.dongu_son_hata, "cerceve_ardisik": self.fb_hata_ardisik,
                     "cerceve_toplam": self.fb_hata_toplam, "sayfa": dict(self.sayfa_hatalari)},
            "denetim": self.denetim.ozet() if self.denetim is not None else None,
            "veri": self.durum.sozluk(),
        }

    def _ayar_ozeti(self):
        for s in self.sayfalar:
            if s.ad == "ayar" and hasattr(s, "ozet"):
                return s.ozet()
        return None

    def _goz_ozeti(self):
        if self.yuz_no is None:
            return None
        ozet = getattr(self.sayfalar[self.yuz_no], "ozet", None)
        return ozet(time.monotonic()) if ozet else None

    # ------------------------------------------------------------ çizim
    def _sayfa_hatasi(self, sayfa, e, dus=True):
        """Bir sayfanın kodu (çizim ya da kanca) hata verdi: sayılır, sayfa başına en çok HATA_KAYIT_SN'de bir yığınıyla
        günlüğe yazılır. dus: o sayfa ekrandaysa ve yüz değilse ana sayfaya (yüz) dönülür. Döner: dönüldüyse True."""
        ad = getattr(sayfa, "ad", "?")
        self.sayfa_hatalari[ad] = self.sayfa_hatalari.get(ad, 0) + 1
        simdi = time.monotonic()
        yaz = simdi - self._sayfa_hata_kaydi.get(ad, -math.inf) >= HATA_KAYIT_SN
        if yaz:
            self._sayfa_hata_kaydi[ad] = simdi
            log(f"sayfa '{ad}' hata verdi ({self.sayfa_hatalari[ad]}. kez):\n"
                + "".join(traceback.format_exception(type(e), e, e.__traceback__)).rstrip())
        if (not dus or self.kip != "normal" or self.yuz_no is None or self.no == self.yuz_no
                or self.sayfalar[self.no] is not sayfa):
            return False
        if yaz:
            log(f"sayfa '{ad}' bozuk: ana sayfaya (yüz) dönüldü")
        self.ana_sayfaya_don()
        return True

    def _kanca(self, sayfa, ad):
        """Sayfanın isteğe bağlı kancası (acildi, ayrildi): hatası yalnız günlüğe gider."""
        f = getattr(sayfa, ad, None)
        if f is None:
            return
        try:
            f()
        except Exception as e:                  # noqa: BLE001
            self._sayfa_hatasi(sayfa, e, dus=False)

    def ciz(self, _ikinci=False):
        b = self.baglam()
        img = self.zemin.copy()
        d = tema.Cizici(img)
        if self.kip in ("renk", "kalibrasyon"):
            try:
                self._son_cizilen = None
                if self.kip == "renk":
                    ust_serit(d, self.gen, self.renk.baslik, time.strftime("%H:%M:%S", b.lt))
                    kalan = max(0, int(round(self.renk_bitis - time.monotonic())))
                    self.renk.ciz(img, d, b, kalan, self.cerceve.renk_sirasi)
                else:
                    ust_serit(d, self.gen, self.kalibrasyon.baslik, time.strftime("%H:%M:%S", b.lt))
                    ekran_koseleri(d, self.gen, self.yuk)
                    self.kalibrasyon.ciz(img, d, b)
                return img
            except Exception as e:              # noqa: BLE001 — kip ekranı bozuksa olağan kipe dön
                log(f"'{self.kip}' kipi çizilemedi, olağan kipe dönülüyor:\n"
                    + "".join(traceback.format_exception(type(e), e, e.__traceback__)).rstrip())
                self.kip = "normal"
                self.kalibrasyon = None
                img = self.zemin.copy()
                d = tema.Cizici(img)
        sayfa = self.sayfalar[self.no]
        if self._onceki_no is not None and self._onceki_no != self.no:
            self._kanca(self.sayfalar[self._onceki_no], "ayrildi")     # ör. ayarlar: başka sayfaya geçince kilitlenir
        self._onceki_no = self.no
        if sayfa is not self._son_cizilen:
            self._kanca(sayfa, "acildi")
            self._son_cizilen = sayfa
        try:
            hazirla = getattr(sayfa, "hazirla", None)
            if hazirla:
                hazirla(b)
            mik = sayfa.mik_renk if hasattr(sayfa, "mik_renk") else yuz_modulu.mik_renk_adi(b.dinleme or {})
            ust_serit(d, self.gen, sayfa.baslik, sayfa.sag_baslik(b), getattr(sayfa, "sag_renk", None), mik)
            sayfa.ciz(img, d, b)
            nobet_ibaresi(d, self.gen, self.yuk, b.nobet, len(self.sayfalar))     # 0.6.1: her sayfada
        except Exception as e:                  # noqa: BLE001 — bozuk sayfa uygulamayı düşürmez
            if self._sayfa_hatasi(sayfa, e) and not _ikinci:
                return self.ciz(_ikinci=True)   # ana sayfaya (yüz) dönüldü: o çizilir
            d.rectangle((40, 120, self.gen - 40, 190), fill=tema.CAM, outline=tema.KOTU)
            d.text((self.gen / 2, 150), "SAYFA HATASI", font=tema.font(16, "Bold"), fill=tema.KOTU, anchor="ms")
            d.text((self.gen / 2, 172), type(e).__name__, font=tema.font(11), fill=tema.SOLUK, anchor="ms")
        if not getattr(sayfa, "tam_ekran", False):      # ayarların klavye ekranı alanın tamamını kullanır
            ekran_koseleri(d, self.gen, self.yuk)
            sayfa_noktalari(d, self.gen, self.yuk, self.no, len(self.sayfalar))
        return img

    def _cerceve_hatasi(self, e):
        """Çerçeve yazımı G/Ç hatası: panelde ne olduğu artık bilinmez (sonraki kare tam gider); art arda
        FB_YENIDEN_AC_HATA hatada aygıt kapatılıp yeniden açılır. Hatanın kendisini döngü sayar ve günlüğe yazar."""
        self.fb_hata_ardisik += 1
        self.fb_hata_toplam += 1
        self.cerceve.gecersiz()
        if self.fb_hata_ardisik % FB_YENIDEN_AC_HATA == 0:
            try:
                self.cerceve.yeniden_ac()
                log(f"çerçeve aygıtı yeniden açıldı ({self.cerceve.aygit}; {self.fb_hata_ardisik} art arda G/Ç "
                    f"hatasından sonra, son: {e})")
            except Exception as e2:             # noqa: BLE001 — sonraki hatada yine denenir
                log(f"çerçeve aygıtı yeniden açılamadı ({self.cerceve.aygit}): {type(e2).__name__}: {e2}")

    def gonder(self):
        bas = time.monotonic()
        t0 = time.perf_counter()
        img = self.ciz()
        try:
            yazilan = self.cerceve.gonder(np.asarray(img))
        except OSError as e:
            self._cerceve_hatasi(e)
            raise
        if self.fb_hata_ardisik:
            log(f"çerçeve yazımı düzeldi ({self.fb_hata_ardisik} art arda G/Ç hatasından sonra)")
            self.fb_hata_ardisik = 0
        self.ciz_ms = (time.perf_counter() - t0) * 1000
        self.ciz_ms_toplam += self.ciz_ms
        self.kare += 1
        if yazilan:
            self.son_yazilan = yazilan
        simdi = time.monotonic()
        self.son_kare_t = simdi
        self.acil = False
        aralik = self.kare_araligi()
        if aralik:
            # kare başlangıcından say (çizim süresi aralığı uzatmasın)
            self.sonraki_kare = max(bas + aralik, simdi + 0.005)
        else:
            self.sonraki_kare = simdi + (1.0 - time.time() % 1.0) + 0.003
