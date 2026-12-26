// Paket ekran, Asama 9'un ekran ve pencere tarafidir: monitorler (monitor
// basina DPI farkinda v2: koordinatlar fiziksel piksel), ekran yakalama,
// imlec, ust duzey pencere listesi ve pencere islemleri (SetWindowPos,
// ShowWindow, SetForegroundWindow ve on plan kilidinin mesru yollari),
// pencerenin butunluk duzeyi (yukseltilmis pencere tespiti).
//
// Bu dosya ve goruntu.go isletim sisteminden bagimsizdir (geometri, secim,
// olcekleme, kodlama) ve her sistemde sinanir; Win32 cagrilari
// windows.go'dadir.
package ekran

import (
	"errors"
	"fmt"
	"math"
	"path"
	"sort"
	"strconv"
	"strings"
	"unicode"

	"github.com/ubden/maestro/protokol"
)

// Hata, kumanda katmaninin protokol hata koduna cevirdigi hatadir.
type Hata struct {
	Kod   string // protokol.Hata*
	Ileti string
}

func (h *Hata) Error() string { return h.Ileti }

func hataYap(kod, bicim string, arg ...any) *Hata {
	return &Hata{Kod: kod, Ileti: fmt.Sprintf(bicim, arg...)}
}

// HataKodu, hatanin protokol kodudur (Hata degilse bos).
func HataKodu(err error) string {
	var h *Hata
	if errors.As(err, &h) {
		return h.Kod
	}
	return ""
}

// MonitorleriNumarala, monitorleri soldan saga (esitse yukaridan asagi)
// siralar ve 1'den numaralar. Girdi degistirilmez.
func MonitorleriNumarala(l []protokol.Monitor) []protokol.Monitor {
	out := append([]protokol.Monitor(nil), l...)
	sort.SliceStable(out, func(i, j int) bool {
		if out[i].Bolge.Sol != out[j].Bolge.Sol {
			return out[i].Bolge.Sol < out[j].Bolge.Sol
		}
		return out[i].Bolge.Ust < out[j].Bolge.Ust
	})
	for i := range out {
		out[i].No = i + 1
	}
	return out
}

// SanalEkran, monitorleri kapsayan en kucuk dikdortgendir.
func SanalEkran(l []protokol.Monitor) protokol.Dikdortgen {
	if len(l) == 0 {
		return protokol.Dikdortgen{}
	}
	sol, ust, sag, alt := math.MaxInt, math.MaxInt, math.MinInt, math.MinInt
	for _, m := range l {
		sol, ust = min(sol, m.Bolge.Sol), min(ust, m.Bolge.Ust)
		sag, alt = max(sag, m.Bolge.Sag()), max(alt, m.Bolge.Alt())
	}
	return protokol.Dikdortgen{Sol: sol, Ust: ust, Genislik: sag - sol, Yukseklik: alt - ust}
}

// MonitorBul, dikdortgenle en cok kesisen monitorun numarasidir (hic
// kesismiyorsa merkezine en yakin monitor; liste bossa 0).
func MonitorBul(l []protokol.Monitor, d protokol.Dikdortgen) int {
	en, enAlan := 0, -1
	for _, m := range l {
		k := m.Bolge.Kesisim(d)
		if a := k.Genislik * k.Yukseklik; a > enAlan && !k.Bos() {
			en, enAlan = m.No, a
		}
	}
	if en != 0 {
		return en
	}
	cx, cy := d.Sol+d.Genislik/2, d.Ust+d.Yukseklik/2
	enUzak := math.MaxFloat64
	for _, m := range l {
		mx, my := m.Bolge.Sol+m.Bolge.Genislik/2, m.Bolge.Ust+m.Bolge.Yukseklik/2
		if u := math.Hypot(float64(cx-mx), float64(cy-my)); u < enUzak {
			en, enUzak = m.No, u
		}
	}
	return en
}

