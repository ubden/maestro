# -*- coding: utf-8 -*-
"""Yerel hızlı yol (2026-12-01; emsal: Home Assistant'ın önce yerel cümle eşleştirmesi): sık ve kısa komutlar Claude'a
gitmeden, deterministik bir eşleyiciyle tanınır ve panel tarafından doğrudan yürütülür. Eşleşmeyen her söz bugünkü gibi
Claude'a gider. KURAL: belirsizlikte eşleştirme (yanlış pozitif yanlış negatiften pahalıdır): kalıplar tam eşleşmedir,
cümlenin içinde geçmesi yetmez; yürütücü de belirsizlikte (ör. iki zamanlayıcıdan hangisi) sözü Claude'a devreder.

Düzleme masa.py ile aynıdır (masa.soz_duzle, masa.HITAPLAR, masa.NEZAKET, masa.DOLGULAR, masa.EYLEM_KUYRUKLARI):
baştaki/sondaki hitap ("Maestro", "Sensei"), nezaket ("lütfen") ve dolgu ("tamam", "hadi") atılır, sondaki rica eki
("kurar mısın") yalın emre indirilir. Kalıplar düzlenmiş (Türkçe harfleri ASCII'ye indirilmiş) metin üzerindedir; etiket gibi
metne geri dönen parçalar özgün harfleriyle (ç, ğ, ı…) alınır. Örnekler ve sınama: sunucu/posta/hizli_ornekleri.json,
test_hizli.py.

Niyetler (yalnız kartsız izin listesindeki işler): zaman_kur, alarm_kur, zaman_iptal, zaman_kalan, zaman_sustur (SENSEI),
tv_guc, tv_ses, tv_ac, tv_durum (televizyon), pc_ses, pc_medya, pc_kilitle (Ana PC), rutin (~/maestro/rutinler tetikleri),
ses_ucu ("televizyona geç" / "buraya dön"; 2026-12-02, tek etkin ses ucu: ses_ucu.py), tv_goster ("bunu televizyonda
göster"), grafana_pano (Grafana panosu televizyonda: aç, döndür, kapat, liste; TV ikinci aşama), kamera (televizyonun
kamerası: anlık görüntü, canlı görüntü, kapatma; TV ikinci aşama), nobet (nöbet kipi: aç, kapat, durum, kayıtlar; TV ikinci
aşama), gosterim_kapat (televizyondaki gösterimi kapatır; yalın "kapat" ve "tamam" yalnız televizyonda gösterim varken ve
soru beklenmiyorken: karar panelde, değilse söz Claude'a gider).
"""
import re
import time
import unicodedata

import masa

AYAR = "MAESTRO_HIZLI_YOL"

# ---------------------------------------------------------------------------------------------------- düzleme
_SENSEI_HITAP = tuple(masa.HITAP_SOZLERI["sensei"])
_KENARLAR = (tuple(masa.HITAPLAR) + _SENSEI_HITAP, tuple(masa.NEZAKET), tuple(masa.DOLGULAR))

# Sondaki rica biçimi → yalın emir (düzlenmiş). masa.EYLEM_KUYRUKLARI'na ek: hızlı yolun fiilleri.
_RICA_KOK = {
    "kurar": "kur", "kurabilir": "kur", "sayar": "say", "sayabilir": "say", "baslatir": "baslat", "baslatabilir": "baslat",
    "ayarlar": "ayarla", "ayarlayabilir": "ayarla", "uyutur": "uyut", "uyutabilir": "uyut", "uyandirir": "uyandir",
    "uyandirabilir": "uyandir", "kapatir": "kapat", "kapatabilir": "kapat", "acar": "ac", "acabilir": "ac", "kisar": "kis",
    "kisabilir": "kis", "kilitler": "kilitle", "kilitleyebilir": "kilitle", "durdurur": "durdur", "durdurabilir": "durdur",
    "duraklatir": "duraklat", "duraklatabilir": "duraklat", "susturur": "sustur", "susturabilir": "sustur", "eder": "et",
    "edebilir": "et", "yapar": "yap", "yapabilir": "yap", "alir": "al", "alabilir": "al", "gecer": "gec",
    "gecebilir": "gec", "calistirir": "calistir", "calistirabilir": "calistir", "artirir": "artir", "azaltir": "azalt",
    "yukseltir": "yukselt", "dusurur": "dusur", "getirir": "getir", "soyler": "soyle", "soyleyebilir": "soyle",
    "ettirir": "ettir", "oynatir": "oynat",
    # 2026-12-02: ses ucu ve televizyonda gösterim
    "doner": "don", "donebilir": "don", "cikar": "cik", "cikabilir": "cik", "konusur": "konus", "konusabilir": "konus",
    "gelir": "gel", "gelebilir": "gel", "gosterir": "goster", "gosterebilir": "goster", "yansitir": "yansit",
    "yansitabilir": "yansit", "gonderir": "gonder", "gonderebilir": "gonder",
    # 2026-12-02 akşam: ses ucunun eş anlamlı fiilleri
    "gider": "git", "gidebilir": "git", "tasinir": "tasin", "tasinabilir": "tasin", "aktarir": "aktar",
    "aktarabilir": "aktar", "ayrilir": "ayril", "ayrilabilir": "ayril", "ceker": "cek", "cekebilir": "cek",
    "verebilir": "ver", "tasir": "tasi", "tasiyabilir": "tasi", "yonlendirir": "yonlendir", "yonlendirebilir": "yonlendir",
    # TV ikinci aşama (2026-12-02): kamera ve nöbet kipi
    "bakar": "bak", "bakabilir": "bak", "birakir": "birak", "birakabilir": "birak", "korur": "koru", "koruyabilir": "koru",
    "izletir": "izlet", "izletebilir": "izlet"}
_RICA_SORU = ("misin", "misiniz", "musun", "musunuz")
_EMIR_FIIL = frozenset(_RICA_KOK.values()) | {"uyandir", "kilitle", "sil", "goster"}


