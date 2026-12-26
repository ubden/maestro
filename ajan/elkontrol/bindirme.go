package elkontrol

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/masa"
)

// Bindirme: el kontrolu acilinca el penceresi
// imlecin (ya da birincil) monitorunu KAPLAYAN, tiklamayi alttaki pencerelere
// geciren (WS_EX_LAYERED | WS_EX_TRANSPARENT), odak calmayan, her zaman
// ustteki saydam bindirmedir; sayfa iki elin iskeletini hologram olarak
// cizer. Tiklanabilir yalniz rozet ve acik ayar paneli (sayfanin bildirdigi
// bolgeler; imlec bolgedeyken pencere tiklanabilir olur, masa.Pencere
// TiklanabilirBolgeler). Baska her yerde WindowFromPoint bindirmeyi DONMEZ:
// kumandanin "imlecin altindaki pencere" denetimi (korunan_pencere) ve masa
// kalkani alttaki gercek pencereye bakar. Eski kucuk pencere (pencere) kipi
// el_gorunum ayariyla secilir ve canli degistirilebilir.

// Gorunumler.
const (
	GorunumBindirme = "bindirme"
	GorunumPencere  = "pencere"
)

// Gorunum, el ayarindaki gorunumdur (bilinmeyen: pencere).
func Gorunum(a el.Ayar) string {
	if a.Metin("el_gorunum") == GorunumBindirme {
		return GorunumBindirme
	}
	return GorunumPencere
}

// MonitorBilgisi, bir monitorun dikdortgeni (fiziksel piksel, sanal ekran)
// ve birincil olup olmadigidir.
type MonitorBilgisi struct {
	Dikdortgen el.Dikdortgen
	Birincil   bool
}

// MonitorSec, bindirmenin kaplayacagi monitordur: secim "imlec" ise imlecin
// bulundugu monitor (imlec hicbirinde degilse en yakini), "birincil" (ya da
// imlec bilinmiyorsa) birincil monitor; liste bossa ok false.
func MonitorSec(l []MonitorBilgisi, imlec *el.Nokta, secim string) (el.Dikdortgen, bool) {
	if len(l) == 0 {
		return el.Dikdortgen{}, false
	}
	birincil := l[0].Dikdortgen
	for _, m := range l {
		if m.Birincil {
			birincil = m.Dikdortgen
			break
		}
	}
	if secim != "imlec" || imlec == nil {
		return birincil, true
	}
	en, enUz := l[0].Dikdortgen, math.Inf(1)
	for _, m := range l {
		d := m.Dikdortgen
		dx := math.Max(math.Max(float64(d.Sol)-imlec.X, 0), imlec.X-float64(d.Sol+d.Genislik-1))
		dy := math.Max(math.Max(float64(d.Ust)-imlec.Y, 0), imlec.Y-float64(d.Ust+d.Yukseklik-1))
		if u := math.Hypot(dx, dy); u < enUz {
			en, enUz = d, u
		}
	}
	return en, true
}

// BindirmeKonumu, monitoru kaplayan pencere konumudur (masa.KonumMonitor:
// ekran duzeni ya da DPI degisince ayni noktanin monitoru yeniden okunur).
func BindirmeKonumu(m el.Dikdortgen) masa.Konum {
	return masa.MonitorKonumu(m.Sol+m.Genislik/2, m.Ust+m.Yukseklik/2)
}

// Bindirme bolgelerinin sinirlari: rozet (~420x40) ve ayar paneli (420x600)
// sayfanin kendi olculeridir. Bozuk ya da kotu niyetli bir sayfa iletisi tam
// ekran pencerenin buyuk kismini tiklanabilir yapamasin (o zaman alttaki
// pencereler tiklanamaz ve WindowFromPoint bindirmeyi dondururdu).
const (
	EnCokBindirmeBolgesi = 4
	enCokBolgeGenislik   = 760
	enCokBolgeYukseklik  = 940
	enCokBolgeAlani      = 600000 // CSS px² (toplam)
)

// BindirmeBolgeleriCoz, sayfanin bindirme_bolgeleri iletisini cozer ve
// denetler: sonlu sayilar, DPR 0,25-8, en cok 4 bolge, her biri en cok
// 760x940 CSS pikseli, toplam alan en cok 600 000 CSS px². Kurala uymayan
// ileti butunuyle reddedilir (onceki bolgeler kalir).
func BindirmeBolgeleriCoz(ham json.RawMessage) (float64, []masa.Bolge, error) {
	var v el.BindirmeBolgeleri
	if err := json.Unmarshal(ham, &v); err != nil {
		return 0, nil, fmt.Errorf("bindirme bölgeleri çözülemedi: %w", err)
	}
	sonlu := func(l ...float64) bool {
		for _, x := range l {
			if math.IsNaN(x) || math.IsInf(x, 0) || math.Abs(x) > 1e5 {
				return false
			}
		}
		return true
	}
	if !sonlu(v.DPR) || v.DPR < 0.25 || v.DPR > 8 {
		return 0, nil, fmt.Errorf("geçersiz DPR %v", v.DPR)
	}
	if len(v.Bolgeler) > EnCokBindirmeBolgesi {
		return 0, nil, fmt.Errorf("en çok %d bölge (%d geldi)", EnCokBindirmeBolgesi, len(v.Bolgeler))
	}
	var l []masa.Bolge
	alan := 0.0
	for _, b := range v.Bolgeler {
		if !sonlu(b.X, b.Y, b.W, b.H) || b.W <= 0 || b.H <= 0 {
			return 0, nil, errors.New("bölge boyutu geçersiz")
		}
		if b.W > enCokBolgeGenislik || b.H > enCokBolgeYukseklik {
			return 0, nil, fmt.Errorf("bölge çok büyük (%.0fx%.0f)", b.W, b.H)
		}
		alan += b.W * b.H
		l = append(l, masa.Bolge{X: b.X, Y: b.Y, Genislik: b.W, Yukseklik: b.H})
	}
	if alan > enCokBolgeAlani {
		return 0, nil, fmt.Errorf("bölgelerin toplam alanı çok büyük (%.0f px²)", alan)
	}
	return v.DPR, l, nil
}

// OyunOnde, SHQueryUserNotificationState sonucunun tam ekran (ozel kipte)
// Direct3D uygulamasi oldugunu soyler (QUNS_RUNNING_D3D_FULL_SCREEN = 3).
// Bindirme o surece cizmeyi birakir ve 1x1'e kuculur: ustte duran saydam
// tam ekran pencere oyunun bagimsiz cevirmesini (independent flip) bozup
// gecikme ve kare kaybi yaratabilir. Tam ekran tarayici videosu (QUNS_BUSY,
// 2) BILEREK gizlenmez: halka menuyle oynat/duraklat ve ses orada kullanilir.
func OyunOnde(durum int) bool { return durum == 3 }

// MikrofonYurutucu (bindirme), el isaretinin masa penceresinin mikrofonunu
// birakmasi (acik false) ya da geri acmasidir (kurulu urunde masa
// denetleyicisi; masa penceresine "masa_mik" yollar). Hata kisa nedendir.
type MikrofonYurutucu func(acik bool, neden string) error

// kisaltMetin, gunluge yazilacak sayfa metnini rune sinirinda kisaltir.
func kisaltMetin(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n]) + "…"
}