// MonitorAl, numarali monitoru dondurur.
func MonitorAl(l []protokol.Monitor, no int) (protokol.Monitor, bool) {
	for _, m := range l {
		if m.No == no {
			return m, true
		}
	}
	return protokol.Monitor{}, false
}

// KomsuMonitor, no'dan sonraki (yon > 0) ya da onceki monitorun numarasidir
// (soldan saga siralamada, basa sarar). Tek monitorde kendisidir.
func KomsuMonitor(l []protokol.Monitor, no, yon int) int {
	n := len(l)
	if n == 0 {
		return 0
	}
	i := 0
	for j, m := range l {
		if m.No == no {
			i = j
		}
	}
	if yon > 0 {
		i = (i + 1) % n
	} else {
		i = (i - 1 + n) % n
	}
	return l[i].No
}

// AlanCoz, ekran_goruntusu argumanindan yakalanacak alani bulur.
func AlanCoz(a protokol.EkranArg, l []protokol.Monitor, sanal protokol.Dikdortgen, onPlan *protokol.PencereBilgisi) (alan string, monitor int, b protokol.Dikdortgen, err error) {
	alan = a.Alan
	if alan == "" {
		alan = protokol.AlanHepsi
		if a.Monitor > 0 {
			alan = protokol.AlanMonitor
		} else if a.Bolge != nil {
			alan = protokol.AlanBolge
		}
	}
	switch alan {
	case protokol.AlanHepsi:
		b = sanal
	case protokol.AlanMonitor:
		m, var_ := MonitorAl(l, a.Monitor)
		if !var_ {
			return alan, 0, b, hataYap(protokol.HataMonitorYok, "monitör %d yok (bu cihazda %d monitör var)", a.Monitor, len(l))
		}
		monitor, b = m.No, m.Bolge
	case protokol.AlanBolge:
		if a.Bolge == nil || a.Bolge.Bos() {
			return alan, 0, b, hataYap(protokol.HataGecersizArg, "bölge verilmedi ya da boş")
		}
		b = a.Bolge.Kesisim(sanal)
		if b.Bos() {
			return alan, 0, b, hataYap(protokol.HataGecersizArg, "bölge (%v) sanal ekranın (%v) dışında", *a.Bolge, sanal)
		}
	case protokol.AlanPencere:
		if onPlan == nil {
			return alan, 0, b, hataYap(protokol.HataPencereYok, "ön planda pencere yok")
		}
		b = onPlan.Bolge.Kesisim(sanal)
		if b.Bos() {
			return alan, 0, b, hataYap(protokol.HataPencereYok, "ön plan penceresi ekranda görünmüyor (küçültülmüş olabilir)")
		}
	default:
		return alan, 0, b, hataYap(protokol.HataGecersizArg, "bilinmeyen alan: %q (hepsi, monitor, pencere, bolge)", a.Alan)
	}
	if monitor == 0 {
		monitor = MonitorBul(l, b)
		if alan == protokol.AlanHepsi && len(l) > 1 {
			monitor = 0
		}
	}
	return alan, monitor, b, nil
}

// EnBuyukKenar, yakalanabilecek en buyuk kenardir (piksel).
const EnBuyukKenar = 16384

