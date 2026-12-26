# -*- coding: utf-8 -*-
"""Ara söz politikası (2026-12-01; belgeler/arastirma/dogal-konusma.md B4). Saf; zaman dışarıdan verilir (sahte saatle sınanır).

Sesli turda Maestro sustuğunda ne zaman, hangi kısa sözü söyleyeceğine karar verir:
- LLM'in kendi önsöz cümlesi varsa (araçtan önce yazdığı "Takvime bakıyorum.") o seslendirilir, ara söz yok.
- Önsöz yoksa: araç çağrısı başladıysa turun başından ESIK["arac"] sn sonra aracın türüne göre kategori sözü (okuma, arama,
  yazma, sistem, ajan); araç yoksa (yavaş LLM) ESIK["yavas"] sn sonra kısa dolgu.
- Bir şey söylendikten sonra sessizlik ESIK["hala"] sn sürerse "hâlâ" kademesi, ondan sonra yine o kadar sürerse "uzadı"
  kademesi (ESIK["uzadi"] - ESIK["hala"] sn).
- Turda en çok EN_COK söz; her (karakter, kategori) için son TEKRAR_YOK kullanımda aynı söz tekrar etmez; onay kartı
  beklenirken susulur. Karakter başına ayrı havuz: Maestro (sakin kâhya) ve SENSEI (zıpır, en çok bir ünlem).
- Hiçbir söz araya girme kesme sözü, hitap ya da masa onay/ret/kapat sözü içermez (yankı Maestro'yu kendi sözüyle kesmesin;
  test_ara_soz.py denetler).
Eşikler tek yerde: ESIK; ayar MAESTRO_ARA_ESIK="arac=1.5,yavas=2.5,hala=6,uzadi=12" (panel ops.env'den okur).
"""
from __future__ import annotations

import collections
import random
import re

ESIK = {"arac": 1.5, "yavas": 2.5, "hala": 6.0, "uzadi": 12.0}
EN_COK = 3
TEKRAR_YOK = 4
ILK_KATEGORILER = ("okuma", "arama", "yazma", "sistem", "cihaz", "ajan")
KADEME_KATEGORILERI = ("yavas", "hala", "uzadi")

HAVUZ = {
    "maestro": {
        "okuma": ("Bakıyorum.", "Hemen bakıyorum.", "Bir bakayım.", "Kontrol ediyorum.", "Göz atıyorum.", "İnceliyorum.",
                  "Hemen kontrol ediyorum."),
        "arama": ("Araştırıyorum.", "Bir araştırayım.", "Kaynaklara bakıyorum.", "Arıyorum, kısa sürer.", "İnternette bakıyorum.",
                  "Biraz araştırmam gerek."),
        "yazma": ("Yapıyorum.", "Hemen hallediyorum.", "Üzerinde çalışıyorum.", "Hazırlıyorum.", "İşe koyuldum.", "Hallediyorum."),
        "sistem": ("Sunucuya soruyorum.", "Sisteme bağlanıyorum.", "Sunuculara bakıyorum.", "Sistemden yanıt alıyorum.",
                   "Sunucu tarafına bakıyorum.", "Uzak sisteme soruyorum."),
        "ajan": ("Ekibe iletiyorum.", "Bu işi ekibe veriyorum.", "Yardımcıma iletiyorum.", "İşi paylaştırıyorum.",
                 "Ekiple bakıyorum.", "Bunu birlikte hallediyoruz."),
        "cihaz": ("Cihaza bakıyorum.", "Cihaza soruyorum.", "Cihazla konuşuyorum.", "Cihazdan yanıt bekliyorum.",
                  "Hemen cihaza bakıyorum.", "Cihaza bağlanıyorum."),
        "yavas": ("Düşünüyorum.", "Bir an.", "Hemen.", "Toparlıyorum.", "Bir bakalım.", "Hemen söylüyorum."),
        "hala": ("Hâlâ bakıyorum.", "Hâlâ üzerindeyim.", "Devam ediyorum.", "Az kaldı.", "Sürüyor, takipteyim.",
                 "Hâlâ çalışıyorum."),
        "uzadi": ("Bu biraz uzadı; bitince haber vereceğim.", "Beklediğimden uzun sürüyor, takipteyim.",
                  "Biraz uzadı ama üzerindeyim.", "Uzun sürüyor; sonucu söyleyeceğim.", "Bu iş zaman alıyor, bitince söylerim.",
                  "Biraz daha sürecek, takipteyim."),
    },
    "sensei": {
        "okuma": ("Bi' bakayım!", "Hop, bakıyorum!", "Hemen göz atıyorum!", "Şuna bi' bakalım!", "Kontrol ediyorum, sakin!",
                  "Bakıyorum, bakıyorum!"),
        "arama": ("Araştırmaya daldım!", "Hemen kurcalıyorum!", "İnterneti karıştırıyorum!", "Bi' araştırayım!",
                  "Kazıyorum, az kaldı!", "Ararım, bulurum!"),
        "yazma": ("Hallediyorum!", "Yapıyorum, izleyin!", "Hop, işe koyuldum!", "Hemen hallederim!", "Kollar sıvandı!",
                  "Çalışıyorum!"),
        "sistem": ("Sunucuya soruyorum!", "Sunuculara dalıyorum!", "Sistemi dürtüyorum!", "Sunucuyla konuşuyorum!",
                   "Uzaktaki makineye soruyorum!", "Sunucu cephesine bakıyorum!"),
        "ajan": ("Ekibi topluyorum!", "Takımı çağırıyorum!", "Biraz yardım alıyorum!", "Bunu paslaşıyoruz!", "Ekiple hallediyoruz!",
                 "Destek çağırdım!"),
        "cihaz": ("Cihazı dürtüyorum!", "Cihaza soruyorum!", "Cihazla konuşuyorum!", "Bi' cihaza bakayım!", "Cihaza bağlanıyorum!",
                  "Cihazdan haber bekliyorum!"),
        "yavas": ("Hmm, düşünüyorum!", "Bi' an!", "Kafamda kuruyorum!", "Hemen geliyorum!", "Toparlıyorum!", "Geliyor, geliyor!"),
        "hala": ("Hâlâ uğraşıyorum!", "Pes etmedim!", "Devam, devam!", "Az kaldı!", "Hâlâ buradayım!", "Sürüyor, sabır!"),
        "uzadi": ("Bu biraz uzadı ama bırakmıyorum!", "Uzun sürüyor, bitince haber veririm!", "İnatçı bir iş çıktı, uğraşıyorum!",
                  "Biraz uzadı; sonucu söyleyeceğim!", "Zaman alıyor ama yoldayım!", "Uzadı ama takipteyim!"),
    },
}

