//go:build windows && amd64

package oge

import (
	"context"
	"errors"
	"os"
	"runtime"
	"strings"
	"sync/atomic"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	u32               = windows.NewLazySystemDLL("user32.dll")
	pRegisterClassEx  = u32.NewProc("RegisterClassExW")
	pCreateWindowEx   = u32.NewProc("CreateWindowExW")
	pDefWindowProc    = u32.NewProc("DefWindowProcW")
	pGetMessage       = u32.NewProc("GetMessageW")
	pDispatchMessage  = u32.NewProc("DispatchMessageW")
	pPostMessage      = u32.NewProc("PostMessageW")
	pPostQuit         = u32.NewProc("PostQuitMessage")
	pShowWindow       = u32.NewProc("ShowWindow")
	pDestroyWindow    = u32.NewProc("DestroyWindow")
	pGetForeground    = u32.NewProc("GetForegroundWindow")
	pGetCursorPos     = u32.NewProc("GetCursorPos")
	pGetWindowText    = u32.NewProc("GetWindowTextW")
	pSendMessage      = u32.NewProc("SendMessageW")
	pEnableWindow     = u32.NewProc("EnableWindow")
	pSetWindowText    = u32.NewProc("SetWindowTextW")
	basilma           atomic.Int32
	denemePencereProc = windows.NewCallback(func(h, m, w, l uintptr) uintptr {
		switch m {
		case 0x0111: // WM_COMMAND
			if w&0xffff == 101 && w>>16 == 0 {
				basilma.Add(1)
			}
		case 0x0010: // WM_CLOSE
			pDestroyWindow.Call(h)
			return 0
		case 0x0002: // WM_DESTROY
			pPostQuit.Call(0)
			return 0
		}
		r, _, _ := pDefWindowProc.Call(h, m, w, l)
		return r
	})
)

type deneme struct{ ana, ad, parola, dugme, onay uintptr }

func u16(s string) uintptr { p, _ := windows.UTF16PtrFromString(s); return uintptr(unsafe.Pointer(p)) }

// denemePenceresi, sinamanin kendi penceresidir: one gelmez, odak almaz.
func denemePenceresi(t *testing.T) deneme {
	t.Helper()
	hazir := make(chan deneme, 1)
	bitti := make(chan struct{})
	go func() {
		defer close(bitti)
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		var wc struct {
			boyut, stil            uint32
			proc                   uintptr
			ek1, ek2               int32
			ornek, simge, imlec    uintptr
			firca, menu, ad, kucuk uintptr
		}
		wc.boyut, wc.proc, wc.ad, wc.firca = uint32(unsafe.Sizeof(wc)), denemePencereProc, u16("MaestroOgeDeneme"), 16
		pRegisterClassEx.Call(uintptr(unsafe.Pointer(&wc)))
		var d deneme
		d.ana, _, _ = pCreateWindowEx.Call(0x08000000|0x80 /* NOACTIVATE|TOOLWINDOW */, wc.ad, u16("Öge denemesi"), 0x00CF0000, 40, 40, 360, 240, 0, 0, 0, 0)
		cocuk := func(sinif, metin string, stil, y, no uintptr) uintptr {
			h, _, _ := pCreateWindowEx.Call(0, u16(sinif), u16(metin), 0x50010000|stil, 100, y, 200, 24, d.ana, no, 0, 0)
			return h
		}
		cocuk("STATIC", "Ad", 0, 10, 0)
		d.ad = cocuk("EDIT", "eski", 0x00800000, 34, 102)
		cocuk("STATIC", "Parola", 0, 62, 0)
		d.parola = cocuk("EDIT", "cok-gizli-deger", 0x00800000|0x20 /* ES_PASSWORD */, 86, 103)
		d.dugme = cocuk("BUTTON", "Kaydet", 0, 118, 101)
		d.onay = cocuk("BUTTON", "Hatırla", 3 /* BS_AUTOCHECKBOX */, 148, 104)
		pShowWindow.Call(d.ana, 8 /* SW_SHOWNA */)
		hazir <- d
		var m [64]byte
		for {
			r, _, _ := pGetMessage.Call(uintptr(unsafe.Pointer(&m[0])), 0, 0, 0)
			if int32(r) <= 0 {
				return
			}
			pDispatchMessage.Call(uintptr(unsafe.Pointer(&m[0])))
		}
	}()
	d := <-hazir
	if d.ana == 0 {
		t.Skip("bu oturumda pencere açılamıyor")
	}
	t.Cleanup(func() { pPostMessage.Call(d.ana, 0x0010, 0, 0); <-bitti; Birak() })
	return d
}

