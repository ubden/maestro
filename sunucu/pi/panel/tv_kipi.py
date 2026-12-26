# -*- coding: utf-8 -*-
"""TV kipi (Aşama 11, 2026-12-01): Fire TV uygulamasının panel tarafı.

Televizyondaki uygulama (tv/, paket com.ubden.maestro.tv) merkeze ajan olarak bağlanır, masa bileti alır ve bu panelin
/masa/tv sayfasını masa tünelinden (masa sınıfı bağlantı) gösterir. Sahibinin varsayılan kararları (tv/BENIOKU.md):
televizyon YALNIZ GÖSTERİR ve (açıksa) SESLENDİRİR; mikrofon yok, onay verilmez (kart salt okunur görünür; onay konsol,
Slack ya da Ana PC masa penceresinden).

Bir masa bağlantısı iki yoldan "televizyon" sayılır: sayfa WebSocket'i /ws?tv=1 ile açar (sayfanın beyanı yalnız yetkiyi
DARALTIR, bu yüzden güvenilir) ya da merkezin ajan listesinde ajan "tv_ekran" yeteneğini bildirir (sayfa beyanı unutsa da).
2026-12-02: TV sayfası ayrıca "sayfa=1" der (ws.tv_sayfa); uygulamanın yerli arka plan ses istemcisi (ArkaPlanSes, sayfa
görünmezken açılan ikinci bağlantı) demez. Fark yalnız hangi bağlantının ekranda olduğunu bilmek içindir (televizyona geçişte
"uygulama önde ve sayfa bağlı mı"); yetki aynıdır.
Televizyon bağlantısı:
  - yalnız GELEN'deki iletiyi gönderebilir (onay_yanit, kullanici, kes, gorunur, masa_merhaba... yok sayılır ve günlüğe
    yazılır): televizyondan onay ve söz gelmez;
  - "görünür" sayılmaz: telefon bildirimlerini bastırmaz (konsol sekmesinden farkı);
  - "sahibi başında" sayılmaz (otomatik onayın geniş kapsamı televizyon açık diye açılmaz);
  - turun sesini tek etkin ses ucu kuralıyla alır (2026-12-02, ses_ucu.py): ses ucu "televizyon" iken YALNIZ televizyon,
    "cihaz" iken hiç; MAESTRO_TV_SES=hep eski "ek olarak" kipidir, 0 televizyona sesi tamamen kapatır;
  - [[EKRAN]] bloklarını (masa_ekran) MAESTRO_TV_EKRAN kapatılmadıkça alır (varsayılan açık);
  - gösterimleri (masa_gosterim: görsel, video, ses, grafik, tablo, formül, not) ses ucu televizyonken ya da açık istekle
    ("bunu televizyonda göster", maestro-goster --tv) alır (2026-12-02, gosterim_ogesi); 2026-12-02 gece: konsolda açık
    pencerelerin kümesi, tamamı ve yerleşimiyle (gosterim_yerlesimi, gosterim_olayi).
Kart okuma ve karşılama sesi gitmez: sayfa masa_merhaba göndermez.

panel.py bu modülü küçük kancalarla kullanır (hepsi "TV kipi" yorumlu). Saf işlevler; ağ ve dosya yok.
"""
import json
import os
import random
import re
import secrets
import time

import masa
import sese_hazirla
import ses_ucu

# Sayfanın kendisi: tv.html ve tv.js (static/). /masa/* altında olduğu için merkezin masa tüneli izin listesi değişmeden
# geçirir (GET/HEAD/POST /masa/*); panel tarafındaki izin listesi masa.HTTP_TAM'da.
STATIK = {"/masa/tv": ("tv.html", "text/html"), "/masa/tv.js": ("tv.js", "text/javascript"),
          # TV ikinci aşama (2026-12-02): sayfanın modülleri
          "/masa/tv-grafana.js": ("tv-grafana.js", "text/javascript"), "/masa/tv-kumanda.js": ("tv-kumanda.js", "text/javascript"),
          "/masa/tv-nobet.js": ("tv-nobet.js", "text/javascript")}

TV_YETENEK = "tv_ekran"                     # protokol.YetenekTvEkran
TV_PAKET = "com.ubden.maestro.tv"           # televizyondaki uygulama (tv ac ile öne alınır)
GELEN = frozenset({"masa_tts"})             # televizyondan kabul edilen tek ileti: sayfanın ses çalma aralığı (kayıt)
# Etkin uç (2026-12-02 gece): uygulamanın YERLİ dinleme bağlantısı (/ws?tv=1&dinleme=1; 0.2.0) yalnız bunları gönderebilir.
# Söz (kullanici) panelde ayrıca yalnız televizyon etkin uçken ve merkezde dinleme izni açıkken kabul edilir; onay hiçbir
# zaman (onay_yanit bu listede yok: televizyondan onay verilmez, sesli "onaylıyorum" da kartı onaylamaz).
GELEN_DINLEME = frozenset({"uc", "kullanici", "kes"})
DINLEME_YETENEK = "ses_giris"               # uygulama dinleyebilir (0.2.0); eski uygulama dinlemez


def _al(o, k):
    return (o or {}).get(k, "")                    # o: panel.ops_env() (ayar.harita: konsol, ops.env ve ortam birleşik)


