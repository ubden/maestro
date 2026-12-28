"""Çalışan yerel önizlemeyi Chromium ile doğrula."""
import json
from datetime import datetime, timezone
from re import fullmatch
from pathlib import Path
from playwright.sync_api import sync_playwright

adres = "http://127.0.0.1:8765"
cikti = Path("onizleme-goruntuleri")
cikti.mkdir(exist_ok=True)
def parlaklik(rgb):
    kanallar = [int(kanal) / 255 for kanal in fullmatch(r"rgb\((\d+), (\d+), (\d+)\)", rgb).groups()]
    dogrusal = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in kanallar]
    return sum(c * agirlik for c, agirlik in zip(dogrusal, (0.2126, 0.7152, 0.0722)))


def cekmece_ve_alt_bilgi(browser, dinleme_kapali):
    sayfa = browser.new_page(viewport={"width": 1180, "height": 900}, timezone_id="America/Los_Angeles")
    sayfa.clock.set_fixed_time(datetime(2026, 7, 1, 22, 30, tzinfo=timezone.utc))
    sayfa.add_init_script(dinleme_kapali)
    sayfa.add_init_script("localStorage.setItem('maestro.duzen.konsol', '0.48')")
    # sunucuya bağlanamayan sayfa son bildiği saat dilimini kullanır, cihazınkini (Los Angeles) değil
    sayfa.add_init_script("localStorage.setItem('maestro.genel', JSON.stringify({saat_dilimi: 'Europe/Berlin', is_saat_dilimi: 'Europe/Istanbul'}))")
    sayfa.route_web_socket("**/ws", lambda _ws: None)
    ozet = {"merkez": {"erisim": False}, "masa": {"posta": True, "slack_dinleyici": False}}
    sayfa.route("**/api/ag/ozet", lambda r: r.fulfill(json=ozet))
    sayfa.goto(adres)
    sayfa.locator("html[data-gezinme=hazir]").wait_for()

    sayfa.wait_for_function("() => document.getElementById('saat').textContent === '00:30:00'")
    assert sayfa.locator("#tarih").inner_text() == "02.07.2026"
    assert sayfa.locator("#altBilgi .saat > :visible").all_inner_texts() == ["00:30:00", "02.07.2026"]

    hucre = sayfa.locator('#altBilgi [data-ad="altyapi"]')
    sayfa.wait_for_function("""() => document.querySelector('#altBilgi [data-ad=altyapi]').title.includes('Slack: bağlı değil')""")
    cihaz_uyarilari = ["Tünel: kapalı", "Terminal: kapalı", "Yedek: bekliyor"]
    assert hucre.locator("b").inner_text() == "5 uyarı"
    assert hucre.get_attribute("title").splitlines()[1:] == cihaz_uyarilari + ["Merkez: ulaşılamıyor", "Slack: bağlı değil"]
    hucre.click()
    sayfa.locator("dialog.ag-pencere[open]").wait_for()
    sayfa.keyboard.press("Escape")
    ozet["merkez"] = {"erisim": True, "surum": "1"}
    ozet["masa"]["slack_dinleyici"] = True
    sayfa.wait_for_function("""() => document.querySelector('#altBilgi [data-ad=altyapi] b').textContent === '3 uyarı'""")
    assert hucre.get_attribute("title").splitlines()[1:] == cihaz_uyarilari

    kabuk, sahne, sohbet = (sayfa.locator(s) for s in (".kabuk", ".kabuk>.orta", "#konsol"))
    for genislik, hareket in ((1180, "no-preference"), (1181, "no-preference"), (1181, "reduce")):
        sayfa.set_viewport_size({"width": genislik, "height": 900})
        sayfa.emulate_media(reduced_motion=hareket)
        sayfa.wait_for_function("k => maestroDuzen.durum().kip === k", arg="orta" if genislik == 1180 else "genis")
        sayfa.wait_for_function("""() => {
            const kabuk = document.querySelector('.kabuk'), css = getComputedStyle(kabuk);
            const ic = kabuk.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight);
            return Math.abs(konsol.getBoundingClientRect().width - Math.round(ic * 0.48)) < 1;
        }""")
        ilk = [e.bounding_box() for e in (kabuk, sahne, sohbet)]
        sayfa.locator("#solDugme").click()
        ortulu = genislik == 1180
        assert sayfa.locator("#cekmeceOrt").is_visible() == ortulu
        assert sohbet.evaluate("e => e.inert") == ortulu
        if ortulu:
            assert [e.bounding_box() for e in (kabuk, sahne, sohbet)] == ilk
        else:
            if hareket == "reduce":
                for e in (kabuk, sayfa.locator("#sol")):
                    assert e.evaluate("e => getComputedStyle(e).transitionDuration") == "0s"
            sayfa.wait_for_function("""() => {
                const panel = sol.getBoundingClientRect(), kabuk = document.querySelector('.kabuk');
                const stil = getComputedStyle(kabuk);
                const ic = kabuk.clientWidth - parseFloat(stil.paddingLeft) - parseFloat(stil.paddingRight);
                return Math.abs(kabuk.getBoundingClientRect().left - panel.width) < 1
                    && Math.abs(konsol.getBoundingClientRect().width - Math.round(ic * 0.48)) <= 1;
            }""")
            panel = sayfa.locator("#sol").bounding_box()
            assert panel["x"] + panel["width"] <= sahne.bounding_box()["x"]
            assert sohbet.bounding_box()["x"] > ilk[2]["x"]
        sayfa.locator("#cekmeceKapat").click()
        sayfa.wait_for_function("g => document.querySelector('.kabuk').getBoundingClientRect().width === g", arg=genislik)
        sayfa.wait_for_function("w => konsol.getBoundingClientRect().width === w", arg=ilk[2]["width"])
        assert [e.bounding_box() for e in (kabuk, sahne, sohbet)] == ilk
        assert sayfa.evaluate("localStorage.getItem('maestro.duzen.konsol')") == "0.48"
    sayfa.close()


