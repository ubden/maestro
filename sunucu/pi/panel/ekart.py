# -*- coding: utf-8 -*-
"""Eylem kartları (etkileşimli sohbet, 2. aşama; 2026-12-14): saf modül; aiohttp'ye ve panelin genel durumuna bağlı değildir.
panel.py kullanır; sunucu/posta/test_ekart.py ve test_panel_ekart.py sınar.

- Kart yalnız `maestro-kart` → panelin yerel ucu (POST /api/kart, yerel anahtar) ile doğar; model metninden, araç çıktısından,
  e-postadan ya da sayfadan kart doğmaz. Panelde ad `ekart`tır ("kart" onay kartlarında dolu).
- dogrula: modelin yazıp sahibin sözü olarak geri dönecek metni sınırlar (uzunluk; tek satır; denetim, biçim, çift yön, sıfır
  genişlik karakteri yok; köşeli / süslü / açılı ayraç, çift tırnak, ters bölü, ters tırnak, dikey çizgi yok). Uymayan girdi
  DÜZELTİLMEZ, reddedilir ve neden döner.
- Depo: bellekte en çok SINIR["depo"] kart. Yanıt tek kullanımlık; istemci yalnız kartın `an` belirtecini ve seçenek sıra
  numarasını yollar, söz metni kayıttan kurulur. Kapanma: yanitlandi | gecti (sahibin karttan SONRA alınan sözü) |
  sure_doldu | kapatildi (komut, --yerine, yeni seçim kartı, depo taşması) | oturum (sıfırlama, Claude bağlamının değişmesi) |
  iptal (yanıtın sözü sıradayken Durdur ile iptal edildi; 2026-12-14).
  Kalıcılık kancaları (yukle, kaydet) ve kartın `kalici` alanı 4. aşamaya ayrılmıştır; bu aşamada hiçbir kart kalıcı değildir.
- Etiketli söz: etiketi ("[kart K-12]") YALNIZ panel koyar ve turun girdi işaretidir (Oturum.gonder `bas`). Panelin ayırdığı
  önekle (ETIKET_ONEKLERI; bu aşamada "kart", 3. aşama "görev" / "gorev" ekler) köşeli ayraçla yazılmış her şey, sözün öbür
  bütün parçalarında isaret_notrle ile parantezli düz metne çevrilir: "[kart K-12] Seçim" → "(kart K-12) Seçim".
- duz_metin: masa penceresi, televizyon, SENSEI (tur sonunda Slack / bildirim) ve Slack turu için kartın düz metin hâli.
"""
import collections
import functools
import hmac
import re
import secrets
import time
import unicodedata
from urllib.parse import urlsplit

ONEK = "K-"
KIMLIK_RE = re.compile(r"K-[1-9][0-9]{0,8}")
SINIR = {
    "soru": 200, "secenek": 60, "aciklama": 120, "cip": 28, "gerekce": 240, "not": 300, "baslik": 120, "tamam": 28, "adres": 500,
    "secenek_en_az": 2, "secenek_en_cok": 4, "cip_en_cok": 4,
    "govde": 4096,                          # /api/kart istek gövdesi (bayt)
    "depo": 50,                             # bellekteki kart sayısı (kapanmışlar dahil)
    "tur_basina": 3, "saat_basina": 20,     # kötüye kullanım sınırları
    "sure": 3600, "sure_en_az": 60, "sure_en_cok": 86400,   # sn
}
# iptal (2026-12-14): yanıtlanmış kartın sözü sıradayken iptal edildi (konsolun Durdur'u ya da çarpısı); söz Claude'a gitmedi
DURUMLAR = ("acik", "yanitlandi", "gecti", "sure_doldu", "kapatildi", "oturum", "iptal")
DURUM_YAZI = {"acik": "açık", "yanitlandi": "yanıtlandı", "gecti": "geçti", "sure_doldu": "süresi doldu", "kapatildi": "kapatıldı",
              "oturum": "oturum kapandı", "iptal": "iptal edildi"}
BEKLE_VAZGEC = "Vazgeç"                     # bekle kartının ikinci düğmesinin görünen metni (yanıtın `e` alanı bununla karşılaştırılır)
UYUSMUYOR = "görünen metin kayıtla uyuşmuyor"

# ---------------------------------------------------------------------------------------------------- karakter kuralı
# Modelin yazdığı ve sahibinin sözü olarak geri dönen metin: görünen metin gider. Ayraçlar etiket ve biçim kuramasın, tırnak
# söz kalıbını ('Seçim: "…"') kıramasın, görünmez karakter gizli içerik taşımasın.
YASAK_ASCII = '[]{}<>"\\`|'
YASAK_KARAKTER = frozenset(YASAK_ASCII + "［］【】〔〕⟦⟧〚〛❲❳⦋⦌⁅⁆〖〗〘〙＜＞｛｝＂＼｜﹇﹈")
YASAK_KATEGORI = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Mn", "Me"})   # denetim, biçim (çift yön, sıfır genişlik), vekil, özel, atanmamış, satır, birleşen işaret


