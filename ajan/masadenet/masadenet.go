// Paket masadenet, oturum parcasinin (tepsi; kullanici oturumu) sesli
// masaustu denetleyicisidir (Asama 7.5): cift alkis dinleyicisini (ajan/ses)
// calistirir, alkista yerel vekili (ajan/masavekil) ve masa penceresini
// (ajan/masa) acar, pencere kapaninca kaynaklari birakip dinlemeye doner;
// konsolun ajan basina ayarini (GET /masa/ayar, tunelden) okur, tepsiye ve
// servise durum bildirir. LocalSystem servisinde CALISMAZ: mikrofon, pencere
// ve vekil kullanici oturumundadir.
//
// Durum makinesi saftir (cekirdek.go); bu dosyadaki Denetleyici tek bir
// goroutine'de olaylari sirayla isler, eylemleri uygular ve sonuclarini
// yeniden olay olarak alir. Dis dunya (dinleyici, vekil, pencere, ayar
// okuma, kalici kayit, bildirim) arayuzlerle verilir; sinamada sahteleri
// kullanilir. Gercek Windows uygulamalari gercek_windows.go'dadir.
package masadenet

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/ses"
	"github.com/ubden/maestro/protokol"
)

var errCalismaZamaniYok = masa.ErrCalismaZamaniYok

// Dinleyici, calisan alkis dinleyicisidir (ses.Dinleyici).
type Dinleyici interface {
	Durdur()
	Durum() ses.Durum
}

// DinleyiciIstegi, dinleyicinin kurulus ayaridir.
type DinleyiciIstegi struct {
	// Hassasiyet, 1-10.
	Hassasiyet int
	// Mikrofon, konsolda secilen kayit aygitidir (bos: Windows
	// varsayilani). Takili degilse dinleyici varsayilana duser (ses.Durum.Yedek).
	Mikrofon MikrofonSecimi
}

// DinleyiciKurucu, dinleyiciyi baslatir; her cift alkista alkis cagrilir
// (bekletmemeli).
type DinleyiciKurucu func(i DinleyiciIstegi, alkis func()) (Dinleyici, error)

// Vekil, calisan yerel vekildir (masavekil.Vekil).
type Vekil interface {
	Adres() string
	Koken() string
	Kapat() error
}

// VekilKurucu, yerel vekili baslatir.
type VekilKurucu func() (Vekil, error)

// Pencere, masa penceresidir (masa.Pencere). Gizli kurulur; on denetim
// gecince Goster ile acilir. Gonder, sayfaya {"t": t, "veri": veri}
// iletisini yollar (Asama 8.3: masa_birak, masa_kamera_durum).
type Pencere interface {
	Goster() error
	Kapat() error
	Bitti() <-chan struct{}
	Gonder(t string, veri any) error
}

// Kamera, calisan kamera ile el kontrolu oturumudur (Asama 8.3 karari;
// kurulu urunde elkontrol.Oturum). Kapat kamerayi ve takibi kapatir, basili
// fare dugmelerini birakir ve bekletmemelidir (en cok birkac sn); Bitti
// oturum kendiliginden bitince (✕, kamera cikarildi, takip sureci oldu)
// kapanir. Beklet "dur" sozudur: el kontrolu BEKLEME'ye, dugmeler birakilir;
// kamera acik kalir (bekletmemeli).
type Kamera interface {
	Kapat() error
	Bitti() <-chan struct{}
	Beklet(neden string)
}

// KameraMikrofonu (bindirme; istege bagli): kamera oturumu masa
// penceresinin mikrofon durumunu ister (el penceresinin rozeti, halkanin
// Mikrofon dilimi). acik: sayfa dinliyor; el: el isaretiyle kapatildi.
// Bekletmemeli. elkontrol.Oturum karsilar.
type KameraMikrofonu interface {
	MasaMikrofonu(acik, el bool)
}

// KameraKurucu, kamera ile el kontrolunu acar ve kamera ile model calisinca
// (ya da hata, ctx bitince) doner. Acilan oturum el kontrolunu BEKLEME'de
// baslatir: fareyi ancak acik avuc (~0,4 sn) ETKIN yapar; ses yalniz
// kamerayi ve takibi acar. ilerleme (bos degil) uzun hazirligi bildirir
// ("hazirlaniyor": el takibi dosyalari ilk kez indiriliyor); bekletmemeli.
// Kurucu yoksa (nil; Windows disi, sinama) sayfanin istegi "yok" diye
// yanitlanir. ctx, Sureler.KameraAcilis ile sinirlidir ve acilis sirasinda
// kapatma istenirse (soz, pencere kapandi) iptal edilir.
type KameraKurucu func(ctx context.Context, ilerleme func(durum string)) (Kamera, error)

// PencereAyari, pencere kurucusuna verilenlerdir.
type PencereAyari struct {
	// Adres, sayfanin adresi (vekil adresi + "?masa=1"; gizli onek icerir).
	Adres string
	// Koken, vekilin kokeni: mikrofon izni, ileti ve gezinti yalniz buna.
	Koken string
	// Ileti, sayfanin pencere sahibine iletileridir (masa_kapat, masa_isaret).
	Ileti func(masa.Ileti)
}

// PencereKurucu, pencereyi gizli kurar.
type PencereKurucu func(PencereAyari) (Pencere, error)

// Kayit, kullanici basina kalici yerel durumdur.
type Kayit struct {
	// YerelDuraklat, tepsiden duraklatildi (konsolun ayarindan once gelir).
	YerelDuraklat bool `json:"yerel_duraklat"`
	// Ajan, son ayarin ait oldugu ajan kimligi.
	Ajan string `json:"ajan,omitempty"`
	// Destek: "var" (merkez tuneli destekliyor), "yok" ya da bos.
	Destek string `json:"destek,omitempty"`
	// Konsol, konsolun son bilinen ayari.
	Konsol *MerkezAyari `json:"konsol,omitempty"`
	// Izin, merkezin son bildirdigi izinlerdir (cevrimdisi da
	// gecerli: konusma kapaliysa mikrofon acilmaz).
	Izin *protokol.AjanIzinleri `json:"izin,omitempty"`
	// Zaman, son yazim.
	Zaman time.Time `json:"zaman,omitzero"`
}

