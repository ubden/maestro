package tepsi

import (
	"bytes"
	"encoding/binary"
	"math"
	"strings"
	"testing"
)

func TestIkonBicimi(t *testing.T) {
	for ad, ikon := range map[string][]byte{"bagli": IkonBagli, "bagli degil": IkonBagliDegil} {
		var bas [3]uint16
		if err := binary.Read(bytes.NewReader(ikon), binary.LittleEndian, &bas); err != nil {
			t.Fatal(err)
		}
		if bas[0] != 0 || bas[1] != 1 || int(bas[2]) != len(ikonBoyutlari) {
			t.Fatalf("%s: ICO basligi yanlis: %v", ad, bas)
		}
		for i, n := range ikonBoyutlari {
			g := ikon[6+16*i:]
			boy := binary.LittleEndian.Uint32(g[8:])
			konum := binary.LittleEndian.Uint32(g[12:])
			if int(g[0]) != n || int(g[1]) != n || binary.LittleEndian.Uint16(g[6:]) != 32 {
				t.Fatalf("%s: %d. girdi yanlis", ad, i)
			}
			if int(konum+boy) > len(ikon) {
				t.Fatalf("%s: %d. goruntu dosya disinda", ad, i)
			}
			dib := ikon[konum : konum+boy]
			if binary.LittleEndian.Uint32(dib[0:]) != 40 || int32(binary.LittleEndian.Uint32(dib[4:])) != int32(n) || int32(binary.LittleEndian.Uint32(dib[8:])) != int32(2*n) {
				t.Fatalf("%s: %d px DIB basligi yanlis", ad, n)
			}
			maske := ((n + 31) / 32) * 4 * n
			if int(boy) != 40+n*n*4+maske {
				t.Fatalf("%s: %d px boyut %d", ad, n, boy)
			}
			// Kose saydam, orta opak.
			piks := dib[40:]
			if piks[3] != 0 {
				t.Fatalf("%s: kose saydam olmali", ad)
			}
			orta := ((n/2)*n + n/2) * 4
			if piks[orta+3] != 0xFF {
				t.Fatalf("%s: orta opak olmali (%d)", ad, piks[orta+3])
			}
		}
	}
	if bytes.Equal(IkonBagli, IkonBagliDegil) {
		t.Fatal("iki durumun simgesi farkli olmali")
	}
}

