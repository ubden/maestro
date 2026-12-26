//go:build windows

package fare

import (
	"errors"
	"fmt"
	"runtime"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Dinleyici, kullanicinin faresini (bizim imzamizi tasimayan her fare
// olayini) ve genel kisayollari dinler. Tek bir kilitli isletim sistemi is
// parcaciginda dusuk duzey fare kancasi (WH_MOUSE_LL) ve RegisterHotKey
// kaydi tutar, o is parcaciginin ileti dongusunu doner. Kanca geri cagrisi
// yalniz sayac ve zaman yazar (Windows yavas kancayi sessizce kaldirir ve
// butun sistemde fareyi geciktirir); kullanici geri cagrilari ayri bir
// goroutine'de calisir.
//
// Ayni anda tek bir Dinleyici calisabilir.
type Dinleyici struct {
	a    DinleyiciAyari
	tid  uint32
	imza uintptr // bizim sayilan girdinin imzasi (a.Imza; yoksa Imza)

	bizim, harici atomic.Uint64
	sonHarici     atomic.Int64 // UnixNano
	kisayolHata   []error
	kayitli       []Kisayol

	fareC      chan FareOlayi
	kisayolC   chan int
	bitti      chan struct{}
	geriBit    chan struct{}
	durduruldu atomic.Bool
}

// FareOlayi, kullanicinin fare etkinligidir (seyreltilmis: ust uste gelen
// olaylar birlesir).
type FareOlayi struct {
	Zaman time.Time
	Tur   string // "hareket", "dugme", "tekerlek"
	// Enjekte, olay baska bir yazilimdan geldi (LLMHF_INJECTED, bizim imzamiz
	// yok); gercek fare ve dokunmatik yuzeyde false.
	Enjekte bool
	Nokta   Nokta
}

// DinleyiciAyari, Dinleyici'nin ayarlaridir.
type DinleyiciAyari struct {
	// Kisayollar, kaydedilecek kisayollardir; Kisayol geri cagrisi listedeki
	// sirayi (0'dan) alir. Kaydedilemeyen kisayol hata olarak KisayolHatasi'nda
	// durur, Dinleyici yine calisir.
	Kisayollar []Kisayol
	// Yedekler (bos olabilir), sira basina kisayol baska uygulamaya kayitliysa
	// sirayla denenecek adaylardir; kaydedilen KayitliKisayol'dadir.
	Yedekler [][]Kisayol
	// Fare (bos olabilir), kullanici faresi kipirdayinca cagrilir.
	Fare func(FareOlayi)
	// Kisayol (bos olabilir), kisayola basilinca cagrilir.
	Kisayol func(sira int)
	// Imza (0.7.11), "bizim" sayilan girdinin dwExtraInfo degeridir (0: Imza, gorevler). El kontrolu ImzaEl verir.
	Imza uintptr
}

const (
	whFareLL       = 14 // WH_MOUSE_LL
	llmhfEnjekte   = 0x01
	wmQuit         = 0x0012
	wmHotkey       = 0x0312
	wmFareHareket  = 0x0200
	wmFareTekerlek = 0x020A
	wmFareYTeker   = 0x020E
	pmNoRemove     = 0x0000
	hataKisayolVar = 1409 // ERROR_HOTKEY_ALREADY_REGISTERED
)

type msllKanca struct {
	Pt      struct{ X, Y int32 }
	Veri    uint32
	Bayrak  uint32
	Zaman   uint32
	EkBilgi uintptr
}

type araMesaj struct {
	Hwnd   uintptr
	Mesaj  uint32
	WParam uintptr
	LParam uintptr
	Zaman  uint32
	Pt     struct{ X, Y int32 }
	Ozel   uint32
}

var (
	etkinDinleyici atomic.Pointer[Dinleyici]
	kancaTutamaci  atomic.Uintptr
	kancaCagrisi   = windows.NewCallback(kancaIslevi)
)

// kancaIslevi, WH_MOUSE_LL geri cagrisidir; kancayi kuran is parcaciginda
// cagrilir ve hemen doner.
func kancaIslevi(kod, w, l uintptr) uintptr {
	if int32(kod) >= 0 && l != 0 {
		if d := etkinDinleyici.Load(); d != nil {
			// l, Windows'un bu cagri suresince gecerli tuttugu MSLLHOOKSTRUCT
			// adresidir (Go yigini degil); vet uyarisi olmadan cevrilir.
			k := *(**msllKanca)(unsafe.Pointer(&l))
			if k.Bayrak&llmhfEnjekte != 0 && k.EkBilgi == d.imza {
				d.bizim.Add(1)
			} else {
				d.harici.Add(1)
				simdi := time.Now()
				d.sonHarici.Store(simdi.UnixNano())
				tur := "dugme"
				switch uint32(w) {
				case wmFareHareket:
					tur = "hareket"
				case wmFareTekerlek, wmFareYTeker:
					tur = "tekerlek"
				}
				select {
				case d.fareC <- FareOlayi{Zaman: simdi, Tur: tur, Enjekte: k.Bayrak&llmhfEnjekte != 0, Nokta: Nokta{int(k.Pt.X), int(k.Pt.Y)}}:
				default: // tuketici yetisemiyor: olaylar birlesir
				}
			}
		}
	}
	r, _, _ := pCallNextHookEx.Call(kancaTutamaci.Load(), kod, w, l)
	return r
}

// Dinle, is parcacigini baslatir; kanca kurulunca doner. Kanca
// kurulamazsa hata doner; kisayol kaydedilemezse KisayolHatasi'na yazilir.
func Dinle(a DinleyiciAyari) (*Dinleyici, error) {
	d := &Dinleyici{a: a, kisayolHata: make([]error, len(a.Kisayollar)), kayitli: make([]Kisayol, len(a.Kisayollar)),
		fareC: make(chan FareOlayi, 1), kisayolC: make(chan int, 8), bitti: make(chan struct{}), geriBit: make(chan struct{})}
	if d.imza = a.Imza; d.imza == 0 {
		d.imza = Imza
	}
	if !etkinDinleyici.CompareAndSwap(nil, d) {
		return nil, errors.New("fare dinleyicisi zaten çalışıyor")
	}
	hazir := make(chan error, 1)
	go d.dongu(hazir)
	if err := <-hazir; err != nil {
		<-d.bitti
		etkinDinleyici.CompareAndSwap(d, nil)
		return nil, err
	}
	go d.geriCagrilar()
	return d, nil
}

func (d *Dinleyici) dongu(hazir chan<- error) {
	// Is parcacigi bilerek birakilmaz: goroutine bitince sistem is parcacigi
	// da sonlanir (kanca ve kisayollar baska goroutine'e gecmez).
	runtime.LockOSThread()
	defer close(d.bitti)
	d.tid = windows.GetCurrentThreadId()
	var m araMesaj
	// Is parcacigi ileti kuyrugu olussun (PostThreadMessage icin).
	pPeekMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0, pmNoRemove)
	ornek, _, _ := procGetModuleHandleW.Call(0)
	h, _, err := pSetWindowsHookExW.Call(whFareLL, kancaCagrisi, ornek, 0)
	if h == 0 {
		hazir <- fmt.Errorf("düşük düzey fare kancası kurulamadı: %v", err)
		return
	}
	kancaTutamaci.Store(h)
	defer func() {
		pUnhookWindowsHookEx.Call(h)
		kancaTutamaci.Store(0)
	}()
	for i, k := range d.a.Kisayollar {
		adaylar := []Kisayol{k}
		if i < len(d.a.Yedekler) {
			adaylar = append(adaylar, d.a.Yedekler[i]...)
		}
		var hatalar []string
		for _, a := range adaylar {
			r, _, err := pRegisterHotKey.Call(0, uintptr(i+1), uintptr(a.Degistirici|modTekrarYok), uintptr(a.Tus))
			if r != 0 {
				d.kayitli[i] = a
				break
			}
			if errors.Is(err, syscall.Errno(hataKisayolVar)) {
				hatalar = append(hatalar, a.Metin+" başka bir uygulamaya kayıtlı")
			} else {
				hatalar = append(hatalar, fmt.Sprintf("%s kaydedilemedi: %v", a, err))
			}
		}
		if d.kayitli[i].Metin == "" {
			d.kisayolHata[i] = errors.New(strings.Join(hatalar, "; "))
			continue
		}
		if len(hatalar) > 0 {
			d.kisayolHata[i] = &YedekKisayolHatasi{Kayitli: d.kayitli[i], Neden: strings.Join(hatalar, "; ")}
		}
		defer pUnregisterHotKey.Call(0, uintptr(i+1))
	}
	hazir <- nil
	for {
		r, _, _ := pGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			return
		}
		if m.Mesaj == wmHotkey && m.Hwnd == 0 {
			sira := int(m.WParam) - 1
			if sira >= 0 && sira < len(d.a.Kisayollar) {
				select {
				case d.kisayolC <- sira:
				default:
				}
			}
		}
	}
}