// Kayitci, kalici yerel durumu okur ve yazar.
type Kayitci interface {
	Oku() (Kayit, error)
	Yaz(Kayit) error
}

// Sureler, denetleyicinin sureleridir; sifir alanlar varsayilandir.
type Sureler struct {
	// VekilBekleme, pencere kapandiktan sonra vekilin acik kaldigi sure.
	VekilBekleme time.Duration
	// AyarAraligi, konsol ayarinin bostayken okunma araligi.
	AyarAraligi time.Duration
	// AyarAraligiDestekYok, merkez tuneli desteklemezken yeniden deneme araligi.
	AyarAraligiDestekYok time.Duration
	// GeriCekilmeEnAz / EnCok, ayar okunamayinca yeniden deneme araligi.
	GeriCekilmeEnAz, GeriCekilmeEnCok time.Duration
	// DinleyiciYoklama, dinleyici durumunun (aygit, hata) okunma araligi.
	DinleyiciYoklama time.Duration
	// OnDenetim, pencere acilirken ayar okuma (bilet + tunel) icin en uzun sure.
	OnDenetim time.Duration
	// AlkisKorumasi, AlkisGeriBakis, SesKuyrugu: pencere acikken cift
	// alkisla kapatmanin kurali (AlkisKurali; Asama 8.3 karari).
	AlkisKorumasi, AlkisGeriBakis, SesKuyrugu time.Duration
	// VedaBekleme, alkisla kapatmada sayfanin vedayi bitirip masa_kapat
	// yollamasi icin en uzun sure; dolunca pencere yine de kapanir.
	VedaBekleme time.Duration
	// KameraAcilis, kamera kurucusunun en uzun suresi (ilk acilista ~23 MB
	// el takibi dosyasi indirilir; sonra kamera ve model).
	KameraAcilis time.Duration
	// MikrofonListesi, etkin kayit aygitlarinin yeniden okunma
	// araligi (konsoldaki secim listesi; yeni takilan aygit en gec bu kadar
	// sonra gorunur).
	MikrofonListesi time.Duration
}

// VarsayilanSureler, kurulu ajanin sureleridir.
var VarsayilanSureler = Sureler{
	VekilBekleme:         60 * time.Second,
	AyarAraligi:          60 * time.Second,
	AyarAraligiDestekYok: 10 * time.Minute,
	GeriCekilmeEnAz:      5 * time.Second,
	GeriCekilmeEnCok:     60 * time.Second,
	DinleyiciYoklama:     5 * time.Second,
	OnDenetim:            15 * time.Second,
	AlkisKorumasi:        VarsayilanAlkisKurali.Koruma,
	AlkisGeriBakis:       VarsayilanAlkisKurali.GeriBakis,
	SesKuyrugu:           VarsayilanAlkisKurali.SesKuyrugu,
	VedaBekleme:          10 * time.Second,
	KameraAcilis:         3 * time.Minute,
	MikrofonListesi:      30 * time.Second,
}

// Ayar, denetleyicinin bagimliliklaridir. Dinleyici, Vekil, Pencere ve
// AyarOku zorunludur.
type Ayar struct {
	Dinleyici DinleyiciKurucu
	Vekil     VekilKurucu
	Pencere   PencereKurucu
	// AyarOku, konsolun ayarini tunelden okur (bilet onbellegiyle; bkz.
	// AyarOkuyucu). Hata siniflari: ErrMerkezDesteklemiyor, ErrAjanMasaKapali,
	// ErrUlasilamadi.
	AyarOku func(ctx context.Context) (MerkezAyari, error)
	// GirisDenetle (bos olabilir; Asama 7.5 duzeltmesi), on denetimde
	// AyarOku ile ayni anda sayfanin girisini ister ve yolda degisip
	// degismedigini denetler (GirisDenetleyici). ErrSayfaDegisti donerse
	// pencere gosterilmez; diger hatalar yalniz gunluge yazilir. Ilk donus
	// degeri gunluk icin kisa ozettir.
	GirisDenetle func(ctx context.Context) (string, error)
	// BiletUnut (bos olabilir), bilet onbellegini bosaltir (merkez koptu).
	BiletUnut func()
	// Kayitci (bos olabilir), kalici yerel durumdur.
	Kayitci Kayitci
	// Bildir (bos olabilir), kisa tepsi bildirimidir.
	Bildir func(metin string)
	// Durum (bos olabilir), her durum degisiminde cagrilir (tepsi, servis);
	// denetleyicinin goroutine'inde: bekletmemeli.
	Durum func(Durum)
	// Gunluk (bos olabilir).
	Gunluk *log.Logger
	// Sureler (sifir alanlar varsayilan).
	Sureler Sureler
	// Kamera (bos olabilir; Asama 8.3), kamera ile el kontrolunun kurucusu
	// (kurulu urunde elkontrol.UrunAc). Bossa kamera hic acilmaz ve sayfanin
	// istegi "yok" diye yanitlanir.
	Kamera KameraKurucu
	// Mikrofonlar (bos olabilir), etkin kayit aygitlarini okur
	// (kurulu urunde GercekMikrofonlar; salt okunur). Liste bilgi.masa ile
	// merkeze gider, konsolda alkis mikrofonu secilir. Bekletebilir (ayri
	// goroutine'de, Sureler.MikrofonListesi araliginda cagrilir).
	Mikrofonlar func() ([]protokol.MikrofonBilgisi, error)
}

