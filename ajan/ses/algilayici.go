package ses

import (
	"fmt"
	"math"
	"sort"
	"time"
)

// Ayarlar, algilayicinin esikleridir. VarsayilanAyarlar(hassasiyet) ile
// kurulur; tek tek degistirilebilir.
type Ayarlar struct {
	// Hassasiyet, 1 (en secici) - 10 (en kolay tetiklenen); bilgi icindir,
	// esikler VarsayilanAyarlar'da ondan turetilir.
	Hassasiyet int

	// Tek vurus (alkis) olcutleri.
	SNRMinDb       float64 // tepe, gurultu tabaninin en az bu kadar ustunde
	MutlakMinDbFS  float64 // tepe en az bu seviyede (5 ms RMS, dBFS)
	YukselisMinDb  float64 // tepe, oncesindeki 15 ms'nin en dusugunden en az bu kadar yuksek
	BaslangicMaxMs float64 // baslangictan tepeye en cok
	SonumMaxMs     float64 // tepeden -12 dB'ye en cok (uzun suren ses alkis degil)
	// KuyrukFarkiMinDb: baslangictan 45-125 ms sonraki ortalama enerji
	// tepeden en az bu kadar dusuk (patlamali unsuzden sonra gelen unlu,
	// surup giden ses alkis degil).
	KuyrukFarkiMinDb float64
	GenislikMinMs    float64 // -10 dB genisligi en az (cok kisa tik)
	GenislikMaxMs    float64
	YuksekOranMin    float64 // 2-7.5 kHz payi en az (varsayilan pratikte kapali: gercek alkislar bu bantta zayif)
	AlcakOranMax     float64 // 40-300 Hz payi en cok (kapi carpmasi, davul gumbur)
	DuzlukMin        float64 // spektral duzluk en az (saf ton/nota)
	MerkezMinHz      float64 // spektral agirlik merkezi alt ve ust siniri:
	MerkezMaxHz      float64 // gercek alkislar ~0.6-2 kHz; /t/ patlamasi ve tus tiki daha tiz

	// Cift olcutleri.
	AralikMinMs      float64 // iki alkis baslangici arasi en az
	AralikMaxMs      float64 // en cok
	SeviyeFarkiMaxDb float64 // iki alkisin tepe farki en cok
	OnceSessizlikMs  float64 // ilk alkistan once bu kadar hic vurus yok, ortam sessiz (AralikMaxMs icinde alkis da yok)
	SonraSessizlikMs float64 // ikinci alkistan sonra en az bu kadar vurus yok (ucuncu vurus/ritim reddi; algilama gecikmesi)
	// RitimKati: once ve sonra bekleme penceresi iki alkis araliginin bu
	// kati kadardir (SonraSessizlikMs ile RitimPencereMaxMs arasinda): ayni
	// tempoda suren alkis (ritim, tek kisinin alkislamasi) cift sayilmaz.
	RitimKati          float64
	RitimPencereMaxMs  float64
	ArkaPlanFarkiMinDb float64 // arada, once ve sonra ortanca seviye alkislardan en az bu kadar dusuk
	SoguklukMs         float64 // algilamadan sonra bu kadar yeni algilama yok
}

// VarsayilanAyarlar, hassasiyete (1-10; disindaki degerler kirpilir, 0
// varsayilan 5) gore esiklerdir.
func VarsayilanAyarlar(hassasiyet int) Ayarlar {
	if hassasiyet == 0 {
		hassasiyet = 5
	}
	hassasiyet = min(max(hassasiyet, 1), 10)
	t := float64(hassasiyet-1) / 9
	return Ayarlar{
		Hassasiyet:       hassasiyet,
		SNRMinDb:         28 - 12*t,
		MutlakMinDbFS:    -32 - 18*t,
		YukselisMinDb:    15 - 6*t,
		BaslangicMaxMs:   10,
		SonumMaxMs:       45 + 35*t,
		KuyrukFarkiMinDb: 15 - 6*t,
		GenislikMinMs:    2,
		GenislikMaxMs:    25,
		YuksekOranMin:    0,
		AlcakOranMax:     0.25 + 0.15*t,
		DuzlukMin:        0.004,
		MerkezMinHz:      450,
		MerkezMaxHz:      3000 + 600*t,

		AralikMinMs:        150,
		AralikMaxMs:        700,
		SeviyeFarkiMaxDb:   9 + 5*t, // gercek odada cift alkisin farki 8-10 dB cikti (eski 6+4t=7.8 dordunu reddetti)
		OnceSessizlikMs:    350,
		SonraSessizlikMs:   500,
		RitimKati:          2.2,
		RitimPencereMaxMs:  1000,
		ArkaPlanFarkiMinDb: 15 - 6*t,
		SoguklukMs:         1500,
	}
}

