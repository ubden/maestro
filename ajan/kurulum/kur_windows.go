//go:build windows

package kurulum

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kaldirma"
	"github.com/ubden/maestro/ajan/koruma"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
)

// ErrYukseltilmemis, yonetici yetkisi isteyen komut yukseltilmemis
// istemde calistirildiginda doner.
var ErrYukseltilmemis = errors.New("bu komut yükseltilmiş (Yönetici olarak çalıştırılan) bir komut isteminde çalıştırılmalı")

// Yukseltilmis, surecin yukseltilmis yonetici belirteciyle calisip calismadigini soyler.
func Yukseltilmis() bool {
	return windows.GetCurrentProcessToken().IsElevated()
}

// YukselterekCalistir, ayni ikiliyi ayni argumanlarla "runas" fiiliyle
// yeniden baslatir: kullanici olagan UAC onayini gorur. Yeni pencere
// kapanmadan once Enter bekler (--sonda-bekle).
func YukselterekCalistir(arg []string) error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	var temiz []string
	for _, a := range arg {
		if a == "--yukselt" || a == "-yukselt" {
			continue
		}
		temiz = append(temiz, a)
	}
	temiz = append(temiz, "--sonda-bekle")
	fiil, _ := windows.UTF16PtrFromString("runas")
	dosya, _ := windows.UTF16PtrFromString(exe)
	argStr, _ := windows.UTF16PtrFromString(windows.ComposeCommandLine(temiz))
	dizin, _ := windows.UTF16PtrFromString(filepath.Dir(exe))
	return windows.ShellExecute(0, fiil, dosya, argStr, dizin, windows.SW_SHOWNORMAL)
}

// VarsayilanIkili, servisin calistirdigi ikilinin yeridir.
func VarsayilanIkili() string {
	pf := os.Getenv("ProgramFiles")
	if pf == "" {
		pf = `C:\Program Files`
	}
	return filepath.Join(pf, "Maestro", "maestro-ajan-istemci.exe")
}

// VarsayilanVeriDizini, servisin veri klasorudur.
func VarsayilanVeriDizini() string {
	pd := os.Getenv("ProgramData")
	if pd == "" {
		pd = `C:\ProgramData`
	}
	return filepath.Join(pd, "Maestro", "ajan")
}

// KurAyari, Windows kurulumunun secenekleridir.
type KurAyari struct {
	Merkez, Kod, Ad string // kayit (kimlik yoksa)
	KimlikTasi      string // kimligin tasinacagi kullanici klasoru
	EskiyiDurdur    bool   // calisan elle baslatilmis ajanlari sonlandir
	Ikili           string // bossa VarsayilanIkili
	VeriDizini      string // bossa VarsayilanVeriDizini
	Cikis           io.Writer

	// Asama 4.
	Surum            string // bu ikilinin surumu (surum.Surum)
	Bildirim         string // kurulum betiginin indirdigi bildirim.json (yaninda .imza)
	DurdurmaKodu     string // Asama 3 servisini (guncelle-yerine bilmeyen) durdurmak icin
	GuncellemeKapali bool   // servis --guncelleme-kapali ile kurulur

	// Gorev 3.6: nil ise verilmemistir (kayitli ayar korunur; yoksa acik, ama
	// yeni kurulumda Defender dislamasi kapali yazilir). false verilirse ayar
	// kalici olarak kapanir ve bu korumanin bizim kurali / dislamasi kaldirilir.
	GuvenlikDuvariKurali *bool
	DefenderDislama      *bool
	// DefenderDislamaZorla: nil verilmemis (kayitli ayar korunur; yoksa false).
	// true ise EDR (Defender for Endpoint) bagli bir makinede bile dislamayi
	// ajan kendi ekler (--defender-dislama-zorla).
	DefenderDislamaZorla *bool

	// Masa (Asama 7.5, --masa): nil verilmemis (kayitli ayar korunur; yoksa
	// acik, Windows Server'a yeni kurulumda kapali). false: oturum parcalari mikrofonu hic dinlemez, masa penceresi
	// acilmaz, merkezden masa bileti istenmez. Calisan servis ~15 sn icinde
	// gorur (yeniden baslatma gerekmez).
	Masa *bool
}

func (a *KurAyari) yaz(bicim string, arg ...any) {
	fmt.Fprintf(a.Cikis, bicim+"\n", arg...)
}