// CiktiBoyutu, bolgenin olcek ve en_buyuk sinirina gore goruntu boyutudur;
// donen olcek genislik/bolge.genislik'tir.
func CiktiBoyutu(b protokol.Dikdortgen, olcek float64, enBuyuk int) (g, y int, s float64, err error) {
	if b.Bos() || b.Genislik > EnBuyukKenar || b.Yukseklik > EnBuyukKenar {
		return 0, 0, 0, hataYap(protokol.HataSinirAsildi, "yakalama bölgesi geçersiz ya da çok büyük: %v", b)
	}
	if olcek < 0 || olcek > 1 || math.IsNaN(olcek) {
		return 0, 0, 0, hataYap(protokol.HataGecersizArg, "ölçek 0 ile 1 arasında olmalı (%.3f)", olcek)
	}
	if enBuyuk < 0 || (enBuyuk > 0 && enBuyuk < 16) {
		return 0, 0, 0, hataYap(protokol.HataGecersizArg, "en_buyuk en az 16 piksel olmalı (%d)", enBuyuk)
	}
	s = 1
	if olcek > 0 {
		s = olcek
	}
	if m := max(b.Genislik, b.Yukseklik); enBuyuk > 0 && float64(m)*s > float64(enBuyuk) {
		s = float64(enBuyuk) / float64(m)
	}
	g = max(1, int(math.Round(float64(b.Genislik)*s)))
	y = max(1, int(math.Round(float64(b.Yukseklik)*s)))
	if enBuyuk > 0 {
		g, y = min(g, enBuyuk), min(y, enBuyuk)
	}
	return g, y, float64(g) / float64(b.Genislik), nil
}

// Yasla, calisma alaninin yarisidir (sol, sag, ust, alt).
func Yasla(c protokol.Dikdortgen, yon string) (protokol.Dikdortgen, bool) {
	switch yon {
	case protokol.PencereYaslaSol:
		return protokol.Dikdortgen{Sol: c.Sol, Ust: c.Ust, Genislik: c.Genislik / 2, Yukseklik: c.Yukseklik}, true
	case protokol.PencereYaslaSag:
		return protokol.Dikdortgen{Sol: c.Sol + c.Genislik/2, Ust: c.Ust, Genislik: c.Genislik - c.Genislik/2, Yukseklik: c.Yukseklik}, true
	case protokol.PencereYaslaUst:
		return protokol.Dikdortgen{Sol: c.Sol, Ust: c.Ust, Genislik: c.Genislik, Yukseklik: c.Yukseklik / 2}, true
	case protokol.PencereYaslaAlt:
		return protokol.Dikdortgen{Sol: c.Sol, Ust: c.Ust + c.Yukseklik/2, Genislik: c.Genislik, Yukseklik: c.Yukseklik - c.Yukseklik/2}, true
	}
	return protokol.Dikdortgen{}, false
}

// MonitoreTasi, kaynak calisma alanindaki pencereyi hedef calisma alaninda
// ayni goreli yere ve ayni goreli boyuta tasir (fiziksel piksel orani: farkli
// DPI'li monitorde de pencere ayni mantiksal boyutta kalir); pencere hedefe
// sigar ve icinde kalir.
func MonitoreTasi(p, k, h protokol.Dikdortgen) protokol.Dikdortgen {
	if k.Bos() || h.Bos() {
		return p
	}
	oran := func(deger, kaynak, hedef int) int {
		return int(math.Round(float64(deger) * float64(hedef) / float64(kaynak)))
	}
	g := min(max(1, oran(p.Genislik, k.Genislik, h.Genislik)), h.Genislik)
	y := min(max(1, oran(p.Yukseklik, k.Yukseklik, h.Yukseklik)), h.Yukseklik)
	sol := h.Sol + oran(p.Sol-k.Sol, k.Genislik, h.Genislik)
	ust := h.Ust + oran(p.Ust-k.Ust, k.Yukseklik, h.Yukseklik)
	sol = min(max(sol, h.Sol), h.Sag()-g)
	ust = min(max(ust, h.Ust), h.Alt()-y)
	return protokol.Dikdortgen{Sol: sol, Ust: ust, Genislik: g, Yukseklik: y}
}