def ayar(o):
    """MAESTRO_TV_SES (ses_ucu.kip_coz: kapali | gecis | hep; varsayılan geçiş) ve MAESTRO_TV_EKRAN (varsayılan açık);
    `o`: ops.env sözlüğü (yoksa ortam)."""
    return {"ses": ses_ucu.kip_coz(_al(o, "MAESTRO_TV_SES")), "ekran": masa.acik_mi(_al(o, "MAESTRO_TV_EKRAN"), True)}


def secili_ajanlar():
    """Sahibinin televizyon saydığı ajan kimlikleri (MAESTRO_TV_AJAN; panel bağlar). Doluysa cihazın kendi beyanına bakılmaz."""
    return ()


def tv_ajani_mi(kayit):
    """Merkezin listesindeki ajan kaydı televizyon uygulaması mı: MAESTRO_TV_AJAN, o boşsa tv_ekran yeteneği."""
    if not isinstance(kayit, dict):
        return False
    secili = secili_ajanlar()
    if secili:
        return kayit.get("id") in secili
    b = kayit.get("bilgi") if isinstance(kayit.get("bilgi"), dict) else {}
    y = b.get("yetenekler") if isinstance(b.get("yetenekler"), list) else []
    return TV_YETENEK in y


def ekran_acik(kayit):
    """Uygulamanın bildirdiği ekran durumu (bilgi.android.ekran_acik): True / False / None (bilinmiyor; eski merkez alanı atar)."""
    b = kayit.get("bilgi") if isinstance(kayit, dict) and isinstance(kayit.get("bilgi"), dict) else {}
    a = b.get("android") if isinstance(b.get("android"), dict) else {}
    v = a.get("ekran_acik")
    return v if isinstance(v, bool) else None


def tv_mi(sorgu_tv, kayit):
    """Bağlantı televizyon sayılır mı: MAESTRO_TV_AJAN doluysa yalnız o; değilse sayfanın beyanı (?tv=1) ya da ajanın yeteneği."""
    return tv_ajani_mi(kayit) or (not secili_ajanlar() and str(sorgu_tv or "") == "1")


def baglanti_isaretle(ws, sorgu_tv, ajan, liste, gunluk=None, sorgu_sayfa=None, sorgu_dinleme=None):
    """Yeni masa bağlantısını (ws_masa) gerekiyorsa televizyon olarak işaretler: ws.tv = True, ws.gorunur = False;
    ws.tv_sayfa: bağlantıyı TV sayfası açtı (?sayfa=1), yerli arka plan ses istemcisi değil; ws.tv_dinleme (2026-12-02 gece):
    uygulamanın yerli dinleme bağlantısı (?dinleme=1): ses, gösterim ve [[EKRAN]] buraya gitmez; yalnız GELEN_DINLEME."""
    kayit = next((a for a in (liste or []) if isinstance(a, dict) and a.get("id") == ajan), {"id": ajan})
    if not tv_mi(sorgu_tv, kayit):
        ws.tv = ws.tv_sayfa = ws.tv_dinleme = False
        if gunluk is not None and str(sorgu_tv or "") == "1":
            gunluk.warning("televizyon beyanı yok sayıldı: ajan=%s MAESTRO_TV_AJAN'da değil", ajan)
        return False
    ws.tv, ws.gorunur = True, False
    ws.tv_dinleme = str(sorgu_dinleme or "") == "1"
    ws.tv_sayfa = str(sorgu_sayfa or "") == "1" and not ws.tv_dinleme
    if gunluk is not None:
        gunluk.info("masa bağlantısı televizyon kipinde: ajan=%s %s", ajan,
                    "yerli dinleme bağlantısı (söz yalnız etkin uçken; onay yok)" if ws.tv_dinleme else
                    "sayfa (yalnız gösterir; onay ve söz kabul edilmez)" if ws.tv_sayfa else
                    "arka plan ses istemcisi (yalnız gösterir; onay ve söz kabul edilmez)")
    return True


def tv_baglantisi(w):
    return bool(getattr(w, "tv", False)) and not getattr(w, "closed", False)


def tv_sayfasi(w):
    return tv_baglantisi(w) and bool(getattr(w, "tv_sayfa", False))


def tv_dinleme(w):
    """Uygulamanın yerli dinleme bağlantısı (0.2.0): ses ve gösterim almaz."""
    return tv_baglantisi(w) and bool(getattr(w, "tv_dinleme", False))


def tv_baglantilari(baglantilar):
    """Sesi çalabilen açık televizyon bağlantıları (yerli dinleme bağlantısı hariç); TV sayfası bağlıysa yalnız sayfa(lar)
    (yerli istemci o sırada kapanıyor olabilir: ses iki kez çalmasın)."""
    hepsi = [w for w in list(baglantilar) if tv_baglantisi(w) and not getattr(w, "tv_dinleme", False) and not getattr(w, "tv_kamera", False)]
    sayfa = [w for w in hepsi if getattr(w, "tv_sayfa", False)]
    return sayfa or hepsi


def gelen_izinli(tur, dinleme=False):
    """Televizyon bağlantısının gönderebileceği ileti: sayfa ve arka plan istemcisi yalnız masa_tts; yerli dinleme bağlantısı
    GELEN_DINLEME (söz ve durdurma; kabulü panelde etkin uç ve dinleme iznine bağlı)."""
    return isinstance(tur, str) and tur in (GELEN_DINLEME if dinleme else GELEN)