func (d *Dinleyici) geriCagrilar() {
	defer close(d.geriBit)
	for {
		select {
		case o := <-d.fareC:
			if d.a.Fare != nil {
				d.a.Fare(o)
			}
		case s := <-d.kisayolC:
			if d.a.Kisayol != nil {
				d.a.Kisayol(s)
			}
		case <-d.bitti:
			return
		}
	}
}

// YedekKisayolHatasi, istenen kisayol alinamadigi icin bir yedegin
// kaydedildigini soyler (kisayol calisir, ama baska tusla).
type YedekKisayolHatasi struct {
	Kayitli Kisayol
	Neden   string
}

func (e *YedekKisayolHatasi) Error() string {
	return e.Neden + "; yerine " + e.Kayitli.Metin + " kaydedildi"
}

// KayitliKisayol, sira'da gercekten kaydedilen kisayoldur (yoksa false).
func (d *Dinleyici) KayitliKisayol(sira int) (Kisayol, bool) {
	if sira < 0 || sira >= len(d.kayitli) || d.kayitli[sira].Metin == "" {
		return Kisayol{}, false
	}
	return d.kayitli[sira], true
}

// KisayolHatasi, sira'daki kisayolun kayit hatasidir (nil: istenen kayitli;
// *YedekKisayolHatasi: yedegi kayitli).
func (d *Dinleyici) KisayolHatasi(sira int) error {
	if sira < 0 || sira >= len(d.kisayolHata) {
		return errors.New("böyle bir kısayol yok")
	}
	return d.kisayolHata[sira]
}

