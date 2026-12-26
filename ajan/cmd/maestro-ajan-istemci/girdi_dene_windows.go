//go:build windows

package main

// girdi-dene: Asama 9 gelistirme komutu; ekran ve girdi isinin gercek
// makinede asgari denetimi. Kurulu servise, borularina ve veri klasorlerine
// dokunmaz; ajan/kumanda'yi dogrudan, bu surecte calistirir.
//
// Guvenlik: girdi YALNIZ bu komutun actigi gecici pencereye verilir (on
// plandaki pencere ve klavye odagi her adimdan once denetlenir; tutmazsa
// adim atlanir). Alt tusu hilesi kapali (sahibin penceresine tus gitmez).
// Imlec eski yerine konur, Ctrl/Alt/Shift/Win'in birakildigi denetlenir,
// pencere kaydedilmeden kapatilir. Ses yalniz su anki seviyesine yeniden
// ayarlanir (sessiz durumu degismez). Ekran goruntusu diske yazilmaz:
// yalniz bellekte boyut, monitor ust verisi ve bos olmadigi (varyans)
// yazdirilir; pencereler icin yalniz sayi.

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"flag"
	"fmt"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"runtime"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unicode/utf16"
	"unicode/utf8"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/kumanda"
	"github.com/ubden/maestro/protokol"
)

const girdiDeneKullanim = `Kullanım: maestro-ajan-istemci girdi-dene [--ekran] [--girdi] [--oge] [--ses] [--json]   (geliştirme)

  Aşama 9 gerçek makine denetimleri (seçenek verilmezse hepsi):
  --ekran  bütün masaüstünün ekran görüntüsü (ölçek 1 PNG, 0.5 PNG, 0.5 JPEG): süre, boyut,
           monitör üst verisi, boş olmadığı; görüntü diske yazılmaz. Pencere sayısı.
  --girdi  kendi geçici penceresinde: odak, Türkçe/emoji metin yazıp geri okuma (bayt bayt),
           Ctrl+A ile değiştirme, düğmeye tık, taşı/boyut/küçült/geri, yazma hızı; imleç geri
           konur, değiştirici tuşların bırakıldığı denetlenir. Odak alınamazsa girdi verilmez.
  --oge    kendi geçici penceresinde: ögeleri oku, alana yazıp doğrula, düğmeye bas; imleç oynamaz.
  --ses    ses düzeyini okuyup aynı düzeye yeniden ayarlar ve geri okur (sessiz durumu değişmez).
`

var (
	gdUser32 = windows.NewLazySystemDLL("user32.dll")

	gdRegisterClassExW     = gdUser32.NewProc("RegisterClassExW")
	gdCreateWindowExW      = gdUser32.NewProc("CreateWindowExW")
	gdDefWindowProcW       = gdUser32.NewProc("DefWindowProcW")
	gdDestroyWindow        = gdUser32.NewProc("DestroyWindow")
	gdGetMessageW          = gdUser32.NewProc("GetMessageW")
	gdTranslateMessage     = gdUser32.NewProc("TranslateMessage")
	gdDispatchMessageW     = gdUser32.NewProc("DispatchMessageW")
	gdPostMessageW         = gdUser32.NewProc("PostMessageW")
	gdSendMessageW         = gdUser32.NewProc("SendMessageW")
	gdPostQuitMessage      = gdUser32.NewProc("PostQuitMessage")
	gdShowWindow           = gdUser32.NewProc("ShowWindow")
	gdSetFocus             = gdUser32.NewProc("SetFocus")
	gdGetKeyState          = gdUser32.NewProc("GetKeyState")
	gdGetAsyncKeyState     = gdUser32.NewProc("GetAsyncKeyState")
	gdGetWindowRect        = gdUser32.NewProc("GetWindowRect")
	gdGetCursorPos         = gdUser32.NewProc("GetCursorPos")
	gdSetCursorPos         = gdUser32.NewProc("SetCursorPos")
	gdIsIconic             = gdUser32.NewProc("IsIconic")
	gdGetGUIThreadInfo     = gdUser32.NewProc("GetGUIThreadInfo")
	gdGetWindowTextLengthW = gdUser32.NewProc("GetWindowTextLengthW")
	gdGetWindowTextW       = gdUser32.NewProc("GetWindowTextW")
	gdSetProcessDpiCtx     = gdUser32.NewProc("SetProcessDpiAwarenessContext")
	gdGetModuleHandleW     = windows.NewLazySystemDLL("kernel32.dll").NewProc("GetModuleHandleW")
)