def metin_denetle(ad, deger, en_cok, bos_olur=False):
    """Tek metin alanı → neden ("" uygunsa). Düzeltmez: boşluk kırpmaz, karakter atmaz."""
    if not isinstance(deger, str):
        return "%s: metin olmalı" % ad
    if not deger:
        return "" if bos_olur else "%s: boş olamaz" % ad
    if len(deger) > en_cok:
        return "%s: en çok %d karakter (%d)" % (ad, en_cok, len(deger))
    if deger != deger.strip():
        return "%s: başta ya da sonda boşluk" % ad
    for c in deger:
        k = unicodedata.category(c)
        if k in YASAK_KATEGORI or (k == "Zs" and c != " ") or c in _GORUNMEZ:
            return "%s: yasak karakter (U+%04X)" % (ad, ord(c))
        if c != "\u2019" and (c in YASAK_KARAKTER or (_ayrac(c) and c not in "()") or (c >= "\x80" and any(x in YASAK_ASCII for x in _katla(c)))):
            return "%s: yasak karakter (%s)" % (ad, c)     # her ayraç ve tırnak (Ps, Pe, Pi, Pf; düz yay ayraç hariç), benzer biçimler
    return ""


def _tamsayi(x):
    return isinstance(x, int) and not isinstance(x, bool)


# ---------------------------------------------------------------------------------------------------- tür kayıt defteri
# Her tür: alanlar (gövdede izinli alanlar; bilinmeyen alan reddedilir); dogrula(ham) → (içerik, neden); secim(kart, s) →
# (s listesi, neden); soz(kart) → sözün metni (etiketsiz); duz(kart) → düz metin; tek_acik: aynı anda tek açık kart (yenisi
# eskisini kapatır); soz_gelince: sahibin sonraki sözüyle geçer. 2D paketi "taslak" türünü tur_kaydet ile ekler.
TURLER = {}


def tur_kaydet(ad, alanlar, dogrula, secim, soz, duz, tek_acik=False, soz_gelince=True, metin=None):
    # metin(kart, sira) → seçeneğin sayfada GÖRÜNEN metni (yanıttaki `e` bununla birebir karşılaştırılır; yoksa tür yanıtlanamaz)
    TURLER[ad] = {"alanlar": frozenset(alanlar), "dogrula": dogrula, "secim": secim, "soz": soz, "duz": duz, "tek_acik": bool(tek_acik),
                  "soz_gelince": bool(soz_gelince), "metin": metin}


def _tek_secim(kart, s, n):
    if not isinstance(s, list) or len(s) != 1 or not _tamsayi(s[0]) or not 1 <= s[0] <= n:
        return None, "geçersiz seçim"
    return [s[0]], ""


def _secim_dogrula(h):
    soru = h.get("soru")
    neden = metin_denetle("soru", soru, SINIR["soru"])
    if neden:
        return None, neden
    l = h.get("secenekler")
    if not isinstance(l, list) or not SINIR["secenek_en_az"] <= len(l) <= SINIR["secenek_en_cok"]:
        return None, "seçenek sayısı %d-%d olmalı" % (SINIR["secenek_en_az"], SINIR["secenek_en_cok"])
    secenekler, gorulen = [], set()
    for i, x in enumerate(l, 1):
        if not isinstance(x, dict) or set(x) - {"e", "a"}:
            return None, "seçenek %d: biçim {e, a} olmalı" % i
        neden = metin_denetle("seçenek %d" % i, x.get("e"), SINIR["secenek"]) or \
            metin_denetle("seçenek %d açıklaması" % i, x.get("a", ""), SINIR["aciklama"], bos_olur=True)
        if neden:
            return None, neden
        if x["e"].casefold() in gorulen:
            return None, "seçenek %d: yineleniyor" % i
        gorulen.add(x["e"].casefold())
        secenekler.append({"e": x["e"], **({"a": x["a"]} if x.get("a") else {})})
    oner = h.get("oner")
    if oner is not None and (not _tamsayi(oner) or not 1 <= oner <= len(secenekler)):
        return None, "önerilen seçenek 1-%d olmalı" % len(secenekler)
    coklu = h.get("coklu", False)
    if not isinstance(coklu, bool):
        return None, "çoklu: evet/hayır olmalı"
    return {"soru": soru, "secenekler": secenekler, "oner": oner, "coklu": coklu}, ""


def _secim_secim(kart, s):
    n = len(kart["icerik"]["secenekler"])
    if not kart["icerik"].get("coklu"):
        return _tek_secim(kart, s, n)
    if not isinstance(s, list) or not 1 <= len(s) <= n or not all(_tamsayi(x) and 1 <= x <= n for x in s) or len(set(s)) != len(s):
        return None, "geçersiz seçim"
    return sorted(s), ""


def _secim_soz(kart):
    l = kart["icerik"]["secenekler"]
    return "Seçim: " + "; ".join('"%s"' % l[i - 1]["e"] for i in kart["yanit"]["s"])


def _secim_duz(kart):
    c = kart["icerik"]
    satir = ["Maestro soruyor: " + c["soru"]]
    for i, x in enumerate(c["secenekler"], 1):
        satir.append("%d) %s%s" % (i, x["e"], " (%s)" % x["a"] if x.get("a") else ""))
    if c.get("oner"):
        satir.append("Önerilen: %d" % c["oner"])
    if c.get("coklu"):
        satir.append("Birden çok seçilebilir.")
    return "\n".join(satir)


def _oneri_dogrula(h):
    l = h.get("cipler")
    if not isinstance(l, list) or not 1 <= len(l) <= SINIR["cip_en_cok"]:
        return None, "çip sayısı 1-%d olmalı" % SINIR["cip_en_cok"]
    gorulen = set()
    for i, x in enumerate(l, 1):
        neden = metin_denetle("çip %d" % i, x, SINIR["cip"])
        if neden:
            return None, neden
        if x.casefold() in gorulen:
            return None, "çip %d: yineleniyor" % i
        gorulen.add(x.casefold())
    bag = h.get("bag")
    if bag is not None and (not isinstance(bag, str) or not KIMLIK_RE.fullmatch(bag)):
        return None, "bağ: K-<sayı> olmalı"
    return {"cipler": list(l), "bag": bag}, ""


