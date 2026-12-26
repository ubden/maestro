//go:build windows

package main

// masa-dene: Asama 7.1/7.2 gelistirme komutu. Ayri gecici veri klasoru ve
// 127.0.0.1'de rastgele portlarla calisir; kurulu servise, borularina ve
// veri klasorlerine dokunmaz. Kamera goruntusu ve ses diske yazilmaz;
// yalniz turetilmis sayilar (seviye, parlaklik) yazdirilir.

import (
	_ "embed"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"math"
	"net"
	"net/http"
	"os"
	"runtime"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/masa"
)

//go:embed masa_dene_sayfa.html
var masaDeneSayfa []byte

const masaDeneKullanim = `Kullanım: maestro-ajan-istemci masa-dene <alt komut> [seçenekler]   (geliştirme)

  pencere [--medya] [--tikla] [--alkis] [--yontem Y] [--goster-sure 1.5s]
      Saydam üst pencere denetimleri: çerçeve/görev çubuğu, üstte, saydamlık (ekran
      yakalama ile), odak, tıklama geçirgenliği, DPI, ileti, izinler, otomatik oynatma.
      --medya  mikrofon (2 sn seviye) ve kamera (parlaklık) denemesi, yabancı köken reddi
      --tikla  pencerenin opak karesine gerçek bir tık gönderir (imleç geri konur)
      --alkis  medya denemesi sürerken alkış dinleyicisini de açar (birlikte yakalama)
      --yontem varsayilan|yonlendirmesiz|bulanik-arka|katmanli|yok
  olcum [--yontem Y]
      Gösterme gecikmesi (soğuk/gizli/askıda) ve boşta CPU/RAM (görünür, gizli, askıda, kapalı).
  alkis [--sure 30s] [--aciklama] [--hassasiyet 1-10] [--olcum]
      Çift alkış dinleyicisi: algılama satırları, aygıt adı, saniyede bir seviye çubuğu.
  el [--gercek] [--sure 30s] [--ayar DOSYA] [...]
      El hareketiyle fare (Aşama 8 prototipi). Varsayılan ALIŞTIRMA: girdi gönderilmez.
      Ayrıntı: masa-dene el -h
  tunel --veri DİZİN [--merkez URL] [--sayfa YOL] [--pencere=false] [--sure SÜRE]
      Masa tüneli (Aşama 7.3): deneme kimliğiyle bilet alır, 127.0.0.1 vekilini açar,
      pencereyi vekil üzerinden merkezdeki panele yönlendirir. Ayrıntı: masa-dene tunel -h
  zincir --merkez URL --kimlik DİZİN [--dongu N] [--olcum] [--tepsi] [...]
      Masa denetleyicisinin tamamı (Aşama 7.5): alkış → vekil → pencere → karşılama → kapanış,
      kurulu servisin dışında, deneme kimliğiyle. Yerel yığın: go run ./araclar/masa-yigin
`

func masaDene(arg []string) int {
	if len(arg) == 0 {
		fmt.Fprint(os.Stderr, masaDeneKullanim)
		return cikisKullanim
	}
	switch arg[0] {
	case "pencere":
		return masaDenePencere(arg[1:])
	case "olcum":
		return masaDeneOlcum(arg[1:])
	case "alkis":
		return masaDeneAlkis(arg[1:])
	case "el":
		return masaDeneEl(arg[1:])
	case "tunel":
		return masaDeneTunel(arg[1:])
	case "zincir":
		return masaDeneZincir(arg[1:])
	}
	fmt.Fprint(os.Stderr, masaDeneKullanim)
	return cikisKullanim
}

// iletiKutusu, sayfadan gelen iletileri ture gore bekletir.
type iletiKutusu struct {
	mu sync.Mutex
	k  map[string]chan masa.Ileti
}

func (k *iletiKutusu) kanal(t string) chan masa.Ileti {
	k.mu.Lock()
	defer k.mu.Unlock()
	if k.k == nil {
		k.k = map[string]chan masa.Ileti{}
	}
	c := k.k[t]
	if c == nil {
		c = make(chan masa.Ileti, 32)
		k.k[t] = c
	}
	return c
}

func (k *iletiKutusu) koy(i masa.Ileti) {
	select {
	case k.kanal(i.T) <- i:
	default:
	}
}

func (k *iletiKutusu) bekle(t string, sure time.Duration) (masa.Ileti, bool) {
	select {
	case i := <-k.kanal(t):
		return i, true
	case <-time.After(sure):
		return masa.Ileti{}, false
	}
}

