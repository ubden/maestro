//go:build windows

package tepsi

import (
	"errors"
	"strings"
	"unsafe"

	"golang.org/x/sys/windows"
)

// GDI katmani: menu ve ayrinti penceresi bellekte bir DIB
// bolumune cizilir (sekiller Go'da, yazilar GDI ile ClearType), sonra
// pencereye kopyalanir. Ayni yol sinamada ekransiz kullanilir (bellek DC'si
// + PNG). Yazi tipi: marka yazi tipleri (Sora, Space Grotesk, Inter) depoda
// yalniz WOFF2 olarak var; GDI WOFF2 yukleyemez (Brotli + glyf donusumu yeni
// bagimlilik isterdi), bu yuzden Windows 11'in Segoe UI Variable ailesi,
// yoksa Segoe UI; es aralikli icin Cascadia Mono, yoksa Consolas.

var (
	gGdi32  = windows.NewLazySystemDLL("gdi32.dll")
	gUser32 = windows.NewLazySystemDLL("user32.dll")

	pCreateCompatibleDC    = gGdi32.NewProc("CreateCompatibleDC")
	pDeleteDC              = gGdi32.NewProc("DeleteDC")
	pCreateDIBSection      = gGdi32.NewProc("CreateDIBSection")
	pSelectObject          = gGdi32.NewProc("SelectObject")
	pDeleteObject          = gGdi32.NewProc("DeleteObject")
	pBitBlt                = gGdi32.NewProc("BitBlt")
	pCreateFontIndirectW   = gGdi32.NewProc("CreateFontIndirectW")
	pGetTextFaceW          = gGdi32.NewProc("GetTextFaceW")
	pGetTextExtentPoint32W = gGdi32.NewProc("GetTextExtentPoint32W")
	pSetBkMode             = gGdi32.NewProc("SetBkMode")
	pSetTextColor          = gGdi32.NewProc("SetTextColor")
	pSetTextCharacterExtra = gGdi32.NewProc("SetTextCharacterExtra")
	pGdiFlush              = gGdi32.NewProc("GdiFlush")
	pDrawTextW             = gUser32.NewProc("DrawTextW")
)

type gdiRect struct{ Sol, Ust, Sag, Alt int32 }

type logFont struct {
	Height, Width, Escapement, Orientation, Weight int32
	Italic, Underline, StrikeOut, CharSet          byte
	OutPrecision, ClipPrecision, Quality, Pitch    byte
	FaceName                                       [32]uint16
}

type bitmapBilgisi struct {
	Boyut               uint32
	Genislik, Yukseklik int32
	Duzlem, Bit         uint16
	Sikistirma, Boy     uint32
	XPPM, YPPM          int32
	Renk, Onem          uint32
	Renkler             [1]uint32
}

const (
	dtSol      = 0x0
	dtOrta     = 0x1
	dtSag      = 0x2
	dtDikOrta  = 0x4
	dtTekSatir = 0x20
	dtOnekYok  = 0x800
	dtSonUc    = 0x8000 // DT_END_ELLIPSIS
	saydam     = 1      // TRANSPARENT
	clearType  = 5      // CLEARTYPE_QUALITY
	srcCopy    = 0x00CC0020
)

// yaziAileleri, stillerin aday yazi tipi aileleridir (ilk bulunan kullanilir).
func yaziAileleri(s yaziStili) []string {
	switch s {
	case yaziBaslik:
		return []string{"Segoe UI Variable Display", "Segoe UI"}
	case yaziMono:
		return []string{"Cascadia Mono", "Consolas", "Courier New"}
	}
	return []string{"Segoe UI Variable Text", "Segoe UI"}
}

// yaziTipleri, bir olcekteki GDI yazi tipleridir.
type yaziTipleri struct {
	olcek  float64
	tipler [yaziStilSayisi]uintptr
	aile   [yaziStilSayisi]string
}

// yaziTipleriKur, olcek icin yazi tiplerini kurar (dc yalniz yuz adini
// denetlemek icindir).
func yaziTipleriKur(dc uintptr, olcek float64) *yaziTipleri {
	y := &yaziTipleri{olcek: olcek}
	for s := yaziStili(0); s < yaziStilSayisi; s++ {
		boy, kalin := yaziBoyu(s)
		agirlik := int32(400)
		if kalin {
			agirlik = 600
		}
		for _, ad := range yaziAileleri(s) {
			lf := logFont{Height: -int32(px(boy, olcek)), Weight: agirlik, CharSet: 1, Quality: clearType}
			u, _ := windows.UTF16FromString(ad)
			copy(lf.FaceName[:31], u)
			h, _, _ := pCreateFontIndirectW.Call(uintptr(unsafe.Pointer(&lf)))
			if h == 0 {
				continue
			}
			eski, _, _ := pSelectObject.Call(dc, h)
			var yuz [64]uint16
			pGetTextFaceW.Call(dc, uintptr(len(yuz)), uintptr(unsafe.Pointer(&yuz[0])))
			pSelectObject.Call(dc, eski)
			if strings.EqualFold(windows.UTF16ToString(yuz[:]), ad) {
				y.tipler[s], y.aile[s] = h, ad
				break
			}
			pDeleteObject.Call(h)
		}
		if y.tipler[s] == 0 { // hicbiri yoksa sistemin sectigi
			lf := logFont{Height: -int32(px(boy, olcek)), Weight: agirlik, CharSet: 1, Quality: clearType}
			y.tipler[s], _, _ = pCreateFontIndirectW.Call(uintptr(unsafe.Pointer(&lf)))
		}
	}
	return y
}