def _oneri_secim(kart, s):
    return _tek_secim(kart, s, len(kart["icerik"]["cipler"]))


def _oneri_soz(kart):
    return 'Öneri: "%s"' % kart["icerik"]["cipler"][kart["yanit"]["s"][0] - 1]


def _oneri_duz(kart):
    return "Öneriler: " + " · ".join(kart["icerik"]["cipler"])


GORSEL_RE = re.compile(r"gelen/[A-Za-z0-9_-][A-Za-z0-9._-]{0,119}\.(?:png|jpe?g|webp)")


def _bekle_dogrula(h):
    neden = metin_denetle("başlık", h.get("baslik"), SINIR["baslik"]) or \
        metin_denetle("not", h.get("not", ""), SINIR["not"], bos_olur=True) or \
        metin_denetle("düğme", h.get("tamam", "Tamamladım"), SINIR["tamam"])
    if neden:
        return None, neden
    adres = h.get("adres", "")
    if adres:
        neden = metin_denetle("adres", adres, SINIR["adres"])
        if neden:
            return None, neden
        try:
            u = urlsplit(adres)
        except ValueError:
            u = None
        if u is None or u.scheme != "https" or not u.hostname or "@" in u.netloc or " " in adres:
            return None, "adres: yalnız https://… olabilir"
    gorsel = h.get("gorsel", "")
    if gorsel and (not isinstance(gorsel, str) or not GORSEL_RE.fullmatch(gorsel) or ".." in gorsel):
        return None, "görsel: gelen/<ad>.png|jpg|webp olmalı"
    return {"baslik": h["baslik"], "not": h.get("not", ""), "adres": adres, "gorsel": gorsel, "tamam": h.get("tamam", "Tamamladım")}, ""


def _bekle_secim(kart, s):
    return _tek_secim(kart, s, 2)                    # 1: tamamlandı, 2: vazgeçildi


def _bekle_soz(kart):
    return '%s: "%s"' % ("Tamamlandı" if kart["yanit"]["s"][0] == 1 else "Vazgeçildi", kart["icerik"]["baslik"])


def _bekle_duz(kart):
    c = kart["icerik"]
    return "\n".join(x for x in ("Bekliyorum: " + c["baslik"], c.get("not"), c.get("adres")) if x)


tur_kaydet("secim", ("soru", "secenekler", "oner", "coklu"), _secim_dogrula, _secim_secim, _secim_soz, _secim_duz, tek_acik=True,
           metin=lambda k, i: k["icerik"]["secenekler"][i - 1]["e"])
tur_kaydet("oneri", ("cipler", "bag"), _oneri_dogrula, _oneri_secim, _oneri_soz, _oneri_duz, metin=lambda k, i: k["icerik"]["cipler"][i - 1])
tur_kaydet("bekle", ("baslik", "not", "adres", "gorsel", "tamam"), _bekle_dogrula, _bekle_secim, _bekle_soz, _bekle_duz,
           soz_gelince=False, metin=lambda k, i: k["icerik"]["tamam"] if i == 1 else BEKLE_VAZGEC)   # girdi bekler: sahibin sözüyle geçmez
ORTAK_ALANLAR = frozenset({"tur", "sure", "yerine"})


def dogrula(ham):
    """/api/kart gövdesinin "kart" nesnesi → ({"tur", "icerik", "sure", "yerine"}, "") ya da (None, neden)."""
    if not isinstance(ham, dict):
        return None, "kart nesnesi gerekli"
    tur = ham.get("tur")
    if not isinstance(tur, str) or tur not in TURLER:
        return None, "bilinmeyen kart türü: %s" % (tur if isinstance(tur, str) else "?")[:20]
    fazla = sorted(str(k) for k in set(ham) - ORTAK_ALANLAR - TURLER[tur]["alanlar"])
    if fazla:
        return None, "bilinmeyen alan: %s" % ", ".join(fazla)[:60]
    icerik, neden = TURLER[tur]["dogrula"]({k: v for k, v in ham.items() if k not in ORTAK_ALANLAR})
    if neden:
        return None, neden
    sure = ham.get("sure", SINIR["sure"])
    if not _tamsayi(sure) or not SINIR["sure_en_az"] <= sure <= SINIR["sure_en_cok"]:
        return None, "süre %d-%d sn olmalı" % (SINIR["sure_en_az"], SINIR["sure_en_cok"])
    yerine = ham.get("yerine")
    if yerine is not None and (not isinstance(yerine, str) or not KIMLIK_RE.fullmatch(yerine)):
        return None, "yerine: K-<sayı> olmalı"
    return {"tur": tur, "icerik": icerik, "sure": sure, "yerine": yerine}, ""