def yok_say(m, tur, gunluk):
    """Televizyondan gelen izinsiz ileti: yok sayılır, günlüğe sınırlı yazılır (masa_ileti'nin sayacıyla)."""
    m.yok_sayilan += 1
    if m.yok_sayilan <= 20 or m.yok_sayilan % 100 == 0:
        gunluk.warning("televizyon iletisi yok sayıldı (televizyon yalnız gösterir): ajan=%s tür=%s (%d. kez)",
                       m.ajan, str(tur)[:40], m.yok_sayilan)


def ses_hedefleri(hedefler, baglantilar, kip, ucu="cihaz", tv_kaynak=False):
    """Turun ses hedeflerine tek etkin ses ucu kuralı (2026-12-02). `hedefler`: soran cihazın kuralıyla seçilen bağlantılar
    (Oturum.ses_hedefleri_temel); `kip`: ses_ucu.kip_coz(MAESTRO_TV_SES); `ucu`: "cihaz" | "televizyon".
      ses ucu televizyon ve kip kapalı değil, televizyon bağlı → YALNIZ televizyon (soran cihaz çalmaz)
      kip "hep"                                            → soran cihaz + televizyon (eski 2026-12-01 davranışı)
      geri kalan                                            → soran cihaz; televizyon bağlantıları çıkarılır
    Ses ucu televizyonken televizyon bağlı değilse (kısa kopma) ses soran cihaza düşer: tur sessiz kalmaz. Sıra korunur,
    aynı bağlantı iki kez olmaz. tv_kaynak (2026-12-02 gece, etkin uç): tur televizyonun mikrofonundan geldi ve hedefler
    televizyonun kendisi: yanıt televizyonda çalar (kip kapalı değilse)."""
    tvler = tv_baglantilari(baglantilar)
    if kip != ses_ucu.KIP_KAPALI and (ucu == "televizyon" or tv_kaynak) and tvler:
        return tvler
    sonuc = [w for w in hedefler if not getattr(w, "tv", False)]
    if kip == ses_ucu.KIP_HEP:
        sonuc += [w for w in tvler if w not in sonuc]
    return sonuc


def ekran_hedefleri(baglantilar, ekran_acik):
    return [w for w in list(baglantilar) if tv_baglantisi(w) and not getattr(w, "tv_dinleme", False)
            and not getattr(w, "tv_kamera", False)] if ekran_acik else []


async def ekran_yolla(baglantilar, metin, o):
    """Tamamlanan [[EKRAN]] bloğu (ya da sesle okunmayan ayrıntı) televizyonlara masa_ekran olarak gider (MAESTRO_TV_EKRAN)."""
    metin = str(metin or "").strip()
    if not metin:
        return 0
    n = 0
    veri = json.dumps({"t": "masa_ekran", "metin": metin[:4000]}, ensure_ascii=False)
    for w in ekran_hedefleri(baglantilar, ayar(o)["ekran"]):
        try:
            await w.send_str(veri)
            n += 1
        except Exception:
            pass
    return n


# ---------------------------------------------------------------------------------------------------- televizyona geçiş (2026-12-02)
# Hızlı yolun "televizyona geç" / "buraya dön" sözleri (hizli.py ses_ucu niyeti) ve rutinlerin ses_ucu adımı. Cümleler kısa ve
# karakterli; SENSEI'ye hitapla gelindiyse SENSEI'nin dili (en çok bir ünlem). Başarısızlık soran cihazdan, net nedenle.
KARSILAMA = {}                              # ad_ayarla kurar (televizyonun yeri ayardan gelir)
DONUS = {"maestro": ("Döndüm.", "Buradayım."), "sensei": ("Döndüm!", "Buradayım!")}
ZATEN = {"televizyon": "Zaten televizyondayım.", "cihaz": "Zaten buradayım."}
# Geçiş (2026-12-03 gece, sahibinin ilkesi: "geçiş ya tam olur ya da olmaz; Maestro yapmadığını söylemez"): başarı cümlesi YENİ
# uçta çalar (sahibi geçişi yeni cihazdan duyar); olmadıysa hiçbir şey değişmez ve eski uçta gerçek söylenir.
GECTI = {"konsol": "Konsoldayım; dinleme ve ses burada."}                   # "pc" satırları: ad_ayarla
GECIS_YOK = {
    ("konsol", "yok"): "Açık bir konsol yok",
    ("konsol", "acilamadi"): "Konsolda mikrofon kapalı ve uzaktan açılamadı",
    ("donus", "yok"): "Dönebileceğim dinleyen bir cihaz yok",
}
# Televizyon şu an dinleyemiyor ama düzelebilir (izin penceresi açıldı): ses de taşınmaz, gerçek söylenir
TV_HAZIR_DEGIL = {
    "izin_yok": "Televizyonda mikrofon izni yok; ekranda izin penceresini açtım, onaylarsanız oraya geçerim",
    "arka_plan": "Televizyonda Maestro önde değil",
    "ekran_kapali": "Televizyonun ekranı kapalı",
    "kaynak_yok": "Televizyonun mikrofonu açılamadı",
    "baglanmadi": "Televizyonun dinleme bağlantısı kurulmadı",
}
TV_KALICI = ("eski_uygulama", "izin_kapali", "etkin_uc_kapali")   # televizyon hiç dinleyemez: ses-yalnız güvenli düşüş


def gecis_yok_cumlesi(hedef, neden, yer):
    """Geçiş olmadı: neden ve dinlemenin kaldığı yer ("Açık bir konsol yok; dinleme Salon TV ekranı üzerinde kaldı.")."""
    bas = GECIS_YOK.get((hedef, neden)) or TV_HAZIR_DEGIL.get(neden) or "Geçemedim"
    return bas + ("; dinleme %s üzerinde kaldı." % yer if yer else "; şu an dinleyen bir cihaz yok.")
