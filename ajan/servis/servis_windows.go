//go:build windows

package servis

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/svc/mgr"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kaldirma"
	"github.com/ubden/maestro/ajan/koruma"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// ServisAdi ve GorunenAd, Windows servis kaydinin adlaridir.
const (
	ServisAdi = "MaestroAjan"
	GorunenAd = "Maestro Ajan"
)

// uykuAyrilmaSuresi, uyku bildiriminden sonra uyanma bildirimi gelmezse
// yeniden baglanmadan once beklenen en uzun suredir (uyku iptal edilirse).
const uykuAyrilmaSuresi = 3 * time.Minute

// Ayar, servisin calisma ayarlaridir.
type Ayar struct {
	// VeriDizini, kimlik ve durdurma kodu dosyasinin klasorudur.
	VeriDizini string
	// Surum, merkeze ve parcaya bildirilen surumdur; parcanin surumu
	// bununla ayni olmalidir.
	Surum string
	// Gunluk, servis gunlugudur.
	Gunluk *log.Logger
	// Claude, servis (SYSTEM) kendisi claude calistirmaz; yalniz bilgi icin.
	Claude string
	// Onplan, servisi siradan bir surec olarak (gelistirme ve sinama)
	// calistirir: yalniz bu surecin oturumu izlenir, parca cocuk surec
	// olarak baslatilir, borular bu kullaniciya acilir.
	Onplan bool
	// BoruOneki, boru adlarinin onekidir (bossa kurulu servis icin
	// oturumipc.VarsayilanOnek, onplan icin oturumipc.OnplanOnek).
	BoruOneki string
	// YardimciKomutu, onplan kipinde parcayi baslatan komuttur (sinama);
	// bossa ayni ikili "oturum --boru-onek <onek> --onplan" ile calisir.
	YardimciKomutu func(onek string) *exec.Cmd
	// Exe, parcanin imaj yolu denetiminde beklenen ikilidir (bossa bu surecin ikilisi).
	Exe string
	// Ikili, guncellemede yerine konacak kurulu ikilidir (bossa Exe).
	Ikili string
	// GuncellemeKapali, otomatik guncellemeyi kapatir (--guncelleme-kapali).
	GuncellemeKapali bool
	// Tepsisiz, onplan kipinde parcayi tepsi simgesi olmadan baslatir (sinama).
	Tepsisiz bool
	// Koruma (gorev 3.6), acilista arka planda bir kez calisan guvenlik
	// duvari kurali ve Defender dislamasi denetimidir. Bossa ve servis SCM
	// altinda calisiyorsa (Onplan degil) koruma.Denetle kullanilir; onplan
	// (gelistirme) kipinde bossa hic calismaz.
	Koruma func(context.Context) protokol.KorumaBilgisi
	// KorumaGecikmesi, acilistan sonra denetimden onceki beklemedir (bossa
	// koruma.AcilisGecikmesi).
	KorumaGecikmesi time.Duration
	// MasaKapali (Asama 7.3, ajan ayari "masa"; varsayilan acik), oturum
	// parcalarinin masa bileti isteklerini merkeze sormadan masa_kapali ile
	// reddeder. Asama 7.5: bayrak (servis --masa=false) ya da ortam
	// (MAESTRO_MASA_KAPALI=1) masayi zorla kapatir; verilmezse veri
	// klasorundeki masa.json gecer (yoksa acik; MasaAyarOku).
	MasaKapali bool
	// MasaAyarAraligi, masa.json'un yeniden okunma araligidir (0:
	// MasaAyarAraligi; sinamada kisaltilir).
	MasaAyarAraligi time.Duration
	// Temizlik, kendini kaldirmada dosyalari silecek yardimciyi
	// baslatir (bossa kaldirma.YardimciBaslat; sinamada plani yakalar).
	Temizlik func(pid int, p kaldirma.Plan) error
}