// CerceveDuzelt, gorunen cercevesi (DWM) istenen dikdortgen olsun diye
// SetWindowPos'a verilecek pencere dikdortgenidir: Windows 10/11'de
// pencerelerin gorunmez yeniden boyutlama kenarlari vardir (GetWindowRect
// gorunen cerceveden genistir).
func CerceveDuzelt(istenen, pencere, gorunen protokol.Dikdortgen) protokol.Dikdortgen {
	kenar := func(v int) int { return min(max(v, 0), 64) }
	sol := kenar(gorunen.Sol - pencere.Sol)
	ust := kenar(gorunen.Ust - pencere.Ust)
	sag := kenar(pencere.Sag() - gorunen.Sag())
	alt := kenar(pencere.Alt() - gorunen.Alt())
	if gorunen.Bos() || pencere.Bos() {
		sol, ust, sag, alt = 0, 0, 0, 0
	}
	return protokol.Dikdortgen{Sol: istenen.Sol - sol, Ust: istenen.Ust - ust, Genislik: istenen.Genislik + sol + sag, Yukseklik: istenen.Yukseklik + ust + alt}
}

// Katla, basligi ve deseni karsilastirmaya hazirlar: kucuk harf, Turkce harf
// duyarsiz (İ/I/ı -> i, ş -> s ...), bosluklar teke iner.
func Katla(s string) string {
	var b strings.Builder
	for _, r := range s {
		switch r {
		case 'İ', 'I', 'ı':
			r = 'i'
		case 'Ş', 'ş':
			r = 's'
		case 'Ğ', 'ğ':
			r = 'g'
		case 'Ü', 'ü':
			r = 'u'
		case 'Ö', 'ö':
			r = 'o'
		case 'Ç', 'ç':
			r = 'c'
		}
		b.WriteRune(unicode.ToLower(r))
	}
	return strings.Join(strings.Fields(b.String()), " ")
}

// BaslikUyar, deseni basliga uygular: * ya da ? varsa butun baslik joker
// eslesmesi, yoksa icinde gecmesi (ikisi de Katla'dan sonra).
func BaslikUyar(desen, baslik string) bool {
	d, b := Katla(desen), Katla(baslik)
	if d == "" {
		return true
	}
	if strings.ContainsAny(d, "*?") {
		// path.Match '/' ozel sayar; baslikta gecebilir.
		d2, b2 := strings.ReplaceAll(d, "/", "\x00"), strings.ReplaceAll(b, "/", "\x00")
		if ok, err := path.Match(d2, b2); err == nil {
			return ok
		}
		return false
	}
	return strings.Contains(b, d)
}

// SurecUyar, surec adini (".exe" olmadan da, buyuk/kucuk harf duyarsiz)
// karsilastirir.
func SurecUyar(istenen, surec string) bool {
	i := strings.TrimSuffix(Katla(istenen), ".exe")
	s := strings.TrimSuffix(Katla(surec), ".exe")
	return i != "" && i == s
}

// TutamacCoz, "0x1a2b" ya da ondalik tutamaci sayiya cevirir.
func TutamacCoz(s string) (uintptr, error) {
	v, err := strconv.ParseUint(strings.TrimSpace(s), 0, 64)
	if err != nil || v == 0 {
		return 0, hataYap(protokol.HataGecersizArg, "pencere tutamacı geçersiz: %q", s)
	}
	return uintptr(v), nil
}

// TutamacYaz, tutamacin dizgesidir ("0x1a2b").
func TutamacYaz(h uintptr) string { return "0x" + strconv.FormatUint(uint64(h), 16) }

// enCokAday, cok_pencere sonucundaki en cok aday.
const enCokAday = 10