// digerAjanlar, bu surec disinda calisan maestro-ajan-istemci* sureclerini
// (PID -> imaj adi) listeler.
func digerAjanlar() (map[uint32]string, error) {
	anlik, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return nil, err
	}
	defer windows.CloseHandle(anlik)
	var g windows.ProcessEntry32
	g.Size = uint32(unsafe.Sizeof(g))
	sonuc := map[uint32]string{}
	ben := windows.GetCurrentProcessId()
	for err = windows.Process32First(anlik, &g); err == nil; err = windows.Process32Next(anlik, &g) {
		ad := windows.UTF16ToString(g.ExeFile[:])
		if g.ProcessID != ben && strings.HasPrefix(strings.ToLower(ad), "maestro-ajan-istemci") {
			sonuc[g.ProcessID] = ad
		}
	}
	return sonuc, nil
}

// dosyaKopyala, kaynagi hedefe (once gecici ada) kopyalar.
func dosyaKopyala(kaynak, hedef string) error {
	if err := os.MkdirAll(filepath.Dir(hedef), 0o755); err != nil {
		return err
	}
	k, err := os.Open(kaynak)
	if err != nil {
		return err
	}
	defer k.Close()
	gecici := hedef + ".yeni"
	h, err := os.Create(gecici)
	if err != nil {
		return err
	}
	if _, err := io.Copy(h, k); err != nil {
		h.Close()
		os.Remove(gecici)
		return err
	}
	if err := h.Close(); err != nil {
		os.Remove(gecici)
		return err
	}
	return os.Rename(gecici, hedef)
}

// veriDiziniHazirla, yeni kurulumda veri klasorunu (ProgramData\\Maestro\\ajan)
// ve ustunu hazirlar. ProgramData'da her kullanici klasor acabilir; kurulumdan
// once birakilmis bir klasordeki kimlik ya da ayar SYSTEM servisini
// yonlendirebilirdi. Bu yuzden baglanti noktasi olan ya da SYSTEM/Administrators
// disinda birinin olusturdugu klasor kullanilmaz: silinmez, "<ad>.yabanci-<zaman>"
// adiyla kenara alinir ve yenisi acilir. Ust klasor once korunur; yoksa sahibi,
// denetlenen klasoru sonradan degistirebilirdi. sahip ve koru sinamada verilir
// (bossa istemci.SahibiGuvenilir ve dizinKoru).
func veriDiziniHazirla(veri string, simdi time.Time, sahip func(string) (bool, error), koru func(string) error, yaz func(string, ...any)) error {
	if koru == nil {
		koru = dizinKoru
	}
	kenaraAl := func(dizin, neden string) error {
		yeni := dizin + ".yabanci-" + simdi.Format("20060102-150405")
		if err := os.Rename(dizin, yeni); err != nil {
			return fmt.Errorf("kurulumdan önce oluşturulmuş %s klasörü kullanılamaz (%s) ve kenara alınamadı: %w", dizin, neden, err)
		}
		yaz("UYARI: kurulumdan önce oluşturulmuş %s klasörü kullanılmadı (%s).", dizin, neden)
		yaz("  Silinmedi, kenara alındı: %s", yeni)
		yaz("  İçindeki kimliği siz oluşturduysanız almak için: kur --kimlik-tasi <ajan.json'un bulunduğu klasör>")
		return nil
	}
	if ust := filepath.Dir(veri); strings.EqualFold(filepath.Base(ust), "Maestro") {
		if b, err := istemci.BaglantiNoktasi(ust); err == nil && b {
			if err := kenaraAl(ust, "klasör bir bağlantı noktası"); err != nil {
				return err
			}
		}
		if err := os.MkdirAll(ust, 0o700); err != nil {
			return fmt.Errorf("veri klasörü oluşturulamadı: %w", err)
		}
		if err := koru(ust); err != nil {
			return fmt.Errorf("%s klasörünün izinleri ayarlanamadı: %w", ust, err)
		}
	}
	if neden := istemci.YabanciKlasor(veri, sahip); neden != "" {
		if err := kenaraAl(veri, neden); err != nil {
			return err
		}
	}
	if err := os.MkdirAll(veri, 0o700); err != nil {
		return fmt.Errorf("veri klasörü oluşturulamadı: %w", err)
	}
	if err := koru(veri); err != nil {
		return fmt.Errorf("veri klasörünün izinleri ayarlanamadı: %w", err)
	}
	return nil
}

