//go:build !windows

package kurulum

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kaldirma"
	"github.com/ubden/maestro/ajan/masayerel"
)

// LinuxKurAyari, servis-kur seceneklerinin Linux bicimidir.
type LinuxKurAyari struct {
	Merkez, Kod, Ad string
	Kullanici       string // bossa VarsayilanKullanici
	VeriDizini      string // bossa LinuxVeriDizin
	Cikis           io.Writer

	// Asama 4.
	Surum            string // bu ikilinin surumu (surum.Surum)
	Bildirim         string // kurulum betiginin indirdigi bildirim.json (yaninda .imza)
	GuncellemeKapali bool

	// MasaYerel (yerel masa bileti soketi): nil ise ek degismez
	// (mevcut kurulumlar ayni kalir); dolu ise ek o kullaniciyla yazilir;
	// bos dizgiyse ek silinir (soket kapanir).
	MasaYerel *string
}

// masaYerelKullanicisiDenetle, ekte yazilacak kullanicinin var oldugunu ve
// root olmadigini denetler (root ajanin kimlik dosyasini zaten okuyabilir;
// soket ayricaliksiz bir kullanici icindir).
func masaYerelKullanicisiDenetle(ad string) error {
	k, err := istemci.SurecKullanicisiCoz(ad)
	if err != nil {
		return fmt.Errorf("--masa-yerel: %w", err)
	}
	if k.Uid == 0 {
		return errors.New("--masa-yerel: kullanıcı root olamaz (soket ayrıcalıksız bir kullanıcı içindir)")
	}
	return nil
}

// masaYerelEkiUygula, istenen yerel masa ekini yol'a yazar ya da siler.
// Ek degistiyse true doner (daemon-reload ve yeniden baslatma gerekir).
func masaYerelEkiUygula(yol string, istenen *string, cikis io.Writer) (bool, error) {
	if istenen == nil {
		return false, nil
	}
	eski, okErr := os.ReadFile(yol)
	if *istenen == "" {
		if okErr != nil {
			return false, nil
		}
		if err := os.Remove(yol); err != nil {
			return false, err
		}
		_ = os.Remove(filepath.Dir(yol)) // bossa
		fmt.Fprintf(cikis, "Yerel masa bileti soketi kapatıldı (%s silindi).\n", yol)
		return true, nil
	}
	icerik, err := MasaYerelEki(*istenen)
	if err != nil {
		return false, err
	}
	if okErr == nil && string(eski) == icerik {
		return false, nil
	}
	if err := os.MkdirAll(filepath.Dir(yol), 0o755); err != nil {
		return false, err
	}
	gecici := yol + ".yeni"
	if err := os.WriteFile(gecici, []byte(icerik), 0o644); err != nil {
		return false, err
	}
	if err := os.Rename(gecici, yol); err != nil {
		_ = os.Remove(gecici)
		return false, err
	}
	fmt.Fprintf(cikis, "Yerel masa bileti soketi: %s (yalnız %s; ek %s).\nDene: sudo -u %s %s masa-bilet --durum\n",
		masayerel.VarsayilanYol, *istenen, yol, *istenen, LinuxIkili)
	return true, nil
}

// kuruluSurumuLinux, kurulu ikilinin surumunu ("surum" komutuyla) okur.
func kuruluSurumuLinux(ikili string) string {
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Second)
	defer iptal()
	cikti, err := exec.CommandContext(ctx, ikili, "surum").Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(cikti))
}

