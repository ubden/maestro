"""sensei-duyur: Maestro'nun (Zabbix köprüsü, n8n, elle) SENSEI ekranına duyurusu.

  sensei-duyur "srv1 disk %92" --siddet uyari --kaynak zabbix
  sensei-duyur "srv1 erişilemiyor" --siddet kritik --kaynak zabbix
  sensei-duyur "Yedek bitti" --siddet bilgi --sure 8 --json          # tek satır JSON çıktı

Ekranda (sensei/uyari.py): bilgi nötr-meraklı gözler (camgöbeği), uyari kehribar, kritik kırmızı ve kaşlı; metin
uzunsa parça parça (iki satır, 4 sn'de bir); dokununca kapanır. bilgi/uyari --sure sn (varsayılan 10/20) görünür,
kritik dokunulana kadar (en çok 10 dk). Son 20 duyuru Maestro sayfasında listelenir (yalnız bellekte).
Gece sessiz saati (ayar.json "duyuru_sessiz_saat", varsayılan [23, 8], cihaz saatiyle): bilgi ve uyarı yalnız listeye
düşer, ekranı uyandırmaz; kritik her zaman gösterilir. Konuşma turu (ses istemcisi, sensei-soyle) sürüyorsa duyuru
sıraya girer (kritik en çok 2 dk bekler). Duyurunun sesi yok (duyuru_sesi).

Girdi doğrulama katı: metin 1..400 karakter, denetim/biçim karakteri (satır sonu, sekme, yön işaretleri, sıfır
genişlikli) YOK (reddedilir, kırpılmaz); kaynak [a-z0-9][a-z0-9_.-]{0,23}; --sure 3..600 (kritikte yok sayılır);
--anahtar [A-Za-z0-9][A-Za-z0-9_.:@/-]{0,63}.

Çözülme (0.5.1): "Çözüldü: <metin>" önekli bir duyuru (Maestro'nun Zabbix köprüsü maestro-alarm-duyur böyle gönderir)
ya da --cozuldu işaretli duyuru bir ÇÖZÜLME bildirimidir: aynı kaynaktan gelmiş ve aynı olayı anlatan duyuru perdesini
(görünen ya da sırada) kapatır; görünen kapandıysa yüz birkaç saniye "çözüldü" gösterir (yeşil, sakinleşen gözler), sonra
normale döner. Eşleşme: kaynak aynı olmalı; iki tarafta da --anahtar varsa yalnız anahtar karşılaştırılır (ör.
"zabbix:<eventid>"), yoksa önek atılmış metin ilk duyurunun metniyle birebir aynı olmalı (400 karakterde "…" ile
kesilmişse kesik kısım ilk metnin başı olmalı). Eşleşen perde yoksa bildirim olağan duyuru gibi işlenir (gece sessiz
saatinde bilgi yalnız listeye). Örnek:
  sensei-duyur "srv1: ping yanıtı yok" --siddet kritik --kaynak zabbix [--anahtar zabbix:4711]
  sensei-duyur "Çözüldü: srv1: ping yanıtı yok" --siddet bilgi --kaynak zabbix [--anahtar zabbix:4711]

Çıkış kodları (Maestro sarmalayıcılarıyla ortak düzen): 0 kabul edildi (JSON "durum": gosteriliyor | sirada |
sessiz_saat | sessiz_kip | cozuldu; cozuldu'da "kapatilan": kapanan perdelerin kimlikleri), 1 beklenmeyen hata (ekran
reddetti), 2 geçersiz girdi, 3 ekran servisi çalışmıyor. 4 (meşgul) oluşmaz: yüz meşgulse duyuru sıraya girer
("sirada", çıkış 0). sensei-kip sessizken bilgi/uyarı yalnız listeye düşer ("sessiz_kip"); kritik yine gösterilir.
"""

import argparse
import json
import re
import sys

SIDDETLER = ("bilgi", "uyari", "kritik")
METIN_EN_COK = 400
SURE_ARALIK = (3.0, 600.0)
KAYNAK_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,23}")
ANAHTAR_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,63}")
SESSIZ_VARSAYILAN = (23, 8)
LISTE_EN_COK = 20
COZULDU_ONEK = "Çözüldü: "      # Maestro'nun Zabbix köprüsünün (maestro-alarm-duyur) çözülme bildirimi öneki
KESIK_EN_AZ = 380               # bu uzunluktan kısa "…" ile biten metin kesik sayılmaz (köprü 400'de keser)