// dizinKoru, klasorun erisim listesini VeriDiziniSDDL, sahibini
// Administrators yapar. Sahip de degistirilir: klasoru daha once yukseltilmemis
// bir kullanici olusturduysa (ornegin "durum" ya da "kayit" ProgramData'ya
// yazabildiginde) sahip olarak erisim listesini geri degistirebilirdi.
func dizinKoru(dizin string) error {
	sd, err := windows.SecurityDescriptorFromString(VeriDiziniSDDL)
	if err != nil {
		return err
	}
	dacl, _, err := sd.DACL()
	if err != nil {
		return err
	}
	yoneticiler, err := windows.CreateWellKnownSid(windows.WinBuiltinAdministratorsSid)
	if err != nil {
		return err
	}
	return windows.SetNamedSecurityInfo(dizin, windows.SE_FILE_OBJECT,
		windows.OWNER_SECURITY_INFORMATION|windows.DACL_SECURITY_INFORMATION|windows.PROTECTED_DACL_SECURITY_INFORMATION, yoneticiler, nil, dacl, nil)
}

// servisDACL, servis nesnesine ServisSDDL'i uygular.
func servisDACL(h windows.Handle) error {
	sd, err := windows.SecurityDescriptorFromString(ServisSDDL())
	if err != nil {
		return err
	}
	dacl, _, err := sd.DACL()
	if err != nil {
		return err
	}
	return windows.SetSecurityInfo(h, windows.SE_SERVICE, windows.DACL_SECURITY_INFORMATION, nil, nil, dacl, nil)
}

// merkezTutuyor, --merkez verildiyse var olan kimligin ayni merkez konagina ait
// oldugunu denetler: baska merkezin kimligi sessizce kullanilmasin.
func merkezTutuyor(istenen string, k *istemci.Kimlik) error {
	if istenen == "" {
		return nil
	}
	u, err := protokol.MerkezAdresi(istenen)
	if err != nil {
		return err
	}
	if v, err := protokol.MerkezAdresi(k.Merkez); err != nil || !strings.EqualFold(u.Host, v.Host) {
		return fmt.Errorf("var olan kimlik (%s) başka bir merkeze ait (%s; istenen %s); kurulum yapılmadı. "+
			"O merkezle sürdürmek için --merkez vermeyin; yenisine geçmek için eski kimlik dosyasını kaldırıp yeniden kurun", k.AjanID, k.Merkez, u.Host)
	}
	return nil
}

// kimlikHazirla, veri klasorunde kimligin olmasini saglar.
func kimlikHazirla(a *KurAyari) (*istemci.Kimlik, error) {
	mevcut, err := istemci.KimlikOku(a.VeriDizini)
	if err != nil && !errors.Is(err, istemci.ErrKayitsiz) {
		return nil, err
	}
	if a.KimlikTasi != "" {
		k, err := istemci.KimlikOku(a.KimlikTasi)
		if err != nil {
			return nil, fmt.Errorf("taşınacak kimlik okunamadı (%s): %w", a.KimlikTasi, err)
		}
		if k.Durum != protokol.DurumEtkin {
			return nil, fmt.Errorf("taşınacak kimlik merkezde iptal edilmiş (%s)", k.AjanID)
		}
		if mevcut != nil && mevcut.AjanID != k.AjanID {
			return nil, fmt.Errorf("veri klasöründe başka bir kimlik var (%s); önce onu kaldırın", mevcut.AjanID)
		}
		if err := merkezTutuyor(a.Merkez, k); err != nil {
			return nil, err
		}
		if err := istemci.KimlikYaz(a.VeriDizini, k); err != nil {
			return nil, err
		}
		kaynak := filepath.Join(a.KimlikTasi, istemci.KimlikDosyasi)
		if err := os.Remove(kaynak); err != nil {
			a.yaz("UYARI: eski kimlik dosyası silinemedi (%s): %v — elle silin; aynı kimlikle iki ajan birbirini düşürür", kaynak, err)
		} else {
			a.yaz("Kimlik taşındı: %s → %s", kaynak, a.VeriDizini)
		}
		return k, nil
	}
	if mevcut != nil {
		if err := merkezTutuyor(a.Merkez, mevcut); err != nil {
			return nil, err
		}
		if a.Kod != "" {
			a.yaz("Not: veri klasöründe kimlik zaten var (%s); eşleştirme kodu kullanılmadı.", mevcut.AjanID)
		}
		return mevcut, nil
	}
	if a.Merkez == "" || a.Kod == "" {
		return nil, errors.New("kimlik yok: --merkez ve --kod (ya da --kimlik-tasi <klasör>) gerekir")
	}
	ctx, iptal := context.WithTimeout(context.Background(), 45*time.Second)
	defer iptal()
	k, err := istemci.Kaydol(ctx, a.Merkez, a.Kod, a.Ad, a.VeriDizini, nil)
	if err != nil {
		return nil, fmt.Errorf("kayıt başarısız: %w", err)
	}
	a.yaz("Merkeze kaydolundu: %s (%s)", k.AjanID, k.Ad)
	return k, nil
}