// linuxYukselt, birim zaten kuruluyken servis-kur'un yaptigidir: ayni
// surumse bir sey yapmaz; eskiyse ikiliyi atomik degistirir (eskisi .eski,
// sert baglanti), bekleyen guncelleme isaretini yazar ve servisi yeniden
// baslatir. Saglik denetimi ve geri alma yeni ikilide calisir. root zaten her
// seyi yapabildigi icin ayrica bir denetim borusu yoktur.
func linuxYukselt(a LinuxKurAyari, kb *KurulumBildirimi) error {
	kurulu := kuruluSurumuLinux(LinuxIkili)
	gorunen := kurulu
	if gorunen == "" {
		gorunen = "bilinmiyor"
	}
	switch YukseltmeKarariVer(true, kurulu, a.Surum) {
	case KararAyniSurum:
		// Yalniz yerel masa eki degistiyse servis yeniden baslatilir.
		degisti, err := masaYerelEkiUygula(LinuxMasaYerelEki, a.MasaYerel, a.Cikis)
		if err != nil {
			return err
		}
		if degisti {
			if err := systemctl("daemon-reload"); err != nil {
				return err
			}
			if err := systemctl("restart", LinuxBirimAdi); err != nil {
				return err
			}
			fmt.Fprintf(a.Cikis, "%s sürümü %s; ek değişti, servis yeniden başlatıldı.\nDurum: systemctl status %s\n", LinuxBirimAdi, kurulu, LinuxBirimAdi)
			return nil
		}
		durum := "?"
		if c, err := exec.Command("systemctl", "is-active", LinuxBirimAdi).Output(); err == nil || len(c) > 0 {
			durum = strings.TrimSpace(string(c))
		}
		fmt.Fprintf(a.Cikis, "%s zaten kurulu ve sürümü %s (servis: %s); değişiklik yapılmadı.\nDurum: systemctl status %s\n", LinuxBirimAdi, kurulu, durum, LinuxBirimAdi)
		return nil
	case KararDusurme:
		return fmt.Errorf("kurulu sürüm (%s) bu ikiliden (%s) yeni; düşürme yapılmaz", kurulu, a.Surum)
	case KararGelistirmeReddi:
		return fmt.Errorf("kurulu yayın sürümünün (%s) yerine imzasız geliştirme ikilisi (%s) konmaz; önce: servis-kaldir", kurulu, a.Surum)
	}
	kaynak, err := os.Executable()
	if err != nil {
		return err
	}
	if k, _ := filepath.EvalSymlinks(kaynak); k == LinuxIkili {
		return errors.New("bu ikili zaten kurulu ikilinin kendisi; yeni sürümü başka bir klasörden çalıştırın")
	}
	// Yerel masa eki ikili degismeden once yazilir (yazilamazsa hicbir sey
	// degismez); asagidaki yeniden baslatma onu da etkinlestirir. Ek ortam
	// degiskenidir: geri almada eski ikili onu yok sayar.
	ekDegisti, err := masaYerelEkiUygula(LinuxMasaYerelEki, a.MasaYerel, a.Cikis)
	if err != nil {
		return err
	}
	fmt.Fprintf(a.Cikis, "Kurulu sürüm %s → %s yükseltiliyor (kimlik korunur).\n", gorunen, a.Surum)
	yedek := LinuxIkili + ".eski"
	if err := os.Remove(yedek); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if err := os.Link(LinuxIkili, yedek); err != nil {
		if err := kopyala(LinuxIkili, yedek, 0o755); err != nil {
			return fmt.Errorf("yedek alınamadı: %w", err)
		}
	}
	if err := kopyala(kaynak, LinuxIkili, 0o755); err != nil {
		return fmt.Errorf("yeni ikili yerine konamadı: %w", err)
	}
	var sira int64
	if kb != nil && kb.Tutuyor {
		sira = kb.B.Sira
	}
	veri := a.VeriDizini
	if veri == "" {
		veri = LinuxVeriDizin
	}
	if err := guncelleme.KurulumBekleyeniYaz(veri, kurulu, a.Surum, LinuxIkili, yedek, sira, time.Now()); err != nil {
		fmt.Fprintf(a.Cikis, "UYARI: güncelleme işareti yazılamadı (sağlık denetimi ve geri alma çalışmaz): %v\n", err)
	}
	if ekDegisti {
		if err := systemctl("daemon-reload"); err != nil {
			return err
		}
	}
	if err := systemctl("restart", LinuxBirimAdi); err != nil {
		return err
	}
	fmt.Fprintf(a.Cikis, "İkili değiştirildi: %s (önceki: %s); servis yeniden başlatıldı.\n", LinuxIkili, yedek)
	fmt.Fprintf(a.Cikis, "Sağlık onayı: yeni sürüm merkeze %s kesintisiz bağlı kalınca onaylanır; çökerse ya da %s içinde onay alamazsa önceki ikili kendiliğinden geri konur.\nDurum: systemctl status %s · journalctl -u %s\n",
		guncelleme.VarsayilanSaglikSuresi, guncelleme.VarsayilanOnaySiniri, LinuxBirimAdi, LinuxBirimAdi)
	return nil
}

