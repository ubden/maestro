package ses

// Sessiz mikrofon uyarisi. Bir dizustunun dahili mikrofonu
// Windows'ta acik ve %100 gorunurken donanimda kesilebilir (kapak kapali,
// mikrofon tusu): aygit acilir, paketler gelir ama ses dijital sessizliktir.
// Dinleyici o zaman saatlerce "dinliyor" gorunuyordu. Olculen ornek
// (kesilmis dahili dizi): saniyelik gurultu tabani -119 dBFS, alkis
// sirasinda bile en yuksek 5 ms seviyesi -55 dBFS (alkis esigi -40/-46).
//
// Olcut her tam saniyede bir uygulanir; taban algilayicinin uyarlanir
// gurultu tabanidir (asagi hizli iner), tepe o saniyenin en yuksek 5 ms
// RMS seviyesidir:
//
//   - "olu" saniye: taban <= SessizTabanDbFS VE tepe <= SessizTepeDbFS.
//     SessizSure ardisik olu saniyeden sonra SesVermiyor.
//   - "canli" saniye: taban > CanliTabanDbFS. CanliSure ardisik canli
//     saniyeden sonra uyari kalkar. Tepesi CanliTepeDbFS'i asan saniye
//     uyariyi hemen kaldirir (mikrofon gercek bir ses duydu).
//   - arada kalan saniye sayaclari sifirlar, durumu degistirmez.
//
// Gerekce: gercek bir odada (sessiz de olsa) mikrofon ve on yukselticinin
// kendi gurultusu 5 ms/16 kHz olcekte -100 dBFS'in belirgin ustundedir; bu
// dizustunde olculen dahili dizi kapak acikken taban -60...-78, kesikken -119;
// sessiz sanal aygit -120 (ayrinti: ajan/MASA-TASARIM.md "Mikrofon secimi ve
// sessiz mikrofon"). Tepe siniri en yuksek hassasiyetin (10) alkis esigidir
// (-50 dBFS): bunu asan bir ses alkis sayilabilecek kadar gucludur, mikrofon
// "ses vermiyor" sayilmaz; kesik dizinin alkistaki -55'lik sizintisi olcutun
// icinde kalir. Gurultu kapisi (noise gate) olan bir mikrofon sessiz odada tam
// sifir verebilir; ilk gercek seste (konusma, alkis) uyari kalkar.
const (
	SessizTabanDbFS = -100.0
	SessizTepeDbFS  = -50.0
	SessizSure      = 60 // saniye
	CanliTabanDbFS  = -90.0
	CanliTepeDbFS   = -40.0
	CanliSure       = 3 // saniye
)

// saniyeAdim, bir saniyedeki 5 ms adim sayisidir.
const saniyeAdim = 200

// SesDurumu, sessizlik denetiminin durumudur.
type SesDurumu struct {
	// Vermiyor: mikrofon ses vermiyor (olcut SessizSure boyunca saglandi).
	Vermiyor bool
	// OluSaniye, olcutu saglayan ardisik saniye sayisidir.
	OluSaniye int
	// Olculdu: en az bir tam saniye olculdu (TabanDbFS ve TepeDbFS gecerli).
	Olculdu bool
	// TabanDbFS ve TepeDbFS, son tam saniyenin tabani ve en yuksek 5 ms seviyesi.
	TabanDbFS, TepeDbFS float64
}

// sessizlikDenetimi, saniyelik olcutun durum makinesidir (saf).
type sessizlikDenetimi struct {
	d     SesDurumu
	canli int
}

// saniye, bir tam saniyenin tabani ve tepesiyle cagrilir.
func (s *sessizlikDenetimi) saniye(taban, tepe float64) {
	s.d.Olculdu, s.d.TabanDbFS, s.d.TepeDbFS = true, taban, tepe
	switch {
	case tepe > CanliTepeDbFS:
		s.d.OluSaniye, s.canli, s.d.Vermiyor = 0, 0, false
	case taban <= SessizTabanDbFS && tepe <= SessizTepeDbFS:
		s.d.OluSaniye++
		s.canli = 0
		if s.d.OluSaniye >= SessizSure {
			s.d.Vermiyor = true
		}
	case taban > CanliTabanDbFS:
		s.d.OluSaniye = 0
		s.canli++
		if s.canli >= CanliSure {
			s.d.Vermiyor = false
		}
	default:
		s.d.OluSaniye, s.canli = 0, 0
	}
}