func acikKapali(v bool) string {
	if v {
		return "açık"
	}
	return "kapalı"
}

// korumaKur (gorev 3.6), verilen koruma ayarini veri klasorune yazar,
// kapatilan korumanin bizim kuralini / dislamasini kaldirir, sonra acik
// olanlari (servisle ayni kilitle) denetleyip gerekirse ekler ve sonucu
// yazar. Hatalari kurulumu durdurmaz.
func korumaKur(a *KurAyari, ikili, veri string) {
	a.yaz("")
	a.yaz("Koruma (güvenlik duvarı kuralı ve Defender dışlaması)")
	if a.GuvenlikDuvariKurali != nil || a.DefenderDislama != nil || a.DefenderDislamaZorla != nil {
		ayar, err := koruma.AyarYaz(veri, a.GuvenlikDuvariKurali, a.DefenderDislama, a.DefenderDislamaZorla)
		if err != nil {
			a.yaz("  UYARI: koruma ayarı yazılamadı: %v", err)
		} else {
			a.yaz("  Ayar: güvenlik duvarı kuralı %s, Defender dışlaması %s, EDR'ye rağmen zorla %s (%s)", acikKapali(ayar.GuvenlikDuvari), acikKapali(ayar.Defender),
				acikKapali(ayar.DefenderZorla), filepath.Join(veri, koruma.AyarDosyasi))
		}
		duvar := a.GuvenlikDuvariKurali != nil && !*a.GuvenlikDuvariKurali
		defender := a.DefenderDislama != nil && !*a.DefenderDislama
		if duvar || defender {
			ctx, iptal := context.WithTimeout(context.Background(), koruma.ToplamSure)
			for _, s := range koruma.Temizle(ctx, ikili, duvar, defender, nil) {
				a.yaz("  %s", s)
			}
			iptal()
		}
	}
	a.yaz("  Denetleniyor (Defender PowerShell ile okunuyor; 10-40 sn sürebilir)...")
	ctx, iptal := context.WithTimeout(context.Background(), koruma.ToplamSure)
	defer iptal()
	k := koruma.Denetle(ctx, veri, ikili, func(m string) { a.yaz("  %s", m) })
	a.yaz("  Güvenlik duvarı kuralı: %s", k.GuvenlikDuvari)
	a.yaz("  Defender dışlaması    : %s", k.Defender)
	if k.Ayrinti != "" {
		a.yaz("  Ayrıntı: %s", k.Ayrinti)
	}
	if k.Uyari() {
		a.yaz("  UYARI: koruma tamamlanamadı; servis her açılışta yeniden dener. Kapatmak için: kur --guvenlik-duvari-kurali=false / --defender-dislama=false")
	}
}

// sunucuMu, bu makinenin Windows Server (etki alani denetleyicisi dahil) olup
// olmadigini bildirir.
func sunucuMu() bool {
	const isIstasyonu = 1 // VER_NT_WORKSTATION
	return windows.RtlGetVersion().ProductType != isIstasyonu
}

// masaVarsayilani, yeni kurulumda verilmemis masa ayarini belirler: sunucuda
// mikrofon dinleyen bir pencere beklenmez, kapali kurulur. Acikca verilen ya da
// onceki kurulumdan kalan ayara dokunmaz.
func masaVarsayilani(a *KurAyari, veri string, sunucu bool) {
	if a.Masa != nil || !sunucu {
		return
	}
	if _, err := os.Stat(filepath.Join(veri, servis.MasaAyarDosyasi)); !errors.Is(err, os.ErrNotExist) {
		return
	}
	kapali := false
	a.Masa = &kapali
}

// masaKur (Asama 7.5), acikca verilen masa ayarini veri klasorune yazar ve
// gecerli ayari yazar.
func masaKur(a *KurAyari, veri string) {
	if a.Masa != nil {
		if err := servis.MasaAyarYaz(veri, *a.Masa); err != nil {
			a.yaz("UYARI: masa ayarı yazılamadı: %v", err)
			return
		}
	}
	acik, err := servis.MasaAyarOku(veri)
	if err != nil {
		a.yaz("Masa (sesli masaüstü): KAPALI — %v (düzeltmek için: kur --masa=true ya da --masa=false)", err)
		return
	}
	a.yaz("Masa (sesli masaüstü): %s (%s; değiştirmek için kur --masa=true|false)", acikKapali(acik), filepath.Join(veri, servis.MasaAyarDosyasi))
	if acik {
		a.yaz("  Açıkken her oturumda tepsi parçası mikrofonu çift alkış için dinler (merkezde masa tüneli açıksa ve konsolda dinleme kapatılmadıysa);")
		a.yaz("  ses cihazdan çıkmaz. Tepsiden \"Dinlemeyi duraklat\" ile yerelde, konsoldaki ajan kartından ajan başına kapatılır.")
	}
}