// Durum, denetleyicinin disariya bildirdigi durumdur (karsilastirilabilir).
type Durum struct {
	// Kip, protokol.MasaDurum* kodudur; Aciklama Turkce tek satirdir.
	Kip, Aciklama string
	// Dinliyor: alkis dinleyicisi calisiyor (mikrofonu yakaliyor ya da aciyor).
	Dinliyor bool
	// Pencere: masa penceresi aciliyor, acik ya da kapaniyor.
	Pencere bool
	// Mikrofon: ajan su an mikrofonu kullaniyor (dinleyici ya da sayfa).
	Mikrofon bool
	// Kamera: kamera ile el kontrolu acik (ya da aciliyor). Varsayilan
	// kapali; yalniz pencere acikken sesle acilir, pencereyle kapanir.
	Kamera bool
	// KameraVar: bu ajanda kamera ile el kontrolu var (Ayar.Kamera).
	KameraVar bool
	// Duraklatildi: tepsiden yerel olarak duraklatildi.
	Duraklatildi bool
	// Acilabilir: "Pencereyi ac" su an anlamli.
	Acilabilir bool
	// Hassasiyet, dinleyicinin (istenen) hassasiyeti 1-10.
	Hassasiyet int
	// KonsolVar / KonsolDinleme, konsolun son bilinen dinleme ayari.
	KonsolVar, KonsolDinleme bool
	// IzinVar / IzinMasa / IzinDinleme / IzinEl, merkezin son
	// bildirdigi izinler (tepsi menusu: merkez izni ust sinirdir).
	IzinVar, IzinMasa, IzinDinleme, IzinEl bool
	// SonAcilis, son pencere acilisinin suresi (alkis ya da istek → gosterim).
	SonAcilis time.Duration
	// Acilis, bu calismada kac kez acildigi.
	Acilis int
	// Mikrofon secimi ve sessiz mikrofon uyarisi.
	// MikAygit, alkis dinleyicisinin su an dinledigi aygit (calisirken).
	MikAygit string
	// MikSecim, konsolun secimi (aygit adi; bos: Windows varsayilani).
	MikSecim string
	// MikYedek: secili aygit takili degil; Windows varsayilani dinleniyor.
	MikYedek bool
	// MikSessiz: dinleyici calisiyor ama mikrofon ses vermiyor (MikSessizMetni).
	MikSessiz bool
	// MikTaban, son tam saniyenin gurultu tabani (dBFS, yuvarlanmis);
	// MikTabanVar olculdu mu.
	MikTaban    int
	MikTabanVar bool
	// Mikrofonlar, son okunan etkin kayit aygitlaridir (yalniz icerik
	// degisince yeni isaretci; okunmalidir, degistirilmemeli).
	Mikrofonlar *[]protokol.MikrofonBilgisi
}

// Bilgi, durumun bilgi.masa karsiligidir (acik: servisin masa ayari).
func (d Durum) Bilgi() protokol.MasaBilgisi {
	b := protokol.MasaBilgisi{Acik: d.Kip != protokol.MasaDurumKapali, Dinleme: d.Dinliyor, Pencere: d.Pencere, Mikrofon: d.Mikrofon, Kamera: d.Kamera, Durum: d.Kip,
		YerelDuraklat: d.Duraklatildi, MikrofonAdi: d.MikAygit, MikrofonYedek: d.MikYedek, MikrofonSessiz: d.MikSessiz}
	if d.Mikrofonlar != nil {
		b.Mikrofonlar = append([]protokol.MikrofonBilgisi(nil), (*d.Mikrofonlar)...)
	}
	return b
}

// ServisBilgisi, servisin oturum borusundan bildirdigi durumdur.
type ServisBilgisi struct {
	// Bagli, oturum borusu bagli (false: diger alanlar gecersiz).
	Bagli bool
	// MasaKapali, servisin masa ayari kapali.
	MasaKapali bool
	// MerkezBagli, ajan merkeze bagli.
	MerkezBagli bool
	// Ajan, ajan kimligi.
	Ajan string
	// Kilitli (bos olabilir), servisin bu oturum icin bildirdigi kilit;
	// yalniz oturum izleyicisi (WTS) kurulamadiysa verilir.
	Kilitli *bool
	// Izinler (bos olabilir), merkezin izinleridir.
	Izinler *protokol.AjanIzinleri
}

// Ic olaylar (aktorun kendi kaynaklariyla ilgili).
type (
	iPencereHazir struct {
		kimlik  int
		p       Pencere
		o       oPencereHazir
		baslama time.Time
		sure    [2]time.Duration // pencere, on denetim
	}
	iPencereBitti struct{ kimlik int }
	iSayfa        struct {
		kimlik int
		o      any
	}
	iKameraHazir struct {
		kimlik int
		k      Kamera
		err    error
	}
	iKameraBitti    struct{ kimlik int }
	iKameraIlerleme struct {
		kimlik int
		durum  string
	}
	iDinleyiciYokla struct{}
	iDurum          struct{ k chan Durum }
	iMikrofonZamani struct{}
)

// Denetleyici, calisan masa denetleyicisidir.
type Denetleyici struct {
	a       Ayar
	olaylar chan any
	bitti   chan struct{}
	durBir  sync.Once

	// Yalniz aktor goroutine'i.
	c           cekirdek
	dinleyici   Dinleyici
	vekil       Vekil
	pencere     Pencere
	pkimlik     int
	vekilT      *time.Timer
	ayarT       *time.Timer
	geri        time.Duration
	yoklaT      *time.Ticker
	yoklaDur    chan struct{}
	son         Durum
	sonAcilis   time.Duration
	acilisSay   int
	alkisAni    time.Time
	sonBildir   map[string]time.Time
	acilisIste  time.Time
	kapatmaT    *time.Timer
	kamera      Kamera
	kkimlik     int                // kamera acilisi/izleyicisi kimligi (kapatinca artar; gec gelen sonuc eskir)
	kameraIptal context.CancelFunc // suren kamera acilisinin iptali (kapatma istenince)
	acilisNeden string             // suren pencere acilisinin nedeni (AcilisAlkis ...)
	mikT        *time.Timer        // mikrofon listesinin sonraki okunmasi
	mikHata     string             // son liste okuma hatasi (yalniz degisince gunluge)

	alkisMu  sync.Mutex
	alkisSon time.Time
}

