package tepsi

import (
	"math"
)

// Menu ve ayrinti penceresinin yerlesimi ve cizimi. Marka
// duzeni (sunucu/pi/panel/static/index.html :root):
// Night zemin uzerinde yuzey-1, ince cizgiler, tek vurgu rengi Cyan, durum
// renkleri Emerald/Amber/hata; baslikta reaktor cekirdegi ve altinda ince
// marka spektrumu (Cyan -> Violet %45 -> Emerald). Logo yoktur. Sekiller
// tuvale burada cizilir; yazilar yaziIsi listesi olarak doner ve
// Windows'ta GDI ile (ClearType) sekillerin ustune yazilir. Olculer DIP
// (96 dpi) cinsindendir; olcek ile piksele cevrilir.

// Renkler.
var (
	pZemin   = onalti(0x05060F) // Night
	pYuzey1  = onalti(0x0A0C1A)
	pYuzey3  = onalti(0x151936)
	pMetin   = onalti(0xEEF1FB)
	pMetin2  = onalti(0x98A0B8)
	pMetin3  = onalti(0x7A829E)
	pCyan    = onalti(0x00D4FF)
	pViolet  = onalti(0x7C3AED)
	pEmerald = onalti(0x10B981)
	pAmber   = onalti(0xF59E0B)
	pHata    = onalti(0xD9777A)
	pDeepsky = onalti(0x0284C7)
	pCizgi   = karistir(pYuzey1, pMetin, 0.10)
	pCizgi2  = karistir(pYuzey1, pMetin, 0.18)
	pSoluk   = karistir(pYuzey1, pMetin3, 0.62) // devre disi secenek
	pVurguZ  = karistir(pYuzey1, pCyan, 0.12)   // uzerine gelinen secenek
	pVurguO  = karistir(pYuzey1, pCyan, 0.20)   // basili secenek
)

func tonRengi(t ton) rgb {
	switch t {
	case tonIyi:
		return pEmerald
	case tonUyari:
		return pAmber
	case tonHata:
		return pHata
	case tonVurgu:
		return pCyan
	case tonBilgi:
		return pDeepsky
	case tonNotr:
		return pMetin3
	}
	return pMetin
}

// yaziStili, yazinin yazi tipi ve boyudur (gdi_windows.go yazi tiplerini kurar).
type yaziStili int

const (
	yaziBaslik yaziStili = iota // 15 yari kalin, gosterim ailesi
	yaziAlt                     // 12
	yaziOge                     // 13 (menu secenegi)
	yaziEtiket                  // 11.5 (bilgi etiketi)
	yaziDeger                   // 12
	yaziMono                    // 11.5 es aralikli
	yaziGrup                    // 10.5 yari kalin, buyuk harf, aralikli
	yaziHap                     // 11 yari kalin
	yaziNot                     // 11
	yaziDugme                   // 12 yari kalin
	yaziStilSayisi
)

// yaziBoyu, stilin DIP boyu ve kalinligidir.
func yaziBoyu(s yaziStili) (boy float64, kalin bool) {
	switch s {
	case yaziBaslik:
		return 15, true
	case yaziAlt, yaziDeger:
		return 12, false
	case yaziMono:
		return 11.5, false
	case yaziOge:
		return 13, false
	case yaziEtiket:
		return 11.5, false
	case yaziGrup:
		return 10.5, true
	case yaziHap:
		return 11, true
	case yaziNot:
		return 11, false
	case yaziDugme:
		return 12, true
	}
	return 12, false
}

// hiza, yazinin kutudaki yatay hizasidir.
type hiza int

const (
	hizaSol hiza = iota
	hizaSag
	hizaOrta
)

// yaziIsi, tek satir yazidir: kutuda dikey ortali, sigmazsa "…" ile kisaltilir.
type yaziIsi struct {
	Metin string
	Stil  yaziStili
	Kutu  dikdortgen
	Renk  rgb
	Hiza  hiza
}