def _kenar_index(n, bas, bit, aday_gruplari, bastan):
    """[bas, bit) aralığının bir ucundan her gruptan en çok bir aday atar (komut_duzle kuralı)."""
    kalan = list(aday_gruplari)
    degisti = True
    while degisti and kalan:
        degisti = False
        for grup in list(kalan):
            for a in sorted(grup, key=lambda x: -len(x.split())):
                p = a.split()
                k = len(p)
                if bit - bas > k and (n[bas:bas + k] if bastan else n[bit - k:bit]) == p:
                    # hitap sözcüğünü ek izliyorsa ("sensei ye söyle") hitap değil: atılmaz
                    if bastan and grup is aday_gruplari[0] and n[bas + k] in masa._HITAP_EKLERI:
                        continue
                    if bastan:
                        bas += k
                    else:
                        bit -= k
                    kalan.remove(grup)
                    degisti = True
                    break
            if degisti:
                break
    return bas, bit


def duzle(metin):
    """Söz → (düzlenmiş sözcükler, özgün sözcükler). İkisi sözcük sözcük hizalıdır (Türkçe harf ↔ ASCII)."""
    s = unicodedata.normalize("NFC", str(metin if metin is not None else ""))
    s = s.replace("I", "ı").replace("İ", "i").lower().replace("̇", "")
    s = "".join(c if c.isalnum() else " " for c in s)
    oz = s.split()
    n = [w.translate(masa._TR_ASCII) for w in oz]
    if not n:
        return [], []
    bas, bit = 0, len(n)
    bas, bit = _kenar_index(n, bas, bit, _KENARLAR, True)
    bas, bit = _kenar_index(n, bas, bit, _KENARLAR, False)
    n, oz = n[bas:bit], oz[bas:bit]
    # rica eki: masa'nın kuyrukları, sonra hızlı yolunkiler ("X misin", "Xsana", "Xin")
    for kalip, yalin in masa.EYLEM_KUYRUKLARI:
        p = kalip.split()
        if len(n) > len(p) and n[-len(p):] == p:
            n, oz = n[:-len(p)] + [yalin], oz[:-len(p)] + [yalin]
            return n, oz
    if len(n) >= 2 and n[-1] in _RICA_SORU and n[-2] in _RICA_KOK:
        y = _RICA_KOK[n[-2]]
        return n[:-2] + [y], oz[:-2] + [y]
    if n:
        son = n[-1]
        for ek in ("sana", "sene", "yin", "yun", "in", "un", "iver"):
            if son.endswith(ek) and son[:-len(ek)] in _EMIR_FIIL and len(son) > len(ek) + 1:
                y = son[:-len(ek)]
                return n[:-1] + [y], oz[:-1] + [y]
    return n, oz


def _ozgun(m, grup, n, oz):
    """Düzlenmiş metindeki grup → özgün harfli karşılığı (sözcük hizasıyla)."""
    if m.group(grup) is None:
        return ""
    bas = m.string[:m.start(grup)].count(" ")
    adet = m.group(grup).count(" ") + 1
    return " ".join(oz[bas:bas + adet])


# ---------------------------------------------------------------------------------------------------- kalıp parçaları
_SAYI_SOZ = r"(?:bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi|otuz|kirk|elli|altmis|doksan)"
_SAYI = r"(?:\d{1,3}|%s(?: (?:bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz))?|yarim|ceyrek)" % _SAYI_SOZ
_BIRIM = r"(?:saniye|sn|dakika|dakka|dk|saat)(?:lik|luk|ya|a|e|ye)?"
SURE = r"%s(?: bucuk)? %s(?: %s %s)?" % (_SAYI, _BIRIM, _SAYI, _BIRIM)
_ETIKET = r"(?:(?P<etiket>[a-z0-9]+(?: [a-z0-9]+){0,2}) icin )?"
_SAYAC = r"(?:zamanlayici|zamanlayicisi|sayac|geri sayim)"

_SAAT_KELIME = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
                "on bir": 11, "on iki": 12}
_SAAT_DE = {"birde": 1, "ikide": 2, "ucte": 3, "dortte": 4, "beste": 5, "altida": 6, "yedide": 7, "sekizde": 8,
            "dokuzda": 9, "onda": 10, "on birde": 11, "on ikide": 12}
SAAT = r"(?:\d{1,2}(?: \d{2})?(?: (?:de|da|te|ta))?|(?:on )?(?:birde|ikide)|ucte|dortte|beste|altida|yedide|sekizde|dokuzda|onda|%s bucukta)" % (
    r"(?:on bir|on iki|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on)")
_NITELIK = r"(?:(?P<nit>sabah|aksam|gece|ogleden sonra|ogle) )?"

_TV_BELIRTME = r"(?:televizyonu|tv yi|tvyi|tiviyi|teveyi)"
_TV_TAMLAYAN = r"(?:televizyonun|tv nin|tvnin|tivinin)"
_TV_BULUNMA = r"(?:televizyonda|tv de|tvde|tivide)"
_TV_YONELME = r"(?:televizyona|tv ye|tvye|tiviye|teveye)"
# "bunları / hepsini televizyonda göster" (2026-12-02 gece): açık pencerelerin tamamı
_HEPSI = r"(?:bunlari|bunlarin hepsini|hepsini|hepsini birden|hepsi|tumunu|tumunu birden|pencereleri|butun pencereleri|tum pencereleri|acik pencereleri)"
_TV_AYRILMA = r"(?:televizyondan|tv den|tvden|tividen)"
UYGULAMALAR = {"netflix": "netflix", "youtube": "youtube", "prime video": "prime", "prime": "prime", "amazon prime": "prime",
               "disney": "disney", "disney plus": "disney", "disney arti": "disney", "spotify": "spotify", "twitch": "twitch",
               "kodi": "kodi", "plex": "plex"}
UYGULAMA_AD = {"netflix": "Netflix", "youtube": "YouTube", "prime": "Prime Video", "disney": "Disney+", "spotify": "Spotify",
               "twitch": "Twitch", "kodi": "Kodi", "plex": "Plex"}
_UYG = "(?P<app>%s)" % "|".join(sorted(UYGULAMALAR, key=len, reverse=True))
_UYG_EK = r"(?: (?:i|u|yi|yu|ni|nu))?"
_PC_TAMLAYAN = r"(?P<cihaz>bilgisayarin|pc nin|pcnin|ana pc nin)"
_YUZDE = r"(?:yuzde )?(?P<n>\d{1,3})(?: (?:e|a|ye|ya|e kadar))?"
_SES_ARTIR = {"ac": "ac", "artir": "ac", "yukselt": "ac", "kis": "kis", "azalt": "kis", "dusur": "kis"}