// Sayac, kancanin gordugu bizim (imzali) ve harici fare olaylarinin sayisidir.
func (d *Dinleyici) Sayac() (bizim, harici uint64) { return d.bizim.Load(), d.harici.Load() }

// SonHarici, son kullanici faresi olayinin zamanidir (yoksa sifir).
func (d *Dinleyici) SonHarici() time.Time {
	if n := d.sonHarici.Load(); n != 0 {
		return time.Unix(0, n)
	}
	return time.Time{}
}

// SinaKisayol, kisayola basilmis gibi is parcacigina WM_HOTKEY yollar
// (klavye girdisi vermez; yalniz sinama icin).
func (d *Dinleyici) SinaKisayol(sira int) error {
	if r, _, err := pPostThreadMessageW.Call(uintptr(d.tid), wmHotkey, uintptr(sira+1), 0); r == 0 {
		return err
	}
	return nil
}

// Durdur, kancayi ve kisayollari kaldirir, is parcacigini bitirir.
func (d *Dinleyici) Durdur() {
	if !d.durduruldu.CompareAndSwap(false, true) {
		return
	}
	pPostThreadMessageW.Call(uintptr(d.tid), wmQuit, 0, 0)
	select {
	case <-d.bitti:
	case <-time.After(5 * time.Second):
		return // is parcacigi yanit vermiyor; surec cikinca kanca kalkar
	}
	select {
	case <-d.geriBit:
	case <-time.After(5 * time.Second):
	}
	etkinDinleyici.CompareAndSwap(d, nil)
}