func yazi(h uintptr) string {
	var b [256]uint16
	pGetWindowText.Call(h, uintptr(unsafe.Pointer(&b[0])), 256)
	return windows.UTF16ToString(b[:])
}

// TestGercekPencere: kendi penceremizde okuma, basma, yazma, isaretleme;
// imlec oynamaz, on plan degismez, parola hicbir yerde gorunmez.
func TestGercekPencere(t *testing.T) {
	d := denemePenceresi(t)
	ctx := context.Background()
	onplan, _, _ := pGetForeground.Call()
	o, err := Oku(ctx, d.ana, "0xd")
	if err != nil {
		t.Fatal(err)
	}
	for _, h := range o.Ogeler {
		if strings.Contains(h.Ad+h.Deger+h.Otomasyon, "gizli") {
			t.Fatalf("parola değeri okundu: %+v", h)
		}
	}
	bul := func(ad, rol string) Ham {
		t.Helper()
		l := Bul(o.Ogeler, ad, rol)
		if len(l) != 1 {
			t.Fatalf("%s %q: %d öge (toplam %d)", rol, ad, len(l), len(o.Ogeler))
		}
		return l[0]
	}
	yap := func(h Ham, is, metin string) (Sonuc, error) {
		return Yap(ctx, "0xd", Is{Anahtar: h.Anahtar, Is: is, Metin: metin, Tur: h.Tur, Ad: h.Ad, Parola: h.Parola})
	}

	dugme := bul("Kaydet", "düğme")
	if s, err := yap(dugme, IsBas, ""); err != nil || s.Yontem != YontemBas {
		t.Fatalf("bas: %+v %v", s, err)
	}
	for i := 0; i < 2000 && basilma.Load() == 0; i++ { // yuklu makinede basma basSabri'ni asar ve arkada surer
		time.Sleep(10 * time.Millisecond)
	}
	if basilma.Load() != 1 {
		t.Fatalf("düğme %d kez basıldı", basilma.Load())
	}

	alan := bul("Ad", "alan")
	if alan.Deger != "eski" {
		t.Errorf("alanın değeri %q", alan.Deger)
	}
	if s, err := yap(alan, IsYaz, "Şükrü Ğ €"); err != nil || s.Yontem != YontemDeger || !s.Dogrulandi || yazi(d.ad) != "Şükrü Ğ €" {
		t.Errorf("yaz: %+v %v → %q", s, err, yazi(d.ad))
	}

	parola := bul("Parola", "alan")
	if !parola.Parola || parola.Deger != "" {
		t.Errorf("parola alanı: %+v", parola)
	}
	if _, err := yap(parola, IsYaz, "x"); !errors.Is(err, ErrParola) {
		t.Errorf("parola alanına yazıldı: %v", err)
	}

	onay := bul("Hatırla", "onay kutusu")
	for _, a := range []struct{ is, yontem string }{{IsIsaretle, YontemIsaret}, {IsIsaretle, YontemGerekmez}, {IsKaldir, YontemIsaret}} {
		if s, err := yap(onay, a.is, ""); err != nil || s.Yontem != a.yontem {
			t.Errorf("%s: %+v %v", a.is, s, err)
		}
	}
	if r, _, _ := pSendMessage.Call(d.onay, 0x00F0 /* BM_GETCHECK */, 0, 0); r != 0 {
		t.Error("işaret kaldırılmadı")
	}

	pEnableWindow.Call(d.dugme, 0)
	if _, err := yap(dugme, IsBas, ""); !errors.Is(err, ErrKapali) {
		t.Errorf("kapalı düğme: %v", err)
	}
	pEnableWindow.Call(d.dugme, 1)
	pSetWindowText.Call(d.dugme, u16("Sil"))
	if _, err := yap(dugme, IsBas, ""); !errors.Is(err, ErrDegisti) {
		t.Errorf("adı değişen düğme: %v", err)
	}
	pSendMessage.Call(d.dugme, 0x0010, 0, 0) // WM_CLOSE: dugme yok olur
	if _, err := yap(dugme, IsBas, ""); err == nil {
		t.Error("yok olan düğmeye basıldı")
	}
	if _, err := Yap(ctx, "0xyok", Is{Anahtar: "1", Is: IsBas}); !errors.Is(err, ErrYok) {
		t.Errorf("okunmamış pencere: %v", err)
	}
	if s, _, _ := pGetForeground.Call(); s == d.ana && onplan != d.ana {
		t.Error("deneme penceresi öne geldi")
	}
}