CIKIS_TAMAM, CIKIS_HATA, CIKIS_KULLANIM, CIKIS_EKRAN_YOK = 0, 1, 2, 3
DURUM_METNI = {"gosteriliyor": "ekranda gösteriliyor", "sirada": "sırada (yüz meşgul ya da başka uyarı görünüyor)",
               "sessiz_saat": "sessiz saat: ekran uyandırılmadı, yalnız listeye yazıldı",
               "sessiz_kip": "sessiz kip (sensei-kip): ekran uyandırılmadı, yalnız listeye yazıldı",
               "cozuldu": "çözüldü: eşleşen duyuru kapatıldı"}


def dogrula(metin, siddet, sure=None, kaynak="", anahtar="", cozuldu=False):
    """Duyuru alanları → temiz sözlük. Geçersizse ValueError (Türkçe ileti). "anahtar" ve "cozuldu" yalnız verildiyse
    sözlükte bulunur (eski çağıranlar için alanlar aynı kalır)."""
    if not isinstance(metin, str):
        raise ValueError("metin metin olmalı")
    if any(not c.isprintable() for c in metin):
        raise ValueError("metinde denetim/biçim karakteri var (satır sonu, sekme, yön işareti …)")
    metin = metin.strip()
    if not metin:
        raise ValueError("metin boş")
    if len(metin) > METIN_EN_COK:
        raise ValueError(f"metin çok uzun ({len(metin)} > {METIN_EN_COK} karakter)")
    if "  " in metin:
        metin = " ".join(metin.split())
    if siddet not in SIDDETLER:
        raise ValueError(f"şiddet {', '.join(SIDDETLER)} olmalı")
    if sure is not None:
        if isinstance(sure, bool) or not isinstance(sure, (int, float)) or sure != sure:
            raise ValueError("süre sayı olmalı")
        if not SURE_ARALIK[0] <= float(sure) <= SURE_ARALIK[1]:
            raise ValueError(f"süre {SURE_ARALIK[0]:.0f}..{SURE_ARALIK[1]:.0f} sn olmalı")
        sure = float(sure)
    kaynak = kaynak or ""
    if not isinstance(kaynak, str) or (kaynak and not KAYNAK_RE.fullmatch(kaynak)):
        raise ValueError("kaynak küçük harf/rakam/._- ve en çok 24 karakter olmalı (ör. zabbix)")
    anahtar = anahtar or ""
    if not isinstance(anahtar, str) or (anahtar and not ANAHTAR_RE.fullmatch(anahtar)):
        raise ValueError("anahtar harf/rakam/._:@/- ve en çok 64 karakter olmalı (ör. zabbix:4711)")
    if not isinstance(cozuldu, bool):
        raise ValueError("cozuldu true ya da false olmalı")
    d = {"metin": metin, "siddet": siddet, "sure": None if siddet == "kritik" else sure, "kaynak": kaynak}
    if anahtar:
        d["anahtar"] = anahtar
    if cozuldu:
        d["cozuldu"] = True
    return d


def cozulme_mi(d):
    """Doğrulanmış duyuru bir çözülme bildirimi mi: --cozuldu işareti ya da "Çözüldü: " önekli metin."""
    return bool(d.get("cozuldu")) or d["metin"].startswith(COZULDU_ONEK)


def asil_metin(metin):
    """Çözülme metninden önek atılmış hâli (ilk duyurunun metni)."""
    return metin[len(COZULDU_ONEK):].strip() if metin.startswith(COZULDU_ONEK) else metin


def cozulme_gorunumu(metin):
    """Ekranda "çözüldü" görünümünün altyazısı: önek yoksa eklenir."""
    return metin if metin.startswith(COZULDU_ONEK) else COZULDU_ONEK + metin


def cozer_mi(d, metin, kaynak, anahtar=""):
    """Çözülme bildirimi d, (metin, kaynak, anahtar) duyurusunu çözüyor mu. Kaynak aynı olmalı. İki tarafta da anahtar
    varsa yalnız anahtar karşılaştırılır; yoksa önek atılmış metin birebir aynı olmalı. Köprü önek ekleyince 400
    karakteri aşan metni "…" ile keser: o durumda kesik kısım (en az KESIK_EN_AZ karakterlik bildirimde) ilk metnin
    başı olmalı. Belirsiz durumda eşleşmez (yanlış perdeyi kapatmaktansa açık bırakır)."""
    if kaynak != d.get("kaynak", ""):
        return False
    a = d.get("anahtar") or ""
    if a and anahtar:
        return a == anahtar
    asil = asil_metin(d["metin"])
    if not asil:
        return False
    if metin == asil:
        return True
    if asil.endswith("…") and len(d["metin"]) >= KESIK_EN_AZ:
        bas = asil[:-1].rstrip()
        return len(bas) >= 40 and metin.startswith(bas)
    return False


