//go:build windows

package kurulum

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"time"

	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/servis"
)

// eskiServisIletisi, guncelle-yerine'yi bilmeyen (Asama 3, 0.3.0) servis icin yoldur.
const eskiServisIletisi = `kurulu servis (%s) yerinde güncellemeyi desteklemiyor (Aşama 3 ya da öncesi).
Bir kez durdurma koduyla yükseltin:
  1. Maestro'da:  maestro-ajan durdurma-kodu "<ajan adı>"
  2. Burada (yükseltilmiş):  maestro-ajan-istemci kur --durdurma-kodu ABCD-EFGH
     (kurulum betiğinde: -DurdurmaKodu ABCD-EFGH)
Kimlik korunur; yeniden eşleştirme gerekmez`

// kuruluSurumu, kurulu servisin surumunu bulur: calisiyorsa durum borusundan,
// degilse kurulu ikiliyi "surum" ile calistirarak. Bulunamazsa "".
func kuruluSurumu(b ServisBilgisi) string {
	if b.Durum == svc.Running {
		y, err := servis.Iste(context.Background(), oturumipc.VarsayilanOnek, false, true, oturumipc.Istek{Komut: oturumipc.KomutDurum})
		if err == nil && y.Durum != nil && y.Durum.Surum != "" {
			return y.Durum.Surum
		}
	}
	if b.Ikili == "" {
		return ""
	}
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Second)
	defer iptal()
	cikti, err := exec.CommandContext(ctx, b.Ikili, "surum").Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(cikti))
}

// yukselt, servis zaten kuruluyken kur'un yaptigidir: ayni surumse durumu
// yazar; eskiyse yerinde gunceller. Calisan servis (Asama 4+) yeni ikiliyi
// denetim borusundan alir ve IMZALI bildirimle kendisi dogrular; Asama 3
// servisi durdurma koduyla durdurulup ikili yukseltilmis kurulumca
// degistirilir; duran servisin ikilisi dogrudan degistirilir (yerel yonetici
// zaten her seyi yapabilir; saglik denetimi ve geri alma yine calisir).
func yukselt(m *mgr.Mgr, a *KurAyari, kb *KurulumBildirimi) error {
	b, err := ServisSorgula()
	if err != nil {
		return fmt.Errorf("servis sorgulanamadı: %w", err)
	}
	kurulu := kuruluSurumu(b)
	karar := YukseltmeKarariVer(true, kurulu, a.Surum)
	gorunen := kurulu
	if gorunen == "" {
		gorunen = "bilinmiyor"
	}
	switch karar {
	case KararAyniSurum:
		a.yaz("%s servisi zaten kurulu ve sürümü %s; değişiklik yapılmadı.", servis.ServisAdi, kurulu)
		kisaDurumYaz(a)
		return nil
	case KararDusurme:
		return fmt.Errorf("kurulu sürüm (%s) bu ikiliden (%s) yeni; düşürme yapılmaz", kurulu, a.Surum)
	case KararGelistirmeReddi:
		return fmt.Errorf("kurulu yayın sürümünün (%s) yerine imzasız geliştirme ikilisi (%s) konmaz; önce kaldırın (kaldir --kod)", kurulu, a.Surum)
	}
	a.yaz("Kurulu sürüm %s → %s yükseltiliyor (kimlik korunur).", gorunen, a.Surum)
	if a.Kod != "" || a.KimlikTasi != "" {
		a.yaz("Not: servis zaten kurulu; eşleştirme kodu / kimlik taşıma kullanılmadı.")
	}
	kaynak, err := os.Executable()
	if err != nil {
		return err
	}
	var bHam, iHam []byte
	if kb != nil {
		bHam, iHam = kb.Ham, kb.Imza
	}
	if b.Durum == svc.Running {
		y, err := servis.IsteSureli(context.Background(), oturumipc.VarsayilanOnek, true, true, oturumipc.Istek{
			Komut: oturumipc.KomutGuncelleYerine, Yol: kaynak, Surum: a.Surum, Bildirim: string(bHam), Imza: string(iHam),
		}, 5*time.Minute)
		switch {
		case err != nil:
			return fmt.Errorf("servise ulaşılamadı: %w", err)
		case y.Tamam:
			a.yaz("Servis yeni ikiliyi doğruladı ve yerine koydu (%s); yeniden başlıyor.", y.Surum)
			return yeniSurumuBekle(a, a.Surum)
		case y.Hata == oturumipc.HataBilinmeyen:
			if a.DurdurmaKodu == "" {
				return fmt.Errorf(eskiServisIletisi, gorunen)
			}
			d, err := servis.Iste(context.Background(), oturumipc.VarsayilanOnek, true, true, oturumipc.Istek{Komut: oturumipc.KomutDurdur, Kod: a.DurdurmaKodu})
			if err != nil {
				return fmt.Errorf("servise ulaşılamadı: %w", err)
			}
			if !d.Tamam {
				return fmt.Errorf("durdurma kodu reddedildi (%s): %s", d.Hata, d.Ileti)
			}
			a.yaz("Eski servis durdurma koduyla durduruluyor.")
			if err := DurmasiniBekle(oturumipc.VarsayilanOnek, false, 30*time.Second); err != nil {
				return err
			}
		case y.Hata == oturumipc.HataAyniSurum:
			a.yaz("Servis bu sürümün zaten kurulu olduğunu bildirdi; değişiklik yapılmadı.")
			kisaDurumYaz(a)
			return nil
		default:
			return fmt.Errorf("servis güncellemeyi reddetti (%s): %s", y.Hata, y.Ileti)
		}
	} else if a.DurdurmaKodu != "" {
		a.yaz("Servis zaten durmuş; durdurma kodu kullanılmadı.")
	}
	return durmusServisiYukselt(m, a, b, kurulu, kaynak, kb)
}