// ErrGuncellemeCikisi, servis guncelleme ya da geri alma icin durdugunda
// Calistir'in dondurdugu hatadir: surec guncelleme.CikisKodu ile cikmali ki
// SCM kurtarma eylemi yeni (ya da geri konan) ikiliyi baslatsin.
var ErrGuncellemeCikisi = errors.New("güncelleme için yeniden başlatılıyor")

// Servis, calisan servis surecidir.
type Servis struct {
	ayar      Ayar
	gunluk    *log.Logger
	onek      string
	exe       string
	baslangic time.Time

	ist          *istemci.Istemci
	oturumlar    *oturumYoneticisi
	kodlar       *durdurmaDeposu
	guncelleyici *guncelleme.Guncelleyici

	bilgiTetik chan struct{}
	durumTetik chan struct{}
	durdurma   chan durdurmaIstegi

	mu           sync.Mutex
	istHatasi    error
	dinleyiciler []net.Listener

	// koruma, son koruma denetiminin sonucudur (denetim bitmediyse nil).
	koruma atomic.Pointer[protokol.KorumaBilgisi]
	// masaAcik, Asama 7.5: masa ayarinin su anki degeri (bayrak + masa.json).
	masaAcik atomic.Bool
}

// durdurmaIstegi, servisin kendini durdurma ya da kaldirma istegidir.
type durdurmaIstegi struct {
	neden      string // veda nedeni
	kaldir     bool
	veriyiKoru bool
	guncelleme bool // yeni (ya da geri konan) ikili icin yeniden baslatilacak
	// kendi: kaldirma merkezden geldi (kendini_kaldir); dosyalari
	// silecek komut satiri yok, servis yardimciyi kendisi baslatir.
	kendi bool
}

// Yeni, servisi kurar (henuz calistirmaz).
func Yeni(a Ayar) (*Servis, error) {
	if a.Gunluk == nil {
		a.Gunluk = log.New(os.Stderr, "maestro-ajan-servis: ", log.LstdFlags)
	}
	if a.Surum == "" {
		a.Surum = "gelistirme"
	}
	if a.VeriDizini == "" {
		return nil, errors.New("veri klasörü verilmedi")
	}
	s := &Servis{
		ayar:       a,
		gunluk:     a.Gunluk,
		onek:       a.BoruOneki,
		exe:        a.Exe,
		baslangic:  time.Now(),
		bilgiTetik: make(chan struct{}, 1),
		durumTetik: make(chan struct{}, 1),
		durdurma:   make(chan durdurmaIstegi, 1),
	}
	if s.onek == "" {
		s.onek = oturumipc.VarsayilanOnek
		if a.Onplan {
			s.onek = oturumipc.OnplanOnek
		}
	}
	if s.exe == "" {
		exe, err := os.Executable()
		if err != nil {
			return nil, fmt.Errorf("ikilinin yolu bulunamadı: %w", err)
		}
		s.exe = exe
	}
	s.kodlar = yeniDurdurmaDeposu(filepath.Join(a.VeriDizini, DurdurmaDosyasi), nil)
	if err := s.kodlar.yukle(); err != nil {
		s.gunluk.Printf("durdurma kodu dosyası okunamadı: %v", err)
	}
	s.oturumlar = yeniOturumYoneticisi(s)
	s.masaAyariniYenile(true)
	ikili := a.Ikili
	if ikili == "" {
		ikili = s.exe
	}
	if s.ayar.Koruma == nil && !a.Onplan {
		// Kurulu ikilinin gercek yolu ve onun klasoru (sabit yol yok).
		veri := a.VeriDizini
		s.ayar.Koruma = func(ctx context.Context) protokol.KorumaBilgisi {
			return koruma.Denetle(ctx, veri, ikili, func(m string) { s.gunluk.Print(m) })
		}
	}
	ajan := &guncelleme.IstemciAjani{Bilgi: s.bilgiDegisti}
	s.guncelleyici = guncelleme.Yeni(guncelleme.Ayar{
		VeriDizini: a.VeriDizini, Ikili: ikili, Surum: a.Surum, Kip: protokol.GuncellemeKipServis,
		Kapali: a.GuncellemeKapali, Gunluk: a.Gunluk,
		Cikis: func(string) {
			s.durdurIste(durdurmaIstegi{neden: protokol.VedaGuncelleme, guncelleme: true})
		},
	}, ajan)
	istAyar := istemci.Ayar{
		VeriDizini:   a.VeriDizini,
		Surum:        a.Surum,
		Gunluk:       a.Gunluk,
		Claude:       a.Claude,
		Yonlendir:    s.yonlendir,
		BilgiDuzenle: s.bilgiDuzenle,
		NabizDuzenle: s.nabizDuzenle,
		DurumDegisti: s.durumDegisti,
		MasaKapali:   a.MasaKapali,
		// merkezin izinleri parcalara durumla gider (dinleyici,
		// pencere, tepsi uzlasir); merkeze bilgi.masa da yeniden gider.
		IzinDegisti: func(protokol.AjanIzinleri) { s.bilgiDegisti() },
	}
	s.guncelleyici.IstemciAyari(&istAyar)
	s.ist = istemci.Yeni(istAyar)
	ajan.Ist = s.ist
	return s, nil
}