// Baslat, denetleyiciyi baslatir: kalici durumu okur, servisin ilk durumunu
// bekler (o gelmeden dinlemez).
func Baslat(a Ayar) *Denetleyici {
	s := VarsayilanSureler
	if a.Sureler.VekilBekleme > 0 {
		s.VekilBekleme = a.Sureler.VekilBekleme
	}
	if a.Sureler.AyarAraligi > 0 {
		s.AyarAraligi = a.Sureler.AyarAraligi
	}
	if a.Sureler.AyarAraligiDestekYok > 0 {
		s.AyarAraligiDestekYok = a.Sureler.AyarAraligiDestekYok
	}
	if a.Sureler.GeriCekilmeEnAz > 0 {
		s.GeriCekilmeEnAz = a.Sureler.GeriCekilmeEnAz
	}
	if a.Sureler.GeriCekilmeEnCok > 0 {
		s.GeriCekilmeEnCok = a.Sureler.GeriCekilmeEnCok
	}
	if a.Sureler.DinleyiciYoklama > 0 {
		s.DinleyiciYoklama = a.Sureler.DinleyiciYoklama
	}
	if a.Sureler.OnDenetim > 0 {
		s.OnDenetim = a.Sureler.OnDenetim
	}
	if a.Sureler.AlkisKorumasi > 0 {
		s.AlkisKorumasi = a.Sureler.AlkisKorumasi
	}
	if a.Sureler.AlkisGeriBakis > 0 {
		s.AlkisGeriBakis = a.Sureler.AlkisGeriBakis
	}
	if a.Sureler.SesKuyrugu > 0 {
		s.SesKuyrugu = a.Sureler.SesKuyrugu
	}
	if a.Sureler.VedaBekleme > 0 {
		s.VedaBekleme = a.Sureler.VedaBekleme
	}
	if a.Sureler.KameraAcilis > 0 {
		s.KameraAcilis = a.Sureler.KameraAcilis
	}
	if a.Sureler.MikrofonListesi > 0 {
		s.MikrofonListesi = a.Sureler.MikrofonListesi
	}
	a.Sureler = s
	d := &Denetleyici{a: a, olaylar: make(chan any, 64), bitti: make(chan struct{}), geri: s.GeriCekilmeEnAz, sonBildir: map[string]time.Time{}}
	d.c.kural = AlkisKurali{Koruma: s.AlkisKorumasi, GeriBakis: s.AlkisGeriBakis, SesKuyrugu: s.SesKuyrugu}
	d.c.kameraVar = a.Kamera != nil
	if a.Kayitci != nil {
		if k, err := a.Kayitci.Oku(); err == nil {
			d.c.yerelDuraklat = k.YerelDuraklat
			d.c.ajan = k.Ajan
			switch k.Destek {
			case "var":
				d.c.destek = destekVar
			case "yok":
				d.c.destek = destekYok
			}
			if k.Konsol != nil {
				kk := *k.Konsol
				d.c.konsol = &kk
			}
			if k.Izin != nil {
				iz := *k.Izin
				d.c.izin = &iz
			}
		} else {
			d.yaz("masa kaydı okunamadı (varsayılanlar): %v", err)
		}
	}
	d.son = d.durum()
	go d.dongu()
	return d
}

func (d *Denetleyici) yaz(bicim string, arg ...any) {
	if d.a.Gunluk != nil {
		d.a.Gunluk.Printf("masa: "+bicim, arg...)
	}
}

// yolla, olayi kuyruga koyar (bloklamaz; kuyruk doluysa atar).
func (d *Denetleyici) yolla(o any) {
	select {
	case d.olaylar <- o:
	case <-d.bitti:
	default:
		d.yaz("olay kuyruğu dolu; %T atıldı", o)
	}
}

// yollaBekle, olayi kuyruga koyar (denetleyici durana dek bekler).
func (d *Denetleyici) yollaBekle(o any) {
	select {
	case d.olaylar <- o:
	case <-d.bitti:
	}
}

// ServisDurumu, servisten gelen durumu bildirir.
func (d *Denetleyici) ServisDurumu(s ServisBilgisi) {
	d.yollaBekle(oServis{bagli: s.Bagli, masaKapali: s.MasaKapali, merkezBagli: s.MerkezBagli, ajan: s.Ajan, kilitli: s.Kilitli, izinler: s.Izinler})
}

// Ac, pencereyi alkissiz acar (tepsi menusu "Pencereyi aç").
func (d *Denetleyici) Ac() { d.AcNedenli(AcilisTepsi) }

// AcNedenli, pencereyi alkissiz acar; neden (AcilisTepsi,
// AcilisGelistirme ...) istek ve acilis satirlarinda gunluge yazilir.
func (d *Denetleyici) AcNedenli(neden string) {
	d.yaz("pencere açma isteği (neden: %s)", neden)
	d.yollaBekle(oElleAc{neden: neden})
}

// Kapat, pencereyi kapatir (tepsi menusu "Pencereyi kapat").
func (d *Denetleyici) Kapat() { d.yollaBekle(oElleKapat{}) }

// KameraKapat, kamera ile el kontrolunu kapatir, pencere acik kalir (tepsi
// menusu "Kamerayı kapat"; Asama 8.3).
func (d *Denetleyici) KameraKapat() { d.yollaBekle(oElleKameraKapat{}) }

// Duraklat, yerel duraklatmayi acar ya da kapatir (kalicidir).
func (d *Denetleyici) Duraklat(acik bool) { d.yollaBekle(oYerelDuraklat{acik: acik}) }

// Kilit, oturumun kilit (ya da baglanti kopmasi) durumunu bildirir.
func (d *Denetleyici) Kilit(kilitli bool) { d.yollaBekle(oKilit{kilitli: kilitli}) }

// SayfaDegisti (Asama 7.5 duzeltmesi), vekilin merkezden gelen sayfayi
// yolda degismis buldugunu bildirir (masavekil.Ayar.Donusum): pencere
// aciksa kapatilir ve bildirilir. Bekletmez.
func (d *Denetleyici) SayfaDegisti(neden string) {
	d.yaz("sayfa yolda değiştirilmiş: %s", neden)
	d.yolla(oSayfaDegisti{})
}

