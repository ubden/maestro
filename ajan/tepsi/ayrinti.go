package tepsi

import (
	"fmt"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// Ayrinti ve durdurma pencereleri: eski MessageBox kutularinin
// yerine koyu, markali kucuk pencere. Icerik burada saf islevle uretilir
// (her sistemde sinanir); cizim ciz.go, pencere arayuz_windows.go.

// satirTuru, ayrinti penceresinin satir turudur.
type satirTuru int

const (
	satirGrup  satirTuru = iota // buyuk harfli kucuk baslik
	satirDeger                  // etiket + deger (deger tek satir, gerekirse kisaltilir)
	satirIzin                   // izin cipleri
	satirMetin                  // tam genislikte metin (sarilir)
	satirKomut                  // es aralikli komut kutusu (sarilir) + kopyala
)

// izinCipi, tek izin ve durumudur.
type izinCipi struct {
	Ad, Durum string
	Ton       ton
}

// ayrintiSatiri, pencerenin tek satiridir.
type ayrintiSatiri struct {
	Tur           satirTuru
	Etiket, Deger string
	Ton           ton // degerin rengi (tonYok: olagan metin)
	Mono          bool
	Kopyala       bool // degerin yaninda "Kopyala" (deger panoya)
	Soluk         bool
	Cipler        []izinCipi
	// Sutun, iki sutunlu ayrinti penceresinde satirin sutunudur (0 sol, 1 sag).
	Sutun int
}

// ayrintiModeli, pencerenin tamamidir.
type ayrintiModeli struct {
	Baslik, Alt string
	Durum       string // baslik hapi
	DurumTon    ton
	Satirlar    []ayrintiSatiri
}

func deger(etiket, deger string) ayrintiSatiri {
	return ayrintiSatiri{Tur: satirDeger, Etiket: etiket, Deger: deger}
}

// izinCipleri, merkezin izinleridir (konsoldaki adlarla: Konusma = masa).
func izinCipleri(iz *protokol.AjanIzinleri) []izinCipi {
	durum := func(v bool) (string, ton) {
		if iz == nil {
			return "bilinmiyor", tonNotr
		}
		if v {
			return "açık", tonIyi
		}
		return "kapalı", tonHata
	}
	var c []izinCipi
	for _, x := range []struct {
		ad string
		v  bool
	}{{"Konuşma", iz != nil && iz.Masa}, {"Dinleme", iz != nil && iz.DinlemeEtkin()}, {"El", iz != nil && iz.El}} {
		d, t := durum(x.v)
		c = append(c, izinCipi{Ad: x.ad, Durum: d, Ton: t})
	}
	return c
}

// sonGorulme, ajanin Maestro'ya bagli en son goruldugu andir.
func sonGorulme(d durumOzeti) string {
	if d.bagli() {
		return "şimdi (bağlı)"
	}
	if d.SonBagli.IsZero() {
		return "-"
	}
	return zaman(d.SonBagli)
}

// ayrintiKur, ayrinti penceresinin icerigidir (saf).
func ayrintiKur(d durumOzeti) ayrintiModeli {
	s := metinler(d.Ayar, d.Son)
	m := ayrintiModeli{Baslik: "Maestro", Alt: "Ayrıntı"}
	m.Durum, m.DurumTon = kisaDurum(d.Son)
	ekle := func(r ...ayrintiSatiri) { m.Satirlar = append(m.Satirlar, r...) }
	durumSatiri := deger("Durum", s.durum)
	durumSatiri.Ton = m.DurumTon
	ad := "-"
	if d.Son.Durum != nil && d.Son.Durum.Ad != "" {
		ad = d.Son.Durum.Ad
		m.Alt = "Ayrıntı · " + ad
	}
	kimlik := sonrasi(s.kimlik, "Ajan kimliği: ")
	k := deger("Kimlik", kimlik)
	k.Mono, k.Kopyala = true, kimlik != "-"
	merkez := "-"
	if d.Son.Durum != nil && d.Son.Durum.Merkez != "" {
		merkez = d.Son.Durum.Merkez
	}
	ekle(ayrintiSatiri{Tur: satirGrup, Etiket: "AJAN"}, durumSatiri, deger("Ad", ad), k,
		deger("Sürüm", sonrasi(s.surum, "Sürüm: ")), deger("Son görülme", sonGorulme(d)),
		deger("Merkez", merkez))
	if d.Son.Servis && d.Son.Durum != nil {
		for _, o := range d.Son.Durum.Oturumlar {
			if o.Yardimci {
				k := "açık"
				if o.Kilitli {
					k = "kilitli"
				}
				ekle(deger(fmt.Sprintf("Oturum %d", o.Kimlik), o.Kullanici+" · "+k))
			}
		}
	}
	ekle(deger("Son görev", sonrasi(s.son, "Son görev: ")))
	if d.Son.Durum != nil && d.Son.Durum.Onplan {
		ekle(ayrintiSatiri{Tur: satirMetin, Deger: "Önplan (geliştirme) kipi", Soluk: true})
	}
	if d.kodGecerli() {
		kd := d.Son.Durum.Kod
		r := deger("Kod", fmt.Sprintf("Geçerli %s kodu var (bitiş %s)", islemAdi(kd.Islem), zaman(kd.Bitis)))
		r.Ton = tonUyari
		ekle(ayrintiSatiri{Tur: satirGrup, Etiket: "DURDURMA"}, r)
	}
	// sag sutun: izinler, masa, kullanim
	sag := len(m.Satirlar)
	ekle(ayrintiSatiri{Tur: satirGrup, Etiket: "İZİNLER"}, ayrintiSatiri{Tur: satirIzin, Cipler: izinCipleri(izinler(d))},
		ayrintiSatiri{Tur: satirMetin, Deger: "Merkezden yönetilir; tepsi yalnız daraltabilir.", Soluk: true})
	if g := d.Masa; g != nil {
		durum, _ := masaMetinleri(g)
		durum = strings.TrimPrefix(strings.TrimPrefix(strings.TrimPrefix(durum, "◉ KAMERA · "), "● "), "Masa: ")
		mik := deger("Mikrofon", evetHayir(g.Mikrofon))
		if g.Mikrofon {
			mik.Ton = tonHata
		}
		kam := deger("Kamera", masaKameraMetni(g))
		if g.Kamera {
			kam.Ton = tonVurgu
		}
		du := deger("Durum", durum)
		if g.MikSessiz {
			du.Ton = tonUyari
			if !g.Pencere {
				du.Deger = "mikrofon ses vermiyor" // aygit adi altindaki uyari satirinda
			}
		}
		ekle(ayrintiSatiri{Tur: satirGrup, Etiket: "MASA"}, du)
		if g.MikSessiz {
			ekle(ayrintiSatiri{Tur: satirMetin, Deger: mikSessizMetni(g.MikAygit), Ton: tonUyari})
		}
		// Mikrofon: kullanilan aygit, konsolun secimi, son olculen
		// gurultu tabani. Secim yalniz konsoldan yapilir.
		secim := deger("Seçim", mikrofonSecimMetni(g))
		if g.MikYedek {
			secim.Ton = tonUyari
		}
		taban := deger("Taban", "-")
		if g.MikTabanVar {
			taban.Deger = fmt.Sprintf("%d dBFS (son ölçülen saniye)", g.MikTaban)
			if g.MikSessiz {
				taban.Ton = tonUyari
			}
		}
		ekle(mik, deger("Aygıt", mikrofonMetni(g)), secim, taban, deger("Pencere", acikKapali(g.Pencere)), kam)
	}
	if d.Ayar.Kullanim != nil {
		du, ek := kullanimMetinleri(d.Kullanim)
		r := deger("Durum", strings.TrimPrefix(du, "● "))
		if d.Kullanim != nil && d.Kullanim.Kullaniyor {
			r.Ton = tonUyari
		}
		ekle(ayrintiSatiri{Tur: satirGrup, Etiket: "KULLANIM"}, r, deger("Ekran", strings.TrimPrefix(ek, "Son ekran görüntüsü: ")),
			ayrintiSatiri{Tur: satirMetin, Deger: "Canlı ekran yayını yoktur; her görüntü tek kare, istek üzerine alınır.", Soluk: true})
	}
	for i := sag; i < len(m.Satirlar); i++ {
		m.Satirlar[i].Sutun = 1
	}
	return m
}

// durdurKur, "Durdur…" penceresinin icerigidir: gecerli kod varken
// yonetici komut isteminde calistirilacak komut. Kodun kendisi gosterilmez
// (Maestro verir); pencere bir sey durdurmaz.
func durdurKur(d durumOzeti) ayrintiModeli {
	m := ayrintiModeli{Baslik: "Maestro", Alt: "Durdurma", Durum: "Kod yok", DurumTon: tonNotr}
	if !d.kodGecerli() {
		m.Satirlar = []ayrintiSatiri{{Tur: satirMetin, Deger: "Bu cihaz için geçerli bir durdurma ya da kaldırma kodu yok (süresi doldu ya da kullanıldı)."}}
		return m
	}
	k := d.Son.Durum.Kod
	exe := d.Ayar.Exe
	if exe == "" {
		exe = "maestro-ajan-istemci.exe"
	}
	m.Durum, m.DurumTon = "Kod geçerli", tonUyari
	if k.Islem == protokol.IslemKaldir {
		m.Alt = "Kaldırma"
	}
	m.Satirlar = []ayrintiSatiri{
		{Tur: satirMetin, Deger: fmt.Sprintf("Bu cihaz için geçerli bir %s kodu var (bitiş %s).", islemAdi(k.Islem), zaman(k.Bitis))},
		{Tur: satirMetin, Deger: "Yönetici olarak açılmış bir komut isteminde çalıştırın:"},
		{Tur: satirKomut, Deger: fmt.Sprintf("\"%s\" durdur --kod <KOD>", exe), Mono: true, Kopyala: true},
	}
	if k.Islem == protokol.IslemKaldir {
		m.Satirlar = append(m.Satirlar, ayrintiSatiri{Tur: satirKomut, Deger: fmt.Sprintf("\"%s\" kaldir --kod <KOD>", exe), Mono: true, Kopyala: true})
	}
	m.Satirlar = append(m.Satirlar, ayrintiSatiri{Tur: satirMetin, Deger: "Kodu Maestro verir (maestro-ajan durdurma-kodu <ajan>); burada gösterilmez.", Soluk: true})
	return m
}

// sarmala, metni genislige (olc ile olculur) sigacak satirlara boler:
// once bosluklardan, sigmayan tek sozcugu harf harf.
func sarmala(metin string, genislik int, olc func(string) int) []string {
	var satirlar []string
	for _, paragraf := range strings.Split(metin, "\n") {
		satir := ""
		for _, s := range strings.Fields(paragraf) {
			aday := s
			if satir != "" {
				aday = satir + " " + s
			}
			if olc(aday) <= genislik {
				satir = aday
				continue
			}
			if satir != "" {
				satirlar = append(satirlar, satir)
				satir = ""
			}
			// sozcuk tek basina sigmiyorsa bol: sigan en uzun parcada yol
			// ayiricisindan (\ / - _ .) sonra, yoksa harf harf
			for olc(s) > genislik {
				r := []rune(s)
				n := len(r) - 1
				for n > 1 && olc(string(r[:n])) > genislik {
					n--
				}
				for j := n; j > n/2; j-- {
					if strings.ContainsRune(`\/-_.`, r[j-1]) {
						n = j
						break
					}
				}
				satirlar = append(satirlar, string(r[:n]))
				s = string(r[n:])
			}
			satir = s
		}
		if satir != "" || len(satirlar) == 0 {
			satirlar = append(satirlar, satir)
		}
	}
	return satirlar
}