// TestOlc (OGE_OLC=1): acik pencerelerin okunma suresi; icerik yazilmaz.
func TestOlc(t *testing.T) {
	if os.Getenv("OGE_OLC") == "" {
		t.Skip("OGE_OLC=1 ile")
	}
	defer Birak()
	olcum(t)
}

func TestOkumaSiniri(t *testing.T) {
	if s := okumaSiniri(context.Background()); s != okumaSuresi {
		t.Errorf("süresiz: %v", s)
	}
	for kalan, beklenen := range map[time.Duration]time.Duration{2 * time.Minute: okumaSuresi, 35 * time.Second: 35 * time.Second, time.Second: cagriSuresi} {
		ctx, iptal := context.WithTimeout(context.Background(), kalan)
		if s := okumaSiniri(ctx); s > beklenen || s < beklenen-5*time.Second {
			t.Errorf("kalan %v: %v", kalan, s)
		}
		iptal()
	}
}

func TestTekKarar(t *testing.T) {
	var a, b tekKarar
	if !a.vazgec() || a.basla() {
		t.Error("vazgeçilen iş başlamamalı")
	}
	if !b.basla() || b.vazgec() {
		t.Error("başlamış işten vazgeçilmiş sayılmamalı")
	}
}

// Yanit vermeyen uygulamalar oge okumayi kapatir; yanit verince okuma ajan
// yeniden baslamadan acilir.
func TestTakilanBitinceYenidenAcilir(t *testing.T) {
	Birak()
	uzun := cagriSuresi
	t.Cleanup(func() { cagriSuresi = uzun; Birak() })
	birak := make(chan struct{})
	bos := func(*istemci) {}
	for i := 0; i < enCokTakilan; i++ {
		cagriSuresi = uzun
		if err := calistir(context.Background(), cagriSuresi, nil, bos); err != nil {
			t.Fatal(err)
		}
		cagriSuresi = 20 * time.Millisecond
		if err := calistir(context.Background(), cagriSuresi, nil, func(*istemci) { <-birak }); !errors.Is(err, ErrYanitsiz) {
			t.Fatalf("%d: %v", i, err)
		}
	}
	cagriSuresi = uzun
	if err := calistir(context.Background(), cagriSuresi, nil, bos); err == nil || !strings.Contains(err.Error(), "kapalı") {
		t.Fatalf("sınırda açılmamalı: %v", err)
	}
	close(birak)
	for son := time.Now().Add(uzun); takilan.Load() != 0; time.Sleep(5 * time.Millisecond) {
		if time.Now().After(son) {
			t.Fatalf("takılan düşmedi: %d", takilan.Load())
		}
	}
	if err := calistir(context.Background(), cagriSuresi, nil, bos); err != nil {
		t.Fatal(err)
	}
}