# ---------------------------------------------------------------------------------------------------- depo
class Depo:
    """Kartların bellekteki yetkili kaydı (tek yazar panel). Her durum değişikliği `degisen`e düşer; panel degisenleri_al ile
    alıp yayınlar (oluşturma olayı ayrıca yayınlanır). dinle(fn): kart açık durumdan çıkınca fn(kart) (3. aşama: görev bağı).
    yukle / kaydet: kalıcılık kancaları (4. aşama); bu aşamada çağrılmaz, çünkü hiçbir kart kalıcı değildir (kalici=False)."""

    def __init__(self, en_cok=None, saat=time.time, yukle=None, kaydet=None):
        self.en_cok = en_cok or SINIR["depo"]
        self.saat = saat
        self.yukle, self.kaydet = yukle, kaydet
        self.kartlar = collections.OrderedDict()   # kimlik -> kayıt (eskiden yeniye)
        self.sayac = 0
        self.acilislar = collections.deque()        # açılış anları (saat sınırı)
        self.degisen = []
        self.dinleyiciler = []

    # -- yardımcılar
    def _kapa(self, kart, durum, kapananlar):
        if kart["durum"] != "acik":
            return
        kart["durum"] = durum
        self._degisti(kart)
        kapananlar.append(kart)

    def _degisti(self, kart):
        if kart not in self.degisen:
            self.degisen.append(kart)
        if kart["durum"] != "acik":
            for fn in list(self.dinleyiciler):
                try:
                    fn(kart)
                except Exception:                    # dinleyicinin hatası depoyu bozmaz
                    pass
        if kart.get("kalici") and self.kaydet is not None:   # 4. aşama; bu aşamada kalici hep False
            self.kaydet(kart)

    def dinle(self, fn):
        self.dinleyiciler.append(fn)

    def degisenleri_al(self):
        l, self.degisen = self.degisen, []
        return l

    # -- sorgular
    def al(self, kimlik):
        return self.kartlar.get(kimlik) if isinstance(kimlik, str) else None

    def acik_mi(self, kimlik, an=None):
        """3. aşama (görev bağı): kart açık mı. `an` verilirse o kart örneği olmalı (panel yeniden başlayınca kimlikler yinelenir)."""
        k = self.al(kimlik)
        return bool(k and k["durum"] == "acik" and (an is None or (isinstance(an, str) and hmac.compare_digest(an, k["an"]))))

    @staticmethod
    def gorunum(kart):
        """Sayfaya giden hâl (WS ekart / ekart_liste): panelin iç alanları (tur_no, baglam_no, kaynak, yanıtlayanın e-postası) yok."""
        y = kart.get("yanit")
        return {"id": kart["id"], "an": kart["an"], "tur": kart["tur"], "durum": kart["durum"], "zaman": kart["zaman"], "bitis": kart["bitis"],
                "icerik": dict(kart["icerik"]), "yanit": {"s": list(y["s"]), "zaman": y["zaman"], "kaynak": y["kaynak"]} if y else None}

    def liste(self):
        return [self.gorunum(k) for k in self.kartlar.values()]

    def sinir_denetle(self, tur_no=None, simdi=None):
        """Açılış sınırları → neden ya da "". tur_no: kartın açıldığı tur (tur dışı açılışta None: yalnız saat sınırı)."""
        an = self.saat() if simdi is None else simdi
        while self.acilislar and an - self.acilislar[0] >= 3600:
            self.acilislar.popleft()
        if tur_no is not None and sum(1 for k in self.kartlar.values() if k.get("tur_no") == tur_no) >= SINIR["tur_basina"]:
            return "bu turda en çok %d kart" % SINIR["tur_basina"]
        if len(self.acilislar) >= SINIR["saat_basina"]:
            return "saatte en çok %d kart" % SINIR["saat_basina"]
        return ""

    # -- değişiklikler
    def ekle(self, tur, icerik, sure=None, yerine=None, tur_no=None, baglam_no=0, kaynak="", simdi=None):
        """Yeni kart (içerik dogrula'dan geçmiş olmalı). (kart, kapananlar): --yerine'deki kart, türün tek açık kuralıyla eski kart ve
        depo taşmasında en eski açık kart kapanır (kapatildi)."""
        an = self.saat() if simdi is None else simdi
        sure = SINIR["sure"] if sure is None else sure
        kapananlar = []
        if yerine:
            k = self.al(yerine)
            if k is not None:
                self._kapa(k, "kapatildi", kapananlar)
        if TURLER[tur]["tek_acik"]:
            for k in list(self.kartlar.values()):
                if k["tur"] == tur:
                    self._kapa(k, "kapatildi", kapananlar)
        self.sayac += 1
        kart = {"id": "%s%d" % (ONEK, self.sayac), "an": secrets.token_hex(4), "tur": tur, "durum": "acik", "zaman": int(an),
                "bitis": int(an + sure), "icerik": icerik, "yanit": None,
                "_t": an, "_bitis": an + sure, "tur_no": tur_no, "baglam_no": baglam_no, "kaynak": kaynak,
                "soz_gelince": TURLER[tur]["soz_gelince"], "kalici": False}
        self.kartlar[kart["id"]] = kart
        self.acilislar.append(an)
        while len(self.kartlar) > self.en_cok:       # önce kapanmışlar düşer; hepsi açıksa en eskisi kapanıp düşer
            at = next((x for x, k in self.kartlar.items() if k["durum"] != "acik"), next(iter(self.kartlar)))
            self._kapa(self.kartlar[at], "kapatildi", kapananlar)
            del self.kartlar[at]
        return kart, kapananlar

    def yanitla(self, kimlik, an, s, simdi=None, kaynak="konsol", kim="", kosul=None, e=None):
        """Sahibin tıklaması → (HTTP kodu, kart | None, neden). 404 kart yok; 400 `an` ya da seçim geçersiz; 409 kart artık açık değil
        (süresi tıklama anında dolduysa kart burada kapanır). kosul(kart, s) → None ya da (kod, neden): kart ve seçim geçerliyken,
        durum DEĞİŞMEDEN önce çağrılır (panel: bağlam, kuyruk); ret durumu değiştirmez. Tek kullanım: kabul edilen ilk yanıt
        durumu eşzamanlı olarak yanitlandi yapar; ikincisi 409 alır. e: sayfanın gösterdiği metinler (s ile aynı sırada; ZORUNLU, yoksa
        400): kayıttaki metinle birebir değilse 409 ve neden UYUSMUYOR, kart açık kalır. Söz yine kayıttaki metinden kurulur."""
        kart = self.al(kimlik)
        if kart is None:
            return 404, None, "kart yok"
        if not isinstance(an, str) or not hmac.compare_digest(an.encode("utf-8", "replace"), kart["an"].encode()):
            return 400, kart, "kart belirteci geçersiz"
        zaman = self.saat() if simdi is None else simdi
        if kart["durum"] == "acik" and zaman >= kart["_bitis"]:
            self._kapa(kart, "sure_doldu", [])
        if kart["durum"] != "acik":
            return 409, kart, "kart artık açık değil (%s)" % DURUM_YAZI.get(kart["durum"], kart["durum"])
        secim, neden = TURLER[kart["tur"]]["secim"](kart, s)
        if neden:
            return 400, kart, neden
        if not isinstance(e, list) or len(e) != len(s) or not all(isinstance(x, str) for x in e):
            return 400, kart, "görünen metin (e) gerekli: seçilenlerin metinleri, s ile aynı sırada"
        metin = TURLER[kart["tur"]].get("metin")
        if metin is None or [metin(kart, i) for i in s] != e:
            return 409, kart, UYUSMUYOR
        if kosul is not None:
            r = kosul(kart, secim)
            if r:
                return r[0], kart, r[1]
        kart["durum"] = "yanitlandi"
        kart["yanit"] = {"s": secim, "zaman": int(zaman), "kaynak": str(kaynak or ""), "kim": str(kim or "")}
        self._degisti(kart)
        return 200, kart, ""

    def gecir(self, alindi):
        """Sahibin Claude'a giden sözü (alınma anı `alindi`): o sözden ÖNCE açılmış, sözle geçen (soz_gelince) açık kartlar geçer."""
        kapananlar = []
        for k in list(self.kartlar.values()):
            if k["soz_gelince"] and k["_t"] < alindi:
                self._kapa(k, "gecti", kapananlar)
        return kapananlar

    def kapat(self, kimlik=None, hepsi=False, neden="kapatildi"):
        kapananlar = []
        for k in (list(self.kartlar.values()) if hepsi else [self.al(kimlik)]):
            if k is not None:
                self._kapa(k, neden, kapananlar)
        return kapananlar

    def sure_denetle(self, simdi=None):
        an = self.saat() if simdi is None else simdi
        kapananlar = []
        for k in list(self.kartlar.values()):
            if an >= k["_bitis"]:
                self._kapa(k, "sure_doldu", kapananlar)
        return kapananlar

    def baglam_degisti(self):
        """Claude bağlamı değişti (taze açılış, sıfırlama): açık kartlar o bağlamla birlikte kapanır."""
        return self.kapat(hepsi=True, neden="oturum")

    def geri_ac(self, kartlar, simdi=None):
        """Sözle "geçti" olan kartlar, o söz Claude'a hiç gitmediyse (Durdur, 2026-12-14) açık durumuna döner: söz yokmuş gibi. Yalnız
        hâlâ "geçti" olan, depoda duran ve süresi dolmamış kart döner. Dönenlerin listesi."""
        an = self.saat() if simdi is None else simdi
        donen = []
        for k in kartlar or []:
            if k.get("durum") == "gecti" and self.kartlar.get(k.get("id")) is k and an < k["_bitis"]:
                k["durum"] = "acik"
                self._degisti(k)
                donen.append(k)
        return donen

    def soz_iptal(self, kimlik):
        """Yanıtlanmış kartın sözü sıradayken iptal edildi (2026-12-14): kart `iptal` olur (seçim görünür kalır; yeniden açılmaz,
        "Yanıtlandı" görünüp sözsüz kalmaz). Yalnız yanitlandi durumundaki kart; değiştiyse kart, değilse None."""
        k = self.al(kimlik)
        if k is None or k["durum"] != "yanitlandi":
            return None
        k["durum"] = "iptal"
        self._degisti(k)
        return k


