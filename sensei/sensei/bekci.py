"""systemd bekçisi: sd_notify (READY=1, WATCHDOG=1, STATUS=…) bağımlılıksız.

Birim `Type=notify` + `WatchdogSec=N` ise systemd ortamda NOTIFY_SOCKET ve WATCHDOG_USEC verir. Ana döngü her turda
nabiz() çağırır; nabız en çok WatchdogSec/3'te bir gider. Döngü takılırsa (nabız N sn gelmezse) systemd süreci
öldürür (SIGABRT: faulthandler bütün iş parçacıklarının yığınını günlüğe yazar) ve Restart=on-failure ile yeniden
başlatır. NOTIFY_SOCKET yoksa (elle çalıştırma, sınama) hiçbir şey yapmaz.
"""

import math
import os
import socket
import time


class Bekci:
    def __init__(self, ortam=None, saat=time.monotonic):
        ortam = os.environ if ortam is None else ortam
        self.saat = saat
        self.yol = ortam.get("NOTIFY_SOCKET") or None
        self.aralik = None
        usec, pid = ortam.get("WATCHDOG_USEC"), ortam.get("WATCHDOG_PID")
        try:
            if usec and (not pid or int(pid) == os.getpid()):
                self.aralik = max(0.5, int(usec) / 1e6 / 3)
        except ValueError:
            self.aralik = None
        self.son_nabiz = -math.inf
        self.nabiz_sayisi = 0
        self.hatalar = 0

    @property
    def etkin(self):
        return self.yol is not None

    def bildir(self, *satirlar):
        if not self.yol:
            return False
        yol = self.yol
        if yol.startswith("@"):
            yol = "\0" + yol[1:]
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
                s.connect(yol)
                s.sendall("\n".join(satirlar).encode("utf-8"))
            return True
        except OSError:
            self.hatalar += 1
            return False

    def hazir(self, durum=None):
        return self.bildir("READY=1", *([f"STATUS={durum}"] if durum else []))

    def durum(self, metin):
        return self.bildir(f"STATUS={metin}")

    def nabiz(self):
        """WATCHDOG=1 (aralık dolduysa). Gönderildiyse True."""
        if self.aralik is None:
            return False
        simdi = self.saat()
        if simdi - self.son_nabiz < self.aralik:
            return False
        self.son_nabiz = simdi
        self.nabiz_sayisi += 1
        return self.bildir("WATCHDOG=1")

    def ozet(self):
        return {"etkin": self.etkin, "aralik_sn": None if self.aralik is None else round(self.aralik, 2),
                "nabiz": self.nabiz_sayisi, "hata": self.hatalar}