# (karakter, kategori) → son kullanılan sözler; turlar arasında paylaşılır (son TEKRAR_YOK'ta tekrar yok)
GECMIS = collections.defaultdict(lambda: collections.deque(maxlen=TEKRAR_YOK))

_YAZMA = re.compile(r"maestro-api\s+(?:POST|PUT|PATCH|DELETE)\b|maestro-mail\b|maestro-sensei-soyle|maestro-sensei-duyur|"
                    r"maestro-goster|maestro-paylas|maestro-hafiza\s+(?:ekle|guncelle|unut)|maestro-rutin\s+(?:yaz|sil)|"
                    r"systemctl\s+(?:--user\s+)?(?:restart|stop|start|enable|disable)|\b(?:rm|mv|cp|tee|mkdir)\s|>\s*\S", re.I)
# 2026-12-02 sınaması (K14): Pi'nin kendisindeki okuma (journalctl, systemctl status/show, maestro-ajan liste) "Sunucu tarafına
# bakıyorum", "Uzak sisteme soruyorum" diye duyuruluyordu. Yerel okuma "okuma"dır; ajan/televizyon/SENSEI işi "cihaz"dır;
# "sistem" yalnız gerçekten uzaktaki sistemlerdir (altyapı API'leri, Zabbix, ssh, curl…).
_SISTEM = re.compile(r"maestro-(?:api|zabbix|secret|mcp)|\bssh\b|\bcurl\b|\bdocker\b|\bkubectl\b|\bping\b", re.I)
_YEREL_OKUMA = re.compile(r"^\s*(?:sudo\s+)?(?:journalctl\b|systemctl\b|maestro-ajan\s+(?:liste|bilgi|oturumlar|kullanim|surum)\b|"
                          r"maestro-(?:tur-ozet|kanarya|bekci|hafiza|rutin\s+(?:liste|goster)|ses-ucu\s+durum)\b)", re.I)
_CIHAZ = re.compile(r"maestro-(?:ajan|sensei-[a-z]+|ses-ucu|masa)\b", re.I)
_ARAMA = re.compile(r"maestro-tarayici|\bwget\b|search|arastir", re.I)