// TestMasaIkonlari (Asama 7.5): isaretli simgeler
// gecerli ICO, birbirinden ve isaretsizden farkli. Sag alt baglanti (Emerald
// / Amber), sag ust masa (mikrofon kirmizi, pencere ortasi beyaz, duraklat
// gri), sol ust kamera (Cyan).
func TestMasaIkonlari(t *testing.T) {
	goruldu := map[string]bool{}
	for _, bagli := range []bool{true, false} {
		for _, i := range []Isaret{IsaretYok, IsaretMikrofon, IsaretPencere, IsaretDuraklat, IsaretKamera} {
			ikon := Ikon(bagli, i)
			var bas [3]uint16
			if err := binary.Read(bytes.NewReader(ikon), binary.LittleEndian, &bas); err != nil || bas[1] != 1 || int(bas[2]) != len(ikonBoyutlari) {
				t.Fatalf("%v/%v: ICO basligi %v %v", bagli, i, bas, err)
			}
			if goruldu[string(ikon)] {
				t.Fatalf("%v/%v: simge baska bir durumla ayni", bagli, i)
			}
			goruldu[string(ikon)] = true
			if !bytes.Equal(Ikon(bagli, i), ikon) {
				t.Fatal("simge onbellekten ayni donmeli")
			}
		}
	}
	n := 32
	renk := func(bagli bool, i Isaret, x, y float64) (b, g, r byte) {
		p := goruntu(n, bagli, i)
		k := (int(y*float64(n))*n + int(x*float64(n))) * 4
		return p[k], p[k+1], p[k+2]
	}
	// sag alt: baglanti
	if b, g, r := renk(true, IsaretYok, 0.76, 0.76); g < 150 || r > 60 || b < 90 {
		t.Errorf("bagli noktasi Emerald olmali: %d %d %d", r, g, b)
	}
	if b, g, r := renk(false, IsaretYok, 0.76, 0.76); r < 200 || g < 120 || b > 60 {
		t.Errorf("bagli degil noktasi Amber olmali: %d %d %d", r, g, b)
	}
	// sag ust: mikrofon (gizlilik: her zaman kirmizi), pencere (ortasi beyaz), duraklat (gri)
	if b, g, r := renk(true, IsaretMikrofon, 0.76, 0.24); r < 190 || g > 150 || b > 150 || r-g < 60 {
		t.Errorf("mikrofon noktasi kirmizi olmali: %d %d %d", r, g, b)
	}
	if b, g, r := renk(true, IsaretPencere, 0.79, 0.21); r < 230 || g < 230 || b < 230 {
		t.Errorf("pencere noktasinin ortasi beyaz olmali: %d %d %d", r, g, b)
	}
	if b, g, r := renk(true, IsaretDuraklat, 0.76, 0.24); r < 120 || r > 200 || b < r || int(b)-int(g) > 40 {
		t.Errorf("duraklat noktasi gri olmali: %d %d %d", r, g, b)
	}
	// sol ust: kamera Cyan; sag ustteki pencere isareti kalir
	if b, g, r := renk(true, IsaretKamera, 0.24, 0.24); b < 200 || g < 150 || r > 80 {
		t.Errorf("kamera noktasi Cyan olmali: %d %d %d", r, g, b)
	}
	if b, g, r := renk(true, IsaretKamera, 0.79, 0.21); r < 230 || g < 230 || b < 230 {
		t.Errorf("kamera isaretinde pencere noktasi (ortasi beyaz) kalmali: %d %d %d", r, g, b)
	}
	if b1, _, r1 := renk(true, IsaretPencere, 0.24, 0.24); b1 > 200 && r1 < 80 {
		t.Error("pencere isaretinde sol ust Cyan olmamali")
	}
	// simgenin ortasi reaktor cekirdegidir (noktalar ortaya girmez)
	if !bytes.Equal(goruntu(n, true, IsaretYok)[((n/2)*n+n/2)*4:((n/2)*n+n/2)*4+4], goruntu(n, false, IsaretKamera)[((n/2)*n+n/2)*4:((n/2)*n+n/2)*4+4]) {
		t.Error("simgenin ortasi duruma gore degismemeli")
	}
}