GECEMEDIM = {
    "kapali_ayar": "televizyona ses ayarda kapalı",
    "tv_yok": "kayıtlı televizyon yok",
    "ulasilamadi": "televizyon kapalı ya da ağda değil",
    "uyanmadi": "televizyon uyanmadı",
    "uygulama_yok": "televizyonda Maestro uygulaması kurulu değil",
    "acilmadi": "televizyonda Maestro uygulamasını açamadım",
    "baglanmadi": "televizyondaki Maestro panele bağlanmadı",
    "birden_cok": "birden çok televizyon kayıtlı, hangisi belli değil",
    "merkez": "televizyona ulaşamadım",
}
DUSME = {"kopma": "Televizyonla bağlantı koptu; sesim yeniden burada.",
         "uyku": "Televizyon uykuya geçti; sesim yeniden burada."}
# Etkin uç (2026-12-02 gece): "televizyona geç"te ses televizyona geçti ama dinleme geçemedi (karşılamanın ardına eklenir;
# dinleme soran cihazda kalır). Nedenler uygulamanın bildirdiği (uc durum/merhaba "neden") ve panelin denetimleri.
DINLEME_NOTU = {
    "izin_yok": "Televizyonda mikrofon izni yok; sizi buradan dinlemeye devam ediyorum.",
    "izin_kapali": "Televizyonun dinleme izni kapalı; sizi buradan dinlemeye devam ediyorum.",
    "eski_uygulama": "",            # 0.2.0 öncesi uygulama hiç dinlemedi: bugünkü gibi sessiz (her geçişte söylenmez)
    "kaynak_yok": "Televizyonun mikrofonu açılamadı; sizi buradan dinlemeye devam ediyorum.",
    "baglanmadi": "Televizyonun mikrofonu hazır değil; sizi buradan dinlemeye devam ediyorum.",
}
# Ses televizyondan ayrıldı, dönülecek dinleyebilen uç yok: televizyon dinlemeyi bıraktı (2026-12-02 gece; gerçeği söyler)
DINLEME_BIRAKILDI = "Televizyon artık dinlemiyor; şu an hiçbir cihaz dinlemiyor."
UC_YOK = {"konsol": "Dinleyebilen bir konsol yok; konsolda mikrofon düğmesine basın."}


def ad_ayarla(ana_pc="Ana PC", yer="Salon"):
    """Cihaz adı ve televizyonun yeri geçen cümleler (MAESTRO_ANA_PC, MAESTRO_TV_KAMERA_YER). Panel açılışta ve ayar değişince
    çağırır; ekler ada göre uyumlanır."""
    pcde, yerde = sese_hazirla.ozel_ad_ekli(ana_pc, "de"), sese_hazirla.yer_ekli(yer, "de")
    GECTI["pc"] = "%s; dinleme ve ses burada." % sese_hazirla.ek_uyumla(pcde, "yim")
    GECIS_YOK.update({
        ("pc", "yok"): "%s Maestro penceresi kapalı; uzaktan açamıyorum (çift alkış ya da tepsiden açılır)" % pcde,
        ("pc", "pencere"): "%s Maestro penceresi kapalı ve uzaktan açılamadı (çift alkış ya da tepsiden açılır)" % pcde,
        ("pc", "cevrimdisi"): "%s çevrimdışı" % ana_pc,
        ("pc", "acilamadi"): "%s mikrofon kapalı ve uzaktan açılamadı" % pcde})
    UC_YOK["pc"] = "%s Maestro penceresi açık değil; orada çift alkışla açabilirsiniz." % pcde
    KARSILAMA.update(maestro=("Geldim efendim, buradayım.", "Buradayım efendim.", "%s efendim, dinliyorum." % sese_hazirla.ek_uyumla(yerde, "yim"),
                              "Televizyona geçtim efendim, buradayım."),
                     sensei=("Geldim efendim, buradayım!", "%s bende efendim!" % yer, "Ekran da ses de bende, buyrun efendim!"))


ad_ayarla()


def dinleme_notu(neden):
    """Karşılamanın ardına eklenecek not ("": eklenmez)."""
    return DINLEME_NOTU[neden] if neden in DINLEME_NOTU else DINLEME_NOTU["baglanmadi"]


def karsilama(karakter, rnd=random):
    return rnd.choice(KARSILAMA["sensei" if karakter == "sensei" else "maestro"])


def donus(karakter, rnd=random):
    return rnd.choice(DONUS["sensei" if karakter == "sensei" else "maestro"])


def gecemedim_cumlesi(neden, ek="", bas="Televizyona geçemedim"):
    """"Televizyona geçemedim; televizyon uyanmadı." (ek: kısa neden, yalnız bilinmeyen durumda; bas: cümlenin başı)."""
    ek = str(ek or "").strip().rstrip(".")
    n = (ek if neden == "merkez" and ek else GECEMEDIM.get(neden)) or ek or GECEMEDIM["merkez"]
    return "%s; %s." % (bas, n)