// ElMikrofon (bindirme), kamera ile el kontrolunun mikrofon
// isaretidir (basparmak asagi: acik false; yukari: true): pencere ve kamera
// aciksa sayfaya masa_mik yollanir; sayfa konusma tanimaya ses gondermeyi
// birakir (ya da yeniden baslar). Cift alkis dinleyicisi bundan etkilenmez.
// Bekletmez; sonuc sayfanin masa_isaret'iyle KameraMikrofonu'na doner.
func (d *Denetleyici) ElMikrofon(acik bool, neden string) error {
	d.yolla(oElMik{acik: acik, neden: neden})
	return nil
}

// ElEtkinlik (bindirme), el kontrolunun etkin oldugunu bildirir: pencere ve
// kamera aciksa sayfanin sessizlik sayaci sifirlanir (masa_etkinlik).
func (d *Denetleyici) ElEtkinlik() { d.yolla(oElEtkinlik{}) }

// Alkis, dinleyicinin yerine cift alkis bildirir (sinama ve gelistirme).
func (d *Denetleyici) Alkis() { d.alkis() }

func (d *Denetleyici) alkis() {
	an := time.Now()
	d.alkisMu.Lock()
	d.alkisSon = an
	d.alkisMu.Unlock()
	d.yolla(oAlkis{an: an})
}

// Durum, su anki durumdur.
func (d *Denetleyici) Durum() Durum {
	k := make(chan Durum, 1)
	select {
	case d.olaylar <- iDurum{k: k}:
	case <-d.bitti:
		return d.son
	}
	select {
	case s := <-k:
		return s
	case <-d.bitti:
		return d.son
	}
}

// Bitti, denetleyici durunca kapanir.
func (d *Denetleyici) Bitti() <-chan struct{} { return d.bitti }

// Durdur, pencereyi kapatir, vekili ve dinleyiciyi birakir ve bitmesini
// (en cok 15 sn) bekler.
func (d *Denetleyici) Durdur() {
	d.durBir.Do(func() { d.yollaBekle(oDurdur{}) })
	select {
	case <-d.bitti:
	case <-time.After(15 * time.Second):
		d.yaz("denetleyici 15 sn içinde durmadı")
	}
}

func (d *Denetleyici) durum() Durum {
	g := d.c.gorunum()
	g.SonAcilis, g.Acilis = d.sonAcilis, d.acilisSay
	return g
}

func (d *Denetleyici) dongu() {
	defer close(d.bitti)
	d.ayarZamanla(d.a.Sureler.AyarAraligi)
	d.mikrofonOku()
	for o := range d.olaylar {
		var l []eylem
		switch o := o.(type) {
		case iDurum:
			o.k <- d.durum()
			continue
		case iMikrofonZamani:
			d.mikrofonOku()
			continue
		case oMikrofonlar:
			if o.hata != nil && o.hata.Error() != d.mikHata {
				d.yaz("kayıt aygıtları okunamadı (son liste korunuyor): %v", o.hata)
			}
			d.mikHata = ""
			if o.hata != nil {
				d.mikHata = o.hata.Error()
			}
			l = d.c.isle(o)
			if !d.c.kapanmak {
				d.mikT = time.AfterFunc(d.a.Sureler.MikrofonListesi, func() { d.yolla(iMikrofonZamani{}) })
			}
		case iPencereHazir:
			if o.kimlik != d.pkimlik || d.c.pencere != pAciliyor {
				if o.p != nil {
					go func() { _ = o.p.Kapat() }()
				}
				continue
			}
			d.pencere = o.p
			o.o.an = time.Now()
			l = d.c.isle(o.o)
			if d.c.pencere == pAcik {
				d.acilisSay++
				bas := d.acilisIste
				d.sonAcilis = time.Since(bas)
				d.yaz("pencere açıldı (neden: %s): %d ms (pencere kurulumu %d ms, ön denetim %d ms)", d.acilisNeden, d.sonAcilis.Milliseconds(), o.sure[0].Milliseconds(), o.sure[1].Milliseconds())
			}
		case iPencereBitti:
			if o.kimlik != d.pkimlik || d.pencere == nil {
				continue
			}
			l = d.c.isle(oPencereBitti{})
		case iSayfa:
			if o.kimlik != d.pkimlik {
				continue
			}
			l = d.c.isle(o.o)
		case iKameraHazir:
			if o.kimlik != d.kkimlik {
				// Bu arada kapatildi (pencere kapandi, "kapat" sozu): gec gelen oturum kapanir.
				if o.k != nil {
					_ = o.k.Kapat()
					d.yaz("kamera açılırken kapatma istendi; açılan oturum kapatıldı")
				}
				continue
			}
			d.kameraIptal = nil // acilis bitti (iptal islevi kurucunun goroutine'inde cagrilir)
			if o.err == nil && o.k != nil {
				d.kamera = o.k
				k, n := o.k, o.kimlik
				go func() {
					<-k.Bitti()
					d.yollaBekle(iKameraBitti{kimlik: n})
				}()
				d.yaz("kamera ve el kontrolü açıldı (el kontrolü BEKLEME'de; açık avuçla etkin olur)")
			} else if o.err == nil {
				o.err = errors.New("kamera kurucusu oturum vermedi")
			}
			l = d.c.isle(oKameraSonucu{hata: o.err})
		case iKameraBitti:
			if o.kimlik != d.kkimlik || d.kamera == nil {
				continue
			}
			d.kamera = nil
			l = d.c.isle(oKameraBitti{})
		case iKameraIlerleme:
			if o.kimlik != d.kkimlik {
				continue
			}
			l = d.c.isle(oKameraIlerleme{durum: o.durum})
		case iDinleyiciYokla:
			if d.dinleyici == nil {
				continue
			}
			s := d.dinleyici.Durum()
			l = d.c.isle(oDinleyiciDurumu{calisiyor: s.Calisiyor, hata: s.SonHata, aygit: s.Aygit, yedek: s.Yedek,
				sessiz: s.Ses.Vermiyor, taban: s.Ses.TabanDbFS, tabanVar: s.Ses.Olculdu, an: time.Now()})
		case oAyarZamani:
			l = d.c.isle(o)
			if len(l) == 0 || !icerir[eAyarOku](l) {
				d.ayarZamanla(d.a.Sureler.AyarAraligi)
			}
		case oAyarSonucu:
			l = d.c.isle(o)
			switch {
			case o.hata == nil:
				d.geri = d.a.Sureler.GeriCekilmeEnAz
				d.ayarZamanla(d.a.Sureler.AyarAraligi)
			case errors.Is(o.hata, ErrMerkezDesteklemiyor), errors.Is(o.hata, ErrMasaIzinYok):
				d.ayarZamanla(d.a.Sureler.AyarAraligiDestekYok)
			default:
				d.ayarZamanla(d.geri)
				d.geri = min(d.geri*2, d.a.Sureler.GeriCekilmeEnCok)
			}
		case oAlkis:
			d.alkisMu.Lock()
			d.alkisAni = d.alkisSon
			d.alkisMu.Unlock()
			l = d.c.isle(o)
		default:
			l = d.c.isle(o)
		}
		for _, e := range l {
			d.uygula(e)
		}
		if g := d.durum(); g != d.son {
			if g.Kip != d.son.Kip || g.Pencere != d.son.Pencere || g.Dinliyor != d.son.Dinliyor || g.Mikrofon != d.son.Mikrofon ||
				g.Duraklatildi != d.son.Duraklatildi || g.Kamera != d.son.Kamera {
				d.yaz("durum: %s (%s; pencere %s, dinleme %s, mikrofon %s, kamera %s%s)", g.Kip, g.Aciklama, evetHayir(g.Pencere), evetHayir(g.Dinliyor),
					evetHayir(g.Mikrofon), evetHayir(g.Kamera), map[bool]string{true: ", yerel duraklatıldı"}[g.Duraklatildi])
			}
			d.son = g
			if d.a.Durum != nil {
				d.a.Durum(g)
			}
		}
		if d.c.kapanmak && d.c.pencere == pKapali && !d.c.vekil && !d.c.dinleyici {
			d.temizle()
			return
		}
	}
}