// Kur, Windows servisini kurar ve baslatir.
func Kur(a KurAyari) error {
	if a.Cikis == nil {
		a.Cikis = os.Stdout
	}
	if a.Ikili == "" {
		a.Ikili = VarsayilanIkili()
	}
	if a.VeriDizini == "" {
		a.VeriDizini = VarsayilanVeriDizini()
	}
	if !Yukseltilmis() {
		return ErrYukseltilmemis
	}
	kb, err := KurulumBildirimiOku(a.Bildirim, a.Surum)
	if err != nil {
		return err
	}
	if kb != nil {
		if kb.Tutuyor {
			a.yaz("Bildirim imzası doğrulandı (anahtar %s), sürüm %s, sıra %d; ikilinin özeti tutuyor.", kb.Anahtar.Ad, kb.B.Surum, kb.B.Sira)
		} else if kb.Uyari != "" {
			a.yaz("UYARI: %s", kb.Uyari)
		}
	}
	m, err := mgr.Connect()
	if err != nil {
		return fmt.Errorf("servis yöneticisine bağlanılamadı: %w", err)
	}
	defer m.Disconnect()
	if s, err := m.OpenService(servis.ServisAdi); err == nil {
		s.Close()
		// Asama 4: var olan kurulum yerinde guncellenir (kimlik korunur).
		if err := yukselt(m, &a, kb); err != nil {
			return err
		}
		// Gorev 3.6: yukseltmeden (ya da ayni surumden) sonra da; servisin
		// kendi acilis denetimiyle ayni kilidi kullanir.
		b, _ := ServisSorgula()
		ikili, veri := b.Ikili, b.VeriDizini
		if ikili == "" {
			ikili = a.Ikili
		}
		if veri == "" {
			veri = a.VeriDizini
		}
		korumaKur(&a, ikili, veri)
		masaKur(&a, veri)
		return nil
	}

	if a.KimlikTasi != "" {
		diger, err := digerAjanlar()
		if err != nil {
			return fmt.Errorf("çalışan ajanlar listelenemedi: %w", err)
		}
		if len(diger) > 0 && !a.EskiyiDurdur {
			var l []string
			for pid, ad := range diger {
				l = append(l, fmt.Sprintf("%s (PID %d)", ad, pid))
			}
			return fmt.Errorf("elle başlatılmış ajan hâlâ çalışıyor: %s. Aynı kimlikle iki ajan birbirini düşürür. "+
				"Önce kapatın (penceresinde Ctrl-C) ya da --eskiyi-durdur ekleyin", strings.Join(l, ", "))
		}
		for pid, ad := range diger {
			h, err := windows.OpenProcess(windows.PROCESS_TERMINATE|windows.SYNCHRONIZE, false, pid)
			if err != nil {
				return fmt.Errorf("%s (PID %d) sonlandırılamadı: %w", ad, pid, err)
			}
			_ = windows.TerminateProcess(h, 1)
			_, _ = windows.WaitForSingleObject(h, 5000)
			windows.CloseHandle(h)
			a.yaz("Elle başlatılmış ajan sonlandırıldı: %s (PID %d)", ad, pid)
		}
	}

	kaynak, err := os.Executable()
	if err != nil {
		return err
	}
	if !oturumipc.YolEsit(kaynak, a.Ikili) {
		if err := dosyaKopyala(kaynak, a.Ikili); err != nil {
			return fmt.Errorf("ikili kopyalanamadı (%s): %w", a.Ikili, err)
		}
		if err := kopyaDenetle(a.Ikili, kb); err != nil {
			_ = os.Remove(a.Ikili)
			return err
		}
		a.yaz("İkili kopyalandı: %s", a.Ikili)
	}
	if err := veriDiziniHazirla(a.VeriDizini, time.Now(), nil, nil, a.yaz); err != nil {
		return err
	}
	k, err := kimlikHazirla(&a)
	if err != nil {
		return err
	}
	if kb != nil && kb.Tutuyor {
		// Kurulan surumun bildirimi kabul edilmis sayilir (ayni bildirim yeni sanilmaz).
		if err := guncelleme.KurulumKabulYaz(a.VeriDizini, kb.B.Sira, kb.B.EnDusukSira); err != nil {
			a.yaz("UYARI: güncelleme durumu yazılamadı: %v", err)
		}
	}
	// Gorev 3.6: servis baslamadan once (ikili son yerinde; servisin acilis
	// denetimi bunu "var" gorur).
	if err := koruma.YeniKurulumAyari(a.VeriDizini, a.DefenderDislama, a.DefenderDislamaZorla); err != nil {
		return fmt.Errorf("koruma ayarı yazılamadı: %w", err)
	}
	korumaKur(&a, a.Ikili, a.VeriDizini)
	masaVarsayilani(&a, a.VeriDizini, sunucuMu())
	masaKur(&a, a.VeriDizini)
	a.yaz("")

	servisArg := []string{"servis", "--veri", a.VeriDizini}
	if a.GuncellemeKapali {
		servisArg = append(servisArg, "--guncelleme-kapali")
	}
	s, err := m.CreateService(servis.ServisAdi, a.Ikili, mgr.Config{
		DisplayName:      servis.GorunenAd,
		Description:      "Maestro ajanı: merkeze bağlantıyı tutar, oturumda tepsi simgesini çalıştırır. Durdurma ve kaldırma Maestro'dan alınan kodla yapılır.",
		StartType:        mgr.StartAutomatic,
		DelayedAutoStart: true,
		ErrorControl:     mgr.ErrorNormal,
	}, servisArg...)
	if err != nil {
		return fmt.Errorf("servis oluşturulamadı: %w", err)
	}
	defer s.Close()
	geriAl := func(neden error) error {
		_ = s.Delete()
		return neden
	}
	if err := s.SetRecoveryActions([]mgr.RecoveryAction{
		{Type: mgr.ServiceRestart, Delay: 5 * time.Second},
		{Type: mgr.ServiceRestart, Delay: 5 * time.Second},
		{Type: mgr.ServiceRestart, Delay: 60 * time.Second},
	}, 86400); err != nil {
		return geriAl(fmt.Errorf("kurtarma eylemleri ayarlanamadı: %w", err))
	}
	if err := s.SetRecoveryActionsOnNonCrashFailures(true); err != nil {
		return geriAl(fmt.Errorf("kurtarma eylemleri ayarlanamadı: %w", err))
	}
	if err := servisDACL(s.Handle); err != nil {
		return geriAl(fmt.Errorf("servis erişim listesi ayarlanamadı: %w", err))
	}
	a.yaz("Servis oluşturuldu: %s (%s), otomatik (gecikmeli) başlangıç, yeniden başlatma 5 sn / 5 sn / 60 sn", servis.ServisAdi, servis.GorunenAd)
	if err := s.Start(); err != nil {
		return fmt.Errorf("servis oluşturuldu ama başlatılamadı: %w (günlük: %s)", err, GunlukYolu(a.VeriDizini))
	}
	if err := durumBekle(s, svc.Running, 30*time.Second); err != nil {
		return fmt.Errorf("servis başlatıldı ama çalışır duruma geçmedi: %w (günlük: %s)", err, GunlukYolu(a.VeriDizini))
	}
	a.yaz("Servis çalışıyor.")
	ozetYaz(&a, k)
	return nil
}