def kategori(ad, girdi=None):
    """Araç çağrısının ara söz kategorisi: okuma | arama | yazma | sistem | ajan."""
    a = str(ad or "")
    g = girdi if isinstance(girdi, dict) else {}
    if a in ("Agent", "Task"):
        return "ajan"
    if a in ("WebSearch", "WebFetch"):
        return "arama"
    if a in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        return "yazma"
    if a in ("Read", "Grep", "Glob", "LS", "TodoWrite", "Skill"):
        return "okuma"
    if a == "Bash":
        k = str(g.get("command") or "")
        if re.match(r"\s*maestro-(?:toplu|takvim)\b", k):       # yalnız okur; içindeki komut adları (maestro-mail …) sınıfı değiştirmez
            return "okuma"
        if _YAZMA.search(k):
            return "yazma"
        if _ARAMA.search(k):
            return "arama"
        if _SISTEM.search(k):
            return "sistem"
        if _YEREL_OKUMA.search(k):
            return "okuma"
        if _CIHAZ.search(k):
            return "cihaz"
        return "okuma"
    if a.startswith("mcp__") or a.startswith("MCP"):
        return "yazma" if re.search(r"send|reply|forward|create|update|delete|post|publish|write", a, re.I) else "sistem"
    return "okuma"


def esik_coz(metin):
    """MAESTRO_ARA_ESIK ("arac=1.5,yavas=2.5,hala=6,uzadi=12"): bilinmeyen ya da geçersiz değer atlanır, 0..120 sn."""
    e = dict(ESIK)
    for parca in re.split(r"[,;|\s]+", str(metin or "")):
        if "=" not in parca:
            continue
        k, v = (x.strip() for x in parca.split("=", 1))
        try:
            f = float(v.replace(",", "."))
        except ValueError:
            continue
        if k in e and 0 <= f <= 120:
            e[k] = f
    if e["uzadi"] < e["hala"]:
        e["uzadi"] = e["hala"]
    return e


def tum_sozler():
    """Önbelleğe alınacak bütün ara sözler (panel ARA_SADE)."""
    return [s for k in HAVUZ.values() for h in k.values() for s in h]


class Politika:
    """Tek turun ara söz kararları. Kullanım: basla(an); konustu(an) (yanıt metni ya da söylenen ara söz); arac(an, ad,
    girdi); onay(bekliyor); kontrol(an) -> (kategori, söz) | None (söylenecekse sayılır ve konustu() kendisi çağrılır)."""

    def __init__(self, karakter="maestro", esik=None, rastgele=None, gecmis=None, sesli=True, en_cok=EN_COK):
        self.karakter = karakter if karakter in HAVUZ else "maestro"
        self.esik = dict(ESIK, **(esik or {}))
        self.r = rastgele or random.Random()
        self.gecmis = GECMIS if gecmis is None else gecmis
        self.sesli, self.en_cok = sesli, en_cok
        self.t0 = self.son = None
        self.soyledi = False          # turda bir şey söylendi (yanıt metni ya da ara söz)
        self.arac_kategori = None
        self.kademe = 0               # 0: hiç, 1: ilk söz (araç/yavaş), 2: hâlâ, 3: uzadı
        self.sayi = 0
        self.kategoriler = collections.Counter()
        self.bekliyor = False

    def basla(self, an):
        self.t0 = self.son = an

    def konustu(self, an):
        self.soyledi = True
        self.son = an

    def arac(self, an, ad, girdi=None):
        if self.arac_kategori is None:
            self.arac_kategori = kategori(ad, girdi)

    def onay(self, bekliyor):
        self.bekliyor = bool(bekliyor)

    def sec(self, kat):
        havuz = HAVUZ[self.karakter][kat]
        son = self.gecmis[(self.karakter, kat)]
        aday = [s for s in havuz if s not in son] or list(havuz)
        s = self.r.choice(aday)
        son.append(s)
        return s

    def kontrol(self, an):
        if self.t0 is None or self.sayi >= self.en_cok or self.bekliyor:
            return None
        kat = None
        if not self.soyledi and self.sesli:  # yazılı turda ilk söz yok: kademeler turun başından sayılır
            if self.arac_kategori is not None and an - self.t0 >= self.esik["arac"]:
                kat = self.arac_kategori
            elif self.arac_kategori is None and an - self.t0 >= self.esik["yavas"]:
                kat = "yavas"
            if kat:
                self.kademe = 1
        else:
            sessiz = an - self.son
            if self.kademe < 2 and sessiz >= self.esik["hala"]:
                kat, self.kademe = "hala", 2
            elif self.kademe == 2 and sessiz >= max(0.0, self.esik["uzadi"] - self.esik["hala"]):
                kat, self.kademe = "uzadi", 3
        if kat is None:
            return None
        s = self.sec(kat)
        self.sayi += 1
        self.kategoriler[kat] += 1
        self.konustu(an)
        return kat, s
