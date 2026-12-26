"""Masa olaylarını bu istemcinin konuşma turu açısından yorumlar (saf mantık: ağ, ses ve ekran yok).

Panel tek bir Claude oturumunu bütün bağlantılarla paylaşır: konsoldan yazılan söz ve onun yanıtı da bu
bağlantıya gelir. Bu yüzden istemci kendi sözünün panelde yayınlanmasını ("kullanici" olayı, masa alanı bizim
ajan kimliğimiz ve metni bizim sözümüz) bekler; ondan önceki delta/ses/bitti başka bir tura aittir ve yok sayılır.

Olaylar (panel → masa, masa.olay_suz sonrası):
  gecmis {olaylar:[], mesgul}          bağlanınca; mesgul: panel başka bir turu işliyor (söz sıraya girer)
  masa_durum {ad, onay_sozleri, ...}   bağlanınca; bilgi
  kullanici {metin, sesli, masa?}      bir söz yayınlandı (masa: gönderen masa ajanı)
  dusunuyor | delta {metin} | ara_soz {metin} | kendiliginden | bitti {hata, ...}
  ses {sira, boyut, masa?, veri}       mp3 (sira ≥ 0 yanıt; -1 masaya özel: kart okuma, karşılama)
  onay {id, arac, komut, aciklama, masa:{tur, ...}, posta?}   bekleyen izin kartı (masa biçimi)
  onay_sonuc {id, karar, kaynak}       kart kapandı
  masa_posta {id, tid, durum, konu}    posta taslağı kartı
  hata {metin}                         panel hatası (ör. "kuyruk dolu, önceki iş bitsin")
  masa_sira {n}                        Maestro meşgul: sözümüz sırada, önünde n iş (panel.masa_ileti;
                                       yalnız bu bağlantıya, sözü gönderir göndermez)
  masa_soylendi {kod, metin}           panelin bu bağlantıya söylettiği SABİT cümle (onay_telefonda, veda …);
                                       sesi ya ayrıca (ses masa="soyle", kod) ya da turun seslendirme sırasında gelir
  masa_soylenemedi {kod}               cümlenin sesi üretilemedi (bilgi)
  masa_cift {neden, kazanan, ad, kazandi, metin|tur_metni}   (hitapla devir) iki cihaz aynı sözü
                                       duydu, tek tur sayıldı. kazandi=false: tur başka cihazda (sessizce bırak);
                                       kazandi=true: başka cihazın başlattığı tur bize geçti (kendi turumuz sayılır)
  kullanici.karakter, ses.karakter     yanıtı veren karakter ("maestro" | "sensei"); ses başlığında yalnız "sensei"
  sistem, oto, sifirlandi, masa_karsilama, masa_kart_okundu, masa_onay_red ...   bilgi
  Bilinmeyen olay ve alanlar yok sayılır (panel istemciden önce güncellenebilir).

Çıktı: isle() her olay için eylem listesi döndürür (demetler):
  ("tur_basladi",)            kendi sözümüzün yankısı geldi; Maestro işe başladı
  ("dusunuyor",)              Maestro düşünüyor (yeni bir aşama)
  ("yanit", metin)            yanıtın o ana dek birikmiş metni (son YANIT_EN_COK karakter)
  ("ara_soz", metin)          uzun işte "devam ediyorum" cümlesi
  ("ses", olay)               çalınacak ses
  ("onay", id, konu)          onay kartı geldi (yalnız gösterilir)
  ("onay_kapandi", id, karar) kart kapandı
  ("panel_hatasi", metin)     tur sürerken gelen panel hatası (ölümcül değil)
  ("reddedildi", metin)       söz panelde işlenmeden reddedildi (ölümcül)
  ("tur_bitti", hatali)       bizim turumuz (ya da ardından gelen kendiliğinden tur) bitti
  ("sirada", n)               sözümüz sırada (önünde n iş); yankı henüz gelmedi
  ("soylendi", kod, metin)    panelin sabit cümlesi (altyazı olarak gösterilir)
  ("karakter", k)             turu yanıtlayan karakter ("maestro" | "sensei"; yankıdaki ya da bitti'deki alan)
  ("yabanci_ses", olay, metin)  başka cihazın SENSEI turunun sesi bize yönlendi (ses.karakter=sensei): çalınır,
                              altyazı o turun yanıt metni (bağlantı açıkken; tur bizim değil)
  ("cift", kazandi, neden, metin)   çift söz: kazandi False → tur başka cihazda (sessizce bırak); True → tur bize geçti
"""