// durumBekle, servisin istenen duruma gecmesini bekler.
func durumBekle(s *mgr.Service, istenen svc.State, sure time.Duration) error {
	son := time.Now().Add(sure)
	for {
		st, err := s.Query()
		if err != nil {
			return err
		}
		if st.State == istenen {
			return nil
		}
		if time.Now().After(son) {
			return fmt.Errorf("durum %d", st.State)
		}
		time.Sleep(300 * time.Millisecond)
	}
}

// GunlukYolu, servis gunluk dosyasinin yeridir.
func GunlukYolu(veri string) string {
	return filepath.Join(veri, "gunluk", "servis.log")
}

// ozetYaz, kurulum sonunda Turkce ozet ve tanilama yazar.
func ozetYaz(a *KurAyari, k *istemci.Kimlik) {
	a.yaz("")
	a.yaz("Özet")
	a.yaz("  Ajan kimliği : %s", k.AjanID)
	a.yaz("  Ad           : %s", k.Ad)
	a.yaz("  Merkez       : %s", k.Merkez)
	a.yaz("  İkili        : %s", a.Ikili)
	a.yaz("  Veri klasörü : %s (yalnız SYSTEM ve Administrators)", a.VeriDizini)
	a.yaz("  Günlük       : %s", GunlukYolu(a.VeriDizini))

	// Servisin merkeze ve oturum parcasina baglanmasini kisaca bekle.
	var d *oturumipc.Durum
	son := time.Now().Add(20 * time.Second)
	for time.Now().Before(son) {
		y, err := servis.Iste(context.Background(), oturumipc.VarsayilanOnek, false, true, oturumipc.Istek{Komut: oturumipc.KomutDurum})
		if err == nil && y.Durum != nil {
			d = y.Durum
			parca := false
			for _, o := range d.Oturumlar {
				parca = parca || o.Yardimci
			}
			if d.Bagli && (parca || len(d.Oturumlar) == 0) {
				break
			}
		}
		time.Sleep(time.Second)
	}
	if d == nil {
		a.yaz("  Durum        : servisin durum borusuna ulaşılamadı (günlüğe bakın)")
	} else {
		bagli := "hayır (günlüğe bakın)"
		if d.Bagli {
			bagli = "evet"
		}
		a.yaz("  Merkeze bağlı: %s", bagli)
		for _, o := range d.Oturumlar {
			parca := "tepsi yok"
			if o.Yardimci {
				parca = fmt.Sprintf("tepsi çalışıyor (PID %d)", o.YardimciPID)
			}
			a.yaz("  Oturum %d    : %s, %s", o.Kimlik, o.Kullanici, parca)
		}
	}

	b := istemci.BilgiTopla()
	a.yaz("")
	a.yaz("Wake-on-LAN tanılaması (salt okunur)")
	for _, kart := range b.Ag {
		tur := "bilinmiyor"
		if kart.Kablolu != nil {
			tur = "kablosuz"
			if *kart.Kablolu {
				tur = "kablolu"
			}
		}
		a.yaz("  %s: %s, %s, %s", kart.Ad, kart.Mac, kart.IP, tur)
	}
	if u := b.Uyanma; u != nil {
		if u.HizliBaslatma != nil {
			if *u.HizliBaslatma {
				a.yaz("  Hızlı Başlatma: AÇIK — kapatılmış PC uzaktan uyandırılamaz (Denetim Masası > Güç Seçenekleri)")
			} else {
				a.yaz("  Hızlı Başlatma: kapalı")
			}
		}
		if u.Uyandiranlar != nil {
			if len(u.Uyandiranlar) == 0 {
				a.yaz("  Uyandırabilen aygıt yok (ağ kartı özelliklerinde \"Bu aygıtın bilgisayarı uyandırmasına izin ver\")")
			} else {
				a.yaz("  Uyandırabilen aygıtlar: %s", strings.Join(u.Uyandiranlar, "; "))
			}
		}
		if u.Hata != "" {
			a.yaz("  Tanılama uyarısı: %s", u.Hata)
		}
	}
	a.yaz("")
	a.yaz("Koruma: yukarıdaki \"Koruma\" bölümü. Kurulum ve servis yalnız bu ikili için iki güvenlik duvarı kuralı")
	a.yaz("  (%s, %s) ekler; kapatmak: kur --guvenlik-duvari-kurali=false.", koruma.KuralGiden, koruma.KuralGelen)
	a.yaz("  Defender dışlaması yeni kurulumda eklenmez; yanlış alarm çıkarsa yalnız %s klasörü için: kur --defender-dislama", filepath.Dir(a.Ikili))
	a.yaz("  Başka ayara dokunulmaz. Kaldırınca ikisi de silinir.")
	a.yaz("")
	a.yaz("Durum: maestro-ajan-istemci durum   ·   Durdurma: Maestro'dan kod alın (maestro-ajan durdurma-kodu %s)", k.Ad)
}

