//go:build windows

package main

// masa-dene el: sinama olaylari (--sina), ozet tablosu ve Win32
// yardimcilari (yalniz gelistirme denemesi; kurulu urunde yok).

import (
	"encoding/json"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/elkontrol"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/masa"
)

// kutu, noktalarin sinir dikdortgenidir (yalniz toplu sayi; nokta tutulmaz).
type kutu struct {
	var_                   bool
	solX, ustY, sagX, altY float64
}

func (k kutu) ekle(x, y float64) kutu {
	if !k.var_ {
		return kutu{true, x, y, x, y}
	}
	return kutu{true, math.Min(k.solX, x), math.Min(k.ustY, y), math.Max(k.sagX, x), math.Max(k.altY, y)}
}

func (k kutu) String() string {
	if !k.var_ {
		return "yok"
	}
	return fmt.Sprintf("(%.0f,%.0f)-(%.0f,%.0f), %.0fx%.0f px", k.solX, k.ustY, k.sagX, k.altY, k.sagX-k.solX, k.altY-k.ustY)
}

type zamanliNeden struct {
	z     time.Time
	neden string
}

type zamanliNokta struct {
	z time.Time
	n fare.Nokta
}

type sinaOlayi struct {
	ad   string
	sure time.Duration
}

func sinaCoz(s string) ([]sinaOlayi, error) {
	var l []sinaOlayi
	if strings.TrimSpace(s) == "" {
		return nil, nil
	}
	gecerli := map[string]bool{"fare": true, "kisayol": true, "panel": true, "dur": true, "bekle": true, "oldur-icerik": true, "oldur-tarayici": true, "goruntu": true, "cark": true, "serit": true,
		"gecirgen": true, "yakalama": true}
	for _, p := range strings.Split(s, ",") {
		ad, sure, ok := strings.Cut(strings.TrimSpace(p), "@")
		if !ok || !gecerli[ad] {
			return nil, fmt.Errorf("--sina: %q (biçim olay@süre; olaylar: fare, kisayol, panel, dur, bekle, oldur-icerik, oldur-tarayici, goruntu, cark, serit, gecirgen, yakalama)", p)
		}
		d, err := time.ParseDuration(sure)
		if err != nil {
			return nil, fmt.Errorf("--sina %q: %v", p, err)
		}
		l = append(l, sinaOlayi{ad, d})
	}
	return l, nil
}

func (o *elOturumu) sonuc(bicim string, arg ...any) {
	s := fmt.Sprintf(bicim, arg...)
	o.mu.Lock()
	o.sinaSonuc = append(o.sinaSonuc, s)
	o.mu.Unlock()
	o.yaz("SINAMA %s", s)
}