func systemctl(arg ...string) error {
	cmd := exec.Command("systemctl", arg...)
	cikti, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("systemctl %v: %v: %s", arg, err, cikti)
	}
	return nil
}

// ServisKur, ikiliyi /usr/local/bin'e kopyalar, gerekiyorsa kaydolur,
// systemd birimini yazar, etkinlestirip baslatir. root ister.
// Calisma aninda sinanmadi (bu oturumda Linux yok).
func ServisKur(a LinuxKurAyari) error {
	if a.Cikis == nil {
		a.Cikis = os.Stdout
	}
	if os.Geteuid() != 0 {
		return errors.New("servis-kur root ister: sudo maestro-ajan-istemci servis-kur ...")
	}
	if a.VeriDizini == "" {
		a.VeriDizini = LinuxVeriDizin
	}
	if a.Kullanici == "" {
		a.Kullanici = VarsayilanKullanici(os.Getenv)
	}
	if a.Kullanici != "" {
		if _, err := istemci.SurecKullanicisiCoz(a.Kullanici); err != nil {
			return err
		}
	}
	if a.MasaYerel != nil && *a.MasaYerel != "" {
		if err := masaYerelKullanicisiDenetle(*a.MasaYerel); err != nil {
			return err
		}
	}
	kb, err := KurulumBildirimiOku(a.Bildirim, a.Surum)
	if err != nil {
		return err
	}
	if kb != nil {
		if kb.Tutuyor {
			fmt.Fprintf(a.Cikis, "Bildirim imzası doğrulandı (anahtar %s), sürüm %s, sıra %d; ikilinin özeti tutuyor.\n", kb.Anahtar.Ad, kb.B.Surum, kb.B.Sira)
		} else if kb.Uyari != "" {
			fmt.Fprintf(a.Cikis, "UYARI: %s\n", kb.Uyari)
		}
	}
	if _, err := os.Stat(LinuxBirim); err == nil {
		// Asama 4: var olan kurulum yerinde guncellenir.
		return linuxYukselt(a, kb)
	}
	kaynak, err := os.Executable()
	if err != nil {
		return err
	}
	if k, _ := filepath.EvalSymlinks(kaynak); k != LinuxIkili {
		if err := kopyala(kaynak, LinuxIkili, 0o755); err != nil {
			return fmt.Errorf("ikili kopyalanamadı: %w", err)
		}
		fmt.Fprintf(a.Cikis, "İkili kopyalandı: %s\n", LinuxIkili)
	}
	if err := os.MkdirAll(a.VeriDizini, 0o700); err != nil {
		return err
	}
	if _, err := istemci.KimlikOku(a.VeriDizini); errors.Is(err, istemci.ErrKayitsiz) {
		if a.Merkez == "" || a.Kod == "" {
			return errors.New("kimlik yok: --merkez ve --kod gerekir")
		}
		ctx, iptal := context.WithTimeout(context.Background(), 45*time.Second)
		defer iptal()
		k, err := istemci.Kaydol(ctx, a.Merkez, a.Kod, a.Ad, a.VeriDizini, nil)
		if err != nil {
			return fmt.Errorf("kayıt başarısız: %w", err)
		}
		fmt.Fprintf(a.Cikis, "Merkeze kaydolundu: %s (%s)\n", k.AjanID, k.Ad)
	} else if err != nil {
		return err
	}
	if kb != nil && kb.Tutuyor {
		if err := guncelleme.KurulumKabulYaz(a.VeriDizini, kb.B.Sira, kb.B.EnDusukSira); err != nil {
			fmt.Fprintf(a.Cikis, "UYARI: güncelleme durumu yazılamadı: %v\n", err)
		}
	}
	birim, err := BirimDosyasi(BirimAyari{Ikili: LinuxIkili, VeriDizini: a.VeriDizini, Kullanici: a.Kullanici, GuncellemeKapali: a.GuncellemeKapali})
	if err != nil {
		return err
	}
	if err := os.WriteFile(LinuxBirim, []byte(birim), 0o644); err != nil {
		return err
	}
	if _, err := masaYerelEkiUygula(LinuxMasaYerelEki, a.MasaYerel, a.Cikis); err != nil {
		return err
	}
	if err := systemctl("daemon-reload"); err != nil {
		return err
	}
	if err := systemctl("enable", "--now", LinuxBirimAdi); err != nil {
		return err
	}
	kim := "root"
	if a.Kullanici != "" {
		kim = a.Kullanici
	}
	fmt.Fprintf(a.Cikis, "Servis kuruldu ve başlatıldı: %s (görevler %s olarak çalışır)\nDurum: systemctl status %s · journalctl -u %s\n", LinuxBirimAdi, kim, LinuxBirimAdi, LinuxBirimAdi)
	return nil
}