const (
	gdWMDestroy  = 0x0002
	gdWMSetFocus = 0x0007
	gdWMClose    = 0x0010
	gdWMCommand  = 0x0111
	gdWMKeyDown  = 0x0100
	gdWMApp      = 0x8000
	gdEMSetSel   = 0x00B1
	gdBNClicked  = 0
)

type gdMsg struct {
	Hwnd    uintptr
	Message uint32
	WParam  uintptr
	LParam  uintptr
	Time    uint32
	Pt      struct{ X, Y int32 }
	_       uint32
}

type gdWndClass struct { // WNDCLASSEXW
	Boyut, Stil                uint32
	WndProc                    uintptr
	SinifEk, PencereEk         int32
	Ornek, Simge, Imlec, Arka  uintptr
	Menu, SinifAdi, KucukSimge uintptr
}

type gdRect struct{ Sol, Ust, Sag, Alt int32 }

type gdGUIThreadInfo struct {
	Boyut, Bayrak                              uint32
	Etkin, Odak, Yakalama, Menu, Tasima, Imlec uintptr
	ImlecDikdortgen                            gdRect
}

// denemePenceresi, girdi-dene'nin gecici penceresidir (kendi is parcaciginda).
type denemePenceresi struct {
	kok, metin, dugme uintptr
	tid               uint32
	tik               atomic.Int32
	hazir             chan error
	bitti             chan struct{}
}

var gdEtkin atomic.Pointer[denemePenceresi]

var gdWndProc = syscall.NewCallback(func(h, m, w, l uintptr) uintptr {
	p := gdEtkin.Load()
	switch m {
	case gdWMSetFocus:
		if p != nil && h == p.kok && p.metin != 0 {
			gdSetFocus.Call(p.metin)
			return 0
		}
	case gdWMCommand:
		if p != nil && l == p.dugme && w>>16 == gdBNClicked {
			p.tik.Add(1)
			return 0
		}
	case gdWMClose:
		gdDestroyWindow.Call(h)
		return 0
	case gdWMDestroy:
		if p != nil && h == p.kok {
			gdPostQuitMessage.Call(0)
		}
		return 0
	}
	r, _, _ := gdDefWindowProcW.Call(h, m, w, l)
	return r
})

func gdU16(s string) *uint16 { p, _ := windows.UTF16PtrFromString(s); return p }

// pencereAc, calisma alaninin sol ustune kucuk, en ustte bir pencere acar.
func pencereAc(x, y, g, yk int) (*denemePenceresi, error) {
	p := &denemePenceresi{hazir: make(chan error, 1), bitti: make(chan struct{})}
	gdEtkin.Store(p)
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		defer close(p.bitti)
		p.tid = windows.GetCurrentThreadId()
		ornek, _, _ := gdGetModuleHandleW.Call(0)
		sinif := gdU16("MaestroGirdiDene")
		wc := gdWndClass{WndProc: gdWndProc, Ornek: ornek, Arka: 6, SinifAdi: uintptr(unsafe.Pointer(sinif))}
		wc.Boyut = uint32(unsafe.Sizeof(wc))
		gdRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc)))
		const wsOverlapped, wsVisible, wsChild, wsBorder, wsVScroll = 0x00CF0000, 0x10000000, 0x40000000, 0x00800000, 0x00200000
		const esMultiline, esAutoVScroll, esWantReturn = 0x0004, 0x0040, 0x1000
		const wsExTopmost, wsExToolWindow = 0x00000008, 0x00000080
		kok, _, err := gdCreateWindowExW.Call(wsExTopmost, uintptr(unsafe.Pointer(sinif)), uintptr(unsafe.Pointer(gdU16("Maestro girdi-dene (geçici; kendiliğinden kapanır)"))),
			wsOverlapped, uintptr(x), uintptr(y), uintptr(g), uintptr(yk), 0, 0, ornek, 0)
		if kok == 0 {
			p.hazir <- fmt.Errorf("pencere açılamadı: %v", err)
			return
		}
		p.kok = kok
		p.metin, _, _ = gdCreateWindowExW.Call(0, uintptr(unsafe.Pointer(gdU16("EDIT"))), 0, wsChild|wsVisible|wsBorder|wsVScroll|esMultiline|esAutoVScroll|esWantReturn,
			10, 10, uintptr(g-140), uintptr(yk-70), kok, 1, ornek, 0)
		p.dugme, _, _ = gdCreateWindowExW.Call(0, uintptr(unsafe.Pointer(gdU16("BUTTON"))), uintptr(unsafe.Pointer(gdU16("Tıkla"))), wsChild|wsVisible,
			uintptr(g-120), 10, 90, 40, kok, 2, ornek, 0)
		_ = wsExToolWindow
		gdShowWindow.Call(kok, 5) // SW_SHOW
		p.hazir <- nil
		var m gdMsg
		for {
			r, _, _ := gdGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
			if int32(r) <= 0 {
				return
			}
			// Duz EDIT denetimi Ctrl+A'yi bilmez: burada tumunu sec.
			if m.Message == gdWMKeyDown && m.Hwnd == p.metin && m.WParam == 'A' {
				if s, _, _ := gdGetKeyState.Call(0x11); int16(s) < 0 {
					gdSendMessageW.Call(p.metin, gdEMSetSel, 0, ^uintptr(0))
					continue
				}
			}
			gdTranslateMessage.Call(uintptr(unsafe.Pointer(&m)))
			gdDispatchMessageW.Call(uintptr(unsafe.Pointer(&m)))
		}
	}()
	select {
	case err := <-p.hazir:
		if err != nil {
			return nil, err
		}
	case <-time.After(5 * time.Second):
		return nil, fmt.Errorf("pencere 5 sn'de açılmadı")
	}
	return p, nil
}

