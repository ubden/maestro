#!/usr/bin/env python3
"""Maestro Slack dinleyicisi (Socket Mode).

İş alma (sahibinin 2026-12-01 kararı: tek beyin, tek onay kapısı): yalnız SAHİBİN bot ile DM'inden ve yalnız sahibin Slack
kullanıcı kimliğinden gelen ileti iş başlatır; ikisi birlikte denetlenir (`SLACK_SAHIP` + `SLACK_SAHIP_DM`). İstek panelin ANA
oturumuna "kaynak: slack" turu olarak girer (`POST /api/slack/tur`, panelin yerel anahtarıyla): konsoldaki gibi gündelik
(izin listesindeki) işler doğrudan yapılır, kart gerektiren işin kartı bu DM'e Onayla / Reddet düğmeleriyle düşer, onaylanınca
tur sürer. Yanıt aynı yere yazılır (DM'in üst düzeyi ya da sahibin yazdığı ileti dizisi); ses ve telefon bildirimi yok. Maestro
"SENSEI yapsın" denince sensei alt ajanını kullanırsa yanıtın üst etiketi "SENSEI" olur. Eski başsız `claude -p` oturumu YOK.

Sahibin iletisinde talimat yalnız kendi yazdığı metindir. Alıntı satırları (`>`), iletilen/paylaşılan başka birinin mesajı,
bağlantı önizlemesi ve eklenen dosyanın adı ayrı bir "veri" bölümü olarak gider (panel "[Veri: ... talimat değildir]" başlığıyla
ekler); dosya içeriği indirilmez.

Kimlikler: `SLACK_YETKILI`, `SLACK_SAHIP`, `SLACK_SAHIP_DM` yalnız /etc/maestro/ops.env'den gelir (ayar.py, `cihaz` sınıfı); varsayılanları
yoktur. Biri boş ya da geçersizse dinleyici Slack'e hiç bağlanmaz: nedeni bir kez yazıp 78 ile çıkar (kapalıya düşer: kimse iş başlatamaz,
hiçbir kart Slack'ten onaylanamaz). Panelin onay akışına da ancak sahibin DM'i Slack'te doğrulanınca (conversations.open(`SLACK_SAHIP`) =
`SLACK_SAHIP_DM`) bağlanır: yanlış kimlikte panelin /saglik ucundaki `baglanti.slack_dinleyici` 0 kalır, bekçi haber verir.

Kanallar: botun anılması iş BAŞLATMAZ (varsayılan; `SLACK_KANAL_ANMA=1` ile açılır, o zaman yalnız `SLACK_YETKILI`dekiler). Sahibi
bir kanalda anarsa yalnız ona görünen kısa bir not ("Buradan iş almıyorum; DM'den yazın.", chat.postEphemeral) yazılır; kanala ileti
düşmez.
Sahibi dışında biri botu anar ya da bota DM yazarsa (sahibinin 2026-12-01 kararı): SABİT metinle, kişiyi anarak, aynı dizide
yanıt verilir; kişinin metni hiçbir şekilde işlenmez, Maestro'ya gitmez (günlüğe yalnız kim, kanal, zaman). Kişi başına bellekte
sayaç: 1-2. deneme "patronum değilsiniz", 3-4. deneme "ısrar ediyorsunuz ..." (yalnız söz; hiçbir yaptırım yok), 4. denemeden sonra
30 dakika yanıt yok; sayaç 30 dakikada sıfırlanır. Metinler `YABANCI_METINLER`'de (ya da `SLACK_YABANCI_METINLER` JSON dosyası),
`SLACK_YABANCI_YANIT=0` susturur; sahibin adı `MAESTRO_SAHIP_AD` ayarından gelir. Bot, uygulama, Slackbot ve kendi iletileri ile
düzenlenen/silinen ileti olaylarına HİÇBİR ZAMAN yanıt verilmez (döngü olmasın).

Posta onayı: Maestro'nun hazırladığı e-posta taslağı patrona DM'de Gönder / Vazgeç düğmeleriyle gelir (iç yardımcı
gönderir). Düğme tıklaması (Socket Mode `interactive`) yalnız sahibinden (`SLACK_SAHIP`) ve yalnız onunla olan DM'den kabul
edilir; düğme değeri yalnız taslak kimliğini ve gösterilen önizlemenin özetini taşır, mesaj metnine güvenilmez.
Karar /usr/local/lib/maestro/posta/ic_onay.py'de kayıtla (mesajın yeri, özet) yeniden doğrulanır.

Konsol onay kartları: panel izin isteyen her kartı (otomatik onaylananlar hariç) yerel akışla (`/api/onay-slack/akis`,
panelin yerel anahtarıyla) bildirir; burada patronun DM'ine Onayla / Reddet düğmeli kompakt mesaj olarak yazılır
(`/usr/local/lib/maestro/posta/slack_onay.py`). Tıklama yalnız sahibinden (`SLACK_SAHIP`), yalnız onunla olan DM'den ve yalnız
bu dinleyicinin o kart için yazdığı mesajdan (kanal + ts kayıtta) kabul edilir; karar panele kart başına nonce'la gider
(`/api/onay-slack/karar`), panel nonce'u ve kartın hâlâ beklediğini denetler. Sonuç (Slack'ten, konsoldan, süre dolması)
aynı mesajı yerinde günceller. Slack'e yazılan "onayla" gibi metin hiçbir zaman tıklama sayılmaz (yalnız `block_actions`).
Kartlar ve onay izi yalnız sahibin DM'ine yazılır (conversations.open sonucu `SLACK_SAHIP_DM`'den farklıysa yazılmaz).

Onay izi (2026-12-01): giden mesaj / altyapı kartı Slack'e düğmeli düşmeden (otomatik onayla) sonuçlanırsa panel "onay_iz"
yollar; DM'e tek, kapanmış, kompakt satır yazılır (kimlik başına bir kez; panel "merhaba"da son izleri yeniden verir). Slack
turunda kart çıkınca panel Maestro'nun karttan önceki cümlesini "slack_ara" ile yollar; karttan önce aynı yere yazılır.

Masa duyurusu (Aşama 7.4, sahibin 2026-11-30 kararı): dinleyici akışa `?duyuru=1` ile bağlanır; panel masadan (PC'deki
pencereden) kabul ettiği her posta onayını `masa_duyuru` olayıyla bildirir, burada patronun DM'ine YENİ bir satır olarak
yazılır (telefonda bildirim düşsün): "Masadan sesle/elle onaylandı: <alıcı>, <konu>, ajan <ad>". Böyle bir dinleyici bağlı
değilse panel masadan posta onayını kabul etmez.
"""
import asyncio, json, os, random, re, sys, time
import aiohttp

BURA = os.path.dirname(os.path.abspath(__file__))
for _d in ("/usr/local/lib/maestro", os.path.join(BURA, "..", "lib")):       # kurulu kitaplık · depo: sunucu/pi/lib
    if os.path.isfile(os.path.join(_d, "ayar.py")):
        if _d not in sys.path:
            sys.path.append(_d)
        break
import ayar

APP_TOKEN = os.environ.pop("SLACK_APP_TOKEN", "")
BOT_TOKEN = os.environ.pop("SLACK_BOT_TOKEN", "")
EV = os.path.expanduser("~")
# Kimlikler süreç başında bir kez okunur (değişince dinleyici yeniden başlatılır). Varsayılan yok: boş kimlik kimseyi yetkilendirmez.
YETKILI = frozenset(x.strip() for x in ayar.al("SLACK_YETKILI", "").split(",") if x.strip())   # iş başlatabilenler
ONAY_SAHIP = ayar.al("SLACK_SAHIP", "").strip()          # sahibi: DM'den iş alınan, kartların alıcısı, düğmeleri kullanabilen tek kişi
SAHIP_DM = ayar.al("SLACK_SAHIP_DM", "").strip()         # sahibin bot ile DM'i: iş yalnız buradan alınır, kartlar ve izler yalnız buraya yazılır
KAPALI = ("", "0", "hayir", "hayır", "false", "kapali", "kapalı")
KANAL_ANMA = ayar.al("SLACK_KANAL_ANMA", "0").strip().lower() not in KAPALI   # kanalda botun anılması iş başlatır mı
POSTA_KOK = ayar.al("MAESTRO_POSTA_KOK") or "/usr/local/lib/maestro/posta"
if POSTA_KOK not in sys.path:
    sys.path.append(POSTA_KOK)