# ---------------------------------------------------------------------------------------------------- söz ve düz metin
def etiket(kart):
    return "[kart %s]" % kart["id"]


def soz_metni(kart):
    """Yanıtlanmış kartın sözü (etiketsiz; etiketi panel `bas`a koyar). Metin kayıttan kurulur, istemciden gelmez."""
    return TURLER[kart["tur"]]["soz"](kart)


def etiketli_soz(kart, sesli=False):
    """Claude'a giden içeriğin birebir hâli (sınama ve belge için; panelde Oturum.gonder aynısını kurar)."""
    return ("[sesli]" if sesli else "") + etiket(kart) + " " + soz_metni(kart)


def duz_metin(kart):
    return TURLER[kart["tur"]]["duz"](kart)


def kisa(kart):
    """`maestro-kart liste` satırı için."""
    c = kart["icerik"]
    baslik = c.get("soru") or c.get("baslik") or " · ".join(c.get("cipler") or [])
    if kart["tur"] == "taslak":                     # 2D: taslağın kimliği (konu dış yazışmadan gelebilir; listeye girmez)
        baslik = "taslak " + str(c.get("tid") or "")
    return {"id": kart["id"], "tur": kart["tur"], "durum": kart["durum"], "baslik": baslik[:60] + ("…" if len(baslik) > 60 else "")}