func (p *denemePenceresi) kapat() {
	gdPostMessageW.Call(p.kok, gdWMClose, 0, 0)
	select {
	case <-p.bitti:
	case <-time.After(3 * time.Second):
	}
	gdEtkin.Store(nil)
}

func (p *denemePenceresi) metniOku() string {
	n, _, _ := gdGetWindowTextLengthW.Call(p.metin)
	b := make([]uint16, n+1)
	gdGetWindowTextW.Call(p.metin, uintptr(unsafe.Pointer(&b[0])), n+1)
	return string(utf16.Decode(b[:n]))
}

func (p *denemePenceresi) bolge(h uintptr) protokol.Dikdortgen {
	var r gdRect
	gdGetWindowRect.Call(h, uintptr(unsafe.Pointer(&r)))
	return protokol.Dikdortgen{Sol: int(r.Sol), Ust: int(r.Ust), Genislik: int(r.Sag - r.Sol), Yukseklik: int(r.Alt - r.Ust)}
}

// odakBizde: on plan penceresi bizim kok pencere ve klavye odagi metin kutusu.
func (p *denemePenceresi) odakBizde() bool {
	if ekran.OnPlan() != p.kok {
		return false
	}
	gi := gdGUIThreadInfo{}
	gi.Boyut = uint32(unsafe.Sizeof(gi))
	if r, _, _ := gdGetGUIThreadInfo.Call(uintptr(p.tid), uintptr(unsafe.Pointer(&gi))); r == 0 {
		return false
	}
	return gi.Odak == p.metin
}

func imlecAl() (int, int) {
	var n struct{ X, Y int32 }
	gdGetCursorPos.Call(uintptr(unsafe.Pointer(&n)))
	return int(n.X), int(n.Y)
}

// basiliDegistiriciler, GetAsyncKeyState ile basili gorunen degistiricilerdir.
func basiliDegistiriciler() []string {
	var l []string
	for _, t := range []struct {
		ad string
		vk uintptr
	}{{"ctrl", 0x11}, {"shift", 0x10}, {"alt", 0x12}, {"lwin", 0x5B}, {"rwin", 0x5C}} {
		if s, _, _ := gdGetAsyncKeyState.Call(t.vk); s&0x8000 != 0 {
			l = append(l, t.ad)
		}
	}
	return l
}

type gdRapor struct {
	satirlar []string
	hata     int
	jsonDok  map[string]any
}

func (r *gdRapor) yaz(tamam bool, bicim string, a ...any) {
	d := "tamam"
	if !tamam {
		d, r.hata = "HATA ", r.hata+1
	}
	s := fmt.Sprintf("  %s  %s", d, fmt.Sprintf(bicim, a...))
	r.satirlar = append(r.satirlar, s)
	fmt.Println(s)
}

func (r *gdRapor) bilgi(bicim string, a ...any) {
	s := "         " + fmt.Sprintf(bicim, a...)
	r.satirlar = append(r.satirlar, s)
	fmt.Println(s)
}