// Onek, servisin boru onekidir.
func (s *Servis) Onek() string { return s.onek }

// Calistir, servisi baglam iptal edilene ya da durdurma kodu gelene dek
// calistirir. Baglam iptali (SCM kapanisi) icin once DurdurIste(neden)
// cagrilmasi tercih edilir; boylece merkeze dogru veda gider.
func (s *Servis) Calistir(ctx context.Context) error {
	// Asama 4: bekleyen guncellemenin baslangic denetimi her seyden once
	// (cokme dongusunde ve suresi dolmus onayda eski ikili geri konur).
	baslangic := s.guncelleyici.Baslangic()
	if baslangic == guncelleme.BaslaCik {
		s.gunluk.Printf("güncelleme geri alındı; eski ikili başlatılmak üzere çıkılıyor")
		return ErrGuncellemeCikisi
	}
	guncelleme.SinamaCokmesi()
	if baslangic == guncelleme.BaslaOnayBekle {
		// Eski surumun oturum parcalari (yedek ikiliden calisan) sonlanir; yerlerine yenisi baslar.
		s.eskiParcalariSonlandir()
	}
	if !s.ayar.Onplan {
		// Yalniz uyari: yanlis alarm calisan servisi durdurmasin.
		if neden := istemci.YabanciKlasor(s.ayar.VeriDizini, nil); neden != "" {
			s.gunluk.Printf("UYARI: veri klasörü beklenmedik (%s). Kurulumu denetleyin; sorun sürerse kaldırıp yeniden kurun.", neden)
		}
	}
	if err := s.denetimAc(); err != nil {
		return err
	}
	defer s.denetimKapat()

	dur := make(chan struct{})
	defer close(dur)
	go s.oturumlar.dongu(dur)
	go s.yayinDongusu(dur)
	go s.masaAyarIzle(dur)
	if s.ayar.Koruma != nil {
		// Gorev 3.6: acilis basina bir kez (kendini guncellemeden sonraki
		// acilis dahil), arka planda; acilisi, merkez baglantisini ve
		// gorevleri bekletmez, hatasi olumcul degildir.
		gecikme := s.ayar.KorumaGecikmesi
		if gecikme == 0 {
			gecikme = koruma.AcilisGecikmesi
		}
		go koruma.ArkaPlanda(gecikme, koruma.ToplamSure, dur, s.ayar.Koruma, s.korumaBitti)
	}

	gCtx, gIptal := context.WithCancel(context.Background())
	defer gIptal()
	go s.guncelleyici.Calistir(gCtx)

	istCtx, istIptal := context.WithCancel(context.Background())
	defer istIptal()
	istBitti := make(chan struct{})
	go func() {
		defer close(istBitti)
		err := s.ist.Calistir(istCtx)
		if err != nil && !errors.Is(err, context.Canceled) {
			s.mu.Lock()
			s.istHatasi = err
			s.mu.Unlock()
			switch {
			case errors.Is(err, istemci.ErrKayitsiz):
				s.gunluk.Printf("bu cihaz kayıtlı değil (%s); servis bekliyor. Kurulum: maestro-ajan-istemci kur --merkez URL --kod KOD", s.ayar.VeriDizini)
			case errors.Is(err, istemci.ErrIptal):
				s.gunluk.Printf("ajan kimliği merkezde iptal edilmiş; servis bekliyor (yeniden kayıt gerekir)")
			default:
				s.gunluk.Printf("merkez bağlantısı durdu: %v", err)
			}
			s.durumDegisti()
		}
	}()

	var istek durdurmaIstegi
	select {
	case <-ctx.Done():
		istek = durdurmaIstegi{neden: protokol.VedaKapanis}
		select {
		case istek = <-s.durdurma:
		default:
		}
	case istek = <-s.durdurma:
	}
	s.gunluk.Printf("servis duruyor (%s)", istek.neden)
	_ = s.ist.Veda(istek.neden, 0)
	if istek.neden != protokol.VedaKapanis {
		// Isletim sistemi kapanirken parcalar zaten kapanir; zaman dar.
		s.oturumlar.kapat(istek.neden)
	}
	istIptal()
	select {
	case <-istBitti:
	case <-time.After(3 * time.Second):
	}
	if istek.kaldir {
		if err := s.kaydiSil(); err != nil {
			s.gunluk.Printf("servis kaydı silinemedi: %v", err)
		}
		if istek.kendi {
			// Elle kaldirmada (kaldir --kod) dosyalari komut satiri siler;
			// merkezden kaldirmada servisin kendisi yardimciyla siler.
			s.kendiTemizle(istek.veriyiKoru)
		}
	}
	if istek.guncelleme {
		return ErrGuncellemeCikisi
	}
	return nil
}