def _k(desen):
    return re.compile(desen)


# Grafana panoları televizyonda (TV ikinci aşama, 2026-12-02): "NOC panosunu televizyonda aç", "özet panoyu göster", "topoloji
# panosunu aç", "panoları sırayla döndür", "panoyu kapat". Pano adı tv_pano.pano_bul ile çözülür; çözülemezse söz Claude'a gider
# (maestro-tv-pano liste). Nesnesi "pano/ekran" olmayan söz eşleşmez.
_TV_YER = r"(?:%s|%s|televizyondaki|tv deki|tvdeki)" % (_TV_BULUNMA, _TV_YONELME)
_PANO_AD = r"(?P<ad>[a-z0-9]+(?: [a-z0-9]+){0,2})"
_PANO_FIIL = r"(?:ac|goster|getir|yansit|cek|gonder)"
PANO_KALIPLARI = [
    ("grafana_pano", {"islem": "dondur"}, _k(r"(?:%s )?(?:grafana )?(?:panolari|butun panolari|tum panolari|grafana panolarini)(?: %s)? (?:sirayla|tek tek|donusumlu|sirasiyla) (?:dondur|goster|gez|ac|oynat)" % (_TV_YER, _TV_YER))),
    ("grafana_pano", {"islem": "dondur"}, _k(r"(?:%s )?(?:grafana )?(?:panolari|butun panolari|tum panolari|grafana panolarini)(?: %s)? dondur" % (_TV_YER, _TV_YER))),
    ("grafana_pano", {"islem": "kapat"}, _k(r"(?:%s )?(?:grafana |grafanadaki )?(?:panoyu|grafanayi|grafana panosunu|panolari)(?: %s)? (?:kapat|kaldir|gizle)" % (_TV_YER, _TV_YER))),
    ("grafana_pano", {"islem": "liste"}, _k(r"(?:hangi (?:grafana )?panolar(?: var)?|(?:grafana )?panolari (?:listele|say|soyle|sirala)|hangi panolari (?:acabilirsin|gosterebilirsin|acabiliyorsun))")),
    ("grafana_pano", {"islem": "ac", "ad": ""}, _k(r"(?:%s )?grafanayi(?: %s)? %s" % (_TV_YER, _TV_YER, _PANO_FIIL))),
    ("grafana_pano", {"islem": "ac"}, _k(r"(?:%s )?(?:grafana(?:daki|dan)? )?%s (?:panosunu|panoyu|ekranini)(?: %s)? %s" % (_TV_YER, _PANO_AD, _TV_YER, _PANO_FIIL))),
]

# Televizyonun kamerası (TV ikinci aşama, 2026-12-02): anlık görüntü ("salona bak", "televizyon kamerasından fotoğraf çek",
# "kameradan görüntü al"), canlı görüntü ("salon kamerasını aç", "canlı göster") ve kapatma ("kamerayı kapat"). Kaynak
# (kamera/salon) anılmadan "fotoğraf çek" eşleşmez (telefon, ekran görüntüsü olabilir): söz Claude'a gider.
_KAMERA_KAYNAK = r"(?:televizyon kamerasindan|televizyonun kamerasindan|tv kamerasindan|salon kamerasindan|kameradan|salondan)"
_KAMERA_NESNE = r"(?:televizyon kamerasini|televizyonun kamerasini|tv kamerasini|salon kamerasini|salonun kamerasini|kamerayi)"
_GORUNTU = r"(?:fotograf|foto|goruntu|kare|resim|anlik goruntu|fotografini|goruntusunu|resmini|fotografi|goruntusu)"
KAMERA_KALIPLARI = [
    ("kamera", {"islem": "kapat"}, _k(r"(?:%s|canli kamerayi|canli yayini|canli goruntuyu|canli izlemeyi|canli yayin|canli goruntu)(?: %s)? (?:kapat|durdur|kes|bitir|sonlandir)" % (_KAMERA_NESNE, r"(?:artik|hemen)"))),
    ("kamera", {"islem": "goruntu"}, _k(r"salona (?:bak|bir bak|goz at|bir goz at)")),
    ("kamera", {"islem": "goruntu"}, _k(r"salonu (?:bir )?(?:goster|goster bana)")),     # 2026-12-06: Pi kamerası; "salonu göster"
    ("kamera", {"islem": "goruntu"}, _k(r"%s (?:bir )?%s (?:cek|al|getir|goster|ver)" % (_KAMERA_KAYNAK, _GORUNTU))),
    ("kamera", {"islem": "goruntu"}, _k(r"(?:salonun|salonda|salondan) (?:bir )?%s (?:cek|al|getir|goster)" % _GORUNTU)),
    ("kamera", {"islem": "goruntu"}, _k(r"(?:kameraya|salon kamerasina|televizyon kamerasina) (?:bak|bir bak|goz at)")),
    ("kamera", {"islem": "canli"}, _k(r"%s(?: canli)? (?:ac|goster|baslat|izlet|calistir)" % _KAMERA_NESNE)),
    ("kamera", {"islem": "canli"}, _k(r"(?:salonu|salonu bana|%s) canli (?:goster|izlet|ac|yayinla|izle)" % _KAMERA_NESNE)),
    ("kamera", {"islem": "canli"}, _k(r"(?:canli yayini|canli goruntuyu|canli yayin|canli goruntu|canli izlemeyi|canli kamerayi|canli kamera) (?:ac|baslat|goster)")),
    ("kamera", {"islem": "canli"}, _k(r"(?:salondan|kameradan|salon kamerasindan|televizyon kamerasindan) canli (?:goster|izle|izlet|yayin ac|yayinla)")),
]