// LinuxKaldirAyari, servis-kaldir secenekleridir.
type LinuxKaldirAyari struct {
	VeriyiSil bool // kimlik ve veri klasoru de silinir
	// IkiliyiSil, /usr/local/bin'deki ikiliyi ve guncellemenin
	// biraktiklarini (.eski, .yeni, .bozuk) da siler.
	IkiliyiSil bool
	VeriDizini string // bossa LinuxVeriDizin
}

// ServisKaldir, birimi durdurup kaldirir; veriyiSil ise kimligi de siler.
func ServisKaldir(veriyiSil bool, cikis io.Writer) error {
	return ServisKaldirAyarli(LinuxKaldirAyari{VeriyiSil: veriyiSil}, cikis)
}

// ServisKaldirAyarli, ServisKaldir'in secenekli bicimidir. "Kaldir ve iptal
// et"te servis bunu systemd-run ile gecici bir birimde calistirir (kendi
// birimi durdurulurken surec oldurulmesin diye).
func ServisKaldirAyarli(a LinuxKaldirAyari, cikis io.Writer) error {
	if os.Geteuid() != 0 {
		return errors.New("servis-kaldir root ister")
	}
	veri := a.VeriDizini
	if veri == "" {
		veri = LinuxVeriDizin
	}
	if !filepath.IsAbs(veri) || filepath.Clean(veri) == "/" {
		return fmt.Errorf("veri klasörü geçersiz: %q", veri)
	}
	if err := servisKaldirBirim(cikis); err != nil {
		return err
	}
	if a.VeriyiSil {
		if err := os.RemoveAll(veri); err != nil {
			return err
		}
		fmt.Fprintf(cikis, "Veri klasörü silindi: %s\n", veri)
	}
	if a.IkiliyiSil {
		for _, y := range kaldirma.IkiliKalintilari(LinuxIkili) {
			if err := os.Remove(y); err == nil {
				fmt.Fprintf(cikis, "Silindi: %s\n", y)
			} else if !errors.Is(err, os.ErrNotExist) {
				return err
			}
		}
	}
	return nil
}

// servisKaldirBirim, birimi durdurur, etkisizlestirir ve dosyalarini siler.
func servisKaldirBirim(cikis io.Writer) error {
	_ = systemctl("disable", "--now", LinuxBirimAdi)
	if err := os.Remove(LinuxBirim); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	// Yalniz bizim ekimiz silinir; dizin bossa o da.
	if err := os.Remove(LinuxMasaYerelEki); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	_ = os.Remove(LinuxEkDizini)
	_ = systemctl("daemon-reload")
	fmt.Fprintf(cikis, "Servis kaldırıldı: %s\n", LinuxBirimAdi)
	return nil
}

func kopyala(kaynak, hedef string, izin os.FileMode) error {
	k, err := os.Open(kaynak)
	if err != nil {
		return err
	}
	defer k.Close()
	gecici := hedef + ".yeni"
	h, err := os.OpenFile(gecici, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, izin)
	if err != nil {
		return err
	}
	if _, err := io.Copy(h, k); err != nil {
		h.Close()
		os.Remove(gecici)
		return err
	}
	if err := h.Close(); err != nil {
		return err
	}
	return os.Rename(gecici, hedef)
}