def medya_araligi(baslik, boy, parca):
    """Range başlığı → None (yok ya da desteklenmeyen biçim: bütün dosya), (baş, son) (kapsayıcı; en çok `parca` bayt) ya da
    False (karşılanamaz: 416). Açık uçlu istek ("bytes=0-") de parçayla sınırlanır: oynatıcı kalanını sırayla ister."""
    if not baslik:
        return None
    m = re.fullmatch(r"\s*bytes=(\d{0,18})-(\d{0,18})\s*", str(baslik))
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return None
    if m.group(1) == "":                         # son n bayt
        n = int(m.group(2))
        if n == 0 or boy == 0:
            return False
        bas, son = max(0, boy - n), boy - 1
    else:
        bas = int(m.group(1))
        son = int(m.group(2)) if m.group(2) else boy - 1
        if bas >= boy or son < bas:
            return False
        son = min(son, boy - 1)
    return bas, min(son, bas + max(1, int(parca)) - 1)


# ---------------------------------------------------------------------------------------------------- gösterimler (2026-12-02)
# Konsolun gösterim pencereleri (maestro-goster → pencere.js; türler: gorsel, video, ses, tablo, grafik, formul, metin, html;
# "sayfa" bir görsel olarak gelir) televizyon için sadeleştirilir: dosyalar yalnız bu ana verilen rastgele belirteçle
# (/masa/tv/medya/<belirteç>), büyük veri kırpılır, televizyonun gömülü tarayıcısının gösteremediği içerik "yok" türüne
# (okunaklı "televizyonda gösterilemiyor" kartı) çevrilir: dış adresteki görsel/video (WebView yalnız kendi kökenini yükler),
# YouTube/Vimeo (çerçeve kapalı), serbest HTML (çerçeve kapalı).
# Televizyonda bir seferde en çok bu kadar öğe (2026-12-02 gece: konsolun açık pencere sınırıyla aynı, panel.PENCERE_EN_COK;
# sahne başına en çok 4, fazlası sahnelere bölünüp sırayla döner: gosterim_yerlesimi).
GOSTERIM_EN_COK = 12
TABLO_SATIR_EN_COK, TABLO_SUTUN_EN_COK = 30, 8
# Hücre ve sütun başlığı sınırı (2026-12-02): televizyon hücreyi 3 satıra sarar, gerekirse küçültür ve sayfalar (tv.js
# tvTabloPlani); kısaltılan her hücre sayılır (kirpik) ve sayfa "tamamı konsolda" notunu yalnız o zaman gösterir.
TABLO_HUCRE_EN_COK, TABLO_BASLIK_EN_COK = 240, 80
METIN_EN_COK = 6000
MEDYA_SURE_SN = 2 * 3600             # belirtecin ömrü
MEDYA_EN_COK = 24
GELEN_YOL_RE = re.compile(r"/gelen/([A-Za-z0-9._-]{1,160})")
MEDYA_TUR = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
             ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
             ".aac": "audio/aac", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav"}
YOK_NEDEN = {"dis_gorsel": "İnternetteki görsel televizyonda açılmıyor.",
             "dis_video": "İnternetteki video televizyonda açılmıyor.",
             "youtube": "YouTube videosu bu ekranda oynamıyor; televizyonun YouTube uygulamasında açmamı isteyebilirsiniz.",
             "vimeo": "Vimeo videosu bu ekranda oynamıyor.",
             "html": "Etkileşimli sayfa televizyonda gösterilemiyor.",
             "dosya": "Dosya bulunamadı ya da türü desteklenmiyor.",
             "tur": "Bu içerik türü televizyonda gösterilemiyor."}


class TvMedya:
    """Televizyona verilen dosya belirteçleri: belirteç → (gerçek yol, içerik türü, bitiş). Tahmin edilemez (144 bit), yalnız
    o anki gösterimin dosyası; süre dolunca ya da sınır aşılınca en eskisi düşer."""

    def __init__(self, simdi=time.time):
        self._simdi = simdi
        self.k = {}

    def ekle(self, yol, tur):
        an = self._simdi()
        for b in [b for b, v in self.k.items() if v[2] < an]:
            self.k.pop(b, None)
        for b, v in self.k.items():                  # aynı dosya: aynı belirteç (yeniden yüklemede önbellek)
            if v[0] == yol:
                self.k[b] = (yol, tur, an + MEDYA_SURE_SN)
                return b
        while len(self.k) >= MEDYA_EN_COK:
            self.k.pop(min(self.k, key=lambda x: self.k[x][2]), None)
        b = secrets.token_urlsafe(18)
        self.k[b] = (yol, tur, an + MEDYA_SURE_SN)
        return b

    def bul(self, belirtec):
        v = self.k.get(str(belirtec or ""))
        if v is None or v[2] < self._simdi():
            return None
        return v[0], v[1]


def medya_cozumle(kaynak, gelen_dizin):
    """Pencerenin kaynağı ("/gelen/<ad>") → (gerçek yol, içerik türü) ya da None (dış adres, yok, desteklenmeyen tür)."""
    m = GELEN_YOL_RE.fullmatch(str(kaynak or ""))
    if not m or m.group(1).startswith("."):
        return None
    tur = MEDYA_TUR.get(os.path.splitext(m.group(1))[1].lower())
    yol = os.path.join(gelen_dizin, m.group(1))
    if tur is None or not os.path.isfile(yol):
        return None
    return yol, tur


def _kisa(s, n):
    return str(s if s is not None else "")[:n]


def _gorunur_kisa(s, n):
    """Ekranda okunan metin (başlık, not) kısalırsa sonu "…" olur: bilgi sessizce kaybolmaz."""
    s = str(s if s is not None else "")
    return s if len(s) <= n else s[:n - 1] + "…"