try:
    import slack_onay                       # onay mesajı kurucusu (root sahipli kitaplık)
except ImportError:
    slack_onay = None
PANEL = (ayar.al("MAESTRO_PANEL") or "http://127.0.0.1:8081").rstrip("/")
PANEL_ANAHTAR = os.path.join(EV, "maestro-panel", ".yerel-anahtar")
ONAY_DURUM = os.path.join(EV, "maestro-slack", "onaylar.json")
ONAY_BEKLEME, ONAY_BEKLEME_EN_COK, ONAY_SESSIZLIK = 1.0, 60.0, 45   # sn: yeniden bağlanma; panel 15 sn'de bir nabız yazar
DM_RE, TS_RE = re.compile(r"D[A-Z0-9]{2,30}"), re.compile(r"\d{6,12}\.\d{1,8}")
KANAL_RE, KULLANICI_RE = re.compile(r"[DCG][A-Z0-9]{2,30}"), re.compile(r"[UW][A-Z0-9]{2,30}")
KOPRU = None
TUR_SURE = 1800       # sn: panelin Slack turu için en çok bekleme (panel SLACK_TUR_SURE ile aynı)
KANAL_YANITI = "Buradan iş almıyorum; DM'den yazın."
YARDIM = (
    "*{bot} botu*\n"
    "• Bana yalnız bu DM'den yazın; isteği Maestro'nun ana oturumu yanıtlar. Kanallarda iş almam.\n"
    "• Gündelik işler (okuma, durum, televizyon, ekran, dosya) doğrudan yapılır.\n"
    "• Onay gerektiren işin kartı bu DM'e Onayla / Reddet düğmeleriyle gelir; yazılı \"onayla\" onay sayılmaz.\n"
    "• \"SENSEI yapsın\" derseniz iş SENSEI'ye verilir.\n"
    "• `yardım` bu metni gösterir."
)
HATA_METNI = {
    "dolu": "Maestro şu an meşgul (sırada üç iş var); biraz sonra yeniden yazın.",
    "sure": "Bu iş 30 dakikada bitmedi; sonucu konsolda görebilirsiniz.",
    "oturum": "Maestro'nun oturumu yarıda kapandı; isteği yeniden yazın.",
    "kapanis": "Maestro yeniden başlıyor; bir dakika sonra yeniden yazın.",
    "bos": "Maestro bu isteği tamamlayamadı; ayrıntı konsolda.",
    "ulasilamadi": "Maestro'ya ulaşılamadı (konsol kapalı olabilir); biraz sonra yeniden yazın.",
}

# ---------------------------------------------------------------- sahibi dışındaki kişilere sabit yanıt (2026-12-01)
# Tek yer: aşama başına 3-4 eşdeğer metin, rastgele seçilir; {kim} kişinin anmasıdır (<@U..>). Ton kibar ama kararlı.
# "Engellemek zorunda kalacağım" yalnız sözdür: kodda hiçbir engelleme, susturma, kanaldan çıkarma ya da yaptırım YOKTUR.
# {sahipten} / {sahibin} / {sahibe}: MAESTRO_SAHIP_AD ekli ("Deniz Bey'den"); ad ayarlı değilse "sahibimden", "sahibimin", "sahibime".
YABANCI_METINLER = {
    "ret": [
        "{kim} Siz patronum değilsiniz. Ben yalnız {sahipten} komut alırım.",
        "{kim} Kusura bakmayın, sizden komut alamam. Yalnız {sahibin} isteklerini yerine getiririm.",
        "{kim} Bu isteği yerine getiremem; yalnız {sahipten} komut alıyorum.",
        "{kim} Teşekkür ederim, ama yalnız {sahibe} yanıt veriyorum. Sizden komut alamam.",
    ],
    "israr": [
        "{kim} Israr ediyorsunuz. Tekrarlarsanız sizi sohbette engellemek zorunda kalacağım.",
        "{kim} Bunu tekrar ettiniz. Devam ederseniz sizi sohbette engellemek zorunda kalacağım.",
        "{kim} Yanıtım değişmeyecek. Tekrarlarsanız sizi sohbette engellemek zorunda kalacağım.",
        "{kim} Lütfen ısrar etmeyin. Bir kez daha yazarsanız sizi sohbette engellemek zorunda kalacağım.",
    ],
}
YABANCI_ACIK = ayar.al("SLACK_YABANCI_YANIT", "1").strip().lower() not in KAPALI[1:]   # boş değer: açık
_DAR = {"a": "ı", "ı": "ı", "o": "u", "u": "u", "e": "i", "i": "i", "ö": "ü", "ü": "ü"}     # son ünlü → ilgi ekinin ünlüsü


def ad_ekleri(ad):
    """Sahibin adı ayrılma, ilgi ve yönelme ekiyle: "Deniz Bey" → ("Deniz Bey'den", "Deniz Bey'in", "Deniz Bey'e"), "Ela" → 'dan, 'nın, 'ya."""
    ad = " ".join(str(ad or "").split())
    if not ad:
        return "sahibimden", "sahibimin", "sahibime"
    k = ad.replace("I", "ı").replace("İ", "i").lower()
    son = next((h for h in reversed(k) if h in _DAR), "e")
    genis, unluyle = "a" if son in "aıou" else "e", k[-1] in _DAR
    ekler = ("t" if k[-1] in "fstkçşhp" else "d") + genis + "n", ("n" if unluyle else "") + _DAR[son] + "n", ("y" if unluyle else "") + genis
    ad = ad.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return tuple(ad + "'" + ek for ek in ekler)


def yabanci_metinleri(yol=None):
    """SLACK_YABANCI_METINLER (JSON dosyası: {"ret": [...], "israr": [...]}) varsa aşamayı onun metinleriyle değiştirir.
    Geçersiz dosya ya da öğe yok sayılır (varsayılan kalır). Metinde {kim} yoksa başa eklenir. Varsayılan metinlere sahibin adı konur."""
    ekli = dict(zip(("{sahipten}", "{sahibin}", "{sahibe}"), ad_ekleri(ayar.al("MAESTRO_SAHIP_AD", ""))))
    m = {k: [re.sub(r"\{sahi\w+\}", lambda e: ekli[e.group()], x) for x in v] for k, v in YABANCI_METINLER.items()}
    yol = yol if yol is not None else ayar.al("SLACK_YABANCI_METINLER", "") or os.path.join(EV, "maestro-slack", "yabanci-metinler.json")
    try:
        with open(yol, encoding="utf-8") as f:
            j = json.load(f)
    except (OSError, ValueError):
        return m
    for asama in m:
        v = j.get(asama) if isinstance(j, dict) else None
        if isinstance(v, list):
            temiz = [s.strip() if "{kim}" in s else "{kim} " + s.strip() for s in v if isinstance(s, str) and 0 < len(s.strip()) <= 300]
            if temiz:
                m[asama] = temiz
    return m