// DurdurIste, servisin dogru veda ile durmasini ister (SCM kapanisi, durdurma kodu).
func (s *Servis) DurdurIste(neden string) {
	s.durdurIste(durdurmaIstegi{neden: neden})
}

func (s *Servis) durdurIste(d durdurmaIstegi) {
	select {
	case s.durdurma <- d:
	default:
	}
}

// kaydiSil, kaldirma kodunda servis kaydini siler (onplan kipinde bir sey
// yapmaz). Servis calisirken silinen kayit, servis durunca kalkar.
func (s *Servis) kaydiSil() error {
	if s.ayar.Onplan {
		s.gunluk.Printf("önplan kipi: servis kaydı silinmedi (kaldırma benzetimi)")
		return nil
	}
	m, err := mgr.Connect()
	if err != nil {
		return err
	}
	defer m.Disconnect()
	sv, err := m.OpenService(ServisAdi)
	if err != nil {
		return err
	}
	defer sv.Close()
	if err := sv.Delete(); err != nil {
		return err
	}
	s.gunluk.Printf("servis kaydı silinmek üzere işaretlendi")
	return nil
}

// OturumOlayi, SCM'nin SERVICE_CONTROL_SESSIONCHANGE bildirimini isler.
func (s *Servis) OturumOlayi(tur, kimlik uint32) {
	switch tur {
	case windows.WTS_SESSION_LOCK:
		s.oturumlar.kilitDegisti(kimlik, true)
	case windows.WTS_SESSION_UNLOCK:
		s.oturumlar.kilitDegisti(kimlik, false)
	}
	s.oturumlar.tetikle()
}

// Guc olaylari (PBT_*).
const (
	pbtAPMSuspend         = 0x0004
	pbtAPMResumeSuspend   = 0x0007
	pbtAPMResumeAutomatic = 0x0012
)

