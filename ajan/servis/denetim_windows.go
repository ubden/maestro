//go:build windows

package servis

import (
	"context"
	"errors"
	"fmt"
	"net"
	"path/filepath"
	"time"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

const denetimSuresi = 10 * time.Second

// denetimSDDL, denetim borusunun erisim listesidir: yalniz SYSTEM ve
// (yukseltilmis) Administrators. Onplan kipinde bu kullanici da eklenir.
func (s *Servis) denetimSDDL() string {
	tam := []string{oturumipc.SIDSistem, oturumipc.SIDYoneticiler}
	if s.ayar.Onplan {
		if sid, err := oturumipc.GecerliKullaniciSID(); err == nil {
			tam = append(tam, sid)
		}
	}
	return oturumipc.SDDL(tam, nil)
}

// durumSDDL, durum borusunun erisim listesidir: SYSTEM ve Administrators tam,
// oturum acmis her kullanici yalniz istemci.
func (s *Servis) durumSDDL() string {
	tam := []string{oturumipc.SIDSistem, oturumipc.SIDYoneticiler}
	if s.ayar.Onplan {
		if sid, err := oturumipc.GecerliKullaniciSID(); err == nil {
			tam = append(tam, sid)
		}
	}
	return oturumipc.SDDL(tam, []string{oturumipc.SIDOturumAcmis})
}

// denetimAc, denetim ve durum borularini acar.
func (s *Servis) denetimAc() error {
	dl, err := oturumipc.Dinle(oturumipc.DenetimBorusu(s.onek), s.denetimSDDL())
	if err != nil {
		return fmt.Errorf("denetim borusu açılamadı (başka bir servis örneği çalışıyor olabilir): %w", err)
	}
	ul, err := oturumipc.Dinle(oturumipc.DurumBorusu(s.onek), s.durumSDDL())
	if err != nil {
		dl.Close()
		return fmt.Errorf("durum borusu açılamadı: %w", err)
	}
	s.mu.Lock()
	s.dinleyiciler = []net.Listener{dl, ul}
	s.mu.Unlock()
	go s.denetimKabul(dl, true)
	go s.denetimKabul(ul, false)
	return nil
}

func (s *Servis) denetimKapat() {
	s.mu.Lock()
	l := s.dinleyiciler
	s.dinleyiciler = nil
	s.mu.Unlock()
	for _, d := range l {
		_ = d.Close()
	}
}

func (s *Servis) denetimKabul(l net.Listener, yonetici bool) {
	for {
		conn, err := l.Accept()
		if err != nil {
			return
		}
		go s.denetimIsle(conn, yonetici)
	}
}

// denetimIsle, tek istegi yanitlar. Durdurma ve kaldirma yalniz denetim
// borusunda (yonetici) kabul edilir ve gecerli kod ister.
func (s *Servis) denetimIsle(conn net.Conn, yonetici bool) {
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(denetimSuresi))
	var istek oturumipc.Istek
	if err := oturumipc.YeniOkuyucu(conn).Oku(&istek); err != nil {
		return
	}
	yazici := oturumipc.YeniYazici(conn)
	switch istek.Komut {
	case oturumipc.KomutDurum:
		d := s.durum()
		_ = yazici.Yaz(oturumipc.Yanit{Tamam: true, Durum: &d})
		return
	case oturumipc.KomutDurdur, oturumipc.KomutKaldir:
	case oturumipc.KomutGuncelleYerine:
		if !yonetici {
			_ = yazici.Yaz(oturumipc.Yanit{Hata: oturumipc.HataYasak, Ileti: "bu işlem yalnız yönetici denetim borusunda yapılır"})
			return
		}
		s.guncelleYerine(conn, yazici, istek)
		return
	default:
		_ = yazici.Yaz(oturumipc.Yanit{Hata: oturumipc.HataBilinmeyen, Ileti: "bilinmeyen komut: " + istek.Komut})
		return
	}
	if !yonetici {
		_ = yazici.Yaz(oturumipc.Yanit{Hata: oturumipc.HataYasak, Ileti: "bu işlem yalnız yönetici denetim borusunda yapılır"})
		return
	}
	islem := protokol.IslemDurdur
	if istek.Komut == oturumipc.KomutKaldir {
		islem = protokol.IslemKaldir
	}
	pid, _ := oturumipc.IstemciPID(conn)
	err := s.kodlar.dogrula(istek.Kod, islem)
	if err != nil {
		y := oturumipc.Yanit{Ileti: err.Error()}
		switch {
		case errors.Is(err, errKodYok):
			y.Hata = oturumipc.HataKodYok
		case errors.Is(err, errCokDeneme):
			y.Hata = oturumipc.HataCokDeneme
		default:
			y.Hata = oturumipc.HataKodGecersiz
		}
		s.gunluk.Printf("%s isteği reddedildi (PID %d): %s", islem, pid, y.Hata)
		s.durumDegisti()
		_ = yazici.Yaz(y)
		return
	}
	s.gunluk.Printf("%s kodu doğrulandı (PID %d)", islem, pid)
	ileti := "servis duruyor"
	neden := protokol.VedaDurduruldu
	if islem == protokol.IslemKaldir {
		ileti = "servis kaldırılıyor"
		neden = protokol.VedaKaldirildi
	}
	_ = yazici.Yaz(oturumipc.Yanit{Tamam: true, Ileti: ileti})
	s.durdurIste(durdurmaIstegi{neden: neden, kaldir: islem == protokol.IslemKaldir, veriyiKoru: istek.VeriyiKoru})
}

