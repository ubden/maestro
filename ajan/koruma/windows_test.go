//go:build windows

package koruma

// Bu sinamalar YALNIZ OKUR: gercek guvenlik duvari kural deposuna ekleme ya
// da silme yapilmaz (comDuvar.Ekle / Sil hic cagrilmaz), Defender betigi
// yalniz IslemOku ile calistirilir. Yazicilarin vtable siralari, kural
// deposuna eklenmeyen bagimsiz bir NetFwRule nesnesinde yaz-oku ile
// dogrulanir. Yukseltilmemis istemde calisir.

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"runtime"
	"strings"
	"testing"
	"time"

	"golang.org/x/sys/windows"
)

// comIcinde, f'yi kilitli ve COM'u baslatilmis bir is parcaciginda calistirir.
func comIcinde(t *testing.T, f func()) {
	t.Helper()
	bitti := make(chan struct{})
	go func() {
		defer close(bitti)
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		bitir, err := comBaslat()
		if err != nil {
			t.Error(err)
			return
		}
		defer bitir()
		f()
	}()
	<-bitti
}

func TestCOMOkuyucularGercekKurallarla(t *testing.T) {
	comIcinde(t, func() {
		d, err := comDuvarAc()
		if err != nil {
			t.Fatalf("NetFwPolicy2 açılamadı: %v", err)
		}
		defer d.kapat()
		n, err := d.Sayi()
		if err != nil || n <= 0 {
			t.Fatalf("get_Count: %d %v", n, err)
		}
		tum, err := d.TumKurallar()
		if err != nil {
			t.Fatalf("sıralama: %v", err)
		}
		// Sayim ile siralama ayni sayida kural vermeli (get_Count ve _NewEnum).
		if len(tum) != n {
			t.Fatalf("get_Count %d, sıralanan %d", n, len(tum))
		}
		programli, gelen, giden, izin, engel := 0, 0, 0, 0, 0
		for _, k := range tum {
			if k.Ad == "" {
				t.Fatalf("adsız kural: %#v", k)
			}
			switch k.Yon {
			case YonGelen:
				gelen++
			case YonGiden:
				giden++
			default:
				t.Fatalf("yön beklenmedik (get_Direction sırası yanlış?): %#v", k)
			}
			switch k.Eylem {
			case EylemIzin:
				izin++
			case EylemEngelle:
				engel++
			default:
				t.Fatalf("eylem beklenmedik (get_Action sırası yanlış?): %#v", k)
			}
			if k.Profiller == 0 || (k.Profiller != ProfilHepsi && k.Profiller&^profilMaske != 0) {
				t.Fatalf("profil beklenmedik (get_Profiles sırası yanlış?): %#v", k)
			}
			if k.Protokol < 0 || k.Protokol > 256 {
				t.Fatalf("protokol beklenmedik (get_Protocol sırası yanlış?): %#v", k)
			}
			if k.Program != "" {
				programli++
				if strings.Contains(k.Program, "%") && !strings.Contains(strings.ToLower(k.Program), "%systemroot%") {
					t.Logf("açılmamış ortam değişkeni: %s", k.Program)
				}
			}
		}
		if programli == 0 || gelen == 0 || giden == 0 || izin == 0 {
			t.Fatalf("gerçekçi olmayan dağılım: programlı %d, gelen %d, giden %d, izin %d", programli, gelen, giden, izin)
		}
		t.Logf("%d kural: %d gelen, %d giden, %d izin, %d engelle, %d programlı", n, gelen, giden, izin, engel, programli)

		// Item (10): ilk kuralin adiyla ayni ada sahip bir kural dondurur.
		ilk := tum[0]
		o, err := d.Oge(ilk.Ad)
		if err != nil || !strings.EqualFold(o.Ad, ilk.Ad) {
			t.Fatalf("Item(%q): %#v %v", ilk.Ad, o, err)
		}
		// Kurallar(ad) siralamanin suzulmus halidir.
		secili, err := d.Kurallar(ilk.Ad)
		if err != nil || len(secili) == 0 {
			t.Fatalf("Kurallar(%q): %d %v", ilk.Ad, len(secili), err)
		}
		bizim, err := d.Kurallar(KuralGiden, KuralGelen)
		if err != nil {
			t.Fatal(err)
		}
		t.Logf("bu makinede Maestro kuralı: %d", len(bizim))

		// Politika okuyuculari (7, 8, 28) S_OK donmeli; yazici olsalardi
		// yukseltilmemis istemde erisim reddi (0x80070005) donerdi.
		oz, err := d.Ozet()
		if err != nil {
			t.Fatalf("Ozet: %v", err)
		}
		t.Logf("özet: %+v", oz)
	})
}

