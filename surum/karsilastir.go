package surum

import (
	"strconv"
	"strings"
)

// GelistirmeOneki, gelistirme (sinama) surumlerinin onekidir: "0.0.0-a" gibi
// surumler gelistirme sayilir.
const GelistirmeOneki = "0.0.0-"

// Gelistirme, surumun gelistirme surumu olup olmadigini soyler: etiketsiz
// derleme ("gelistirme") ya da "0.0.0-" ile baslayan surum. Gelistirme
// anahtarina yalniz bu surumler guvenir; yayin derlemesi asla.
func Gelistirme(s string) bool {
	return s == "gelistirme" || strings.HasPrefix(s, GelistirmeOneki)
}

// anlam, "MAJOR.MINOR.PATCH[-onsurum]" bicimli surumun parcalaridir.
type anlam struct {
	sayilar [3]uint64
	on      []string // on surum tanimlayicilari ("-" sonrasi, "." ile ayrilmis)
}

// ayristir, anlamsal surumu cozer. "v" oneki ve "+derleme" eki kabul edilir
// (derleme eki karsilastirmaya girmez).
func ayristir(s string) (anlam, bool) {
	var a anlam
	s = strings.TrimPrefix(strings.TrimSpace(s), "v")
	if i := strings.IndexByte(s, '+'); i >= 0 {
		s = s[:i]
	}
	cekirdek, on, varOn := strings.Cut(s, "-")
	parcalar := strings.Split(cekirdek, ".")
	if len(parcalar) != 3 {
		return a, false
	}
	for i, p := range parcalar {
		if p == "" || (len(p) > 1 && p[0] == '0') {
			return a, false
		}
		n, err := strconv.ParseUint(p, 10, 64)
		if err != nil {
			return a, false
		}
		a.sayilar[i] = n
	}
	if varOn {
		if on == "" {
			return a, false
		}
		for _, t := range strings.Split(on, ".") {
			if t == "" {
				return a, false
			}
			for _, r := range t {
				if !(r >= '0' && r <= '9' || r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r == '-') {
					return a, false
				}
			}
			a.on = append(a.on, t)
		}
	}
	return a, true
}

// Gecerli, surumun anlamsal surum (MAJOR.MINOR.PATCH[-onsurum]) olup olmadigini soyler.
func Gecerli(s string) bool {
	_, ok := ayristir(s)
	return ok
}

// Karsilastir, iki anlamsal surumu karsilastirir: a < b ise -1, esitse 0,
// a > b ise 1. Ikisinden biri anlamsal surum degilse (ornegin "gelistirme")
// ok false doner. On surum kurallari semver 2.0.0'dir (1.0.0-a < 1.0.0).
func Karsilastir(a, b string) (int, bool) {
	x, ok1 := ayristir(a)
	y, ok2 := ayristir(b)
	if !ok1 || !ok2 {
		return 0, false
	}
	for i := 0; i < 3; i++ {
		if x.sayilar[i] != y.sayilar[i] {
			if x.sayilar[i] < y.sayilar[i] {
				return -1, true
			}
			return 1, true
		}
	}
	switch {
	case len(x.on) == 0 && len(y.on) == 0:
		return 0, true
	case len(x.on) == 0:
		return 1, true
	case len(y.on) == 0:
		return -1, true
	}
	for i := 0; i < len(x.on) && i < len(y.on); i++ {
		if c := onKarsilastir(x.on[i], y.on[i]); c != 0 {
			return c, true
		}
	}
	switch {
	case len(x.on) < len(y.on):
		return -1, true
	case len(x.on) > len(y.on):
		return 1, true
	}
	return 0, true
}

// onKarsilastir, tek on surum tanimlayicisini karsilastirir: sayisal olanlar
// sayi olarak, digerleri ASCII sirasiyla; sayisal olan her zaman kucuktur.
func onKarsilastir(a, b string) int {
	na, ea := strconv.ParseUint(a, 10, 64)
	nb, eb := strconv.ParseUint(b, 10, 64)
	switch {
	case ea == nil && eb == nil:
		switch {
		case na < nb:
			return -1
		case na > nb:
			return 1
		}
		return 0
	case ea == nil:
		return -1
	case eb == nil:
		return 1
	}
	return strings.Compare(a, b)
}