// durmusServisiYukselt, duran servisin ikilisini degistirir (eskisi .eski),
// bekleyen guncelleme isaretini yazar ve servisi baslatir.
func durmusServisiYukselt(m *mgr.Mgr, a *KurAyari, b ServisBilgisi, kurulu, kaynak string, kb *KurulumBildirimi) error {
	ikili := b.Ikili
	if ikili == "" {
		ikili = VarsayilanIkili()
	}
	veri := b.VeriDizini
	if veri == "" {
		veri = VarsayilanVeriDizini()
	}
	if oturumipc.YolEsit(kaynak, ikili) {
		return errors.New("bu ikili zaten kurulu ikilinin kendisi; yeni sürümü başka bir klasörden çalıştırın")
	}
	yedek := ikili + ".eski"
	if err := os.Remove(yedek); err != nil && !errors.Is(err, os.ErrNotExist) {
		return fmt.Errorf("eski yedek silinemedi (%s): %w", yedek, err)
	}
	if err := dosyaKopyala(kaynak, ikili+".yeni"); err != nil {
		return fmt.Errorf("yeni ikili kopyalanamadı: %w", err)
	}
	if err := kopyaDenetle(ikili+".yeni", kb); err != nil {
		os.Remove(ikili + ".yeni")
		return err
	}
	if err := os.Rename(ikili, yedek); err != nil {
		os.Remove(ikili + ".yeni")
		return fmt.Errorf("kurulu ikili yedeğe taşınamadı: %w", err)
	}
	if err := os.Rename(ikili+".yeni", ikili); err != nil {
		_ = os.Rename(yedek, ikili)
		return fmt.Errorf("yeni ikili yerine konamadı: %w", err)
	}
	var sira int64
	if kb != nil && kb.Tutuyor {
		sira = kb.B.Sira
	}
	if err := guncelleme.KurulumBekleyeniYaz(veri, kurulu, a.Surum, ikili, yedek, sira, time.Now()); err != nil {
		a.yaz("UYARI: güncelleme işareti yazılamadı (sağlık denetimi ve geri alma çalışmaz): %v", err)
	}
	a.yaz("İkili değiştirildi: %s (önceki: %s)", ikili, yedek)
	s, err := m.OpenService(servis.ServisAdi)
	if err != nil {
		return err
	}
	defer s.Close()
	if err := s.Start(); err != nil {
		return fmt.Errorf("servis başlatılamadı: %w (günlük: %s)", err, GunlukYolu(veri))
	}
	if err := durumBekle(s, svc.Running, 30*time.Second); err != nil {
		return fmt.Errorf("servis çalışır duruma geçmedi: %w (günlük: %s)", err, GunlukYolu(veri))
	}
	return yeniSurumuBekle(a, a.Surum)
}

// yeniSurumuBekle, servisin yeni surumle yeniden basladigini ve merkeze
// baglandigini bekler (SCM kurtarma eylemi 5 sn sonra baslatir).
func yeniSurumuBekle(a *KurAyari, beklenen string) error {
	son := time.Now().Add(2 * time.Minute)
	var d *oturumipc.Durum
	for time.Now().Before(son) {
		y, err := servis.Iste(context.Background(), oturumipc.VarsayilanOnek, false, true, oturumipc.Istek{Komut: oturumipc.KomutDurum})
		if err == nil && y.Durum != nil {
			d = y.Durum
			if d.Surum == beklenen && d.Bagli {
				break
			}
		}
		time.Sleep(time.Second)
	}
	if d == nil || d.Surum != beklenen {
		gorulen := "yanıt yok"
		if d != nil {
			gorulen = "sürüm " + d.Surum
		}
		return fmt.Errorf("servis yeni sürümle (%s) çalışır görünmedi (%s); günlük: %s", beklenen, gorulen, GunlukYolu(VarsayilanVeriDizini()))
	}
	bagli := "hayır (birazdan yeniden dener)"
	if d.Bagli {
		bagli = "evet"
	}
	a.yaz("Servis yeni sürümle çalışıyor: %s, merkeze bağlı: %s", d.Surum, bagli)
	a.yaz("Sağlık onayı: yeni sürüm merkeze %s kesintisiz bağlı kalınca onaylanır; çökerse ya da %s içinde onay alamazsa önceki ikili kendiliğinden geri konur.",
		guncelleme.VarsayilanSaglikSuresi, guncelleme.VarsayilanOnaySiniri)
	return nil
}

// kisaDurumYaz, servisin surumunu ve baglantisini yazar.
func kisaDurumYaz(a *KurAyari) {
	y, err := servis.Iste(context.Background(), oturumipc.VarsayilanOnek, false, true, oturumipc.Istek{Komut: oturumipc.KomutDurum})
	if err != nil || y.Durum == nil {
		a.yaz("  Durum borusuna ulaşılamadı: %v", err)
		return
	}
	d := y.Durum
	a.yaz("  Ajan        : %s (%s)", d.Ad, d.AjanID)
	a.yaz("  Merkez      : %s, bağlı: %v", d.Merkez, d.Bagli)
	if g := d.Guncelleme; g != nil {
		a.yaz("  Güncelleme  : %s (kapalı: %v)", g.Durum, g.Kapali)
	}
}