// TestCOMKuralOrnegiYakala, MAESTRO_KORUMA_KURAL_YAKALA verilince gercek
// kurallardan yalniz sistem yollu (kullanici yolu olmayan) birkacini, ham
// ApplicationName ile testdata icin yazar.
func TestCOMKuralOrnegiYakala(t *testing.T) {
	hedef := os.Getenv("MAESTRO_KORUMA_KURAL_YAKALA")
	if hedef == "" {
		t.Skip("MAESTRO_KORUMA_KURAL_YAKALA verilmedi")
	}
	comIcinde(t, func() {
		d, err := comDuvarAc()
		if err != nil {
			t.Fatal(err)
		}
		defer d.kapat()
		type ornek struct {
			Ad, HamProgram           string
			Yon, Eylem, Profil, Prot int
			Etkin                    bool
		}
		var l []ornek
		_ = d.sirala(func(r *comNesne) error {
			ham, _ := r.metinAl(kuralProgram, "")
			alt := strings.ToLower(ham)
			if len(l) >= 8 || !(strings.HasPrefix(alt, "%systemroot%") || strings.HasPrefix(alt, `c:\windows\`) || alt == "system") {
				return nil
			}
			k, err := kuralOku(r)
			if err == nil {
				l = append(l, ornek{k.Ad, ham, k.Yon, k.Eylem, k.Profiller, k.Protokol, k.Etkin})
			}
			return nil
		})
		ham, _ := json.MarshalIndent(l, "", "  ")
		if err := os.WriteFile(hedef, append(ham, '\n'), 0o600); err != nil {
			t.Fatal(err)
		}
	})
}

func TestCOMYazicilarBagimsizNesnede(t *testing.T) {
	comIcinde(t, func() {
		for _, iste := range append(IstenenKurallar(`C:\Maestro-sinama\yok\maestro-ajan-istemci.exe`),
			Kural{Ad: "Maestro sınama (eklenmez) ğüşİ", Aciklama: "x", Grup: "g", Program: `D:\a b\c.exe`,
				Yon: YonGiden, Eylem: EylemEngelle, Etkin: false, Profiller: ProfilGenel, Protokol: 6}) {
			r, err := yeniKuralNesnesi()
			if err != nil {
				t.Fatalf("NetFwRule: %v", err)
			}
			if err := kuralYaz(r, iste); err != nil {
				r.release()
				t.Fatalf("kuralYaz: %v", err)
			}
			geri, err := kuralOku(r)
			r.release()
			if err != nil {
				t.Fatalf("kuralOku: %v", err)
			}
			if geri != iste {
				t.Fatalf("yaz-oku farklı (put/get sırası yanlış?):\n yazılan %#v\n okunan  %#v", iste, geri)
			}
		}
	})
}

func TestKilitSureclerArasi(t *testing.T) {
	ad := fmt.Sprintf(`Local\MaestroKorumaSinama-%d`, os.Getpid())
	al := kilitAl(ad)
	tut := make(chan func())
	birakildi := make(chan struct{})
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		birak, err := al(time.Second)
		if err != nil {
			t.Error(err)
			close(tut)
			return
		}
		tut <- birak
		<-birakildi
		birak()
	}()
	if _, ok := <-tut; !ok {
		return
	}
	// Baska is parcacigi kilidi alamaz.
	sonuc := make(chan error, 1)
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		birak, err := al(200 * time.Millisecond)
		if err == nil {
			birak()
		}
		sonuc <- err
	}()
	if err := <-sonuc; err == nil {
		t.Fatal("kilit tutulurken ikinci alış başarılı olmamalı")
	}
	close(birakildi)
	time.Sleep(100 * time.Millisecond)
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		birak, err := al(time.Second)
		if err == nil {
			birak()
		}
		sonuc <- err
	}()
	if err := <-sonuc; err != nil {
		t.Fatalf("bırakıldıktan sonra kilit alınmalı: %v", err)
	}
}

func TestPowerShellBetigiSaltOkunur(t *testing.T) {
	p := &psDefender{powershell: powerShellYolu(), sure: PowerShellSuresi}
	ham, err := p.hamCalistir(context.Background(), IslemOku, `C:\Program Files\Maestro`)
	if err != nil {
		t.Fatalf("betik: %v\n%s", err, ham)
	}
	if yol := os.Getenv("MAESTRO_KORUMA_YAKALA"); yol != "" {
		if err := os.WriteFile(yol, ham, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	r, err := RaporCoz(ham)
	if err != nil {
		t.Fatalf("rapor: %v\n%s", err, ham)
	}
	if !strings.HasPrefix(r.Surum, "5.1") {
		t.Errorf("Windows PowerShell 5.1 bekleniyordu: %q", r.Surum)
	}
	if r.Islem != "" || r.IslemHata != nil {
		t.Fatalf("okuma kipinde işlem yapılmamalı: %#v", r)
	}
	if !r.Komut || r.Durum == nil {
		t.Skipf("bu makinede Defender modülü/durumu yok: %#v", r)
	}
	yukseltilmis := windows.GetCurrentProcessToken().IsElevated()
	if !yukseltilmis && !r.dislamaOkunamaz() {
		t.Errorf("yükseltilmemiş istemde dışlama listesi okunamamalıydı: %q", r.Dislamalar)
	}
	t.Logf("PowerShell %s, kip %q, gerçek zamanlı %v, kurcalama %v, liste okunamıyor %v, AV %d, ilke %+v",
		r.Surum, r.Durum.Mod, r.Durum.RTP, r.Durum.Kurcalama, r.dislamaOkunamaz(), len(r.AV), p.Ilke())
}