# Nöbet kipi (TV ikinci aşama, 2026-12-02; sahibinin sözleri): açma "nöbet kipini aç", "nöbete geç", "nöbetçiyi aç", "ev
# güvenliğini başlat/aç", "güvenlik kipini aç", "evi koru", "çıkıyorum, nöbete geç"; kapatma "nöbet kipini kapat", "nöbeti
# bırak", "ev güvenliğini kapat/durdur", "geldim, nöbeti kapat"; durum "nöbet kipi açık mı", "bir şey oldu mu" (baglam: yalnız
# nöbet açıksa ya da olay varsa yerel); kayıtlar "nöbet kayıtlarını göster". Olumsuz ve soru biçimleri tam eşleşmez.
_NOBET_NESNE = r"(?:nobet kipini|nobet modunu|nobet kipi|nobetciyi|nobetci kipini|nobetci modunu|guvenlik kipini|guvenlik modunu|ev guvenligini|ev guvenligi kipini|ev guvenlik kipini|alarm kipini)"
_NOBET_AC = r"(?:ac|baslat|etkinlestir|devreye al|calistir|aktif et|aktiflestir)"
_NOBET_KAPAT = r"(?:kapat|durdur|bitir|birak|sonlandir|devreden cikar|iptal et)"
_CIKIS = r"(?:cikiyorum|evden cikiyorum|disari cikiyorum|ben cikiyorum|biz cikiyoruz)"
_GELDIM = r"(?:geldim|eve geldim|ben geldim|evdeyim|geldik)"
NOBET_KALIPLARI = [
    ("nobet", {"islem": "ac"}, _k(r"%s %s" % (_NOBET_NESNE, _NOBET_AC))),
    ("nobet", {"islem": "ac"}, _k(r"nobete (?:gec|basla|kalk|baslat)")),
    ("nobet", {"islem": "ac"}, _k(r"(?:evi|evimizi|salonu) (?:koru|gozet|nobetle koru)")),
    ("nobet", {"islem": "ac"}, _k(r"%s (?:nobete gec|nobet kipini ac|evi koru|ev guvenligini (?:ac|baslat)|nobetciyi ac)" % _CIKIS)),
    ("nobet", {"islem": "kapat"}, _k(r"(?:%s|nobeti) %s" % (_NOBET_NESNE, _NOBET_KAPAT))),
    ("nobet", {"islem": "kapat"}, _k(r"nobetten (?:cik|ayril|vazgec)")),
    ("nobet", {"islem": "kapat"}, _k(r"%s (?:nobeti|nobet kipini|ev guvenligini|nobetciyi) (?:kapat|birak|bitir|durdur)" % _GELDIM)),
    ("nobet", {"islem": "olaylar"}, _k(r"(?:nobet kayitlarini|nobet olaylarini|nobet kayitlari|nobetteki olaylari|nobet goruntulerini) (?:goster|ac|getir|listele)")),
    ("nobet", {"islem": "durum"}, _k(r"(?:nobet kipi|nobet modu|nobetci|ev guvenligi) (?:acik mi|kapali mi|ne durumda|calisiyor mu|devrede mi)(?: kapali mi| acik mi)?")),
    ("nobet", {"islem": "durum"}, _k(r"nobette (?:misin|misiniz)")),
    ("nobet", {"islem": "durum", "baglam": True}, _k(r"(?:evde |salonda |ben yokken )?(?:bir sey|birsey|hareket) (?:oldu mu|var mi|olmus mu)")),
]

