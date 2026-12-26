"""Yerel denetim soketi (/run/sensei/denetim.sock) ve komut satırı istemcisi.

Kullanım (cihazda, servis kullanıcısıyla):
  python3 -m sensei.denetim durum
  python3 -m sensei.denetim sayfa sistem        # bekleme | sistem | maestro | yuz | sonraki | onceki | 1..N
  python3 -m sensei.denetim renk [sn]           # renk sınamasını göster
  python3 -m sensei.denetim renk-sirasi BGR     # panel kırmızı/mavi ters gösteriyorsa (kalıcı)
  python3 -m sensei.denetim kalibre             # dokunmatik kalibrasyonu başlat
  python3 -m sensei.denetim kalibre-sil         # kalibrasyonu sil (dokun = sonraki sayfa)
  python3 -m sensei.denetim ayar-yukle          # ayar.json elle değiştiyse yeniden başlatmadan uygula
  python3 -m sensei.denetim sayfa ayar          # ayarlar sayfası (PIN'li; durum → "ayar")
  python3 -m sensei.denetim iptal               # renk sınaması / kalibrasyon kipinden çık
  python3 -m sensei.denetim dokun 400 160       # ekran koordinatında dokunuş taklidi
  python3 -m sensei.denetim kaydir sol|sag
  python3 -m sensei.denetim yokla               # Maestro'yu hemen yokla
  python3 -m sensei.denetim yenile              # tüm ekranı yeniden yaz
  python3 -m sensei.denetim yuz '{"durum": "duyuyor", "metin": "..."}'   # yüz durumu (sensei/yuz.py)
  python3 -m sensei.denetim olay '{"tur": "bilgi", "metin": "..."}'      # Maestro sayfasına olay
  python3 -m sensei.denetim zaman '{"islem": "liste"}'                   # sensei-zaman'ın kullandığı komut
  python3 -m sensei.denetim duyuru '{"metin": "...", "siddet": "uyari"}' # sensei-duyur'un kullandığı komut
  python3 -m sensei.denetim kip '{"islem": "durum"}'                     # sensei-kip'in kullandığı komut
  python3 -m sensei.denetim dondur 40           # bekçi sınaması: ana döngü 40 sn takılır (systemd 30 sn'de öldürür)

Satır başına tek komut, en çok 4096 bayt (yuz/olay gövdesi JSON).

Sinyal ile: kill -USR1 <pid>  → sonraki sayfa.

Sunucunun dayanıklılığı (0.5.1): soket açılamazsa (bind) iş parçacığı çıkmaz; günlüğe yazar, systemd durum satırına
bildirir ve BAGLAN_YENIDEN_SN'de bir yeniden dener. Önceki süreçten kalan (bayat) soket dosyası her denemede silinir.
accept hatasında kısa beklenir (kalıcı hatada işlemci dönmez); art arda çok hatada soket yeniden açılır. Soket dosyası
silinir ya da başkası yerine konursa (DENETIM_ARALIK_SN'de bir bakılır) yeniden bağlanılır. İstemci satırını
ISTEMCI_SN içinde bitirmezse bağlantı kapanır (yavaş istemci diğerlerini tutamaz). Günlük aynı türden hatayı en çok
KAYIT_ARALIK_SN'de bir yazar. Durum: `durum` → "denetim".
"""

import math
import os
import queue
import socket
import sys
import threading
import time

SOKET = os.environ.get("SENSEI_SOKET", "/run/sensei/denetim.sock")
SATIR_SINIRI = 4096  # bayt, satır sonu dahil
COK_UZUN = '{"hata": "satır çok uzun (en çok 4096 bayt)"}'
BAGLAN_YENIDEN_SN = 5.0     # soket açılamazsa bu aralıkla yeniden denenir
KABUL_HATA_BEKLE_SN = 0.2   # accept hatasından sonra
KABUL_HATA_SINIRI = 50      # art arda bu kadar accept hatasında soket kapatılıp yeniden açılır
DENETIM_ARALIK_SN = 30.0    # soket dosyası hâlâ bizim mi (silindiyse ya da değiştiyse yeniden bağlanılır)
ISTEMCI_SN = 5.0            # istemcinin komut satırını göndermesi için toplam süre
CEVAP_SN = 5.0              # arayüzün (ana döngü) yanıtı için
KAYIT_ARALIK_SN = 60.0      # aynı türden hata günlüğe en çok bu aralıkla