# ---------------------------------------------------------------------------------------------------- etiket nötrleme
# Panelin ayırdığı etiket önekleri (küçük harf; 3. aşama "görev", "gorev" ekler). Eşleşme önekin karşılaştırma hâlinden yapılır
# (_katla): büyük / küçük harf, Türkçe harfler (ö → o), tam genişlikli ve matematiksel biçimler (NFKD), ayrılmış öneklerin harflerine
# sık benzeyenler (Kiril, Yunan, küçük büyük harf, kancalı k), görünmez karakterler (sıfır genişlik, çift yön, birleşen işaret,
# denetim, boş görünen harfler) önemsizdir. Ayraçlar Unicode kategorisinden türer: açılış Ps ve Pi (ve EK_ACILIS), kapanış Pe ve Pf
# (ve EK_KAPANIS). Açılış ayracından hemen sonra (araya yalnız boşluk) önek gelir ve önek bir sözcük olarak biterse ("[kartlar]"
# değil) ya da ardından kimlik gelirse ("[kartK-1]") etiket biçimidir: açılış ayracı "(" olur, aynı satırdaki ilk kapanış ayracı
# (arada başka ayraç yoksa) ")" olur. Kapanış yoksa yalnız açılış.
ETIKET_ONEKLERI = {"kart", "görev", "gorev"}       # 3. aşama (görev defteri, 2026-12-14): görev / gorev eklendi
EK_ACILIS = "<\u23a1\u23a2\u23a3\u23a7\u23a8\u23a9\u231c\u231e"          # ayraç parçası ve köşe simgeleri (Sm / So), küçüktür
EK_KAPANIS = ">\u23a4\u23a5\u23a6\u23ab\u23ac\u23ad\u231d\u231f"
_ASCII_ACILIS = "[({<"
_BENZER = {}
for _hedef, _kaynaklar in (("k", "кКκΚĸᴋⱪⱩƙƘⲕꝁꝃꞣ"), ("a", "аАαΑɑᴀ⍺ꭤⱥ"), ("t", "тТτΤᴛƭŧⱦ"), ("g", "ɡցɢɠǥꞡ"), ("o", "оОοΟᴏøɵꝋ"),
                           ("e", "еЕεΕᴇɇɛ"), ("v", "νѵᴠʋⱱⱴ"), ("r", "ʀгᴦꭇꭈɼɍɽ"), ("i", "ıІіΙι")):   # 3. aşama: çizgili / kancalı benzerler
    for _c in _kaynaklar:
        _BENZER[_c] = _hedef
_GORUNMEZ_KAT = frozenset({"Mn", "Me", "Cf", "Cc", "Co", "Cn", "Cs"})
_GORUNMEZ = frozenset("ᅟᅠㅤﾠ⠀")          # harf ya da simge sayılan boş görünenler
_SATIR = frozenset("\n\r\x0b\x0c\x85\u2028\u2029")
_DESEN_BELLEK = {}


def _ayrac(c):
    """Tek karakter açılış ayracıysa "[", kapanışsa "]", değilse ""."""
    k = unicodedata.category(c)
    if k in ("Ps", "Pi") or c in EK_ACILIS:
        return "["
    if k in ("Pe", "Pf") or c in EK_KAPANIS:
        return "]"
    return ""


@functools.lru_cache(maxsize=8192)
def _katla(c):
    """Tek karakterin karşılaştırma hâli ("" görünmez; birden çok karakter olabilir)."""
    b = _BENZER.get(c)
    if b is not None:
        return b
    if c in _SATIR:
        return "\n"
    if c < "\x80":
        return " " if c.isspace() else (_ayrac(c) or c.lower()) if c.isprintable() else ""
    if c.isspace():
        return " "
    if c in _GORUNMEZ:
        return ""
    a = _ayrac(c)
    if a:
        return a
    d = "".join(x for x in unicodedata.normalize("NFKD", c) if unicodedata.category(x) not in _GORUNMEZ_KAT).lower()
    return "".join(_BENZER.get(x) or _ayrac(x) or x for x in d)


def katla_metin(s):
    return "".join(_katla(c) for c in str(s or ""))


def _aday(s):
    """Hızlı yol: yalnız ASCII ve ASCII açılış ayracı yoksa etiket biçimi olamaz (ASCII dışı her metin tam denetlenir)."""
    return not s.isascii() or any(x in s for x in _ASCII_ACILIS)


def _desen(onekler=None):
    kume = frozenset(katla_metin(o) for o in (ETIKET_ONEKLERI if onekler is None else onekler) if katla_metin(o))
    d = _DESEN_BELLEK.get(kume)
    if d is None:
        alt = "|".join(re.escape(o) for o in sorted(kume, key=len, reverse=True)) or r"(?!)"
        d = _DESEN_BELLEK[kume] = re.compile(
            r"\[\s*(?:%s)(?:(?![^\W\d_])|(?=[^\W\d_] *[-\u2010-\u2015\u2212_]? *\d))[^\n\[\]]*(?P<kapa>\])?" % alt)
    return d