# Sıra önemlidir: önce ses ucu ve gösterim, sonra televizyon, sonra Ana PC, sonra zamanlayıcı; ilk tam eşleşen kazanır.
KALIPLAR = NOBET_KALIPLARI + KAMERA_KALIPLARI + PANO_KALIPLARI + [
    # ---- tek etkin ses ucu (2026-12-02): "Maestro TV'ye geç" (baştaki "Maestro" hitap olarak atılır; ikincisi de olur)
    # 2026-12-02 akşam (sahibi: "illa 'buraya dön' dememi istiyor"): eş anlamlı fiil ve nesneler. Tam eşleşme olumsuz ve soru
    # kiplerini dışarıda tutar ("televizyona geçme", "geçsem mi" eşleşmez). "baglam": yalnız ses ucu televizyondayken yerel
    # (değilse söz sessizce Claude'a gider): "geri dön", "bana gel" gibi başka anlama da gelebilenler ve kesik "buraya d…".
    ("ses_ucu", {"hedef": "televizyon"}, _k(r"(?:maestro )?(?:%s|salona) (?:gec|gel|git|tasin|don)" % _TV_YONELME)),
    ("ses_ucu", {"hedef": "televizyon"}, _k(r"(?:sesi|sesini|sesin) (?:%s|salona) (?:ver|al|aktar|tasi|gonder|yonlendir|gecir|cevir)" % _TV_YONELME)),
    ("ses_ucu", {"hedef": "televizyon"}, _k(r"(?:%s|salondan|televizyon uzerinden|tv uzerinden) (?:konus|seslen|cevap ver|yanit ver)" % _TV_AYRILMA)),
    # 2026-12-02 gece (etkin uç): "Ana PC'ye / bilgisayara geç" ve "konsola geç" hedef ucu da söyler (uc: pc | konsol): o uçta
    # dinleyebilen bir pencere/sekme varsa dinleme ve ses oraya geçer; yoksa bugünkü gibi soran cihaz (panel karar verir).
    ("ses_ucu", {"hedef": "cihaz"}, _k(r"buraya (?:don|gel)")),
    ("ses_ucu", {"hedef": "cihaz", "uc": "pc"}, _k(r"bilgisayara (?:don|gel)")),
    ("ses_ucu", {"hedef": "cihaz"}, _k(r"%s (?:cik|ayril|kop|don|vazgec)" % _TV_AYRILMA)),
    ("ses_ucu", {"hedef": "cihaz", "uc": "pc"}, _k(r"(?:ana pc ye|ana pcye|bilgisayara|pc ye|pcye) (?:gec|don|gel)")),
    ("ses_ucu", {"hedef": "cihaz", "uc": "konsol"}, _k(r"(?:konsola|telefona) gec")),
    ("ses_ucu", {"hedef": "cihaz"}, _k(r"(?:%s|salonu) birak" % _TV_BELIRTME)),
    ("ses_ucu", {"hedef": "cihaz"}, _k(r"(?:sesi|sesini|sesin) (?:buraya|geri|bilgisayara|bana|konsola|ana pc ye|ana pcye) (?:al|ver|getir|aktar|tasi|gonder|cek)")),
    ("ses_ucu", {"hedef": "cihaz", "baglam": True}, _k(r"(?:bana|geri|konsola) (?:don|gel|gec)")),
    ("ses_ucu", {"hedef": "cihaz", "baglam": True}, _k(r"(?:buraya|bilgisayara) (?:d|da|de|do|du|dn)")),
    # 2026-12-03 gece (karakter cihaza sabit): "SENSEI'ye geç" dinlemeyi ve sesi SENSEI'ye alır; Maestro bırakır, SENSEI karşılar
    ("ses_ucu", {"hedef": "sensei"}, _k(r"(?:sensei ye|senseiye|sensey e|senseye) (?:gec|don|gel|git|tasin)")),
    ("ses_ucu", {"hedef": "sensei"}, _k(r"(?:dinlemeyi|sesi|konusmayi|sozu) (?:sensei ye|senseiye|senseye) (?:al|ver|gecir|aktar|tasi|birak)")),
    # ---- "mikrofonu kapat" (2026-12-03 gece, sahibinin kararı: "Mikrofonu kapat dersem dinlemeyi de kapatsın"): uç dinlemeyi
    # bırakır (başka cihaza devretmez); her uçta geçerli
    ("mik_kapat", {}, _k(r"(?:mikrofonu|mikrofonunu|mikrofon) (?:kapat|kapa|kes|sustur)")),
    ("mik_kapat", {}, _k(r"(?:dinlemeyi|dinleme) (?:kapat|kapa|kes|durdur|birak|sonlandir)")),
    ("mik_kapat", {}, _k(r"(?:beni )?dinlemeyi birak")),
    ("mik_kapat", {}, _k(r"beni dinleme")),
    ("mik_kapat", {}, _k(r"sus ve (?:beni )?dinleme")),
    # ---- gösterim televizyonda (2026-12-02): son gösterim bir kez televizyona; kapatma. 2026-12-02 gece: "bunları" / "hepsini"
    # açık pencerelerin TAMAMI (hepsi), "bunu" ve nesnesiz söz son turun pencereleri (H3)
    ("tv_goster", {}, _k(r"(?:(?P<hepsi>%s) |bunu |onu |sunu )?%s goster" % (_HEPSI, _TV_BULUNMA))),
    ("tv_goster", {}, _k(r"(?:(?P<hepsi>%s) |bunu |onu |sunu )?%s (?:yansit|gonder)" % (_HEPSI, _TV_YONELME))),
    ("tv_goster", {}, _k(r"%s (?P<hepsi>%s) goster" % (_TV_BULUNMA, _HEPSI))),
    ("tv_goster", {}, _k(r"%s (?P<hepsi>%s) (?:yansit|gonder)" % (_TV_YONELME, _HEPSI))),
    ("gosterim_kapat", {"kesin": True}, _k(r"(?:televizyondakini|tv dekini|tvdekini|televizyondaki gosterimi|gosterimi) kapat")),
    ("gosterim_kapat", {"kesin": False, "soz": "kapat"}, _k(r"kapat")),
    ("gosterim_kapat", {"kesin": False, "soz": "tamam"}, _k(r"tamam")),
    # ---- televizyon
    ("tv_guc", {"islem": "uyut"}, _k(r"%s (?:uyut|kapat|uykuya al|uyku moduna al)" % _TV_BELIRTME)),
    ("tv_guc", {"islem": "uyandir"}, _k(r"%s (?:ac|uyandir|calistir)" % _TV_BELIRTME)),
    ("tv_ses", {"islem": "sessiz"}, _k(r"(?:%s (?:sessize al|sustur)|%s sesini kapat)" % (_TV_BELIRTME, _TV_TAMLAYAN))),
    ("tv_ses", {"islem": "ayarla"}, _k(r"%s (?:sesini %s (?:yap|ayarla|getir|olarak ayarla)|sesi %s olsun)" % (_TV_TAMLAYAN, _YUZDE, _YUZDE.replace("<n>", "<n2>")))),
    ("tv_ses", {}, _k(r"%s sesini (?:biraz |bir tik )?(?P<yon>ac|artir|yukselt|kis|azalt|dusur)" % _TV_TAMLAYAN)),
    ("tv_ac", {"tv": True}, _k(r"%s %s%s (?:ac|baslat)" % (_TV_BULUNMA, _UYG, _UYG_EK))),
    ("tv_ac", {"tv": True}, _k(r"%s%s %s (?:ac|baslat)" % (_UYG, _UYG_EK, _TV_BULUNMA))),
    ("tv_ac", {"tv": False}, _k(r"%s%s (?:ac|baslat)" % (_UYG, _UYG_EK))),
    # yalnız güç sorusu (2026-12-01): "ne açık", "durumu ne" gibi geniş soru Claude'a gider. 2026-12-02 sınaması (H7): Maestro
    # televizyon uyanıkken bayat bağlamdan "uykuda" dedi; güç sorusunun öbür biçimleri de canlı okunsun ("uykuda mı", "uyanık
    # mı", "uyuyor mu", "şu an televizyon açık mı", "televizyon şu an açık mı").
    ("tv_durum", {}, _k(r"(?:su an |simdi )?(?:televizyon|tv|tivi)(?: su an| simdi)? (?:acik mi(?: kapali mi)?|kapali mi(?: acik mi)?"
                        r"|uykuda mi(?: uyanik mi)?|uyanik mi(?: uykuda mi)?|uyuyor mu|uykuya gecti mi|uyandi mi)(?: su an| simdi)?")),
    # ---- Ana PC
    ("pc_ses", {"islem": "sessiz", "cihaz": True}, _k(r"(?:(?:bilgisayari|pc yi|pcyi|ana pc yi) sessize al|(?:bilgisayarin|pc nin|pcnin|ana pc nin) sesini kapat)")),
    ("pc_ses", {"islem": "ayarla"}, _k(r"(?:%s sesini|sesi) %s (?:yap|ayarla|getir|olarak ayarla)" % (_PC_TAMLAYAN, _YUZDE))),
    ("pc_ses", {"islem": "ayarla"}, _k(r"(?:%s )?sesi %s olsun" % (_PC_TAMLAYAN, _YUZDE))),
    ("pc_ses", {}, _k(r"(?:%s sesini|sesi) (?:biraz |bir tik )?(?P<yon>ac|artir|yukselt|kis|azalt|dusur)" % _PC_TAMLAYAN)),
    ("pc_medya", {"islem": "duraklat"}, _k(r"(?:muzigi|sarkiyi|videoyu|medyayi) (?:durdur|duraklat)")),
    ("pc_medya", {"islem": "devam"}, _k(r"(?:(?:muzigi|sarkiyi|videoyu|medyayi) (?:devam ettir|surdur|oynat)|muzige devam(?: et)?|muzik devam etsin)")),
    ("pc_medya", {"islem": "sonraki"}, _k(r"(?:(?:bir )?sonraki (?:sarki|sarkiya gec|parca|parcaya gec)|sarkiyi gec|siradaki sarki)")),
    ("pc_medya", {"islem": "onceki"}, _k(r"(?:(?:bir )?onceki (?:sarki|sarkiya don|parca)|onceki sarkiya gec)")),
    ("pc_kilitle", {}, _k(r"(?:ekrani|bilgisayari|pc yi|pcyi|ana pc yi|oturumu) kilitle")),
    # ---- SENSEI zamanlayıcı / alarm
    ("zaman_sustur", {}, _k(r"(?:sustur|(?:alarmi|zili|zamanlayiciyi|sayaci) sustur)")),
    ("zaman_kur", {}, _k(r"%s(?P<sure>%s) (?:geri )?say" % (_ETIKET, SURE))),
    ("zaman_kur", {}, _k(r"%s(?P<sure>%s) (?:bir )?%s (?:kur|baslat|ayarla)" % (_ETIKET, SURE, _SAYAC))),
    ("zaman_kur", {}, _k(r"%s(?:bir )?%s (?:kur|baslat) (?P<sure>%s)" % (_ETIKET, _SAYAC, SURE))),
    ("zaman_kur", {}, _k(r"%szamanlayiciyi (?P<sure>%s) (?:kur|ayarla)" % (_ETIKET, SURE))),
    ("zaman_kur", {}, _k(r"(?P<sure>%s) sonra (?:beni )?(?:uyar|haber ver)" % SURE)),
    ("alarm_kur", {}, _k(r"(?:beni )?(?P<yarin>yarin )?%s(?:saat )?(?P<saat>%s)(?: beni)? (?:uyandir|kaldir)" % (_NITELIK, SAAT))),
    ("alarm_kur", {}, _k(r"(?P<yarin>yarin )?%s(?:saat )?(?P<saat>%s) (?:icin )?(?:bir )?alarm (?:kur|ayarla)" % (_NITELIK, SAAT))),
    ("alarm_kur", {}, _k(r"(?:bir )?alarm (?:kur|ayarla) (?P<yarin>yarin )?%s(?:saat )?(?P<saat>%s)" % (_NITELIK, SAAT))),
    ("zaman_iptal", {"kapsam": "hepsi", "tur": "zamanlayici"}, _k(r"(?:tum |butun )?(?:zamanlayicilari|sayaclari) (?:iptal et|sil|kapat)")),
    ("zaman_iptal", {"kapsam": "hepsi", "tur": "alarm"}, _k(r"(?:tum |butun )?alarmlari (?:iptal et|sil|kapat)")),
    ("zaman_iptal", {"kapsam": "tek", "tur": "zamanlayici"}, _k(r"(?:zamanlayiciyi|sayaci|geri sayimi) (?:iptal et|sil|durdur)")),
    ("zaman_iptal", {"kapsam": "tek", "tur": "alarm"}, _k(r"alarmi (?:iptal et|sil)")),
    ("zaman_kapat", {}, _k(r"(?:alarmi|zamanlayiciyi|sayaci) kapat")),
    ("zaman_kalan", {"kesin": True}, _k(r"(?:zamanlayicinin |zamanlayiciya |sayacin |sayaca |(?P<etiket>[a-z0-9]+) (?:icin )?)?(?:bitmesine )?kac (?:dakika|saniye|dk|sn) (?:daha )?kaldi")),
    ("zaman_kalan", {"kesin": True}, _k(r"(?:zamanlayicinin|zamanlayiciya|sayacin|sayaca|zamanlayicinin bitmesine) ne kadar (?:zaman |sure )?kaldi")),
    ("zaman_kalan", {"kesin": False}, _k(r"ne kadar (?:zaman |sure )?kaldi")),
    ("zaman_kalan", {"kesin": True, "liste": True}, _k(r"(?:zamanlayicilar|zamanlayici|alarmlar|kurulu alarmlar|kurulu zamanlayicilar) (?:ne durumda|neler)|(?:hangi alarmlar|hangi zamanlayicilar) kurulu|(?:alarmlari|zamanlayicilari) (?:goster|listele|say|oku)")),
]