def bas_konus(p):
    """Telefonda bas konuş (2026-12-28): sahte mikrofon, sahte tanıma servisi ve gerçek dokunma olaylarıyla uçtan uca."""
    tarayici = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    baglam = tarayici.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["microphone"])
    sayfa, giden, hatalar = baglam.new_page(), [], []
    sayfa.on("pageerror", lambda hata: hatalar.append(str(hata)))
    sayfa.route("**/api/stt-token", lambda r: r.fulfill(json={"token": "deneme"}))

    def tanima(ws):
        ws.on_message(lambda m: ws.send(json.dumps({"message_type": "committed_transcript", "text": "Yarın onda toplantı kur"}))
                      if json.loads(m).get("commit") else None)

    sayfa.route_web_socket("wss://api.elevenlabs.io/**", tanima)

    def panel(ws):
        def gelen(m):
            giden.append(json.loads(m))
            if giden[-1].get("t") == "kullanici":    # panel sözü bütün sayfalara yankılar; balonu bu çizer
                ws.send(json.dumps({"t": "kullanici", "metin": giden[-1]["metin"], "cid": giden[-1]["cid"]}))
        ws.on_message(gelen)

    sayfa.route_web_socket("**/ws", panel)
    sayfa.goto(adres)
    sayfa.locator("html[data-gezinme=hazir][data-bas-konus]").wait_for()
    sayfa.wait_for_function("document.getElementById('konsolDurum').textContent === 'hazır'")
    kutu = sayfa.locator("#mik").bounding_box()
    assert kutu["height"] >= 52 and kutu["width"] >= 300, kutu
    x, y = kutu["x"] + kutu["width"] / 2, kutu["y"] + kutu["height"] / 2
    cdp = baglam.new_cdp_session(sayfa)

    def dokun(tur, dy=0):
        cdp.send("Input.dispatchTouchEvent", {"type": tur, "touchPoints": [] if tur in ("touchEnd", "touchCancel") else [{"x": x, "y": y + dy}]})

    def bas():
        dokun("touchStart")
        sayfa.locator("#mik[data-bk=dinliyor]").wait_for()
        sayfa.wait_for_timeout(600)

    sozler = lambda: [g for g in giden if g.get("t") == "kullanici"]
    dokun("touchStart")
    dokun("touchEnd")
    sayfa.locator("#bkPanel[data-durum=ipucu]").wait_for()
    bas()
    dokun("touchMove", -140)
    sayfa.locator("#mik[data-bk=iptal]").wait_for()
    dokun("touchEnd")
    sayfa.get_by_text("İptal edildi", exact=True).wait_for()
    assert not sozler(), "kısa dokunuş ve iptal hiçbir şey göndermemeli"
    bas()
    sayfa.screenshot(path=cikti / "telefon-bas-konus.png")
    dokun("touchCancel")                             # sistem kesti (arama geldi): söz kutuya düşer
    sayfa.wait_for_function("document.getElementById('yazi').value === 'Yarın onda toplantı kur'")
    assert not sozler(), "kesilen söz kendiliğinden gitmemeli"
    sayfa.locator("#yazi").fill("")
    sayfa.locator("#yazi").blur()
    bas()
    dokun("touchEnd")
    sayfa.locator("#akis .msj.ben:not(.bekliyor)").get_by_text("Yarın onda toplantı kur").wait_for()
    assert sayfa.locator("#akis .msj.ben").count() == 1, "yankı ikinci balon çizmemeli"
    assert [(s["metin"], s["sesli"], s["mik"], s["bas_konus"]) for s in sozler()] == [("Yarın onda toplantı kur", True, True, True)]
    sayfa.locator("#yazi").fill("ilk satır")
    sayfa.locator("#yazi").press("Enter")
    assert sayfa.locator("#yazi").input_value() == "ilk satır\n" and len(sozler()) == 1, "telefonda Enter yeni satırdır"
    sayfa.set_viewport_size({"width": 844, "height": 390})
    sayfa.locator("#yazi").blur()
    sayfa.wait_for_function("akis.getBoundingClientRect().height >= 120")
    assert sayfa.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not hatalar, hatalar
    tarayici.close()