// olcucu, yazinin piksel genisligini olcer (Windows'ta GDI).
type olcucu func(metin string, s yaziStili) int

// px, DIP degerini piksele cevirir.
func px(v, olcek float64) int { return int(math.Round(v * olcek)) }

// cizgiKalinligi, bir DIP'lik cizginin piksel kalinligidir (en az 1).
func cizgiKalinligi(olcek float64) int {
	if k := int(math.Round(olcek)); k > 1 {
		return k
	}
	return 1
}

// spektrum, baslik altindaki ince marka cizgisidir.
func spektrum(t *tuval, y, g, h int) {
	t.yatayGecis(0, y, g, h, []rgb{pCyan, pViolet, pEmerald}, []float64{0, 0.45, 1}, 0.9)
}

// hap, renkli noktali kisa durum etiketidir; genisligini doner.
func hapGenisligi(metin string, olcek float64, olc olcucu) int {
	return olc(metin, yaziHap) + px(9+6+7+10, olcek)
}

func hapCiz(t *tuval, x, y, g, h int, metin string, tn ton, olcek float64) yaziIsi {
	r := tonRengi(tn)
	t.yuvarlakDikdortgen(float64(x), float64(y), float64(g), float64(h), float64(h)/2, karistir(pYuzey1, r, 0.14), 1)
	t.daire(float64(x)+9*olcek+3*olcek, float64(y)+float64(h)/2, 3*olcek, r, 1)
	return yaziIsi{Metin: metin, Stil: yaziHap, Kutu: dikdortgen{x + px(9+6+7, olcek), y, x + g - px(8, olcek), y + h}, Renk: r}
}

// ---------- Menu ----------

// Menu olculeri (DIP).
const (
	menuGenislik   = 304
	menuBasBoyu    = 64
	menuIcPay      = 6
	menuEylemBoyu  = 32
	menuBilgiBoyu  = 22
	menuDurumBoyu  = 26
	menuDevamBoyu  = 19 // sarilmis durum satirinin devami (menuSar)
	menuSarBasBoyu = 23 // sarilmis durum satirinin ilki
	menuGrupBoyu   = 26
	menuAyirBoyu   = 9
)

func ogeBoyu(o menuOgesi) float64 {
	switch o.Tur {
	case ogeEylem:
		return menuEylemBoyu
	case ogeBilgi:
		return menuBilgiBoyu
	case ogeDurum:
		switch {
		case o.Devam:
			return menuDevamBoyu
		case o.SarBas:
			return menuSarBasBoyu
		}
		return menuDurumBoyu
	case ogeGrup:
		return menuGrupBoyu
	}
	return menuAyirBoyu
}

// menuYerlesimi, her satirin piksel kutusu ve toplam boyuttur.
func menuYerlesimi(m menuModeli, olcek float64) (kutular []dikdortgen, g, y int) {
	g = px(menuGenislik, olcek)
	v := float64(menuBasBoyu + menuIcPay)
	for _, o := range m.Ogeler {
		b := ogeBoyu(o)
		kutular = append(kutular, dikdortgen{0, px(v, olcek), g, px(v+b, olcek)})
		v += b
	}
	return kutular, g, px(v+menuIcPay, olcek)
}

// menuIsabet, (x, y) noktasindaki etkin eylemin sirasidir (yoksa -1).
func menuIsabet(m menuModeli, kutular []dikdortgen, x, y int) int {
	for i, k := range kutular {
		if o := m.Ogeler[i]; o.Tur == ogeEylem && o.Etkin && k.icinde(x, y) {
			return i
		}
	}
	return -1
}