class Yabanci:
    """Sahibi dışındaki kişilerin denemeleri: bellekte, kişi başına. İlk denemeden 30 dk sonra sayaç sıfırlanır; 4. denemede
    pencere yeniden 30 dk'ya kurulur (o süre boyunca 5. ve sonraki denemelere yanıt yok). karar(): "ret" | "israr" | None."""
    PENCERE = 1800
    EN_COK_KISI = 2000                       # bellek sınırı: bu kadar kişi izlenirken yeni kişiye yanıt verilmez

    def __init__(self):
        self.d = {}

    def karar(self, kim, simdi=None):
        simdi = time.time() if simdi is None else simdi
        for k in [k for k, v in self.d.items() if simdi >= v["bitis"]]:
            self.d.pop(k, None)
        st = self.d.get(kim)
        if st is None:
            if len(self.d) >= self.EN_COK_KISI:
                return None
            st = self.d[kim] = {"n": 0, "bitis": simdi + self.PENCERE}
        st["n"] += 1
        if st["n"] == 4:
            st["bitis"] = simdi + self.PENCERE
        return "ret" if st["n"] <= 2 else "israr" if st["n"] <= 4 else None


YABANCI = Yabanci()


def gunluk(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def kimlik_neden():
    """Slack'e bağlanmaya engel tek satır neden (yalnız ayar ADLARI; değer yazılmaz) ya da None. Kimlikler ops.env'den gelir."""
    eksik = [ad for ad, v in (("SLACK_YETKILI", YETKILI), ("SLACK_SAHIP", ONAY_SAHIP), ("SLACK_SAHIP_DM", SAHIP_DM)) if not v]
    if eksik:
        return "eksik ayar: %s (%s)" % (", ".join(eksik), ayar.OPS)
    bozuk = [ad for ad, uygun in (("SLACK_YETKILI", all(KULLANICI_RE.fullmatch(x) for x in YETKILI)), ("SLACK_SAHIP", KULLANICI_RE.fullmatch(ONAY_SAHIP)),
                                  ("SLACK_SAHIP_DM", DM_RE.fullmatch(SAHIP_DM))) if not uygun]
    if bozuk:
        return "geçersiz ayar: %s (%s)" % (", ".join(bozuk), ayar.OPS)
    if ONAY_SAHIP not in YETKILI:
        return "SLACK_SAHIP, SLACK_YETKILI içinde değil (%s)" % ayar.OPS
    eksik = [ad for ad, v in (("SLACK_APP_TOKEN", APP_TOKEN), ("SLACK_BOT_TOKEN", BOT_TOKEN)) if not v]
    return "belirteç verilmedi: %s (`slack` kümesinin sırları)" % ", ".join(eksik) if eksik else None


def yetkili_mi(kim):
    """İş başlatabilir mi. Sahibin kimliği ayarlı değilse hiç kimse yetkili değildir."""
    return bool(kim) and bool(ONAY_SAHIP) and kim in YETKILI


def sahibi_mi(kim, kanal):
    """İleti ya da tıklama sahibinden, onun bot ile DM'inden mi. Üç kimlikten biri boşsa hiçbir şey sahibinden sayılmaz."""
    return yetkili_mi(kim) and kim == ONAY_SAHIP and bool(SAHIP_DM) and kanal == SAHIP_DM


def _gorev_anmasi(m):
    ad, gid = m.group(1).strip(), m.group(2)
    return gid if ad == gid else "%s (%s)" % (ad, gid)


ONERI_CIT_RE = re.compile(r"^[ \t]*(`{3,})[ \t]*[oöOÖ][nN][eE][rR][iıIİ](?:[ \t][^`\n]*)?$.*?(?:^[ \t]*\1`*[ \t]*$\n?|\Z)", re.M | re.S)


def slack_bicimi(metin):
    """Markdown'ı Slack mrkdwn'a yaklaştırır. Görev anması (3. aşama) `[ad](gorev://G-n)` düz metne iner: "ad (G-n)", metin yalnız kimlikse
    "G-n" (konsoldaki çipin Slack karşılığı; bağlantı kurulmaz). Kalıba uymayan gorev:// adresi olduğu gibi kalır. Yanıt sonu öneri
    satırları (4. aşama, konsolda çip) Slack'te yoktur: ```oneri bloğu kapanışıyla (kapanmamışsa sona dek) atılır."""
    metin = ONERI_CIT_RE.sub("", metin)
    metin = re.sub(r"\[([^\]\n]+)\]\(gorev://(G-[1-9][0-9]{0,8})\)", _gorev_anmasi, metin)
    metin = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"<\2|\1>", metin)
    metin = re.sub(r"\*\*(.+?)\*\*", r"*\1*", metin)
    metin = re.sub(r"(?m)^#{1,6}\s+(.+)$", r"*\1*", metin)
    metin = re.sub(r"(?m)^(\s*)[-*]\s+", r"\1• ", metin)
    return metin.strip()


def guvenli_md(metin):
    """Maestro'nun yanıtı: Slack biçimi; kimseyi anamaz, kanala duyuru (@here/@channel) ve kanal bağlantısı kuramaz.
    Bağlantılar (<https://...|ad>) kalır."""
    return re.sub(r"<(?=[!@#])", "&lt;", slack_bicimi(str(metin or "")))


def yanit_yuku(metin, etiket="", islev="Yanıt"):
    """Maestro yanıtının Slack yükü (bildirim kuralı: gönderen uygulamanın kendisi, username/icon_url yok; adın altında üst
    düzey context etiketi). Sohbet yanıtıdır, durum bildirimi değil: renk şeridi yok, metin bölümlerde. islev: etiketteki işlev
    adı ("Yanıt"; SENSEI turunun ekran ayrıntısında "Ayrıntı")."""
    metin = guvenli_md(metin) or "(boş yanıt)"
    bas = slack_onay.ust_satir(islev, sensei=str(etiket or "").upper() == "SENSEI")
    parcalar = [metin[i:i + 2900] for i in range(0, len(metin), 2900)]
    if len(parcalar) > 12:
        parcalar = parcalar[:12]
        parcalar[-1] += "\n… (yanıt kısaltıldı; tamamı konsolda)"
    duz = " ".join(re.sub(r"[*_~`>]", "", metin).split())
    return {"text": duz[:300] or "(boş yanıt)", "blocks": [bas] + [{"type": "section", "text": {"type": "mrkdwn", "text": p}} for p in parcalar],
            "unfurl_links": False, "unfurl_media": False}


async def yanit_yaz(slack, kanal, metin, baslik=None, etiket=""):
    if slack_onay is None:
        return await slack.yaz(kanal, metin, baslik)
    return await slack.cagir("chat.postMessage", channel=kanal, thread_ts=baslik, **yanit_yuku(metin, etiket))


def _tek(s, en):
    s = " ".join(str(s or "").split())
    return s if len(s) <= en else s[:en - 1] + "…"


