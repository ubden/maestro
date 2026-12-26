//go:build windows && (amd64 || arm64)

package ses

import (
	"errors"
	"runtime"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Dinleyici, varsayilan kayit aygitini dinleyen cift alkis algilayicisidir.
// Yontemleri her goroutine'den cagrilabilir.
type Dinleyici struct {
	a   DinleyiciAyari
	alg *Algilayici

	mu    sync.Mutex
	durum Durum

	duraklat atomic.Bool
	dur      atomic.Bool
	// uyandir, Duraklat/Surdur/Durdur'un yakalama dongusunu uyandirdigi
	// kanaldir. Bekleme Win32 olayi yerine Go kanalinda yapilir: kilitli is
	// parcaciginin sik bloklayan sistem cagrisi Go calisma zamaninin sysmon
	// dongusunu her seferinde 20 mikrosaniyelik yoklamaya dondurup bosta
	// CPU harcatiyordu.
	uyandir chan struct{}
	bitti   chan struct{}

	zamanKaydir time.Duration // yeniden acmalarda akis zamani surer
	// sonYedek, son acilista secili aygit yerine varsayilan acildi mi
	// (gecisler bir kez gunluge yazilir; yalniz yakalama goroutine'i).
	sonYedek, yedekBilinir bool
}

// Sureler.
const (
	// bosaltmaAraligi: akis olay gudumlu kurulur (WASAPI her 10 ms'lik
	// donemde olayi isaretler), ama paketler 50 ms'de bir toplu bosaltilir.
	// Her donemde uyanmak (100/sn) kilitli is parcacigi ve Go zamanlayicisi
	// yuzunden bu makinede bir cekirdegin ~%1.3'unu yiyordu; toplu
	// bosaltmada tampon 200 ms oldugu icin veri kaybolmaz, algilama zaten
	// en az 500 ms bekler.
	bosaltmaAraligi  = 50 * time.Millisecond
	aygitYoklama     = 2 * time.Second        // varsayilan aygit denetimi
	durgunlukSuresi  = 3 * time.Second        // paket gelmezse yeniden ac
	uykuEsigi        = 3 * time.Second        // dongu bu kadar uyumussa (sistem uykusu) yeniden ac
	tamponSuresi     = 200 * time.Millisecond // paylasimli tampon
	geriCekilmeEnAz  = time.Second
	geriCekilmeEnCok = 30 * time.Second
)

var (
	errAygitDegisti = errors.New("varsayılan kayıt aygıtı değişti")
	errDurgun       = errors.New("akış durdu (paket gelmiyor)")
	errUyku         = errors.New("sistem uykudan döndü")
	errSeciliGeldi  = errors.New("seçili mikrofon yeniden takıldı")
	errSeciliGitti  = errors.New("seçili mikrofon çıkarıldı")
)

// Baslat, dinleyiciyi baslatir. Aygit acilamasa da doner; acilis
// arka planda geri cekilerek denenir, durum SonHata'da gorunur.
func Baslat(a DinleyiciAyari) (*Dinleyici, error) {
	if a.Algilayici.Hassasiyet == 0 {
		a.Algilayici = VarsayilanAyarlar(5)
	}
	d := &Dinleyici{a: a, alg: YeniAlgilayici(a.Algilayici), uyandir: make(chan struct{}, 1), bitti: make(chan struct{})}
	if a.Aciklama != nil {
		d.alg.Aciklama(func(g Gerekce) {
			g.Zaman += d.zamanKaydir
			a.Aciklama(g)
		})
	}
	d.duraklat.Store(a.Duraklatilmis)
	d.durum.Duraklatildi = a.Duraklatilmis
	d.durum.SeviyeDbFS, d.durum.TabanDbFS = sessizDb, sessizDb
	go d.dongu()
	return d, nil
}

// Duraklat, aygiti birakir (mikrofon kullanimda gorunmez); Surdur'e kadar
// ses islenmez. Asistanin kendi sesi calarken ya da sayfa mikrofonu
// kullanirken cagrilir (paylasimli kip ikisinin birlikte yakalamasina
// zaten izin verir; duraklatma yanki ve gereksiz is icindir).
func (d *Dinleyici) Duraklat() {
	d.duraklat.Store(true)
	d.durt()
}

// Surdur, duraklatilmis dinleyiciyi yeniden acar.
func (d *Dinleyici) Surdur() {
	d.duraklat.Store(false)
	d.durt()
}

// Durdur, dinleyiciyi kapatir ve aygitin birakilmasini bekler.
func (d *Dinleyici) Durdur() {
	if d.dur.CompareAndSwap(false, true) {
		d.durt()
	}
	<-d.bitti
}

// durt, yakalama dongusunu uyandirir (bloklamaz).
func (d *Dinleyici) durt() {
	select {
	case d.uyandir <- struct{}{}:
	default:
	}
}

// bekle, sure dolana ya da durtulene kadar bekler.
func (d *Dinleyici) bekle(sure time.Duration) {
	t := time.NewTimer(sure)
	defer t.Stop()
	select {
	case <-t.C:
	case <-d.uyandir:
	}
}

// Durum, anlik durumdur.
func (d *Dinleyici) Durum() Durum {
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.durum
}

func (d *Dinleyici) yaz(bicim string, arg ...any) {
	if d.a.Gunluk != nil {
		d.a.Gunluk.Printf("alkış dinleyicisi: "+bicim, arg...)
	}
}

func (d *Dinleyici) durumGuncelle(f func(*Durum)) {
	d.mu.Lock()
	f(&d.durum)
	d.mu.Unlock()
}

func (d *Dinleyici) dongu() {
	runtime.LockOSThread()
	defer close(d.bitti)
	if err := windows.CoInitializeEx(0, windows.COINIT_MULTITHREADED); err != nil {
		d.durumGuncelle(func(s *Durum) { s.SonHata = "COM başlatılamadı: " + err.Error() })
		return
	}
	defer windows.CoUninitialize()
	geri := geriCekilmeEnAz
	acilis := 0
	for !d.dur.Load() {
		if d.duraklat.Load() {
			d.durumGuncelle(func(s *Durum) { s.Duraklatildi, s.Calisiyor, s.Ses = true, false, SesDurumu{} })
			<-d.uyandir
			continue
		}
		d.durumGuncelle(func(s *Durum) { s.Duraklatildi = false })
		if acilis > 0 {
			d.durumGuncelle(func(s *Durum) { s.YenidenAcma++ })
		}
		acilis++
		err := d.oturum()
		d.durumGuncelle(func(s *Durum) {
			s.Calisiyor, s.Ses = false, SesDurumu{}
			if err != nil {
				s.SonHata = err.Error()
			}
		})
		switch {
		case err == nil:
			geri = geriCekilmeEnAz
		case errors.Is(err, errAygitDegisti), errors.Is(err, errUyku), errors.Is(err, errSeciliGeldi), errors.Is(err, errSeciliGitti):
			d.yaz("%v; yeniden açılıyor", err)
			geri = geriCekilmeEnAz
		default:
			d.yaz("%v; %v sonra yeniden denenecek", err, geri)
			d.bekle(geri)
			geri = min(geri*2, geriCekilmeEnCok)
		}
	}
}

// aygitAc, dinlenecek aygiti acar: secim bossa varsayilan; secili aygit
// takiliysa o (kimlikle, olmazsa ada gore); degilse varsayilan (yedek).
// Yedege dusme ve seciliye donme bir kez gunluge yazilir.
func (d *Dinleyici) aygitAc(num *comNesne) (*comNesne, bool, error) {
	s := d.a.Aygit
	if s.Bos() {
		a, err := varsayilanAygit(num)
		return a, false, err
	}
	if a := seciliAygit(num, s); a != nil {
		if d.yedekBilinir && d.sonYedek {
			d.yaz("seçili mikrofon yeniden takılı (%q); ona dönülüyor", s.adi())
		}
		d.sonYedek, d.yedekBilinir = false, true
		return a, false, nil
	}
	if !d.yedekBilinir || !d.sonYedek {
		d.yaz("seçili mikrofon takılı değil (%q); Windows'un varsayılan kayıt aygıtı dinleniyor, takılınca ona dönülecek", s.adi())
	}
	d.sonYedek, d.yedekBilinir = true, true
	a, err := varsayilanAygit(num)
	return a, true, err
}

// aygitDenetle, acik aygitin hala dogru aygit olup olmadigini yoklar:
// varsayilan dinlenirken varsayilan degistiyse errAygitDegisti; yedekteyken
// secili aygit takildiysa errSeciliGeldi; secili aygit dinlenirken o aygit
// etkin degilse errSeciliGitti (akis da genellikle once bozulur).
func (d *Dinleyici) aygitDenetle(num *comNesne, kimlik string, yedek bool) error {
	s := d.a.Aygit
	if !s.Bos() && !yedek {
		if a := aygitGetir(num, kimlik); a != nil {
			a.release()
			return nil
		}
		return errSeciliGitti
	}
	if yedek {
		if a := seciliAygit(num, s); a != nil {
			a.release()
			return errSeciliGeldi
		}
	}
	v, err := varsayilanAygit(num)
	if err != nil {
		if errors.Is(err, ErrAygitYok) {
			return err
		}
		return nil
	}
	yeni, _ := aygitKimligi(v)
	v.release()
	if yeni != "" && yeni != kimlik {
		return errAygitDegisti
	}
	return nil
}

// oturum, aygiti (aygitAc) acar ve durdurma/duraklatma, aygit degisimi
// ya da hata olana kadar yakalar. Durdurma ve duraklatmada nil doner.
func (d *Dinleyici) oturum() error {
	num, err := numaralandiriciKur()
	if err != nil {
		return err
	}
	defer num.release()
	aygit, yedek, err := d.aygitAc(num)
	if err != nil {
		return err
	}
	defer aygit.release()
	kimlik, err := aygitKimligi(aygit)
	if err != nil {
		return err
	}
	ad := aygitAdi(aygit)

	ist, bic, ham, bicimP, err := d.istemciKur(aygit)
	if err != nil {
		return err
	}
	defer ist.release()
	defer windows.CoTaskMemFree(unsafe.Pointer(bicimP))

	olay, err := windows.CreateEvent(nil, 0, 0, nil)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(olay)
	r, _, _ := syscall.SyscallN(ist.yontem(istOlayVer), uintptr(unsafe.Pointer(ist)), uintptr(olay))
	if err := hr(r, "SetEventHandle"); err != nil {
		return err
	}
	var yak *comNesne
	r, _, _ = syscall.SyscallN(ist.yontem(istHizmet), uintptr(unsafe.Pointer(ist)), uintptr(unsafe.Pointer(&iidIAudioCaptureClient)), uintptr(unsafe.Pointer(&yak)))
	if err := hr(r, "GetService(IAudioCaptureClient)"); err != nil {
		return err
	}
	defer yak.release()
	don, err := yeniDonusturucu(bic)
	if err != nil {
		return err
	}
	r, _, _ = syscall.SyscallN(ist.yontem(istBasla), uintptr(unsafe.Pointer(ist)))
	if err := hr(r, "IAudioClient::Start"); err != nil {
		return err
	}
	defer syscall.SyscallN(ist.yontem(istDur), uintptr(unsafe.Pointer(ist)))

	d.zamanKaydir += d.alg.Zaman()
	d.alg.Sifirla()
	ek := ""
	switch {
	case yedek:
		ek = " (yedek: seçili mikrofon takılı değil)"
	case !d.a.Aygit.Bos():
		ek = " (konsolda seçili)"
	}
	d.yaz("açıldı: %q%s, %v, ham %v", ad, ek, bic, ham)
	d.durumGuncelle(func(s *Durum) {
		s.Calisiyor, s.Aygit, s.AygitKimligi, s.Bicim, s.Ham, s.SonHata = true, ad, kimlik, bic.String(), ham, ""
		s.Yedek, s.Ses = yedek, SesDurumu{}
		s.Baslangic = time.Now()
	})

	sonYoklama, sonPaket, sonTur := time.Now(), time.Now(), time.Now()
	tik := time.NewTicker(bosaltmaAraligi)
	defer tik.Stop()
	for {
		// Akis olayi (olay) WASAPI icin kurulu kalir; paketler
		// bosaltmaAraligi'nda alinir, araya Duraklat/Durdur girebilir.
		select {
		case <-tik.C:
		case <-d.uyandir:
		}
		if d.dur.Load() || d.duraklat.Load() {
			return nil
		}
		simdi := time.Now()
		if simdi.Sub(sonTur) > uykuEsigi {
			return errUyku
		}
		sonTur = simdi
		paket, err := d.bosalt(yak, don, bic)
		if err != nil {
			return err
		}
		if paket > 0 {
			sonPaket = simdi
		} else if simdi.Sub(sonPaket) > durgunlukSuresi {
			return errDurgun
		}
		if simdi.Sub(sonYoklama) > aygitYoklama {
			sonYoklama = simdi
			if err := d.aygitDenetle(num, kimlik, yedek); err != nil {
				return err
			}
		}
	}
}

// istemciKur, IAudioClient'i (istenirse ham kipte) paylasimli, olay
// gudumlu kipte kurar. Ham kipte kurulamazsa ham olmadan yeniden dener.
func (d *Dinleyici) istemciKur(aygit *comNesne) (*comNesne, Bicim, bool, *byte, error) {
	for _, hamDene := range []bool{!d.a.HamKapali, false} {
		ist, err := istemciEtkinlestir(aygit)
		if err != nil {
			return nil, Bicim{}, false, nil, err
		}
		ham := hamDene && hamIste(ist)
		p, bic, err := karisimBicimi(ist)
		if err != nil {
			ist.release()
			return nil, Bicim{}, false, nil, err
		}
		r, _, _ := syscall.SyscallN(ist.yontem(istKur), uintptr(unsafe.Pointer(ist)), 0,
			audclntStreamflagsEventcallback|audclntStreamflagsNopersist, uintptr(int64(tamponSuresi/100)), 0, uintptr(unsafe.Pointer(p)), 0)
		if err = hr(r, "IAudioClient::Initialize"); err == nil {
			return ist, bic, ham, p, nil
		}
		windows.CoTaskMemFree(unsafe.Pointer(p))
		ist.release()
		if !ham {
			return nil, Bicim{}, false, nil, err
		}
		d.yaz("ham kipte kurulamadı (%v); sistem ses işlemesiyle deneniyor", err)
	}
	return nil, Bicim{}, false, nil, errors.New("yakalama istemcisi kurulamadı")
}

// bosalt, bekleyen butun paketleri okur ve algilayiciya verir; durumu
// bir kez gunceller.
func (d *Dinleyici) bosalt(yak *comNesne, don *donusturucu, bic Bicim) (int, error) {
	paket, sessizSay, algilama := 0, 0, 0
	var kareTop uint64
	defer func() {
		if paket == 0 {
			return
		}
		seviye, taban, sd := d.alg.SeviyeDbFS(), d.alg.TabanDbFS(), d.alg.SesDurumu()
		d.mu.Lock()
		s := &d.durum
		s.Paket += uint64(paket)
		s.Kare += kareTop
		s.Sessiz += uint64(sessizSay)
		s.SeviyeDbFS, s.TabanDbFS = seviye, taban
		s.Algilama += algilama
		eski := s.Ses.Vermiyor
		s.Ses = sd
		ad := s.Aygit
		d.mu.Unlock()
		if sd.Vermiyor != eski {
			if sd.Vermiyor {
				d.yaz("mikrofon ses vermiyor: %q (%d sn boyunca saniyelik taban ≤ %.0f dBFS ve tepe ≤ %.0f dBFS; son taban %.1f, tepe %.1f dBFS)",
					ad, sd.OluSaniye, SessizTabanDbFS, SessizTepeDbFS, sd.TabanDbFS, sd.TepeDbFS)
			} else {
				d.yaz("mikrofon yeniden ses veriyor: %q (taban %.1f, tepe %.1f dBFS)", ad, sd.TabanDbFS, sd.TepeDbFS)
			}
		}
	}()
	for {
		var n uint32
		r, _, _ := syscall.SyscallN(yak.yontem(yakSonrakiPaket), uintptr(unsafe.Pointer(yak)), uintptr(unsafe.Pointer(&n)))
		if err := hr(r, "GetNextPacketSize"); err != nil {
			return paket, err
		}
		if n == 0 {
			return paket, nil
		}
		var veri *byte
		var kare, bayrak uint32
		r, _, _ = syscall.SyscallN(yak.yontem(yakTamponAl), uintptr(unsafe.Pointer(yak)), uintptr(unsafe.Pointer(&veri)),
			uintptr(unsafe.Pointer(&kare)), uintptr(unsafe.Pointer(&bayrak)), 0, 0)
		if uint32(r) == audclntSBufferEmpty {
			return paket, nil
		}
		if err := hr(r, "GetBuffer"); err != nil {
			return paket, err
		}
		sessiz := bayrak&audclntBufferflagsSilent != 0 || veri == nil
		var ham []byte
		if !sessiz {
			ham = unsafe.Slice(veri, int(kare)*bic.Blok)
		}
		ornek := don.cevir(ham, int(kare), sessiz)
		algilar := d.alg.Isle(ornek)
		r, _, _ = syscall.SyscallN(yak.yontem(yakTamponBirak), uintptr(unsafe.Pointer(yak)), uintptr(kare))
		if err := hr(r, "ReleaseBuffer"); err != nil {
			return paket, err
		}
		paket++
		kareTop += uint64(kare)
		if sessiz {
			sessizSay++
		}
		algilama += len(algilar)
		for _, al := range algilar {
			al.Zaman += d.zamanKaydir
			if d.a.Algilandi != nil {
				d.a.Algilandi(al)
			}
		}
	}
}