// baslikCiz, menu ve pencerenin ortak basligidir: cekirdek, "Maestro", alt
// satir, sagda durum hapi (sag siniri sagSinir). Doner: yazilar.
func baslikCiz(t *tuval, baslikMetni, alt, durum string, durumTon ton, olcek float64, sagSinir, basBoyu int, olc olcucu) []yaziIsi {
	c := px(32, olcek)
	cy := (basBoyu - c) / 2
	t.resim(taban(c), px(15, olcek), cy)
	x := px(15, olcek) + c + px(12, olcek)
	var y []yaziIsi
	hapSol := sagSinir
	if durum != "" {
		hg, hh := hapGenisligi(durum, olcek, olc), px(22, olcek)
		hapSol = sagSinir - hg
		y = append(y, hapCiz(t, hapSol, basBoyu/2-px(9.5, olcek)-hh/2, hg, hh, durum, durumTon, olcek))
	}
	orta := basBoyu / 2
	y = append(y,
		yaziIsi{Metin: baslikMetni, Stil: yaziBaslik, Kutu: dikdortgen{x, orta - px(19, olcek), hapSol - px(8, olcek), orta}, Renk: pMetin},
		yaziIsi{Metin: alt, Stil: yaziAlt, Kutu: dikdortgen{x, orta + px(1, olcek), sagSinir, orta + px(18, olcek)}, Renk: pMetin2})
	spektrum(t, basBoyu-cizgiKalinligi(olcek), t.G, cizgiKalinligi(olcek))
	return y
}

// menuCiz, menuyu tuvale cizer; vurgu uzerine gelinen (ya da klavyeyle
// secili) eylem, basili fareyle basili tutulan eylemdir (yoksa -1).
func menuCiz(t *tuval, m menuModeli, olcek float64, vurgu, basili int, olc olcucu) []yaziIsi {
	kutular, g, _ := menuYerlesimi(m, olcek)
	t.doldur(pYuzey1)
	yazilar := baslikCiz(t, m.Baslik, m.Alt, m.Durum, m.DurumTon, olcek, g-px(14, olcek), px(menuBasBoyu, olcek), olc)
	sol := px(16, olcek)
	sag := g - px(14, olcek)
	for i, o := range m.Ogeler {
		k := kutular[i]
		orta := float64(k.Ust+k.Alt) / 2
		switch o.Tur {
		case ogeAyirici:
			ck := cizgiKalinligi(olcek)
			yy := (k.Ust+k.Alt)/2 - ck/2
			for py := yy; py < yy+ck; py++ {
				for pxx := px(12, olcek); pxx < g-px(12, olcek); pxx++ {
					t.koy(pxx, py, pCizgi, 1)
				}
			}
		case ogeGrup:
			yazilar = append(yazilar, yaziIsi{Metin: o.Metin, Stil: yaziGrup, Kutu: dikdortgen{sol, k.Ust + px(8, olcek), sag, k.Alt}, Renk: pMetin3})
		case ogeBilgi:
			ds := yaziDeger
			if o.Mono {
				ds = yaziMono
			}
			yazilar = append(yazilar,
				yaziIsi{Metin: o.Metin, Stil: yaziEtiket, Kutu: dikdortgen{sol, k.Ust, sol + px(78, olcek), k.Alt}, Renk: pMetin3},
				yaziIsi{Metin: o.Deger, Stil: ds, Kutu: dikdortgen{sol + px(80, olcek), k.Ust, sag, k.Alt}, Renk: pMetin2})
		case ogeDurum:
			if o.Ton != tonYok {
				t.daire(float64(px(28, olcek)), orta, 3.5*olcek, tonRengi(o.Ton), 1)
			}
			r := pMetin2
			if o.MetinTon != tonYok {
				r = tonRengi(o.MetinTon)
			}
			yazilar = append(yazilar, yaziIsi{Metin: o.Metin, Stil: yaziDeger, Kutu: dikdortgen{px(46, olcek), k.Ust, sag, k.Alt}, Renk: r})
		case ogeEylem:
			metinR, simgeR, notR := pMetin, pMetin2, pMetin3
			if o.Ton != tonYok {
				simgeR = tonRengi(o.Ton)
			}
			zemin := pYuzey1
			if !o.Etkin {
				metinR, simgeR, notR = pSoluk, pSoluk, pSoluk
			} else if i == vurgu || i == basili {
				zemin = pVurguZ
				if i == basili {
					zemin = pVurguO
				}
				t.yuvarlakDikdortgen(float64(px(6, olcek)), float64(k.Ust)+olcek, float64(g-px(12, olcek)), float64(k.Alt-k.Ust)-2*olcek, 6*olcek, zemin, 1)
				if o.Ton == tonYok {
					simgeR = pCyan
				}
			}
			simgeCiz(t, o.Simge, float64(px(28, olcek)), orta, 16*olcek, simgeR, zemin)
			metinSag := sag
			if o.Deger != "" {
				ng := olc(o.Deger, yaziNot)
				metinSag = sag - ng - px(10, olcek)
				yazilar = append(yazilar, yaziIsi{Metin: o.Deger, Stil: yaziNot, Kutu: dikdortgen{sag - ng, k.Ust, sag, k.Alt}, Renk: notR, Hiza: hizaSag})
			}
			yazilar = append(yazilar, yaziIsi{Metin: o.Metin, Stil: yaziOge, Kutu: dikdortgen{px(46, olcek), k.Ust, metinSag, k.Alt}, Renk: metinR})
		}
	}
	return yazilar
}