// gorev, kumanda gorevini calistirir; sonucu v'ye cozer.
func gorev(k *kumanda.Kumanda, tur string, arg any, v any) (string, error) {
	ham, _ := json.Marshal(arg)
	ctx, iptal := context.WithTimeout(context.Background(), 60*time.Second)
	defer iptal()
	kod, h, s := k.Gorevler()[tur](ctx, ham, func(string, string) {})
	if s != nil && v != nil {
		b, _ := json.Marshal(s)
		_ = json.Unmarshal(b, v)
	}
	if kod != 0 || h != "" {
		return h, fmt.Errorf("%s: kod %d hata %s", tur, kod, h)
	}
	return "", nil
}

func girdiDene(arg []string) int {
	fs := flag.NewFlagSet("girdi-dene", flag.ContinueOnError)
	ekranD := fs.Bool("ekran", false, "ekran görüntüsü ölçümü ve pencere sayısı")
	girdiD := fs.Bool("girdi", false, "kendi penceresinde klavye/fare/pencere denetimleri")
	ogeD := fs.Bool("oge", false, "kendi penceresinde öge okuma ve adım dizisi")
	sesD := fs.Bool("ses", false, "ses düzeyini aynı değere yeniden ayarla")
	fs.Usage = func() { fmt.Fprint(os.Stderr, girdiDeneKullanim) }
	if err := fs.Parse(arg); err != nil {
		return cikisKullanim
	}
	if !*ekranD && !*girdiD && !*ogeD && !*sesD {
		*ekranD, *girdiD, *ogeD, *sesD = true, true, true, true
	}
	gdSetProcessDpiCtx.Call(^uintptr(3)) // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 (-4): pencere px = kumanda px
	arka := kumanda.Gercek()
	if arka == nil {
		fmt.Fprintln(os.Stderr, "kumanda bu platformda yok")
		return 1
	}
	if err := arka.Oturum(); err != nil {
		fmt.Fprintf(os.Stderr, "oturum uygun değil (kilitli ya da güvenli masaüstü): %v; hiçbir şey yapılmadı\n", err)
		return 2
	}
	k := kumanda.Yeni(kumanda.Ayar{Arka: arka, AltYok: true})
	defer k.Kapat()
	r := &gdRapor{}
	if *ekranD {
		ekranDene(k, r)
	}
	if *girdiD {
		girdiDeneAdimlari(k, r)
	}
	if *ogeD {
		ogeDene(k, r)
	}
	if *sesD {
		sesDene(k, r)
	}
	if b := basiliDegistiriciler(); len(b) > 0 {
		r.yaz(false, "sonda basılı görünen değiştirici: %s", strings.Join(b, ","))
	} else {
		r.yaz(true, "sonda Ctrl/Shift/Alt/Win bırakılmış (GetAsyncKeyState)")
	}
	if r.hata > 0 {
		fmt.Printf("%d denetim başarısız\n", r.hata)
		return 1
	}
	fmt.Println("hepsi tamam")
	return 0
}