def gosterim_ogesi(p, medya):
    """Konsolun pencere sözlüğü → televizyonun gösterim öğesi. `medya(kaynak)`: dosyanın televizyon adresi
    ("masa/tv/medya/<belirteç>", sayfanın tabanına göre) ve türü (adres, tür) ya da None. Bilinmeyen ya da gösterilemeyen
    içerik {"tur": "yok", "neden", "asil"} olur; içerik hiçbir zaman HTML olarak gitmez (sayfa textContent ile çizer)."""
    p = p if isinstance(p, dict) else {}
    tur = str(p.get("tur") or "")
    o = {"id": _kisa(p.get("id"), 24), "tur": tur, "baslik": _gorunur_kisa(p.get("baslik"), 120), "not": _gorunur_kisa(p.get("not"), 200)}

    def yok(neden):
        return dict(o, tur="yok", asil=tur, neden=YOK_NEDEN[neden])
    if tur in ("gorsel", "video", "ses"):
        if tur == "video" and p.get("yt"):
            return yok("youtube")
        if tur == "video" and p.get("vimeo"):
            return yok("vimeo")
        k = str(p.get("kaynak") or "")
        if re.match(r"https?://", k, re.I):
            return yok("dis_gorsel" if tur == "gorsel" else "dis_video")
        m = medya(k)
        if not m:
            return yok("dosya")
        adres, mime = m
        asil = mime.split("/", 1)[0]
        if {"gorsel": "image", "video": "video", "ses": "audio"}[tur] != asil and not (tur == "video" and asil == "audio"):
            return yok("dosya")
        return dict(o, tur="ses" if asil == "audio" else tur, kaynak=adres, mime=mime)
    if tur == "tablo":
        sutun = [str(x if x is not None else "") for x in (p.get("sutunlar") or [])][:TABLO_SUTUN_EN_COK]
        satir = [[str(h if h is not None else "") for h in (r if isinstance(r, list) else [])][:TABLO_SUTUN_EN_COK]
                 for r in (p.get("satirlar") or [])[:TABLO_SATIR_EN_COK]]
        kirpik = sum(len(x) > TABLO_BASLIK_EN_COK for x in sutun) + sum(len(h) > TABLO_HUCRE_EN_COK for r in satir for h in r)
        return dict(o, sutunlar=[x[:TABLO_BASLIK_EN_COK] for x in sutun], satirlar=[[h[:TABLO_HUCRE_EN_COK] for h in r] for r in satir],
                    toplam=len(p.get("satirlar") or []), sutun_toplam=len(p.get("sutunlar") or []), kirpik=kirpik)
    if tur == "grafik":
        def sayi(v):
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15 else 0
        seriler = [{"ad": _kisa(s.get("ad"), 40), "veri": [sayi(v) for v in (s.get("veri") or [])][:60]}
                   for s in (p.get("seriler") or [])[:6] if isinstance(s, dict)]
        return dict(o, grafik=str(p.get("grafik") or "cubuk")[:8], etiketler=[_kisa(e, 24) for e in (p.get("etiketler") or [])][:60],
                    seriler=seriler, birim=_kisa(p.get("birim"), 12))
    if tur == "formul":
        return dict(o, formuller=[{"latex": _kisa(f.get("latex"), 400), "mathml": _kisa(f.get("mathml"), 6000)}
                                  for f in (p.get("formuller") or [])[:6] if isinstance(f, dict)])
    if tur == "metin":
        m = str(p.get("metin") if p.get("metin") is not None else "")
        return dict(o, metin=m[:METIN_EN_COK], kirpik=len(m) > METIN_EN_COK)
    if tur == "html":
        return yok("html")
    return yok("tur")


# ---------------------------------------------------------------------------------------------------- yerleşim (2026-12-02 gece)
# Gerçek kullanımda görüldü: Maestro aynı turda iki üç pencere açınca televizyonda yalnız tek tablo tam ekran kalıyordu (her
# pencere ayrı, tek öğelik paket gidiyordu; geniş tablo kendi sahnesini alıp sayfalanırken öbürleri görünmüyordu). Artık
# televizyon konsolda açık gösterimlerin kümesini yansıtır ve panel her değişiklikte KÜMENİN TAMAMINI ve yerleşimini yollar
# (masa_gosterim tam:true). Yerleşimi panel seçer (günlüğe yazılır, sınanır); sayfa (tv.js) yalnız çizer, hücrenin içinde
# tablo/not yine küçülür ve sayfalanır. Ölçüler 960x540 CSS (10 ayak): tam sahne ~864x330, yarım ~425x330, büyük ~505x330,
# küçük (ana_iki sağı, 2x2 hücresi) ~340-425x150, üçte bir ~278x330.
#   tek        1 öğe tam sahne
#   yan_yana   2 öğe
#   ana_iki    3 öğe: bir büyük (solda, iki satır boyu) + iki küçük (sağda üst üste)
#   uc_sutun   3 öğe, üçü de dar sütuna uygunsa (kısa not, 1-2 sütunlu tablo, formül, gösterilemiyor kartı)
#   izgara_2x2 4 öğe, dördü de küçük hücreye sığıyorsa
#   sirali     birden çok sahne sırayla döner: tek başına sahne isteyen öğe (video, ses, geniş tablo, uzun not, kalabalık
#              grafik) kendi sahnesinde, kalanlar en çok 4'lü dengeli sahnelerde; alt şerit "1/3 · Tablo: …" ve öbürlerinin adı
YERLESIM_ADLARI = ("tek", "yan_yana", "ana_iki", "uc_sutun", "izgara_2x2", "sirali")
SAHNE_EN_COK = 4
_SINIF_AGIRLIK = {"hafif": 0, "orta": 1, "genis": 2, "medya": 3}