func evetHayir(b bool) string {
	if b {
		return "var"
	}
	return "yok"
}

func icerir[T any](l []eylem) bool {
	for _, e := range l {
		if _, ok := e.(T); ok {
			return true
		}
	}
	return false
}

func (d *Denetleyici) temizle() {
	if d.vekilT != nil {
		d.vekilT.Stop()
	}
	if d.ayarT != nil {
		d.ayarT.Stop()
	}
	if d.kapatmaT != nil {
		d.kapatmaT.Stop()
	}
	if d.mikT != nil {
		d.mikT.Stop()
	}
	if d.kameraIptal != nil {
		d.kameraIptal()
		d.kameraIptal = nil
	}
	if d.kamera != nil { // olmamali (kapanis kamerayi once kapatir)
		_ = d.kamera.Kapat()
		d.kamera = nil
	}
	d.yoklaDurdur()
}

// mikrofonOku, etkin kayit aygitlarini ayri goroutine'de okur; sonuc
// oMikrofonlar olarak doner (bir sonraki okuma oradan zamanlanir).
func (d *Denetleyici) mikrofonOku() {
	if d.a.Mikrofonlar == nil {
		return
	}
	oku := d.a.Mikrofonlar
	go func() {
		l, err := oku()
		d.yollaBekle(oMikrofonlar{l: l, hata: err})
	}()
}

func (d *Denetleyici) ayarZamanla(sure time.Duration) {
	if d.ayarT != nil {
		d.ayarT.Stop()
	}
	d.ayarT = time.AfterFunc(sure, func() { d.yollaBekle(oAyarZamani{}) })
}

func (d *Denetleyici) yoklaDurdur() {
	if d.yoklaT != nil {
		d.yoklaT.Stop()
		close(d.yoklaDur)
		d.yoklaT, d.yoklaDur = nil, nil
	}
}

