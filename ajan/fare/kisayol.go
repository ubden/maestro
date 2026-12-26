package fare

import (
	"fmt"
	"strconv"
	"strings"
)

// Kisayol, genel bir klavye kisayoludur (RegisterHotKey). Kisayol yalniz
// DINLENIR; bu paket hicbir zaman klavye girdisi gondermez.
type Kisayol struct {
	// Degistirici, MOD_ALT|MOD_CONTROL|MOD_SHIFT|MOD_WIN birlesimidir
	// (MOD_NOREPEAT kayitta eklenir).
	Degistirici uint32
	// Tus, sanal tus kodudur (VK_*).
	Tus uint32
	// Metin, normal bicimdir ("Ctrl+Alt+F12").
	Metin string
}

func (k Kisayol) String() string { return k.Metin }

// RegisterHotKey degistiricileri.
const (
	modAlt       = 0x0001
	modKontrol   = 0x0002
	modShift     = 0x0004
	modWin       = 0x0008
	modTekrarYok = 0x4000 // MOD_NOREPEAT: basili tutunca tekrar tetiklenmez
)

var adliTuslar = map[string]uint32{
	"PAUSE": 0x13, "SPACE": 0x20, "PAGEUP": 0x21, "PAGEDOWN": 0x22, "END": 0x23, "HOME": 0x24,
	"INSERT": 0x2D, "INS": 0x2D, "DELETE": 0x2E, "DEL": 0x2E,
}

// KisayolCoz, "Ctrl+Alt+F12" bicimindeki metni cozer. En az bir Ctrl, Alt
// ya da Win gerekir (yalniz Shift ile harf, yazmayi bozar). Tus: F1-F24,
// A-Z, 0-9, Pause, Space, PageUp, PageDown, Home, End, Insert, Delete.
func KisayolCoz(s string) (Kisayol, error) {
	parcalar := strings.Split(strings.TrimSpace(s), "+")
	var k Kisayol
	var tus string
	for _, p := range parcalar {
		p = strings.ToUpper(strings.TrimSpace(p))
		var m uint32
		switch p {
		case "":
			return Kisayol{}, fmt.Errorf("kısayol %q: boş parça", s)
		case "CTRL", "CONTROL", "CTL":
			m = modKontrol
		case "ALT":
			m = modAlt
		case "SHIFT":
			m = modShift
		case "WIN":
			m = modWin
		default:
			if tus != "" {
				return Kisayol{}, fmt.Errorf("kısayol %q: birden çok tuş (%s, %s)", s, tus, p)
			}
			tus = p
			continue
		}
		if k.Degistirici&m != 0 {
			return Kisayol{}, fmt.Errorf("kısayol %q: %s iki kez", s, p)
		}
		k.Degistirici |= m
	}
	if tus == "" {
		return Kisayol{}, fmt.Errorf("kısayol %q: tuş yok", s)
	}
	if k.Degistirici&(modKontrol|modAlt|modWin) == 0 {
		return Kisayol{}, fmt.Errorf("kısayol %q: en az Ctrl, Alt ya da Win gerekir", s)
	}
	vk, ad, ok := tusKodu(tus)
	if !ok {
		return Kisayol{}, fmt.Errorf("kısayol %q: bilinmeyen tuş %q (F1-F24, A-Z, 0-9, Pause, Space, PageUp, PageDown, Home, End, Insert, Delete)", s, tus)
	}
	k.Tus = vk
	var m []string
	for _, d := range []struct {
		b  uint32
		ad string
	}{{modKontrol, "Ctrl"}, {modAlt, "Alt"}, {modShift, "Shift"}, {modWin, "Win"}} {
		if k.Degistirici&d.b != 0 {
			m = append(m, d.ad)
		}
	}
	k.Metin = strings.Join(append(m, ad), "+")
	return k, nil
}

func tusKodu(t string) (uint32, string, bool) {
	if len(t) >= 2 && t[0] == 'F' {
		if n, err := strconv.Atoi(t[1:]); err == nil && n >= 1 && n <= 24 && strconv.Itoa(n) == t[1:] {
			return 0x70 + uint32(n-1), t, true // VK_F1..VK_F24
		}
	}
	if len(t) == 1 && ((t[0] >= 'A' && t[0] <= 'Z') || (t[0] >= '0' && t[0] <= '9')) {
		return uint32(t[0]), t, true
	}
	if vk, ok := adliTuslar[t]; ok {
		ad := map[string]string{"PAUSE": "Pause", "SPACE": "Space", "PAGEUP": "PageUp", "PAGEDOWN": "PageDown", "END": "End",
			"HOME": "Home", "INSERT": "Insert", "INS": "Insert", "DELETE": "Delete", "DEL": "Delete"}[t]
		return vk, ad, true
	}
	return 0, "", false
}
