package tepsi

// Asama 7.5: tepsinin masa (sesli masaustu) bolumu. Bu dosya isletim
// sisteminden bagimsizdir (metinler, isaret secimi); menu tepsi_windows.go'da.

// MasaGosterim, masa denetleyicisinin tepside gosterilen durumudur.
type MasaGosterim struct {
	// Kip, protokol.MasaDurum* kodudur; Aciklama Turkce tek satirdir.
	Kip, Aciklama string
	// Mikrofon: ajan mikrofonu kullaniyor (dinleyici ya da sayfa).
	Mikrofon bool
	// Pencere: masa penceresi acik.
	Pencere bool
	// Kamera: kamera ile el kontrolu acik (Asama 8.3; yalniz pencere acikken
	// sesle acilir).
	Kamera bool
	// KameraVar: bu ajanda kamera ile el kontrolu var.
	KameraVar bool
	// Duraklatildi: dinleme tepsiden duraklatildi.
	Duraklatildi bool
	// Acilabilir: "Pencereyi aç" su an anlamli.
	Acilabilir bool
	// IzinVar / MasaIzni / DinlemeIzni / ElIzni: merkezin
	// izinleri (IzinVar false: bilinmiyor, eski merkez; hepsi acik sayilir).
	// Merkez izni UST SINIRDIR; tepsi secenekleri yalniz daraltir.
	IzinVar, MasaIzni, DinlemeIzni, ElIzni bool
	// Mikrofon secimi ve sessiz mikrofon uyarisi. Secim yalniz
	// konsoldan yapilir; tepsi yalniz gosterir.
	// MikAygit, alkis dinleyicisinin dinledigi aygit (calisirken).
	MikAygit string
	// MikSecim, konsolun secimi (bos: Windows varsayilani).
	MikSecim string
	// MikYedek: secili aygit takili degil; Windows varsayilani dinleniyor.
	MikYedek bool
	// MikSessiz: mikrofon ses vermiyor (kapak ya da mikrofon tusu kapali olabilir).
	MikSessiz bool
	// MikTaban, son olculen saniyelik gurultu tabani (dBFS); MikTabanVar olculdu mu.
	MikTaban    int
	MikTabanVar bool
}

// mikSessizMetni, sessiz mikrofon uyarisidir (masadenet.MikSessizMetni ile
// ayni metin; tepsi paketi masadenet'e bagimli degil).
func mikSessizMetni(aygit string) string {
	if aygit == "" {
		aygit = "mikrofon"
	}
	return "Mikrofon ses vermiyor: " + aygit + ". Kapak kapalı ya da mikrofon tuşu kapalı olabilir."
}

// mikrofonMetni, kullanilan mikrofonun tepsideki kisa yazisidir.
func mikrofonMetni(g *MasaGosterim) string {
	switch {
	case g == nil:
		return "-"
	case g.MikAygit != "" && g.MikYedek:
		return g.MikAygit + " (seçili mikrofon takılı değil: " + g.MikSecim + ")"
	case g.MikAygit != "" && g.MikSecim == "":
		return g.MikAygit + " (Windows varsayılanı)"
	case g.MikAygit != "":
		return g.MikAygit
	case g.MikSecim != "":
		return g.MikSecim + " (konsolda seçili)"
	}
	return "Windows varsayılanı"
}

// mikrofonSecimMetni, ayrinti penceresindeki secim satiridir.
func mikrofonSecimMetni(g *MasaGosterim) string {
	switch {
	case g == nil || g.MikSecim == "":
		return "Windows varsayılanı (konsoldan seçilir)"
	case g.MikYedek:
		return g.MikSecim + " · takılı değil, Windows varsayılanı dinleniyor"
	}
	return g.MikSecim + " (konsoldan seçildi)"
}

// merkezdenKapali, merkez izni kapali secenegin yanindaki nottur.
const merkezdenKapali = " (merkezden kapatıldı)"

// masaMenuDurumu, masa bolumunun secenek durumlaridir (saf; sinanir).
type masaMenuDurumu struct {
	AcMetin  string // "Pencereyi aç" (masa izni kapaliysa notlu)
	AcEtkin  bool
	DurMetin string // "Dinlemeyi duraklat" / "Dinlemeyi sürdür" (izin kapaliysa notlu)
	DurEtkin bool
}