def isaret_notrle(metin, onekler=None):
    """Panelin ayırdığı etiket biçimleri metnin HER yerinde parantezli düz metne çevrilir; geri kalan her karakter aynen kalır."""
    s = metin if isinstance(metin, str) else str(metin or "")
    if not _aday(s):
        return s
    parca = [_katla(c) for c in s]
    yer = None if all(len(p) == 1 for p in parca) else [i for i, p in enumerate(parca) for _ in p]
    degis = {}
    for m in _desen(onekler).finditer("".join(parca)):
        degis[m.start() if yer is None else yer[m.start()]] = "("
        if m.group("kapa"):
            degis[m.start("kapa") if yer is None else yer[m.start("kapa")]] = ")"
    if not degis:
        return s
    l = list(s)
    for i, c in degis.items():
        l[i] = c
    return "".join(l)


ETIKET_ICI_RE = re.compile(r'[^\[\]\n"\\]{1,80}')


def etiket_gecerli(e):
    """Panelin kendi kurduğu etiket mi: "[<ayrılmış önek> <içerik>]" tek satır, ayraçsız içerik (Oturum.gonder bunu `bas`a koyar)."""
    if not isinstance(e, str) or len(e) < 4 or e[0] != "[" or e[-1] != "]":
        return False
    ic = e[1:-1]
    onek = ic.split(" ", 1)[0]
    return onek in ETIKET_ONEKLERI and ic.startswith(onek + " ") and bool(ETIKET_ICI_RE.fullmatch(ic)) and ic == ic.strip()


# ---------------------------------------------------------------------------------------------------- taslak kartı (2D)
# E-posta taslağı kartı: `maestro-mail taslak` ile hazırlanmış, panelde önizlemesi açık (POSTA[tid], durum "bekliyor") taslağı sohbette
# gösterir. Maestro yalnız taslak kimliğini, isteğe bağlı gerekçe, kaynak ve en çok 3 çip verir. Alıcı, konu, kısa gövde, uyarı sayısı
# ve durum panelin POSTA kaydından gelir (iç yardımcının Graph'tan hesapladığı önizleme; modelin metni değil): dogrula bu alanları
# bilinmeyen alan diye reddeder, panel taslak_icerik ile doldurur. Kartta gönderen düğme yoktur: gönderim yalnız posta penceresindeki
# iki aşamalı Gönder. Kart sahibin sözüyle geçmez (soz_gelince=False); ömrü taslağa bağlıdır: panel posta_ac / posta_durum sonunda
# taslak_esitle'yi çağırır (içerik güncellenir; gönderilen, vazgeçilen ya da önizlemesi düşen taslağın kartı kapanır; sürüm artınca
# yanıtlanmış kart yeniden açılır, çipler yeniden kurulur). Çip tıklaması: [kart K-16] Öneri: "Kısalt" (taslak t_0123456789).
TASLAK_TID_RE = re.compile(r"t_[0-9a-f]{10}")
TASLAK_KAYNAK_RE = re.compile(r"artefakt:a_[0-9a-f]{16}")
TASLAK_CIPLER = ("Kısalt", "Üslubuma uyarla")      # panelin varsayılan çipleri (model bunlar için token harcamaz)
TASLAK_BITTI = frozenset({"gonderildi", "vazgecildi", "kapandi"})   # taslağın sonu: açık kart kapanır (kapandi: önizleme panelden düştü)
SINIR.update({"taslak_cip_en_cok": 3, "taslak_alici": 10, "taslak_konu": 300, "taslak_govde": 600})


def _taslak_dogrula(h):
    tid = h.get("tid")
    if not isinstance(tid, str) or not TASLAK_TID_RE.fullmatch(tid):
        return None, "taslak kimliği: t_<10 onaltılı> olmalı"
    neden = metin_denetle("gerekçe", h.get("gerekce", ""), SINIR["gerekce"], bos_olur=True)
    if neden:
        return None, neden
    kaynak = h.get("kaynak", "")
    if kaynak:
        neden = metin_denetle("kaynak", kaynak, SINIR["adres"])
        if neden:
            return None, neden
        if not TASLAK_KAYNAK_RE.fullmatch(kaynak):
            try:
                u = urlsplit(kaynak)
            except ValueError:
                u = None
            if u is None or u.scheme != "https" or not u.hostname or "@" in u.netloc or " " in kaynak:
                return None, "kaynak: yalnız https://… ya da artefakt:a_<16 onaltılı> olabilir"
    l = h.get("cipler", [])
    if not isinstance(l, list) or len(l) > SINIR["taslak_cip_en_cok"]:
        return None, "çip sayısı en çok %d olmalı (varsayılanlar ayrıca: %s)" % (SINIR["taslak_cip_en_cok"], ", ".join(TASLAK_CIPLER))
    gorulen = {x.casefold() for x in TASLAK_CIPLER}
    for i, x in enumerate(l, 1):
        neden = metin_denetle("çip %d" % i, x, SINIR["cip"])
        if neden:
            return None, neden
        if x.casefold() in gorulen:
            return None, "çip %d: yineleniyor (varsayılanlar zaten var: %s)" % (i, ", ".join(TASLAK_CIPLER))
        gorulen.add(x.casefold())
    return {"tid": tid, "gerekce": h.get("gerekce", ""), "kaynak": kaynak, "cipler": list(TASLAK_CIPLER) + list(l)}, ""


def _taslak_secim(kart, s):
    c = kart["icerik"]
    if c.get("posta_durum") != "bekliyor":            # gönderiliyor, hata, belirsiz…: öneri sözü gitmez (kart açık kalır)
        return None, "taslak şu an düzenlenemez (%s)" % c.get("posta_durum")
    return _tek_secim(kart, s, len(c["cipler"]))


