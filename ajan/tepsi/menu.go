package tepsi

import (
	"fmt"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Markali tepsi menusu: yerel Windows menusu yerine kendi
// cizdigimiz koyu (Night) acilir yuzey. Bu dosya isletim sisteminden
// bagimsizdir: menunun icerigi (hangi secenek gorunur, hangisi soluk, hangi
// not) durumdan saf islevle uretilir ve sinanir. Cizim ciz.go, pencere
// arayuz_windows.go. Secenekler ve davranislari eski menuyle aynidir
// (MASA-TASARIM.md "Tepsi menusu"); merkez izni ust sinirdir (masaMenusu).

// ton, satirin ya da isaretin anlam rengidir.
type ton int

const (
	tonYok   ton = iota
	tonNotr      // ikincil metin grisi
	tonIyi       // Emerald
	tonUyari     // Amber
	tonHata      // hata kirmizisi (#D9777A; mikrofon)
	tonVurgu     // Cyan
	tonBilgi     // Deep sky
)

// menuSimgesi, eylemin solundaki cizgi simgedir (simgeler.go).
type menuSimgesi int

const (
	simgeYok menuSimgesi = iota
	simgePencere
	simgePencereKapat
	simgeDuraklat
	simgeSurdur
	simgeKamera
	simgeAyrinti
	simgeDurdur
	simgeKopyala
	simgeKapat
)

// menuEylemi, tiklanabilir secenegin islemidir.
type menuEylemi int

const (
	eylemYok menuEylemi = iota
	eylemPencereAc
	eylemPencereKapat
	eylemDuraklat // dinlemeyi duraklat ya da surdur (gecerli duruma gore)
	eylemKameraKapat
	eylemAyrinti
	eylemDurdur
)

// ogeTuru, menu satirinin turudur.
type ogeTuru int

const (
	ogeEylem   ogeTuru = iota // tiklanabilir (Etkin degilse soluk)
	ogeBilgi                  // etiket + deger (kucuk)
	ogeDurum                  // basinda durum noktasi olan tek satir
	ogeGrup                   // grup basligi (buyuk harf)
	ogeAyirici                // ince cizgi
)

// menuOgesi, menunun tek satiridir.
type menuOgesi struct {
	Tur   ogeTuru
	Eylem menuEylemi
	Metin string // eylemde ana metin; bilgide etiket; durumda metin
	Deger string // bilgide deger; eylemde sagdaki not
	Simge menuSimgesi
	Ton   ton // durum noktasi ya da eylemin vurgu rengi
	Etkin bool
	Mono  bool // deger es aralikli (kimlik)
	// Uzun durum satiri (mikrofon uyarisi): Sar isaretli durum
	// satiri cizimden once menuSar ile genislige gore satirlara bolunur;
	// Devam sonraki satirlardir (noktasiz, daha alcak); MetinTon metnin
	// rengidir (tonYok: olagan ikincil metin).
	Sar      bool
	Devam    bool
	SarBas   bool // birden cok satira sarilmis ogenin ilk satiri (daha alcak)
	MetinTon ton
}

// menuModeli, menunun tamamidir.
type menuModeli struct {
	Baslik   string // "Maestro"
	Alt      string // ajan adi (yoksa durum)
	Durum    string // kisa durum ("Bağlı")
	DurumTon ton
	Ogeler   []menuOgesi
}

// durumOzeti, tepsinin bildigi her seydir (menu ve ayrinti bundan uretilir;
// tepsinin goroutine'inde, durum degistikce).
type durumOzeti struct {
	Ayar     Ayar
	Son      Gosterim
	Masa     *MasaGosterim
	Kullanim *KullanimGosterim
	// SonBagli, Maestro'ya bagli bir durumun en son goruldugu andir.
	SonBagli time.Time
	Simdi    time.Time
}

// kodGecerli, gecerli (suresi dolmamis) durdurma/kaldirma kodu var mi.
func (d durumOzeti) kodGecerli() bool {
	g := d.Son
	return g.Servis && g.Durum != nil && g.Durum.Kod != nil && g.Durum.Kod.Bitis.After(d.Simdi)
}

// bagli, servis Maestro'ya bagli mi.
func (d durumOzeti) bagli() bool {
	return d.Son.Servis && d.Son.Durum != nil && d.Son.Durum.Bagli
}

// kisaDurum, basliktaki durum hapinin metni ve tonudur.
func kisaDurum(g Gosterim) (string, ton) {
	d := g.Durum
	switch {
	case !g.Servis || d == nil:
		return "Servis yok", tonHata
	case d.Bagli:
		return "Bağlı", tonIyi
	case d.Ayrildi == "kayitsiz":
		return "Kayıtsız", tonUyari
	case d.Ayrildi == "kimlik_iptal":
		return "İptal", tonHata
	}
	return "Bağlı değil", tonUyari
}

// sonrasi, "Ajan kimliği: x" gibi satirin degeridir (yoksa "-").
func sonrasi(s, onek string) string {
	if v := strings.TrimPrefix(s, onek); v != s && v != "" {
		return v
	}
	return "-"
}

// menuKur, menunun icerigidir (saf).
func menuKur(d durumOzeti) menuModeli {
	s := metinler(d.Ayar, d.Son)
	m := menuModeli{Baslik: "Maestro", Alt: "Bu bilgisayardaki ajan"}
	m.Durum, m.DurumTon = kisaDurum(d.Son)
	if d.Son.Durum != nil && d.Son.Durum.Ad != "" {
		m.Alt = d.Son.Durum.Ad
	}
	ekle := func(o ...menuOgesi) { m.Ogeler = append(m.Ogeler, o...) }
	// bilgi satirlari (eski menunun soluk satirlari: durum, ad, kimlik, surum, son gorev)
	if !d.bagli() {
		ekle(menuOgesi{Tur: ogeBilgi, Metin: "Durum", Deger: s.durum})
	}
	ekle(menuOgesi{Tur: ogeBilgi, Metin: "Kimlik", Deger: sonrasi(s.kimlik, "Ajan kimliği: "), Mono: true},
		menuOgesi{Tur: ogeBilgi, Metin: "Sürüm", Deger: sonrasi(s.surum, "Sürüm: ")},
		menuOgesi{Tur: ogeBilgi, Metin: "Son görev", Deger: sonrasi(s.son, "Son görev: ")})
	// masa bolumu
	if d.Ayar.Masa != nil {
		g := d.Masa
		ekle(menuOgesi{Tur: ogeAyirici}, menuOgesi{Tur: ogeGrup, Metin: "MASA"})
		durum, nokta := "başlıyor", tonNotr
		if g != nil {
			durum = g.Aciklama
			switch {
			case g.Mikrofon:
				nokta = tonHata // gizlilik: mikrofon kullanilirken her zaman kirmizi
			case g.Duraklatildi:
				nokta = tonNotr
			}
		}
		// Mikrofon ses vermiyorsa durum satiri uyarinin kendisidir
		// (pencere acikken durum satirinin altinda).
		uyari := menuOgesi{Tur: ogeDurum, Ton: tonUyari, MetinTon: tonUyari, Sar: true}
		if g != nil && g.MikSessiz && !g.Pencere {
			uyari.Metin = mikSessizMetni(g.MikAygit)
			ekle(uyari)
		} else {
			ekle(menuOgesi{Tur: ogeDurum, Metin: durum, Ton: nokta})
			if g != nil && g.MikSessiz {
				uyari.Metin = mikSessizMetni(g.MikAygit)
				ekle(uyari)
			}
		}
		if g != nil && g.Kamera {
			ekle(menuOgesi{Tur: ogeDurum, Metin: "Kamera açık · el kontrolü", Ton: tonVurgu})
		}
		// Kullanilan mikrofon (secim yalniz konsoldan; burada yalniz gosterilir).
		if g != nil && (g.MikAygit != "" || g.MikSecim != "") {
			ad := g.MikAygit
			if ad == "" {
				ad = g.MikSecim
			}
			ekle(menuOgesi{Tur: ogeBilgi, Metin: "Mikrofon", Deger: ad})
			if g.MikYedek {
				ekle(menuOgesi{Tur: ogeDurum, Metin: "Seçili mikrofon takılı değil (" + g.MikSecim + "); Windows varsayılanı dinleniyor.",
					Ton: tonUyari, Sar: true})
			}
		}
		mn := masaMenusu(g)
		notAyir := func(s string) (string, string) {
			if strings.HasSuffix(s, merkezdenKapali) {
				return strings.TrimSuffix(s, merkezdenKapali), "merkezden kapatıldı"
			}
			return s, ""
		}
		if g != nil && g.Pencere {
			ekle(menuOgesi{Tur: ogeEylem, Eylem: eylemPencereKapat, Metin: "Pencereyi kapat", Simge: simgePencereKapat, Etkin: true})
		} else {
			mt, not := notAyir(mn.AcMetin)
			ekle(menuOgesi{Tur: ogeEylem, Eylem: eylemPencereAc, Metin: mt, Deger: not, Simge: simgePencere, Etkin: mn.AcEtkin})
		}
		mt, not := notAyir(mn.DurMetin)
		simge := simgeDuraklat
		if g != nil && g.Duraklatildi {
			simge = simgeSurdur
		}
		ekle(menuOgesi{Tur: ogeEylem, Eylem: eylemDuraklat, Metin: mt, Deger: not, Simge: simge, Etkin: mn.DurEtkin})
		if g != nil && g.Kamera {
			ekle(menuOgesi{Tur: ogeEylem, Eylem: eylemKameraKapat, Metin: "Kamerayı kapat", Simge: simgeKamera, Ton: tonVurgu, Etkin: true})
		}
	}
	// kullanim bolumu (salt okunur)
	if d.Ayar.Kullanim != nil {
		du, ek := kullanimMetinleri(d.Kullanim)
		nokta := tonNotr
		if d.Kullanim != nil && d.Kullanim.Kullaniyor {
			nokta = tonUyari
		}
		ekle(menuOgesi{Tur: ogeAyirici}, menuOgesi{Tur: ogeGrup, Metin: "KULLANIM"},
			menuOgesi{Tur: ogeDurum, Metin: strings.TrimPrefix(du, "● "), Ton: nokta},
			menuOgesi{Tur: ogeDurum, Metin: ek})
	}
	ekle(menuOgesi{Tur: ogeAyirici}, menuOgesi{Tur: ogeEylem, Eylem: eylemAyrinti, Metin: "Ayrıntı…", Simge: simgeAyrinti, Etkin: true})
	if d.kodGecerli() {
		k := d.Son.Durum.Kod
		ekle(menuOgesi{Tur: ogeEylem, Eylem: eylemDurdur, Metin: "Durdur…", Deger: islemAdi(k.Islem) + " kodu · " + zaman(k.Bitis), Simge: simgeDurdur, Ton: tonUyari, Etkin: true})
	}
	return m
}

// menuSar, Sar isaretli durum satirlarini genislige (piksel; olc metnin
// genisligi) gore satirlara boler: ilk satir noktayi tasir, sonrakiler
// Devam'dir. Model cizimden ve isabet denetiminden once bir kez sarilir
// (siralar ikisinde de aynidir). Sarilacak satir yoksa model aynen doner.
func menuSar(m menuModeli, genislik int, olc func(string) int) menuModeli {
	var yeni []menuOgesi
	for i, o := range m.Ogeler {
		if o.Tur != ogeDurum || !o.Sar {
			if yeni != nil {
				yeni = append(yeni, o)
			}
			continue
		}
		if yeni == nil {
			yeni = append([]menuOgesi(nil), m.Ogeler[:i]...)
		}
		satirlar := sarmala(o.Metin, genislik, olc)
		for j, s := range satirlar {
			p := o
			p.Metin, p.Sar, p.SarBas = s, false, j == 0 && len(satirlar) > 1
			if j > 0 {
				p.Ton, p.Devam = tonYok, true
			}
			yeni = append(yeni, p)
		}
	}
	if yeni != nil {
		m.Ogeler = yeni
	}
	return m
}

// masaIslemi, menu eyleminin masa islemidir; secenek o an gecerli durumda
// etkin degilse (merkez izni, pencere durumu) false. Tiklama aninda yeniden
// denetlenir: acik menu eski durumu gosteriyor olabilir.
func masaIslemi(d durumOzeti, e menuEylemi) (MasaIslemi, bool) {
	if d.Ayar.Masa == nil || d.Ayar.Masa.Islem == nil {
		return 0, false
	}
	mn := masaMenusu(d.Masa)
	switch e {
	case eylemPencereAc:
		return MasaAc, mn.AcEtkin
	case eylemPencereKapat:
		return MasaKapat, true
	case eylemDuraklat:
		if !mn.DurEtkin {
			return 0, false
		}
		if d.Masa != nil && d.Masa.Duraklatildi {
			return MasaSurdur, true
		}
		return MasaDuraklat, true
	case eylemKameraKapat:
		return MasaKameraKapat, true
	}
	return 0, false
}

// sonrakiEtkin, klavyeyle gezinmede i'den sonraki (yon -1: onceki) etkin
// eylemdir; yoksa -1. i -1 ise bastan (ya da sondan) baslar; sarar.
func sonrakiEtkin(m menuModeli, i, yon int) int {
	n := len(m.Ogeler)
	if n == 0 {
		return -1
	}
	if i < 0 {
		if yon > 0 {
			i = -1
		} else {
			i = n
		}
	}
	for k := 1; k <= n; k++ {
		j := ((i+yon*k)%n + n) % n
		if o := m.Ogeler[j]; o.Tur == ogeEylem && o.Etkin {
			return j
		}
	}
	return -1
}

// ipucuMetni, simgenin ipucudur (eski davranis; NOTIFYICONDATA 128 birim).
func ipucuMetni(d durumOzeti) string {
	s := metinler(d.Ayar, d.Son)
	ipucu := baslik + ": " + s.durum
	if d.Son.Durum != nil && d.Son.Durum.Ad != "" {
		ipucu += " (" + d.Son.Durum.Ad + ")"
	}
	if m := kullanimIpucu(d.Kullanim); m != "" {
		ipucu = baslik + ": " + m
	} else if m := masaIpucu(d.Masa); m != "" {
		ipucu += " · " + m
	}
	if r := []rune(ipucu); len(r) > 120 {
		ipucu = string(r[:120])
	}
	return ipucu
}

const baslik = "Maestro Ajan"

func zaman(t time.Time) string {
	if t.IsZero() {
		return "-"
	}
	return t.Local().Format("15:04:05")
}

// satirlar, menudeki ve ayrinti penceresindeki temel metinlerdir.
type satirlar struct {
	durum, ad, kimlik, surum, son, oturum string
}

func metinler(a Ayar, g Gosterim) satirlar {
	s := satirlar{durum: "Servisle bağlantı yok", ad: "Ad: -", kimlik: "Kimlik: -", surum: "Sürüm: " + a.Surum, son: "Son görev: -"}
	d := g.Durum
	if !g.Servis || d == nil {
		return s
	}
	switch {
	case d.Bagli:
		s.durum = "Maestro'ya bağlı"
	case d.Ayrildi == "kayitsiz":
		s.durum = "Kayıtlı değil"
	case d.Ayrildi == "kimlik_iptal":
		s.durum = "Kimlik merkezde iptal edilmiş"
	case d.Ayrildi != "":
		s.durum = "Bağlı değil (" + d.Ayrildi + ")"
	default:
		s.durum = "Maestro'ya bağlı değil"
	}
	if d.Ad != "" {
		s.ad = "Maestro'daki adı: " + d.Ad
	}
	if d.AjanID != "" {
		s.kimlik = "Ajan kimliği: " + d.AjanID
	}
	s.surum = "Sürüm: " + d.Surum
	if d.SonGorev != nil {
		sg := d.SonGorev
		durum := fmt.Sprintf("kod %d", sg.Kod)
		if sg.Hata != "" {
			durum = sg.Hata
		}
		s.son = fmt.Sprintf("Son görev: %s · %s · %s", sg.Tur, durum, zaman(sg.Bitis))
	}
	for _, o := range d.Oturumlar {
		if o.Yardimci {
			k := "açık"
			if o.Kilitli {
				k = "kilitli"
			}
			s.oturum += fmt.Sprintf("Oturum %d (%s): %s\n", o.Kimlik, o.Kullanici, k)
		}
	}
	return s
}

func islemAdi(islem string) string {
	if islem == protokol.IslemKaldir {
		return "kaldırma"
	}
	return "durdurma"
}

func evetHayir(v bool) string {
	if v {
		return "kullanılıyor"
	}
	return "kapalı"
}

func acikKapali(v bool) string {
	if v {
		return "açık"
	}
	return "kapalı"
}

// izinler, merkezin bu ajan icin bildirdigi izinlerdir (yoksa nil).
func izinler(d durumOzeti) *protokol.AjanIzinleri {
	if d.Son.Durum != nil && d.Son.Durum.Izinler != nil {
		return d.Son.Durum.Izinler
	}
	if g := d.Masa; g != nil && g.IzinVar {
		return &protokol.AjanIzinleri{Masa: g.MasaIzni, Dinleme: g.DinlemeIzni, El: g.ElIzni}
	}
	return nil
}
