package elkontrol

import (
	"context"
	"errors"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/kumanda"
)

// kisayolKaydi, sahte kisayol yurutucusudur: istekleri kaydeder; yakinlastirmada
// el kontrolunun tekerlegini (kayitSurucu'ya gider) cagirir.
type kisayolKaydi struct {
	mu    sync.Mutex
	l     []ElKisayolu
	hata  error
	kanca []string // Kancalar.Kisayol
}

func (k *kisayolKaydi) yurut(_ context.Context, ks ElKisayolu) error {
	k.mu.Lock()
	k.l = append(k.l, ks)
	h := k.hata
	k.mu.Unlock()
	if h == nil && (ks.Ad == el.KisayolYakinlastir || ks.Ad == el.KisayolUzaklastir) {
		dy := 120 * max(ks.Adim, 1)
		if ks.Ad == el.KisayolUzaklastir {
			dy = -dy
		}
		return ks.Tekerlek(dy)
	}
	return h
}

func (k *kisayolKaydi) kancala(ks ElKisayolu, alistirma bool, err error) {
	k.mu.Lock()
	defer k.mu.Unlock()
	s := ks.String()
	if alistirma {
		s = "alistirma " + s
	}
	if err != nil {
		s += " HATA " + err.Error()
	}
	k.kanca = append(k.kanca, s)
}

func (k *kisayolKaydi) ozet() []string {
	k.mu.Lock()
	defer k.mu.Unlock()
	var l []el.Eylem
	for _, ks := range k.l {
		l = append(l, el.Eylem{T: "kisayol", Ad: ks.Ad, Yon: ks.Yon, Adim: ks.Adim, DX: ks.DX, DY: ks.DY})
	}
	return el.EylemOzeti(l)
}

func (k *kisayolKaydi) sayi() int {
	k.mu.Lock()
	defer k.mu.Unlock()
	return len(k.l)
}

func (k *kisayolKaydi) kancalar() []string {
	k.mu.Lock()
	defer k.mu.Unlock()
	return append([]string(nil), k.kanca...)
}

func kisayolOturumu(t *testing.T, a Ayar) (*sinamaKurulumu, *kisayolKaydi) {
	t.Helper()
	kk := &kisayolKaydi{}
	if a.Kisayol == nil {
		a.Kisayol = kk.yurut
	}
	a.Kancalar.Kisayol = kk.kancala
	return sinamaOturumu(t, a), kk
}

func kisayolEylemi(ad string) el.Eylem { return el.Eylem{T: "kisayol", Ad: ad} }

// TestKisayolListesiKumandaylaAyni: kumandanin yurutebildigi el kisayollari,
// el paketinin kapali listesinin (ic kisayol haric) aynisidir.
func TestKisayolListesiKumandaylaAyni(t *testing.T) {
	var dis []string
	for _, ad := range el.KisayolAdlari {
		if !el.IcKisayol(ad) {
			dis = append(dis, ad)
		}
	}
	k := slices.Clone(kumanda.ElKisayollari)
	slices.Sort(dis)
	slices.Sort(k)
	if strings.Join(dis, ",") != strings.Join(k, ",") {
		t.Fatalf("el %v, kumanda %v", dis, k)
	}
}

func TestKisayolKapilari(t *testing.T) {
	k, kk := kisayolOturumu(t, Ayar{Kaynak: KaynakSentetik})
	o := k.o
	n := int64(0)
	kare := func(e ...el.Eylem) {
		n++
		o.ileti(kareIletisi(n, "ETKIN", nil, "", e...))
	}
	// Yapilir.
	kare(kisayolEylemi("ses_ac"))
	bekleKosul(t, "ses_ac yürütüldü", func() bool { return kk.sayi() == 1 })
	var s el.KisayolSonucu
	bekleKosul(t, "sonuç sayfaya", func() bool { return k.p.son("kisayol_sonuc", &s) && s.Tamam && s.Etiket == "Ses +" })
	// Ayni kisayol hemen yeniden: atilir (siklik siniri).
	kare(kisayolEylemi("ses_ac"))
	time.Sleep(50 * time.Millisecond)
	if kk.sayi() != 1 {
		t.Fatal("sık gelen kısayol atılmadı")
	}
	// Bilinmeyen ad, serbest metin: yurutulmez.
	kare(el.Eylem{T: "kisayol", Ad: "klavye_yaz"}, el.Eylem{T: "kisayol", Ad: "pencere_kapat"}, el.Eylem{T: "kisayol", Ad: "yakinlastir", Adim: 99})
	// Ana anahtar kapali: yurutulmez.
	o.kisayol(IsKontrol)
	kare(kisayolEylemi("medya_sonraki"))
	o.kisayol(IsKontrol)
	// Gercek fare duraklatmasi: yurutulmez.
	o.f.Duraklat(time.Second, "gerçek fare")
	kare(kisayolEylemi("masaustu_goster"))
	// "dur" beklerken: yurutulmez.
	o.Beklet("sınama")
	kare(kisayolEylemi("medya_oynat_duraklat"))
	time.Sleep(100 * time.Millisecond)
	if kk.sayi() != 1 {
		t.Fatalf("kapılar geçildi: %v", kk.ozet())
	}
	h := strings.Join(kk.kancalar(), "\n")
	for _, parca := range []string{"klavye_yaz", "pencere_kapat", "el kontrolü kapalı", "duraklatıldı"} {
		if !strings.Contains(h, parca) && !k.g.var_(parca) {
			t.Errorf("%q reddi bildirilmedi:\n%s", parca, h)
		}
	}
	if strings.Contains(h, "medya_oynat_duraklat") {
		t.Error("dur beklerken kısayol işlendi")
	}
}