// GucOlayi, SCM'nin SERVICE_CONTROL_POWEREVENT bildirimini isler: uykuya
// gecerken merkeze "uyku" vedasi, uyaninca hemen yeniden baglanma.
func (s *Servis) GucOlayi(tur uint32) {
	switch tur {
	case pbtAPMSuspend:
		s.gunluk.Printf("cihaz uykuya geçiyor")
		_ = s.ist.Veda(protokol.VedaUyku, uykuAyrilmaSuresi)
	case pbtAPMResumeAutomatic, pbtAPMResumeSuspend:
		s.gunluk.Printf("cihaz uyandı; merkeze yeniden bağlanılıyor")
		s.ist.Surdur()
		s.oturumlar.tetikle()
	}
}

// bilgiDegisti, merkeze yeni bilgi ve parcalara yeni durum gonderilmesini ister.
func (s *Servis) bilgiDegisti() {
	select {
	case s.bilgiTetik <- struct{}{}:
	default:
	}
	s.durumDegisti()
}

// durumDegisti, parcalara yeni durum gonderilmesini ister.
func (s *Servis) durumDegisti() {
	select {
	case s.durumTetik <- struct{}{}:
	default:
	}
}

// yayinDongusu, bilgi ve durum degisikliklerini kisa bir bekleme ile
// birlestirerek gonderir (kilit/acma art arda gelebilir).
func (s *Servis) yayinDongusu(dur <-chan struct{}) {
	for {
		select {
		case <-dur:
			return
		case <-s.bilgiTetik:
			time.Sleep(300 * time.Millisecond)
			if err := s.ist.BilgiGonder(); err != nil {
				s.gunluk.Printf("bilgi merkeze gönderilemedi: %v", err)
			}
		case <-s.durumTetik:
			time.Sleep(100 * time.Millisecond)
			d := s.durum()
			s.oturumlar.yayinla(&d)
		}
	}
}

// durum, servisin durum ozetidir.
func (s *Servis) durum() oturumipc.Durum {
	id := s.ist.Durum()
	d := oturumipc.Durum{
		Surum: s.ayar.Surum, PID: os.Getpid(), Onplan: s.ayar.Onplan, VeriDizini: s.ayar.VeriDizini,
		Baslangic: s.baslangic, Bagli: id.Bagli, AjanID: id.AjanID, Ad: id.Ad, Merkez: id.Merkez,
		SunucuSurum: id.SunucuSurum, Ayrildi: id.Ayrildi, Gorevler: id.Gorevler,
		Oturumlar: s.oturumlar.durumlar(),
	}
	s.mu.Lock()
	if s.istHatasi != nil {
		switch {
		case errors.Is(s.istHatasi, istemci.ErrKayitsiz):
			d.Ayrildi = "kayitsiz"
		case errors.Is(s.istHatasi, istemci.ErrIptal):
			d.Ayrildi = "kimlik_iptal"
		}
	}
	s.mu.Unlock()
	if id.SonGorev != nil {
		d.SonGorev = &oturumipc.SonGorev{Tur: id.SonGorev.Tur, Kod: id.SonGorev.Kod, Hata: id.SonGorev.Hata, Bitis: id.SonGorev.Bitis}
	}
	if islem, bitis, var_ := s.kodlar.etkin(); var_ {
		d.Kod = &oturumipc.KodDurumu{Islem: islem, Bitis: bitis}
	}
	d.Guncelleme = s.guncelleyici.Bilgi()
	d.Koruma = s.korumaKopya()
	d.MasaKapali = !s.masaAcik.Load()
	d.Izinler = s.ist.Izinler()
	return d
}

