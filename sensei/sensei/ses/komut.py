"""Ses istemcisinin yerel denetim soketi (/run/sensei/ses.sock) ve komut satırı (0.3.0).

Ekran (sensei/uygulama.py mik_dokun) yüzdeki mikrofon düğmesine dokunulunca ya da yüz 1-2,5 sn basılı tutulunca buraya
yazar; elle ve sınamalarda da kullanılır. Bağlantı başına tek satır JSON istek, tek satır JSON yanıt (en çok 4096 bayt).
Soket 0600, yalnız servisin kullanıcısı.

  python3 -m sensei.ses.komut durum            # etkin uç, mikrofon, tanıma, sayaçlar (söz metni yok)
  python3 -m sensei.ses.komut dokun            # ekrandaki düğme gibi: etkin değilse dinlemeyi al, etkinse bırak
  python3 -m sensei.ses.komut al | birak       # açıkça al / bırak
  python3 -m sensei.ses.komut stt-dene [--sure 2]
        # SINAMA: konuşma algılanmış gibi BİR KEZ tanıma bağlantısı açar (belirteç panelden; yalnız etkin uçken), mikrofonun
        # gerçek sesini en çok 3 sn yollar, kesinleştirir, kapatır; belirteç alındı mı, bağlantı açıldı mı, kaç bayt gitti,
        # hangi olaylar geldi. Tanınan söz panele GİTMEZ (yalnız uzunluğu yazılır). Gereksiz harcama yapmayın: bir kez.
  python3 -m sensei.ses.komut sozcuk-dene [--sure 1.6] [--goster]
        # 0.7.0 SINAMA: mikrofonun gerçek sesini --sure sn alıp yerel whisper işçisine sorar (buluta ve panele hiçbir şey
        # gitmez): döküm süresi, gidiş-dönüş, hitap eşleşti mi ("Sensei" deyip deneyin). Döküm metni yalnız --goster ile
        # bu yanıtta görünür (günlüğe yazılmaz).
  python3 -m sensei.ses.komut ses-dene --dosya parca.mp3 [--metin "…"]
        # 0.7.0 SINAMA: yerel mp3 parçası panelden gelmiş gibi çalma yoluna (çıkış aygıtı yoksa sessiz atlanır; yüz ve
        # altyazı sesin süresince akar). Panele masa_tts gider.
  python3 -m sensei.ses.komut soz-dene --metin "Sensei, …"
        # 0.7.0 SINAMA: yazılı söz mikrofondan gelmiş gibi GERÇEK tur olur (yalnız SENSEI etkin uçken; Maestro yanıtlar,
        # TTS harcar). Bir kez.
İstek: {"islem": "dokun"|"al"|"birak"|"durum"|"stt_dene"|"sozcuk_dene"|"ses_dene"|"soz_dene", "neden"?, "sure"?,
"goster"?, "dosya"?, "metin"?}.
Yanıt: {"tamam": bool, ...}.
"""

import argparse
import asyncio
import json
import os
import socket
import sys

SOKET = os.environ.get("SENSEI_SES_SOKET", "/run/sensei/ses.sock")
SATIR_EN_COK = 4096
ISLEMLER = ("dokun", "al", "birak", "durum", "stt_dene", "ileri", "yanit_dene", "sustur_dinle", "duzey", "duyarlilik", "pencere", "sozcuk_dene", "ses_dene", "soz_dene")