def tablo_genislik_tahmini(sutunlar, satirlar):
    """Tablonun 16 px yazıdaki kaba genişliği (CSS px; tv.js tvGenisMi ile aynı formül: ~8 px/harf, başlık iki satıra, hücre üç
    satıra sarılır, hücre başına 20 px dolgu)."""
    t = 0.0
    for j, s in enumerate(sutunlar or []):
        en = len(str(s)) / 2
        for r in satirlar or []:
            h = r[j] if isinstance(r, list) and j < len(r) else ""
            en = max(en, min(len(str(h if h is not None else "")) / 3, 26))
        t += 20 + 8 * en
    return t


def gosterim_sinifi(o):
    """Öğenin yer ihtiyacı: (sınıf, dar). sınıf: "medya" (video/ses: tek başına, bir kez oynar), "genis" (tam sahne ister),
    "orta" (en az yarım ekran), "hafif" (küçük hücreye sığar). dar: üçlü sütuna (~278 px) uygun."""
    tur = (o or {}).get("tur")
    if tur in ("video", "ses"):
        return "medya", False
    if tur == "tablo":
        sut, sat = o.get("sutunlar") or [], o.get("satirlar") or []
        g = tablo_genislik_tahmini(sut, sat)
        harf = sum(len(str(h if h is not None else "")) for r in sat if isinstance(r, list) for h in r)   # sarılınca yükseklik
        if g > 400 or len(sat) > 8 or harf > 600:
            return "genis", False
        return ("hafif" if g <= 330 and len(sat) <= 4 and harf <= 160 else "orta"), (g <= 250 and len(sut) <= 2 and len(sat) <= 12)
    if tur == "metin":
        m = str(o.get("metin") or "")
        satir = m.count("\n") + 1
        if len(m) > 700:
            return "genis", False
        return ("hafif" if len(m) <= 240 and satir <= 6 else "orta"), len(m) <= 360
    if tur == "grafik":
        seriler = o.get("seriler") or []
        nokta = max([len(s.get("veri") or []) for s in seriler if isinstance(s, dict)] or [0])
        pasta = o.get("grafik") in ("pasta", "halka")
        if len(seriler) > 3 or (pasta and nokta > 8):
            return "genis", False
        return ("hafif" if (pasta and nokta <= 6) or (len(seriler) <= 2 and nokta <= 8) else "orta"), False
    if tur == "formul":
        n = len(o.get("formuller") or [])
        return ("hafif" if n <= 2 else "orta"), n <= 3
    if tur == "gorsel":
        return "hafif", False                     # görsel ölçeklenir; en-boy oranı bilinmediği için dar sütuna konmaz
    return "hafif", True                          # "yok" (gösterilemiyor kartı)


def _agirlik(o):
    """Üçlünün büyük hücresine aday: içeriği en kalabalık olan (tablo hücre sayısı, not uzunluğu, grafik noktası)."""
    tur = o.get("tur")
    if tur == "tablo":
        return len(o.get("satirlar") or []) * max(1, len(o.get("sutunlar") or []))
    if tur == "metin":
        return len(str(o.get("metin") or "")) / 30
    if tur == "grafik":
        return sum(len(s.get("veri") or []) for s in (o.get("seriler") or []) if isinstance(s, dict))
    return {"gorsel": 12, "formul": 4}.get(tur, 1)


def _sahne_gecerli(siniflar):
    """Bir sahnedeki durağan öğelerin sınıfları: 2'ye dek her şey; 3'te en çok bir "orta" (büyük hücreye); 4'te yalnız hafif."""
    n, orta = len(siniflar), siniflar.count("orta")
    return n <= 2 or (n == 3 and orta <= 1) or (n == 4 and orta == 0)


def _sahnelere_bol(ogeler, siniflar):
    """Durağan öğeleri sırayı koruyarak en az sahneye böler; aynı sahne sayısıyla dengeli bölüm (4+1 yerine 3+2) geçerliyse o."""
    gruplar, g = [], []
    for o in ogeler:
        if g and (len(g) >= SAHNE_EN_COK or not _sahne_gecerli([siniflar[x["id"]] for x in g + [o]])):
            gruplar.append(g)
            g = []
        g.append(o)
    if g:
        gruplar.append(g)
    k, n = len(gruplar), len(ogeler)
    if k > 1:
        dengeli, i = [], 0
        for x in range(k):
            b = n // k + (1 if x < n % k else 0)
            dengeli.append(ogeler[i:i + b])
            i += b
        if all(_sahne_gecerli([siniflar[o["id"]] for o in d]) for d in dengeli):
            return dengeli
    return gruplar


def _sahne(ogeler, siniflar, darlar):
    n = len(ogeler)
    if n == 1:
        return {"duzen": "tek", "ogeler": [ogeler[0]["id"]]}
    if n == 2:
        return {"duzen": "yan_yana", "ogeler": [o["id"] for o in ogeler]}
    if n == 4:
        return {"duzen": "izgara_2x2", "ogeler": [o["id"] for o in ogeler]}
    if all(darlar[o["id"]] for o in ogeler):
        return {"duzen": "uc_sutun", "ogeler": [o["id"] for o in ogeler]}
    # ana_iki: büyük hücre önce ("orta" varsa o, yoksa en kalabalık; eşitlikte ilki), küçükler sırasıyla
    buyuk = max(range(n), key=lambda i: (siniflar[ogeler[i]["id"]] == "orta", _agirlik(ogeler[i]), -i))
    return {"duzen": "ana_iki", "ogeler": [ogeler[buyuk]["id"]] + [o["id"] for i, o in enumerate(ogeler) if i != buyuk]}