// masaAyariniYenile (Asama 7.5), masa ayarini bayraktan ve masa.json'dan
// yeniden okur; degisince gunluge yazar, parcalara durum ve merkeze bilgi
// gonderir; kapandiysa o oturumlarin masa biletlerini merkezde iptal ettirir.
func (s *Servis) masaAyariniYenile(ilk bool) {
	acik, neden := true, "varsayılan"
	switch {
	case s.ayar.MasaKapali:
		acik, neden = false, "servis --masa=false ya da MAESTRO_MASA_KAPALI"
	default:
		a, err := MasaAyarOku(s.ayar.VeriDizini)
		switch {
		case err != nil:
			acik, neden = false, err.Error()
		case !a:
			acik, neden = false, MasaAyarDosyasi
		default:
			if _, e := os.Stat(filepath.Join(s.ayar.VeriDizini, MasaAyarDosyasi)); e == nil {
				neden = MasaAyarDosyasi
			}
		}
	}
	eski := s.masaAcik.Swap(acik)
	if !ilk && eski == acik {
		return
	}
	s.gunluk.Printf("masa (sesli masaüstü): %s (%s)", map[bool]string{true: "açık", false: "kapalı"}[acik], neden)
	if ilk {
		return
	}
	s.bilgiDegisti()
	if !acik {
		for _, o := range s.oturumlar.durumlar() {
			k := o.Kimlik
			go func() { _ = s.ist.MasaBiletIptal(k) }()
		}
	}
}

// masaAyarIzle, masa ayarini MasaAyarAraligi'nda yeniden okur (kur
// --masa=... servisi yeniden baslatmadan etkili olsun).
func (s *Servis) masaAyarIzle(dur <-chan struct{}) {
	aralik := s.ayar.MasaAyarAraligi
	if aralik <= 0 {
		aralik = MasaAyarAraligi
	}
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		select {
		case <-dur:
			return
		case <-t.C:
			s.masaAyariniYenile(false)
		}
	}
}

// masaBileti, parcanin bilet istegidir: masa kapaliyken merkeze sorulmaz.
func (s *Servis) masaBileti(ctx context.Context, oturum uint32, istek oturumipc.Ileti) oturumipc.Ileti {
	if !s.masaAcik.Load() {
		return oturumipc.Ileti{Hata: protokol.HataMasaKapali, Neden: "masa kipi bu ajanda kapalı"}
	}
	y := masaBiletiAl(ctx, s.ist, oturum, istek)
	if y.Hata == "" {
		y.DokunusKaniti = MasaDokunusKaniti(s.ayar.VeriDizini)
	}
	return y
}

// korumaBitti, koruma denetiminin sonucunu saklar, gunluge ozetler ve
// merkeze yeni bilgi gonderilmesini ister.
func (s *Servis) korumaBitti(k protokol.KorumaBilgisi) {
	s.koruma.Store(&k)
	s.gunluk.Printf("koruma denetimi: güvenlik duvarı %s, Defender %s (%s)", k.GuvenlikDuvari, k.Defender, k.Ayrinti)
	s.bilgiDegisti()
}

// korumaKopya, son koruma sonucunun kopyasidir (yoksa nil).
func (s *Servis) korumaKopya() *protokol.KorumaBilgisi {
	if k := s.koruma.Load(); k != nil {
		c := *k
		return &c
	}
	return nil
}

// Guncelleyici, servisin guncelleme durum makinesidir (sinama ve tani).
func (s *Servis) Guncelleyici() *guncelleme.Guncelleyici { return s.guncelleyici }