def gonder(istek, yol=SOKET, sure=5.0):
    """İstek gönderir, yanıtı (sözlük) döndürür. Soket yoksa ya da yanıt gelmezse OSError."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(sure)
    try:
        s.connect(yol)
        s.sendall((json.dumps(istek, ensure_ascii=False) + "\n").encode("utf-8"))
        veri = b""
        while not veri.endswith(b"\n") and len(veri) < 65536:
            p = s.recv(4096)
            if not p:
                break
            veri += p
    finally:
        s.close()
    try:
        c = json.loads(veri.decode("utf-8") or "{}")
    except ValueError:
        raise OSError("bozuk yanıt") from None
    return c if isinstance(c, dict) else {"tamam": False, "hata": "bozuk yanıt"}


async def sunucu_ac(isleyici, yol=SOKET, kayit=print):
    """asyncio Unix soket sunucusu. isleyici(istek: dict) → yanıt sözlüğü (eşzamansız). Döner: sunucu."""
    try:
        os.unlink(yol)
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(yol), exist_ok=True)

    async def baglanti(okuyucu, yazici):
        try:
            satir = await asyncio.wait_for(okuyucu.readline(), 5)
            if len(satir) > SATIR_EN_COK:
                yanit = {"tamam": False, "hata": "satır çok uzun"}
            else:
                try:
                    istek = json.loads(satir.decode("utf-8") or "{}")
                except ValueError:
                    istek = None
                if not isinstance(istek, dict) or istek.get("islem") not in ISLEMLER:
                    yanit = {"tamam": False, "hata": "bilinmeyen işlem", "islemler": list(ISLEMLER)}
                else:
                    try:
                        yanit = await isleyici(istek)
                    except Exception as e:          # noqa: BLE001 — istek hatası sunucuyu düşürmesin
                        kayit(f"ses soketi: istek işlenemedi: {type(e).__name__}: {e}")
                        yanit = {"tamam": False, "hata": f"iç hata ({type(e).__name__})"}
            yazici.write((json.dumps(yanit, ensure_ascii=False) + "\n").encode("utf-8"))
            await yazici.drain()
        except (asyncio.TimeoutError, ConnectionError, OSError):
            pass
        finally:
            try:
                yazici.close()
            except Exception:                       # noqa: BLE001
                pass

    sunucu = await asyncio.start_unix_server(baglanti, path=yol)
    try:
        os.chmod(yol, 0o600)
    except OSError:
        pass
    return sunucu


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m sensei.ses.komut", description=__doc__.split("\n\n")[0])
    p.add_argument("islem", choices=("durum", "dokun", "al", "birak", "stt-dene", "ileri", "yanit-dene", "sozcuk-dene",
                                     "ses-dene", "soz-dene", "sustur-dinle", "duzey", "duyarlilik", "pencere"))
    p.add_argument("--deger", default=None, help="duyarlilik: dusuk|orta|yuksek; pencere: sn (5..300). Kalıcı ayar için "
                   "sensei-ayar kullanın (bu yalnız çalışan ses istemcisine iletir)")
    p.add_argument("--metin", default="", help="yanit-dene: ekranda gösterilecek yanıt; ses-dene: parçanın altyazısı; "
                                               "soz-dene: tur olacak söz (SINAMA)")
    p.add_argument("--dosya", default="", help="ses-dene: çalınacak mp3 dosyası")
    p.add_argument("--sure", type=float, default=None,
                   help="stt-dene: kaç sn ses yollansın (0,5..3; 2); sozcuk-dene: kaç sn ses (0,5..3; 1,6)")
    p.add_argument("--goster", action="store_true", help="sozcuk-dene: whisper'ın dökümünü yanıtta göster")
    p.add_argument("--neden", default="komut")
    a = p.parse_args(argv)
    istek = {"islem": a.islem.replace("-", "_"), "neden": a.neden}
    if a.islem == "stt-dene":
        istek["sure"] = max(0.5, min(3.0, a.sure or 2.0))
    if a.islem == "duyarlilik":
        istek["deger"] = a.deger or ""
    if a.islem == "pencere":
        try:
            istek["deger"] = int(a.deger or 0)
        except ValueError:
            istek["deger"] = 0
    if a.islem == "sozcuk-dene":
        istek["sure"] = max(0.5, min(3.0, a.sure or 1.6))
        istek["goster"] = bool(a.goster)
    if a.islem in ("yanit-dene", "ses-dene", "soz-dene"):
        istek["metin"] = a.metin
    if a.islem == "ses-dene":
        istek["dosya"] = os.path.abspath(a.dosya)
    try:
        c = gonder(istek, sure=30.0 if a.islem in ("stt-dene", "sozcuk-dene") else 5.0)
    except OSError as e:
        print(json.dumps({"tamam": False, "hata": f"ses istemcisi çalışmıyor ({SOKET}: {type(e).__name__})"},
                         ensure_ascii=False))
        return 3
    print(json.dumps(c, ensure_ascii=False, indent=1))
    return 0 if c.get("tamam") else 1


if __name__ == "__main__":
    sys.exit(main())