func (o *elOturumu) sinaUygula(s sinaOlayi, tarayiciPID uint32, goruntuYolu string) {
	o.yaz("SINAMA olayı: %s", s.ad)
	f, d, p := o.ek.Fare(), o.ek.Dinleyici(), o.ek.MasaPenceresi()
	switch s.ad {
	case "fare":
		_, h0 := d.Sayac()
		t := time.Now()
		if err := fare.SinaYabanciOlay(); err != nil {
			o.sonuc("fare: yabancı olay verilemedi: %v", err)
			return
		}
		go func() {
			for time.Since(t) < 500*time.Millisecond {
				if f.Durum().Duraklatildi {
					_, h1 := d.Sayac()
					o.sonuc("fare: imzasız fare olayı → kanca %d harici olay saydı → köprü %v içinde duraklatıldı", h1-h0, time.Since(t).Round(time.Millisecond))
					time.Sleep(400 * time.Millisecond)
					o.mu.Lock()
					ilk := o.ilkHariciFare
					o.mu.Unlock()
					if !ilk.IsZero() {
						o.sonuc("fare: sayfa duraklatmayı %v sonra bildirdi (kare harici=fare)", ilk.Sub(t).Round(time.Millisecond))
					} else {
						o.sonuc("fare: sayfadan harici=fare karesi GELMEDİ")
					}
					return
				}
				time.Sleep(2 * time.Millisecond)
			}
			o.sonuc("fare: 500 ms içinde duraklatma OLMADI")
		}()
	case "cark":
		go o.carkSina()
	case "serit":
		go o.seritSina()
	case "kisayol", "panel":
		is := elkontrol.IsKontrol
		if s.ad == "panel" {
			is = elkontrol.IsPanel
		}
		sira := o.ek.KisayolSirasi(is)
		if sira < 0 {
			o.sonuc("%s: bu iş için kısayol girdisi yok (WM_HOTKEY yollanamadı)", s.ad)
			return
		}
		if err := d.SinaKisayol(sira); err != nil {
			o.sonuc("%s: WM_HOTKEY yollanamadı: %v", s.ad, err)
			return
		}
		go func() {
			time.Sleep(400 * time.Millisecond)
			b := pencereSorgula(p.Tutamac())
			o.mu.Lock()
			ilkKapali := o.ilkHariciKapali
			o.mu.Unlock()
			if s.ad == "panel" {
				o.sonuc("panel: panel=%v, pencere %v, WS_EX_TRANSPARENT=%v", o.ek.Panel(), b.Dikdortgen, b.ExStil&0x20 != 0)
			} else {
				o.sonuc("kisayol: kontrol=%v, anahtar açık=%v, sayfa harici=kapali ilk kare %v", o.ek.Kontrol(), f.Durum().AnahtarAcik, !ilkKapali.IsZero())
			}
		}()
	case "dur":
		o.mu.Lock()
		sonKare := o.sonKare
		o.mu.Unlock()
		_ = o.ek.Gonder("sina_dur", nil)
		go o.bekciIzle("dur", sonKare)
	case "bekle":
		// Kurulu urunun "dur" sozu (masa_el): BEKLEME, dugmeler hemen birakilir;
		// sayfa BEKLEME bildirene dek kare uygulanmaz.
		basili := f.Durum().Basili
		o.ek.Beklet("sınama")
		go func() {
			time.Sleep(600 * time.Millisecond)
			o.mu.Lock()
			bekleme := o.durumKare["BEKLEME"]
			o.mu.Unlock()
			durum := "tamam"
			if f.Durum().Basili != 0 {
				durum = "OLMADI"
			}
			o.sonuc("bekle: basılıydı %v → şimdi %v; sayfaya bekle yollandı; BEKLEME karesi toplam %d — %s", basili, f.Durum().Basili, bekleme, durum)
		}()
	case "oldur-icerik":
		n := 0
		for pid, ad := range surecAgaci(tarayiciPID) {
			if pid != tarayiciPID && strings.EqualFold(ad, "msedgewebview2.exe") && strings.Contains(komutSatiri(pid), "--type=renderer") {
				if surecOldur(pid) == nil {
					n++
				}
			}
		}
		o.sonuc("oldur-icerik: %d içerik süreci sonlandırıldı", n)
		o.mu.Lock()
		sonKare := o.sonKare
		o.mu.Unlock()
		go o.bekciIzle("oldur-icerik", sonKare)
	case "oldur-tarayici":
		err := surecOldur(tarayiciPID)
		o.sonuc("oldur-tarayici: tarayıcı süreci %d sonlandırıldı (%v); basılı: %v", tarayiciPID, err, f.Durum().Basili)
	case "gecirgen":
		go o.gecirgenSina()
	case "yakalama":
		go o.yakalamaSina(goruntuYolu)
	case "goruntu":
		dd, err := p.Dikdortgen()
		if err == nil {
			var g *goruntu
			if g, err = ekranYakala(dd); err == nil {
				err = pngYaz(goruntuYolu, g)
			}
		}
		o.sonuc("goruntu: %s (%v)", goruntuYolu, err)
	}
}

// wsExGecirgen, WS_EX_TRANSPARENT (tiklama gecirgen pencere).
const wsExGecirgen = 0x20

// carkSina, sayfadaki ⚙ dugmesinin tiklama isleyicisini iki kez calistirir
// (ExecuteScript ile element.click(); gercek girdi verilmez): panel acilmali,
// pencere buyuyup tiklanabilir olmali; ikincide kapanmali. Once pencerede
// gorunen kisayol metinleri okunur.
func (o *elOturumu) carkSina() {
	p := o.ek.MasaPenceresi()
	if p == nil {
		return
	}
	if j, err := p.Calistir(`[document.getElementById("kisayolSatiri").textContent, document.getElementById("kisayolSatiri").className, document.getElementById("panelKisayol").textContent]`); err == nil {
		var m []string
		if json.Unmarshal([]byte(j), &m) == nil && len(m) == 3 {
			o.sonuc("cark: pencerede kısayol satırı %q (sınıf %q); panelde %q", m[0], m[1], strings.ReplaceAll(m[2], "\n", " / "))
		}
	} else {
		o.sonuc("cark: kısayol metni okunamadı: %v (OLMADI)", err)
	}
	for i, istenen := range []bool{true, false} {
		if _, err := p.Calistir(`document.getElementById("cark").click(); true`); err != nil {
			o.sonuc("cark: %d. tık verilemedi: %v (OLMADI)", i+1, err)
			return
		}
		t := time.Now()
		var panel bool
		for time.Since(t) < 2*time.Second {
			panel = o.ek.Panel()
			if panel == istenen {
				break
			}
			time.Sleep(5 * time.Millisecond)
		}
		sure := time.Since(t)
		time.Sleep(150 * time.Millisecond) // sayfa durum iletisini alsin
		b := pencereSorgula(p.Tutamac())
		sayfa, _ := p.Calistir(`[!document.getElementById("panel").hidden, document.getElementById("cark").classList.contains("acik")]`)
		gecirgen := b.ExStil&wsExGecirgen != 0
		durum := "tamam"
		if panel != istenen || gecirgen == istenen || sayfa != fmt.Sprintf("[%v,%v]", istenen, istenen) {
			durum = "OLMADI"
		}
		o.sonuc("cark: %d. tık (sayfanın ⚙ işleyicisi) → %v içinde panel=%v (beklenen %v), pencere %v, WS_EX_TRANSPARENT=%v, sayfada [panel görünür, ⚙ seçili]=%s — %s",
			i+1, sure.Round(time.Millisecond), panel, istenen, b.Dikdortgen, gecirgen, sayfa, durum)
		time.Sleep(300 * time.Millisecond)
	}
}