func TestKisayolAlistirmaVeIc(t *testing.T) {
	// Alistirma: yurutucu cagrilmaz, kanca ve gunluk "alistirma" der; ic kisayol da kapatmaz.
	k, kk := kisayolOturumu(t, Ayar{Kip: KipAlistirma, Kaynak: KaynakSentetik})
	k.o.ileti(kareIletisi(1, "ETKIN", nil, "", kisayolEylemi("ses_ac"), kisayolEylemi("kamera_kapat")))
	time.Sleep(50 * time.Millisecond)
	if kk.sayi() != 0 || !strings.Contains(strings.Join(kk.kancalar(), ","), "alistirma kisayol:ses_ac") || !k.g.var_("ALIŞTIRMA kısayol") {
		t.Fatalf("alıştırma: %v %v", kk.ozet(), kk.kancalar())
	}
	select {
	case n := <-k.o.Cikis():
		t.Fatalf("alıştırmada kamera kapandı: %s", n)
	default:
	}
	// Gercek: kamera_kapat oturumu kapattirir (Cikis), yurutucuye gitmez.
	k2, kk2 := kisayolOturumu(t, Ayar{Kaynak: KaynakSentetik})
	k2.o.ileti(kareIletisi(1, "ETKIN", nil, "", kisayolEylemi("kamera_kapat")))
	select {
	case n := <-k2.o.Cikis():
		if !strings.Contains(n, "Kamerayı kapat") {
			t.Fatalf("neden %q", n)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("kamera_kapat çıkış üretmedi")
	}
	if kk2.sayi() != 0 {
		t.Fatal("iç kısayol yürütücüye gitti")
	}
	// Yurutucu yoksa reddedilir; yurutucu hatasi sayfaya neden olarak gider.
	k3 := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	k3.o.ileti(kareIletisi(1, "ETKIN", nil, "", kisayolEylemi("ses_ac")))
	var s el.KisayolSonucu
	bekleKosul(t, "yürütücü yok", func() bool {
		return k3.p.son("kisayol_sonuc", &s) && !s.Tamam && strings.Contains(s.Neden, "yürütücü")
	})
	k4, kk4 := kisayolOturumu(t, Ayar{Kaynak: KaynakSentetik})
	kk4.hata = errors.New("Maestro'nun onay yüzeyi önde")
	k4.o.ileti(kareIletisi(1, "ETKIN", nil, "", kisayolEylemi("ses_kis")))
	bekleKosul(t, "red nedeni", func() bool {
		return k4.p.son("kisayol_sonuc", &s) && !s.Tamam && strings.Contains(s.Neden, "onay yüzeyi")
	})
}

func TestKisayolTasimaBirikir(t *testing.T) {
	k, kk := kisayolOturumu(t, Ayar{Kaynak: KaynakSentetik})
	toplamX, toplamY := 0, 0
	for i := 0; i < 30; i++ {
		k.o.ileti(kareIletisi(int64(i+1), "ETKIN", nil, "", el.Eylem{T: "kisayol", Ad: "pencere_tasi", DX: 7, DY: -3}))
		toplamX, toplamY = toplamX+7, toplamY-3
	}
	bekleKosul(t, "taşıma bitti", func() bool {
		kk.mu.Lock()
		defer kk.mu.Unlock()
		x, y := 0, 0
		for _, s := range kk.l {
			x, y = x+s.DX, y+s.DY
		}
		return x == toplamX && y == toplamY
	})
	if kk.sayi() >= 30 {
		t.Logf("not: taşıma adımları birleşmedi (%d istek)", kk.sayi())
	}
}

// TestSentetikHareketlerUctanUca: sayfanin el mantigi (Node) Asama 13
// senaryolarinin iletilerini uretir; cekirdek kisayollari yurutucuye verir;
// yurutucunun aldigi kisayollar senaryonun beklenenidir ve hicbir fare tiki yoktur.
func TestSentetikHareketlerUctanUca(t *testing.T) {
	for _, kip := range []string{"goreli", "mutlak"} {
		for _, sen := range []string{"halka", "iki_el", "savurma"} {
			t.Run(kip+"/"+sen, func(t *testing.T) {
				ayar := kipAyarla(cimdikEsikleri(el.Varsayilan()), kip)
				for _, h := range []string{"hareket_halka", "hareket_yakinlastir", "hareket_pencere", "hareket_tasi", "hareket_firlat", "hareket_sallama"} {
					ayar[h] = "acik"
				}
				k, kk := kisayolOturumu(t, Ayar{Kaynak: KaynakSentetik, Senaryo: sen, ElAyar: ayar})
				beklenen, sayfa, _, _ := sentetikKos(t, k, sentetikIletiler(t, sen, ayar))
				if strings.Join(sayfa, ",") != strings.Join(beklenen, ",") {
					t.Fatalf("sayfa %v, beklenen %v", sayfa, beklenen)
				}
				bekleKosul(t, "kısayollar yürütüldü", func() bool { return strings.Join(kk.ozet(), ",") == strings.Join(beklenen, ",") })
				if d := k.s.dugmeler(); slices.ContainsFunc(d, func(s string) bool { return strings.HasPrefix(s, "bas") }) {
					t.Fatalf("fare tıkı üretildi: %v", d)
				}
				if sen == "iki_el" {
					// Yakinlastirma tekerlegi el kontrolunun kendi fare koprusunden (imza MAEL) gitti.
					tek := 0
					for _, d := range k.s.dugmeler() {
						if strings.HasPrefix(d, "tekerlek") {
							tek++
						}
					}
					if tek == 0 {
						t.Fatal("yakınlaştırma tekerleği verilmedi")
					}
				}
			})
		}
	}
}