func (y *yaziTipleri) birak() {
	for i, h := range y.tipler {
		if h != 0 {
			pDeleteObject.Call(h)
			y.tipler[i] = 0
		}
	}
}

// aralik, buyuk harfli grup basliginin harf araligidir (0.08 em).
func (y *yaziTipleri) aralik(s yaziStili) int {
	if s != yaziGrup {
		return 0
	}
	boy, _ := yaziBoyu(s)
	return px(0.08*boy, y.olcek)
}

// olcucu, dc uzerinde olcen islevdir.
func (y *yaziTipleri) olcucu(dc uintptr) olcucu {
	return func(metin string, s yaziStili) int {
		if metin == "" {
			return 0
		}
		u, err := windows.UTF16FromString(metin)
		if err != nil {
			return 0
		}
		eski, _, _ := pSelectObject.Call(dc, y.tipler[s])
		pSetTextCharacterExtra.Call(dc, uintptr(y.aralik(s)))
		var boy [2]int32
		pGetTextExtentPoint32W.Call(dc, uintptr(unsafe.Pointer(&u[0])), uintptr(len(u)-1), uintptr(unsafe.Pointer(&boy[0])))
		pSetTextCharacterExtra.Call(dc, 0)
		pSelectObject.Call(dc, eski)
		return int(boy[0])
	}
}

// yaz, yazi islerini dc'ye cizer (sekillerden sonra).
func (y *yaziTipleri) yaz(dc uintptr, isler []yaziIsi) {
	pSetBkMode.Call(dc, saydam)
	for _, is := range isler {
		if is.Metin == "" || is.Kutu.Sag <= is.Kutu.Sol {
			continue
		}
		u, err := windows.UTF16FromString(is.Metin)
		if err != nil {
			continue
		}
		eski, _, _ := pSelectObject.Call(dc, y.tipler[is.Stil])
		pSetTextCharacterExtra.Call(dc, uintptr(y.aralik(is.Stil)))
		pSetTextColor.Call(dc, uintptr(uint32(is.Renk.R)|uint32(is.Renk.G)<<8|uint32(is.Renk.B)<<16))
		bayrak := uintptr(dtTekSatir | dtDikOrta | dtOnekYok | dtSonUc)
		switch is.Hiza {
		case hizaSag:
			bayrak |= dtSag
		case hizaOrta:
			bayrak |= dtOrta
		}
		r := gdiRect{int32(is.Kutu.Sol), int32(is.Kutu.Ust), int32(is.Kutu.Sag), int32(is.Kutu.Alt)}
		pDrawTextW.Call(dc, uintptr(unsafe.Pointer(&u[0])), uintptr(len(u)-1), uintptr(unsafe.Pointer(&r)), bayrak)
		pSetTextCharacterExtra.Call(dc, 0)
		pSelectObject.Call(dc, eski)
	}
	pGdiFlush.Call()
}

// dibTuval, bellek DC'sine secili ustten alta 32 bit DIB bolumudur; Piks
// dogrudan DIB bellegidir (GDI cizimden sonra GdiFlush gerekir).
type dibTuval struct {
	*tuval
	dc, bmp, eski uintptr
}

func yeniDibTuval(g, y int) (*dibTuval, error) {
	if g <= 0 || y <= 0 {
		return nil, errors.New("tuval boyutu geçersiz")
	}
	dc, _, _ := pCreateCompatibleDC.Call(0)
	if dc == 0 {
		return nil, errors.New("bellek DC'si kurulamadı")
	}
	bi := bitmapBilgisi{Boyut: 40, Genislik: int32(g), Yukseklik: -int32(y), Duzlem: 1, Bit: 32}
	var bitler unsafe.Pointer
	bmp, _, err := pCreateDIBSection.Call(dc, uintptr(unsafe.Pointer(&bi)), 0, uintptr(unsafe.Pointer(&bitler)), 0, 0)
	if bmp == 0 || bitler == nil {
		pDeleteDC.Call(dc)
		return nil, errors.New("DIB kurulamadı: " + err.Error())
	}
	eski, _, _ := pSelectObject.Call(dc, bmp)
	t := &tuval{G: g, Y: y, Piks: unsafe.Slice((*byte)(bitler), g*y*4)}
	return &dibTuval{tuval: t, dc: dc, bmp: bmp, eski: eski}, nil
}

func (d *dibTuval) birak() {
	if d.dc == 0 {
		return
	}
	pSelectObject.Call(d.dc, d.eski)
	pDeleteObject.Call(d.bmp)
	pDeleteDC.Call(d.dc)
	d.dc, d.tuval = 0, nil
}