// Ic sabitler.
const (
	adimOrnek   = AnalizHizi / 200 // 5 ms
	adimMs      = 5.0
	altOrnek    = AnalizHizi / 1000 // 1 ms
	spektrumN   = 512               // 32 ms
	tamponBoy   = 1 << 14           // ~1 sn ornek halkasi
	gecmisBoy   = 1024              // ~5 sn adim gecmisi
	isinmaAdim  = 40                // 200 ms: taban baslangici
	analizAdimi = 26                // adaydan sonra beklenen adim (130 ms)
	sessizDb    = -120.0
)

// gecici, degerlendirilmis bir aday (alkis olsun olmasin) kaydidir.
type gecici struct {
	adim   int64 // baslangic adimi
	tepe   float64
	alkis  bool
	tepeA  int64 // tepe adimi
	sonumA int64 // tepeden -12 dB adimi
	kullan bool  // bir ciftte kullanildi
	// bicimli: seviye disindaki alkis olcutlerini sagliyor (daha sessiz bir alkis).
	bicimli bool
	ozel    Ozellikler
}

type aday struct {
	adim  int64
	taban float64
	once  float64
}

type cift struct {
	a, b   *gecici
	sonAdm int64
}

// Algilayici, cift alkis algilayicisidir. Es zamanli kullanima uygun
// degildir (tek goroutine besler).
type Algilayici struct {
	a        Ayarlar
	aciklama func(Gerekce)

	tampon   []float32
	toplam   int64 // islenen ornek sayisi
	birikim  float64
	birikimN int

	adimDb   []float64
	adimSay  int64
	taban    float64
	tabanVar bool

	aday      *aday
	geciciler []*gecici
	bekleyen  *cift
	sogukSon  int64

	hann []float64
	fftT []complex128

	// Sessiz mikrofon denetimi (sessizlik.go): saniyelik tepe
	// ve olcut.
	snAdim int
	snTepe float64
	sessiz sessizlikDenetimi

	// adayKanca (sinama), her degerlendirilen adayin ozellikleri ve alkis
	// sayilip sayilmadigi ile cagrilir.
	adayKanca func(Ozellikler, bool)
}

// YeniAlgilayici, verilen ayarlarla algilayici kurar.
func YeniAlgilayici(a Ayarlar) *Algilayici {
	return &Algilayici{
		a:      a,
		tampon: make([]float32, tamponBoy),
		adimDb: make([]float64, gecmisBoy),
		taban:  0,
		hann:   hannPenceresi(spektrumN),
		fftT:   make([]complex128, spektrumN),
		snTepe: sessizDb,
	}
}

// SesDurumu, sessiz mikrofon denetiminin durumudur (sessizlik.go).
func (a *Algilayici) SesDurumu() SesDurumu { return a.sessiz.d }

// Aciklama, reddedilen her aday icin cagrilacak islevi belirler (nil: kapali).
func (a *Algilayici) Aciklama(f func(Gerekce)) { a.aciklama = f }

// Ayarlar, gecerli esiklerdir.
func (a *Algilayici) Ayarlar() Ayarlar { return a.a }

// TabanDbFS, uyarlanir gurultu tabanidir (dBFS; isinmadan once -120).
func (a *Algilayici) TabanDbFS() float64 {
	if !a.tabanVar {
		return sessizDb
	}
	return a.taban
}

// SeviyeDbFS, son 100 ms'nin RMS seviyesidir (dBFS).
func (a *Algilayici) SeviyeDbFS() float64 {
	n := min(int64(20), a.adimSay)
	if n == 0 {
		return sessizDb
	}
	var e float64
	for i := a.adimSay - n; i < a.adimSay; i++ {
		e += math.Pow(10, a.db(i)/10)
	}
	return dB(e / float64(n))
}