func ekranDene(k *kumanda.Kumanda, r *gdRapor) {
	fmt.Println("== ekran")
	// Buyuk goruntu yerel, bellekte bir PUT ucuna "yuklenir" (S3 yerine); govde okunup atilir.
	var son []byte
	sunucu := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		son, _ = io.ReadAll(io.LimitReader(q.Body, 256<<20))
		w.WriteHeader(http.StatusOK)
	}))
	defer sunucu.Close()
	for _, d := range []struct {
		ad    string
		olcek float64
		bicim string
	}{{"ölçek 1 PNG", 0, ""}, {"ölçek 0.5 PNG", 0.5, ""}, {"ölçek 0.5 JPEG", 0.5, protokol.BicimJPEG}} {
		son = nil
		var s protokol.EkranSonuc
		t0 := time.Now()
		if _, err := gorev(k, protokol.TurEkranGoruntusu, protokol.EkranArg{Olcek: d.olcek, Bicim: d.bicim, URL: sunucu.URL + "/ekran"}, &s); err != nil {
			r.yaz(false, "%s: %v", d.ad, err)
			continue
		}
		veri := son
		if s.SatirIci {
			veri, _ = base64.StdEncoding.DecodeString(s.Veri)
		}
		img, _, err := image.Decode(bytes.NewReader(veri))
		if err != nil || img.Bounds().Dx() != s.Genislik || img.Bounds().Dy() != s.Yukseklik || int64(len(veri)) != s.Boyut || ekran.Ozet(veri) != s.Sha256 {
			r.yaz(false, "%s: görüntü çözülemedi ya da üst veriyle tutmuyor (%v)", d.ad, err)
			continue
		}
		v := luminansVaryansi(img)
		r.yaz(v > 1, "%s: %dx%d, %d KiB, yakalama+kodlama %d ms (toplam %d ms), %s, parlaklık varyansı %.0f (boş değil: %v)",
			d.ad, s.Genislik, s.Yukseklik, s.Boyut/1024, s.SureMs, time.Since(t0).Milliseconds(), map[bool]string{true: "satır içi", false: "yüklendi"}[s.SatirIci], v, v > 1)
		if d.olcek == 0 {
			r.bilgi("sanal masaüstü %v; %d monitör:", s.SanalEkran, len(s.Monitorler))
			for _, m := range s.Monitorler {
				r.bilgi("  %d: %v çalışma %v DPI %d (%%%d)%s", m.No, m.Bolge, m.Calisma, m.DPI, int(m.Olcek*100+0.5), map[bool]string{true: " birincil", false: ""}[m.Birincil])
			}
		}
		veri, son, img = nil, nil, nil
	}
	var ps protokol.PencerelerSonuc
	if _, err := gorev(k, protokol.TurPencereler, protokol.PencerelerArg{}, &ps); err != nil {
		r.yaz(false, "pencereler: %v", err)
	} else {
		r.yaz(true, "pencereler: %d uygulama penceresi", len(ps.Pencereler))
	}
}

func luminansVaryansi(img image.Image) float64 {
	b := img.Bounds()
	var n, top, kare float64
	for y := b.Min.Y; y < b.Max.Y; y += 3 {
		for x := b.Min.X; x < b.Max.X; x += 3 {
			r, g, bb, _ := img.At(x, y).RGBA()
			l := (0.299*float64(r) + 0.587*float64(g) + 0.114*float64(bb)) / 257
			n, top, kare = n+1, top+l, kare+l*l
		}
	}
	if n == 0 {
		return 0
	}
	o := top / n
	return kare/n - o*o
}