// ---------- Ayrinti penceresi ----------

// Ayrinti olculeri (DIP).
const (
	aGenislik   = 400 // tek sutun (durdurma penceresi)
	aGenislikIk = 728 // iki sutun (ayrinti penceresi)
	aSutunArasi = 28
	aBasBoyu    = 64
	aYanPay     = 20
	aEtiketG    = 104
	aDegerBoyu  = 24
	aGrupBoyu   = 30
	aIzinBoyu   = 32
	aSatirBoyu  = 18
	aAltBoyu    = 56
	aKopyalaYuk = 22
)

// ayrintiHedefi, penceredeki tiklanabilir yerdir.
type ayrintiHedefi struct {
	Tur  int // hedefYok, hedefKapat (x), hedefKapatDugme, hedefKopyala
	Sira int // kopyalanacak satir
}

const (
	hedefYok = iota
	hedefKapat
	hedefKapatDugme
	hedefKopyala
)

// ayrintiYerlesimi, pencerenin piksel yerlesimidir.
type ayrintiYerlesimi struct {
	G, Y       int
	Satirlar   []dikdortgen
	Sarilmis   map[int][]string // satirMetin / satirKomut satirlari
	Kopyala    map[int]dikdortgen
	Kapat      dikdortgen // sag ustteki x
	KapatDugme dikdortgen
	Baslik     dikdortgen // surukleme alani
}

func kopyalaGenisligi(olcek float64, olc olcucu) int {
	return olc("Kopyalandı", yaziDugme) + px(10+16+6+10, olcek)
}