// Zaman, islenen ses suresidir.
func (a *Algilayici) Zaman() time.Duration { return ornekSuresi(a.toplam) }

func ornekSuresi(n int64) time.Duration {
	return time.Duration(n) * time.Second / AnalizHizi
}

func adimSuresi(n int64) time.Duration { return ornekSuresi(n * adimOrnek) }

func dB(e float64) float64 {
	if e <= 1e-12 {
		return sessizDb
	}
	return 10 * math.Log10(e)
}

func (a *Algilayici) db(i int64) float64 {
	if i < 0 || i >= a.adimSay || a.adimSay-i > gecmisBoy {
		return sessizDb
	}
	return a.adimDb[i%gecmisBoy]
}

func (a *Algilayici) ornek(i int64) float64 {
	if i < 0 || i >= a.toplam || a.toplam-i > tamponBoy {
		return 0
	}
	return float64(a.tampon[i%tamponBoy])
}

// Sifirla, akis durumunu (taban, adaylar) temizler; ayarlar korunur.
// Aygit degisince ya da duraklatma sonrasi cagrilir.
func (a *Algilayici) Sifirla() {
	b := YeniAlgilayici(a.a)
	b.aciklama = a.aciklama
	b.adayKanca = a.adayKanca
	*a = *b
}

// Isle, 16 kHz tek kanal ornekleri isler; bu parcada tamamlanan
// algilamalari doner.
func (a *Algilayici) Isle(ornekler []float32) []Algilama {
	var sonuc []Algilama
	for _, s := range ornekler {
		a.tampon[a.toplam%tamponBoy] = s
		a.toplam++
		a.birikim += float64(s) * float64(s)
		a.birikimN++
		if a.birikimN == adimOrnek {
			if al, ok := a.adim(dB(a.birikim / adimOrnek)); ok {
				sonuc = append(sonuc, al)
			}
			a.birikim, a.birikimN = 0, 0
		}
	}
	return sonuc
}

func (a *Algilayici) reddet(g Gerekce) {
	if a.aciklama != nil {
		a.aciklama(g)
	}
}

// adim, her 5 ms'lik enerji degeriyle cagrilir.
func (a *Algilayici) adim(db float64) (Algilama, bool) {
	n := a.adimSay
	a.adimDb[n%gecmisBoy] = db
	a.adimSay++

	// Sessiz mikrofon denetimi: her tam saniyede taban ve saniyenin tepesi
	// (isinmadaki ilk saniye sayilmaz; taban henuz yok).
	a.snTepe = math.Max(a.snTepe, db)
	if a.snAdim++; a.snAdim >= saniyeAdim {
		if a.tabanVar {
			a.sessiz.saniye(a.taban, a.snTepe)
		}
		a.snAdim, a.snTepe = 0, sessizDb
	}

	// Isinma: ilk 200 ms'nin en dusugu taban olur.
	if !a.tabanVar {
		if n == 0 || db < a.taban {
			a.taban = db
		}
		if n+1 >= isinmaAdim {
			a.tabanVar = true
		}
		return Algilama{}, false
	}

	// Aday baslangici: tabanin belirgin ustunde ve 15 ms icinde hizli yukselis.
	if a.aday == nil && n >= 3 {
		once := math.Min(a.db(n-1), math.Min(a.db(n-2), a.db(n-3)))
		if db-a.taban >= a.a.SNRMinDb-8 && db-once >= a.a.YukselisMinDb*0.6 {
			a.aday = &aday{adim: n, taban: a.taban, once: once}
		}
	}
	// Taban: asagi hizli, yukari yavas; aday surerken donar.
	if a.aday == nil {
		d := db - a.taban
		switch {
		case d < 0:
			a.taban += 0.25 * d
		case d < 12:
			a.taban += 0.015 * d
		default:
			a.taban += 0.002 * d
		}
		a.taban = math.Max(a.taban, sessizDb)
	}
	if a.aday != nil && n >= a.aday.adim+analizAdimi {
		a.degerlendir(*a.aday)
		a.aday = nil
	}
	if a.bekleyen != nil && n >= a.bekleyen.sonAdm {
		c := a.bekleyen
		a.bekleyen = nil
		if neden, acik := a.sonrasiSessizMi(c, n); neden != "" {
			a.reddet(Gerekce{Zaman: adimSuresi(c.b.adim), Asama: "cift", Neden: neden, Aciklama: acik})
		} else {
			a.sogukSon = n + int64(a.a.SoguklukMs/adimMs)
			for _, g := range a.geciciler {
				if g.alkis && g.adim <= c.b.adim {
					g.kullan = true
				}
			}
			return Algilama{
				Zaman: adimSuresi(c.b.adim), Aralik: adimSuresi(c.b.adim - c.a.adim),
				Seviye1: c.a.tepe, Seviye2: c.b.tepe, TabanDbFS: a.taban,
			}, true
		}
	}
	a.budama(n)
	return Algilama{}, false
}