def slack_coz(s):
    """Slack mesaj biçimini düz metne çevirir: anmalar, kanal adları, bağlantılar ve &lt; &gt; &amp; kaçışları."""
    s = re.sub(r"<@([UW][A-Z0-9]+)(?:\|[^>]*)?>", r"@\1", str(s or ""))
    s = re.sub(r"<#[CG][A-Z0-9]+\|([^>]*)>", r"#\1", s)
    s = re.sub(r"<#([CG][A-Z0-9]+)>", r"#\1", s)
    s = re.sub(r"<!(here|channel|everyone)[^>]*>", r"@\1", s)
    s = re.sub(r"<!subteam\^[A-Z0-9]+(?:\|([^>]*))?>", lambda m: m.group(1) or "@grup", s)
    s = re.sub(r"<((?:https?|mailto):[^|>]+)\|([^>]+)>", r"\2 (\1)", s)
    s = re.sub(r"<([^>]+)>", r"\1", s)
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def ileti_ayir(e, ben=None):
    """Sahibin iletisini (talimat, veri) ikilisine ayırır. Talimat: yalnız sahibin kendi yazdığı satırlar (bot anması atılır).
    Veri: alıntı satırları (> ...), iletilen/paylaşılan mesajlar ve bağlantı önizlemeleri (attachments), dosya adları (files).
    Veri tek satırlık maddelerdir; dosya içeriği indirilmez."""
    ham = str(e.get("text") or "")
    if ben:
        ham = re.sub(r"<@%s(?:\|[^>]*)?>" % re.escape(ben), "", ham)
    kendi, alinti = [], []
    for satir in ham.split("\n"):
        (alinti if re.match(r"\s*&gt;", satir) else kendi).append(satir)
    metin = slack_coz("\n".join(kendi)).strip()
    veri = []
    if alinti:
        veri.append("Alıntı: " + _tek(slack_coz("\n".join(re.sub(r"^\s*&gt;\s?", "", x) for x in alinti)), 1500))
    for a in (e.get("attachments") if isinstance(e.get("attachments"), list) else [])[:3]:
        if not isinstance(a, dict):
            continue
        yazan = a.get("author_name") or a.get("author_subname") or ""
        govde = slack_coz(a.get("text") or a.get("fallback") or "")
        if a.get("is_share") or a.get("is_msg_unfurl") or yazan:
            veri.append("İletilen ileti (yazan: %s): %s" % (_tek(slack_coz(yazan), 80) or "?", _tek(govde, 1500)))
        elif a.get("from_url") or a.get("title"):
            veri.append("Bağlantı önizlemesi (%s): %s" % (_tek(a.get("from_url") or a.get("title_link") or "", 300),
                                                          _tek(slack_coz(a.get("title") or "") + " " + govde, 800)))
    for f in (e.get("files") if isinstance(e.get("files"), list) else [])[:5]:
        if isinstance(f, dict):
            veri.append("Dosya: %s (%s, %s bayt); içeriği indirilmedi" % (_tek(f.get("name") or f.get("title") or "?", 120),
                                                                        _tek(f.get("filetype") or f.get("mimetype") or "?", 40),
                                                                        int(f.get("size") or 0)))
    return metin, "\n".join("- " + x for x in veri)


# Geçici ağ hatasında yeniden deneme (2026-12-15; yeni bağlantı DNS / bağlantı aşamasında anlık düşebilir;
# ilk Slack çağrısı düşünce sahibinin sözü kayboluyordu). Toplam en çok 1 + len(YENIDEN_BEKLEME) deneme. Slack'in `ok: false`
# yanıtı (429 "ratelimited" dahil) ve HTTP yanıtı olan her durum yeniden denenmez: bugünkü davranış. İleti YAZAN ya da GÜNCELLEYEN
# yöntemler (YAZAN) yalnız BAĞLANTI KURULAMADAN düşen hatada (istek gönderilmedi: DNS, bağlantı, bağlantı zaman aşımı) yeniden denenir;
# istek gönderildikten sonraki kopma / zaman aşımında denenmez (ileti aslında Slack'e ulaşmış olabilir: çift ileti olmasın; geç gelen eski
# güncelleme kartı geri sarmasın). Öteki yöntemler (okuma, tepki ekle / kaldır, bağlantı açma) tekrarlanınca aynı sonucu verir: her geçici
# ağ hatasında denenir. UYKU sınamada takılır.
YENIDEN_BEKLEME = (0.5, 1.5)
UYKU = asyncio.sleep
YAZAN = frozenset({"chat.postMessage", "chat.postEphemeral", "chat.update"})
BAGLANAMADI = (aiohttp.ClientConnectorError,) + ((aiohttp.ConnectionTimeoutError,) if hasattr(aiohttp, "ConnectionTimeoutError") else ())
GECICI = (aiohttp.ClientConnectionError, asyncio.TimeoutError, OSError)


class Slack:
    def __init__(self, oturum):
        self.http = oturum
        self.ben = None

    async def _yeniden(self, yontem, istek):
        """istek(): tek denemeyi yapan eşyordam işlevi. Son denemenin hatası çağırana fırlatılır (günlüğe yalnız yöntem ve hata türü)."""
        yeniden = BAGLANAMADI if yontem in YAZAN else GECICI
        for n, bekle in enumerate(YENIDEN_BEKLEME + (None,), 1):
            try:
                return await istek()
            except yeniden as x:
                if bekle is None:
                    raise
                gunluk("slack yeniden deneme", yontem, n, type(x).__name__)
                await UYKU(bekle)

    async def cagir(self, yontem, belirtec=None, **veri):
        async def istek():
            async with self.http.post("https://slack.com/api/" + yontem, json=veri or None,
                                      headers={"Authorization": "Bearer " + (belirtec or BOT_TOKEN)}) as r:
                return await r.json()
        j = await self._yeniden(yontem, istek)
        if not j.get("ok") and j.get("error") not in ("already_reacted", "no_reaction"):
            gunluk("slack hata", yontem, j.get("error"))
        return j

    async def oku(self, yontem, **veri):
        """Okuma türü yöntemler (conversations.info gibi) JSON gövde kabul etmez: sorgu parametresiyle."""
        async def istek():
            async with self.http.get("https://slack.com/api/" + yontem, params=veri, headers={"Authorization": "Bearer " + BOT_TOKEN}) as r:
                return await r.json()
        return await self._yeniden(yontem, istek)

    async def yaz(self, kanal, metin, baslik=None):
        metin = guvenli_md(metin) or "(boş yanıt)"
        parcalar = [metin[i:i + 3500] for i in range(0, len(metin), 3500)][:6]
        for p in parcalar:
            await self.cagir("chat.postMessage", channel=kanal, text=p, thread_ts=baslik, unfurl_links=False)


def panel_anahtari():
    with open(PANEL_ANAHTAR) as f:
        return f.read().strip()


async def panel_tur(http, govde):
    """İsteği panelin ana oturumuna verir ve tur bitene dek bekler: (HTTP durumu, yanıt sözlüğü); ulaşılamazsa (0, {})."""
    try:
        async with http.post(PANEL + "/api/slack/tur", json=govde, headers={"X-Maestro-Yerel": panel_anahtari()},
                             timeout=aiohttp.ClientTimeout(total=TUR_SURE + 60)) as r:
            try:
                j = await r.json(content_type=None)
            except ValueError:
                j = {}
            return r.status, (j if isinstance(j, dict) else {})
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as x:
        gunluk("panel turu iletilemedi", type(x).__name__)
        return 0, {}


async def yabanciya_yanit(slack, kim, kanal, baslik, tur):
    """Sahibi dışındaki kişi: kişinin metnine HİÇ bakılmaz; sabit metin, aşamaya göre (Yabanci). Günlüğe kim, kanal, tür."""
    asama = YABANCI.karar(kim) if YABANCI_ACIK and KULLANICI_RE.fullmatch(kim or "") and KANAL_RE.fullmatch(kanal or "") else None
    gunluk("yabanci istek: kullanici=%s kanal=%s tur=%s yanit=%s" % (kim, kanal, tur, asama or "yok"))
    if not asama:
        return
    metin = random.choice(yabanci_metinleri()[asama]).replace("{kim}", "<@%s>" % kim)
    await slack.cagir("chat.postMessage", channel=kanal, text=metin, thread_ts=baslik, unfurl_links=False, unfurl_media=False)


GORULEN = {}
GOREVLER = set()          # arka plan görevlerinin başvurusu (olay, etkilesim, süs): bitmeden çöpe gitmesin


def gorev_baslat(es):
    g = asyncio.create_task(es)
    GOREVLER.add(g)
    g.add_done_callback(GOREVLER.discard)
    return g


async def sus(slack, yontem, kanal, ts, ad, once=None):
    """Süs çağrısı (👀 / ✅ / ⚠️ tepkisi): düşerse tek satır günlük (yöntem ve hata türü), istisna fırlatmaz. once: önce bitmesi beklenen
    süs görevi (👀 kaldırma, eklemeden sonra: geç gelen ekleme gözü geri koymasın)."""
    try:
        if once is not None:
            await asyncio.wait({once})
        await slack.cagir(yontem, channel=kanal, timestamp=ts, name=ad)
    except Exception as x:
        gunluk("sus cagrisi dustu", yontem, type(x).__name__)