// seritSina (yalniz alistirma): fare bosken gercek imleci (imzali SendInput;
// kanca bizim sayar, duraklatma olmaz) ⚙ ✕ seridine goturur ve getirir. Her
// adimda pencerenin tiklama gecirgenligi ve imlecin altindaki ust duzey
// pencere (tiklama kime giderdi) denetlenir; sinirdaki gecikme iki yonden
// sinanir. TIKLAMAZ. Imlec sonunda eski yerine konur.
func (o *elOturumu) seritSina() {
	d, okur, gercek := o.ek.Dinleyici(), o.ek.Okuyucu(), o.ek.GercekSurucu()
	t0 := time.Now()
	for {
		s := d.SonHarici()
		if s.IsZero() || time.Since(s) > 1500*time.Millisecond {
			break
		}
		if time.Since(t0) > 10*time.Second {
			o.sonuc("serit: ATLANDI — gerçek fare 10 sn boyunca boş kalmadı (imleç oynatılmadı)")
			return
		}
		time.Sleep(100 * time.Millisecond)
	}
	p := o.ek.MasaPenceresi()
	b, var_ := o.ek.DugmeBolgesi()
	if p == nil || !var_ || o.ek.Panel() {
		o.sonuc("serit: düğme bölgesi gelmedi ya da panel açık (OLMADI)")
		return
	}
	h := p.Tutamac()
	ist, ok := istemciEkran(h)
	bas, err := okur.Konum()
	sanal, err2 := fare.SanalEkran()
	if !ok || err != nil || err2 != nil {
		o.sonuc("serit: pencere ya da imleç okunamadı (OLMADI)")
		return
	}
	ekr := masa.BolgeEkran(ist, masa.Bolge{X: b.X, Y: b.Y, Genislik: b.Genislik, Yukseklik: b.Yukseklik}, b.DPR)
	on := onPlanPenceresi()
	_, h0 := d.Sayac()
	orta, gen := (ekr.Ust+ekr.Alt)/2, ekr.Sag-ekr.Sol
	adimlar := []struct {
		ad  string
		n   fare.Nokta
		tik bool
	}{
		{"pencerenin içi, şeridin dışı", fare.Nokta{X: ekr.Sol - 120, Y: ekr.Alt + 60}, false},
		{"⚙ ortası", fare.Nokta{X: ekr.Sol + gen/4, Y: orta}, true},
		{"sağ kenarın 3 px dışı (içeriden gelince: pay içinde, tıklanabilir kalmalı)", fare.Nokta{X: ekr.Sag + 2, Y: orta}, true},
		{"80 px sol (şeridin dışı)", fare.Nokta{X: ekr.Sol - 80, Y: orta}, false},
		{"sol kenarın 3 px dışı (dışarıdan gelince: geçirgen kalmalı)", fare.Nokta{X: ekr.Sol - 3, Y: orta}, false},
		{"✕ ortası", fare.Nokta{X: ekr.Sol + gen*3/4, Y: orta}, true},
		{"şeridin 40 px altı", fare.Nokta{X: ekr.Sol + gen/2, Y: ekr.Alt + 40}, false},
	}
	o.sonuc("serit: şerit ekranda %v (CSS %.1fx%.1f × DPR %.2f), istemci alanı %v, pay %d px, yoklama %v", ekr, b.Genislik, b.Yukseklik, b.DPR, ist, dugmePay, dugmeAralik)
	// Gorsel titreme denetimi: pencerenin sag ic boslugundan (seridin altinda,
	// pencere zemini rgba(14,18,28,.96)) 4x120 piksel her adimda ~8 ms'de bir
	// ekrandan yakalanir (yalniz bellekte). Gecirgenlik degisirken pencere bir
	// an kaybolsa zemin rengi bozulur.
	zemin := masa.Dikdortgen{Sol: ist.Sag - 7, Ust: ekr.Alt + 20, Sag: ist.Sag - 3, Alt: ekr.Alt + 140}
	ornek, enSapma := 0, 0.0
	zeminSapma := func() (float64, bool) {
		g, err := ekranYakala(zemin)
		if err != nil {
			return 0, false
		}
		s := 0.0
		for y := 0; y < g.y; y++ {
			for x := 0; x < g.g; x++ {
				r, gg, bb := g.rgb(x, y)
				s = math.Max(s, math.Max(math.Abs(r-14), math.Max(math.Abs(gg-18), math.Abs(bb-28))))
			}
		}
		return s, true
	}
	zeminOrnekle := func() {
		if s, ok := zeminSapma(); ok {
			ornek++
			enSapma = math.Max(enSapma, s)
		}
	}
	onceSapma, _ := zeminSapma()
	hepsi, noAktif := true, true
	for _, a := range adimlar {
		_ = gercek.Tasi(a.n, sanal)
		t := time.Now()
		gecen := time.Duration(-1)
		for time.Since(t) < 400*time.Millisecond {
			zeminOrnekle()
			if (pencereSorgula(h).ExStil&wsExGecirgen == 0) == a.tik {
				gecen = time.Since(t)
				break
			}
			time.Sleep(2 * time.Millisecond)
		}
		// Kararli mi: birkac yoklama araligi sonra yine ayni olmali (sinirda
		// titreme ya da gecikmeli ters gecis yok).
		for t2 := time.Now(); time.Since(t2) < 5*dugmeAralik; {
			zeminOrnekle()
			time.Sleep(6 * time.Millisecond)
		}
		ex := pencereSorgula(h).ExStil
		tiklanabilir := ex&wsExGecirgen == 0
		if ex&0x08000000 == 0 { // WS_EX_NOACTIVATE
			noAktif = false
		}
		k, _ := okur.Konum()
		bizim := noktadakiKok(a.n.X, a.n.Y) == h
		durum := "tamam"
		if gecen < 0 || tiklanabilir != a.tik || bizim != a.tik || k != a.n {
			durum, hepsi = "OLMADI", false
		}
		o.sonuc("serit: imleç %v (%s): tıklanabilir=%v (beklenen %v; %v sonra, 150 ms sonra da), imlecin altındaki pencere bizim=%v, imleç şimdi %v — %s",
			a.n, a.ad, tiklanabilir, a.tik, gecen.Round(time.Millisecond), bizim, k, durum)
	}
	_ = gercek.Tasi(bas, sanal)
	time.Sleep(60 * time.Millisecond)
	k, _ := okur.Konum()
	_, h1 := d.Sayac()
	gecis := p.BolgeIzlemi().Gecis
	ek := ""
	if h1 != h0 {
		ek = fmt.Sprintf("; UYARI: bu arada %d harici fare olayı (kullanıcı fareyi oynattı; sonuç güvenilmez)", h1-h0)
	}
	titreme := "yok"
	if onceSapma > 20 {
		titreme = "ÖLÇÜLEMEDİ (bölge zemin değil)"
	} else if enSapma > 40 {
		titreme, hepsi = "VAR", false
	}
	if !noAktif || onPlanPenceresi() != on {
		hepsi = false
	}
	o.sonuc("serit: bitti (%s): imleç geri kondu %v → %v; WS_EX_NOACTIVATE hep vardı %v; ön plan penceresi değişmedi %v; toplam geçiş %d; harici olay %d; görsel titreme %s (zemin %v, %d yakalama, en büyük renk sapması %.0f, önce %.0f; eşik 40)%s",
		map[bool]string{true: "hepsi tamam", false: "OLMADI"}[hepsi], bas, k, noAktif, onPlanPenceresi() == on, gecis, h1-h0, titreme, zemin, ornek, enSapma, onceSapma, ek)
}