// budama, eski kayitlari atar; hic eslesmemis alkislar icin "tek" gerekcesi yazar.
func (a *Algilayici) budama(n int64) {
	sinir := n - int64((a.a.AralikMaxMs+math.Max(a.a.SonraSessizlikMs, a.a.RitimPencereMaxMs)+a.a.OnceSessizlikMs)/adimMs) - analizAdimi
	k := a.geciciler[:0]
	for _, g := range a.geciciler {
		if g.adim < sinir {
			if g.alkis && !g.kullan {
				a.reddet(Gerekce{Zaman: adimSuresi(g.adim), Asama: "tek", Neden: "eslesmedi", Aciklama: "eşleşecek ikinci alkış gelmedi (ya da çift reddedildi)"})
			}
			continue
		}
		k = append(k, g)
	}
	a.geciciler = k
}

// ortancaDb, [bas, son] adimlarinin ortanca seviyesidir.
func (a *Algilayici) ortancaDb(bas, son int64) (float64, bool) {
	if son < bas {
		return 0, false
	}
	d := make([]float64, 0, son-bas+1)
	for i := bas; i <= son; i++ {
		d = append(d, a.db(i))
	}
	sort.Float64s(d)
	return d[len(d)/2], true
}

// degerlendir, adayin ozelliklerini olcer, alkis olup olmadigina karar
// verir ve ciftleme kuralini isletir.
func (a *Algilayici) degerlendir(c aday) {
	o, tepeA, sonumA := a.olc(c)
	g := &gecici{adim: c.adim, tepe: o.TepeDbFS, tepeA: tepeA, sonumA: sonumA, ozel: o}
	neden, acik := a.vurusOlcutu(o)
	g.alkis = neden == ""
	g.bicimli = g.alkis
	if !g.alkis {
		bn, _ := a.bicimOlcutu(o)
		g.bicimli = bn == ""
	}
	if a.adayKanca != nil {
		a.adayKanca(o, g.alkis)
	}

	// Bekleyen ciftten sonra gelen, alkislardan cok dusuk olmayan her vurus
	// (alkis olsun olmasin) cifti bozar.
	if b := a.bekleyen; b != nil && c.adim > b.b.adim && (g.bicimli || o.TepeDbFS >= math.Min(b.a.tepe, b.b.tepe)-a.a.ArkaPlanFarkiMinDb) {
		a.bekleyen = nil
		a.reddet(Gerekce{Zaman: adimSuresi(b.b.adim), Asama: "cift", Neden: "ucuncu_vurus",
			Aciklama: fmt.Sprintf("ikinci alkıştan %.0f ms sonra yeni vuruş (üçlü alkış ya da ritim)", float64(c.adim-b.b.adim)*adimMs)})
	}
	a.geciciler = append(a.geciciler, g)
	if !g.alkis {
		a.reddet(Gerekce{Zaman: adimSuresi(c.adim), Asama: "vurus", Neden: neden, Aciklama: acik, Ozellik: o})
		return
	}
	if c.adim < a.sogukSon {
		g.kullan = true
		a.reddet(Gerekce{Zaman: adimSuresi(c.adim), Asama: "vurus", Neden: "sogukluk", Aciklama: "son algılamadan sonraki bekleme süresinde", Ozellik: o})
		return
	}
	// Esleme: aralik icindeki en yakin onceki alkis.
	var ilk *gecici
	for i := len(a.geciciler) - 2; i >= 0; i-- {
		p := a.geciciler[i]
		ms := float64(c.adim-p.adim) * adimMs
		if ms > a.a.AralikMaxMs {
			break
		}
		if p.alkis && !p.kullan && ms >= a.a.AralikMinMs {
			ilk = p
			break
		}
	}
	if ilk == nil {
		return
	}
	if neden, acik := a.ciftOlcutu(ilk, g); neden != "" {
		a.reddet(Gerekce{Zaman: adimSuresi(c.adim), Asama: "cift", Neden: neden, Aciklama: acik})
		return
	}
	a.bekleyen = &cift{a: ilk, b: g, sonAdm: c.adim + int64(a.ritimPenceresi(ilk, g)/adimMs)}
}