def _taslak_soz(kart):
    c = kart["icerik"]
    return 'Öneri: "%s" (taslak %s)' % (c["cipler"][kart["yanit"]["s"][0] - 1], c["tid"])


def _taslak_duz(kart):
    c = kart["icerik"]
    satir = ["E-posta taslağı: " + (c.get("konu") or "(konu yok)")]
    if c.get("kime"):
        satir.append("Kime: " + ", ".join(c["kime"]))
    if c.get("gerekce"):
        satir.append(c["gerekce"])
    satir.append("Öneriler: " + " · ".join(c["cipler"]))
    return "\n".join(satir)


tur_kaydet("taslak", ("tid", "gerekce", "kaynak", "cipler"), _taslak_dogrula, _taslak_secim, _taslak_soz, _taslak_duz, soz_gelince=False,
           metin=lambda k, i: k["icerik"]["cipler"][i - 1])   # görünen metin: istemcinin gorunenler(k) ile aynı liste (hazır + ek çipler)


def _metin_listesi(x, en):
    return [str(a) for a in (x if isinstance(x, list) else []) if isinstance(a, str)][:en]


def taslak_posta_alanlari(p):
    """Panelin POSTA kaydından kartın gösterdiği alanlar (yalnız bunlar; HTML ve özet karta girmez)."""
    n = SINIR["taslak_alici"]
    sayi = sum(len(p.get(a) or []) if isinstance(p.get(a), list) else 0 for a in ("kime", "bilgi", "gizli"))
    uyari, surum = p.get("uyari_sayisi"), p.get("surum")
    return {"konu": str(p.get("konu") or "")[:SINIR["taslak_konu"]], "kime": _metin_listesi(p.get("kime"), n),
            "bilgi": _metin_listesi(p.get("bilgi"), n), "alici_sayisi": sayi, "govde_kisa": str(p.get("govde_kisa") or "")[:SINIR["taslak_govde"]],
            "uyari_sayisi": uyari if _tamsayi(uyari) else 0, "posta_durum": str(p.get("durum") or ""), "surum": surum if _tamsayi(surum) else 0}


def taslak_icerik(ic, p):
    """Kart açılırken: dogrula'dan geçmiş model alanları + panelin POSTA[tid] kaydı → (içerik, "") ya da (None, neden). Önizlemesi
    olmayan ya da "bekliyor" durumunda olmayan taslağa kart açılmaz."""
    tid = ic["tid"]
    if not isinstance(p, dict):
        return None, "taslak açık değil: %s önizlemede yok (gerekirse maestro-mail onizle %s --yayinla)" % (tid, tid)
    if p.get("durum") != "bekliyor":
        return None, "taslak açık değil: %s (%s)" % (tid, p.get("durum"))
    return dict(ic, **taslak_posta_alanlari(p)), ""


def taslak_karti(depo, tid):
    """Aynı taslağın en yeni açık kartı (yeni kart onun yerine açılır: --yerine verilmediyse) ya da None."""
    for k in reversed(list(depo.kartlar.values())):
        if k["tur"] == "taslak" and k["durum"] == "acik" and k["icerik"].get("tid") == tid:
            return k["id"]
    return None


def _yayina(depo, kart):
    """Yalnız içerik değişti (durum aynı): yayınlanır; kapanış dinleyicileri yeniden çağrılmaz."""
    if kart not in depo.degisen:
        depo.degisen.append(kart)


def taslak_esitle(depo, posta, simdi=None):
    """Taslak kartlarını panelin POSTA kaydıyla eşitler (panel: posta_ac ve posta_durum sonunda). Her taslağın yalnız en yeni kartı
    izlenir; açık ya da yanıtlanmış kartın içeriği kayıtla aynı yapılır. Taslak gönderildi / vazgeçildi ya da önizlemesi panelden
    düştüyse (posta_durum "kapandi") açık kart kapanır (kapatildi). Sürüm artınca (revize, yeni önizleme) yanıtlanmış kart yeniden
    açılır: çipler yeniden tıklanabilir, süresi kartın kendi süresi kadar uzar. Değişen kartlar depo.degisen'e düşer; listesi döner."""
    son = {}
    for k in depo.kartlar.values():
        if k["tur"] == "taslak":
            son[k["icerik"].get("tid")] = k
    degisen = []
    for kart in son.values():
        if kart["durum"] not in ("acik", "yanitlandi"):
            continue
        c = kart["icerik"]
        p = posta.get(c["tid"])
        yeni = dict(c, **taslak_posta_alanlari(p)) if isinstance(p, dict) else dict(c, posta_durum="kapandi")
        if yeni == c:
            continue
        kart["icerik"] = yeni
        degisen.append(kart)
        if yeni["posta_durum"] in TASLAK_BITTI:
            if kart["durum"] == "acik":
                depo._kapa(kart, "kapatildi", [])
            else:
                _yayina(depo, kart)
        elif kart["durum"] == "yanitlandi" and yeni["posta_durum"] == "bekliyor" and yeni["surum"] != c.get("surum"):
            an = depo.saat() if simdi is None else simdi
            kart.update(durum="acik", yanit=None, _bitis=max(kart["_bitis"], an + max(SINIR["sure_en_az"], kart["bitis"] - kart["zaman"])))
            kart["bitis"] = int(kart["_bitis"])
            _yayina(depo, kart)
        else:
            _yayina(depo, kart)
    return degisen