def _bosalt(baglanti, en_cok=1 << 20):
    """Okunmamış girdiyi tüket: okunmamış veriyle kapatılan soket karşıya RST gönderir, yanıt kaybolur."""
    toplam = 0
    try:
        baglanti.settimeout(1)
        while toplam < en_cok:
            parca = baglanti.recv(65536)
            if not parca:
                break
            toplam += len(parca)
    except OSError:
        pass


class DenetimSunucusu(threading.Thread):
    """Denetim soketini dinler; her satırı ana döngüye ("komut", metin, yanıt kuyruğu) olarak iletir.
    kayit: günlük işlevi; durum_bildir(metin | None): soket açılamadı / düzeldi (systemd STATUS= için)."""

    def __init__(self, kuyruk, yol=SOKET, kayit=None, durum_bildir=None, yeniden_sn=BAGLAN_YENIDEN_SN,
                 aralik_sn=DENETIM_ARALIK_SN, istemci_sn=ISTEMCI_SN, cevap_sn=CEVAP_SN):
        super().__init__(daemon=True, name="denetim")
        self.kuyruk = kuyruk
        self.yol = yol
        self.kayit = kayit or (lambda m: print(m, flush=True))
        self.durum_bildir = durum_bildir or (lambda metin: None)
        self.yeniden_sn, self.aralik_sn = yeniden_sn, aralik_sn
        self.istemci_sn, self.cevap_sn = istemci_sn, cevap_sn
        self.durum = "başlatılıyor"
        self.sayac = {"istemci": 0, "baglanma_hatasi": 0, "kabul_hatasi": 0, "istemci_hatasi": 0,
                      "yeniden_baglanma": 0}
        self._dur = threading.Event()
        self._kimlik = None              # bağlanılan soket dosyasının (st_dev, st_ino)
        self._son_kayit = {}             # tür → (son yazım, o zamandan beri yazılmayan sayısı)

    def dur(self):
        """Sınamalar için: iş parçacığı en geç aralik_sn içinde biter."""
        self._dur.set()

    def ozet(self):
        return dict(self.sayac, durum=self.durum)

    def _kaydet(self, tur, metin):
        simdi = time.monotonic()
        son, bastirilan = self._son_kayit.get(tur, (-math.inf, 0))
        if simdi - son >= KAYIT_ARALIK_SN:
            self.kayit(metin + (f" (son {KAYIT_ARALIK_SN:.0f} sn'de {bastirilan} benzeri daha)" if bastirilan else ""))
            self._son_kayit[tur] = (simdi, 0)
        else:
            self._son_kayit[tur] = (son, bastirilan + 1)

    def run(self):
        while not self._dur.is_set():
            s = self._baglan()
            if s is None:
                return
            try:
                self._dinle(s)
            except Exception as e:      # noqa: BLE001 — iş parçacığı ölmesin: soket yeniden açılır
                self._kaydet("dongu", f"denetim soketi döngüsü hata verdi, yeniden açılıyor: {type(e).__name__}: {e}")
                self._dur.wait(1.0)
            finally:
                s.close()

    def _bayat_sil(self):
        """Önceki süreçten kalan soket dosyası bind'i engeller (EADDRINUSE): silinir."""
        try:
            os.unlink(self.yol)
        except FileNotFoundError:
            pass
        except OSError as e:
            self._kaydet("sil", f"denetim soketi silinemedi ({self.yol}): {e}")

    def _baglan(self):
        """Soketi açar; olmazsa günlüğe yazıp yeniden_sn'de bir yeniden dener. Döner: dinleyen soket ya da None (dur)."""
        deneme = 0
        while not self._dur.is_set():
            deneme += 1
            self._bayat_sil()
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.bind(self.yol)
                os.chmod(self.yol, 0o660)
                s.listen(8)
                st = os.stat(self.yol)
                self._kimlik = (st.st_dev, st.st_ino)
            except OSError as e:
                s.close()
                self.sayac["baglanma_hatasi"] += 1
                self.durum = f"açılamadı: {e}"[:120]
                self._kaydet("baglan", f"denetim soketi açılamadı ({self.yol}): {e}; "
                                       f"{self.yeniden_sn:.0f} sn'de bir yeniden denenecek")
                if deneme == 1:
                    self.durum_bildir("denetim soketi açılamadı, yeniden deneniyor")
                self._dur.wait(self.yeniden_sn)
                continue
            if deneme > 1:
                self.kayit(f"denetim soketi açıldı ({self.yol}, {deneme}. denemede)")
                self.durum_bildir(None)
            self.durum = "dinleniyor"
            return s
        return None

    def _yerinde(self):
        """Dinlediğimiz soket dosyası hâlâ yerinde mi (silinmedi, başkası konmadı)."""
        try:
            st = os.stat(self.yol)
        except OSError:
            return False
        return (st.st_dev, st.st_ino) == self._kimlik

    def _dinle(self, s):
        """Bağlantıları kabul eder. Soket dosyası kaybolursa ya da art arda çok accept hatası olursa döner (yeniden
        açılır)."""
        s.settimeout(self.aralik_sn)
        ardisik = 0
        while not self._dur.is_set():
            try:
                baglanti, _ = s.accept()
            except socket.timeout:
                if not self._yerinde():
                    self.sayac["yeniden_baglanma"] += 1
                    self.durum = "soket dosyası kayboldu, yeniden açılıyor"
                    self._kaydet("kayip", f"denetim soketi dosyası kayboldu ya da değişti ({self.yol}): yeniden açılıyor")
                    return
                continue
            except OSError as e:
                ardisik += 1
                self.sayac["kabul_hatasi"] += 1
                self._kaydet("kabul", f"denetim soketi accept hatası: {e}")
                if ardisik >= KABUL_HATA_SINIRI:
                    self.sayac["yeniden_baglanma"] += 1
                    self._kaydet("kabul_sinir", f"denetim soketi art arda {ardisik} bağlantı kabul edemedi: yeniden açılıyor")
                    return
                self._dur.wait(KABUL_HATA_BEKLE_SN)
                continue
            ardisik = 0
            self.sayac["istemci"] += 1
            try:
                self._istemci(baglanti)
            except Exception as e:      # noqa: BLE001 — bir istemcinin sorunu sunucuyu durdurmaz
                self.sayac["istemci_hatasi"] += 1
                self._kaydet("istemci", f"denetim istemcisi işlenemedi: {type(e).__name__}: {e}")
            finally:
                baglanti.close()

    def _istemci(self, baglanti):
        """Tek satır okur (en geç istemci_sn içinde), ana döngüye iletir, yanıtı yazar."""
        son = time.monotonic() + self.istemci_sn
        veri = b""
        while not veri.endswith(b"\n") and len(veri) < SATIR_SINIRI:
            kalan = son - time.monotonic()
            if kalan <= 0:
                raise TimeoutError(f"istemci komut satırını {self.istemci_sn:.0f} sn içinde bitirmedi")
            baglanti.settimeout(kalan)
            parca = baglanti.recv(1024)
            if not parca:
                break
            veri += parca
        baglanti.settimeout(self.istemci_sn)
        if len(veri.split(b"\n", 1)[0]) >= SATIR_SINIRI:
            baglanti.sendall((COK_UZUN + "\n").encode("utf-8"))
            baglanti.shutdown(socket.SHUT_WR)
            _bosalt(baglanti)
            return
        cevap_kuyrugu = queue.Queue(1)
        self.kuyruk.put(("komut", veri.decode("utf-8", "replace").strip(), cevap_kuyrugu))
        try:
            cevap = cevap_kuyrugu.get(timeout=self.cevap_sn)
        except queue.Empty:
            cevap = '{"hata": "arayüz yanıt vermedi"}'
        baglanti.sendall((cevap + "\n").encode("utf-8"))


def gonder(komut, yol=SOKET, zaman_asimi=8):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(zaman_asimi)
    try:
        s.connect(yol)
        s.sendall((komut.strip() + "\n").encode("utf-8"))
        veri = b""
        while True:
            parca = s.recv(65536)
            if not parca:
                break
            veri += parca
        return veri.decode("utf-8", "replace").strip()
    finally:
        s.close()


def main():
    if sys.argv[1:2] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return
    komut = " ".join(sys.argv[1:]) or "durum"
    try:
        print(gonder(komut))
    except (FileNotFoundError, ConnectionRefusedError):
        print(f"SENSEI ekran servisi çalışmıyor ({SOKET} yok). Başlat: sudo systemctl start sensei-ekran",
              file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