// olc, adayin zaman ve spektrum ozelliklerini olcer.
func (a *Algilayici) olc(c aday) (o Ozellikler, tepeA, sonumA int64) {
	// Tepe: ilk 20 ms; tum pencerede daha buyuk tepe varsa yukselis gec.
	tepeA, tepe := c.adim, sessizDb
	for i := c.adim; i <= c.adim+3; i++ {
		if d := a.db(i); d > tepe {
			tepeA, tepe = i, d
		}
	}
	genelTepe := tepe
	for i := c.adim + 4; i < c.adim+analizAdimi; i++ {
		genelTepe = math.Max(genelTepe, a.db(i))
	}
	o.TepeDbFS = tepe
	o.SNRDb = tepe - c.taban
	o.YukselisDb = tepe - c.once
	o.BaslangicMs = float64(tepeA-c.adim) * adimMs
	if genelTepe > tepe+3 {
		o.BaslangicMs = math.Inf(1)
	}
	sonumA = -1
	for i := tepeA + 1; i < c.adim+analizAdimi; i++ {
		if a.db(i) < tepe-12 {
			sonumA = i
			break
		}
	}
	if sonumA < 0 {
		o.SonumMs = math.Inf(1)
		sonumA = c.adim + analizAdimi
	} else {
		o.SonumMs = float64(sonumA-tepeA) * adimMs
	}
	// Kuyruk: baslangictan 45-125 ms sonrasinin ortalama enerjisi.
	var ke float64
	kn := 0
	for i := c.adim + 9; i < c.adim+analizAdimi-1; i++ {
		ke += math.Pow(10, a.db(i)/10)
		kn++
	}
	o.KuyrukFarkiDb = tepe - dB(ke/float64(max(kn, 1)))

	// 1 ms alt pencerelerle -10 dB genisligi (baslangictan 3 ms once ile 40 ms sonra arasi).
	bas := c.adim*adimOrnek - 3*altOrnek
	const altSay = 43
	var alt [altSay]float64
	enb, enbI := sessizDb, 0
	for k := 0; k < altSay; k++ {
		var e float64
		for j := 0; j < altOrnek; j++ {
			v := a.ornek(bas + int64(k*altOrnek+j))
			e += v * v
		}
		alt[k] = dB(e / altOrnek)
		if alt[k] > enb {
			enb, enbI = alt[k], k
		}
	}
	gen := 1
	for k := enbI - 1; k >= 0 && alt[k] >= enb-10; k-- {
		gen++
	}
	for k := enbI + 1; k < altSay && alt[k] >= enb-10; k++ {
		gen++
	}
	o.GenislikMs = float64(gen)

	// Spektrum: baslangictan 2 ms once baslayan 32 ms Hann penceresi.
	sb := c.adim*adimOrnek - 2*altOrnek
	for i := 0; i < spektrumN; i++ {
		a.fftT[i] = complex(a.ornek(sb+int64(i))*a.hann[i], 0)
	}
	fft(a.fftT)
	const binHz = float64(AnalizHizi) / spektrumN
	var top, topBas, yuksek, alcak, agirlik, logTop, duzTop float64
	duzN := 0
	for k := 1; k <= spektrumN/2; k++ {
		f := float64(k) * binHz
		if f > 7500 {
			break
		}
		r, i := real(a.fftT[k]), imag(a.fftT[k])
		p := r*r + i*i
		if f >= 40 {
			topBas += p
			if f < 300 {
				alcak += p
			}
		}
		if f >= 100 {
			top += p
			agirlik += p * f
			if f >= 2000 {
				yuksek += p
			}
		}
		if f >= 300 {
			logTop += math.Log(p + 1e-20)
			duzTop += p
			duzN++
		}
	}
	if top > 0 {
		o.YuksekOran = yuksek / top
		o.MerkezHz = agirlik / top
	}
	if topBas > 0 {
		o.AlcakOran = alcak / topBas
	}
	if duzN > 0 && duzTop > 0 {
		o.Duzluk = math.Exp(logTop/float64(duzN)) / (duzTop / float64(duzN))
	}
	return o, tepeA, sonumA
}