// uygula, tek eylemi gerceklestirir (aktor goroutine'i).
func (d *Denetleyici) uygula(e eylem) {
	switch e := e.(type) {
	case eDinleyiciBaslat:
		if d.dinleyici != nil {
			d.dinleyici.Durdur()
		}
		dn, err := d.a.Dinleyici(DinleyiciIstegi{Hassasiyet: e.hassasiyet, Mikrofon: e.mikrofon}, d.alkis)
		if err != nil {
			d.yaz("alkış dinleyicisi başlatılamadı: %v", err)
			d.dinleyici = nil
			d.c.isle(oDinleyiciDurumu{calisiyor: false, hata: err.Error()})
			return
		}
		d.dinleyici = dn
		mik := "Windows varsayılanı"
		if !e.mikrofon.Bos() {
			mik = "konsolda seçili: " + e.mikrofon.adi()
		}
		d.yaz("alkış dinleyicisi başladı (hassasiyet %d, mikrofon %s)", e.hassasiyet, mik)
		d.yoklaDurdur()
		d.yoklaT, d.yoklaDur = time.NewTicker(d.a.Sureler.DinleyiciYoklama), make(chan struct{})
		t, dur := d.yoklaT, d.yoklaDur
		go func() {
			for {
				select {
				case <-dur:
					return
				case <-t.C:
					d.yolla(iDinleyiciYokla{})
				}
			}
		}()
		// Ilk durum kisa sure sonra (aygit acildi mi).
		time.AfterFunc(300*time.Millisecond, func() { d.yolla(iDinleyiciYokla{}) })
	case eDinleyiciDurdur:
		d.yoklaDurdur()
		if d.dinleyici != nil {
			d.dinleyici.Durdur() // aygit birakilir (mikrofon isareti soner)
			d.dinleyici = nil
			d.yaz("alkış dinleyicisi durdu (mikrofon bırakıldı)")
		}
	case eVekilBaslat:
		v, err := d.a.Vekil()
		if err != nil {
			d.yaz("yerel vekil açılamadı: %v", err)
			d.vekil = nil
			return
		}
		d.vekil = v
	case eVekilKapat:
		if d.vekil != nil {
			v := d.vekil
			d.vekil = nil
			_ = v.Kapat()
			d.yaz("yerel vekil kapandı")
		}
	case eVekilZamanla:
		if d.vekilT != nil {
			d.vekilT.Stop()
		}
		d.vekilT = time.AfterFunc(d.a.Sureler.VekilBekleme, func() { d.yollaBekle(oVekilSuresi{}) })
	case eVekilZamanIptal:
		if d.vekilT != nil {
			d.vekilT.Stop()
			d.vekilT = nil
		}
	case ePencereAc:
		d.pkimlik++
		k, v := d.pkimlik, d.vekil
		d.acilisNeden = e.neden
		d.yaz("pencere açılıyor (neden: %s)", e.neden)
		d.alkisMu.Lock()
		bas := time.Now()
		if !d.alkisAni.IsZero() && time.Since(d.alkisAni) < 5*time.Second {
			bas = d.alkisAni // olcum alkistan baslar
		}
		d.alkisAni = time.Time{}
		d.alkisMu.Unlock()
		d.acilisIste = bas
		go d.pencereKur(k, v, bas)
	case ePencereGoster:
		p, k := d.pencere, d.pkimlik
		if p == nil {
			return
		}
		if err := p.Goster(); err != nil {
			d.yaz("pencere gösterilemedi: %v", err)
		}
		go func() {
			<-p.Bitti()
			d.yollaBekle(iPencereBitti{kimlik: k})
		}()
	case ePencereKapat:
		p := d.pencere
		d.pencere = nil
		if d.kapatmaT != nil { // alkisla kapatmanin veda suresi bu pencereye aitti
			d.kapatmaT.Stop()
			d.kapatmaT = nil
		}
		d.yaz("pencere kapanıyor (%s)", e.neden)
		go func() {
			if p != nil {
				_ = p.Kapat() // WebView2 surecleri kapanir (masa: is nesnesi)
			}
			d.yollaBekle(oPencereKapandi{})
		}()
	case eAyarOku:
		go func() {
			ctx, iptal := context.WithTimeout(context.Background(), 20*time.Second)
			defer iptal()
			a, err := d.a.AyarOku(ctx)
			if err != nil {
				d.yollaBekle(oAyarSonucu{hata: err})
				return
			}
			d.yollaBekle(oAyarSonucu{ayar: &a})
		}()
	case eBildir:
		if t, ok := d.sonBildir[e.metin]; ok && time.Since(t) < 10*time.Second {
			return
		}
		d.sonBildir[e.metin] = time.Now()
		d.yaz("bildirim: %s", e.metin)
		if d.a.Bildir != nil {
			d.a.Bildir(e.metin)
		}
	case eKaydet:
		if d.a.Kayitci == nil {
			return
		}
		k := Kayit{YerelDuraklat: d.c.yerelDuraklat, Ajan: d.c.ajan, Zaman: time.Now().UTC()}
		switch d.c.destek {
		case destekVar:
			k.Destek = "var"
		case destekYok:
			k.Destek = "yok"
		}
		if d.c.konsol != nil {
			kk := *d.c.konsol
			k.Konsol = &kk
		}
		if d.c.izin != nil {
			iz := *d.c.izin
			k.Izin = &iz
		}
		if err := d.a.Kayitci.Yaz(k); err != nil {
			d.yaz("masa kaydı yazılamadı: %v", err)
		}
	case eBiletUnut:
		if d.a.BiletUnut != nil {
			d.a.BiletUnut()
		}
	case eSayfaGonder:
		if d.pencere == nil {
			return
		}
		if err := d.pencere.Gonder(e.t, e.veri); err != nil {
			d.yaz("sayfaya %s yollanamadı: %v", e.t, err)
		}
	case eKapatmaZamanla:
		if d.kapatmaT != nil {
			d.kapatmaT.Stop()
		}
		d.kapatmaT = time.AfterFunc(d.a.Sureler.VedaBekleme, func() { d.yollaBekle(oKapatmaSuresi{}) })
	case eGunluk:
		d.yaz("%s", e.metin)
	case eKameraAc:
		d.kkimlik++
		n, kur := d.kkimlik, d.a.Kamera
		if kur == nil { // cekirdek kameraVar'a bakar; yine de
			d.yolla(iKameraHazir{kimlik: n, err: errors.New("bu ajanda kamera ile kontrol yok")})
			return
		}
		if d.kameraIptal != nil {
			d.kameraIptal()
		}
		ctx, iptal := context.WithTimeout(context.Background(), d.a.Sureler.KameraAcilis)
		d.kameraIptal = iptal
		d.yaz("kamera açılıyor (sayfanın sesli isteği)")
		go func() {
			defer iptal()
			k, err := kur(ctx, func(durum string) { d.yolla(iKameraIlerleme{kimlik: n, durum: durum}) })
			select {
			case d.olaylar <- iKameraHazir{kimlik: n, k: k, err: err}:
			case <-d.bitti:
				if k != nil {
					_ = k.Kapat()
				}
			}
		}()
	case eKameraKapat:
		d.kkimlik++ // bekleyen acilis ve izleyici eskir
		if d.kameraIptal != nil {
			d.kameraIptal() // suren acilis (indirme, pencere, kamera) birakilir
			d.kameraIptal = nil
		}
		if d.kamera != nil {
			k := d.kamera
			d.kamera = nil
			if err := k.Kapat(); err != nil {
				d.yaz("kamera kapatılırken: %v", err)
			}
			d.yaz("kamera ve el kontrolü kapandı (%s)", e.neden)
		}
	case eKameraBeklet:
		if d.kamera != nil {
			d.kamera.Beklet(e.neden)
		}
	case eKameraMik:
		if km, ok := d.kamera.(KameraMikrofonu); ok && d.kamera != nil {
			km.MasaMikrofonu(e.acik, e.el)
		}
	}
}