def saat_coz(ham, nitelik=""):
    """Düzlenmiş saat ifadesi ("7 de", "07 30", "yedide", "yedi bucukta") + nitelik → (saat, dakika) ya da None."""
    k = ham.split()
    sa = dk = None
    if k and k[-1] in ("de", "da", "te", "ta"):
        k = k[:-1]
    s = " ".join(k)
    if re.fullmatch(r"\d{1,2}( \d{2})?", s):
        sa, dk = int(k[0]), int(k[1]) if len(k) > 1 else 0
    elif s in _SAAT_DE:
        sa, dk = _SAAT_DE[s], 0
    elif s.endswith(" bucukta") and s[:-8] in _SAAT_KELIME:
        sa, dk = _SAAT_KELIME[s[:-8]], 30
    if sa is None or not (0 <= sa <= 23 and 0 <= dk <= 59):
        return None
    if nitelik in ("aksam", "ogleden sonra") and 1 <= sa <= 11:
        sa += 12
    elif nitelik == "gece" and 8 <= sa <= 11:
        sa += 12
    elif nitelik == "ogle" and sa != 12:
        if sa > 4:
            return None
        sa += 12
    elif nitelik == "sabah" and sa > 12:
        return None
    return sa, dk


def _rutin_bul(n, rutinler):
    s = " ".join(n)
    for r in rutinler or ():
        for t in r.get("tetik") or ():
            if s == " ".join(duzle(t)[0]):
                return r
    m = re.fullmatch(r"(?P<ad>.+?) (?:rutinini|rutini|modunu|modu) (?:calistir|baslat|ac|yap|devreye al)", s)
    if m:
        for r in rutinler or ():
            adlar = {" ".join(duzle(r.get("baslik") or "")[0]), r.get("ad", "").replace("_", " ")}
            if m.group("ad") in adlar:
                return r
    return None