// ayrintiYerles, modelin yerlesimini hesaplar (yazilar olc ile olculur).
func ayrintiYerles(m ayrintiModeli, olcek float64, olc olcucu) ayrintiYerlesimi {
	iki := false
	for _, s := range m.Satirlar {
		iki = iki || s.Sutun == 1
	}
	g := px(aGenislik, olcek)
	if iki {
		g = px(aGenislikIk, olcek)
	}
	y := ayrintiYerlesimi{G: g, Sarilmis: map[int][]string{}, Kopyala: map[int]dikdortgen{}}
	bas := px(aBasBoyu, olcek)
	kb := px(28, olcek)
	y.Kapat = dikdortgen{g - px(14, olcek) - kb, bas/2 - kb/2, g - px(14, olcek), bas/2 + kb/2}
	y.Baslik = dikdortgen{0, 0, y.Kapat.Sol - px(4, olcek), bas}
	pay, ara := px(aYanPay, olcek), px(aSutunArasi, olcek)
	sutunG := g - 2*pay
	if iki {
		sutunG = (g - 2*pay - ara) / 2
	}
	sutunV := [2]int{bas + px(8, olcek), bas + px(8, olcek)}
	kg := kopyalaGenisligi(olcek, olc)
	for i, s := range m.Satirlar {
		c := 0
		if iki && s.Sutun == 1 {
			c = 1
		}
		sol := pay + c*(sutunG+ara)
		sag := sol + sutunG
		v := sutunV[c]
		var h int
		switch s.Tur {
		case satirGrup:
			h = px(aGrupBoyu, olcek)
		case satirDeger:
			h = px(aDegerBoyu, olcek)
			if s.Kopyala {
				y.Kopyala[i] = dikdortgen{sag - kg, v + (h-px(aKopyalaYuk, olcek))/2, sag, v + (h+px(aKopyalaYuk, olcek))/2}
			} else if !s.Mono {
				// uzun deger sarilir (kisaltilmaz)
				satirlar := sarmala(s.Deger, sag-sol-px(aEtiketG, olcek), func(x string) int { return olc(x, yaziDeger) })
				if len(satirlar) > 1 {
					y.Sarilmis[i] = satirlar
					h = len(satirlar)*px(aSatirBoyu, olcek) + px(aDegerBoyu-aSatirBoyu, olcek)
				}
			}
		case satirIzin:
			h = px(aIzinBoyu, olcek)
		case satirMetin:
			st := yaziDeger
			satirlar := sarmala(s.Deger, sag-sol, func(x string) int { return olc(x, st) })
			y.Sarilmis[i] = satirlar
			h = len(satirlar)*px(aSatirBoyu, olcek) + px(6, olcek)
		case satirKomut:
			ic := sag - sol - px(12+12, olcek) - kg - px(8, olcek)
			satirlar := sarmala(s.Deger, ic, func(x string) int { return olc(x, yaziMono) })
			y.Sarilmis[i] = satirlar
			h = len(satirlar)*px(aSatirBoyu, olcek) + px(20, olcek)
			if s.Kopyala {
				y.Kopyala[i] = dikdortgen{sag - px(8, olcek) - kg, v + px(6+8, olcek), sag - px(8, olcek), v + px(6+8+aKopyalaYuk, olcek)}
			}
			h += px(12, olcek) // ust ve alt bosluk
		}
		y.Satirlar = append(y.Satirlar, dikdortgen{sol, v, sag, v + h})
		sutunV[c] = v + h
	}
	v := max(sutunV[0], sutunV[1]) + px(12, olcek)
	sag := g - pay
	alt := px(aAltBoyu, olcek)
	dg := olc("Kapat", yaziDugme) + px(32, olcek)
	y.KapatDugme = dikdortgen{sag - dg, v + (alt-px(30, olcek))/2, sag, v + (alt+px(30, olcek))/2}
	y.Y = v + alt
	return y
}

// ayrintiIsabet, (x, y) noktasindaki hedeftir.
func ayrintiIsabet(y ayrintiYerlesimi, x, yy int) ayrintiHedefi {
	if y.Kapat.icinde(x, yy) {
		return ayrintiHedefi{Tur: hedefKapat}
	}
	if y.KapatDugme.icinde(x, yy) {
		return ayrintiHedefi{Tur: hedefKapatDugme}
	}
	for i, k := range y.Kopyala {
		if k.icinde(x, yy) {
			return ayrintiHedefi{Tur: hedefKopyala, Sira: i}
		}
	}
	return ayrintiHedefi{}
}

// dugmeCiz, yuvarlak kenarli kucuk dugmedir (simge istege bagli).
func dugmeCiz(t *tuval, k dikdortgen, metin string, simge menuSimgesi, vurgu bool, metinR rgb, olcek float64) yaziIsi {
	z := pYuzey3
	if vurgu {
		z = pVurguO
	}
	t.yuvarlakDikdortgen(float64(k.Sol), float64(k.Ust), float64(k.genislik()), float64(k.yukseklik()), 6*olcek, z, 1)
	x := k.Sol + px(10, olcek)
	if simge != simgeYok {
		r := pMetin2
		if vurgu {
			r = pCyan
		}
		simgeCiz(t, simge, float64(x)+7*olcek, float64(k.Ust+k.Alt)/2, 14*olcek, r, z)
		x += px(14+6, olcek)
		return yaziIsi{Metin: metin, Stil: yaziDugme, Kutu: dikdortgen{x, k.Ust, k.Sag - px(8, olcek), k.Alt}, Renk: metinR}
	}
	return yaziIsi{Metin: metin, Stil: yaziDugme, Kutu: k, Renk: metinR, Hiza: hizaOrta}
}