def sus_baslat(slack, yontem, kanal, ts, ad, once=None):
    """Süs çağrısını BEKLEMEDEN ayrı görevde başlatır: söz, yanıt ve panel turu tepkinin sonucunu (ve yeniden denemesini) beklemez."""
    return gorev_baslat(sus(slack, yontem, kanal, ts, ad, once))


async def olay(slack, e):
    """Olay görevi (bagli_kal create_task ile başlatır): beklenmeyen istisna görevi sessizce öldürmez; tek satır günlük (hata türü;
    içerik yok). Yeniden denenmez: panel turu en çok bir kez (GORULEN), Slack çağrıları kendi içinde yeniden dener."""
    try:
        await _olay(slack, e)
    except Exception as x:
        gunluk("olay islenemedi", type(x).__name__)


async def _olay(slack, e):
    tur = e.get("type")
    if tur not in ("app_mention", "message"):
        return
    kim = e.get("user")
    # Bot, uygulama, Slackbot, kendi iletisi; düzenlenen ve silinen ileti: hiçbir zaman yanıt yok (sonsuz döngü olmasın)
    if e.get("subtype") not in (None, "file_share") or e.get("bot_id") or e.get("bot_profile") or e.get("edited") \
            or not kim or kim in (slack.ben, "USLACKBOT"):
        return
    kanal, ts = str(e.get("channel") or ""), str(e.get("ts") or "")
    dm = e.get("channel_type") == "im" or (tur == "app_mention" and kanal.startswith("D"))
    if tur == "message" and not dm:
        return                                   # kanallarda yalnız anmalar
    anahtar_olay = "%s:%s" % (kanal, ts)        # aynı ileti için hem message hem app_mention gelse de bir kez
    if anahtar_olay in GORULEN:
        return
    GORULEN[anahtar_olay] = time.time()
    for k in [k for k, t in GORULEN.items() if t < time.time() - 3600]:
        GORULEN.pop(k, None)

    dizi = e.get("thread_ts") or (None if dm else ts)       # yanıt aynı yere: DM'in üst düzeyi ya da ileti dizisi
    ayar.yenile()                                # metinler ve etiket sıcak ayardır (üç stat); kimlikler süreç başındakidir
    if not yetkili_mi(kim):
        await yabanciya_yanit(slack, kim, kanal, dizi, "dm" if dm else "anma")
        return
    if dm and not sahibi_mi(kim, kanal):
        gunluk("sahibin iletisi beklenen DM'de degil, yok sayildi:", kanal)
        return
    if not dm and not KANAL_ANMA:
        gunluk("kanal anmasi: is alinmadi (SLACK_KANAL_ANMA kapali):", kanal)
        await slack.cagir("chat.postEphemeral", channel=kanal, user=kim, text=KANAL_YANITI)
        return
    metin, veri = ileti_ayir(e, slack.ben)
    if (not metin and not veri) or metin.lower().strip(" ?!.") in ("yardım", "yardim", "help", "merhaba", "selam"):
        await slack.yaz(kanal, YARDIM.replace("{bot}", ayar.al("MAESTRO_SLACK_BOT_ADI", "Maestro") or "Maestro"), dizi)
        return
    gunluk("istek", kanal, "dm" if dm else "anma", len(metin), "karakter", len(veri), "veri")
    suslar = [sus_baslat(slack, "reactions.add", kanal, ts, "eyes")]   # süs: beklenmez; panel turu hemen başlar
    try:
        durum, j = await panel_tur(slack.http, {"metin": metin, "veri": veri, "kanal": kanal, "ts": ts, "baslik": dizi or "", "kim": kim})
        yanit, yazildi = str(j.get("metin") or ""), True
        try:                                     # yanıt yazımı: Slack çağrıları kendi içinde yeniden dener; yine düşerse yalnız günlük
            if durum == 200 and yanit.strip():
                await yanit_yaz(slack, kanal, yanit, dizi, j.get("etiket") or "")
            elif durum != 200 or j.get("hata"):
                kod = j.get("kod") if j.get("kod") in HATA_METNI else ("ulasilamadi" if durum == 0 else "bos")
                await slack.yaz(kanal, HATA_METNI[kod], dizi)
        except Exception as x:
            yazildi = False
            gunluk("yanit yazilamadi", type(x).__name__)
            suslar.append(sus_baslat(slack, "reactions.add", kanal, ts, "warning"))   # sahibi Slack'te bir iz görsün
        gunluk("istek bitti", durum, j.get("kod") or "", "etiket=" + (j.get("etiket") or "-"))
        if durum == 200 and not j.get("hata") and yazildi:
            suslar.append(sus_baslat(slack, "reactions.add", kanal, ts, "white_check_mark"))
    except Exception as x:
        gunluk("istek hatasi", type(x).__name__)
        try:
            await slack.yaz(kanal, "İstek işlenirken hata oluştu; ayrıntı Maestro günlüğünde.", dizi)
        except Exception as y:
            gunluk("yanit yazilamadi", type(y).__name__)
            suslar.append(sus_baslat(slack, "reactions.add", kanal, ts, "warning"))
    finally:
        suslar.append(sus_baslat(slack, "reactions.remove", kanal, ts, "eyes", once=suslar[0]))
        await asyncio.wait(suslar)              # yanıttan SONRA: görev süsler bitince kapanır (istisnaları sus içinde yutuldu)


POSTA_YARDIMCI = os.path.join(POSTA_KOK, "ic_onay.py")
POSTA_SIR = ("POSTA_TENANT_ID", "POSTA_CLIENT_ID", "POSTA_CLIENT_SECRET", "SLACK_BOT_TOKEN")
POSTA_ISLENEN = set()