// bilgiDuzenle, merkeze giden bilgiyi servis kipine gore duzenler:
// oturumlar ve kilit eklenir, parca bagliysa "oturum" yetenegi, parcanin
// kullanicisinda claude varsa "claude" yetenegi bildirilir; kullanici adi
// gorevlerin gittigi oturumun kullanicisidir.
func (s *Servis) bilgiDuzenle(b *protokol.Bilgi) {
	b.Koruma = s.korumaKopya()
	// servis merkezden gelen kodla kendini kaldirabilir
	// ("Kaldir ve iptal et"; konsol kipi bildirmez).
	b.Yetenekler = yetenekEkle(b.Yetenekler, protokol.YetenekKendiniKaldir, "")
	ozetler, claude := s.oturumlar.ozetler()
	b.Oturumlar = ozetler
	adaylar := s.oturumlar.adaylar()
	tercih, tercihVar := tercihliOturum(adaylar)
	b.Masa = masaBirlestir(s.masaAcik.Load(), s.oturumlar.masaDurumlari(), tercih, tercihVar)
	if kimlik, var_ := tercih, tercihVar; var_ {
		for _, o := range ozetler {
			if o.Kimlik == kimlik {
				kilitli := o.Kilitli
				b.Kilitli = &kilitli
				b.Kullanici = o.Kullanici
			}
		}
		b.Yetenekler = yetenekEkle(b.Yetenekler, protokol.YetenekOturum, "")
		if claude {
			b.Yetenekler = yetenekEkle(b.Yetenekler, protokol.YetenekClaude, protokol.YetenekKabuk)
		}
		// Asama 9: tercih edilen oturumun parcasi ekran/girdi gorevlerini
		// yurutebiliyorsa yetenekleri bildirilir (eski merkez bilmez, saklar).
		if yb := s.oturumlar.baglanti(kimlik); yb != nil {
			for _, y := range yb.merhaba.Yetenekler {
				if protokol.Asama9Yetenegi(y) {
					b.Yetenekler = yetenekEkle(b.Yetenekler, y, "")
				}
			}
		}
	}
}

// nabizDuzenle (0.7.23), nabiz yukune tercih edilen oturumdaki gercek son
// kullanici girdisinin yasini koyar; bagli parca ya da deger yoksa yazmaz.
func (s *Servis) nabizDuzenle(y *protokol.NabizYuku) {
	kimlik, var_ := tercihliOturum(s.oturumlar.adaylar())
	if !var_ {
		return
	}
	if yb := s.oturumlar.baglanti(kimlik); yb != nil {
		y.SonGirdiSn = sonGirdiYasi(yb.sonGirdi.Load(), time.Now())
	}
}

// hataYurutucu, hemen hata donen yurutucudur.
func hataYurutucu(hata, ileti string) istemci.Yurutucu {
	return func(_ context.Context, _ json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
		if ileti != "" {
			cikti(protokol.AkisErr, ileti+"\n")
		}
		return -1, hata, nil
	}
}

// yonlendir, istemci.Ayar.Yonlendir'dir: oturuma bagli gorevleri parcaya
// aktarir, denetim gorevlerini serviste yanitlar.
func (s *Servis) yonlendir(tur string, arg json.RawMessage) (istemci.Yurutucu, bool) {
	switch tur {
	case protokol.TurOturumBilgi:
		return s.oturumBilgiYurut, true
	case protokol.TurDurdurmaKodu:
		return s.durdurmaKoduYurut, true
	case protokol.TurKendiniKaldir:
		return s.kendiniKaldirYurutucu(), true
	}
	if !oturumluTur(tur) {
		return nil, false
	}
	k := yonlendirmeKarari(tur, secimCoz(arg), s.oturumlar.adaylar())
	switch k.yer {
	case yerServis:
		return nil, false
	case yerOturum:
		if yb := s.oturumlar.baglanti(k.oturum); yb != nil {
			return yb.yurut(tur), true
		}
		return hataYurutucu(protokol.HataOturumYok, "oturum parçası az önce ayrıldı"), true
	}
	return hataYurutucu(k.hata, k.ileti), true
}

// oturumBilgiYurut, oturum_bilgi gorevidir.
func (s *Servis) oturumBilgiYurut(context.Context, json.RawMessage, istemci.CiktiYaz) (int, string, any) {
	ozetler, _ := s.oturumlar.ozetler()
	return 0, "", protokol.OturumBilgiSonuc{Oturumlar: ozetler}
}

