package fare

import (
	"crypto/rand"
	"encoding/binary"
	"fmt"
)

// Windows INPUT yapisinin Go karsiligi (winuser.h). Bu dosya her sistemde
// derlenir ki yerlesim sinamasi Linux'ta da kossun; SendInput cagrisi
// yalniz surucu_windows.go'dadir.
//
//	typedef struct tagMOUSEINPUT {
//	  LONG dx; LONG dy; DWORD mouseData; DWORD dwFlags; DWORD time; ULONG_PTR dwExtraInfo;
//	} MOUSEINPUT;                      // amd64/arm64: 32 bayt (time'dan sonra 4 bayt dolgu)
//	typedef struct tagINPUT {
//	  DWORD type;                      // 4 bayt + 4 bayt dolgu (birlesim 8'e hizali)
//	  union { MOUSEINPUT mi; KEYBDINPUT ki; HARDWAREINPUT hi; } DUMMYUNIONNAME;
//	} INPUT;                           // amd64/arm64: 40 bayt; 386: 28 bayt
//
// Birlesimin en buyuk uyesi MOUSEINPUT'tur (KEYBDINPUT 24, HARDWAREINPUT 8
// bayt), bu yuzden yalniz fare uyesini tasiyan yapi INPUT ile ayni boyuttadir.
// Go'nun dogal hizalamasi (uintptr 8 bayt) C yerlesimini birebir verir.

// Girdi turu: yalniz fare. Klavye (INPUT_KEYBOARD = 1) ve donanim
// (INPUT_HARDWARE = 2) turleri bilerek tanimlanmamistir.
const girdiFare uint32 = 0 // INPUT_MOUSE

// MOUSEINPUT.dwFlags.
const (
	mefHareket   = 0x0001 // MOUSEEVENTF_MOVE
	mefSolBas    = 0x0002 // MOUSEEVENTF_LEFTDOWN
	mefSolBirak  = 0x0004 // MOUSEEVENTF_LEFTUP
	mefSagBas    = 0x0008 // MOUSEEVENTF_RIGHTDOWN
	mefSagBirak  = 0x0010 // MOUSEEVENTF_RIGHTUP
	mefOrtaBas   = 0x0020 // MOUSEEVENTF_MIDDLEDOWN
	mefOrtaBirak = 0x0040 // MOUSEEVENTF_MIDDLEUP
	mefTekerlek  = 0x0800 // MOUSEEVENTF_WHEEL
	mefYTekerlek = 0x1000 // MOUSEEVENTF_HWHEEL
	mefSanalMasa = 0x4000 // MOUSEEVENTF_VIRTUALDESK
	mefMutlak    = 0x8000 // MOUSEEVENTF_ABSOLUTE
)

// Imza, bizim verdigimiz her girdinin dwExtraInfo degeridir ("MAES").
// Dinleyici, bu imzayi tasimayan her fare olayini kullanicinin (gercek fare,
// dokunmatik yuzey ya da baska bir yazilim) sayar.
const Imza uintptr = 0x4D414553

// ImzaEl (0.7.11), kamera ile el kontrolunun (ajan/elkontrol; kullanicinin eli) verdigi girdinin dwExtraInfo degeridir.
// Masa penceresi yapay girdiyi yok sayar (ajan/masa kalkan), yalniz bunu gecirir. Gorevin dinleyicisi bunu kullanici
// girdisi sayar. Deger surec basina rastgeledir (verenler ve okuyanlar ayni surectedir), kaynak koddan ogrenilemez.
// Bu bir engeldir, sinir degil: ayni oturumda kendi kancasini kuran bir surec, el kontrolu kullanilirken degeri gorebilir.
var ImzaEl = rastgeleImza()

// rastgeleImza, 0 ve Imza disinda 31 bitlik bir degerdir (dwExtraInfo'yu 32 bit tasiyan yollarda da bozulmaz).
func rastgeleImza() uintptr {
	for {
		var b [4]byte
		_, _ = rand.Read(b[:]) // hata donmez (Go 1.24+: okunamazsa surec durur)
		if v := uintptr(binary.LittleEndian.Uint32(b[:]) & 0x7FFFFFFF); v != 0 && v != Imza {
			return v
		}
	}
}

func imzala(l []girdi, imza uintptr) []girdi {
	if imza == 0 {
		imza = Imza
	}
	for i := range l {
		l[i].Fare.EkBilgi = imza
	}
	return l
}

type fareGirdisi struct {
	DX, DY  int32
	Veri    uint32 // mouseData: tekerlek miktari (isaretli deger DWORD olarak)
	Bayrak  uint32
	Zaman   uint32
	EkBilgi uintptr
}

type girdi struct {
	Tur  uint32
	Fare fareGirdisi
}

func hareketGirdisi(n Nokta, e Dikdortgen) girdi {
	x, y := normalKoordinat(n, e)
	return girdi{Tur: girdiFare, Fare: fareGirdisi{DX: x, DY: y, Bayrak: mefHareket | mefMutlak | mefSanalMasa, EkBilgi: Imza}}
}

func dugmeGirdisi(d Dugme, bas bool) (girdi, error) {
	var b uint32
	switch {
	case d == Sol && bas:
		b = mefSolBas
	case d == Sol:
		b = mefSolBirak
	case d == Sag && bas:
		b = mefSagBas
	case d == Sag:
		b = mefSagBirak
	case d == Orta && bas:
		b = mefOrtaBas
	case d == Orta:
		b = mefOrtaBirak
	default:
		return girdi{}, fmt.Errorf("geçersiz düğme: %v", d)
	}
	return girdi{Tur: girdiFare, Fare: fareGirdisi{Bayrak: b, EkBilgi: Imza}}, nil
}

func tekerlekGirdileri(dy, dx int) []girdi {
	var l []girdi
	if dy != 0 {
		l = append(l, girdi{Tur: girdiFare, Fare: fareGirdisi{Veri: uint32(int32(dy)), Bayrak: mefTekerlek, EkBilgi: Imza}})
	}
	if dx != 0 {
		l = append(l, girdi{Tur: girdiFare, Fare: fareGirdisi{Veri: uint32(int32(dx)), Bayrak: mefYTekerlek, EkBilgi: Imza}})
	}
	return l
}