// vurusOlcutu, ozellikler alkis olcutlerini sagliyorsa bos doner; yoksa
// neden kodu ve aciklama.
func (a *Algilayici) vurusOlcutu(o Ozellikler) (string, string) {
	s := a.a
	switch {
	case o.TepeDbFS < s.MutlakMinDbFS:
		return "seviye_dusuk", fmt.Sprintf("tepe %.1f dBFS < %.1f", o.TepeDbFS, s.MutlakMinDbFS)
	case o.SNRDb < s.SNRMinDb:
		return "snr_dusuk", fmt.Sprintf("tabanın %.1f dB üstünde < %.1f", o.SNRDb, s.SNRMinDb)
	}
	return a.bicimOlcutu(o)
}

// bicimOlcutu, seviye disindaki (bicim) alkis olcutleridir.
func (a *Algilayici) bicimOlcutu(o Ozellikler) (string, string) {
	s := a.a
	switch {
	case o.YukselisDb < s.YukselisMinDb:
		return "yukselis_yavas", fmt.Sprintf("yükseliş %.1f dB < %.1f", o.YukselisDb, s.YukselisMinDb)
	case o.BaslangicMs > s.BaslangicMaxMs:
		return "tepe_gec", "ses başladıktan sonra büyümeye devam ediyor (konuşma/müzik)"
	case o.SonumMs > s.SonumMaxMs:
		return "uzun_kuyruk", fmt.Sprintf("tepeden -12 dB'ye inmesi %.0f ms > %.0f", o.SonumMs, s.SonumMaxMs)
	case o.KuyrukFarkiDb < s.KuyrukFarkiMinDb:
		return "devam_ediyor", fmt.Sprintf("45-125 ms sonrası tepeden yalnız %.1f dB düşük < %.1f (ardından ses sürüyor: hece, müzik)", o.KuyrukFarkiDb, s.KuyrukFarkiMinDb)
	case o.GenislikMs < s.GenislikMinMs:
		return "cok_kisa", fmt.Sprintf("-10 dB genişliği %.0f ms < %.0f (tık)", o.GenislikMs, s.GenislikMinMs)
	case o.GenislikMs > s.GenislikMaxMs:
		return "cok_genis", fmt.Sprintf("-10 dB genişliği %.0f ms > %.0f", o.GenislikMs, s.GenislikMaxMs)
	case o.AlcakOran > s.AlcakOranMax:
		return "alcak_frekans", fmt.Sprintf("40-300 Hz payı %.2f > %.2f (gümbür, kapı)", o.AlcakOran, s.AlcakOranMax)
	case o.YuksekOran < s.YuksekOranMin:
		return "tiz_az", fmt.Sprintf("2-7.5 kHz payı %.2f < %.2f", o.YuksekOran, s.YuksekOranMin)
	case o.Duzluk < s.DuzlukMin:
		return "tonal", fmt.Sprintf("spektral düzlük %.2f < %.2f (konuşma/nota)", o.Duzluk, s.DuzlukMin)
	case o.MerkezHz < s.MerkezMinHz || o.MerkezHz > s.MerkezMaxHz:
		return "merkez_disi", fmt.Sprintf("ağırlık merkezi %.0f Hz, aralık %.0f-%.0f", o.MerkezHz, s.MerkezMinHz, s.MerkezMaxHz)
	}
	return "", ""
}