// masaMenusu, merkez izinlerine gore menunun durumudur: masa izni kapaliyken
// "Pencereyi aç" ve dinleme secenegi devre disi; dinleme izni kapaliyken
// dinleme secenegi devre disi (yanlarinda "merkezden kapatıldı"). Izin
// acikken yerel tercih (duraklat/surdur) aynen calisir. "Pencereyi kapat" ve
// "Kamerayı kapat" daraltir; her zaman etkindir (el izni kapaninca kamera
// zaten kapanir ve secenek gizlenir).
func masaMenusu(g *MasaGosterim) masaMenuDurumu {
	_, dur := masaMetinleri(g)
	m := masaMenuDurumu{AcMetin: "Pencereyi aç", DurMetin: dur, DurEtkin: true}
	if g == nil {
		return m
	}
	m.AcEtkin = g.Acilabilir
	masa := !g.IzinVar || g.MasaIzni
	dinleme := !g.IzinVar || (g.MasaIzni && g.DinlemeIzni)
	if !masa {
		m.AcMetin += merkezdenKapali
		m.AcEtkin = false
	}
	if !dinleme {
		m.DurMetin += merkezdenKapali
		m.DurEtkin = false
	}
	return m
}

// MasaIslemi, tepsi menusunun masa islemidir.
type MasaIslemi int

const (
	MasaDuraklat    MasaIslemi = iota // "Dinlemeyi duraklat"
	MasaSurdur                        // "Dinlemeyi sürdür"
	MasaAc                            // "Pencereyi aç"
	MasaKapat                         // "Pencereyi kapat"
	MasaKameraKapat                   // "Kamerayı kapat" (Asama 8.3; kamera acikken gorunur)
)

// MasaAyari, tepsinin masa bolumudur; Ayar.Masa nil ise bolum yoktur.
type MasaAyari struct {
	// Gosterimler, denetleyicinin durumlaridir (son deger gecerlidir).
	Gosterimler <-chan MasaGosterim
	// Islem, menu tiklamasinda cagrilir (tepsinin goroutine'inde; bekletmemeli).
	Islem func(MasaIslemi)
}

// masaIsareti, simgenin kosesindeki noktadir: mikrofon kullanilirken her
// zaman kirmizi (pencere aciksa ortasi beyaz); kamera aciksa ayrica sag
// ustte mavi nokta; duraklatilmissa sari. Mikrofon ses vermiyorsa
// sag ustteki nokta uyari rengindedir (Amber).
func masaIsareti(g *MasaGosterim) Isaret {
	switch {
	case g == nil:
		return IsaretYok
	case g.Kamera:
		return IsaretKamera
	case g.Pencere && g.Mikrofon:
		return IsaretPencere
	case g.MikSessiz:
		return IsaretMikSessiz
	case g.Mikrofon:
		return IsaretMikrofon
	case g.Duraklatildi:
		return IsaretDuraklat
	}
	return IsaretYok
}

// masaMetinleri, menunun masa satirlaridir.
func masaMetinleri(g *MasaGosterim) (durum, duraklat string) {
	if g == nil {
		return "Masa: başlıyor", "Dinlemeyi duraklat"
	}
	durum = "Masa: " + g.Aciklama
	if g.Mikrofon {
		durum = "● " + durum
	}
	if g.Kamera {
		durum = "◉ KAMERA · " + durum
	}
	if g.Duraklatildi {
		return durum, "Dinlemeyi sürdür"
	}
	return durum, "Dinlemeyi duraklat"
}

// masaIpucu, simgenin ipucuna eklenen kisa masa durumudur.
func masaIpucu(g *MasaGosterim) string {
	if g == nil {
		return ""
	}
	switch {
	case g.Kamera:
		return "KAMERA AÇIK (el kontrolü)"
	case g.Pencere:
		return "masa penceresi açık"
	case g.MikSessiz:
		return "MİKROFON SES VERMİYOR"
	case g.Mikrofon:
		return "mikrofon dinleniyor (çift alkış)"
	case g.Duraklatildi:
		return "dinleme duraklatıldı"
	}
	return g.Aciklama
}

// masaKameraMetni, ayrinti kutusundaki kamera durumudur.
func masaKameraMetni(g *MasaGosterim) string {
	switch {
	case g == nil || !g.KameraVar:
		return "yok (bu ajanda kamera ile kontrol yok)"
	case g.IzinVar && !g.ElIzni:
		return "kapalı (merkezden kapatıldı; konsoldan açılabilir)"
	case g.Kamera:
		return "AÇIK (el kontrolü; açık avuçla etkin olur; menüden \"Kamerayı kapat\")"
	}
	return "kapalı (masa penceresinde \"kamera ile kontrolü aç\" sözüyle açılır)"
}