// ayrintiDurumu, pencerenin etkilesim durumudur.
type ayrintiDurumu struct {
	Uzerinde   ayrintiHedefi
	Kopyalandi int // "Kopyalandı" gosterilen satir (yoksa -1)
}

// ayrintiCiz, pencereyi tuvale cizer.
func ayrintiCiz(t *tuval, m ayrintiModeli, y ayrintiYerlesimi, olcek float64, d ayrintiDurumu, olc olcucu) []yaziIsi {
	t.doldur(pYuzey1)
	yazilar := baslikCiz(t, m.Baslik, m.Alt, m.Durum, m.DurumTon, olcek, y.Kapat.Sol-px(8, olcek), px(aBasBoyu, olcek), olc)
	// kapat (x)
	kr := pMetin2
	if d.Uzerinde.Tur == hedefKapat {
		t.yuvarlakDikdortgen(float64(y.Kapat.Sol), float64(y.Kapat.Ust), float64(y.Kapat.genislik()), float64(y.Kapat.yukseklik()), 6*olcek, pYuzey3, 1)
		kr = pMetin
	}
	simgeCiz(t, simgeKapat, float64(y.Kapat.Sol+y.Kapat.Sag)/2, float64(y.Kapat.Ust+y.Kapat.Alt)/2, 14*olcek, kr, pYuzey1)
	kopyala := func(i int) {
		k, ok := y.Kopyala[i]
		if !ok {
			return
		}
		metin, r := "Kopyala", pMetin2
		if d.Kopyalandi == i {
			metin, r = "Kopyalandı", pEmerald
		}
		u := d.Uzerinde.Tur == hedefKopyala && d.Uzerinde.Sira == i
		if u {
			r = pMetin
		}
		yazilar = append(yazilar, dugmeCiz(t, k, metin, simgeKopyala, u, r, olcek))
	}
	for i, s := range m.Satirlar {
		k := y.Satirlar[i]
		sol, sag := k.Sol, k.Sag
		switch s.Tur {
		case satirGrup:
			yazilar = append(yazilar, yaziIsi{Metin: s.Etiket, Stil: yaziGrup, Kutu: dikdortgen{sol, k.Ust + px(12, olcek), sag, k.Alt}, Renk: pMetin3})
		case satirDeger:
			ds, r := yaziDeger, pMetin
			if s.Mono {
				ds = yaziMono
			}
			if s.Ton != tonYok {
				r = tonRengi(s.Ton)
			}
			if s.Soluk {
				r = pMetin3
			}
			degerSag := sag
			if kk, ok := y.Kopyala[i]; ok {
				degerSag = kk.Sol - px(8, olcek)
			}
			if satirlar, ok := y.Sarilmis[i]; ok {
				u := k.Ust + px(aDegerBoyu-aSatirBoyu, olcek)/2
				yazilar = append(yazilar, yaziIsi{Metin: s.Etiket, Stil: yaziEtiket, Kutu: dikdortgen{sol, u, sol + px(aEtiketG-6, olcek), u + px(aSatirBoyu, olcek)}, Renk: pMetin3})
				for j, satir := range satirlar {
					yazilar = append(yazilar, yaziIsi{Metin: satir, Stil: ds, Kutu: dikdortgen{sol + px(aEtiketG, olcek), u + j*px(aSatirBoyu, olcek), degerSag, u + (j+1)*px(aSatirBoyu, olcek)}, Renk: r})
				}
				break
			}
			yazilar = append(yazilar,
				yaziIsi{Metin: s.Etiket, Stil: yaziEtiket, Kutu: dikdortgen{sol, k.Ust, sol + px(aEtiketG-6, olcek), k.Alt}, Renk: pMetin3},
				yaziIsi{Metin: s.Deger, Stil: ds, Kutu: dikdortgen{sol + px(aEtiketG, olcek), k.Ust, degerSag, k.Alt}, Renk: r})
			kopyala(i)
		case satirIzin:
			x := sol
			hh := px(24, olcek)
			yy := (k.Ust+k.Alt)/2 - hh/2
			for _, c := range s.Cipler {
				r := tonRengi(c.Ton)
				ag := olc(c.Ad, yaziDeger)
				dg := olc(c.Durum, yaziHap)
				cg := px(10+6+7, olcek) + ag + px(6, olcek) + dg + px(10, olcek)
				t.yuvarlakDikdortgen(float64(x), float64(yy), float64(cg), float64(hh), float64(hh)/2, karistir(pYuzey1, r, 0.12), 1)
				t.daire(float64(x)+13*olcek, float64(yy)+float64(hh)/2, 3*olcek, r, 1)
				ax := x + px(10+6+7, olcek)
				yazilar = append(yazilar,
					yaziIsi{Metin: c.Ad, Stil: yaziDeger, Kutu: dikdortgen{ax, yy, ax + ag + 1, yy + hh}, Renk: pMetin},
					yaziIsi{Metin: c.Durum, Stil: yaziHap, Kutu: dikdortgen{ax + ag + px(6, olcek), yy, ax + ag + px(6, olcek) + dg + 1, yy + hh}, Renk: r})
				x += cg + px(8, olcek)
			}
		case satirMetin:
			r := pMetin2
			if s.Ton != tonYok {
				r = tonRengi(s.Ton)
			}
			if s.Soluk {
				r = pMetin3
			}
			for j, satir := range y.Sarilmis[i] {
				u := k.Ust + px(3, olcek) + j*px(aSatirBoyu, olcek)
				yazilar = append(yazilar, yaziIsi{Metin: satir, Stil: yaziDeger, Kutu: dikdortgen{sol, u, sag, u + px(aSatirBoyu, olcek)}, Renk: r})
			}
		case satirKomut:
			ku := k.Ust + px(6, olcek)
			ka := k.Alt - px(6, olcek)
			t.yuvarlakDikdortgen(float64(sol), float64(ku), float64(sag-sol), float64(ka-ku), 8*olcek, pZemin, 1)
			t.yuvarlakCerceve(float64(sol), float64(ku), float64(sag-sol), float64(ka-ku), 8*olcek, float64(cizgiKalinligi(olcek)), pCizgi, 1)
			for j, satir := range y.Sarilmis[i] {
				u := ku + px(10, olcek) + j*px(aSatirBoyu, olcek)
				yazilar = append(yazilar, yaziIsi{Metin: satir, Stil: yaziMono, Kutu: dikdortgen{sol + px(12, olcek), u, sag - px(12, olcek), u + px(aSatirBoyu, olcek)}, Renk: pMetin})
			}
			kopyala(i)
		}
	}
	// alt serit: ince cizgi, solda sade "Ubden" imzasi (logo degil), sagda Kapat
	ck := cizgiKalinligi(olcek)
	ust := y.KapatDugme.Ust - (px(aAltBoyu, olcek)-y.KapatDugme.yukseklik())/2
	for py := ust; py < ust+ck; py++ {
		for pxx := 0; pxx < y.G; pxx++ {
			t.koy(pxx, py, pCizgi, 1)
		}
	}
	sol := px(aYanPay, olcek)
	yazilar = append(yazilar, yaziIsi{Metin: "Ubden", Stil: yaziHap, Kutu: dikdortgen{sol, y.KapatDugme.Ust, sol + px(80, olcek), y.KapatDugme.Alt}, Renk: pMetin3})
	yazilar = append(yazilar, dugmeCiz(t, y.KapatDugme, "Kapat", simgeYok, d.Uzerinde.Tur == hedefKapatDugme, pMetin, olcek))
	return yazilar
}