// denemeSunuculari, iki ayri koken (iki port) acar: birincisi sayfayi,
// ikincisi yabanci koken sayfalarini sunar.
func denemeSunuculari() (koken1, koken2 string, kapat func(), err error) {
	l1, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return "", "", nil, err
	}
	l2, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		l1.Close()
		return "", "", nil, err
	}
	m1 := http.NewServeMux()
	m1.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		_, _ = w.Write(masaDeneSayfa)
	})
	m2 := http.NewServeMux()
	m2.HandleFunc("/cerceve", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		fmt.Fprint(w, `<!doctype html><meta charset="utf-8"><script>
(async () => { const t0 = performance.now(); let r;
  try { const s = await navigator.mediaDevices.getUserMedia({audio: true}); r = {ok: true}; s.getTracks().forEach(t => t.stop()); }
  catch (e) { r = {ok: false, hata: e.name}; }
  r.sure_ms = Math.round(performance.now() - t0); r.guvenli = window.isSecureContext;
  parent.postMessage(Object.assign({tur: "cerceve_sonuc"}, r), "*"); })();
</script>`)
	})
	m2.HandleFunc("/yabanci", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		fmt.Fprint(w, `<!doctype html><meta charset="utf-8"><body style="background:transparent"><script>
(async () => { const t0 = performance.now(); let r;
  try { const s = await navigator.mediaDevices.getUserMedia({audio: true}); r = {ok: true}; s.getTracks().forEach(t => t.stop()); }
  catch (e) { r = {ok: false, hata: e.name}; }
  r.sure_ms = Math.round(performance.now() - t0); r.guvenli = window.isSecureContext; r.adres = location.href;
  window.chrome.webview.postMessage({t: "yabanci_sonuc", veri: r}); })();
</script>`)
	})
	s1 := &http.Server{Handler: m1, ReadHeaderTimeout: 5 * time.Second}
	s2 := &http.Server{Handler: m2, ReadHeaderTimeout: 5 * time.Second}
	go s1.Serve(l1)
	go s2.Serve(l2)
	kapat = func() { s1.Close(); s2.Close() }
	return "http://" + l1.Addr().String(), "http://" + l2.Addr().String(), kapat, nil
}

func portu(koken string) string {
	if i := strings.LastIndexByte(koken, ':'); i >= 0 {
		return koken[i+1:]
	}
	return ""
}

// geciciVeri, WebView2 icin gecici kullanici veri klasorudur; sil, tarayici
// sureci cikinca cagrilir.
func geciciVeri(verilen string) (string, func(), error) {
	if verilen != "" {
		return verilen, func() {}, nil
	}
	d, err := os.MkdirTemp("", "maestro-masa-dene-")
	if err != nil {
		return "", nil, err
	}
	return d, func() {
		for i := 0; i < 20; i++ {
			if os.RemoveAll(d) == nil {
				return
			}
			time.Sleep(250 * time.Millisecond)
		}
		fmt.Printf("uyarı: geçici klasör silinemedi: %s\n", d)
	}, nil
}

type madde struct {
	no    int
	ad    string
	sonuc string // "çalışıyor", "çekinceli", "çalışmıyor", "denenmedi"
	kanit string
}

type ozet struct{ m []madde }

func (o *ozet) ekle(no int, ad, sonuc, kanit string, arg ...any) {
	o.m = append(o.m, madde{no, ad, sonuc, fmt.Sprintf(kanit, arg...)})
}

func (o *ozet) yaz() {
	sort.SliceStable(o.m, func(i, j int) bool { return o.m[i].no < o.m[j].no })
	fmt.Println("\n=== ÖZET ===")
	for _, m := range o.m {
		fmt.Printf("%2d. %-38s %-11s %s\n", m.no, m.ad, m.sonuc, m.kanit)
	}
}

func jsonYaz(ad string, v json.RawMessage) {
	if len(v) == 0 {
		fmt.Printf("%s: (yok)\n", ad)
		return
	}
	fmt.Printf("%s: %s\n", ad, string(v))
}

type sayfaBolge struct{ X, Y, W, H float64 }

type sayfaBolgeleri struct {
	DPR       float64    `json:"dpr"`
	Saydam    sayfaBolge `json:"saydam"`
	Opak      sayfaBolge `json:"opak"`
	Serit     sayfaBolge `json:"serit"`
	SeritRenk [3]float64 `json:"serit_renk"`
	SeritAlfa float64    `json:"serit_alfa"`
}

func (s *sayfaBolge) UnmarshalJSON(b []byte) error {
	var v struct{ X, Y, W, H float64 }
	if err := json.Unmarshal(b, &v); err != nil {
		return err
	}
	*s = sayfaBolge(v)
	return nil
}

// saydamlikOlcumu, gosterilmis pencerenin ekran yakalamasini, gosterilmeden
// onceki yakalamayla karsilastirir.
type saydamlikOlcumu struct {
	saydamFark, saydamOran float64 // bos bolge: taban ile fark
	opakRenk               [3]float64
	opakFark               float64 // eflatundan uzaklik
	alfa                   float64 // serit alfa tahmini
	tabanOpakFark          float64 // taban, eflatundan ne kadar uzak (denetimin anlamli olmasi icin)
}

func saydamlikOlc(taban, olc *goruntu, b sayfaBolgeleri) (saydamlikOlcumu, pikselBolge, pikselBolge, pikselBolge) {
	s := cssBolge(b.Saydam.X, b.Saydam.Y, b.Saydam.W, b.Saydam.H, b.DPR, 4, olc.g, olc.y)
	o := cssBolge(b.Opak.X, b.Opak.Y, b.Opak.W, b.Opak.H, b.DPR, 4, olc.g, olc.y)
	r := cssBolge(b.Serit.X, b.Serit.Y, b.Serit.W, b.Serit.H, b.DPR, 4, olc.g, olc.y)
	var m saydamlikOlcumu
	m.saydamFark, m.saydamOran = bolgeFarki(taban, olc, s)
	m.opakRenk = bolgeOrtalama(olc, o)
	m.opakFark = renkUzakligi(m.opakRenk, [3]float64{255, 0, 255})
	m.tabanOpakFark = renkUzakligi(bolgeOrtalama(taban, o), [3]float64{255, 0, 255})
	m.alfa = alfaTahmini(olc, taban, r, b.SeritRenk)
	return m, s, o, r
}

func renkUzakligi(a, b [3]float64) float64 {
	return (math.Abs(a[0]-b[0]) + math.Abs(a[1]-b[1]) + math.Abs(a[2]-b[2])) / 3
}

