"""python3 -m sensei  → ekran arayüzünü başlatır (systemd: sensei-ekran.service, Type=notify + WatchdogSec)."""

import argparse
import faulthandler

from .uygulama import Uygulama


def main():
    # bekçi süreci öldürürse (SIGABRT) bütün iş parçacıklarının yığını günlüğe düşsün (nerede takıldı?)
    faulthandler.enable()
    p = argparse.ArgumentParser(prog="sensei", description="SENSEI 3,5\" ekran arayüzü")
    p.add_argument("--aygit", default="/dev/fb0", help="çerçeve arabelleği (varsayılan /dev/fb0)")
    p.add_argument("--kalibre", action="store_true", help="dokunmatik kalibrasyon kipiyle başla")
    p.add_argument("--renk-yok", action="store_true", help="açılış renk sınamasını atla")
    Uygulama(p.parse_args()).calistir()


if __name__ == "__main__":
    main()