// PencereSec, secimi pencere listesine uygular (liste Z sirasiyla). Secici
// bossa on plan penceresi; tutamac verilirse yalniz o; degilse surec ve
// baslik birlikte uyanlar (uygulama pencereleri once). Birden cok uyarsa ve
// biri on plandaysa o secilir; degilse cok_pencere (adaylar ile).
func PencereSec(l []protokol.PencereBilgisi, s protokol.PencereSecici) (protokol.PencereBilgisi, []protokol.PencereBilgisi, error) {
	if s.Bos() {
		for _, p := range l {
			if p.OnPlan {
				return p, nil, nil
			}
		}
		return protokol.PencereBilgisi{}, nil, hataYap(protokol.HataPencereYok, "ön planda pencere yok")
	}
	if strings.TrimSpace(s.Tutamac) != "" {
		h, err := TutamacCoz(s.Tutamac)
		if err != nil {
			return protokol.PencereBilgisi{}, nil, err
		}
		for _, p := range l {
			if t, err := TutamacCoz(p.Tutamac); err == nil && t == h {
				return p, nil, nil
			}
		}
		return protokol.PencereBilgisi{}, nil, hataYap(protokol.HataPencereYok, "pencere yok (tutamaç %s; kapanmış olabilir)", s.Tutamac)
	}
	var uyan, uygulama []protokol.PencereBilgisi
	for _, p := range l {
		if s.Surec != "" && !SurecUyar(s.Surec, p.Surec) {
			continue
		}
		if s.Baslik != "" && !BaslikUyar(s.Baslik, p.Baslik) {
			continue
		}
		uyan = append(uyan, p)
		if p.Uygulama {
			uygulama = append(uygulama, p)
		}
	}
	if len(uygulama) > 0 {
		uyan = uygulama
	}
	switch len(uyan) {
	case 0:
		return protokol.PencereBilgisi{}, nil, hataYap(protokol.HataPencereYok, "seçime uyan pencere yok (%s)", seciciMetni(s))
	case 1:
		return uyan[0], nil, nil
	}
	for _, p := range uyan {
		if p.OnPlan {
			return p, nil, nil
		}
	}
	adaylar := uyan[:min(len(uyan), enCokAday)]
	return protokol.PencereBilgisi{}, adaylar, hataYap(protokol.HataCokPencere, "seçime %d pencere uydu (%s); tutamaçla seçin", len(uyan), seciciMetni(s))
}

func seciciMetni(s protokol.PencereSecici) string {
	var p []string
	if s.Surec != "" {
		p = append(p, "süreç "+s.Surec)
	}
	if s.Baslik != "" {
		p = append(p, "başlık "+strconv.Quote(s.Baslik))
	}
	return strings.Join(p, ", ")
}

// UygulamaDegistirHedef, Alt+Tab'in sececegi penceredir: liste Z sirasiyla
// uygulama pencereleridir. sonraki: on plandan sonraki ilk pencere (en son
// kullanilan oteki); onceki: listenin en altindaki pencere (Alt+Shift+Tab).
func UygulamaDegistirHedef(l []protokol.PencereBilgisi, yon string) (protokol.PencereBilgisi, bool) {
	var aday []protokol.PencereBilgisi
	on := -1
	for _, p := range l {
		if !p.Uygulama {
			continue
		}
		if p.OnPlan {
			on = len(aday)
		}
		aday = append(aday, p)
	}
	if len(aday) == 0 || (len(aday) == 1 && on == 0) {
		return protokol.PencereBilgisi{}, false
	}
	if yon == "onceki" {
		for i := len(aday) - 1; i >= 0; i-- {
			if i != on {
				return aday[i], true
			}
		}
		return protokol.PencereBilgisi{}, false
	}
	i := on + 1
	if i >= len(aday) {
		i = 0
	}
	if i == on {
		return protokol.PencereBilgisi{}, false
	}
	return aday[i], true
}

// KabukPenceresi, masaustunun ya da gorev cubugunun penceresidir (kapatilmaz,
// tasinmaz: Progman'a WM_CLOSE kapatma iletisi kutusunu acar).
func KabukPenceresi(sinif string) bool {
	switch sinif {
	case "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd":
		return true
	}
	return false
}

// OdakYontemi, Odakla'nin on plani hangi yolla aldigidir.
type OdakYontemi string

// Odaklama yollari.
const (
	OdakDogrudan OdakYontemi = "SetForegroundWindow"
	OdakBagli    OdakYontemi = "AttachThreadInput"
	OdakAlt      OdakYontemi = "Alt tuşu"
)