// bekciIzle, sayfa kare yollamayi kesince bekcinin basili dugmeyi ne kadar
// surede biraktigini olcer.
func (o *elOturumu) bekciIzle(ad string, sonKare time.Time) {
	f := o.ek.Fare()
	basili := f.Durum().Basili
	t := time.Now()
	for time.Since(t) < 3*time.Second {
		o.mu.Lock()
		var b zamanliNeden
		for _, z := range o.emniyetBirak {
			if b.z.IsZero() && z.z.After(t.Add(-time.Second)) {
				b = z
			}
		}
		o.mu.Unlock()
		if !b.z.IsZero() {
			o.sonuc("%s: basılıydı %v → son kareden %v sonra bırakıldı (%s)", ad, basili, b.z.Sub(sonKare).Round(time.Millisecond), b.neden)
			return
		}
		if basili == 0 {
			o.sonuc("%s: olay anında basılı düğme yoktu (senaryo 'basili' ile deneyin)", ad)
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	o.sonuc("%s: 3 sn içinde bırakılmadı (basılı %v)", ad, f.Durum().Basili)
}

// ------------------------------------------------------------ ozet

func dagilim(v []float64) (ort, p95, en float64) {
	if len(v) == 0 {
		return 0, 0, 0
	}
	s := append([]float64(nil), v...)
	sort.Float64s(s)
	top := 0.0
	for _, x := range s {
		top += x
	}
	return top / float64(len(s)), s[min(len(s)-1, len(s)*95/100)], s[len(s)-1]
}

func (o *elOturumu) ozetYaz(oz *ozet, fd fare.Durum, once, sonra agacOlcumu, olcumVar bool, tarayiciPID uint32, veri string, veriVerildi bool, neden string) {
	yuklenmeSayisi := o.ek.YuklenmeSayisi()
	elAyar := o.ek.ElAyari()
	araAdim := o.ek.AraAdim()
	saglikUyarisi := o.ek.SaglikUyarisi()
	kisayolNotu, kisayolSn := o.ek.KisayolNotlari(), o.ek.KisayolDurumu()
	dugmeBolge, dugmeBolgeVar := o.ek.DugmeBolgesi()
	var bi masa.BolgeIzlemi
	if p := o.ek.MasaPenceresi(); p != nil {
		bi = p.BolgeIzlemi()
	}
	b, h := o.ek.Dinleyici().Sayac()
	o.mu.Lock()
	defer o.mu.Unlock()
	o.tekerlekYazKilitli(map[bool]string{true: "GERÇEK", false: "ALIŞTIRMA"}[o.kip == elkontrol.KipGercek])
	fmt.Println()
	if y := o.yuklendi; y != nil {
		sonuc := "çalışıyor"
		if !y.Guvenli || !y.GPU.WebGL {
			sonuc = "çekinceli"
		}
		oz.ekle(2, "Sayfa (güvenli bağlam, CSP, WebGL)", sonuc, "isSecureContext=%v, WebGL çizici %q, rVFC %v, yükleme %d kez", y.Guvenli, y.GPU.Cizici, y.RVFC, yuklenmeSayisi)
	} else {
		oz.ekle(2, "Sayfa (güvenli bağlam, CSP, WebGL)", "çalışmıyor", "sayfa yüklendi iletisi gelmedi")
	}
	for _, h := range o.hatalar {
		oz.ekle(2, "Sayfa hatası", "çalışmıyor", "%s: %s", h.Asama, h.Ileti)
	}
	if h := o.hazir; h != nil && h.Kaynak == elkontrol.KaynakKamera {
		sonuc := "çalışıyor"
		if h.Temsilci != "GPU" {
			sonuc = "çekinceli"
		}
		oz.ekle(3, "MediaPipe modeli ve temsilci", sonuc, "temsilci %s, kurulum %.0f ms, ES modülü %.0f ms, tuval çizicisi %q%s", h.Temsilci, h.ModelMs, h.WasmMs, h.Cizici,
			map[bool]string{true: ", GPU hatası: " + h.GPUHata, false: ""}[h.GPUHata != ""])
		kfps, not := 0.0, ""
		if o.ist != nil {
			kfps = o.ist.KameraFPS
		}
		sonuc = "çalışıyor"
		if kfps > 0 && kfps < 20 {
			sonuc, not = "çekinceli", " — IŞIK AZ olabilir (kamera kareyi uzun pozlamayla yavaşlatıyor)"
		}
		izNot := "iz istatistiği yok"
		if o.ist != nil && o.ist.Iz != nil {
			izNot = fmt.Sprintf("MediaStreamTrack.stats: kamera ürettiği %.1f fps, teslim %.1f fps, atılan %d", o.ist.Iz.ToplamFPS, o.ist.Iz.TeslimFPS, o.ist.Iz.Atilan)
		}
		oz.ekle(4, "Kamera", sonuc, "%q %dx%d, ayarlanan %.0f fps, işlenen (rVFC) %.1f fps%s; %s; istek %s; yetenekler %s",
			h.Kamera.Etiket, h.Kamera.Genislik, h.Kamera.Yukseklik, h.Kamera.KareHizi, kfps, not, izNot, h.Kamera.Kisit, string(h.Kamera.Yetenek))
	} else if o.kaynak == elkontrol.KaynakKamera {
		oz.ekle(3, "MediaPipe modeli ve temsilci", "çalışmıyor", "hazır iletisi gelmedi")
	}
	goOrt, goP95, goEn := dagilim(o.goIsleme)
	if s := o.ist; s != nil {
		g := func(ad string) el.Dagilim { return s.Gecikme[ad] }
		satir := fmt.Sprintf("%d kare / %.1f sn, %.1f kare/sn (kamera %.1f, atlanan %d); kamera→işlem ort %.1f ms (p95 %.1f), model ort %.1f (p95 %.1f, en %.1f), kamera→Go ort %.1f (p95 %.1f), gidiş-dönüş ort %.2f (p95 %.2f), Go işleme ort %.0f µs (p95 %.0f, en %.0f)",
			s.Kare, s.SureSn, s.FPS, s.KameraFPS, s.Atlanan, g("yakalama").Ort, g("yakalama").P95, g("model").Ort, g("model").P95, g("model").En, g("toplam").Ort, g("toplam").P95, g("gidis_donus").Ort, g("gidis_donus").P95, goOrt, goP95, goEn)
		sonuc := "çalışıyor"
		if s.Kare < 10 {
			sonuc = "çalışmıyor"
		}
		oz.ekle(5, "Kare işleme ve gecikme", sonuc, "%s", satir)
		fmt.Printf("Durum süreleri (ms): %v; el görülen kare (sayfa) %d\n", s.Durumlar, s.ElKare)
	} else {
		oz.ekle(5, "Kare işleme ve gecikme", "çalışmıyor", "istatistik gelmedi (Go %d kare aldı)", o.kareSayisi)
	}
	if olcumVar {
		oz.ekle(6, "Kaynak (süreç ağacı, kararlı izleme)", "çekinceli", "%.1f sn boyunca CPU %%%.1f bir çekirdeğin (TSC; saat kesmesiyle %%%.1f), özel bellek %.0f MiB, çalışma kümesi %.0f MiB, %d süreç",
			sonra.zaman.Sub(once.zaman).Seconds(), donguYuzdesi(once, sonra), cpuYuzdesi(once, sonra), mib(sonra.ozel), mib(sonra.calisma), len(sonra.adlar))
	}
	ozetEylem := el.EylemOzeti(o.gelenEylem)
	uygulanan := el.EylemOzeti(o.uygulananEylem)
	if o.kaynak == elkontrol.KaynakKamera {
		if o.elKare == 0 {
			if len(o.gelenEylem) == 0 && o.durumKare["ETKIN"] == 0 && o.durumKare["DURAKLADI"] == 0 {
				oz.ekle(7, "El yokken durum ve eylem", "çalışıyor", "kadrajda el görülmedi; %d kare BEKLEME, eylem yok, imleç hareketi %d", o.durumKare["BEKLEME"], o.hareketSayi)
			} else {
				oz.ekle(7, "El yokken durum ve eylem", "çalışmıyor", "el yokken durumlar %v, eylemler %v", o.durumKare, ozetEylem)
			}
		} else {
			oz.ekle(7, "El yokken durum ve eylem", "denenmedi", "kadrajda el görüldü (%d kare): durumlar %v, duruşlar %v, imleç hedeflerinin sınırı %v, eylemler %v", o.elKare, o.durumKare, o.pozKare, o.hedefKutu, ozetEylem)
		}
	}
	if sb := o.senaryoBilgi; sb != nil {
		sayfa := []string(nil)
		if o.senaryoBitti != nil {
			sayfa = o.senaryoBitti.Uretilen
		}
		esit := strings.Join(sb.Beklenen, ",") == strings.Join(ozetEylem, ",") && (sayfa == nil || strings.Join(sayfa, ",") == strings.Join(ozetEylem, ","))
		koprude := strings.Join(uygulanan, ",") == strings.Join(ozetEylem, ",")
		sonuc := "çalışıyor"
		if !esit {
			sonuc = "çalışmıyor"
		}
		if o.senaryoBitti == nil && o.senaryo != "basili" {
			sonuc = "çekinceli"
		}
		if yuklenmeSayisi > 1 {
			sonuc = "çekinceli" // sayfa yeniden yuklendi: senaryo bastan basladi
		}
		oz.ekle(8, "Sentetik: sayfa → Go eylem dizisi", sonuc, "beklenen %v; sayfa %v; Go'ya gelen %v; köprünün uyguladığı %v (eşit %v)", sb.Beklenen, sayfa, ozetEylem, uygulanan, koprude)
		if o.kip == elkontrol.KipGercek && sb.Kare != nil {
			ort, p95, en := dagilim(o.imlecHatalari)
			kx, bx, ky, by := math.Inf(1), math.Inf(-1), math.Inf(1), math.Inf(-1)
			// Mutlak: senaryonun ilk 1,25 sn'si (el yok + acik avuc + imlecin
			// baslangic yerinden karenin kosesine gelisi) sayilmaz. Goreli: imlec
			// zaten ortadan baslar, butun yol sayilir.
			for _, n := range o.verilenler {
				if sb.Goreli == nil && n.z.Before(o.senaryoZaman.Add(1250*time.Millisecond)) {
					continue
				}
				kx, bx = math.Min(kx, float64(n.n.X)), math.Max(bx, float64(n.n.X))
				ky, by = math.Min(ky, float64(n.n.Y)), math.Max(by, float64(n.n.Y))
			}
			kare := *sb.Kare
			if sb.Goreli != nil && o.etkinBas != nil {
				// Goreli: beklenen yol monitor ortasindan baslar; gercek yol imlecin
				// ETKIN'e giristeki gercek yerinden (arada kullanici imleci oynatmis
				// olabilir) baslar: karsilastirma bu baslangica gore.
				dx, dy := o.etkinBas.X-sb.Goreli.Bas.X, o.etkinBas.Y-sb.Goreli.Bas.Y
				kare.Sol, kare.Sag, kare.Ust, kare.Alt = kare.Sol+dx, kare.Sag+dx, kare.Ust+dy, kare.Alt+dy
			}
			sapma := math.Max(math.Max(math.Abs(kx-kare.Sol), math.Abs(bx-kare.Sag)), math.Max(math.Abs(ky-kare.Ust), math.Abs(by-kare.Alt)))
			sonuc := "çalışıyor"
			if len(o.imlecHatalari) < 20 || en > 2 || sapma > 8 {
				sonuc = "çalışmıyor"
			}
			kapanma := ""
			if sb.Goreli != nil && len(o.verilenler) > 0 && o.etkinBas != nil {
				son := o.verilenler[len(o.verilenler)-1].n
				g := math.Hypot(float64(son.X)-o.etkinBas.X, float64(son.Y)-o.etkinBas.Y)
				kapanma = fmt.Sprintf("; ETKİN başı %v, kapanma (son nokta − ETKİN başı) %.1f px, benzetimde beklenen %.1f px", *o.etkinBas, g, sb.Goreli.Kapanma)
				if math.Abs(g-sb.Goreli.Kapanma) > 4 {
					sonuc = "çalışmıyor"
				}
			}
			oz.ekle(9, "Gerçek: imleç verilen hedefi izledi", sonuc, "kip %s, %d ölçüm: GetCursorPos − verilen hedef ort %.2f px, p95 %.2f, en %.2f; verilen yolun sınırı (%.0f,%.0f)-(%.0f,%.0f), beklenen (%.0f,%.0f)-(%.0f,%.0f), en büyük sapma %.1f px%s; ara değer adımı %d; bas %d, tekerlek %d (engellenen %d)",
				elAyar.ImlecKipi(), len(o.imlecHatalari), ort, p95, en, kx, ky, bx, by, kare.Sol, kare.Ust, kare.Sag, kare.Alt, sapma, kapanma, araAdim, fd.Sayac.Bas, fd.Sayac.Tekerlek, fd.Sayac.Engellenen)
		}
	}
	fmt.Printf("İmleç kipi kareleri %v; kavrama karesi %d, kenara yakın kare %d; ara değer adımı %d\n", o.kipKare, o.kavramaKare, o.kenarKare, araAdim)
	oz.ekle(10, "Fiziksel fare algılayıcısı", map[bool]string{true: "çekinceli", false: "çalışıyor"}[saglikUyarisi != ""],
		"kanca: bizim %d, harici %d olay; duraklatma bölümü %d, harici=fare kare %d, duraklamada verilen hareket %d%s", b, h, o.fareBolumu, o.hariciKare["fare"], o.duraklamaHareket,
		map[bool]string{true: "; UYARI " + saglikUyarisi, false: ""}[saglikUyarisi != ""])
	// Bir is icin hic kisayol yoksa calismiyor; biri dustu ya da yedegi
	// kaydedildiyse (is yine kisayollu) cekinceli.
	ksonuc := "çalışıyor"
	for _, n := range kisayolNotu {
		if strings.Contains(n, "KAYDEDİLEMEDİ") || strings.Contains(n, "yerine") {
			ksonuc = "çekinceli"
		}
	}
	if len(kisayolSn["kapat"]) == 0 || len(kisayolSn["panel"]) == 0 {
		ksonuc = "çalışmıyor"
	}
	oz.ekle(13, "Genel kısayollar (RegisterHotKey)", ksonuc, "kayıtlı: aç/kapa %v, ayar paneli %v; %s", kisayolSn["kapat"], kisayolSn["panel"], strings.Join(kisayolNotu, "; "))
	dsonuc := "çalışıyor"
	if !dugmeBolgeVar {
		dsonuc = "çalışmıyor"
	}
	var sonEkran masa.Dikdortgen
	if len(bi.Ekran) > 0 {
		sonEkran = bi.Ekran[0]
	}
	oz.ekle(14, "Üst düğmeler ⚙ ✕ (tıklanır şerit)", dsonuc, "bölge geldi %v (CSS %.1f,%.1f %.1fx%.1f, DPR %.2f; son ekran %v); imleç şeride %d kez girip çıktı (tıklama geçirgenliği değişti); panel açma/kapama %v",
		dugmeBolgeVar, dugmeBolge.X, dugmeBolge.Y, dugmeBolge.Genislik, dugmeBolge.Yukseklik, dugmeBolge.DPR, sonEkran, bi.Gecis, o.panelNeden)
	// Asama 13: hareket kisayollari (alistirmada yalniz yazildi). o.mu bu
	// islevin basindan beri tutuluyor (burada yeniden
	// kilitlemek ozeti sonsuza dek bekletiyordu; pencere o anda zaten kapali).
	ksl := append([]string(nil), o.kisayollar...)
	if len(ksl) > 0 {
		hsonuc := "çalışıyor"
		for _, s := range ksl {
			if strings.Contains(s, "REDDEDİLDİ") {
				hsonuc = "çekinceli"
			}
		}
		oz.ekle(15, "Hareket kısayolları (Aşama 13)", hsonuc, "%d kısayol: %s", len(ksl), strings.Join(ksl, "; "))
	}
	for _, s := range o.sinaSonuc {
		sonuc := "çalışıyor"
		if strings.Contains(s, "OLMADI") || strings.Contains(s, "GELMEDİ") || strings.Contains(s, "bırakılmadı") || strings.Contains(s, "yollanamadı") || strings.Contains(s, "verilemedi") {
			sonuc = "çalışmıyor"
		} else if strings.Contains(s, "ATLANDI") {
			sonuc = "denenmedi"
		}
		oz.ekle(11, "Sınama olayı", sonuc, "%s", s)
	}
	if o.bilinmeyenEylem > 0 {
		fmt.Printf("Bilinmeyen eylem türü: %d (atlandı)\n", o.bilinmeyenEylem)
	}
	// Temizlik
	kalan := surecAgaci(uint32(os.Getpid()))
	delete(kalan, uint32(os.Getpid()))
	tarayiciYok := tarayiciPID == 0 || surecBitmesiniBekle(tarayiciPID, 0)
	_, veriHata := os.Stat(veri)
	klasor := "silindi"
	if veriVerildi {
		klasor = "verilen klasör korundu"
	} else if veriHata == nil {
		klasor = "SİLİNEMEDİ"
	}
	sonuc := "çalışıyor"
	if len(kalan) > 0 || !tarayiciYok || fd.Basili != 0 || klasor == "SİLİNEMEDİ" {
		sonuc = "çalışmıyor"
	}
	oz.ekle(12, "Temiz çıkış", sonuc, "neden: %s; basılı düğme %v (kapanışta bırakılan %d); tarayıcı süreci çıktı %v; kalan alt süreç %d %v; veri klasörü %s; köprü sayacı %+v",
		neden, fd.Basili, o.kapanisBirakma, tarayiciYok, len(kalan), kalan, klasor, fd.Sayac)
	oz.yaz()
}

// ------------------------------------------------------------ Win32 yardimcilari

// komutSatiri, surecin komut satiridir (okunamazsa bos).
func komutSatiri(pid uint32) string {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return ""
	}
	defer windows.CloseHandle(h)
	buf := make([]byte, 64<<10)
	var n uint32
	if err := windows.NtQueryInformationProcess(h, windows.ProcessCommandLineInformation, unsafe.Pointer(&buf[0]), uint32(len(buf)), &n); err != nil {
		return ""
	}
	us := (*windows.NTUnicodeString)(unsafe.Pointer(&buf[0]))
	return us.String()
}

func surecOldur(pid uint32) error {
	h, err := windows.OpenProcess(windows.PROCESS_TERMINATE, false, pid)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(h)
	return windows.TerminateProcess(h, 99)
}

// pngYaz, BGRA goruntuyu PNG olarak yazar (yalniz sentetik kipte pencere
// duzeni denetimi icin; kamera goruntusu yoktur).
func pngYaz(yol string, g *goruntu) error {
	img := image.NewRGBA(image.Rect(0, 0, g.g, g.y))
	for y := 0; y < g.y; y++ {
		for x := 0; x < g.g; x++ {
			r, gg, b := g.rgb(x, y)
			img.SetRGBA(x, y, color.RGBA{uint8(r), uint8(gg), uint8(b), 255})
		}
	}
	if err := os.MkdirAll(filepath.Dir(yol), 0o700); err != nil {
		return err
	}
	f, err := os.Create(yol)
	if err != nil {
		return err
	}
	defer f.Close()
	return png.Encode(f, img)
}