// ServisBilgisi, kurulu servisin salt okunur bilgisidir.
type ServisBilgisi struct {
	Kurulu     bool
	Durum      svc.State
	PID        uint32
	Ikili      string
	VeriDizini string
	Baslangic  uint32 // mgr.StartAutomatic...
	Gecikmeli  bool
}

// ServisSorgula, servisi yalniz sorgu yetkisiyle (yukseltme gerekmez) okur.
func ServisSorgula() (ServisBilgisi, error) {
	var b ServisBilgisi
	h, err := windows.OpenSCManager(nil, nil, windows.SC_MANAGER_CONNECT)
	if err != nil {
		return b, err
	}
	defer windows.CloseServiceHandle(h)
	ad, _ := syscall.UTF16PtrFromString(servis.ServisAdi)
	sh, err := windows.OpenService(h, ad, windows.SERVICE_QUERY_STATUS|windows.SERVICE_QUERY_CONFIG)
	if errors.Is(err, windows.ERROR_SERVICE_DOES_NOT_EXIST) {
		return b, nil
	}
	if err != nil {
		return b, err
	}
	s := &mgr.Service{Name: servis.ServisAdi, Handle: sh}
	defer s.Close()
	b.Kurulu = true
	if st, err := s.Query(); err == nil {
		b.Durum, b.PID = st.State, st.ProcessId
	}
	if c, err := s.Config(); err == nil {
		b.Baslangic, b.Gecikmeli = c.StartType, c.DelayedAutoStart
		b.Ikili, b.VeriDizini = komutSatiriCoz(c.BinaryPathName)
	}
	return b, nil
}

