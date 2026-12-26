package ses

import (
	"encoding/binary"
	"errors"
	"fmt"
	"math"
	"math/rand/v2"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

// senaryo, bir sinama parcasi ve beklenen algilama sayisidir.
type senaryo struct {
	ornek    []float64
	beklenen int
}

type kategori struct {
	ad      string
	adet    int
	uret    func(r *rand.Rand) senaryo
	zorunlu bool    // oran esigi sinamada denetlenir
	esik    float64 // pozitifte en az yakalama, negatifte en cok yanlis kabul orani
}

// akis, parcayi 30 ms'lik dilimlerle (yakalama paketleri gibi) isler.
func akis(a Ayarlar, x []float64, aciklama func(Gerekce)) []Algilama {
	al := YeniAlgilayici(a)
	al.Aciklama(aciklama)
	var sonuc []Algilama
	buf := make([]float32, 480)
	for i := 0; i < len(x); i += len(buf) {
		n := min(len(buf), len(x)-i)
		for j := 0; j < n; j++ {
			buf[j] = float32(x[i+j])
		}
		sonuc = append(sonuc, al.Isle(buf[:n])...)
	}
	return sonuc
}

// yerlesim, gurultu tabani ustune olaylari koyar.
func yerlesim(r *rand.Rand, sure float64, tabanDb float64) []float64 {
	return odaGurultusu(r, int(sure*fs), tabanDb)
}

func ciftAlkisSenaryosu(r *rand.Rand, tabanDb, seviyeMin, seviyeMax, drDb, rt60 float64, aralik [2]float64) senaryo {
	x := yerlesim(r, 4, tabanDb)
	sev := us(r, seviyeMin, seviyeMax)
	fark := us(r, -3, 3)
	t1 := 1.2 + us(r, 0, 0.3)
	t2 := t1 + us(r, aralik[0], aralik[1])/1000
	ekle(x, alkis(r, sev, drDb, rt60), int(t1*fs), 1)
	ekle(x, alkis(r, sev+fark, drDb, rt60), int(t2*fs), 1)
	return senaryo{x, 1}
}

func kategoriler() []kategori {
	normal := [2]float64{200, 600}
	return []kategori{
		{"çift alkış, temiz (taban -60, tepe -30..-10)", 60, func(r *rand.Rand) senaryo {
			return ciftAlkisSenaryosu(r, -60, -30, -10, 0, 0, normal)
		}, true, 0.95},
		{"çift alkış, oda yankısı (D/R -15 dB, RT60 0.5 sn)", 60, func(r *rand.Rand) senaryo {
			return ciftAlkisSenaryosu(r, -58, -28, -12, -15, 0.5, normal)
		}, true, 0.95},
		{"çift alkış, uzak/yankılı (D/R -8 dB, RT60 0.8 sn)", 40, func(r *rand.Rand) senaryo {
			return ciftAlkisSenaryosu(r, -55, -32, -18, -8, 0.8, normal)
		}, false, 0},
		{"çift alkış, SNR ~28 dB (gürültülü oda)", 60, func(r *rand.Rand) senaryo {
			return ciftAlkisSenaryosu(r, -46, -20, -16, -15, 0.4, normal)
		}, true, 0.90},
		{"çift alkış, SNR ~20 dB", 40, func(r *rand.Rand) senaryo {
			return ciftAlkisSenaryosu(r, -40, -22, -18, -15, 0.4, normal)
		}, false, 0},
		{"çift alkış, arkada konuşma (alkıştan 20 dB düşük)", 40, func(r *rand.Rand) senaryo {
			s := ciftAlkisSenaryosu(r, -60, -18, -14, -15, 0.4, normal)
			ekle(s.ornek, konusma(r, 4, -36), 0, 1)
			return s
		}, false, 0},
		{"çift alkış, müzik üstünde (trampetten ~6 dB yüksek)", 30, func(r *rand.Rand) senaryo {
			s := ciftAlkisSenaryosu(r, -60, -14, -12, -15, 0.4, normal)
			ekle(s.ornek, muzik(r, 4, us(r, 90, 140), -20), 0, 1)
			return s
		}, false, 0},
		{"tek alkış", 60, func(r *rand.Rand) senaryo {
			x := yerlesim(r, 3, -60)
			ekle(x, alkis(r, us(r, -30, -10), -15, 0.4), int(1.3*fs), 1)
			return senaryo{x, 0}
		}, true, 0.05},
		{"üçlü alkış (250-400 ms arayla)", 60, func(r *rand.Rand) senaryo {
			x := yerlesim(r, 4, -60)
			sev := us(r, -28, -12)
			t := 1.2
			for k := 0; k < 3; k++ {
				ekle(x, alkis(r, sev+us(r, -2, 2), -15, 0.4), int(t*fs), 1)
				t += us(r, 250, 400) / 1000
			}
			return senaryo{x, 0}
		}, true, 0.05},
		{"aralık dışı çift (80-130 ya da 800-1000 ms)", 40, func(r *rand.Rand) senaryo {
			ar := [2]float64{80, 130}
			if r.IntN(2) == 0 {
				ar = [2]float64{800, 1000}
			}
			s := ciftAlkisSenaryosu(r, -60, -28, -12, -15, 0.4, ar)
			s.beklenen = 0
			return s
		}, true, 0.05},
		{"konuşma (4 sn, -30..-15 dBFS)", 60, func(r *rand.Rand) senaryo {
			x := yerlesim(r, 5, -60)
			ekle(x, konusma(r, 3.8, us(r, -30, -15)), int(0.8*fs), 1)
			return senaryo{x, 0}
		}, true, 0.05},
		{"klavye, sürekli yazma (3-8 tuş/sn)", 60, func(r *rand.Rand) senaryo {
			x := yerlesim(r, 5, -60)
			t := 0.8
			for t < 4.5 {
				ekle(x, klavyeTusu(r, us(r, -32, -18)), int(t*fs), 1)
				t += us(r, 0.12, 0.33)
			}
			return senaryo{x, 0}
		}, true, 0.05},
		{"klavye, sessizlikte iki tuş (200-500 ms)", 60, func(r *rand.Rand) senaryo {
			x := yerlesim(r, 4, -60)
			sev := us(r, -30, -18)
			t1 := 1.3
			ekle(x, klavyeTusu(r, sev), int(t1*fs), 1)
			ekle(x, klavyeTusu(r, sev+us(r, -2, 2)), int((t1+us(r, 0.2, 0.5))*fs), 1)
			return senaryo{x, 0}
		}, true, 0.05},
		{"kapı çarpması / gümbür (tek ve iki)", 40, func(r *rand.Rand) senaryo {
			x := yerlesim(r, 4, -58)
			sev := us(r, -20, -6)
			ekle(x, kapi(r, sev), int(1.2*fs), 1)
			if r.IntN(2) == 0 {
				ekle(x, kapi(r, sev+us(r, -3, 3)), int((1.2+us(r, 0.25, 0.5))*fs), 1)
			}
			return senaryo{x, 0}
		}, true, 0.05},
		{"müzik: davul + akor (90-160 BPM)", 40, func(r *rand.Rand) senaryo {
			x := yerlesim(r, 7, -60)
			ekle(x, muzik(r, 6, us(r, 90, 160), us(r, -26, -12)), int(0.6*fs), 1)
			return senaryo{x, 0}
		}, true, 0.05},
	}
}

type sonucSatiri struct {
	ad                      string
	adet, beklenen, bulunan int
	yanlisKabul, kacan      int
	nedenler                map[string]int
}

func calistirKategori(k kategori, a Ayarlar, tohum uint64) sonucSatiri {
	r := rand.New(rand.NewPCG(tohum, 0x5eed))
	s := sonucSatiri{ad: k.ad, adet: k.adet, nedenler: map[string]int{}}
	for i := 0; i < k.adet; i++ {
		sn := k.uret(r)
		al := akis(a, sn.ornek, func(g Gerekce) {
			if g.Asama != "tek" {
				s.nedenler[g.Asama+"/"+g.Neden]++
			}
		})
		s.beklenen += sn.beklenen
		s.bulunan += min(len(al), sn.beklenen)
		if len(al) > sn.beklenen {
			s.yanlisKabul += len(al) - sn.beklenen
		}
		if len(al) < sn.beklenen {
			s.kacan += sn.beklenen - len(al)
		}
	}
	return s
}

func enCokNedenler(m map[string]int, n int) string {
	type kv struct {
		k string
		v int
	}
	var l []kv
	for k, v := range m {
		l = append(l, kv{k, v})
	}
	sort.Slice(l, func(i, j int) bool { return l[i].v > l[j].v || (l[i].v == l[j].v && l[i].k < l[j].k) })
	var p []string
	for i := 0; i < len(l) && i < n; i++ {
		p = append(p, fmt.Sprintf("%s:%d", l[i].k, l[i].v))
	}
	return strings.Join(p, " ")
}

func TestDerlemOranlari(t *testing.T) {
	for _, h := range []int{5, 3, 8} {
		a := VarsayilanAyarlar(h)
		t.Logf("--- hassasiyet %d ---", h)
		t.Logf("%-52s %5s %8s %8s %8s  %s", "kategori", "adet", "yakalama", "yanlış+", "kaçan", "en sık red nedenleri")
		for i, k := range kategoriler() {
			s := calistirKategori(k, a, uint64(1000+i))
			oran := ""
			if s.beklenen > 0 {
				oran = fmt.Sprintf("%d/%d", s.bulunan, s.beklenen)
			} else {
				oran = "-"
			}
			t.Logf("%-52s %5d %8s %8d %8d  %s", k.ad, s.adet, oran, s.yanlisKabul, s.kacan, enCokNedenler(s.nedenler, 3))
			if h != 5 || !k.zorunlu {
				continue
			}
			if s.beklenen > 0 {
				if got := float64(s.beklenen-s.kacan) / float64(s.beklenen); got < k.esik {
					t.Errorf("%s: yakalama %.2f < %.2f", k.ad, got, k.esik)
				}
			}
			if fa := float64(s.yanlisKabul) / float64(s.adet); fa > k.esik && s.beklenen == 0 {
				t.Errorf("%s: yanlış kabul oranı %.2f > %.2f", k.ad, fa, k.esik)
			}
		}
	}
}

func TestVarsayilanAyarlarHassasiyet(t *testing.T) {
	a1, a5, a10 := VarsayilanAyarlar(1), VarsayilanAyarlar(0), VarsayilanAyarlar(99)
	if a5.Hassasiyet != 5 || a10.Hassasiyet != 10 || VarsayilanAyarlar(-3).Hassasiyet != 1 {
		t.Fatalf("hassasiyet kırpma yanlış: %d %d", a5.Hassasiyet, a10.Hassasiyet)
	}
	if !(a1.SNRMinDb > a5.SNRMinDb && a5.SNRMinDb > a10.SNRMinDb) {
		t.Errorf("SNR eşiği hassasiyetle düşmeli: %v %v %v", a1.SNRMinDb, a5.SNRMinDb, a10.SNRMinDb)
	}
	if !(a1.MutlakMinDbFS > a10.MutlakMinDbFS) {
		t.Errorf("mutlak eşik hassasiyetle düşmeli")
	}
}

// TestSogukluk: ardisik iki cift alkistan ikincisi bekleme suresinde
// kalirsa algilanmaz, sonra kalirsa algilanir.
func TestSogukluk(t *testing.T) {
	r := rand.New(rand.NewPCG(7, 7))
	a := VarsayilanAyarlar(5)
	x := odaGurultusu(r, int(8*fs), -60)
	yer := func(sn float64) {
		ekle(x, alkis(r, -15, -15, 0.4), int(sn*fs), 1)
		ekle(x, alkis(r, -15, -15, 0.4), int((sn+0.3)*fs), 1)
	}
	yer(1.0)
	yer(2.0) // ilk algilamadan ~0.7 sn sonra: soguklukta
	yer(5.0) // soguklugun disinda
	al := akis(a, x, nil)
	if len(al) != 2 {
		t.Fatalf("2 algılama bekleniyordu, %d: %v", len(al), al)
	}
	if al[0].Zaman.Seconds() < 1.2 || al[0].Zaman.Seconds() > 1.4 || al[1].Zaman.Seconds() < 5.2 || al[1].Zaman.Seconds() > 5.4 {
		t.Errorf("algılama zamanları beklenmedik: %v", al)
	}
	if al[0].Aralik.Milliseconds() < 280 || al[0].Aralik.Milliseconds() > 320 {
		t.Errorf("aralık %v, ~300 ms bekleniyordu", al[0].Aralik)
	}
}

// TestAciklamaNedenleri: aciklama geri cagrisi reddin nedenini bildirir.
func TestAciklamaNedenleri(t *testing.T) {
	r := rand.New(rand.NewPCG(9, 9))
	x := odaGurultusu(r, int(4*fs), -60)
	ekle(x, kapi(r, -10), int(1.2*fs), 1)
	var g []Gerekce
	akis(VarsayilanAyarlar(5), x, func(e Gerekce) { g = append(g, e) })
	if len(g) == 0 {
		t.Fatal("kapı sesi için gerekçe gelmedi")
	}
	if g[0].Asama != "vurus" || g[0].Neden == "" || g[0].Aciklama == "" {
		t.Errorf("gerekçe eksik: %+v", g[0])
	}
}

// --- Gercek kayitlar (istege bagli) ---
//
// MAESTRO_ALKIS_DERLEM, 16 kHz tek kanal 16 bit WAV dosyalarinin klasorudur
// (depoya girmez). Dosya adlari BigSoundBank (CC0) kimlikleridir; eslemeler
// gercekDosyalar'dadir. Klasor verilmezse sinama atlanir.

var gercekDosyalar = []struct{ ad, tur string }{
	{"1766", "tek kişi sürekli alkış (applause #2)"},
	{"1767", "tek kişi sürekli alkış (applause #3)"},
	{"0229", "klavye (computer keyboard)"},
	{"1733", "klavye (slow keyboard)"},
	{"1734", "klavye (quick keyboard)"},
	{"0103", "kapı çarpması #1"},
	{"0223", "kapı çarpması #2"},
	{"1501", "kapı çarpması #4"},
	{"3227", "elektronik davul"},
	{"0433", "davul şakası (ba-dum-tss)"},
}

func wavOku(yol string) ([]float64, error) {
	b, err := os.ReadFile(yol)
	if err != nil {
		return nil, err
	}
	if len(b) < 12 || string(b[0:4]) != "RIFF" || string(b[8:12]) != "WAVE" {
		return nil, errors.New("WAV değil")
	}
	var kanal, bit uint16
	var hz uint32
	for i := 12; i+8 <= len(b); {
		id, boy := string(b[i:i+4]), int(binary.LittleEndian.Uint32(b[i+4:]))
		govde := b[i+8 : min(len(b), i+8+boy)]
		switch id {
		case "fmt ":
			kanal, hz, bit = binary.LittleEndian.Uint16(govde[2:]), binary.LittleEndian.Uint32(govde[4:]), binary.LittleEndian.Uint16(govde[14:])
		case "data":
			if kanal != 1 || hz != AnalizHizi || bit != 16 {
				return nil, fmt.Errorf("16 kHz tek kanal 16 bit bekleniyordu: %d kanal %d Hz %d bit", kanal, hz, bit)
			}
			x := make([]float64, len(govde)/2)
			for k := range x {
				x[k] = float64(int16(binary.LittleEndian.Uint16(govde[2*k:]))) / 32768
			}
			return x, nil
		}
		i += 8 + boy + boy%2
	}
	return nil, errors.New("data bölümü yok")
}

// alkisAyikla, tek kisilik alkis kaydindan tek tek alkislari keser:
// 5 ms cercevede tepeden 25 dB icinde, hizli yukselen, 150 ms aralikli
// baslangiclar; parca baslangictan 10 ms once ile 150 ms sonra arasi.
func alkisAyikla(x []float64) [][]float64 {
	n := len(x) / adimOrnek
	e := make([]float64, n)
	enb := -200.0
	for i := 0; i < n; i++ {
		e[i] = 20 * math.Log10(rms(x[i*adimOrnek:(i+1)*adimOrnek])+1e-12)
		enb = math.Max(enb, e[i])
	}
	var parcalar [][]float64
	son := -1000
	for i := 3; i < n-32; i++ {
		once := math.Min(e[i-1], math.Min(e[i-2], e[i-3]))
		if e[i] > enb-25 && e[i]-once > 15 && i-son > 30 {
			son = i
			bas := i*adimOrnek - ms(10)
			p := append([]float64(nil), x[max(0, bas):min(len(x), bas+ms(160))]...)
			for k := 0; k < ms(20) && k < len(p); k++ { // sonda yumusak kesim
				p[len(p)-1-k] *= float64(k) / float64(ms(20))
			}
			parcalar = append(parcalar, p)
		}
	}
	return parcalar
}

func TestGercekDerlem(t *testing.T) {
	dizin := os.Getenv("MAESTRO_ALKIS_DERLEM")
	if dizin == "" {
		t.Skip("MAESTRO_ALKIS_DERLEM verilmedi (gerçek kayıt klasörü)")
	}
	a := VarsayilanAyarlar(5)
	var alkislar [][]float64
	for _, d := range gercekDosyalar {
		x, err := wavOku(filepath.Join(dizin, d.ad+".wav"))
		if err != nil {
			t.Logf("%s: %v (atlandı)", d.ad, err)
			continue
		}
		var nedenler = map[string]int{}
		al := akis(a, x, func(g Gerekce) {
			if g.Asama != "tek" {
				nedenler[g.Asama+"/"+g.Neden]++
			}
		})
		t.Logf("gerçek %-4s %-40s %5.1f sn: algılama %d (beklenen 0)  %s", d.ad, d.tur, float64(len(x))/fs, len(al), enCokNedenler(nedenler, 4))
		if strings.HasPrefix(d.tur, "tek kişi") {
			alkislar = append(alkislar, alkisAyikla(x)...)
		}
	}
	if len(alkislar) == 0 {
		return
	}
	// Gercek alkislarin ozellik dagilimi (tek alkis, sessiz zeminde).
	type dag struct {
		ad string
		v  []float64
	}
	ozel := map[string]*dag{}
	sira := []string{"tepe", "snr", "yükseliş", "sönüm", "kuyruk", "genişlik", "tiz", "bas", "düzlük", "merkez"}
	for _, s := range sira {
		ozel[s] = &dag{ad: s}
	}
	gecen := 0
	r := rand.New(rand.NewPCG(42, 42))
	for _, p := range alkislar {
		x := odaGurultusu(r, int(2*fs), -60)
		ekle(x, seviyele(append([]float64(nil), p...), -18), int(1.0*fs), 1)
		al := YeniAlgilayici(a)
		al.adayKanca = func(o Ozellikler, alkis bool) {
			if alkis {
				gecen++
			}
			for k, v := range map[string]float64{"tepe": o.TepeDbFS, "snr": o.SNRDb, "yükseliş": o.YukselisDb, "sönüm": o.SonumMs, "kuyruk": o.KuyrukFarkiDb,
				"genişlik": o.GenislikMs, "tiz": o.YuksekOran, "bas": o.AlcakOran, "düzlük": o.Duzluk, "merkez": o.MerkezHz} {
				ozel[k].v = append(ozel[k].v, v)
			}
		}
		buf := make([]float32, len(x))
		for i, v := range x {
			buf[i] = float32(v)
		}
		al.Isle(buf)
	}
	t.Logf("gerçek alkış parçası %d, tek alkış ölçütünü geçen %d", len(alkislar), gecen)
	for _, s := range sira {
		v := ozel[s].v
		sort.Float64s(v)
		if len(v) == 0 {
			continue
		}
		t.Logf("  %-9s en az %8.2f  %%10 %8.2f  ortanca %8.2f  %%90 %8.2f  en çok %8.2f", s, v[0], v[len(v)/10], v[len(v)/2], v[len(v)*9/10], v[len(v)-1])
	}
	// Yari gercek: gercek alkislardan cift, tek ve uclu dizilimler.
	sayac := func(ad string, adet, beklenen int, kur func() []float64) {
		bulunan := 0
		nedenler := map[string]int{}
		for i := 0; i < adet; i++ {
			bulunan += len(akis(a, kur(), func(g Gerekce) {
				if g.Asama != "tek" {
					nedenler[g.Asama+"/"+g.Neden]++
				}
			}))
		}
		t.Logf("yarı gerçek %-44s %3d parça: algılama %3d (beklenen %d)  %s", ad, adet, bulunan, beklenen*adet, enCokNedenler(nedenler, 3))
	}
	sec := func() []float64 { return append([]float64(nil), alkislar[r.IntN(len(alkislar))]...) }
	diz := func(taban float64, araliklar ...float64) []float64 {
		x := odaGurultusu(r, int(4*fs), taban)
		sev := us(r, -25, -12)
		t0 := 1.2
		ekle(x, seviyele(sec(), sev), int(t0*fs), 1)
		for _, ar := range araliklar {
			t0 += ar / 1000
			ekle(x, seviyele(sec(), sev+us(r, -2, 2)), int(t0*fs), 1)
		}
		return x
	}
	sayac("çift (200-600 ms), taban -60", 60, 1, func() []float64 { return diz(-60, us(r, 200, 600)) })
	sayac("çift (200-600 ms), taban -45", 60, 1, func() []float64 { return diz(-45, us(r, 200, 600)) })
	sayac("tek", 40, 0, func() []float64 { return diz(-60) })
	sayac("üçlü (250-400 ms)", 40, 0, func() []float64 { return diz(-60, us(r, 250, 400), us(r, 250, 400)) })
}