with sync_playwright() as p:
    bas_konus(p)
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    # Tıklama senaryosu bir mikrofon kullanmaz. Boş profilde ilk tıklama
    # sürekli dinlemeyi başlatır; VAD dosyaları yalnız cihaz kurulumunda bulunur.
    dinleme_kapali = """
        if (window === window.top) {
            try {
                window.localStorage.setItem('maestro.surekli', '0');
            } catch (hata) {
                if (hata.name !== 'SecurityError') throw hata;
            }
        }
    """
    cekmece_ve_alt_bilgi(browser, dinleme_kapali)
    page.add_init_script(dinleme_kapali)
    hatalar = []
    page.on("pageerror", lambda error: hatalar.append(str(error)))
    page.on("console", lambda msg: hatalar.append(msg.text) if msg.type == "error" else None)
    page.on("response", lambda r: hatalar.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.route("**/api/ortak/ofis", lambda r: r.fulfill(json={"kisiler": [{"key": "ada", "ad": "Ada Test"}]}))
    page.goto(adres)
    page.locator("html[data-gezinme=hazir]").wait_for()
    assert page.locator("#gezinme > button").evaluate_all(
        "dugmeler => dugmeler.map(d => d.id)"
    ) == ["merkezAc", "agAc", "gorevlerAc", "ofisAc", "kutuphaneAc"]
    page.locator("#solDugme").click()
    for kimlik in "cpuC belC disC sicC altyapi uyeler surecS".split():
        page.locator("#" + kimlik).wait_for(state="visible")
    page.locator("#cekmeceKapat").click()
    page.locator("#isik").wait_for(state="visible")
    page.locator("#sol").wait_for(state="hidden")
    page.locator(".mp").wait_for(state="visible")
    page.locator(".pm").wait_for(state="visible")
    # Gösterim ve posta pencereleri arkadayken yalnız odaklı çekmece kapanır.
    page.locator("#solDugme").click()
    assert page.locator("#cekmeceKapat").evaluate("d => d === document.activeElement")
    page.keyboard.press("Escape")
    assert page.locator("#sol").is_hidden()
    assert page.locator(".mp").first.is_visible() and page.locator(".pm").first.is_visible()
    page.locator("#merkezAc").evaluate("d => d.click()")
    page.locator("#odakAc").click()
    assert page.locator("#konsol").is_hidden()
    page.keyboard.press("Escape")
    page.locator("#genisAc").click()
    assert page.locator("#sahne").is_hidden()
    page.keyboard.press("Escape")
    assert page.locator("#sahne").is_visible()
    for kimlik in ("odakAc", "genisAc", "gecmisAc", "yeniSohbet", "okumaDugme"):
        dugme = page.locator("#" + kimlik)
        assert not dugme.inner_text().strip() and dugme.locator("svg").count() == 1, kimlik
        assert dugme.get_attribute("aria-label") and dugme.get_attribute("title"), kimlik
        kutu = dugme.bounding_box()
        assert kutu and min(kutu["width"], kutu["height"]) >= 40, (kimlik, kutu)
        print("Dokunma hedefi (CSS px)", kimlik, kutu["width"], kutu["height"])
    assert page.locator("#ajanEtiket").count() == 0
    assert page.locator("#giris").get_by_role("button", name="@ Ajan", exact=True).count() == 0
    page.locator("#yazi").press("@")
    secici = page.get_by_role("listbox", name="Ajan seç")
    secici.get_by_role("option", name="Ada Test", exact=False).wait_for(state="visible")
    page.locator("#yazi").press("Enter")
    secim = page.locator("#yazi").evaluate("""e => ({
        metin: e.value.trim(), listeAcik: document.getElementById('etkSecici').getClientRects().length > 0,
        odak: e === document.activeElement
    })""")
    assert secim["metin"] == "@Ada Test" and secim["odak"], secim
    print("@ ve Enter sonrası", secim)
    page.locator("#yazi").fill("")
    page.locator("#yazi").blur()
    for genislik in [1440, 1024, 390]:
        page.set_viewport_size({"width": genislik, "height": 900})
        page.wait_for_function("g => innerWidth === g && maestroDuzen.durum().kip === (g < 761 ? 'telefon' : g < 1181 ? 'orta' : 'genis')", arg=genislik)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("#solRay > button").count() == 4
        if genislik != 390:
            assert page.locator("#solRay .kivilcim:visible").count() == 4
        else:
            # Telefonda ölçü şeridi ve alt bilgi Sistem çekmecesindedir; sohbet akışı ekranın en az yarısını alır.
            assert page.locator("#mobilBilgi #solRay").count() == 1 and page.locator("#bant").is_hidden()
            # Uyarılar görünürken de alt sınır var (22.12.2026'da 0,45): kutu ya da başlık satırı büyürse yakalanır.
            assert page.locator("#konsol>.msj.sis.h[role=status]").is_visible(), "oturum uyarısı görünmüyor"
            oran = page.evaluate("akis.getBoundingClientRect().height / innerHeight")
            assert oran >= 0.43, f"akış uyarılar görünürken çok kısaldı: {oran:.3f}"
            # Olağan görünümde önizlemenin aynı anda açtığı geçici uyarı (oturum doğrulama kutusu) ve çipler gizlenir.
            gecici = page.add_style_tag(content=".sesUcu,.kapiGos,#yedekRozet,#konsol>.msj.sis.h[role=status]{display:none!important}")
            assert page.evaluate("akis.getBoundingClientRect().height / innerHeight") >= 0.5, "akış telefonda ekranın yarısından kısa"
            gecici.evaluate("e => e.remove()")
            assert page.locator("#mobilBilgi #saat").count() == 1
            assert page.locator("#gezinme").evaluate("e => getComputedStyle(e).position") == "fixed"
            dugmeler = page.locator("#gezinme > button")
            dugmeler.first.focus()
            for dugme in dugmeler.all()[1:]:
                page.keyboard.press("Tab")
                assert dugme.evaluate("e => e === document.activeElement")
            assert page.locator("#gonder").is_hidden(), "boş kutuda gönder düğmesi yer tutmamalı"
            page.locator("#yazi").fill("deneme")
            page.locator("#yazi").focus()
            assert page.locator("#gezinme").is_hidden()
            assert page.locator(".kabuk").evaluate("e => parseFloat(getComputedStyle(e).paddingBottom)") == 0
            for en, yuk, gorunur in ((390, 844, 564), (360, 740, 460), (390, 844, 300)):
                page.set_viewport_size({"width": en, "height": yuk})
                page.evaluate("""h => {
                    Object.defineProperty(visualViewport, 'height', {configurable: true, value: h});
                    visualViewport.dispatchEvent(new Event('resize'));
                }""", gorunur)
                page.wait_for_function("h => document.querySelector('.kabuk').offsetHeight === h", arg=gorunur)
                akis_yuk = page.locator("#akis").bounding_box()["height"]
                assert akis_yuk >= gorunur / 2, (en, gorunur, akis_yuk)
                for secici in ("#yazi", "#gonder"):
                    kutu = page.locator(secici).bounding_box()
                    assert 0 <= kutu["y"] < kutu["y"] + kutu["height"] <= gorunur, (secici, kutu)
            page.evaluate("delete visualViewport.height; visualViewport.dispatchEvent(new Event('resize'))")
            page.set_viewport_size({"width": genislik, "height": 900})
            page.locator("#yazi").fill("")
            page.locator("#yazi").blur()
            assert page.locator("#gezinme").is_visible()
            page.evaluate("scrollTo(0, 0)")
        for tema in ["mavi", "kirmizi"]:
            page.evaluate("t => window.maestroTema(t)", tema)
            assert (page.locator("html").get_attribute("data-tema") or "mavi") == tema
            yazi, zemin = page.locator("#yazi").evaluate("""e => [
                getComputedStyle(e, '::placeholder').color, getComputedStyle(e.closest('form')).backgroundColor
            ]""")
            oran = (parlaklik(yazi) + 0.05) / (parlaklik(zemin) + 0.05)
            assert oran >= 4.5, (tema, yazi, zemin, oran)

    assert not hatalar, hatalar
    page.close()
    # Karşılaştırma görüntüleri için yalnız yerel örnek oturumu ve ölçü olaylarını kullan.
    vitrin = browser.new_page(viewport={"width": 1440, "height": 900})
    vitrin.add_init_script(dinleme_kapali)
    soket = []
    vitrin.route_web_socket("**/ws", soket.append)
    vitrin.goto(adres)
    vitrin.locator("html[data-holo-hazir][data-gezinme=hazir]").wait_for()
    vitrin.wait_for_function("document.getElementById('durumYazi').textContent === 'çevrimiçi'")
    soket[0].send(json.dumps({"t": "orkestra", "suren": [], "uyeler": [
        {"ad": ad, "etiket": ad} for ad in ("Sensei", "Araştırma", "Tasarım", "Yazılım", "Kalite")]}))
    soket[0].send(json.dumps({"t": "gecmis", "mesgul": False, "olaylar": [
        {"t": "kullanici", "metin": "Sistem ölçülerini gösterir misin?"},
        {"t": "asistan", "metin": "Son örnekleri ölçü şeridinde görebilirsiniz."}]}))
    vitrin.wait_for_function("bantSayi.textContent === '0/5'")
    vitrin.locator("#yazi").fill("Ölçü geçmişini özetler misin?")
    vitrin.locator("#yazi").blur()
    for tema in ("mavi", "kirmizi"):
        soket[0].send(json.dumps({"t": "oto", "acik": tema == "kirmizi", "kalan": 7200}))
        vitrin.wait_for_function("t => (document.documentElement.dataset.tema || 'mavi') === t", arg=tema)
        for genislik in (1440, 1024, 390):
            vitrin.set_viewport_size({"width": genislik, "height": 900})
            vitrin.evaluate("""() => {
                for (const n of [2, 1, 3, 0, 4, 1, 2, 0]) {
                    const detail = {cpu: 18 + n * 2, sicaklik: 54 - n, disk: {toplam: 100, bos: 72 - n},
                                    bellek: {toplam: 8192, bos: 6042 + n * 128}};
                    dispatchEvent(new CustomEvent('maestro-durum', {detail}));
                }
                scrollTo(0, 0);
            }""")
            assert vitrin.locator('#solRay [data-ad=bellek] b').text_content() == "2,1 GB"
            cizgiler = vitrin.locator("#solRay polyline")
            assert cizgiler.count() == 4
            assert cizgiler.evaluate_all("""els => els.every(e => {
                const noktalar = Array.from(e.points);
                return noktalar.length >= 8 && noktalar.length <= 24
                    && noktalar.some(p => p.y !== noktalar[0].y);
            })""")
            ilk_kare = vitrin.evaluate("maestroCekirdek.holo.olcum().kare")
            vitrin.wait_for_function("k => maestroCekirdek.holo.olcum().kare > k + 1", arg=ilk_kare)
            if genislik > 760:
                assert vitrin.evaluate("""() => document.querySelector('.marka').getBoundingClientRect().right
                    <= document.getElementById('gezinme').getBoundingClientRect().left""")
            vitrin.screenshot(path=cikti / f"konsol-{genislik}-{tema}.png", animations="disabled")
    vitrin.close()
    # Uzatma sırasında panel aynı kartı otomatikten manuel onaya geçirir.
    konsol = browser.new_page()
    konsol.add_init_script("localStorage.setItem('maestro.surekli', '0')")
    kart = {"t": "onay", "id": "uzatma", "arac": "Örnek", "komut": "örnek işlem"}
    yanitlar = []
    baglantilar = []

    def onay_baglantisi(ws):
        def mesaj(ham):
            olay = json.loads(ham)
            if olay["t"] == "gorunur" and olay["v"] and not baglantilar:
                baglantilar.append(ws)
                ws.send(json.dumps(dict(kart, oto=True)))
            elif olay["t"] == "onay_yanit":
                yanitlar.append(olay)
                ws.send(json.dumps({"t": "onay_sonuc", "id": olay["id"], "karar": olay["karar"]}))
        ws.on_message(mesaj)

    konsol.route_web_socket("**/ws", onay_baglantisi)
    konsol.goto(adres)
    kartlar = konsol.locator(".onay").filter(has_text=kart["komut"])
    kartlar.locator(".ob").wait_for()
    ilk_kart = kartlar.element_handle()
    assert kartlar.locator(".ob").text_content() == "Otomatik onay · Örnek"
    baglantilar[0].send(json.dumps(dict(kart, oto=False)))
    kartlar.get_by_role("button", name="Reddet").wait_for()
    assert kartlar.count() == 1
    assert kartlar.locator(".ob").text_content() == "Onay gerekiyor · Örnek"
    kartlar.get_by_role("button", name="Reddet").click()
    kartlar.get_by_text("Reddedildi", exact=True).wait_for()
    assert yanitlar == [{"t": "onay_yanit", "id": kart["id"], "karar": "ret"}]
    assert kartlar.count() == 1 and kartlar.locator("button").count() == 0
    assert kartlar.evaluate("(kart, ilk) => kart === ilk", ilk_kart)
    konsol.close()
    pencereler = browser.new_page(reduced_motion="reduce")
    pencereler.add_init_script(dinleme_kapali)
    pencereler.on("pageerror", lambda error: hatalar.append(str(error)))
    gorev_soketi = []
    pencereler.route_web_socket("**/ws", gorev_soketi.append)
    pencereler.goto(adres)
    pencereler.locator("html[data-gezinme=hazir]").wait_for()
    pencereler.wait_for_function("document.getElementById('konsolDurum').textContent === 'hazır'")
    gorev_soketi[0].send(json.dumps({"t": "gorev_liste", "gorevler": [
        {"id": "G-1", "baslik": "Örnek görev", "durum": "suruyor"}
    ]}))
    for genislik in (1440, 1024, 390):
        pencereler.set_viewport_size({"width": genislik, "height": 900})
        pencereler.evaluate("t => window.maestroTema(t)", "kirmizi" if genislik == 390 else "mavi")
        pencereler.locator("#gorevlerAc").click()
        panel = pencereler.locator("#gorevler")
        kutu = panel.bounding_box()
        assert kutu and panel.evaluate("e => getComputedStyle(e).position === 'fixed'")
        assert kutu["width"] == (genislik if genislik <= 760 else 440)
        panel.get_by_text("Örnek görev", exact=True).wait_for()
        pencereler.screenshot(path=cikti / f"gorevler-{genislik}.png")
        panel.locator(".gv-kapat").click()
        assert pencereler.locator("#gorevlerGovde").is_hidden()
        assert pencereler.locator("#gorevlerAc").evaluate("e => e === document.activeElement")
    def siraya_al(ileti):
        olay = json.loads(ileti)
        if olay["t"] == "kullanici":
            gorev_soketi[0].send(json.dumps({"t": "sirada", "cid": olay["cid"]}))

    gorev_soketi[0].on_message(siraya_al)
    yazi = pencereler.locator("#yazi")
    pencereler.set_viewport_size({"width": 1440, "height": 900})
    yazi.fill("Sırada bekleyen ileti")
    yazi.press("Enter")
    iptal = pencereler.get_by_role("button", name="Sıradaki sözü iptal et")
    iptal.wait_for()
    for genislik in (1440, 1024):
        pencereler.set_viewport_size({"width": genislik, "height": 900})
        pencereler.locator("#gorevlerAc").click()
        panel.get_by_text("Örnek görev", exact=True).wait_for()
        assert yazi.input_value() == ""
        yazi.press("Escape")
        assert pencereler.locator("#gorevlerGovde").is_hidden()
        assert pencereler.locator("#gorevlerAc").evaluate("e => e === document.activeElement")
        assert iptal.is_visible() and iptal.is_enabled()
    # Chromium iframe genişliğini de tam piksele yuvarlar. 760,5 px koşulunu
    # gerçek stil kurallarındaki genişlik eşiklerini ve görünüm alanını ikiye katlayarak sına.
    pencereler.set_viewport_size({"width": 1521, "height": 900})
    pencereler.evaluate(r"""() => {
        const stil = [...document.querySelectorAll('style')].find(s => s.textContent.includes('.gv-serit-dugme{'));
        for (const kural of stil.sheet.cssRules) {
            if (kural instanceof CSSMediaRule && kural.conditionText.includes('width')) {
                kural.media.mediaText = kural.conditionText.replace(/([\d.]+)px/g, (_, n) => (2 * n) + 'px');
            }
        }
    }""")
    pencereler.locator("#gorevlerAc").click()
    assert panel.evaluate("e => getComputedStyle(e).position === 'fixed'")
    assert panel.locator(".gv-kapat").is_visible()
    pencereler.close()
    sohbet = browser.new_page(viewport={"width": 390, "height": 900})
    soket = []
    sohbet.route_web_socket("**/ws", soket.append)
    sohbet.goto(adres)
    sohbet.locator("html[data-gezinme=hazir]").wait_for()
    assert sohbet.locator(".orta #bekleyenlerSerit + #gorevler + #gorevYuva").count() == 1
    assert sohbet.locator("#konsol #ajanlar ~ #giris").count() == 1
    gecmis = [{"t": "asistan", "metin": f"Geçmiş ileti {i}"} for i in range(35)]
    sohbet.wait_for_function("document.getElementById('konsolDurum').textContent === 'hazır'")
    soket[0].send(json.dumps({"t": "gecmis", "olaylar": gecmis, "mesgul": False}))
    sohbet.get_by_text("Geçmiş ileti 34", exact=True).wait_for()
    # Yavaş kaydırma (kare başına bir pikselden az) da geçmişi okumaktır: sayfa parmağın altından dibe kaçmaz.
    assert sohbet.locator("#akis").evaluate("""async e => {
        e.scrollTop = e.scrollHeight; await new Promise(requestAnimationFrame);
        const dip = e.scrollTop; let y = dip;
        for (let i = 0; i < 60; i++) { y -= 0.5; e.scrollTop = y; await new Promise(requestAnimationFrame); }
        return dip - e.scrollTop; }""") >= 25
    sohbet.locator("#altaIn").wait_for()
    sohbet.locator("#akis").evaluate("e => e.scrollTop = 0")
    soket[0].send(json.dumps({"t": "delta", "metin": "Akışta yeni yanıt"}))
    sohbet.locator("#akis .md").get_by_text("Akışta yeni yanıt", exact=True).wait_for()
    assert sohbet.locator("#akis").evaluate("e => e.scrollTop < 2")
    sohbet.locator("#altaIn").focus()
    sohbet.keyboard.press("Enter")
    sohbet.locator("#altaIn").wait_for(state="hidden")
    assert sohbet.locator("#akis").evaluate(
        "e => e === document.activeElement && e.scrollHeight - e.clientHeight - e.scrollTop <= 1"
    )
    sohbet.close()
    for genislik in (390, 1440):
        telefon = genislik == 390
        etkinlik = browser.new_page(viewport={"width": genislik, "height": 900}, has_touch=telefon)
        soket = []
        etkinlik.add_init_script(dinleme_kapali)
        etkinlik.on("pageerror", lambda error: hatalar.append(str(error)))
        etkinlik.route_web_socket("**/ws", soket.append)
        etkinlik.goto(adres)
        etkinlik.wait_for_function("document.getElementById('konsolDurum').textContent === 'hazır'")
        for olay in [
            {"t": "delta", "metin": "Örnek destek telefonu: +1 202 555 0147"},
            {"t": "bitti", "sure": 1},
            {"t": "arac", "id": "arama", "ad": "Belge arama", "ozet": "Örnek kaydı arıyor"},
            {"t": "arac", "id": "inceleme", "ajan": True, "tur": "Alt ajan", "ozet": "Örnek belgeyi inceliyor"},
            {"t": "ajan_metin", "ust": "inceleme", "metin": "İlk sayfa okunuyor"},
        ]:
            soket[0].send(json.dumps(olay))
        serit = etkinlik.locator("#ajanlar")
        serit.locator(".ajan:not(.ajanli)").get_by_text("Belge arama", exact=True).wait_for()
        son = serit.locator(".ajanli")
        son.get_by_text("İlk sayfa okunuyor", exact=True).wait_for()
        cip = etkinlik.locator("#akis .md button.ak-tel")
        cip.wait_for()
        if telefon:
            assert etkinlik.evaluate("matchMedia('(pointer: coarse)').matches")
            yukseklik = cip.bounding_box()["height"]
            print(f"Telefon çipinin yüksekliği: {yukseklik:g} CSS px", flush=True)
            assert yukseklik >= 40, yukseklik
        yazi = etkinlik.locator("#yazi")

        def yazilabilir():
            kutu = yazi.bounding_box()
            band = serit.bounding_box()
            print(f"{genislik} px: çalışma şeridi {band}, yazma kutusu {kutu}", flush=True)
            assert 0 <= band["y"] < band["y"] + band["height"] <= kutu["y"]
            form = etkinlik.locator("#giris").bounding_box()
            alt_sinir = etkinlik.locator("#gezinme").bounding_box()["y"] if telefon else etkinlik.viewport_size["height"]
            assert form["y"] + form["height"] <= alt_sinir, (form, alt_sinir)
            assert yazi.evaluate("""e => {
                const r = e.getBoundingClientRect();
                return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === e;
            }""")

        yazilabilir()
        etkinlik.screenshot(path=cikti / f"calisma-seridi-{genislik}.png")
        if telefon:
            band = serit.bounding_box()
            kart = son.bounding_box()
            assert kart["x"] + kart["width"] > band["x"] + band["width"]
            cdp = etkinlik.context.new_cdp_session(etkinlik)
            y = band["y"] + band["height"] / 2
            for i in range(9):
                x = band["x"] + band["width"] * (0.9 - i / 10)
                cdp.send("Input.dispatchTouchEvent", {
                    "type": "touchStart" if i == 0 else "touchMove", "touchPoints": [{"x": x, "y": y}],
                })
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            etkinlik.wait_for_function("""() => {
                const s = document.getElementById('ajanlar'), r = s.lastElementChild.getBoundingClientRect();
                return s.scrollLeft > 0 && r.left >= s.getBoundingClientRect().left &&
                    r.right <= s.getBoundingClientRect().right + 1;
            }""")
            assert etkinlik.evaluate("document.documentElement.scrollWidth <= innerWidth")
            yazilabilir()
            etkinlik.screenshot(path=cikti / "calisma-seridi-390-son.png")
        etkinlik.close()
    # Aynı konsol durumunda biçim, koruma ve ölçek karşılaştırması.
    sayim = "maestroCekirdek.holo.olcum()"
    for bicim in ("tau", "ark"):
        # Her biçim taze bir profil, bağımsız kademe kararı ve ölçüm dizisiyle başlar.
        sahne = browser.new_page(viewport={"width": 1440, "height": 813})
        sahne.add_init_script(dinleme_kapali)
        sahne.add_init_script("Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});"
                              f"localStorage.setItem('maestro.holo.bicim', JSON.stringify('{bicim}'))")
        kanal = []
        sahne.route_web_socket("**/ws", kanal.append)
        sahne.goto(adres)
        sahne.wait_for_function(f"window.maestroCekirdek?.holo && {sayim}.kip === 'hazir'")
        assert sahne.evaluate(f"{sayim}.bicim") == bicim
        # 2,5 sn ısınma ve en az bir tam karar penceresi.
        sahne.wait_for_timeout(6500)
        print("Masaüstü oto", sahne.evaluate(sayim), sahne.evaluate("localStorage.getItem('maestro.holo.kademe2')"))
        if bicim == "tau":
            sahne.close()

    for genislik, kademe in [(1440, 3), (1024, 2)]:
        sahne.set_viewport_size({"width": genislik, "height": 813})
        sahne.evaluate("k => maestroCekirdek.holo.kalite(k)", kademe)
        for tema in ("mavi", "kirmizi"):
            kirmizi = tema == "kirmizi"
            kanal[0].send(json.dumps({"t": "oto", "acik": kirmizi, "kalan": 7200 if kirmizi else 0}))
            sahne.wait_for_function("t => (document.documentElement.dataset.tema || 'mavi') === t", arg=tema)
            for bicim in ("tau", "ark"):
                sahne.locator(f"#holoBicim [value={bicim}]").check()
                ilk = sahne.evaluate(f"{sayim}.kare")
                sahne.wait_for_function(f"{sayim}.kare >= {ilk + 20}")
                assert sahne.evaluate(f"{sayim}.kademe") == kademe
                sahne.screenshot(path=cikti / f"hologram-{genislik}-{bicim}-{tema}.png")

    # Ses dalgasını gerçek oynatıcıdan al. İki biçim aynı tuval üzerinde çizilir.
    sahne.set_viewport_size({"width": 1440, "height": 813})
    sahne.evaluate("maestroCekirdek.holo.kalite(3)")
    kanal[0].send(json.dumps({"t": "oto", "acik": False, "kalan": 0}))
    sahne.locator("#holoBicim").click()
    sahne.keyboard.press("Escape")
    kanal[0].send(json.dumps({"t": "parti", "acik": True,
                             "parcalar": [{"ad": "Örnek", "kaynak": "muzik/parti/ornek.wav"}]}))
    for genislik, kademe in ((1024, 2), (1440, 3)):
        sahne.set_viewport_size({"width": genislik, "height": 813})
        sahne.evaluate("k => maestroCekirdek.holo.kalite(k)", kademe)
        for bicim in ("tau", "ark"):
            sahne.locator(f"#holoBicim [value={bicim}]").check()
            ilk = sahne.evaluate(f"{sayim}.kare")
            sahne.wait_for_function(f"{sayim}.kare > {ilk + 2}")
            sahne.wait_for_function("""() => {
                const s = maestroCekirdek.partiSes;
                return s?.bas > .15 && s.dalga?.some(v => Math.abs(v-128) > 15)
                    && s.vuruslar.some(t => performance.now()-t < 550);
            }""")
            assert sahne.locator("#sahne canvas").count() == 1
            sahne.screenshot(path=cikti / f"hologram-{genislik}-parti-{bicim}.png")
    sahne.locator("#partiDurdur").click()
    sahne.locator("#holoBicim [value=tau]").check()
    kanal[0].send(json.dumps({"t": "dusunuyor"}))
    sahne.wait_for_function(f"{sayim}.kip === 'dusunuyor'")
    sahne.screenshot(path=cikti / "hologram-dusunme.png")
    kanal[0].send(json.dumps({"t": "onay", "id": "renk", "arac": "Örnek işlem", "komut": ""}))
    sahne.wait_for_function(f"{sayim}.kip === 'onay'")
    sahne.screenshot(path=cikti / "hologram-onay-bekliyor.png")
    kanal[0].send(json.dumps({"t": "onay_sonuc", "id": "renk", "karar": "ret"}))
    sahne.set_viewport_size({"width": 1024, "height": 813})
    sahne.evaluate("maestroCekirdek.holo.kalite(2)")

    olcum_betigi = Path(__file__).with_name("hologram_olcum.js").read_text(encoding="utf-8")
    # Akış sırasında kısıtlı işlemcide çizim ve giriş gecikmesi.
    kanal[0].send(json.dumps({"t": "oto", "acik": False, "kalan": 0}))
    cdp = sahne.context.new_cdp_session(sahne)
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    for bicim in ("tau", "ark"):
        sahne.locator(f"#holoBicim [value={bicim}]").check()
        kanal[0].send(json.dumps({"t": "kullanici", "metin": "Ölçüm turu"}))
        kanal[0].send(json.dumps({"t": "delta", "metin": "Örnek yanıt "}))
        sahne.wait_for_function(f"{sayim}.kip === 'yanit'")
        sahne.evaluate(f"() => {{ window.holoOlcumu = ({olcum_betigi})(8000); }}")
        for _ in range(16):
            kanal[0].send(json.dumps({"t": "delta", "metin": "örnek "}))
            sahne.wait_for_timeout(500)
        sonuc = sahne.evaluate("holoOlcumu")
        print("4x CPU", json.dumps(sonuc, ensure_ascii=False))
        sahne.locator("#yazi").focus()
        sahne.evaluate("""document.getElementById('yazi').addEventListener('keydown', e => {
            requestAnimationFrame(() => window.girisGecikmesi = performance.now() - e.timeStamp);
        }, {once:true}); delete window.girisGecikmesi""")
        sahne.keyboard.press("x")
        sahne.wait_for_function("Number.isFinite(window.girisGecikmesi)")
        print(bicim, "giriş-kare ms", sahne.evaluate("girisGecikmesi"))
    sahne.evaluate("maestroCekirdek.holo.kalite(1)")
    for bicim in ("tau", "ark"):
        sahne.locator(f"#holoBicim [value={bicim}]").check()
        ilk = sahne.evaluate(f"{sayim}.kare")
        sahne.wait_for_function(f"{sayim}.kare > {ilk + 2}")
        sahne.screenshot(path=cikti / f"hologram-1024-{bicim}-dusuk.png")
    sahne.close()
    # Aynı sahne ve görünüm alanında gerçek çizimleri say. rAF sıklığı hologramın
    # kendi kare sınırından yüksek olabileceği için onun sayacı doğrudan okunur.
    for holo in (False, True):
        ekran = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
        soketler = []
        ekran.route_web_socket("**/ws", soketler.append)
        ekran.add_init_script(dinleme_kapali)
        ekran.add_init_script("""(() => {
            window.glDeneme = 0;
            window.glKare = 0;
            const baglam = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function(tur, ...ayar) {
                if (tur.includes('webgl')) window.glDeneme++;
                return baglam.call(this, tur, ...ayar);
            };
            const temizle = WebGL2RenderingContext.prototype.clear;
            WebGL2RenderingContext.prototype.clear = function(maske) {
                if (this.canvas.parentElement?.id === 'sahne') window.glKare++;
                return temizle.call(this, maske);
            };
        })()""")
        ekran.goto(adres if holo else adres + "/?cekirdek=webgl")
        ekran.locator("#sahne canvas:first-child").wait_for()
        sayac = "maestroCekirdek.holo.olcum().kare" if holo else "glKare"
        ekran.wait_for_function(f"{sayac} > 2")
        if holo:
            assert ekran.evaluate("glDeneme") == 0
        else:
            assert ekran.locator("html[data-holo]").count() == 0
            assert ekran.evaluate("glDeneme") > 0
            assert ekran.evaluate("maestroCekirdek.holo === undefined")
            assert ekran.get_by_role("button", name="Hologram yüklenemedi", exact=False).count() == 0
        ekran.wait_for_timeout(2500)
        olcum = ekran.evaluate(f"""async () => {{
            const bas = performance.now(), ilk = {sayac};
            await new Promise(bitir => setTimeout(bitir, 3000));
            return {{fps: 1000 * ({sayac} - ilk) / (performance.now() - bas),
                    kalite: maestroCekirdek.holo?.olcum() ?? maestroCekirdek.kalite}};
        }}""")
        print("H3", "hologram" if holo else "WebGL", json.dumps(olcum, ensure_ascii=False))
        if holo:
            ekran.locator("#odakAc").click()
            ekran.get_by_role("radio", name="Ark").check()
            ekran.locator("#odakAc").click()
            ekran.locator("#ayarAc").click()
            ekran.locator("#ayg-genel").click()
            ekran.locator("#holoKalite").select_option("1")
            ekran.locator("#ayarKapat").click()
            ekran.wait_for_url(adres + "/")
            ekran.reload()
            ekran.wait_for_function("maestroCekirdek.holo?.olcum().kalite === 1")
            ekran.locator("#odakAc").click()
            assert ekran.get_by_role("radio", name="Ark").is_checked()
            assert ekran.locator("#holoKalite").input_value() == "1"
            assert ekran.locator("#duyguPanel :is(button,summary,select)").count() == 0
            soketler[-1].send(json.dumps({"t": "kullanici", "metin": "Harika oldu"}))
            ekran.wait_for_function("holoDuygu.textContent === 'Mutlu'")
            soketler[-1].send(json.dumps({"t": "kullanici", "ic": "rutin", "metin": "Kahretsin"}))
            ekran.wait_for_function("holoDuygu.textContent === 'Sakin'")
            assert ekran.evaluate("maestroCekirdek.duygu") == "nese"
            soketler[-1].send(json.dumps({"t": "bitti", "sure": 1}))
            soketler[-1].send(json.dumps({"t": "hata", "metin": "Deneme hatası"}))
            ekran.wait_for_function("cekirdekAlt.textContent === 'Deneme hatası'")
            ekran.wait_for_function("cekirdekAlt.textContent !== 'Deneme hatası'")
            # Parti ses yolunun gerçek kazancını, kullanıcı konuşurken ve sonrasında ölç.
            ekran.evaluate("""() => {
                const kur = AudioContext.prototype.createGain;
                AudioContext.prototype.createGain = function() {
                    AudioContext.prototype.createGain = kur;
                    const dugum = kur.call(this);
                    window.partiKazanci = dugum.gain;
                    return dugum;
                };
            }""")
            for durdur in (".parti-kart [data-eylem=kapat]", "#partiDurdur"):
                soketler[-1].send(json.dumps({"t": "parti", "acik": True,
                                             "parcalar": [{"ad": "Örnek", "kaynak": "muzik/parti/ornek.wav"}]}))
                ekran.wait_for_function("maestroCekirdek.holo.olcum().kip === 'parti'")
                ekran.wait_for_function("maestroCekirdek.partiBant.some(v => v > 0)")
                assert ekran.locator("#sahne canvas").count() == 1
                assert ekran.locator(".parti-tuval").count() == 0
                assert ekran.locator(".parti-kart .parti-ad").inner_text() == "Örnek"
                assert ekran.locator(".parti-kart .parti-sira").inner_text() == "1/1"
                assert ekran.locator("#sahne .parti-kart, .parti-serit").count() == 0
                ekran.wait_for_function("holoDuygu.textContent === 'Parti modu'")
                ekran.locator("[data-kip=Parti][aria-current=true]").wait_for()
                if durdur == "#partiDurdur":
                    ekran.locator(".parti-kart [data-eylem=duraklat]").click()
                    ekran.wait_for_function("document.querySelector('.parti-kart [data-eylem=duraklat]').ariaLabel === 'Sürdür'")
                    ekran.locator(".parti-kart [data-eylem=duraklat]").click()
                    ekran.wait_for_function("document.querySelector('.parti-kart [data-eylem=duraklat]').ariaLabel === 'Duraklat'")
                    for kip in ("konusuyor", "duyuyor"):
                        ekran.evaluate("kip => maestroCekirdek.mod = kip", kip)
                        ekran.wait_for_function("partiKazanci.value < 0.22")
                        ekran.evaluate("maestroCekirdek.mod = 'bos'")
                        ekran.wait_for_function("partiKazanci.value > 0.98")
                ekran.locator(durdur).click()
                ekran.wait_for_function("maestroCekirdek.holo.olcum().kip !== 'parti'")
                ekran.locator(".parti-kart").wait_for(state="detached")
            soketler[-1].send(json.dumps({"t": "onay", "id": "h3", "arac": "Örnek işlem", "komut": ""}))
            ekran.wait_for_function("cekirdek.textContent === 'Onayınızı bekliyor' && cekirdekAlt.textContent === '1 kart'")
            assert ekran.locator("[data-kip=Düşünme]").get_attribute("aria-current") == "true"
            soketler[-1].close()
            ekran.wait_for_function("cekirdek.textContent === 'Bağlantı yok'")
            ekran.route("**/hologram.js", lambda yol: yol.abort())
            ekran.reload()
            ekran.get_by_role("button", name="Hologram yüklenemedi", exact=False).click()
            ekran.wait_for_function("!document.documentElement.dataset.holo && glKare > 0")
            ekran.locator("#odakAc").click()          # telefonda kipler Odak görünümündedir
            ekran.locator("#webglKip").wait_for(state="visible")
            assert ekran.locator("#webglKip").inner_text() == "Hazır"
            soketler[-1].send(json.dumps({"t": "dusunuyor"}))
            ekran.wait_for_function("webglKip.textContent === 'Düşünme'")
        else:
            ekran.locator("#odakAc").click()          # telefonda kipler Odak görünümündedir
            ekran.locator("#webglKip").wait_for(state="visible")
            assert ekran.locator("#webglKip").inner_text() == "Hazır"
            soketler[-1].send(json.dumps({"t": "dusunuyor"}))
            ekran.wait_for_function("webglKip.textContent === 'Düşünme'")
            soketler[-1].send(json.dumps({"t": "parti", "acik": True,
                                         "parcalar": [{"ad": "Örnek", "kaynak": "muzik/parti/ornek.wav"}]}))
            ekran.locator("#sahne > canvas:first-child + .parti-tuval").wait_for()
            ekran.locator(".parti-serit button").click()
            ekran.locator(".parti-tuval").wait_for(state="detached")
            ses = ekran.request.get(adres + "/muzik/parti/ornek.wav")
            assert ses.ok
            soketler[-1].send(json.dumps({"t": "ses"}))
            soketler[-1].send(ses.body())
            ekran.wait_for_function("webglKip.textContent === 'Konuşma'")
        ekran.close()
    # TV'nin 3B çekirdeği ve 2B yedeği aynı parti katmanını kullanır.
    for kip, sorgu in (("3B", ""), ("2B", "?cekirdek=2b")):
        tv = browser.new_page(viewport={"width": 960, "height": 540})
        soketler = []
        tv.route_web_socket("**/ws?tv=1&sayfa=1", soketler.append)
        tv.add_init_script("window.MaestroTv = {sayfaDurumu: s => window.tvOlcum = JSON.parse(s)}")
        medya = "masa/tv/medya/0123456789abcdef"
        ses = tv.request.get(adres + "/muzik/parti/ornek.wav")
        tv.route("**/" + medya, lambda yol: yol.fulfill(content_type="audio/wav", body=ses.body()))
        tv.goto(adres + "/masa/tv" + sorgu)
        tv.wait_for_function("window.tvOlcum?.ws")
        assert tv.evaluate("tvOlcum.kip") == kip
        print("TV", kip, tv.evaluate("tvOlcum.kare"), "fps")
        tv.locator("#sahne").click()
        soketler[-1].send(json.dumps({"t": "parti", "acik": True,
                                     "parcalar": [{"ad": "Örnek", "kaynak": medya}]}))
        tv.locator("#sahne > canvas:first-child + .parti-tuval").wait_for()
        tv.wait_for_function("maestroCekirdek.partiBant?.some(v => v > 0.1)")
        # Sessiz çubuklar 0,30 × boy + 8 px civarında kalır. Alt dalgayı dışarıda
        # bırakarak üst yarıda bu sınırı geçen gerçek ekolayzer piksellerini ara.
        tv.wait_for_function("""() => {
            const c = document.querySelector('.parti-tuval'), cx = c.width/2, cy = c.height/2;
            const r = 0.34 * Math.min(c.width,c.height);
            const ust = Math.floor(cy), rgba = c.getContext('2d').getImageData(0,0,c.width,ust).data;
            for (let y = 0; y < ust; y++) for (let x = 0; x < c.width; x++) {
                if (rgba[4*(y*c.width+x)+3] && (x-cx)**2 + (y-cy)**2 > r*r) return true;
            }
            return false;
        }""")
        assert tv.locator(".parti-serit b").inner_text() == "· Örnek"
        assert tv.locator(".parti-serit button").count() == 0
        tv.evaluate("maestroTvDinleme({durum:'duyuyor'})")
        tv.locator(".parti-tuval").wait_for(state="detached")
        tv.close()
    masa = browser.new_page()
    masa.add_init_script(dinleme_kapali)
    cevaplar = {}
    masa.on("response", lambda r: cevaplar.update({r.url.split("/")[-1]: r.status}))
    masa.route("**/*.css", lambda route: route.abort())
    masa.goto(adres + "/?masa=1")
    masa.wait_for_load_state("networkidle")
    assert masa.locator("html[data-holo]").count() == 0
    assert "hologram.js" not in cevaplar
    for tema, renk in [("mavi", "rgb(152, 163, 171)"), ("kirmizi", "rgb(197, 153, 165)")]:
        masa.evaluate("t => window.maestroTema(t)", tema)
        yazi, rozet = masa.locator(".masa-isaret span:not(.acik)").first.evaluate(
            "e => [getComputedStyle(e).fontFamily, getComputedStyle(e).color]")
        assert "Inter" in yazi and rozet == renk, (tema, yazi, rozet)
        assert masa.locator("body").evaluate("e => getComputedStyle(e).backgroundColor") == "rgba(0, 0, 0, 0)"
    print("Masa modülleri", {ad: cevaplar.get(ad) for ad in ("etiket.js", "ek-kutuphane.js")})
    sahne_sayisi = masa.locator("#masaCekirdek > #sahne").count()
    print("Masa #masaCekirdek > #sahne sayısı", sahne_sayisi)
    assert sahne_sayisi == 1, "Masa çekirdeğinde tam bir sahne olmalı"
    for secici in ("#bant", ".sahne-cerceve"):
        oge = masa.locator(secici)
        assert oge.count() == 1, f"Masa kipinde {secici} DOM'da bir kez bulunmalı"
        assert oge.is_hidden(), f"Masa kipinde {secici} gizli olmalı"
        print("Masa kipinde gizli", secici)
    for secici in ("#gecmisAc", "#partiKip", "#profilAc"):
        assert masa.locator(secici).evaluate("e => getComputedStyle(e).display") == "none", secici
    # Gerçek Ofis modülünü varsayılan sahnede yerel bölüm verisiyle aç.
    ofis = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    ofis.on("pageerror", lambda error: hatalar.append(str(error)))
    ofis.route_web_socket("**/ws", lambda ws: None)
    kisiler = [{"key": "ada", "ad": "Ada Test", "durum": "calisiyor", "rozet": {"soru": 1, "dustu": True}},
               {"key": "efe", "ad": "Efe Test", "durum": "bos"}]
    veri = {"kisiler": kisiler, "bolumler": [{"id": k["key"], "ad": ad, "kisiler": [k["key"]]}
                                              for k, ad in zip(kisiler, ["Ürün", "Destek"])],
            "engine": {"durum": "tamam"}, "imlec": "12345678-1"}
    ofis.route("**/api/ortak/ofis", lambda r: r.fulfill(json=veri))
    ofis.route("**/api/ortak/ofis/ajan/ada", lambda r: r.fulfill(json={
        "gorevler": [{"gorev": "TEST-1", "baslik": "Önizleme"}]}))
    ofis.route("**/api/ortak/ofis/akis?*", lambda r: r.fulfill(json={"imlec": veri["imlec"], "olaylar": []}))
    ofis.goto(adres + "/#ofis")
    koltuk = ofis.locator(".of-koltuk").first
    koltuk.wait_for()
    assert "Sana açık sorusu var · Düşen koşusu var" in koltuk.get_attribute("aria-label")
    assert ofis.locator(".of-karma canvas[aria-hidden=true]").count() == 2
    assert ofis.locator(".of-koltuk").count() == 2
    calisan = ofis.locator('.of-ozetler button[data-ajan="ada"]')
    karti_kapat = ofis.get_by_role("button", name="Kartı kapat")
    ofis.locator(".of-koltuk").last.press("Tab")
    assert calisan.evaluate("e => e === document.activeElement")
    ofis.keyboard.press("Enter")
    karti_kapat.wait_for(state="visible")
    assert karti_kapat.evaluate("e => e === document.activeElement")
    ofis.keyboard.press("Escape")
    karti_kapat.wait_for(state="detached")
    assert calisan.evaluate("e => e === document.activeElement")
    # Boş akışta görünürlüğü değiştir. Dönüşte tam veri yanıtı beklerken de ağ hareket etmeli.
    with ofis.expect_response("**/api/ortak/ofis/akis?*"):
        ofis.emulate_media(reduced_motion="no-preference")
    ag = ofis.locator(".of-karma canvas").nth(1)
    def kare_ilerlesin():
        once = ag.evaluate("c => c.toDataURL()")
        ofis.wait_for_function("([c, once]) => c.toDataURL() !== once",
                               arg=[ag.element_handle(), once], timeout=3000)
    kare_ilerlesin()
    ofis.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {value: true, configurable: true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    bekleyen = []
    ofis.route("**/api/ortak/ofis", bekleyen.append, times=1)
    with ofis.expect_request("**/api/ortak/ofis"):
        ofis.evaluate("""() => {
            delete document.hidden;
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
    kare_ilerlesin()
    kare_ilerlesin()
    bekleyen[0].fulfill(json=veri)
    ofis.emulate_media(reduced_motion="reduce")
    for genislik, tema in [(1440, "mavi"), (390, "kirmizi")]:
        ofis.set_viewport_size({"width": genislik, "height": 900})
        ofis.evaluate("t => window.maestroTema(t)", tema)
        ofis.wait_for_function("""() => {
            const a = document.querySelectorAll('.of-koltuk');
            const [ilk, son] = Array.from(a, m => m.getBoundingClientRect());
            return innerWidth < 500 ? son.top > ilk.bottom : son.left > ilk.right;
        }""")
        ofis.screenshot(path=cikti / f"ofis-{genislik}-{tema}.png")
    koltuk.press("Enter")
    assert ofis.get_by_role("button", name="Kartı kapat").evaluate("e => e === document.activeElement")
    ofis.get_by_role("button", name="TEST-1 zaman çizelgesi").click()
    ofis.locator(".of-zaman").wait_for()
    ofis.get_by_role("tab", name="Sohbet").click()
    ofis.locator(".of-yaz textarea").wait_for()
    ofis.get_by_role("button", name="Kartı kapat").click()
    assert koltuk.evaluate("e => e === document.activeElement")
    for ad, secici in [("Şema", ".of-dugum"), ("Liste", ".of-liste tbody tr")]:
        ofis.get_by_role("tab", name=ad).click()
        ofis.locator(secici).first.wait_for()
        assert not koltuk.is_visible()
        kisi = ofis.locator(".of-dugum" if ad == "Şema" else ".of-liste tbody button").first
        eski = kisi.element_handle()
        kisi.press("Enter")
        kisiler[0]["durum"] = "bekliyor" if ad == "Şema" else "bos"
        ofis.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        ofis.wait_for_function("e => !e.isConnected", arg=eski)
        ofis.get_by_role("button", name="Kartı kapat").click()
        assert kisi.evaluate("e => e === document.activeElement")
    ofis.set_viewport_size({"width": 1440, "height": 900})
    ofis.goto(adres + "/#ofis/ajan/ada/sohbet")
    ileti = ofis.get_by_role("textbox", name="İleti")
    ileti.wait_for(state="visible")
    assert karti_kapat.evaluate("e => e === document.activeElement")
    ofis.get_by_role("tab", name="Durum", exact=True).click()
    ofis.get_by_role("tab", name="Sohbet", exact=True).click()
    assert ileti.evaluate("e => e === document.activeElement")
    ofis.keyboard.press("Escape")
    karti_kapat.wait_for(state="detached")
    bilgi = browser.new_page(viewport={"width": 390, "height": 844})
    bilgi.add_init_script(dinleme_kapali)
    bilgi.on("pageerror", lambda error: hatalar.append(str(error)))
    soket = []
    bilgi.route_web_socket("**/ws", soket.append)
    sohbet_id = "1234567890abcdef"
    saat = 1765540800
    bilgi.route("**/api/sohbet/gecmis", lambda r: r.fulfill(json={
        "sohbetler": [{"id": sohbet_id, "baslik": "Dünkü sohbet", "saat": saat}]}))
    bilgi.route("**/api/sohbet/gecmis/" + sohbet_id, lambda r: r.fulfill(json={
        "iletiler": [{"t": "asistan", "metin": "Önceki yanıt", "saat": saat}]}))
    bilgi.goto(adres)
    bilgi.wait_for_function("document.getElementById('konsolDurum').textContent === 'hazır'")
    soket[0].send(json.dumps({"t": "erisim", "dogrulandi": True, "bitis": 2100000000}))
    soket[0].send(json.dumps({"t": "gecmis", "mesgul": False, "olaylar": [
        {"t": "asistan", "metin": "Canlı sohbet burada kalır", "saat": saat}]}))
    bilgi.locator("#akis time").wait_for()
    bilgi.locator("#gecmisAc").click()
    bilgi.get_by_role("button", name="Dünkü sohbet", exact=False).click()
    bilgi.get_by_text("Önceki yanıt", exact=False).last.wait_for()
    assert bilgi.locator("#bilgiIcerik time").get_attribute("datetime") == bilgi.locator("#akis time").get_attribute("datetime")
    bilgi.keyboard.press("Escape")
    assert bilgi.locator("#gecmisAc").evaluate("e => e === document.activeElement")
    assert "Canlı sohbet burada kalır" in bilgi.locator("#akis").inner_text()

    istekler = []
    def konsol_istegi(metin):
        o = json.loads(metin)
        istekler.append(o)
        if o == {"t": "profil"}:
            soket[0].send(json.dumps({"t": "profil", "eposta": "ornek@example.org", "etkin": True, "dinleyebilir": True}))

        elif o.get("t") == "parti_kip":
            soket[0].send(json.dumps({"t": "erisim", "dogrulandi": True, "parti": o["islem"] == "ac", "bitis": 2100000000}))

    soket[0].on_message(konsol_istegi)
    bilgi.locator("#profilAc").click()
    bilgi.get_by_text("Bu cihaz etkin", exact=False).wait_for()
    assert "ornek@example.org" in bilgi.locator("#bilgiDurum").inner_text()
    bilgi.keyboard.press("Escape")
    soket[0].send(json.dumps({"t": "parti", "acik": False, "hedef": "tv"}))
    bilgi.locator("#odakAc").click()                  # telefonda kipler ve Parti düğmesi Odak görünümündedir
    bilgi.locator("#partiKip[aria-pressed=true]").click()
    bilgi.locator("#partiKip[aria-pressed=false]").click()
    bilgi.locator("#partiKip[aria-pressed=true]").click()
    bilgi.locator("#partiKip[aria-pressed=false]").wait_for()
    assert [i["islem"] for i in istekler if i["t"] == "parti_kip"] == ["kapat", "ac", "kapat"]
    bilgi.close()
    assert not hatalar, hatalar
    browser.close()