def gosterim_yerlesimi(ogeler):
    """Televizyondaki öğelerin (sıra: açılış sırası) yerleşimi: {"ad", "sahneler": [{"duzen", "ogeler": [kimlik], "tek_basina"}]}.
    Tek başına sahne isteyenler (medya, geniş) kendi sahnesinde; kalan durağanlar en çok 4'lü geçerli sahnelerde (2'ye dek her
    şey, 3'te büyük hücreye bir "orta", 4'te yalnız küçük hücreye sığanlar). Sahneler ilk öğelerinin sırasıyla dizilir."""
    ogeler = [o for o in (ogeler or []) if isinstance(o, dict) and o.get("id")]
    if not ogeler:
        return {"ad": "bos", "sahneler": []}
    sira = {o["id"]: i for i, o in enumerate(ogeler)}
    sinif, dar = {}, {}
    for o in ogeler:
        sinif[o["id"]], dar[o["id"]] = gosterim_sinifi(o)
    sahneler = []
    for o in ogeler:
        if sinif[o["id"]] in ("medya", "genis"):
            sahneler.append({"duzen": "tek", "ogeler": [o["id"]], "tek_basina": True})
    duragan = [o for o in ogeler if sinif[o["id"]] not in ("medya", "genis")]
    for g in (_sahnelere_bol(duragan, sinif) if duragan else []):
        s = _sahne(g, sinif, dar)
        s["tek_basina"] = False
        sahneler.append(s)
    sahneler.sort(key=lambda s: min(sira[k] for k in s["ogeler"]))
    return {"ad": sahneler[0]["duzen"] if len(sahneler) == 1 else "sirali", "sahneler": sahneler}


def yerlesim_ozeti(yerlesim, ogeler):
    """Günlük için: "yan_yana(tablo,metin)" ya da "sirali[tek(tablo) | yan_yana(metin,grafik)]"."""
    tur = {o.get("id"): o.get("tur", "?") for o in (ogeler or []) if isinstance(o, dict)}
    parca = ["%s(%s)" % (s["duzen"], ",".join(tur.get(k, "?") for k in s["ogeler"])) for s in (yerlesim or {}).get("sahneler") or []]
    if not parca:
        return "bos"
    return parca[0] if len(parca) == 1 else "sirali[%s]" % " | ".join(parca)


def gosterim_olayi(ogeler, neden, odak=()):
    """Televizyona giden olay (yalnız televizyon bağlantılarına, doğrudan; yayına girmez). 2026-12-02 gece: kümenin TAMAMI
    (tam: sayfa önceki öğeleri bununla değiştirir; kayıp ya da sıra dışı olay bayat pano bırakmaz), panelin seçtiği yerleşim ve
    odak (yeni gelen öğeler: sayfa o sahneye geçer; video oynuyorsa bitince)."""
    ogeler = list(ogeler)[-GOSTERIM_EN_COK:]
    kimlik = {o.get("id") for o in ogeler}
    return {"t": "masa_gosterim", "tam": True, "ogeler": ogeler, "neden": neden, "yerlesim": gosterim_yerlesimi(ogeler),
            "odak": [k for k in odak if k in kimlik]}


def gosterim_paketi(pencereler, an_harita, tur_harita=None, en_cok=GOSTERIM_EN_COK, hepsi=False):
    """"Bunu televizyonda göster": en son açılan pencere ve onunla AYNI TURDA açılanlar (en yenisi önde, en çok `en_cok`).
    Aynı tur, turun kimliğiyle bulunur (2026-12-02 sınaması H3: 30 sn'lik zaman penceresi önceki turun, televizyonda zaten
    kapanmış tablosunu da yolluyordu). Son pencerenin turu bilinmiyorsa (tur dışında açıldı) yalnız o gider.
    hepsi=True ("bunları / hepsini televizyonda göster", 2026-12-02 gece): açık pencerelerin tamamı (en yenisi önde).
    pencereler: kimlik → pencere; an_harita: kimlik → açılış anı; tur_harita: kimlik → tur numarası (None: bilinmiyor)."""
    l = [(an_harita.get(k, 0.0), k) for k in pencereler if not (pencereler[k] or {}).get("yalniz_konsol")]   # kamera/nöbet pencereleri televizyona gitmez
    if not l:
        return []
    l.sort(reverse=True)
    if hepsi:
        return [pencereler[k] for _, k in l][:en_cok]
    tur = (tur_harita or {}).get(l[0][1])
    if tur is None:
        return [pencereler[l[0][1]]]
    return [pencereler[k] for _, k in l if (tur_harita or {}).get(k) == tur][:en_cok]


def gosterim_suresi_coz(deger, varsayilan=30):
    """MAESTRO_TV_GOSTERIM_DK: hiç değişmeyen gösterim kaç dakika sonra televizyondan kalkar (0: kalkmaz; konsolda açık kalır)."""
    try:
        v = float(str(deger).strip().replace(",", "."))
    except (TypeError, ValueError):
        return varsayilan * 60.0
    return max(0.0, v) * 60.0