async def posta_yardimci(*arg):
    """İç onay yardımcısı; Graph ve Slack kimlik bilgilerini maestro-secret yalnız ona verir. Sonuç sözlüğü döner. `posta` kümesi kapalıysa
    süreç açılmaz, neden sahibine döner."""
    try:
        komut = ayar.sir_komutu(("posta", "slack"), ["/usr/bin/python3", "-I", POSTA_YARDIMCI, *arg], sirlar=POSTA_SIR)
    except ayar.KumeKapali as h:
        return {"tamam": False, "durum": "hata", "hata": {"kod": "kume", "mesaj": str(h)}}
    p = await asyncio.create_subprocess_exec(*komut, cwd=EV, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    cikti, _ = await p.communicate()          # süre sınırı yok: gönderim yarıda kesilmesin
    for satir in reversed(cikti.decode("utf-8", "replace").splitlines()):
        if satir.startswith("@@POSTA@@"):
            try:
                return json.loads(satir[9:])
            except ValueError:
                break
    return {"tamam": False, "durum": "hata", "hata": {"kod": "yardimci", "mesaj": "iç yardımcı yanıt vermedi (çıkış %s)" % p.returncode}}


async def panel_bildir(slack, tid, durum, not_="", tekrar=False):
    """Konsoldaki önizlemenin durumunu güncelletir (panel bitiş durumlarını kendi kaydından doğrular)."""
    try:
        anahtar = panel_anahtari()
        async with slack.http.post(PANEL + "/api/posta/yenile", json={"tid": tid, "durum": durum, "not": not_, "tekrar": tekrar},
                                   headers={"X-Maestro-Yerel": anahtar}, timeout=aiohttp.ClientTimeout(total=120)) as r:
            await r.read()
    except Exception as x:
        gunluk("panel bildirilemedi", type(x).__name__)


class OnayKoprusu:
    """Panelin onay kartlarını patronun DM'ine yazar, düğme kararını panele iletir, sonucu aynı mesaja işler.
    Kayıt (id -> kanal, ts, durum, maskeli kart özeti) diskte; nonce yalnız düğme değerinde (diske yazılmaz, saklanmaz)."""

    def __init__(self, slack, dosya=ONAY_DURUM):
        self.slack, self.dosya = slack, dosya
        self.kayit = self.oku()
        self.islenen = set()
        self.dm = None
        self.dm_neden = None                     # son yazılan "DM doğrulanamadı" nedeni: aynısı yinelenmez

    def oku(self):
        try:
            with open(self.dosya) as f:
                j = json.load(f)
            return j if isinstance(j, dict) else {}
        except Exception:
            return {}

    def yaz(self):
        sinir = time.time() - 7 * 86400
        son = sorted(((k, v) for k, v in self.kayit.items() if v.get("durum") == "bekliyor" or v.get("zaman", 0) > sinir),
                     key=lambda kv: kv[1].get("zaman", 0))[-300:]
        self.kayit = dict(son)
        fd = os.open(self.dosya + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.kayit, f)
        os.replace(self.dosya + ".tmp", self.dosya)

    async def dm_kanali(self):
        """Sahibin DM'i (slack_posta.dm_kanali gibi: JSON gövde değil, sorgu parametresi). SLACK_SAHIP_DM'den farklı çıkarsa ya da
        kimliklerden biri boşsa None: kart ve iz başka bir yere yazılmaz. Doğrulanan kanal süreç boyunca saklanır."""
        if not self.dm:
            neden = kimlik_neden()
            if not neden:
                j = await self.slack.oku("conversations.open", users=ONAY_SAHIP)
                dm = (j.get("channel") or {}).get("id")
                if dm == SAHIP_DM:
                    self.dm = dm
                else:
                    neden = "SLACK_SAHIP_DM, SLACK_SAHIP ile olan DM değil" if dm else "Slack DM'i açmadı (%s)" % str(j.get("error") or "?")[:60]
            if neden != self.dm_neden:
                self.dm_neden = neden
                if neden:
                    gunluk("UYARI onay kartlari Slack'e yazilamiyor:", neden)
        return self.dm

    async def olay(self, ad, veri):
        if not isinstance(veri, dict):
            return
        ayar.yenile()                            # etiket ve simge sıcak ayardır
        if ad == "merhaba":
            await self.uzlas(veri)
        elif ad == "onay_ac":
            await self.ac(veri)
        elif ad == "onay_kapat":
            await self.kapat(str(veri.get("id") or ""), veri)
        elif ad == "onay_iz":
            await self.iz(veri)
        elif ad == "slack_ara":
            await self.ara(veri)
        elif ad == "masa_duyuru":
            await self.duyur(veri)
        elif ad == "ekran":
            await self.ekran(veri)

    async def ekran(self, v):
        """Ekranı olmayan cihazdan (SENSEI) gelen sesli turun ekran ayrıntısı (2026-12-01): [[EKRAN]] blokları ve sesle
        okunmayan bağlantı/kimlik; panel anahtarları maskeler. Sahibin DM'ine tek kompakt mesaj (yeni satır: bildirim düşsün)."""
        metin = str(v.get("metin") or "").strip()[:3500]
        if not metin:
            return
        kanal = await self.dm_kanali()
        if not kanal:
            gunluk("ekran ayrintisi: DM acilamadi")
            return
        kaynak = " ".join(str(v.get("kaynak") or "").split())[:40]
        j = await self.slack.cagir("chat.postMessage", channel=kanal,
                                   **yanit_yuku(metin, v.get("etiket") or "", "Ayrıntı" + (" (%s)" % kaynak if kaynak else "")))
        gunluk("ekran ayrintisi", len(metin), "tamam" if j.get("ok") else "HATA")

    async def duyur(self, veri):
        """Masadan kabul edilen posta onayı: DM'e yeni satır (yerinde güncelleme değil: bildirim düşmeli). Gövde gelmez."""
        if not hasattr(slack_onay, "masa_duyuru_mesaji"):
            gunluk("masa duyurusu yazilamadi: slack_onay eski (masa-kur.sh)")
            return
        kanal = await self.dm_kanali()
        if not kanal:
            gunluk("masa duyurusu: DM acilamadi")
            return
        j = await self.slack.cagir("chat.postMessage", channel=kanal, **slack_onay.masa_duyuru_mesaji(veri))
        gunluk("masa duyurusu", str(veri.get("id") or "")[:60], "tamam" if j.get("ok") else "HATA")

    async def ac(self, kart):
        kimlik = str(kart.get("id") or "")
        if not slack_onay.ID_RE.match(kimlik):
            return
        if kimlik in self.kayit:                 # zaten yazıldı (yeniden bağlanınca bekleyenler yeniden duyurulur)
            return
        kanal = await self.dm_kanali()
        if not kanal:
            gunluk("onay DM'i acilamadi")
            return
        j = await self.slack.cagir("chat.postMessage", channel=kanal, **slack_onay.mesaj(kart))
        if not j.get("ok"):
            return
        self.kayit[kimlik] = {"kanal": j.get("channel") or kanal, "ts": j.get("ts"), "durum": "bekliyor",
                              "zaman": int(time.time()), "kart": slack_onay.kart_ozeti(kart)}
        self.yaz()
        gunluk("onay DM", kimlik)

    async def kapat(self, kimlik, sonuc):
        k = self.kayit.get(kimlik)
        if not k or k.get("durum") != "bekliyor":
            return
        yuk = slack_onay.mesaj(k.get("kart") or {}, sonuc=sonuc)
        await self.slack.cagir("chat.update", **slack_onay.guncelleme_yuku(yuk, k["kanal"], k["ts"]))
        k["durum"], k["sonuc"] = "kapandi", {x: sonuc.get(x) for x in ("karar", "kaynak", "zaman")}
        self.yaz()

    async def iz(self, v):
        """Onay izi: Slack'e düğmeli düşmeden sonuçlanan (otomatik onaylanan) giden mesaj / altyapı kartı için DM'e tek, kapanmış,
        kompakt satır. Kimlik başına bir kez (kayıtta varsa yazılmaz: "merhaba"daki yinelemeler)."""
        kimlik = str(v.get("id") or "")
        kart, sonuc = v.get("kart"), v.get("sonuc")
        if not hasattr(slack_onay, "IZ_ISLEV"):
            gunluk("onay izi yazilamadi: slack_onay eski")
            return
        if not slack_onay.ID_RE.match(kimlik) or not isinstance(kart, dict) or not isinstance(sonuc, dict) or kimlik in self.kayit:
            return
        kanal = await self.dm_kanali()
        if not kanal:
            gunluk("onay izi: DM acilamadi")
            return
        j = await self.slack.cagir("chat.postMessage", channel=kanal, **slack_onay.mesaj(dict(kart, nonce=""), sonuc=sonuc, kisa=True))
        if not j.get("ok"):
            return
        self.kayit[kimlik] = {"kanal": j.get("channel") or kanal, "ts": j.get("ts"), "durum": "kapandi", "iz": True,
                              "zaman": int(time.time()), "kart": slack_onay.kart_ozeti(kart),
                              "sonuc": {x: sonuc.get(x) for x in ("karar", "kaynak", "zaman")}}
        self.yaz()
        gunluk("onay izi", kimlik, sonuc.get("karar"))

    async def ara(self, v):
        """Slack turunda kart çıkınca Maestro'nun karttan önceki cümlesi: kartla aynı akıştan, karttan ÖNCE, isteğin geldiği yere.
        İleti dizisindeyse (kart dizinin dışında, DM'in üst düzeyinde) kartın DM'de olduğu da yazılır."""
        kanal, baslik = str(v.get("kanal") or ""), v.get("baslik") or None
        if not KANAL_RE.fullmatch(kanal) or (baslik and not TS_RE.fullmatch(str(baslik))):
            return
        if kanal != SAHIP_DM and not KANAL_ANMA:
            gunluk("slack_ara: beklenmeyen kanal, yazilmadi:", kanal)
            return
        dm = await self.dm_kanali()
        ek = "🔐 Onay kartını DM'e gönderdim." if (baslik or kanal != dm) else ""
        metin = "\n\n".join(x for x in (str(v.get("metin") or "").strip(), ek) if x)
        if metin:
            await yanit_yaz(self.slack, kanal, metin, baslik, v.get("etiket") or "")

    async def uzlas(self, m):
        """Panele (yeniden) bağlanınca: bekleyen kartlardan yazılmamışları yazar, artık beklemeyenlerin mesajını kapatır,
        yazılmamış onay izlerini yazar."""
        bekleyen = [x for x in (m.get("bekleyen") or []) if isinstance(x, dict)]
        acik = {str(x.get("id")) for x in bekleyen}
        kapanan = {str(x.get("id")): x for x in (m.get("kapanan") or []) if isinstance(x, dict)}
        for kimlik, k in list(self.kayit.items()):
            if k.get("durum") == "bekliyor" and kimlik not in acik:
                await self.kapat(kimlik, kapanan.get(kimlik) or {"karar": "gecersiz"})
        for kart in bekleyen:
            await self.ac(kart)
        for iz in [x for x in (m.get("iz") or []) if isinstance(x, dict)]:
            await self.iz(iz)

    async def dinle(self):
        """Panelin onay akışını dinler; koparsa üstel beklemeyle (1 sn → 60 sn) yeniden bağlanır. Sahibin DM'i doğrulanmadan bağlanmaz:
        kartı yazamayacak dinleyici panele "bağlıyım" demesin (/saglik slack_dinleyici 0 kalır, bekçi haber verir; bekleyen kartlar
        bağlanınca "merhaba" ile yeniden gelir)."""
        bekle = ONAY_BEKLEME
        while True:
            try:
                if not await self.dm_kanali():
                    await asyncio.sleep(bekle)
                    bekle = min(ONAY_BEKLEME_EN_COK, bekle * 2)
                    continue
                duyuru = "?duyuru=1" if hasattr(slack_onay, "masa_duyuru_mesaji") else ""   # yazabildiğini bildirir
                async with self.slack.http.get(PANEL + "/api/onay-slack/akis" + duyuru, headers={"X-Maestro-Yerel": panel_anahtari(), "Accept": "text/event-stream"},
                                               timeout=aiohttp.ClientTimeout(total=None, sock_connect=5, sock_read=ONAY_SESSIZLIK)) as r:
                    if r.status != 200:
                        raise RuntimeError("akis HTTP %d" % r.status)
                    bekle, ad, veri = ONAY_BEKLEME, "", []
                    async for ham in r.content:
                        satir = ham.decode("utf-8", "replace").rstrip("\r\n")
                        if not satir:
                            if veri:
                                try:
                                    await self.olay(ad, json.loads("\n".join(veri)))
                                except ValueError:
                                    pass
                                except Exception as x:
                                    gunluk("onay olayi islenemedi", repr(x)[:200])
                            ad, veri = "", []
                        elif satir.startswith("event:"):
                            ad = satir[6:].strip()
                        elif satir.startswith("data:"):
                            veri.append(satir[5:].lstrip())
                gunluk("onay akisi kapandi")
            except asyncio.CancelledError:
                raise
            except Exception as x:
                gunluk("onay akisi koptu", repr(x)[:160])
            await asyncio.sleep(bekle)
            bekle = min(ONAY_BEKLEME_EN_COK, bekle * 2)

    async def panel_karar(self, govde):
        try:
            async with self.slack.http.post(PANEL + "/api/onay-slack/karar", json=govde, headers={"X-Maestro-Yerel": panel_anahtari()},
                                            timeout=aiohttp.ClientTimeout(total=20)) as r:
                try:
                    j = await r.json(content_type=None)
                except ValueError:
                    j = {}
                return r.status, (j if isinstance(j, dict) else {})
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as x:
            gunluk("panel karari iletilemedi", type(x).__name__)
            return 0, {}

    async def gizli_yanit(self, kanal, kim, metin):
        await self.slack.cagir("chat.postEphemeral", channel=kanal, user=kim, text=slack_onay.kac(metin))

    async def tikla(self, p, eylem):
        """Onayla / Reddet tıklaması. Mesaj metnine güvenilmez: yalnız düğme değeri (id, nonce), tıklayan ve mesajın yeri."""
        kim = (p.get("user") or {}).get("id")
        kanal = (p.get("container") or {}).get("channel_id") or (p.get("channel") or {}).get("id") or ""
        if not sahibi_mi(kim, kanal):
            gunluk("yetkisiz onay dugmesi", kim, kanal)
            return
        ts = (p.get("container") or {}).get("message_ts") or ""
        deger = slack_onay.deger_coz(eylem.get("value"))
        if not deger or not DM_RE.fullmatch(kanal) or not TS_RE.fullmatch(ts):
            gunluk("onay dugmesi gecersiz deger")
            return
        kimlik, nonce = deger
        k = self.kayit.get(kimlik)
        if not k or k.get("kanal") != kanal or k.get("ts") != ts:
            gunluk("onay dugmesi bu kartin mesajinda degil", kimlik)
            await self.gizli_yanit(kanal, kim, "Bu düğme Maestro'nun bu onay için gönderdiği mesaja ait değil; işlem yapılmadı.")
            return
        bilgi = await self.slack.oku("conversations.info", channel=kanal)
        ch = bilgi.get("channel") or {}
        if not (bilgi.get("ok") and ch.get("is_im") and ch.get("user") == kim):
            gunluk("onay dugmesi sahibin DM'i disinda", kanal)
            return
        if k.get("durum") != "bekliyor":
            await self.gizli_yanit(kanal, kim, "Bu onay zaten yanıtlandı.")
            return
        if kimlik in self.islenen:
            await self.gizli_yanit(kanal, kim, "Bu onayın kararı iletiliyor; bekleyin.")
            return
        karar = "izin" if eylem.get("action_id") == "onay_izin" else "ret"
        self.islenen.add(kimlik)
        try:
            durum, j = await self.panel_karar({"id": kimlik, "nonce": nonce, "karar": karar, "kim": kim, "kanal": kanal, "ts": ts})
        finally:
            self.islenen.discard(kimlik)
        gunluk("onay", kimlik, karar, durum, j.get("kod") or "")
        if durum == 200 and j.get("tamam"):
            await self.kapat(kimlik, j.get("sonuc") or {"karar": karar, "kaynak": "slack", "zaman": int(time.time())})
        elif j.get("kod") == "kapandi":
            await self.kapat(kimlik, j.get("sonuc") or {"karar": "gecersiz"})
            await self.gizli_yanit(kanal, kim, "Bu onay artık beklemiyor; karar iletilmedi.")
        elif j.get("kod") == "nonce":
            await self.gizli_yanit(kanal, kim, "Düğme bu onay kartına ait değil; işlem yapılmadı.")
        elif j.get("kod") == "eksik":
            await self.gizli_yanit(kanal, kim, "Komutun tamamı Slack'te görünmediği için buradan onaylanamaz; konsoldan onaylayın.")
        elif j.get("kod") == "konsol":
            await self.gizli_yanit(kanal, kim, "Bu kart Slack'ten başlatılan işin onay kapısına dokunuyor; yalnız konsoldan onaylanır.")
        else:
            await self.gizli_yanit(kanal, kim, "Konsola ulaşılamadı; karar iletilmedi. Konsoldan yanıtlayın ya da birazdan yeniden deneyin.")


async def etkilesim(slack, p):
    """Düğme görevi (bagli_kal başlatır): beklenmeyen istisna görevi sessizce öldürmez; tek satır günlük (hata türü). Yeniden denenmez
    (onay kararı panele en çok bir kez gider)."""
    try:
        await _etkilesim(slack, p)
    except Exception as x:
        gunluk("etkilesim islenemedi", type(x).__name__)


async def _etkilesim(slack, p):
    """Slack düğmeleri (zarf `bagli_kal` içinde hemen alındı olarak yanıtlandı; iş burada). Konsol onay düğmeleri OnayKoprusu'na;
    posta onay düğmeleri yalnız sahibinden ve yalnız onunla olan DM'den. Düğme değerinden yalnız tid ve özet alınır."""
    if p.get("type") != "block_actions":
        return
    eylem = next((e for e in p.get("actions") or [] if e.get("action_id") in ("onay_izin", "onay_ret")), None)
    if eylem:
        if KOPRU is not None:
            await KOPRU.tikla(p, eylem)
        return
    eylem = next((e for e in p.get("actions") or [] if e.get("action_id") in ("posta_gonder", "posta_vazgec")), None)
    if not eylem:
        return
    kim = (p.get("user") or {}).get("id")
    kanal = (p.get("container") or {}).get("channel_id") or (p.get("channel") or {}).get("id") or ""
    if not sahibi_mi(kim, kanal):
        gunluk("yetkisiz dugme", kim, kanal)
        return
    ts = (p.get("container") or {}).get("message_ts") or ""
    try:
        v = json.loads(eylem.get("value") or "{}")
    except ValueError:
        v = {}
    v = v if isinstance(v, dict) else {}
    tid, ozet, gonder = str(v.get("tid") or ""), str(v.get("ozet") or ""), eylem["action_id"] == "posta_gonder"
    if not re.fullmatch(r"t_[0-9a-f]{10}", tid) or (gonder and not re.fullmatch(r"[0-9a-f]{64}", ozet)) \
            or not re.fullmatch(r"D[A-Z0-9]{2,30}", kanal) or not re.fullmatch(r"\d{6,12}\.\d{1,8}", ts):
        gunluk("posta dugmesi gecersiz deger")
        return
    bilgi = await slack.oku("conversations.info", channel=kanal)
    ch = bilgi.get("channel") or {}
    if not (bilgi.get("ok") and ch.get("is_im") and ch.get("user") == kim):
        gunluk("posta dugmesi sahibin DM'i disinda", kanal)
        return
    if tid in POSTA_ISLENEN:
        await slack.cagir("chat.postEphemeral", channel=kanal, user=kim, text="Bu taslak için işlem sürüyor; bitmesini bekleyin.")
        return
    POSTA_ISLENEN.add(tid)
    try:
        await panel_bildir(slack, tid, "gonderiliyor" if gonder else "isleniyor")
        s = await posta_yardimci(*(["gonder", tid, ozet] if gonder else ["vazgec", tid]), "slack:" + kim, "--slack-kanal", kanal, "--slack-ts", ts)
    finally:
        POSTA_ISLENEN.discard(tid)
    gunluk("posta", tid, eylem["action_id"], s.get("durum"))
    await panel_bildir(slack, tid, s.get("durum") or "hata", s.get("not") or "", bool(s.get("tekrar")))
    if not s.get("tamam") and s.get("durum") != "degisti":
        neden = str((s.get("hata") or {}).get("mesaj") or "bilinmeyen hata")[:300]
        await slack.cagir("chat.postEphemeral", channel=kanal, user=kim,
                          text="İşlem yapılmadı: " + neden.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


async def bagli_kal(slack):
    j = await slack.cagir("apps.connections.open", belirtec=APP_TOKEN)
    if not j.get("ok"):
        raise RuntimeError("baglanti acilamadi: %s" % j.get("error"))
    async with slack.http.ws_connect(j["url"], heartbeat=30) as ws:
        async for m in ws:
            if m.type != aiohttp.WSMsgType.TEXT:
                break
            z = json.loads(m.data)
            if z.get("envelope_id"):
                await ws.send_json({"envelope_id": z["envelope_id"]})
            if z.get("type") == "hello":
                gunluk("baglandi")
            elif z.get("type") == "disconnect":
                gunluk("slack yeniden baglanma istedi:", z.get("reason"))
                break
            elif z.get("type") == "events_api":
                gorev_baslat(olay(slack, z["payload"].get("event", {})))
            elif z.get("type") == "interactive":       # düğme: zarf yukarıda 3 sn içinde alındı olarak yanıtlandı
                gorev_baslat(etkilesim(slack, z.get("payload") or {}))


async def main():
    global KOPRU
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=20)) as oturum:
        slack = Slack(oturum)
        kim = await slack.cagir("auth.test")
        if not kim.get("ok"):
            sys.exit("bot belirteci gecersiz: %s" % kim.get("error"))
        slack.ben = kim["user_id"]
        gunluk("bot", kim["user"], slack.ben, "sahip DM", SAHIP_DM or "-", "kanal anmasi", "acik" if KANAL_ANMA else "kapali",
               "yabanci yanit", "acik" if YABANCI_ACIK else "kapali")
        kume = ayar.kume_neden("slack")
        if kume:                                 # belirteç elle verilmiş: çalışır, ama küme kapalı sayıldığı için izlenmez
            gunluk("UYARI", kume, "- bekci ve kanarya bu dinleyiciyi izlemez")
        if (ayar.al("MAESTRO_SLACK_SAHIP", "") or ONAY_SAHIP) != ONAY_SAHIP:        # slack_posta.alici: taslak kartının gittiği kişi
            gunluk("UYARI MAESTRO_SLACK_SAHIP, SLACK_SAHIP'ten farkli: posta taslagi kartlarinin dugmeleri islenmez (%s)" % ayar.OPS)
        if slack_onay is None:
            gunluk("onay kartlari kapali: %s/slack_onay.py yok (onay-kur.sh)" % POSTA_KOK)
        else:
            KOPRU = OnayKoprusu(slack)
            KOPRU.gorev = asyncio.create_task(KOPRU.dinle())      # başvuru tutulur: görev çöpe gitmesin
        bekle = 2
        while True:
            basla = time.time()
            try:
                await bagli_kal(slack)
            except Exception as x:
                gunluk("baglanti koptu:", repr(x)[:200])
            bekle = 2 if time.time() - basla > 60 else min(bekle * 2, 120)
            await asyncio.sleep(bekle)