def eslestir(metin, rutinler=()):
    """Söz → {"niyet", "arg", "soz"} ya da None (Claude'a gider)."""
    n, oz = duzle(metin)
    if not n or len(n) > 14:
        return None
    s = " ".join(n)
    r = _rutin_bul(n, rutinler)
    if r is not None:
        return {"niyet": "rutin", "arg": {"ad": r["ad"], "baslik": r.get("baslik") or r["ad"]}, "soz": s}
    for niyet, sabit, desen in KALIPLAR:
        m = desen.fullmatch(s)
        if not m:
            continue
        arg = dict(sabit)
        g = m.groupdict()
        if niyet in ("tv_ses", "pc_ses"):
            if g.get("yon"):
                arg["islem"] = _SES_ARTIR[g["yon"]]
            sayi = g.get("n") or g.get("n2")
            if arg.get("islem") == "ayarla":
                if sayi is None or int(sayi) > 100:
                    return None
                arg["deger"] = int(sayi)
            if niyet == "pc_ses":
                arg["cihaz"] = bool(arg.get("cihaz") or g.get("cihaz"))
        elif niyet == "tv_ac":
            arg["uygulama"] = UYGULAMALAR[g["app"]]
        elif niyet == "tv_goster":
            arg["hepsi"] = bool(g.get("hepsi"))
        elif niyet == "grafana_pano" and g.get("ad") is not None:
            arg["ad"] = _ozgun(m, "ad", n, oz)
        elif niyet == "zaman_kur":
            arg["sure"] = _ozgun(m, "sure", n, oz)
            arg["etiket"] = _ozgun(m, "etiket", n, oz) if g.get("etiket") else ""
            if arg["etiket"] in ("bir", "beni", "bana"):
                return None
        elif niyet == "alarm_kur":
            sd = saat_coz(g["saat"], g.get("nit") or "")
            if sd is None:
                return None
            arg.update(saat="%02d:%02d" % sd, yarin=bool(g.get("yarin")), etiket="uyandırma" if s.endswith(("uyandir", "kaldir")) else "")
        elif niyet == "zaman_kalan" and g.get("etiket"):
            if g["etiket"] in ("zamanlayicinin", "sayacin", "daha"):
                return None
            arg["etiket"] = g["etiket"]
        return {"niyet": niyet, "arg": arg, "soz": s}
    return None


def acik_mi(deger):
    return masa.acik_mi(deger, True)


# ---------------------------------------------------------------------------------------------------- yanıt cümleleri
def sure_metni(sn):
    """Saniye → "1 saat 30 dakika", "4 dakika 10 saniye", "45 saniye" (kalan süre için)."""
    try:
        sn = max(0, int(round(float(sn))))
    except (TypeError, ValueError):
        return ""
    sa, kalan = divmod(sn, 3600)
    dk, s = divmod(kalan, 60)
    parca = []
    if sa:
        parca.append("%d saat" % sa)
    if dk:
        parca.append("%d dakika" % dk)
    if s and not sa and (dk < 10 or not dk):
        parca.append("%d saniye" % s)
    return " ".join(parca) or "birkaç saniye"


def tz_ofset(cevap):
    """SENSEI yanıtındaki saat dilimi ("zaman": {"tz": "CET +3600"}) → saniye ya da None. Zil SENSEI'nin saatiyle çalar;
    cümledeki saat de onunla söylenmeli (Maestro'nun Pi'si başka dilimde olabilir)."""
    z = cevap.get("zaman") if isinstance(cevap, dict) else None
    m = re.search(r"([+-]\d{1,5})\s*$", str((z or {}).get("tz") or "")) if isinstance(z, dict) else None
    return int(m.group(1)) if m and abs(int(m.group(1))) <= 14 * 3600 else None


def saat_metni(utc, simdi=None, ofset=None):
    """Bitiş anı → "07:00" / "yarın 07:00" / "3 Aralık 07:00". ofset (sn) verilirse o dilimde, yoksa yerel saatle."""
    cevir = time.localtime if ofset is None else (lambda x: time.gmtime(x + ofset))
    try:
        t = cevir(float(utc))
    except (TypeError, ValueError, OverflowError):
        return ""
    bugun = cevir(simdi if simdi is not None else time.time())
    saat = "%02d:%02d" % (t.tm_hour, t.tm_min)
    fark = (time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)) -
            time.mktime((bugun.tm_year, bugun.tm_mon, bugun.tm_mday, 0, 0, 0, 0, 0, -1))) / 86400
    if round(fark) == 0:
        return saat
    if round(fark) == 1:
        return "yarın " + saat
    aylar = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
    return "%d %s %s" % (t.tm_mday, aylar[t.tm_mon - 1], saat)


def bas_buyuk(s):
    """Türkçe cümle başı büyük harfi ("ilaç" → "İlaç", "ışık" → "Işık")."""
    s = str(s or "")
    return ({"i": "İ", "ı": "I"}.get(s[:1]) or s[:1].upper()) + s[1:]


def etiket_on(etiket):
    """"çay" → "Çay için " (cümle başı)."""
    e = str(etiket or "").strip()
    if not e:
        return ""
    return bas_buyuk(e) + " için "


SENSEI_HATA = {74: "SENSEI çevrimdışı", 72: "SENSEI ajan listesinde görünmüyor", 3: "SENSEI'nin ekran servisi çalışmıyor",
               127: "SENSEI'de zamanlayıcı özelliği henüz kurulu değil", 76: "SENSEI zamanında yanıt vermedi",
               124: "SENSEI zamanında yanıt vermedi"}


def sensei_hata_cumlesi(kod, ne):
    return "%s; %s." % (SENSEI_HATA.get(kod, "SENSEI hata verdi (%s)" % kod), ne)


def zaman_kayitlari(cevap, tur=None):
    liste = cevap.get("liste") if isinstance(cevap, dict) else None
    return [k for k in (liste or []) if isinstance(k, dict) and (tur is None or k.get("tur") == tur)]