// pencereKur, pencereyi gizli kurar ve ayni anda on denetimi (bilet + tunel
// + panel: GET /masa/ayar) yapar; ikisi bitince sonucu olay olarak yollar.
func (d *Denetleyici) pencereKur(k int, v Vekil, bas time.Time) {
	sonuc := iPencereHazir{kimlik: k, baslama: bas}
	if v == nil {
		sonuc.o.pencereHata = errors.New("yerel vekil açılamadı")
		d.yollaBekle(sonuc)
		return
	}
	type onDenetim struct {
		s    oAyarSonucu
		sure time.Duration
	}
	ayarK := make(chan onDenetim, 1)
	type girisSonucu struct {
		ozet string
		err  error
	}
	girisK := make(chan girisSonucu, 1)
	go func() {
		t0 := time.Now()
		ctx, iptal := context.WithTimeout(context.Background(), d.a.Sureler.OnDenetim)
		defer iptal()
		if d.a.GirisDenetle != nil {
			// Sayfanin girisi ayar okumayla ayni anda (bilet onbellekten).
			go func() {
				o, err := d.a.GirisDenetle(ctx)
				girisK <- girisSonucu{o, err}
			}()
		} else {
			girisK <- girisSonucu{}
		}
		a, err := d.a.AyarOku(ctx)
		switch g := <-girisK; {
		case g.err != nil && errors.Is(g.err, ErrSayfaDegisti):
			d.yaz("ön denetim: %v (%s)", g.err, g.ozet)
			ayarK <- onDenetim{oAyarSonucu{hata: g.err}, time.Since(t0)}
			return
		case g.err != nil:
			d.yaz("ön denetim: sayfa girişi denetlenemedi (yok sayıldı): %v", g.err)
		case g.ozet != "":
			d.yaz("ön denetim: sayfa girişi yolda değişmemiş (özet ya da iz denetimi geçti; %s)", g.ozet)
		}
		if err != nil {
			d.yaz("ön denetim başarısız: %v", err)
			ayarK <- onDenetim{oAyarSonucu{hata: err}, time.Since(t0)}
			return
		}
		ayarK <- onDenetim{oAyarSonucu{ayar: &a}, time.Since(t0)}
	}()
	t0 := time.Now()
	p, err := d.a.Pencere(PencereAyari{Adres: v.Adres() + "?masa=1", Koken: v.Koken(), Ileti: d.sayfaIletisi(k)})
	sonuc.sure[0] = time.Since(t0)
	if err != nil {
		d.yaz("pencere kurulamadı: %v", err)
	}
	od := <-ayarK
	a := od.s
	sonuc.sure[1] = od.sure
	if err != nil {
		p = nil
	}
	sonuc.p = p
	sonuc.o = oPencereHazir{pencereHata: err, ayar: a.ayar, ayarHata: a.hata}
	d.yollaBekle(sonuc)
}

// sayfaIletisi, sayfanin pencere sahibine iletilerini olaya cevirir.
// Sayfa {t:"masa_kapat", tur:"masa_kapat", veri:{neden}} ve
// {t:"masa_isaret", veri:{mik, kamera, el}} yollar; Asama 8.3'ten beri
// {t:"masa_yetenek", veri:{birak}} (vedali kapanisi bilir),
// {t:"masa_kamera", veri:{ac, neden}} ("kamera ile kontrolu ac/kapat"
// sozu), {t:"masa_el", veri:{dur, neden}} (kamera acikken "dur" sozu: el
// kontrolu BEKLEME'ye) ve pencereye eklenen SesBetigi {t:"masa_ses",
// veri:{caliyor}}.
func (d *Denetleyici) sayfaIletisi(k int) func(masa.Ileti) {
	return func(i masa.Ileti) {
		switch i.T {
		case "masa_ses":
			var v struct {
				Caliyor bool `json:"caliyor"`
			}
			if json.Unmarshal(i.Veri, &v) == nil {
				d.yolla(iSayfa{kimlik: k, o: oSayfaSes{caliyor: v.Caliyor, an: time.Now()}})
			}
		case "masa_yetenek":
			var v struct {
				Birak bool `json:"birak"`
			}
			if json.Unmarshal(i.Veri, &v) == nil {
				d.yolla(iSayfa{kimlik: k, o: oSayfaYetenek{birak: v.Birak}})
			}
		case "masa_kamera":
			var v struct {
				Ac    bool   `json:"ac"`
				Neden string `json:"neden"`
			}
			if json.Unmarshal(i.Veri, &v) == nil {
				d.yolla(iSayfa{kimlik: k, o: oSayfaKamera{ac: v.Ac, neden: kisalt(v.Neden, 32)}})
			}
		case "masa_el":
			var v struct {
				Dur   bool   `json:"dur"`
				Neden string `json:"neden"`
			}
			if json.Unmarshal(i.Veri, &v) == nil && v.Dur {
				d.yolla(iSayfa{kimlik: k, o: oSayfaEl{dur: true, neden: kisalt(v.Neden, 32)}})
			}
		case "masa_kapat":
			var v struct {
				Neden string `json:"neden"`
			}
			_ = json.Unmarshal(i.Veri, &v)
			if len(v.Neden) > 32 {
				v.Neden = v.Neden[:32]
			}
			d.yolla(iSayfa{kimlik: k, o: oSayfaKapat{neden: v.Neden}})
		case "masa_isaret":
			var v struct {
				Mik   bool `json:"mik"`
				MikEl bool `json:"mik_el"` // bindirme: el isaretiyle kapatildi
			}
			if json.Unmarshal(i.Veri, &v) == nil {
				d.yolla(iSayfa{kimlik: k, o: oSayfaMik{mik: v.Mik, el: v.MikEl}})
			}
		}
	}
}