// ciftOlcutu, iki alkisin cift sayilip sayilmayacagidir (sonrasi bekleme haric).
func (a *Algilayici) ciftOlcutu(ilk, ikinci *gecici) (string, string) {
	s := a.a
	if d := math.Abs(ilk.tepe - ikinci.tepe); d > s.SeviyeFarkiMaxDb {
		return "seviye_farki", fmt.Sprintf("alkışların seviye farkı %.1f dB > %.1f", d, s.SeviyeFarkiMaxDb)
	}
	onceAdim := int64(s.OnceSessizlikMs / adimMs)
	esik := math.Min(ilk.tepe, ikinci.tepe) - s.ArkaPlanFarkiMinDb
	// Yalniz alkislardan cok dusuk olmayan vuruslar sayilir (arkadaki
	// sessiz bir hece cifti bozmasin); alkisa yakin guclu vurus ise
	// AralikMaxMs icinde de cifti bozar (ucluden kalan cift, ritim).
	guclu := math.Min(ilk.tepe, ikinci.tepe) - s.SeviyeFarkiMaxDb
	oncePencere := math.Max(s.AralikMaxMs, a.ritimPenceresi(ilk, ikinci))
	for _, g := range a.geciciler {
		if g == ilk || g == ikinci || (g.tepe < esik && !g.bicimli) {
			continue
		}
		if g.adim > ilk.adim && g.adim < ikinci.adim {
			return "arada_vurus", "iki alkışın arasında başka vuruş var"
		}
		if g.adim < ilk.adim && float64(ilk.adim-g.adim)*adimMs <= oncePencere && (g.alkis || g.bicimli || g.tepe >= guclu) {
			return "once_alkis", fmt.Sprintf("ilk alkıştan önceki %.0f ms içinde alkışa yakın güçte vuruş var (üçlü/ritim)", oncePencere)
		}
		if g.adim >= ilk.adim-onceAdim && g.adim < ilk.adim {
			return "once_vurus", fmt.Sprintf("ilk alkıştan önceki %.0f ms içinde vuruş var (ritim)", s.OnceSessizlikMs)
		}
	}
	if m, ok := a.ortancaDb(ilk.adim-onceAdim, ilk.adim-2); ok && m > esik {
		return "once_ses", fmt.Sprintf("ilk alkıştan önce ortam %.1f dBFS (alkışlardan yeterince düşük değil)", m)
	}
	if m, ok := a.ortancaDb(ilk.sonumA+2, ikinci.adim-2); ok && m > esik {
		return "arka_plan_yuksek", fmt.Sprintf("alkışların arası %.1f dBFS (sürekli ses: konuşma/müzik)", m)
	}
	return "", ""
}

// sonrasiSessizMi, ikinci alkistan sonraki bekleme penceresinin ortamini denetler.
func (a *Algilayici) sonrasiSessizMi(c *cift, n int64) (string, string) {
	esik := math.Min(c.a.tepe, c.b.tepe) - a.a.ArkaPlanFarkiMinDb
	if m, ok := a.ortancaDb(c.b.sonumA+2, n); ok && m > esik {
		return "sonra_ses", fmt.Sprintf("ikinci alkıştan sonra ortam %.1f dBFS (sürekli ses)", m)
	}
	if a.aday != nil {
		tepe := sessizDb
		for i := a.aday.adim; i <= min(n, a.aday.adim+3); i++ {
			tepe = math.Max(tepe, a.db(i))
		}
		if tepe >= esik {
			return "ucuncu_vurus", "ikinci alkıştan sonra yeni vuruş başladı"
		}
	}
	return "", ""
}

// ritimPenceresi, iki alkisin araligina gore once/sonra bekleme suresidir (ms).
func (a *Algilayici) ritimPenceresi(ilk, ikinci *gecici) float64 {
	ar := float64(ikinci.adim-ilk.adim) * adimMs
	p := a.a.RitimKati * ar
	return math.Min(math.Max(p, a.a.SonraSessizlikMs), math.Max(a.a.RitimPencereMaxMs, a.a.SonraSessizlikMs))
}