// durdurmaKoduYurut, durdurma_kodu gorevidir: ozeti saklar.
func (s *Servis) durdurmaKoduYurut(_ context.Context, arg json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
	kod, hata, sonuc := durdurmaKoduKaydet(s.kodlar, s.gunluk, arg, cikti)
	s.durumDegisti()
	return kod, hata, sonuc
}

// kendiniKaldirYurutucu, kendini_kaldir gorevidir: kod
// tutarsa servis "kaldirildi" vedasiyla durur, kaydini siler ve dosyalarini
// silecek yardimciyi baslatir (Calistir, istek.kendi).
func (s *Servis) kendiniKaldirYurutucu() istemci.Yurutucu {
	return kendiniKaldirYurut(s.kodlar, s.gunluk, KendiniKaldirma{
		Ayril: func(veriyiKoru bool) {
			s.durdurIste(durdurmaIstegi{neden: protokol.VedaKaldirildi, kaldir: true, veriyiKoru: veriyiKoru, kendi: true})
		},
	}, s.durumDegisti)
}

// kendiTemizle, kendini kaldirmada servis kaydi silindikten sonra calisir:
// koruma kurallarini kaldirir ve ikiliyi, veri klasorunu ve kullanici
// klasorlerini silecek yardimciyi (servis surecinin cikmasini bekler)
// baslatir. Onplan kipinde yalniz veri klasoru silinir (gelistirme ikilisine,
// kurulu ajanin dosyalarina ve kullanici klasorlerine dokunulmaz).
func (s *Servis) kendiTemizle(veriyiKoru bool) {
	var p kaldirma.Plan
	if !veriyiKoru && s.ayar.VeriDizini != "" {
		p.Dizinler = append(p.Dizinler, s.ayar.VeriDizini)
	}
	if !s.ayar.Onplan {
		ikili := s.ayar.Ikili
		if ikili == "" {
			ikili = s.exe
		}
		ctx, iptal := context.WithTimeout(context.Background(), koruma.ToplamSure)
		for _, satir := range koruma.Temizle(ctx, ikili, true, true, func(m string) { s.gunluk.Print(m) }) {
			s.gunluk.Printf("koruma: %s", satir)
		}
		iptal()
		p.Dosyalar = append(p.Dosyalar, kaldirma.IkiliKalintilari(ikili)...)
		if d := filepath.Dir(ikili); filepath.Base(d) == "Maestro" {
			p.BossaSil = append(p.BossaSil, d)
		}
		if !veriyiKoru {
			if d := filepath.Dir(s.ayar.VeriDizini); filepath.Base(d) == "Maestro" {
				p.BossaSil = append(p.BossaSil, d)
			}
			p.Profil, p.ProfilBossa = kaldirma.ProfilKlasorleri()
		}
	}
	if p.Bos() {
		s.gunluk.Printf("kendini kaldırma: silinecek dosya yok (önplan, veri korunuyor)")
		return
	}
	temizlik := s.ayar.Temizlik
	if temizlik == nil {
		exe := s.exe
		temizlik = func(pid int, p kaldirma.Plan) error { return kaldirma.YardimciBaslat(exe, pid, p) }
	}
	if err := temizlik(os.Getpid(), p); err != nil {
		s.gunluk.Printf("kendini kaldırma: dosyaları silecek yardımcı başlatılamadı: %v", err)
		return
	}
	s.gunluk.Printf("kendini kaldırma: yardımcı başlatıldı; servis çıkınca %d dosya ve %d klasör silinecek", len(p.Dosyalar), len(p.Dizinler)+len(p.Profil))
}

// ParcaSonlandir, oturumun parca surecini sonlandirir (sinama: servis yeniden baslatmali).
func (s *Servis) ParcaSonlandir(kimlik uint32) error { return s.oturumlar.parcaSonlandir(kimlik) }

// Durum, servisin durum ozetidir.
func (s *Servis) Durum() oturumipc.Durum { return s.durum() }