func girdiDeneAdimlari(k *kumanda.Kumanda, r *gdRapor) {
	fmt.Println("== girdi (yalnız bu komutun geçici penceresinde)")
	mon, _, err := ekran.Monitorler()
	if err != nil || len(mon) == 0 {
		r.yaz(false, "monitörler okunamadı: %v", err)
		return
	}
	var birincil protokol.Monitor
	for _, m := range mon {
		if m.Birincil {
			birincil = m
		}
	}
	ix, iy := imlecAl()
	defer func() {
		gdSetCursorPos.Call(uintptr(ix), uintptr(iy))
		x, y := imlecAl()
		r.yaz(x == ix && y == iy, "imleç eski yerinde (%d,%d)", x, y)
	}()
	g, yk := 560, 300
	p, err := pencereAc(birincil.Calisma.Sol+40, birincil.Calisma.Ust+40, g, yk)
	if err != nil {
		r.yaz(false, "%v", err)
		return
	}
	defer func() {
		p.kapat()
		r.yaz(true, "geçici pencere kaydedilmeden kapatıldı")
	}()
	tut := ekran.TutamacYaz(p.kok)
	var ps protokol.PencereSonuc
	if _, err := gorev(k, protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Tutamac: tut}, Islem: protokol.PencereOdakla}, &ps); err != nil {
		r.yaz(false, "odakla: %v (girdi verilmedi)", err)
		return
	}
	time.Sleep(200 * time.Millisecond)
	if !p.odakBizde() {
		r.yaz(false, "odak bizde değil (ön plan %s); girdi VERİLMEDİ", ekran.TutamacYaz(ekran.OnPlan()))
		return
	}
	r.yaz(true, "odakla: geçici pencere ön planda, odak metin kutusunda (yöntem %s)", ps.Yontem)

	metin := "Merhaba dünya: İıŞşĞğÜüÖöÇç «€» 😀 Ω\nikinci satır\ttab"
	var ks protokol.KlavyeSonuc
	if !p.odakBizde() {
		r.yaz(false, "yazmadan önce odak kayboldu; durduruldu")
		return
	}
	if _, err := gorev(k, protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: metin}, &ks); err != nil {
		r.yaz(false, "yaz: %v", err)
		return
	}
	time.Sleep(150 * time.Millisecond)
	okunan := strings.ReplaceAll(p.metniOku(), "\r\n", "\n")
	r.yaz(okunan == metin, "Türkçe/emoji metin yazıldı ve geri okundu: %d karakter, bayt bayt aynı: %v", utf8.RuneCountInString(metin), okunan == metin)
	if okunan != metin {
		r.bilgi("beklenen %q", metin)
		r.bilgi("okunan   %q", okunan)
	}

	if !p.odakBizde() {
		r.yaz(false, "akordan önce odak kayboldu; durduruldu")
		return
	}
	if _, err := gorev(k, protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"ctrl+a"}}, nil); err != nil {
		r.yaz(false, "ctrl+a: %v", err)
		return
	}
	if _, err := gorev(k, protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "yeni"}, nil); err != nil {
		r.yaz(false, "yaz: %v", err)
		return
	}
	time.Sleep(150 * time.Millisecond)
	r.yaz(p.metniOku() == "yeni", "Ctrl+A ardından yazı eskisinin yerini aldı: %q", p.metniOku())

	// Yazma hizi: 300 karakter, gecikmesiz.
	if p.odakBizde() {
		uzun := strings.Repeat("abcçdefgğhıijklmnoöprsştuüvyz ", 10)
		if _, err := gorev(k, protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: uzun}, &ks); err == nil && ks.SureMs > 0 {
			time.Sleep(200 * time.Millisecond)
			r.yaz(strings.HasSuffix(p.metniOku(), uzun), "yazma hızı: %d karakter %d ms → %.0f karakter/sn", ks.Karakter, ks.SureMs, float64(ks.Karakter)*1000/float64(ks.SureMs))
		} else {
			r.yaz(false, "hız ölçümü: %v", err)
		}
	}

	// Fare: dugmeye tik (nokta bizim pencerede mi, once bak).
	db := p.bolge(p.dugme)
	cx, cy := db.Sol+db.Genislik/2, db.Ust+db.Yukseklik/2
	if kok := ekran.NoktadakiPencere(cx, cy); kok != p.kok {
		r.yaz(false, "düğmenin üstünde başka pencere var (%s); tık verilmedi", ekran.TutamacYaz(kok))
	} else {
		var fs protokol.FareSonuc
		_, err := gorev(k, protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: &cx, Y: &cy}, &fs)
		time.Sleep(200 * time.Millisecond)
		r.yaz(err == nil && p.tik.Load() == 1, "düğmeye tık: %d BN_CLICKED (%v)", p.tik.Load(), err)
	}

	// Pencere: tasi, boyut, kucult, geri.
	hedef := protokol.Dikdortgen{Sol: birincil.Calisma.Sol + 120, Ust: birincil.Calisma.Ust + 90, Genislik: 640, Yukseklik: 340}
	x, y := hedef.Sol, hedef.Ust
	_, err = gorev(k, protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Tutamac: tut}, Islem: protokol.PencereTasi, X: &x, Y: &y, Genislik: hedef.Genislik, Yukseklik: hedef.Yukseklik}, &ps)
	time.Sleep(200 * time.Millisecond)
	var gorunen protokol.Dikdortgen
	if ps.Pencere != nil {
		gorunen = ps.Pencere.Bolge
	}
	r.yaz(err == nil && yakin(gorunen, hedef, 2), "taşı+boyut: istenen %v, görünen çerçeve %v (%v)", hedef, gorunen, err)
	_, err = gorev(k, protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Tutamac: tut}, Islem: protokol.PencereKucult}, nil)
	time.Sleep(300 * time.Millisecond)
	ik, _, _ := gdIsIconic.Call(p.kok)
	r.yaz(err == nil && ik != 0, "küçült: simge durumunda %v (%v)", ik != 0, err)
	_, err = gorev(k, protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Tutamac: tut}, Islem: protokol.PencereGeri}, nil)
	time.Sleep(300 * time.Millisecond)
	ik, _, _ = gdIsIconic.Call(p.kok)
	r.yaz(err == nil && ik == 0, "geri: simge durumundan çıktı %v (%v)", ik == 0, err)
}