def kalan_cumlesi(kayitlar, etiket=""):
    """Bekleyen zamanlayıcıların kalan süresi; etiket verilmişse onunla başlayanlar önce."""
    if etiket:
        e = masa.soz_duzle(etiket)
        uyan = [k for k in kayitlar if masa.soz_duzle(k.get("etiket") or "").startswith(e[:3])]
        kayitlar = uyan or kayitlar
    if len(kayitlar) == 1:
        k = kayitlar[0]
        return "%s%s kaldı." % (etiket_on(k.get("etiket")), sure_metni(k.get("kalan_sn")))
    parca = ["%s %s" % (k.get("etiket") or "#%s" % k.get("id"), sure_metni(k.get("kalan_sn"))) for k in kayitlar[:3]]
    return "%d zamanlayıcı var: %s%s." % (len(kayitlar), ", ".join(parca), " ve diğerleri" if len(kayitlar) > 3 else "")


def liste_cumlesi(kayitlar, simdi=None, ofset=None):
    if not kayitlar:
        return "Kurulu zamanlayıcı ya da alarm yok."
    ad = {"zamanlayici": "zamanlayıcı", "alarm": "alarm", "hatirlatma": "hatırlatma"}
    parca = []
    for k in kayitlar[:3]:
        if k.get("tur") == "zamanlayici":
            parca.append("%s%s, %s kaldı" % (ad["zamanlayici"], " (%s)" % k["etiket"] if k.get("etiket") else "", sure_metni(k.get("kalan_sn"))))
        else:
            parca.append("%s%s %s" % (ad.get(k.get("tur"), "kayıt"), " (%s)" % k["etiket"] if k.get("etiket") else "", saat_metni(k.get("sonraki_utc"), simdi, ofset)))
    return bas_buyuk("; ".join(parca)) + (" ve %d kayıt daha" % (len(kayitlar) - 3) if len(kayitlar) > 3 else "") + "."


GUC_AD = {"uyanik": "açık", "uykuda": "uykuda", "uyukluyor": "ekran koruyucuda", "bilinmiyor": "belirsiz"}


def tv_guc_cumlesi(islem, guc):
    """uyut/uyandır sonrası okunan güç durumuna göre cümle (eylem sonrası doğrulama)."""
    if islem == "uyut":
        if guc in ("uykuda", "uyukluyor"):
            return "Televizyon uykuda."
        if guc == "uyanik":
            return "Uyut komutunu gönderdim ama televizyon hâlâ açık görünüyor."
    else:
        if guc == "uyanik":
            return "Televizyon açık."
        if guc in ("uykuda", "uyukluyor"):
            return "Uyandırma komutunu gönderdim ama televizyon hâlâ uykuda görünüyor."
    return "Televizyona %s komutunu gönderdim; durumunu doğrulayamadım." % ("uyut" if islem == "uyut" else "uyandırma")


def tv_durum_cumlesi(durum):
    """"Televizyon açık mı" sorusunun yanıtı `durum` okumasından (None: güç okunamadı)."""
    guc = (durum or {}).get("guc") if isinstance(durum, dict) else None
    if guc == "uyanik":
        return "Televizyon açık."
    if guc == "uyukluyor":
        return "Televizyon açık, ekran koruyucuda."
    if guc == "uykuda":
        return "Televizyon uykuda."
    return None


# Televizyon kapalı ya da ağda değil (2026-12-01): kayıtlı adres yanıt vermedi. Bu bir YANITTIR: tek denemede net söylenir,
# yeniden denenmez. cihaz_ulasilamiyor yeni ajanın hızlı dönüşüdür (ağ taranmadan ~5 sn; maestro-ajan çıkış 110);
# cihaz_bulunamadi ve adb_kapali eski ajanın ağ taramasından sonraki karşılığıdır (çıkış 100).
TV_ULASILAMAZ = frozenset({"cihaz_ulasilamiyor", "cihaz_bulunamadi", "adb_kapali"})
TV_YANITSIZ = "Televizyon yanıt vermedi; büyük olasılıkla kapalı ya da ağda değil."


def tv_ulasilamaz_cumlesi(niyet, islem=None, ne=""):
    """Kapalı ya da ağda olmayan televizyonda niyete göre cümle: soru → durum; uyut → zaten kapalı; öbürleri → yapılamadı."""
    if niyet == "tv_durum":
        return "Televizyon kapalı ya da ağda değil."
    if niyet == "tv_guc" and islem == "uyut":
        return "Televizyon zaten kapalı ya da ağda değil."
    return "%s: televizyon kapalı ya da ağda değil." % (ne or "Televizyona ulaşamadım")


def ses_cumlesi(cihaz, ses):
    """ses: {seviye|yuzde, sessiz} → "Televizyonun sesi yüzde 12." (None: okunamadı)."""
    if not isinstance(ses, dict):
        return None
    deger = ses.get("yuzde") if isinstance(ses.get("yuzde"), int) and not isinstance(ses.get("yuzde"), bool) else ses.get("seviye")
    if ses.get("sessiz") is True:
        return "%s sessizde." % bas_buyuk(cihaz)
    if isinstance(deger, int) and not isinstance(deger, bool):
        return "%s sesi yüzde %d." % ({"televizyon": "Televizyonun", "bilgisayar": "Bilgisayarın"}.get(cihaz, cihaz), deger)
    return None


_SIFAT = {"saat": "saatlik", "dakika": "dakikalık", "saniye": "saniyelik"}


def sure_sifat(sn):
    """Saniye → "5 dakikalık", "1 saat 30 dakikalık", "yarım saatlik" yerine "30 dakikalık" (zamanlayıcının niteleyicisi)."""
    m = sure_metni(sn)
    if not m:
        return ""
    k = m.split()
    k[-1] = _SIFAT.get(k[-1], k[-1])
    return " ".join(k)


def iptal_cumlesi(tur, iptal):
    """İptal edilen kayıtlar → cümle ("Çay zamanlayıcısını iptal ettim.", "3 zamanlayıcıyı iptal ettim.", "Alarmı iptal ettim.")."""
    if len(iptal) == 1:
        e = str(iptal[0].get("etiket") or "").strip()
        if tur == "alarm":
            return "%s iptal ettim." % (("%s alarmını" % bas_buyuk(e)) if e else "Alarmı")
        return "%s iptal ettim." % (("%s zamanlayıcısını" % bas_buyuk(e)) if e else "Zamanlayıcıyı")
    return "%d %s iptal ettim." % (len(iptal), "alarmı" if tur == "alarm" else "zamanlayıcıyı")
