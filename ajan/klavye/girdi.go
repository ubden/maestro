package klavye

import "fmt"

// Windows INPUT yapisinin klavye uyesiyle Go karsiligi (winuser.h). Bu dosya
// her sistemde derlenir ki yerlesim sinamasi Linux'ta da kossun; SendInput
// cagrisi yalniz surucu_windows.go'dadir.
//
//	typedef struct tagKEYBDINPUT {
//	  WORD wVk; WORD wScan; DWORD dwFlags; DWORD time; ULONG_PTR dwExtraInfo;
//	} KEYBDINPUT;                      // amd64/arm64: 24 bayt (time'dan sonra 4 bayt dolgu); 386: 16
//	typedef struct tagINPUT {
//	  DWORD type;                      // amd64: 4 bayt + 4 bayt dolgu (birlesim 8'e hizali)
//	  union { MOUSEINPUT mi; KEYBDINPUT ki; HARDWAREINPUT hi; } DUMMYUNIONNAME;
//	} INPUT;                           // amd64/arm64: 40 bayt; 386: 28 bayt
//
// Birlesimin en buyugu MOUSEINPUT (amd64 32, 386 24 bayt) oldugu icin
// klavye uyesinin arkasina 8 bayt dolgu konur; boylece cbSize her iki
// mimaride de INPUT'un gercek boyutudur.

// girdiKlavye, INPUT_KEYBOARD'dur. Fare (0) ve donanim (2) turleri bu pakette
// bilerek tanimlanmamistir.
const girdiKlavye uint32 = 1

type klavyeGirdisi struct {
	VK      uint16 // wVk
	Tarama  uint16 // wScan
	Bayrak  uint32 // dwFlags
	Zaman   uint32 // time
	EkBilgi uintptr
}

type girdi struct {
	Tur    uint32
	Klavye klavyeGirdisi
	_      [8]byte // birlesimin MOUSEINPUT boyutuna dolgu
}

// girdiler, olaylari INPUT dizisine cevirir; her biri bizim imzamizi tasir.
func girdiler(l []Olay) ([]girdi, error) {
	out := make([]girdi, 0, len(l))
	for _, o := range l {
		if o.Bayrak&^(BayrakGenis|BayrakBirak|BayrakUnicode) != 0 {
			return nil, fmt.Errorf("bilinmeyen tuş bayrağı %#x", o.Bayrak)
		}
		if o.Bayrak&BayrakUnicode != 0 && (o.VK != 0 || o.Bayrak&BayrakGenis != 0) {
			return nil, fmt.Errorf("Unicode olayı sanal tuş ya da genişletilmiş bayrak taşıyamaz: %v", o)
		}
		if o.Bayrak&BayrakUnicode == 0 && o.VK == 0 {
			return nil, fmt.Errorf("sanal tuşsuz olay: %v", o)
		}
		out = append(out, girdi{Tur: girdiKlavye, Klavye: klavyeGirdisi{VK: o.VK, Tarama: o.Tarama, Bayrak: o.Bayrak, EkBilgi: Imza}})
	}
	return out, nil
}