// ogeDene, numarali ogeleri ve adim dizisini gecici pencerede dener: fare ve
// klavye olayi uretilmez, imlec oynamaz.
func ogeDene(k *kumanda.Kumanda, r *gdRapor) {
	fmt.Println("== öge (yalnız bu komutun geçici penceresinde; imleç oynamaz)")
	mon, _, err := ekran.Monitorler()
	if err != nil || len(mon) == 0 {
		r.yaz(false, "monitörler okunamadı: %v", err)
		return
	}
	p, err := pencereAc(mon[0].Calisma.Sol+40, mon[0].Calisma.Ust+40, 560, 300)
	if err != nil {
		r.yaz(false, "%v", err)
		return
	}
	defer p.kapat()
	sec := protokol.PencereSecici{Tutamac: ekran.TutamacYaz(p.kok)}
	var s protokol.OgelerSonuc
	if _, err := gorev(k, protokol.TurOgeler, protokol.OgelerArg{PencereSecici: sec}, &s); err != nil {
		r.yaz(false, "ögeler: %v", err)
		return
	}
	alan, dugme := 0, 0
	for _, o := range s.Ogeler {
		for _, i := range o.Islemler {
			switch {
			case i == protokol.AdimYaz && alan == 0:
				alan = o.No
			case i == protokol.AdimBas && o.Bolge == p.bolge(p.dugme):
				dugme = o.No
			}
		}
	}
	r.yaz(alan > 0 && dugme > 0, "ögeler: %d öge %d ms; alan #%d, düğme #%d", len(s.Ogeler), s.SureMs, alan, dugme)
	if alan == 0 || dugme == 0 {
		return
	}
	metin := "Merhaba dünya: İıŞşĞğÜüÖöÇç «€» 😀"
	var a protokol.AdimlarSonuc
	_, err = gorev(k, protokol.TurAdimlar, protokol.AdimlarArg{PencereSecici: sec, Ogeler: true, Adimlar: []protokol.Adim{
		{Is: protokol.AdimYaz, Oge: alan, Metin: metin}, {Is: protokol.AdimBas, Oge: dugme}, {Is: protokol.AdimBekle, Kosul: protokol.BekleDurul}}}, &a)
	for _, x := range a.Adimlar {
		r.bilgi("%d. %s (%s) %d ms %s%s", x.No, x.Is, x.Yontem, x.SureMs, x.Not, x.Ileti)
	}
	r.yaz(err == nil && p.metniOku() == metin && p.tik.Load() == 1, "adımlar: alan %v, düğme %d kez, toplam %d ms (%v)", p.metniOku() == metin, p.tik.Load(), a.SureMs, err)
	// Imlec burada olculmez: sahibi o sirada fareyi oynatiyor olabilir. Fare yolu secilmedigi yeter.
	// Cok satirli EDIT deger kalibi vermez, oraya klavyeyle yazilir.
	faresiz := true
	for _, x := range a.Adimlar {
		faresiz = faresiz && x.Yontem != "fare"
	}
	r.yaz(faresiz, "fare olayı üretilmedi")
}

func yakin(a, b protokol.Dikdortgen, pay int) bool {
	f := func(x, y int) bool { return x-y <= pay && y-x <= pay }
	return f(a.Sol, b.Sol) && f(a.Ust, b.Ust) && f(a.Genislik, b.Genislik) && f(a.Yukseklik, b.Yukseklik)
}

func sesDene(k *kumanda.Kumanda, r *gdRapor) {
	fmt.Println("== ses (yalnız aynı düzeye yeniden ayar)")
	var once, sonra protokol.KisayolSonuc
	if _, err := gorev(k, protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolSesDurum}, &once); err != nil || once.Ses == nil {
		r.yaz(false, "ses durumu okunamadı: %v", err)
		return
	}
	d := once.Ses.Seviye
	if _, err := gorev(k, protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolSesAyarla, Deger: &d}, &sonra); err != nil || sonra.Ses == nil {
		r.yaz(false, "ses_ayarla: %v", err)
		return
	}
	var son protokol.KisayolSonuc
	_, _ = gorev(k, protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolSesDurum}, &son)
	ok := son.Ses != nil && son.Ses.Seviye == once.Ses.Seviye && son.Ses.Sessiz == once.Ses.Sessiz
	r.yaz(ok, "ses: önce %d (sessiz %v), ayarlandı %d, sonra %d (sessiz %v); yöntem %s", once.Ses.Seviye, once.Ses.Sessiz, sonra.Ses.Seviye, son.Ses.Seviye, son.Ses.Sessiz, sonra.Yontem)
}