// komutSatiriCoz, servis komut satirindan ikiliyi ve --veri degerini ceker.
func komutSatiriCoz(satir string) (ikili, veri string) {
	arg, err := windows.DecomposeCommandLine(satir)
	if err != nil || len(arg) == 0 {
		return satir, ""
	}
	ikili = arg[0]
	for i := 1; i+1 < len(arg); i++ {
		if arg[i] == "--veri" || arg[i] == "-veri" {
			veri = arg[i+1]
		}
	}
	return ikili, veri
}

// DurmasiniBekle, servisin durmasini (ya da onplan servisinin borusunun
// kalkmasini) bekler.
func DurmasiniBekle(onek string, onplan bool, sure time.Duration) error {
	son := time.Now().Add(sure)
	for time.Now().Before(son) {
		if onplan {
			if !servis.BoruVarMi(onek) {
				return nil
			}
		} else {
			b, err := ServisSorgula()
			if err != nil {
				return err
			}
			if !b.Kurulu || b.Durum == svc.Stopped {
				return nil
			}
		}
		time.Sleep(300 * time.Millisecond)
	}
	return errors.New("servis süre içinde durmadı")
}

// KaldirmaSonrasi, servis kaldirildiktan (durdu ve kaydi silindi) sonra
// dosyalari temizler: ikili (calisiyorsa yeniden baslatmada silinir),
// bossa Maestro klasoru ve (veriyiKoru degilse) veri klasoru.
func KaldirmaSonrasi(b ServisBilgisi, veriyiKoru bool, cikis io.Writer) {
	// Kaydin silinmesini bekle (servis kapaninca SCM siler).
	son := time.Now().Add(10 * time.Second)
	for time.Now().Before(son) {
		if g, err := ServisSorgula(); err == nil && !g.Kurulu {
			break
		}
		time.Sleep(300 * time.Millisecond)
	}
	if b.Ikili != "" {
		// Gorev 3.6: yalniz bizimle eslesen iki kural ve tam bu klasorun
		// Defender dislamasi kaldirilir (ayar kapali olsa da).
		ctx, iptal := context.WithTimeout(context.Background(), koruma.ToplamSure)
		for _, s := range koruma.Temizle(ctx, b.Ikili, true, true, nil) {
			fmt.Fprintf(cikis, "Koruma: %s\n", s)
		}
		iptal()
		if err := os.Remove(b.Ikili); err != nil {
			p, _ := windows.UTF16PtrFromString(b.Ikili)
			if merr := windows.MoveFileEx(p, nil, windows.MOVEFILE_DELAY_UNTIL_REBOOT); merr == nil {
				fmt.Fprintf(cikis, "İkili şu an kullanımda; yeniden başlatmada silinecek: %s\n", b.Ikili)
			} else {
				fmt.Fprintf(cikis, "İkili silinemedi (%s): %v\n", b.Ikili, err)
			}
		} else {
			fmt.Fprintf(cikis, "İkili silindi: %s\n", b.Ikili)
		}
		// Guncellemenin biraktiklari (.eski, .yeni, .bozuk) da silinir.
		for _, y := range kaldirma.IkiliKalintilari(b.Ikili)[1:] {
			if err := os.Remove(y); err == nil {
				fmt.Fprintf(cikis, "Silindi: %s\n", y)
			}
		}
		_ = os.Remove(filepath.Dir(b.Ikili)) // bossa
	}
	if b.VeriDizini != "" && !veriyiKoru {
		if err := os.RemoveAll(b.VeriDizini); err != nil {
			fmt.Fprintf(cikis, "Veri klasörü silinemedi (%s): %v\n", b.VeriDizini, err)
		} else {
			fmt.Fprintf(cikis, "Veri klasörü (kimlik dahil) silindi: %s\n", b.VeriDizini)
			_ = os.Remove(filepath.Dir(b.VeriDizini)) // bossa ProgramData\Maestro
		}
	} else if b.VeriDizini != "" {
		fmt.Fprintf(cikis, "Veri klasörü korundu: %s\n", b.VeriDizini)
	}
}