func TestMasaMetinleri(t *testing.T) {
	if masaIsareti(nil) != IsaretYok || masaIsareti(&MasaGosterim{Mikrofon: true}) != IsaretMikrofon ||
		masaIsareti(&MasaGosterim{Mikrofon: true, Pencere: true}) != IsaretPencere || masaIsareti(&MasaGosterim{Duraklatildi: true}) != IsaretDuraklat {
		t.Fatal("isaret secimi")
	}
	// Gizlilik: mikrofon kullanilirken duraklatilmis olsa da kirmizi.
	if masaIsareti(&MasaGosterim{Mikrofon: true, Duraklatildi: true}) != IsaretMikrofon {
		t.Fatal("mikrofon her zaman gorunmeli")
	}
	d, k := masaMetinleri(&MasaGosterim{Aciklama: "çift alkış dinleniyor", Mikrofon: true})
	if d != "● Masa: çift alkış dinleniyor" || k != "Dinlemeyi duraklat" {
		t.Fatalf("metinler: %q %q", d, k)
	}
	if _, k := masaMetinleri(&MasaGosterim{Duraklatildi: true}); k != "Dinlemeyi sürdür" {
		t.Fatalf("surdur: %q", k)
	}
	if masaIpucu(&MasaGosterim{Pencere: true, Mikrofon: true}) != "masa penceresi açık" || masaIpucu(&MasaGosterim{Mikrofon: true}) != "mikrofon dinleniyor (çift alkış)" {
		t.Fatal("ipucu")
	}
	// Asama 8.3: kamera acikken isaret, ipucu ve durum satiri gorunur.
	g := &MasaGosterim{Aciklama: "masa penceresi açık", Mikrofon: true, Pencere: true, Kamera: true, KameraVar: true}
	if masaIsareti(g) != IsaretKamera || masaIpucu(g) != "KAMERA AÇIK (el kontrolü)" {
		t.Fatalf("kamera isareti/ipucu: %v %q", masaIsareti(g), masaIpucu(g))
	}
	if d, _ := masaMetinleri(g); d != "◉ KAMERA · ● Masa: masa penceresi açık" {
		t.Fatalf("kamera durum satiri: %q", d)
	}
	if m := masaKameraMetni(&MasaGosterim{}); m != "yok (bu ajanda kamera ile kontrol yok)" {
		t.Fatalf("kamera yok metni: %q", m)
	}
	if m := masaKameraMetni(g); !strings.Contains(m, "Kamerayı kapat") {
		t.Fatalf("kamera açık metni menüdeki kapatmayı anmalı: %q", m)
	}
	if m := masaKameraMetni(&MasaGosterim{KameraVar: true}); m == masaKameraMetni(g) {
		t.Fatal("kamera acik/kapali metni ayni olmamali")
	}
}

// TestReaktorCekirdegi: her boyutta ortada parlak
// (beyaza yakin Cyan) cekirdek, eksenlerde Cyan dis halka, kosegenlerde
// halka boslugu (durum noktalarinin yeri), halkanin disinda koyu disk.
func TestReaktorCekirdegi(t *testing.T) {
	for _, n := range ikonBoyutlari {
		p := goruntu(n, true, IsaretYok)
		at := func(x, y int) (r, g, b, a int) {
			i := (y*n + x) * 4
			return int(p[i+2]), int(p[i+1]), int(p[i]), int(p[i+3])
		}
		o := cekirdekOlculeri(n)
		// cekirdek: ortadaki dort pikselden biri parlak
		r, g, b, a := at(n/2, n/2)
		if a != 255 || b < 230 || g < 200 || r < 120 {
			t.Errorf("%d px: cekirdek parlak olmali: %d %d %d %d", n, r, g, b, a)
		}
		// dis halka: ust eksende (halkanin piksel satiri) Cyan
		y := int(float64(n)/2 - o.halkaR)
		if r, g, b, _ := at(n/2, y); b < 200 || g < 150 || r > 90 {
			t.Errorf("%d px: dis halka (ust eksen, y=%d) Cyan olmali: %d %d %d", n, y, r, g, b)
		}
		// sol eksen de
		if r, g, b, _ := at(y, n/2); b < 200 || g < 150 || r > 90 {
			t.Errorf("%d px: dis halka (sol eksen) Cyan olmali: %d %d %d", n, r, g, b)
		}
		// sol ust kosegen: bosluk (nokta yokken Cyan degil)
		k := float64(n)/2 - o.halkaR/math.Sqrt2
		if r, g, b, _ := at(int(k), int(k)); b > 200 && g > 150 && r < 90 {
			t.Errorf("%d px: sol ust kosegende halka boslugu olmali: %d %d %d", n, r, g, b)
		}
		// halka ile cekirdek arasi koyu (okunurluk): eksende cekirdekten halkaya giderken en koyu nokta karanlik
		enKoyu := 255
		for yy := y + int(o.halkaK) + 1; yy < n/2-int(o.cekR)-1; yy++ {
			r, g, b, _ := at(n/2, yy)
			if v := (r + g + b) / 3; v < enKoyu {
				enKoyu = v
			}
		}
		if enKoyu > 110 {
			t.Errorf("%d px: halka ile cekirdek arasi koyu olmali (en koyu %d)", n, enKoyu)
		}
	}
}