KARAKTERLER = ("maestro", "sensei")

YANIT_EN_COK = 600
KONU_EN_COK = 120


def _tek_satir(s, en_cok):
    s = " ".join(str(s if s is not None else "").split())
    return s if len(s) <= en_cok else s[: en_cok - 1].rstrip() + "…"


def kart_konusu(o):
    """Onay kartının ekranda gösterilecek kısa adı."""
    if o.get("t") == "masa_posta" or isinstance(o.get("posta"), dict):
        p = o.get("posta") if isinstance(o.get("posta"), dict) else o
        konu = p.get("konu")
        kime = p.get("kime") if isinstance(p.get("kime"), list) else []
        parca = ["Posta"]
        if kime:
            parca.append("→ " + ", ".join(str(x) for x in kime[:2]) + (" …" if len(kime) > 2 else ""))
        if konu:
            parca.append("· " + str(konu))
        return _tek_satir(" ".join(parca), KONU_EN_COK)
    arac = _tek_satir(o.get("arac") or "iş", 40)
    ayrinti = o.get("aciklama") or o.get("komut") or ""
    return _tek_satir(f"{arac}: {ayrinti}" if ayrinti else arac, KONU_EN_COK)


class TurIzleyici:
    def __init__(self, ajan_id, soz):
        self.ajan_id = ajan_id
        self.soz = " ".join(str(soz).split())[:8000]
        self.bizim = False          # kendi sözümüzün yankısı geldi
        self.ilgili = False         # şu an süren panel turu bizi ilgilendiriyor (bizim tur ya da ardından kendiliğinden)
        self.acik_tur = False       # ilgili tur sürüyor (bitti gelmedi)
        self.bitti = False          # bizim turumuz en az bir kez bitti
        self.hatali = False
        self.yanit = ""             # süren ilgili turun metni
        self.tum_yanit = ""         # bütün ilgili turların metni (özet için)
        self.kartlar = {}           # id -> konu (bekleyen onay kartları)
        self.panel_mesgul = None    # bağlanınca panel meşgul müydü
        self.panel_hatalari = []
        self.yok_sayilan = 0        # başka tura ait olduğu için yok sayılan olay sayısı
        self.sira = None            # masa_sira: sözümüzün önündeki iş sayısı (sıraya girdiyse)
        self.yabanci = False        # süren panel turu başka cihazın SENSEI'ye hitap eden turu
        self.yabanci_yanit = ""     # o turun yanıt metni (sesi bize gelirse altyazı)
        self._yeniden = False

    def yeniden_baglandi(self):
        """Bağlantı koptu ve yeniden açıldı: aradaki olaylar kayıp. Sonraki gecmis.mesgul turun bitip bitmediğini
        söyler (isle bakar)."""
        self._yeniden = True

    def isle(self, o):
        t = o.get("t")
        e = []
        if t == "gecmis":
            mesgul = bool(o.get("mesgul"))
            if self.panel_mesgul is None:
                self.panel_mesgul = mesgul
            if self._yeniden:
                self._yeniden = False
                if self.acik_tur and not mesgul:          # tur biz yokken bitmiş
                    e += self._bitir(False)
        elif t == "kullanici":
            bizden = o.get("masa") == self.ajan_id and " ".join(str(o.get("metin") or "").split()) == self.soz
            if bizden and not self.bizim:
                self.bizim = self.ilgili = self.acik_tur = True
                self.yabanci = False
                self.yanit = ""
                e.append(("tur_basladi",))
                if o.get("karakter") in KARAKTERLER:
                    e.append(("karakter", o["karakter"]))
            else:
                self.ilgili = False                        # başka birinin sözü (konsol): o tur bizim değil
                self.yok_sayilan += 1
                # başka cihazın SENSEI'ye hitap eden turu: panel sesini bu cihaza yollayabilir (yanıtı biz çalarız)
                self.yabanci = o.get("karakter") == "sensei" and not bizden
                self.yabanci_yanit = ""
        elif t == "kendiliginden":
            if self.bizim:                                 # bizim turumuzdan sonra kendiliğinden tur: bağlıyken dinlenir
                self.ilgili = self.acik_tur = True
                self.yanit = ""
                e.append(("dusunuyor",))
            else:
                self.yok_sayilan += 1
        elif t in ("dusunuyor", "delta", "ara_soz", "bitti", "ses"):
            masaya_ozel = t == "ses" and o.get("masa") in ("kart", "karsilama", "soyle")
            if not (self.ilgili or masaya_ozel):
                # başka cihazın SENSEI turu: sesi SENSEI'ye yönlenir (ses.karakter=sensei)
                if t == "delta" and self.yabanci:
                    self.yabanci_yanit = (self.yabanci_yanit + str(o.get("metin") or ""))[-4000:]
                elif t == "ses" and o.get("karakter") == "sensei" and isinstance(o.get("veri"), (bytes, bytearray)) \
                        and o["veri"]:
                    e.append(("yabanci_ses", o, self.yabanci_yanit[-YANIT_EN_COK:]))
                    return e
                elif t == "bitti":
                    self.yabanci = False
                self.yok_sayilan += 1
                return e
            if t == "dusunuyor":
                e.append(("dusunuyor",))
            elif t == "delta":
                parca = str(o.get("metin") or "")
                self.yanit = (self.yanit + parca)[-4000:]
                self.tum_yanit = (self.tum_yanit + parca)[-8000:]
                e.append(("yanit", self.yanit[-YANIT_EN_COK:]))
            elif t == "ara_soz":
                e.append(("ara_soz", _tek_satir(o.get("metin"), 200)))
            elif t == "ses":
                if isinstance(o.get("veri"), (bytes, bytearray)) and o["veri"]:
                    e.append(("ses", o))
            elif t == "bitti":
                if o.get("karakter") in KARAKTERLER and self.bizim:
                    e.append(("karakter", o["karakter"]))
                e += self._bitir(bool(o.get("hata")))
        elif t == "onay":
            kimlik = o.get("id")
            if isinstance(kimlik, str) and not o.get("oto"):
                yeni = kimlik not in self.kartlar
                self.kartlar[kimlik] = kart_konusu(o)
                if yeni:
                    e.append(("onay", kimlik, self.kartlar[kimlik]))
        elif t == "masa_posta":
            kimlik = o.get("id") if isinstance(o.get("id"), str) else ("posta:" + str(o.get("tid") or ""))
            if o.get("durum") == "bekliyor":
                yeni = kimlik not in self.kartlar
                self.kartlar[kimlik] = kart_konusu(o)
                if yeni:
                    e.append(("onay", kimlik, self.kartlar[kimlik]))
            elif o.get("durum") not in ("gonderiliyor", "isleniyor") and kimlik in self.kartlar:
                del self.kartlar[kimlik]
                e.append(("onay_kapandi", kimlik, str(o.get("durum") or "")))
        elif t == "onay_sonuc":
            kimlik = o.get("id")
            if kimlik in self.kartlar:
                del self.kartlar[kimlik]
                e.append(("onay_kapandi", kimlik, str(o.get("karar") or "")))
        elif t == "masa_sira":
            n = o.get("n")
            if isinstance(n, int) and not isinstance(n, bool) and n > 0 and not self.bizim:
                self.sira = n
                e.append(("sirada", n))
        elif t == "masa_cift":
            if not self.bizim:
                kazandi = o.get("kazandi") is True
                metin = _tek_satir(o.get("metin") or o.get("tur_metni") or "", 200)
                e.append(("cift", kazandi, str(o.get("neden") or "")[:40], metin))
                if kazandi:                         # başka cihazın turu bize devredildi: bizim tur sayılır
                    tur_metni = " ".join(str(o.get("tur_metni") or "").split())[:8000]
                    if tur_metni:
                        self.soz = tur_metni
                    self.bizim = self.ilgili = self.acik_tur = True
                    self.yanit = ""
                    e.append(("tur_basladi",))
        elif t == "masa_soylendi":
            metin = _tek_satir(o.get("metin"), 200)
            if metin:
                e.append(("soylendi", str(o.get("kod") or "")[:40], metin))
        elif t == "hata":
            metin = _tek_satir(o.get("metin") or "Maestro hata bildirdi", 200)
            if not self.bizim:
                # sözümüz henüz yayınlanmadı: hata ona ait (kuyruk dolu ve benzeri; masa_ileti)
                e.append(("reddedildi", metin))
            else:
                self.panel_hatalari.append(metin)
                e.append(("panel_hatasi", metin))
        return e

    def _bitir(self, hatali):
        if not self.acik_tur:
            return []
        self.acik_tur = self.ilgili = False
        self.hatali = self.hatali or hatali
        self.bitti = True
        return [("tur_bitti", hatali)]
