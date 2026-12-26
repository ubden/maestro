package oge

import (
	"strings"
	"sync"

	"github.com/ubden/maestro/protokol"
)

// enCokKayit, numarasi hatirlanan en cok oge sayisidir.
const enCokKayit = 20000

// Kayit, numarali bir ogenin nerede oldugu ve okundugundaki halidir.
type Kayit struct {
	Tutamac, Anahtar string
	Tur              int32
	Ad, Otomasyon    string
	Parola, Korunan  bool
}

// Depo, ogelere numara verir. Ayni oge (pencere + RuntimeId) yeniden
// okununca ayni numarayi alir; boylece eski bir listedeki numara baska bir
// ogeyi gostermez. Numaralar yeniden baslayan ajanda baska yerden baslasin
// diye baslangic cagirandan gelir.
type Depo struct {
	mu      sync.Mutex
	sonraki int
	no      map[string]int
	kayit   map[int]Kayit
	enEski  int
}

// YeniDepo, ilk numarasi bas olan bos depodur.
func YeniDepo(bas int) *Depo {
	bas = max(bas, 1)
	return &Depo{sonraki: bas, enEski: bas, no: map[string]int{}, kayit: map[int]Kayit{}}
}

func depoAnahtari(t, a string) string { return t + "|" + a }

// Numarala, ogelerin numaralarini (ayni sirayla) verir ve son hallerini saklar.
func (d *Depo) Numarala(l []Ham) []int {
	d.mu.Lock()
	defer d.mu.Unlock()
	n := make([]int, len(l))
	for i, h := range l {
		a := depoAnahtari(h.Tutamac, h.Anahtar)
		no, var_ := d.no[a]
		if !var_ {
			no = d.sonraki
			d.sonraki++
			d.no[a] = no
		}
		d.kayit[no] = Kayit{Tutamac: h.Tutamac, Anahtar: h.Anahtar, Tur: h.Tur, Ad: h.Ad, Otomasyon: h.Otomasyon, Parola: h.Parola, Korunan: h.Korunan}
		n[i] = no
	}
	for len(d.kayit) > enCokKayit {
		if k, var_ := d.kayit[d.enEski]; var_ {
			delete(d.kayit, d.enEski)
			delete(d.no, depoAnahtari(k.Tutamac, k.Anahtar))
		}
		d.enEski++
	}
	return n
}

// Al, numaranin kaydidir.
func (d *Depo) Al(no int) (Kayit, bool) {
	d.mu.Lock()
	defer d.mu.Unlock()
	k, var_ := d.kayit[no]
	return k, var_
}

// Durumlar, listede gosterilen durum sozleridir.
func Durumlar(h Ham) []string {
	var l []string
	ekle := func(kosul bool, s string) {
		if kosul {
			l = append(l, s)
		}
	}
	ekle(h.Odakta, "odakta")
	ekle(!h.Etkin, "etkin değil")
	ekle(h.Parola, "parola (değeri okunmaz)")
	ekle(h.Isaretli && h.IsaretDurumu == IsaretVar, "işaretli")
	ekle(h.Isaretli && h.IsaretDurumu == IsaretYok && h.Tur != TurDugme, "işaretsiz")
	ekle(h.Secilir && h.Secili, "seçili")
	ekle(h.Acilir && h.AcilirDurumu == AcilirAcik, "açık")
	ekle(h.Acilir && h.AcilirDurumu == AcilirKapali, "kapalı")
	ekle(h.Degerli && h.SaltOkunur && (h.Tur == TurAlan || h.Tur == TurAcilirKutu), "salt okunur")
	ekle(h.EkranDisi, "ekran dışında")
	return l
}

// Protokole, numarali ogenin iletilen bicimidir. hedef, asil pencerenin
// tutamacidir.
func Protokole(no int, h Ham, hedef string) protokol.Oge {
	o := protokol.Oge{No: no, Rol: Rol(h.Tur), Ad: h.Ad, Deger: h.Deger, Durum: Durumlar(h), Islemler: Islemler(h), Bolge: h.Bolge}
	if strings.TrimSpace(h.Ad) == "" {
		o.Kimlik = Kirp(h.Otomasyon, 60)
	}
	if h.Tutamac != hedef {
		o.Pencere = h.Tutamac
	}
	return o
}

// Sec, listelenecek ogelerin sirasini verir: once Listelenir ve aranan sozle
// suzulur; enCok'u asarsa is yaptirilabilenler korunur, duz metinler sondan
// atilir. toplam, kesilmeden onceki sayidir.
func Sec(l []Ham, ara string, ekranDisi bool, enCok int) (sira []int, toplam int) {
	aranan := Katla(ara)
	isli := 0
	for i, h := range l {
		if !Listelenir(h, ekranDisi) {
			continue
		}
		if aranan != "" && !strings.Contains(Katla(h.Ad), aranan) && !strings.Contains(Katla(h.Deger), aranan) &&
			!strings.Contains(Katla(h.Otomasyon), aranan) && Katla(Rol(h.Tur)) != aranan {
			continue
		}
		sira = append(sira, i)
		if IsYapilir(h) {
			isli++
		}
	}
	toplam = len(sira)
	if enCok <= 0 || toplam <= enCok {
		return sira, toplam
	}
	metin := max(enCok-isli, 0)
	kalan := sira[:0:0]
	for _, i := range sira {
		if len(kalan) >= enCok {
			break
		}
		if !IsYapilir(l[i]) {
			if metin == 0 {
				continue
			}
			metin--
		}
		kalan = append(kalan, i)
	}
	return kalan, toplam
}