func (m saydamlikOlcumu) String() string {
	return fmt.Sprintf("boş bölge taban farkı %.2f (farklı piksel %%%.1f), opak kare (%.0f,%.0f,%.0f) eflatundan fark %.1f (taban %.1f), şerit alfa ≈ %.2f (sayfa 0.50)",
		m.saydamFark, 100*m.saydamOran, m.opakRenk[0], m.opakRenk[1], m.opakRenk[2], m.opakFark, m.tabanOpakFark, m.alfa)
}

func masaDenePencere(arg []string) int {
	fs := flag.NewFlagSet("masa-dene pencere", flag.ContinueOnError)
	medya := fs.Bool("medya", false, "mikrofon ve kamera denemesi")
	tik := fs.Bool("tikla", false, "opak kareye gerçek tık gönder")
	alkisla := fs.Bool("alkis", false, "medya sırasında alkış dinleyicisini de aç")
	yontemAdi := fs.String("yontem", "varsayilan", "saydamlık yöntemi")
	gosterSure := fs.Duration("goster-sure", 1500*time.Millisecond, "ölçümlerden sonra pencerenin açık kalma süresi")
	veriVer := fs.String("veri", "", "WebView2 veri klasörü (boş: geçici)")
	gelistirici := fs.Bool("gelistirici", false, "geliştirici araçları açık")
	gecirgenBasla := fs.Bool("gecirgen-basla", false, "pencereyi tıklama geçirgen kur (saydamlık bu durumda ölçülür, sonra kapatılır)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	yontem, ok := masa.YontemAdi(*yontemAdi)
	if !ok {
		hataYaz("bilinmeyen yöntem %q", *yontemAdi)
		return cikisKullanim
	}
	var oz ozet
	gunluk := log.New(os.Stdout, "", log.Lmicroseconds)

	surum, err := masa.CalismaZamaniSurumu("")
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	fmt.Printf("WebView2 çalışma zamanı: %s\n", surum)
	if _, err := masa.CalismaZamaniSurumu(`C:\olmayan\webview2`); err != nil {
		fmt.Printf("Olmayan sabit sürüm klasörü denemesi: %v\n", err)
	}
	koken1, koken2, kapatSunucu, err := denemeSunuculari()
	if err != nil {
		hataYaz("sunucu açılamadı: %v", err)
		return cikisHata
	}
	defer kapatSunucu()
	veri, sil, err := geciciVeri(*veriVer)
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	adres := koken1 + "/?kip=pencere&port2=" + portu(koken2)
	fmt.Printf("Sayfa: %s, yabancı köken: %s, veri: %s, yöntem: %s\n", adres, koken2, veri, yontem)

	onceOn := onPlanPenceresi()
	fmt.Printf("Önplan penceresi (önce): %s\n", pencereAdi(onceOn))

	kutu := &iletiKutusu{}
	var izinMu sync.Mutex
	var izinler []masa.IzinIstegi
	baslangic := time.Now()
	p, err := masa.Yeni(masa.Ayar{
		Adres: adres, Konum: masa.AltOrta(900, 260, 24), VeriKlasoru: veri,
		MedyaKokenleri: []string{koken1}, IletiKokenleri: []string{koken1, koken2},
		Gizli: true, Yontem: yontem, Gunluk: gunluk, Dil: "tr-TR", GelistiriciAraclari: *gelistirici, TiklamaGecirgen: *gecirgenBasla,
	})
	if err != nil {
		hataYaz("pencere kurulamadı: %v", err)
		sil()
		return cikisHata
	}
	fmt.Printf("WebView2 hazır: %v\n", time.Since(baslangic).Round(time.Millisecond))
	p.IletiIsleyici(kutu.koy)
	p.IzinKaydi(func(i masa.IzinIstegi) {
		izinMu.Lock()
		izinler = append(izinler, i)
		izinMu.Unlock()
		yer := "üst belge"
		if i.Cerceve {
			yer = "iframe"
		}
		fmt.Printf("  izin isteği: %-17s köken %-24s %-9s → %s (Uri %s)\n", i.Tur, i.Koken, yer, map[bool]string{true: "VERİLDİ", false: "REDDEDİLDİ"}[i.Verildi], i.Adres)
	})
	tarayiciPID, _ := p.TarayiciPID()
	bitir := func() {
		_ = p.Kapat()
		if tarayiciPID != 0 && !surecBitmesiniBekle(tarayiciPID, 10*time.Second) {
			fmt.Println("uyarı: tarayıcı süreci 10 sn içinde çıkmadı")
		}
		sil()
	}
	defer bitir()

	// 11, 12: ortam bilgisi
	y, ok := kutu.bekle("yuklendi", 20*time.Second)
	if !ok {
		hataYaz("sayfa 20 sn içinde yüklenmedi")
		return cikisHata
	}
	jsonYaz("Sayfa ortamı", y.Veri)
	var ortam struct {
		Guvenli  bool    `json:"guvenli"`
		MedyaVar bool    `json:"medya_var"`
		DPR      float64 `json:"dpr"`
		GPU      struct {
			WebGL  bool   `json:"webgl"`
			Cizici string `json:"cizici"`
			WebGPU bool   `json:"webgpu"`
		} `json:"gpu"`
	}
	_ = json.Unmarshal(y.Veri, &ortam)
	fmt.Printf("Tarayıcı süreci PID %d (%s), DPI farkındalığı: %s; bu süreç: %s\n", tarayiciPID, surecAdi(tarayiciPID), surecDPI(tarayiciPID), surecDPI(uint32(os.Getpid())))

	// 10: otomatik oynatma
	if o, ok := kutu.bekle("otomatik_oynatma", 8*time.Second); ok {
		jsonYaz("Otomatik oynatma", o.Veri)
		var s struct {
			Ilk, Son string
			Saat     float64 `json:"saat_ilerledi_sn"`
			Oge      string  `json:"medya_ogesi"`
		}
		var ham map[string]any
		_ = json.Unmarshal(o.Veri, &ham)
		s.Ilk, _ = ham["ilk_durum"].(string)
		s.Son, _ = ham["son_durum"].(string)
		s.Saat, _ = ham["saat_ilerledi_sn"].(float64)
		s.Oge, _ = ham["medya_ogesi"].(string)
		if s.Ilk == "running" && s.Saat > 0.2 && s.Oge == "oynadi" {
			oz.ekle(10, "Hareketsiz otomatik oynatma", "çalışıyor", "AudioContext ilk durum %s, saat %.2f sn ilerledi, <audio>.play() %s (ses duyulması denetlenemedi)", s.Ilk, s.Saat, s.Oge)
		} else {
			oz.ekle(10, "Hareketsiz otomatik oynatma", "çalışmıyor", "AudioContext %s→%s, saat %.2f, öğe %s", s.Ilk, s.Son, s.Saat, s.Oge)
		}
	} else {
		oz.ekle(10, "Hareketsiz otomatik oynatma", "çalışmıyor", "sayfa sonuç yollamadı")
	}
	if b, ok := kutu.bekle("bildirim", 5*time.Second); ok {
		jsonYaz("Bildirim izni (medya dışı izin reddi)", b.Veri)
	}

	// 8: iki yonlu ileti
	nonce := fmt.Sprintf("n%d", time.Now().UnixNano())
	t0 := time.Now()
	if err := p.Gonder("yanki", map[string]string{"n": nonce}); err != nil {
		fmt.Printf("Gonder hatası: %v\n", err)
	}
	yk, ok := kutu.bekle("yanki", 3*time.Second)
	gidisDonus := time.Since(t0)
	betikSonuc, betikHata := p.Calistir("[document.title, location.origin, 6*7]")
	var yd map[string]string
	_ = json.Unmarshal(yk.Veri, &yd)
	if ok && yd["n"] == nonce && betikHata == nil {
		oz.ekle(8, "İki yönlü ileti", "çalışıyor", "Gonder→sayfa→postMessage gidiş-dönüş %v; Calistir sonucu %s", gidisDonus.Round(time.Microsecond), betikSonuc)
	} else {
		oz.ekle(8, "İki yönlü ileti", "çalışmıyor", "yankı %v (%v), betik %v %v", ok, yd, betikSonuc, betikHata)
	}

	// Gosterme ve pencere denetimleri
	d, err := p.Dikdortgen()
	if err != nil {
		hataYaz("dikdörtgen: %v", err)
		return cikisHata
	}
	taban, err := ekranYakala(d)
	if err != nil {
		hataYaz("ekran yakalanamadı: %v", err)
		return cikisHata
	}
	gizliBilgi := pencereSorgula(p.Tutamac())
	t0 = time.Now()
	if err := p.Goster(); err != nil {
		hataYaz("Goster: %v", err)
		return cikisHata
	}
	gor, ok := kutu.bekle("gorundu", 5*time.Second)
	gostermeGecikmesi := time.Since(t0)
	if !ok {
		hataYaz("sayfa görünür olduğunu bildirmedi")
	}
	time.Sleep(300 * time.Millisecond) // DWM birlestirmesi
	sonraOn := onPlanPenceresi()
	b := pencereSorgula(p.Tutamac())
	fmt.Printf("Gizliyken: görünür=%v; gösterildikten sonra: görünür=%v, ex stil 0x%08X, pencere %v, istemci %v, DWM çerçeve %v, cloaked %d, DPI %d (ölçek %%%d), monitör %v, çalışma alanı %v\n",
		gizliBilgi.Gorunur, b.Gorunur, b.ExStil, b.Dikdortgen, b.Istemci, b.DWMCerceve, b.Gizlenmis, b.DPI, b.DPI*100/96, b.Monitor, b.CalismaAlan)
	fmt.Printf("Gösterme: %v (Goster → sayfada görünür + 2 kare); önplan sonra: %s\n", gostermeGecikmesi.Round(time.Millisecond), pencereAdi(sonraOn))

	const (
		wsExTopmost, wsExTransparent, wsExToolwindow, wsExLayered, wsExNoActivate = 0x8, 0x20, 0x80, 0x80000, 0x08000000
	)
	cerceveYok := b.Dikdortgen == b.DWMCerceve && b.Istemci.Sag == b.Dikdortgen.Sag-b.Dikdortgen.Sol && b.Istemci.Alt == b.Dikdortgen.Alt-b.Dikdortgen.Ust
	if b.ExStil&wsExToolwindow != 0 && cerceveYok && b.Gorunur {
		oz.ekle(1, "Çerçevesiz, görev çubuğu/Alt-Tab yok", "çalışıyor", "WS_POPUP, ex 0x%X (TOOLWINDOW var, APPWINDOW yok); pencere=istemci=DWM çerçevesi %v. Görev çubuğunda görünmeme Windows kuralından (TOOLWINDOW), ekranda bakılmadı", b.ExStil, b.Dikdortgen)
	} else {
		oz.ekle(1, "Çerçevesiz, görev çubuğu/Alt-Tab yok", "çalışmıyor", "ex 0x%X, pencere %v istemci %v DWM %v", b.ExStil, b.Dikdortgen, b.Istemci, b.DWMCerceve)
	}
	var bolg sayfaBolgeleri
	var gv struct {
		Bolgeler sayfaBolgeleri `json:"bolgeler"`
	}
	_ = json.Unmarshal(gor.Veri, &gv)
	bolg = gv.Bolgeler
	olc, err := ekranYakala(d)
	if err != nil {
		hataYaz("ekran yakalanamadı: %v", err)
		return cikisHata
	}
	m, sb, ob, rb := saydamlikOlc(taban, olc, bolg)
	fmt.Printf("Saydamlık ölçümü (bölgeler: boş %v, opak %v, şerit %v; DPR %.2f): %v\n", sb, ob, rb, bolg.DPR, m)
	ustte := m.opakFark < 12 && m.tabanOpakFark > 40
	if b.ExStil&wsExTopmost != 0 && ustte {
		oz.ekle(2, "Her zaman üstte", "çalışıyor", "WS_EX_TOPMOST; ekran yakalamasında opak kare (%.0f,%.0f,%.0f) görünüyor (alttaki pencerelerin üstünde)", m.opakRenk[0], m.opakRenk[1], m.opakRenk[2])
	} else {
		oz.ekle(2, "Her zaman üstte", "çalışmıyor", "ex 0x%X, opak fark %.1f", b.ExStil, m.opakFark)
	}
	// Bilinen renkli zemin uzerinde ikinci olcum (masaustunun icerigine bagli
	// degil): zemin ustte acilir ve yakalanir, sonra masa penceresi yeniden
	// en uste alinir.
	var zm saydamlikOlcumu
	zeminOk := false
	zeminRenk := [3]float64{250, 200, 40}
	if zeminKapat, zerr := zeminAc(d, 250, 200, 40); zerr != nil {
		fmt.Printf("zemin açılamadı: %v\n", zerr)
	} else {
		time.Sleep(300 * time.Millisecond)
		zTaban, e1 := ekranYakala(d)
		_ = p.Goster()
		time.Sleep(300 * time.Millisecond)
		zOlc, e2 := ekranYakala(d)
		zeminKapat()
		if e1 == nil && e2 == nil {
			zt := bolgeOrtalama(zTaban, sb)
			zm, _, _, _ = saydamlikOlc(zTaban, zOlc, bolg)
			zeminOk = renkUzakligi(zt, zeminRenk) < 6
			fmt.Printf("Zemin (%.0f,%.0f,%.0f) üstünde saydamlık: %v\n", zt[0], zt[1], zt[2], zm)
		}
	}
	switch {
	case !ustte:
		oz.ekle(3, "Saydam arka plan", "çalışmıyor", "pozitif denetim (opak kare) görülmedi; %v", m)
	case zeminOk && zm.saydamFark < 3 && math.Abs(zm.alfa-0.5) < 0.08 && m.saydamFark < 3:
		oz.ekle(3, "Saydam arka plan", "çalışıyor", "masaüstü üstünde: boş bölge farkı %.2f; sarı zemin üstünde: boş bölge farkı %.2f, şerit alfa %.3f (sayfa 0.50), opak kare farkı %.1f",
			m.saydamFark, zm.saydamFark, zm.alfa, zm.opakFark)
	case m.saydamFark < 3:
		oz.ekle(3, "Saydam arka plan", "çekinceli", "tam saydam doğru, yarı saydamlık zemin ölçümünde sapık/ölçülemedi: masaüstü %v; zemin %v", m, zm)
	default:
		oz.ekle(3, "Saydam arka plan", "çalışmıyor", "masaüstü %v; zemin %v", m, zm)
	}

	if *gecirgenBasla {
		gb := pencereSorgula(p.Tutamac())
		fmt.Printf("Geçirgen kuruldu (ex 0x%X); ölçümler bu durumda alındı. Geçirgenlik kapatılıyor.\n", gb.ExStil)
		_ = p.TiklamaGecirgen(false)
		time.Sleep(200 * time.Millisecond)
	}
	// 6: DPI ve yerlesim
	beklenen := masaKonumu(b.CalismaAlan, 900, 260, 24)
	if b.Dikdortgen == beklenen && b.DPI > 0 {
		oz.ekle(6, "Yüksek DPI'da fiziksel piksel yerleşim", "çalışıyor", "DPI %d (%%%d); pencere %v = çalışma alanı %v alt-orta 900x260 (kenar 24); sayfa DPR %.2f, CSS iç boyut %.0fx%.0f",
			b.DPI, b.DPI*100/96, b.Dikdortgen, b.CalismaAlan, bolg.DPR, 900/bolg.DPR, 260/bolg.DPR)
	} else {
		oz.ekle(6, "Yüksek DPI'da fiziksel piksel yerleşim", "çalışmıyor", "pencere %v, beklenen %v, DPI %d", b.Dikdortgen, beklenen, b.DPI)
	}
	if ortam.DPR > 0 && math.Abs(ortam.DPR*96-float64(b.DPI)) > 1 {
		fmt.Printf("uyarı: sayfa DPR %.3f, pencere DPI %d ile uyuşmuyor\n", ortam.DPR, b.DPI)
	}
	// Tam calisma alani konumunu da dene, sonra geri al.
	if err := p.Konumla(masa.TamCalismaAlani()); err == nil {
		time.Sleep(150 * time.Millisecond)
		tb := pencereSorgula(p.Tutamac())
		fmt.Printf("Konumla(TamCalismaAlani): pencere %v, çalışma alanı %v, eşit=%v\n", tb.Dikdortgen, tb.CalismaAlan, tb.Dikdortgen == tb.CalismaAlan)
		_ = p.Konumla(masa.AltOrta(900, 260, 24))
		time.Sleep(150 * time.Millisecond)
	}

	// 5: tiklama gecirgenligi
	ox := int(d.Sol) + (ob.x0+ob.x1)/2
	oy := int(d.Ust) + (ob.y0+ob.y1)/2
	sx := int(d.Sol) + (sb.x0+sb.x1)/2
	sy := int(d.Ust) + (sb.y0+sb.y1)/2
	h := p.Tutamac()
	kapaliOpak, kapaliSaydam := noktadakiKok(ox, oy), noktadakiKok(sx, sy)
	_ = p.TiklamaGecirgen(true)
	time.Sleep(200 * time.Millisecond)
	acikOpak, acikSaydam := noktadakiKok(ox, oy), noktadakiKok(sx, sy)
	gb := pencereSorgula(h)
	olc2, _ := ekranYakala(d)
	var m2 saydamlikOlcumu
	if olc2 != nil {
		m2, _, _, _ = saydamlikOlc(taban, olc2, bolg)
	}
	_ = p.TiklamaGecirgen(false)
	time.Sleep(200 * time.Millisecond)
	geriOpak := noktadakiKok(ox, oy)
	olc3, _ := ekranYakala(d)
	var m3 saydamlikOlcumu
	if olc3 != nil {
		m3, _, _, _ = saydamlikOlc(taban, olc3, bolg)
	}
	fmt.Printf("Tıklama geçirgen KAPALI: opak noktada %s, saydam noktada %s\n", pencereAdi(kapaliOpak), pencereAdi(kapaliSaydam))
	fmt.Printf("Tıklama geçirgen AÇIK (ex 0x%X): opak noktada %s, saydam noktada %s; görüntü: %v\n", gb.ExStil, pencereAdi(acikOpak), pencereAdi(acikSaydam), m2)
	fmt.Printf("Tekrar KAPALI: opak noktada %s; görüntü: %v\n", pencereAdi(geriOpak), m3)
	if kapaliOpak == h && acikOpak != h && acikSaydam != h && geriOpak == h && m2.opakFark < 12 {
		not := ""
		if kapaliSaydam == h {
			not = "; geçirgen kapalıyken saydam yerler de tıklamayı alır (dikdörtgenin tamamı)"
		}
		oz.ekle(5, "Çalışırken açılıp kapanan tık geçirgenliği", "çalışıyor", "WindowFromPoint: kapalı → bizim pencere, açık → alttaki pencere (%s), görüntü bozulmadı%s", pencereAdi(acikOpak), not)
	} else {
		oz.ekle(5, "Çalışırken açılıp kapanan tık geçirgenliği", "çalışmıyor", "kapalı %X açık %X geri %X (bizim %X), görüntü %v", kapaliOpak, acikOpak, geriOpak, h, m2)
	}

	// 4: odak
	tikSonuc := "tık denenmedi (--tikla verilmedi)"
	tikOk := true
	if *tik {
		if noktadakiKok(ox, oy) != h {
			tikSonuc = "tık atlandı: noktada bizim pencere yok"
			tikOk = false
		} else if err := tikla(ox, oy); err != nil {
			tikSonuc = "tık gönderilemedi: " + err.Error()
			tikOk = false
		} else if tk, ok := kutu.bekle("tiklandi", 2*time.Second); ok {
			time.Sleep(200 * time.Millisecond)
			tikOn := onPlanPenceresi()
			tikSonuc = fmt.Sprintf("tık sayfaya ulaştı %s; tık sonrası önplan %s", string(tk.Veri), pencereAdi(tikOn))
			tikOk = tikOn == onceOn
		} else {
			tikSonuc = "tık gönderildi ama sayfa pointerdown bildirmedi"
			tikOk = false
		}
		fmt.Println("Tık denemesi:", tikSonuc)
	}
	switch {
	case sonraOn == onceOn && b.ExStil&wsExNoActivate != 0 && tikOk && *tik:
		oz.ekle(4, "Odak çalmadan gösterme, tıklanabilir", "çalışıyor", "önplan gösterme öncesi/sonrası aynı (%s); WS_EX_NOACTIVATE; %s", pencereAdi(onceOn), tikSonuc)
	case sonraOn == onceOn && b.ExStil&wsExNoActivate != 0:
		oz.ekle(4, "Odak çalmadan gösterme, tıklanabilir", "çekinceli", "önplan değişmedi (%s); %s; tıklanabilirlik WindowFromPoint ile", pencereAdi(onceOn), tikSonuc)
	default:
		oz.ekle(4, "Odak çalmadan gösterme, tıklanabilir", "çalışmıyor", "önplan önce %s sonra %s; %s", pencereAdi(onceOn), pencereAdi(sonraOn), tikSonuc)
	}

	// 9: izinler ve medya
	if *medya {
		var alkisDur func() string
		if *alkisla {
			alkisDur = birlikteAlkisBaslat()
		}
		_ = p.Gonder("cerceve", map[string]string{"adres": koken2 + "/cerceve"})
		cer, cerOk := kutu.bekle("cerceve", 8*time.Second)
		jsonYaz("Yabancı köken çerçevesi (iframe allow=microphone)", cer.Veri)
		_ = p.Gonder("medya", nil)
		mik, _ := kutu.bekle("mikrofon", 15*time.Second)
		jsonYaz("Mikrofon", mik.Veri)
		kam, _ := kutu.bekle("kamera", 15*time.Second)
		jsonYaz("Kamera", kam.Veri)
		kutu.bekle("medya_bitti", 3*time.Second)
		if alkisDur != nil {
			fmt.Println("Birlikte yakalama (WASAPI dinleyicisi, sayfa mikrofonu açıkken):", alkisDur())
		}
		medyaOn := onPlanPenceresi()
		fmt.Printf("Medya sonrası önplan: %s\n", pencereAdi(medyaOn))
		_ = p.Gizle()
		_, _ = kutu.bekle("gorunurluk", 2*time.Second)
		_ = p.Gonder("git", map[string]string{"adres": koken2 + "/yabanci"})
		yab, yabOk := kutu.bekle("yabanci_sonuc", 10*time.Second)
		jsonYaz("Yabancı köken üst belge", yab.Veri)

		var mk, km, cf, yb struct {
			Ok        bool    `json:"ok"`
			Hata      string  `json:"hata"`
			Sure      float64 `json:"sure_ms"`
			Rms       float64 `json:"rms_dbfs"`
			Etiket    string  `json:"etiket"`
			SiyahDegl bool    `json:"siyah_degil"`
			Boyut     []int   `json:"video_boyut"`
		}
		_ = json.Unmarshal(mik.Veri, &mk)
		_ = json.Unmarshal(kam.Veri, &km)
		_ = json.Unmarshal(cer.Veri, &cf)
		_ = json.Unmarshal(yab.Veri, &yb)
		izinMu.Lock()
		kayit := append([]masa.IzinIstegi(nil), izinler...)
		izinMu.Unlock()
		var verilen, reddedilen []string
		yabanciRet := false
		for _, i := range kayit {
			s := i.Tur.String() + "@" + i.Koken
			if i.Cerceve {
				s += "(iframe)"
			}
			if i.Verildi {
				verilen = append(verilen, s)
			} else {
				reddedilen = append(reddedilen, s)
				if i.Koken != "" && strings.HasSuffix(i.Koken, ":"+portu(koken2)) && i.Tur == masa.IzinMikrofon {
					yabanciRet = true
				}
			}
		}
		fmt.Printf("İzin kayıtları: verilen %v; reddedilen %v\n", verilen, reddedilen)
		switch {
		case mk.Ok && km.Ok && yabOk && !yb.Ok && yabanciRet && cerOk && !cf.Ok:
			cn := "çerçeve sonucu gelmedi"
			if cerOk {
				cn = fmt.Sprintf("iframe(yabancı) ok=%v %s", cf.Ok, cf.Hata)
			}
			oz.ekle(9, "Köken listesine göre sorusuz mikrofon/kamera", "çalışıyor", "izinli köken: mikrofon %.0f ms, kamera %.0f ms'de sorusuz açıldı; yabancı üst belge %s (%.0f ms, Go kaydında RET); %s",
				mk.Sure, km.Sure, yb.Hata, yb.Sure, cn)
		default:
			oz.ekle(9, "Köken listesine göre sorusuz mikrofon/kamera", "çalışmıyor", "mik %v %s, kam %v %s, yabancı %v/%v %s, ret kaydı %v", mk.Ok, mk.Hata, km.Ok, km.Hata, yabOk, yb.Ok, yb.Hata, yabanciRet)
		}
		if mk.Ok && km.Ok {
			oz.ekle(12, "Sayfa denetimleri (güvenli bağlam, seviye, kare)", "çalışıyor", "isSecureContext=%v; mikrofon %q 2 sn RMS %.1f dBFS; kamera %q %v siyah değil=%v",
				ortam.Guvenli, mk.Etiket, mk.Rms, km.Etiket, km.Boyut, km.SiyahDegl)
		} else {
			oz.ekle(12, "Sayfa denetimleri (güvenli bağlam, seviye, kare)", "çekinceli", "isSecureContext=%v, getUserMedia var=%v; medya denemesi başarısız", ortam.Guvenli, ortam.MedyaVar)
		}
	} else {
		oz.ekle(9, "Köken listesine göre sorusuz mikrofon/kamera", "denenmedi", "--medya verilmedi")
		oz.ekle(12, "Sayfa denetimleri (güvenli bağlam, seviye, kare)", "çekinceli", "isSecureContext=%v, getUserMedia var=%v (medya denemesi --medya ile)", ortam.Guvenli, ortam.MedyaVar)
	}
	gpuNot := fmt.Sprintf("WebGL=%v çizici %q, WebGPU=%v", ortam.GPU.WebGL, ortam.GPU.Cizici, ortam.GPU.WebGPU)
	if ortam.GPU.WebGL && ortam.GPU.Cizici != "" && !strings.Contains(strings.ToLower(ortam.GPU.Cizici), "swiftshader") && !strings.Contains(strings.ToLower(ortam.GPU.Cizici), "basic render") {
		oz.ekle(11, "Ayrı veri klasörü, GPU hızlandırma", "çalışıyor", "veri klasörü %s; %s", veri, gpuNot)
	} else {
		oz.ekle(11, "Ayrı veri klasörü, GPU hızlandırma", "çekinceli", "veri klasörü %s; %s", veri, gpuNot)
	}
	if *gosterSure > 0 && !*medya {
		time.Sleep(*gosterSure)
	}
	oz.ekle(7, "Hızlı göster/gizle", "çekinceli", "gizli→görünür %v (ayrıntı ve CPU/RAM: masa-dene olcum)", gostermeGecikmesi.Round(time.Millisecond))
	oz.yaz()
	return cikisTamam
}

// masaKonumu, AltOrta yerlesiminin beklenen dikdortgenidir (paketle ayni kural).
func masaKonumu(alan w32rect, g, y, kenar int32) w32rect {
	sol := alan.Sol + (alan.Sag-alan.Sol-g)/2
	ust := alan.Alt - kenar - y
	return w32rect{sol, ust, sol + g, ust + y}
}

func masaDeneOlcum(arg []string) int {
	fs := flag.NewFlagSet("masa-dene olcum", flag.ContinueOnError)
	yontemAdi := fs.String("yontem", "varsayilan", "saydamlık yöntemi")
	bostaSure := fs.Duration("bosta", 10*time.Second, "her boşta ölçümün süresi")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	yontem, ok := masa.YontemAdi(*yontemAdi)
	if !ok {
		hataYaz("bilinmeyen yöntem %q", *yontemAdi)
		return cikisKullanim
	}
	koken1, koken2, kapatSunucu, err := denemeSunuculari()
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	defer kapatSunucu()
	veri, sil, err := geciciVeri("")
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	defer sil()
	pid := uint32(os.Getpid())
	runtime.GC()
	olcYaz := func(ad string, a, b agacOlcumu) {
		var adlar []string
		for p, n := range b.adlar {
			if p != pid {
				adlar = append(adlar, n)
			}
		}
		sort.Strings(adlar)
		fmt.Printf("%-34s CPU %%%5.2f (TSC; saat kesmesiyle %%%5.2f), özel bellek %6.1f MiB, çalışma kümesi %6.1f MiB, %d süreç %v\n",
			ad, donguYuzdesi(a, b), cpuYuzdesi(a, b), mib(b.ozel), mib(b.calisma), len(b.adlar), adlar)
	}
	bostaOlc := func(ad string) {
		a := agacOlc(pid)
		time.Sleep(*bostaSure)
		olcYaz(ad, a, agacOlc(pid))
	}
	bostaOlc("Pencere yok (yalnız Go süreci)")

	kutu := &iletiKutusu{}
	t0 := time.Now()
	p, err := masa.Yeni(masa.Ayar{Adres: koken1 + "/?kip=olcum&port2=" + portu(koken2), Konum: masa.AltOrta(900, 260, 24),
		VeriKlasoru: veri, MedyaKokenleri: []string{koken1}, Yontem: yontem, TiklamaGecirgen: true})
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	p.IletiIsleyici(kutu.koy)
	tarayiciPID, _ := p.TarayiciPID()
	if _, ok := kutu.bekle("gorundu", 20*time.Second); !ok {
		hataYaz("soğuk açılışta sayfa görünür olmadı")
	}
	soguk := time.Since(t0)
	fmt.Printf("Soğuk açılış (Yeni → sayfa görünür + 2 kare): %v\n", soguk.Round(time.Millisecond))
	time.Sleep(3 * time.Second) // acilis isi (GPU sureci, ilk cizim) bitsin
	bostaOlc("Görünür, boşta")

	gosterOlc := func(ad string, n int) []time.Duration {
		var s []time.Duration
		for i := 0; i < n; i++ {
			_ = p.Gizle()
			kutu.bekle("gorunurluk", time.Second)
			time.Sleep(400 * time.Millisecond)
			t := time.Now()
			_ = p.Goster()
			if _, ok := kutu.bekle("gorundu", 5*time.Second); ok {
				s = append(s, time.Since(t))
			}
			time.Sleep(200 * time.Millisecond)
		}
		sort.Slice(s, func(i, j int) bool { return s[i] < s[j] })
		fmt.Printf("%s: %v\n", ad, s)
		return s
	}
	sicak := gosterOlc("Gizli → görünür (sayfa canlı), 5 deneme", 5)
	_ = p.Gizle()
	kutu.bekle("gorunurluk", time.Second)
	time.Sleep(time.Second)
	bostaOlc("Gizli, sayfa canlı, boşta")
	if err := p.AskiyaAl(); err != nil {
		fmt.Printf("AskiyaAl: %v\n", err)
	} else {
		as, _ := p.Askida()
		fmt.Printf("AskiyaAl tamam, askıda=%v\n", as)
		time.Sleep(time.Second)
		bostaOlc("Gizli + askıda, boşta")
		t := time.Now()
		_ = p.Goster()
		if _, ok := kutu.bekle("gorundu", 5*time.Second); ok {
			fmt.Printf("Askıdan → görünür: %v\n", time.Since(t).Round(time.Millisecond))
		}
	}
	_ = p.Kapat()
	if tarayiciPID != 0 && !surecBitmesiniBekle(tarayiciPID, 10*time.Second) {
		fmt.Println("uyarı: tarayıcı süreci çıkmadı")
	}
	runtime.GC()
	time.Sleep(time.Second)
	bostaOlc("Kapatıldıktan sonra (yalnız Go)")
	if len(sicak) > 0 {
		fmt.Printf("\nÖzet: soğuk açılış %v; gizliden gösterme en az %v, ortanca %v, en çok %v\n",
			soguk.Round(time.Millisecond), sicak[0].Round(time.Millisecond), sicak[len(sicak)/2].Round(time.Millisecond), sicak[len(sicak)-1].Round(time.Millisecond))
	}
	return cikisTamam
}