def calistir():
    """Durdurma (SIGTERM/SIGINT; systemctl stop, panel yeniden kurulumu) temiz çıkıştır: kod 0 (2026-12-02 denetimi: dinleyici
    her durdurulmada status=1/FAILURE ve "Failed with result 'exit-code'" yazıyordu; maestro-secret sarmalayıcısı sinyalle ölen
    çocuğun çıkışını 1 bildiriyor). Başka hata eskisi gibi sıfırdan farklı çıkar. Kimlik ya da belirteç eksikse Slack'e bağlanmadan 78
    (ayar.KAPALI_KOD) ile çıkar: birimdeki RestartPreventExitStatus=78 yeniden başlatmayı keser, servis "failed" görünür."""
    import signal
    neden = kimlik_neden()
    if neden:
        gunluk("UYARI Slack dinleyicisi kapali:", neden)
        return ayar.KAPALI_KOD

    async def kok():
        gorev = asyncio.ensure_future(main())
        dongu = asyncio.get_running_loop()
        for sg in (signal.SIGTERM, signal.SIGINT):
            try:
                dongu.add_signal_handler(sg, gorev.cancel)
            except (NotImplementedError, RuntimeError, ValueError):   # Windows sınaması
                pass
        try:
            await gorev
        except asyncio.CancelledError:
            gunluk("durduruldu (sinyal); temiz çıkış")
            return 0
        return 0
    return asyncio.run(kok())


if __name__ == "__main__":
    sys.exit(calistir())