def sessiz_saat_mi(saat, ayar_degeri=SESSIZ_VARSAYILAN):
    """Yerel saat (0-23) sessiz aralıkta mı. ayar_degeri [başlangıç, bitiş) ya da boş/None = kapalı."""
    if not ayar_degeri or not isinstance(ayar_degeri, (list, tuple)) or len(ayar_degeri) != 2:
        return False
    try:
        bas, bit = int(ayar_degeri[0]) % 24, int(ayar_degeri[1]) % 24
    except (TypeError, ValueError):
        return False
    if bas == bit:
        return False
    return bas <= saat < bit if bas < bit else (saat >= bas or saat < bit)


def duyuru_sesi(siddet):
    """Duyuruların sesi yok (yalnız ekran); ileride şiddete göre kısa ses buraya bağlanır. Döner: günlük notu."""
    return "yok (duyuru yalnız ekranda)"


# ------------------------------------------------------------------ komut satırı

def _ayristirici():
    p = argparse.ArgumentParser(
        prog="sensei-duyur", description="SENSEI ekranına duyuru (Maestro, Zabbix köprüsü).",
        epilog="Çıkış: 0 kabul (gösterildi/sırada/sessiz saatte listeye), 1 hata, 2 kullanım/doğrulama, "
               "3 ekran servisi yok. Ayrıntı: ~/sensei/BENIOKU.md \"Komutlar\".")
    p.add_argument("metin", help=f"duyuru metni (1..{METIN_EN_COK} karakter, tek satır)")
    p.add_argument("--siddet", choices=SIDDETLER, default="bilgi")
    p.add_argument("--sure", type=float, help="bilgi/uyari görünme süresi, sn (3..600; varsayılan 10/20)")
    p.add_argument("--kaynak", default="", help="kaynak adı (ör. zabbix); üst şeritte görünür")
    p.add_argument("--anahtar", default="", help="olay anahtarı (ör. zabbix:4711): çözülme bildirimi aynı anahtarla "
                                                 "eşleşir (isteğe bağlı; yoksa metinle eşleşir)")
    p.add_argument("--cozuldu", action="store_true", help="bu bir çözülme bildirimi: eşleşen duyuruyu kapatır "
                                                          "(\"Çözüldü: \" önekli metin de böyle sayılır)")
    p.add_argument("--json", action="store_true", help="tek satır JSON çıktı")
    return p


def main(argv=None):
    from .denetim import SOKET, gonder
    a = _ayristirici().parse_args(argv)

    def cik(kod, veri, insan):
        if a.json:
            print(json.dumps(dict(veri, kod=kod), ensure_ascii=False, separators=(",", ":")))
        else:
            print(insan, file=sys.stderr if kod else sys.stdout)
        sys.exit(kod)
    try:
        d = dogrula(a.metin, a.siddet, a.sure, a.kaynak, a.anahtar, a.cozuldu)
    except ValueError as e:
        cik(CIKIS_KULLANIM, {"tamam": False, "hata": str(e)}, f"sensei-duyur: {e}")
    try:
        cevap = gonder("duyuru " + json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    except (FileNotFoundError, ConnectionRefusedError) as e:
        cik(CIKIS_EKRAN_YOK, {"tamam": False, "hata": f"ekran servisi çalışmıyor ({SOKET})"},
            f"SENSEI ekran servisi çalışmıyor ({SOKET}: {e}). Başlat: sudo systemctl start sensei-ekran")
    except OSError as e:
        cik(CIKIS_HATA, {"tamam": False, "hata": str(e)}, f"sensei-duyur: {e}")
    try:
        c = json.loads(cevap)
    except ValueError:
        c = {"hata": cevap[:200]}
    if not c.get("tamam"):
        hata = str(c.get("hata") or "ekran reddetti")
        kod = CIKIS_KULLANIM if c.get("kod") == "dogrulama" else CIKIS_HATA
        cik(kod, {"tamam": False, "hata": hata}, f"sensei-duyur: {hata}")
    durum = c.get("durum", "?")
    veri = {"tamam": True, "durum": durum, "kimlik": c.get("kimlik"), "siddet": d["siddet"]}
    insan = f"Duyuru #{c.get('kimlik')} ({d['siddet']}): {DURUM_METNI.get(durum, durum)}"
    if "kapatilan" in c:
        veri["kapatilan"] = c["kapatilan"]
        insan += " (" + ", ".join(f"#{k}" for k in c["kapatilan"]) + ")"
    cik(CIKIS_TAMAM, veri, insan + ".")


if __name__ == "__main__":
    main()