// guncelleYerineSuresi, guncelle-yerine isteginin en uzun suresidir
// (kopyalama, dogrulama, gerekirse bildirimi merkezden alma, gorevleri bekleme).
const guncelleYerineSuresi = 4 * time.Minute

// guncelleYerine, yukseltilmis kurulumun yeni ikiliye gecme istegidir.
// Dogrulamayi guncelleyici yapar (imzali bildirim; kurallar kendi
// guncellemesiyle ayni); istemcinin yonetici olmasi yeterli degildir.
func (s *Servis) guncelleYerine(conn net.Conn, yazici *oturumipc.Yazici, istek oturumipc.Istek) {
	_ = conn.SetDeadline(time.Now().Add(guncelleYerineSuresi + 10*time.Second))
	pid, _ := oturumipc.IstemciPID(conn)
	s.gunluk.Printf("yerinde güncelleme istendi (PID %d): %s, sürüm %s", pid, istek.Yol, istek.Surum)
	if istek.Yol == "" || !filepath.IsAbs(istek.Yol) {
		_ = yazici.Yaz(oturumipc.Yanit{Hata: oturumipc.HataServisHatasi, Ileti: "yeni ikilinin mutlak yolu verilmedi"})
		return
	}
	ctx, iptal := context.WithTimeout(context.Background(), guncelleYerineSuresi)
	defer iptal()
	sonuc, err := s.guncelleyici.YerelGuncelle(ctx, istek.Yol, istek.Surum, []byte(istek.Bildirim), []byte(istek.Imza))
	y := oturumipc.Yanit{Ileti: sonuc.Ileti, Surum: sonuc.HedefSurum}
	switch {
	case err == nil:
		y.Tamam = true
	case errors.Is(err, guncelleme.ErrDogrulanamadi):
		y.Hata, y.Ileti = oturumipc.HataDogrulanamadi, err.Error()
	case errors.Is(err, guncelleme.ErrMesgul):
		y.Hata, y.Ileti = oturumipc.HataMesgul, err.Error()
	case errors.Is(err, guncelleme.ErrAyniSurum):
		y.Hata, y.Ileti = oturumipc.HataAyniSurum, err.Error()
	case errors.Is(err, guncelleme.ErrOnayBekliyor):
		y.Hata, y.Ileti = oturumipc.HataOnayBekliyor, err.Error()
	default:
		y.Hata, y.Ileti = oturumipc.HataServisHatasi, err.Error()
	}
	if !y.Tamam {
		s.gunluk.Printf("yerinde güncelleme reddedildi (PID %d): %s: %s", pid, y.Hata, y.Ileti)
	}
	_ = yazici.Yaz(y)
}

// Iste, servisin denetim (yonetici true) ya da durum borusuna tek istek
// yollar. sunucuDogrula true ise borunun sunucusunun oturum 0'da (bir
// servis) oldugu denetlenir; onplan kipinde false verilir.
func Iste(ctx context.Context, onek string, yonetici, sunucuDogrula bool, istek oturumipc.Istek) (oturumipc.Yanit, error) {
	return IsteSureli(ctx, onek, yonetici, sunucuDogrula, istek, denetimSuresi)
}

// IsteSureli, Iste'dir; yanit icin en cok sure beklenir (guncelle-yerine uzun surer).
func IsteSureli(ctx context.Context, onek string, yonetici, sunucuDogrula bool, istek oturumipc.Istek, sure time.Duration) (oturumipc.Yanit, error) {
	var yanit oturumipc.Yanit
	yol := oturumipc.DurumBorusu(onek)
	if yonetici {
		yol = oturumipc.DenetimBorusu(onek)
	}
	bctx, biptal := context.WithTimeout(ctx, denetimSuresi)
	defer biptal()
	conn, err := oturumipc.Baglan(bctx, yol)
	if err != nil {
		if oturumipc.BoruYok(err) {
			return yanit, ErrServisYok
		}
		if errors.Is(err, windows.ERROR_ACCESS_DENIED) {
			return yanit, ErrYetkiYok
		}
		return yanit, err
	}
	defer conn.Close()
	if sunucuDogrula {
		pid, err := oturumipc.SunucuPID(conn)
		if err != nil {
			return yanit, err
		}
		var oturum uint32
		if err := windows.ProcessIdToSessionId(pid, &oturum); err != nil || oturum != 0 {
			return yanit, fmt.Errorf("borunun sunucusu bir servis değil (PID %d, oturum %d)", pid, oturum)
		}
	}
	_ = conn.SetDeadline(time.Now().Add(sure))
	if err := oturumipc.YeniYazici(conn).Yaz(istek); err != nil {
		return yanit, err
	}
	if err := oturumipc.YeniOkuyucu(conn).Oku(&yanit); err != nil {
		return yanit, fmt.Errorf("servisin yanıtı okunamadı: %w", err)
	}
	return yanit, nil
}

var (
	// ErrServisYok, servisin borusu yokken (servis calismiyor) doner.
	ErrServisYok = errors.New("servis çalışmıyor (boru yok)")
	// ErrYetkiYok, boruya erisim reddedildiginde doner (yukseltilmis yonetici gerekir).
	ErrYetkiYok = errors.New("erişim reddedildi: yükseltilmiş (yönetici) komut istemi gerekir")
)

// BoruVarMi, servisin durum borusunun var olup olmadigini soyler.
func BoruVarMi(onek string) bool {
	ctx, iptal := context.WithTimeout(context.Background(), 2*time.Second)
	defer iptal()
	conn, err := oturumipc.Baglan(ctx, oturumipc.DurumBorusu(onek))
	if err != nil {
		return !oturumipc.BoruYok(err)
	}
	conn.Close()
	return true
}
