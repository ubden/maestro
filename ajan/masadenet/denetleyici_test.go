package masadenet

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/ses"
	"github.com/ubden/maestro/protokol"
)

// sahteDunya, denetleyicinin dis dunyasinin sahtesidir: dinleyici, vekil,
// pencere ve ayar okuma sayaclari.
type sahteDunya struct {
	mu sync.Mutex

	dinleyiciAcik, dinleyiciBaslama, sonHassasiyet int
	alkis                                          func()
	vekilAcik, vekilBaslama                        int
	pencereAcik, pencereKurma, goster              int
	son                                            *sahtePencere
	pencereHata                                    error
	ayar                                           MerkezAyari
	ayarHata                                       error
	ayarSayi                                       int
	bildirim                                       []string
	kayit                                          Kayit
	sayfaya                                        []string // Asama 8.3: sayfaya giden iletiler ("tur {json}")
	kameraAcik, kameraKurma                        int
	sonKamera                                      *sahteKamera
	kameraHata                                     error
	// kameraYavas (bos degilse): kurucu "hazirlaniyor" bildirip bu kapanana ya
	// da ctx bitene dek bekler (ilk acilistaki indirme); kameraIptal ctx
	// iptallerini sayar.
	kameraYavas chan struct{}
	kameraIptal int
	// dinleyiciye verilen mikrofon secimi, dinleyicinin
	// bildirdigi durum (nil: calisiyor) ve sahte kayit aygitlari.
	sonMikrofon MikrofonSecimi
	dinDurum    *ses.Durum
	mikrofonlar []protokol.MikrofonBilgisi
	mikOkuma    int
}

// sahteKamera, kamera ile el kontrolu oturumunun sahtesidir (Asama 8.3).
type sahteKamera struct {
	d      *sahteDunya
	bitti  chan struct{}
	kapa   sync.Once
	beklet []string
	mik    []string
}

func (k *sahteKamera) Kapat() error {
	k.kapa.Do(func() {
		close(k.bitti)
		k.d.mu.Lock()
		k.d.kameraAcik--
		k.d.mu.Unlock()
	})
	return nil
}
func (k *sahteKamera) Bitti() <-chan struct{} { return k.bitti }

// MasaMikrofonu (bindirme): KameraMikrofonu; masa penceresinin mikrofon durumu.
func (k *sahteKamera) MasaMikrofonu(acik, el bool) {
	k.d.mu.Lock()
	defer k.d.mu.Unlock()
	k.mik = append(k.mik, fmt.Sprintf("%v/%v", acik, el))
}
func (k *sahteKamera) Beklet(neden string) {
	k.d.mu.Lock()
	defer k.d.mu.Unlock()
	k.beklet = append(k.beklet, neden)
}

// kameraKurucu, sahte kamera kurucusudur (kurulu urunde elkontrol.UrunAc).
func (d *sahteDunya) kameraKurucu(ctx context.Context, ilerleme func(string)) (Kamera, error) {
	d.mu.Lock()
	d.kameraKurma++
	yavas := d.kameraYavas
	d.mu.Unlock()
	if yavas != nil {
		ilerleme(KameraHazirlaniyor)
		select {
		case <-yavas:
		case <-ctx.Done():
			d.mu.Lock()
			d.kameraIptal++
			d.mu.Unlock()
			return nil, ctx.Err()
		}
	}
	d.mu.Lock()
	defer d.mu.Unlock()
	if d.kameraHata != nil {
		return nil, d.kameraHata
	}
	d.kameraAcik++
	d.sonKamera = &sahteKamera{d: d, bitti: make(chan struct{})}
	return d.sonKamera, nil
}

func (d *sahteDunya) sayfayaVar(parca string) bool { return d.sayfayaSay(parca) > 0 }

func (d *sahteDunya) sayfayaSay(parca string) int {
	d.mu.Lock()
	defer d.mu.Unlock()
	n := 0
	for _, s := range d.sayfaya {
		if strings.Contains(s, parca) {
			n++
		}
	}
	return n
}

type sahteDinleyici struct{ d *sahteDunya }

func (s *sahteDinleyici) Durdur() {
	s.d.mu.Lock()
	s.d.dinleyiciAcik--
	s.d.mu.Unlock()
}
func (s *sahteDinleyici) Durum() ses.Durum {
	s.d.mu.Lock()
	defer s.d.mu.Unlock()
	if s.d.dinDurum != nil {
		return *s.d.dinDurum
	}
	return ses.Durum{Calisiyor: true}
}

type sahteVekil struct{ d *sahteDunya }

func (v *sahteVekil) Adres() string { return "http://127.0.0.1:9/onek/" }
func (v *sahteVekil) Koken() string { return "http://127.0.0.1:9" }
func (v *sahteVekil) Kapat() error {
	v.d.mu.Lock()
	v.d.vekilAcik--
	v.d.mu.Unlock()
	return nil
}

type sahtePencere struct {
	d     *sahteDunya
	a     PencereAyari
	bitti chan struct{}
	kapa  sync.Once
}

func (p *sahtePencere) Goster() error {
	p.d.mu.Lock()
	p.d.goster++
	p.d.mu.Unlock()
	return nil
}
func (p *sahtePencere) Kapat() error {
	p.kapa.Do(func() {
		close(p.bitti)
		p.d.mu.Lock()
		p.d.pencereAcik--
		p.d.mu.Unlock()
	})
	return nil
}
func (p *sahtePencere) Bitti() <-chan struct{} { return p.bitti }
func (p *sahtePencere) Gonder(t string, veri any) error {
	ham, _ := json.Marshal(veri)
	p.d.mu.Lock()
	p.d.sayfaya = append(p.d.sayfaya, t+" "+string(ham))
	p.d.mu.Unlock()
	return nil
}

// sayfa, sayfanin pencere sahibine iletisini benzetir.
func (p *sahtePencere) sayfa(t string, veri any) {
	ham, _ := json.Marshal(veri)
	p.a.Ileti(masa.Ileti{T: t, Veri: ham})
}

type bellekKayitci struct{ d *sahteDunya }

func (k bellekKayitci) Oku() (Kayit, error) {
	k.d.mu.Lock()
	defer k.d.mu.Unlock()
	return k.d.kayit, nil
}
func (k bellekKayitci) Yaz(r Kayit) error {
	k.d.mu.Lock()
	k.d.kayit = r
	k.d.mu.Unlock()
	return nil
}

func (d *sahteDunya) ayarla() Ayar {
	return Ayar{
		Dinleyici: func(i DinleyiciIstegi, alkis func()) (Dinleyici, error) {
			d.mu.Lock()
			defer d.mu.Unlock()
			d.dinleyiciAcik++
			d.dinleyiciBaslama++
			d.sonHassasiyet, d.sonMikrofon, d.alkis = i.Hassasiyet, i.Mikrofon, alkis
			return &sahteDinleyici{d: d}, nil
		},
		Vekil: func() (Vekil, error) {
			d.mu.Lock()
			defer d.mu.Unlock()
			d.vekilAcik++
			d.vekilBaslama++
			return &sahteVekil{d: d}, nil
		},
		Pencere: func(a PencereAyari) (Pencere, error) {
			d.mu.Lock()
			defer d.mu.Unlock()
			d.pencereKurma++
			if d.pencereHata != nil {
				return nil, d.pencereHata
			}
			if !strings.HasSuffix(a.Adres, "/onek/?masa=1") || a.Koken != "http://127.0.0.1:9" {
				return nil, errors.New("pencere adresi yanlis: " + a.Adres)
			}
			d.pencereAcik++
			d.son = &sahtePencere{d: d, a: a, bitti: make(chan struct{})}
			return d.son, nil
		},
		AyarOku: func(context.Context) (MerkezAyari, error) {
			d.mu.Lock()
			defer d.mu.Unlock()
			d.ayarSayi++
			return d.ayar, d.ayarHata
		},
		Kayitci: bellekKayitci{d: d},
		Bildir: func(m string) {
			d.mu.Lock()
			d.bildirim = append(d.bildirim, m)
			d.mu.Unlock()
		},
		Sureler: Sureler{VekilBekleme: 150 * time.Millisecond, AyarAraligi: 150 * time.Millisecond, AyarAraligiDestekYok: 150 * time.Millisecond,
			GeriCekilmeEnAz: 50 * time.Millisecond, GeriCekilmeEnCok: 100 * time.Millisecond, DinleyiciYoklama: 50 * time.Millisecond, OnDenetim: time.Second},
	}
}

func (d *sahteDunya) oku(f func(*sahteDunya) bool) bool {
	d.mu.Lock()
	defer d.mu.Unlock()
	return f(d)
}

func kosulBekle(t *testing.T, ileti string, f func() bool) {
	t.Helper()
	son := time.Now().Add(5 * time.Second)
	for time.Now().Before(son) {
		if f() {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatalf("zaman doldu: %s", ileti)
}

func kipBekle(t *testing.T, dn *Denetleyici, kip string) {
	t.Helper()
	kosulBekle(t, "kip "+kip+" (son: "+dn.Durum().Kip+")", func() bool { return dn.Durum().Kip == kip })
}

func baslatSahte(t *testing.T, ayarla ...func(*sahteDunya, *Ayar)) (*sahteDunya, *Denetleyici) {
	t.Helper()
	d := &sahteDunya{ayar: MerkezAyari{Dinleme: true, Hassasiyet: 5}}
	a := d.ayarla()
	for _, f := range ayarla {
		f(d, &a)
	}
	dn := Baslat(a)
	t.Cleanup(dn.Durdur)
	return d, dn
}

// TestDenetleyiciZinciri: alkis → vekil + pencere → gosterim; sayfanin
// masa_kapat'i → pencere yok edilir, dinleme doner; vekil bekleme sonunda
// kapanir. 20 ac/kapa dongusunde dinleyici, vekil ve pencere sayilari
// simetrik kalir (sizinti yok); hizli ikinci alkis tek pencere acar.
func TestDenetleyiciZinciri(t *testing.T) {
	d, dn := baslatSahte(t)
	if dn.Durum().Kip != protokol.MasaDurumBekliyor || d.oku(func(d *sahteDunya) bool { return d.dinleyiciBaslama > 0 }) {
		t.Fatal("servis durumu gelmeden dinlenmemeli")
	}
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	for dongu := 0; dongu < 20; dongu++ {
		dn.Alkis()
		dn.Alkis() // hizli ikinci cift alkis: tek pencere
		kosulBekle(t, "pencere gosterilmeli", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == dongu+1 }) })
		if g := dn.Durum(); g.Kip != protokol.MasaDurumPencere || !g.Dinliyor || !g.Mikrofon || g.Acilis != dongu+1 || g.Kamera {
			t.Fatalf("%d: pencere acikken durum: %+v", dongu, g)
		}
		// Asama 8.3: pencere acikken alkis dinleyicisi surer (ikinci cift alkis kapatir).
		if !d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 1 && d.pencereAcik == 1 && d.vekilAcik == 1 }) {
			t.Fatalf("%d: pencere acikken dinleyici acik, tek pencere, tek vekil olmali", dongu)
		}
		d.mu.Lock()
		p := d.son
		d.mu.Unlock()
		p.sayfa("masa_isaret", map[string]bool{"mik": true})
		p.sayfa("masa_kapat", map[string]string{"neden": "soz"})
		kipBekle(t, dn, protokol.MasaDurumDinliyor)
		kosulBekle(t, "dinleyici geri gelmeli", func() bool {
			return d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 1 && d.pencereAcik == 0 })
		})
	}
	if !d.oku(func(d *sahteDunya) bool {
		return d.pencereKurma == 20 && d.vekilBaslama == 1 && d.dinleyiciBaslama == 1
	}) {
		t.Fatalf("20 dongu: %d pencere, %d vekil, %d dinleyici (vekil yeniden kullanilmali, dinleyici hic durmamali)", d.pencereKurma, d.vekilBaslama, d.dinleyiciBaslama)
	}
	kosulBekle(t, "vekil bekleme sonunda kapanmali", func() bool { return d.oku(func(d *sahteDunya) bool { return d.vekilAcik == 0 }) })
	// Elle ac / tepsiden kapat.
	dn.Ac()
	kosulBekle(t, "elle acilmali", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 21 }) })
	dn.Kapat()
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	dn.Durdur()
	if !d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 0 && d.vekilAcik == 0 && d.pencereAcik == 0 }) {
		t.Fatalf("durdurunca her sey kapanmali: %+v", d)
	}
}

// TestDenetleyiciHatalar: on denetim (bilet/tunel) basarisizsa pencere
// gosterilmez ve bildirim cikar; WebView2 yoksa bildirim, dinleyici surer;
// merkez kopunca acik pencere kapanir, yeniden baglaninca alkis calisir;
// kilitliyken alkis yok sayilir.
func TestDenetleyiciHatalar(t *testing.T) {
	d, dn := baslatSahte(t)
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)

	// Tunel hatasi: pencere kuruldu ama gosterilmedi, kapatildi.
	d.mu.Lock()
	d.ayarHata = ErrUlasilamadi
	d.mu.Unlock()
	dn.Alkis()
	kosulBekle(t, "bildirim", func() bool {
		return d.oku(func(d *sahteDunya) bool {
			return len(d.bildirim) == 1 && strings.Contains(d.bildirim[0], "ulaşılamadı")
		})
	})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if !d.oku(func(d *sahteDunya) bool { return d.goster == 0 && d.pencereAcik == 0 && d.dinleyiciAcik == 1 }) {
		t.Fatal("tunel hatasinda pencere gosterilmemeli, kapatilmali; dinleme surmeli")
	}
	d.mu.Lock()
	d.ayarHata = nil
	d.pencereHata = masa.ErrCalismaZamaniYok
	d.mu.Unlock()
	dn.Alkis()
	kosulBekle(t, "WebView2 bildirimi", func() bool {
		return d.oku(func(d *sahteDunya) bool { return len(d.bildirim) == 2 && strings.Contains(d.bildirim[1], "WebView2") })
	})
	kipBekle(t, dn, protokol.MasaDurumHata)
	if !d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 1 }) {
		t.Fatal("WebView2 yokken dinleyici surmeli")
	}
	// Elle acma bildirir, pencere kurmayi denemez.
	kur := d.pencereKurma
	dn.Ac()
	kosulBekle(t, "elle acma bildirimi", func() bool { return d.oku(func(d *sahteDunya) bool { return len(d.bildirim) >= 2 }) })
	time.Sleep(50 * time.Millisecond)
	if d.pencereKurma != kur {
		t.Fatal("WebView2 yokken pencere yeniden denenmemeli")
	}
}

func TestDenetleyiciMerkezKopmasiVeKilit(t *testing.T) {
	d, dn := baslatSahte(t)
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	dn.Alkis()
	kosulBekle(t, "pencere", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 1 }) })
	// Merkez yeniden basladi: ajan koptu.
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: false, Ajan: "aj_000000000001"})
	kosulBekle(t, "pencere kapanmali", func() bool { return d.oku(func(d *sahteDunya) bool { return d.pencereAcik == 0 }) })
	kipBekle(t, dn, protokol.MasaDurumDinliyor) // son bilinen ayarla dinler
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	dn.Alkis()
	kosulBekle(t, "yeniden baglaninca alkis", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 2 }) })
	// Oturum kilitlenince pencere kapanir, dinleme durur, alkis yok sayilir.
	dn.Kilit(true)
	kipBekle(t, dn, protokol.MasaDurumKilitli)
	if !d.oku(func(d *sahteDunya) bool { return d.pencereAcik == 0 && d.dinleyiciAcik == 0 }) {
		t.Fatal("kilitte pencere ve dinleyici kapali olmali")
	}
	dn.Alkis()
	dn.Ac()
	time.Sleep(100 * time.Millisecond)
	if d.oku(func(d *sahteDunya) bool { return d.pencereKurma != 2 }) {
		t.Fatal("kilitliyken pencere acilmamali")
	}
	dn.Kilit(false)
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
}

// TestDenetleyiciAyarYoklama: konsol dinlemeyi kapatinca dinleyici durur
// (mikrofon birakilir), acinca doner; hassasiyet degisince yeniden kurulur;
// merkez tuneli yoksa hic dinlenmez; yerel duraklatma kalicidir.
func TestDenetleyiciAyarYoklama(t *testing.T) {
	d, dn := baslatSahte(t)
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	d.mu.Lock()
	d.ayar = MerkezAyari{Dinleme: false, Hassasiyet: 5}
	d.mu.Unlock()
	kipBekle(t, dn, protokol.MasaDurumKonsolKapali)
	if !d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 0 }) {
		t.Fatal("konsol kapatinca dinleyici durmali")
	}
	d.mu.Lock()
	d.ayar = MerkezAyari{Dinleme: true, Hassasiyet: 9}
	d.mu.Unlock()
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if !d.oku(func(d *sahteDunya) bool { return d.sonHassasiyet == 9 && d.dinleyiciAcik == 1 }) {
		t.Fatal("hassasiyet 9 ile yeniden kurulmali")
	}
	dn.Duraklat(true)
	kipBekle(t, dn, protokol.MasaDurumDuraklatildi)
	if !d.oku(func(d *sahteDunya) bool {
		return d.dinleyiciAcik == 0 && d.kayit.YerelDuraklat && d.kayit.Destek == "var"
	}) {
		t.Fatalf("duraklatma kaydedilmeli: %+v", d.kayit)
	}
	dn.Duraklat(false)
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	// Ulasilamayan merkez: son bilinen korunur; geri cekilerek yeniden denenir.
	d.mu.Lock()
	d.ayarHata, d.ayarSayi = ErrUlasilamadi, 0
	d.mu.Unlock()
	kosulBekle(t, "geri cekilerek yeniden deneme", func() bool { return d.oku(func(d *sahteDunya) bool { return d.ayarSayi >= 3 }) })
	if dn.Durum().Kip != protokol.MasaDurumDinliyor {
		t.Fatal("ulasilamayan merkezde son bilinen ayar korunmali")
	}
	// Merkez tuneli kapandi (404): dinleme durur.
	d.mu.Lock()
	d.ayarHata = ErrMerkezDesteklemiyor
	d.mu.Unlock()
	kipBekle(t, dn, protokol.MasaDurumMerkezKapali)
	if !d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 0 && d.kayit.Destek == "yok" }) {
		t.Fatal("tunel yokken dinlenmemeli")
	}
}

// TestDenetleyiciTunelsizMerkez: merkezde tunel yoksa (ilk ayar okumasi
// masa_yok/404) dinleyici hic baslamaz; servis masasi kapaliysa ayar da
// okunmaz.
func TestDenetleyiciTunelsizMerkez(t *testing.T) {
	d, dn := baslatSahte(t, func(d *sahteDunya, a *Ayar) { d.ayarHata = ErrMerkezDesteklemiyor })
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumMerkezKapali)
	time.Sleep(200 * time.Millisecond)
	if d.oku(func(d *sahteDunya) bool { return d.dinleyiciBaslama != 0 }) {
		t.Fatal("tunelsiz merkezde dinleyici baslamamali")
	}
	d2, dn2 := baslatSahte(t)
	dn2.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, MasaKapali: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn2, protokol.MasaDurumKapali)
	time.Sleep(200 * time.Millisecond)
	if d2.oku(func(d *sahteDunya) bool { return d.dinleyiciBaslama != 0 || d.ayarSayi != 0 }) {
		t.Fatal("masa kapali ajanda dinleyici ve ayar okuma olmamali")
	}
}

// sonPencere, son kurulan sahte penceredir.
func (d *sahteDunya) sonPencere() *sahtePencere {
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.son
}

// TestDenetleyiciAlkislaKapatma (Asama 8.3 karari): pencere acikken ikinci
// cift alkis pencereyi kapatir; acilistan hemen sonra ve sayfa ses calarken
// (SesBetigi'nin masa_ses'i) ya da sustuktan hemen sonra sayilmaz. Sayfa
// vedayi biliyorsa (masa_yetenek) once sayfaya masa_birak gider, sayfanin
// masa_kapat'i kapatir; sayfa kapatmazsa VedaBekleme sonunda kapanir.
// Dinleyici bastan sona tek kez baslar.
func TestDenetleyiciAlkislaKapatma(t *testing.T) {
	d, dn := baslatSahte(t, func(d *sahteDunya, a *Ayar) {
		a.Sureler.AlkisKorumasi, a.Sureler.AlkisGeriBakis, a.Sureler.SesKuyrugu = 150*time.Millisecond, 50*time.Millisecond, 50*time.Millisecond
		a.Sureler.VedaBekleme = 200 * time.Millisecond
	})
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	acik := func(n int) *sahtePencere {
		t.Helper()
		dn.Alkis()
		kosulBekle(t, "pencere gosterilmeli", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == n }) })
		return d.sonPencere()
	}
	hala := func(ileti string) {
		t.Helper()
		time.Sleep(60 * time.Millisecond)
		if dn.Durum().Kip != protokol.MasaDurumPencere || d.oku(func(d *sahteDunya) bool { return d.pencereAcik != 1 }) {
			t.Fatalf("pencere acik kalmali: %s", ileti)
		}
	}
	p := acik(1)
	dn.Alkis() // koruma suresi icinde
	hala("acilistan hemen sonra")
	time.Sleep(150 * time.Millisecond)
	p.sayfa("masa_ses", map[string]bool{"caliyor": true})
	dn.Alkis()
	hala("Maestro'nun sesi calarken")
	p.sayfa("masa_ses", map[string]bool{"caliyor": false})
	dn.Alkis()
	hala("ses az once sustu")
	time.Sleep(150 * time.Millisecond)
	dn.Alkis() // sayfa vedayi bilmiyor: dogrudan kapanir
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if !d.oku(func(d *sahteDunya) bool { return d.pencereAcik == 0 && d.dinleyiciAcik == 1 && len(d.sayfaya) == 0 }) {
		t.Fatalf("alkisla kapanmali, dinleyici surmeli: %+v", d)
	}

	// Vedayi bilen sayfa: masa_birak, sonra sayfanin masa_kapat'i.
	p = acik(2)
	p.sayfa("masa_yetenek", map[string]bool{"birak": true})
	time.Sleep(200 * time.Millisecond)
	dn.Alkis()
	kosulBekle(t, "sayfaya masa_birak gitmeli", func() bool { return d.sayfayaVar(`masa_birak {"neden":"alkis"}`) })
	hala("veda suruyor")
	p.sayfa("masa_kapat", map[string]string{"neden": "alkis"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)

	// Vedayi bitirmeyen sayfa: VedaBekleme sonunda kapanir.
	p = acik(3)
	p.sayfa("masa_yetenek", map[string]bool{"birak": true})
	time.Sleep(200 * time.Millisecond)
	dn.Alkis()
	kosulBekle(t, "ikinci masa_birak", func() bool {
		return d.oku(func(d *sahteDunya) bool { return strings.Count(strings.Join(d.sayfaya, "\n"), "masa_birak") == 2 })
	})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if !d.oku(func(d *sahteDunya) bool { return d.pencereAcik == 0 && d.dinleyiciBaslama == 1 && d.kameraKurma == 0 }) {
		t.Fatalf("sure dolunca kapanmali; dinleyici tek kez baslamali; kamera hic acilmamali: %+v", d)
	}
}

// TestDenetleyiciKamera (Asama 8.3 karari): kamera varsayilan kapali;
// kurulu urunde (kurucu yok) "kamera ile kontrolu ac" durustce "yok" diye
// yanitlanir; kurucu varsa yalniz acik pencerede sesle acilir, alkisla hic
// acilmaz, pencere kapaninca (her yoldan) ve Durdur'da kapanir; oturum
// kendiliginden biterse sayfaya bildirilir.
func TestDenetleyiciKamera(t *testing.T) {
	d, dn := baslatSahte(t)
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	dn.Alkis()
	kosulBekle(t, "pencere", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 1 }) })
	d.sonPencere().sayfa("masa_kamera", map[string]any{"ac": true, "neden": "soz"})
	kosulBekle(t, "kamera yok yaniti", func() bool { return d.sayfayaVar(`masa_kamera_durum {"acik":false,"durum":"yok"}`) })
	if g := dn.Durum(); g.Kamera || g.KameraVar {
		t.Fatalf("kurulu urunde kamera yok: %+v", g)
	}
	dn.Durdur()

	d, dn = baslatSahte(t, func(d *sahteDunya, a *Ayar) { a.Kamera = d.kameraKurucu })
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if g := dn.Durum(); g.Kamera || !g.KameraVar {
		t.Fatalf("kamera varsayilan kapali: %+v", g)
	}
	// kameraAc, sayfanin "kamera ile kontrolu ac" iletisidir; sayfaya "acik"
	// yaniti gidene (oturum acilip cekirdek kAcik olana) dek bekler.
	kameraAc := func(p *sahtePencere) {
		t.Helper()
		n := d.sayfayaSay(`"durum":"acik"`)
		p.sayfa("masa_kamera", map[string]any{"ac": true})
		kosulBekle(t, "kamera acik yaniti", func() bool { return d.sayfayaSay(`"durum":"acik"`) == n+1 })
	}
	for tur := 1; tur <= 3; tur++ {
		dn.Alkis()
		kosulBekle(t, "pencere", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == tur }) })
		time.Sleep(30 * time.Millisecond)
		if d.oku(func(d *sahteDunya) bool { return d.kameraKurma != tur-1 }) || dn.Durum().Kamera {
			t.Fatal("alkis kamerayi acmamali")
		}
		p := d.sonPencere()
		kameraAc(p)
		if !d.oku(func(d *sahteDunya) bool { return d.kameraAcik == 1 }) || !dn.Durum().Kamera {
			t.Fatal("kamera acik olmali")
		}
		switch tur {
		case 1: // tepsiden kapatma
			dn.Kapat()
		case 2: // sayfanin "bilgisayari birak"/"kapat"'i
			p.sayfa("masa_kapat", map[string]string{"neden": "birak"})
		case 3: // oturum kilitlendi
			dn.Kilit(true)
		}
		kosulBekle(t, "pencereyle kamera da kapanmali", func() bool {
			return d.oku(func(d *sahteDunya) bool { return d.kameraAcik == 0 && d.pencereAcik == 0 }) && !dn.Durum().Kamera
		})
		if tur == 3 {
			dn.Kilit(false)
		}
		kipBekle(t, dn, protokol.MasaDurumDinliyor)
	}
	// Sesle kapatma ve kendiliginden bitis.
	dn.Alkis()
	kosulBekle(t, "pencere", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 4 }) })
	p := d.sonPencere()
	kameraAc(p)
	p.sayfa("masa_kamera", map[string]any{"ac": false})
	kosulBekle(t, "sesle kapatma", func() bool { return d.oku(func(d *sahteDunya) bool { return d.kameraAcik == 0 }) && !dn.Durum().Kamera })
	kosulBekle(t, "kapali yaniti", func() bool { return d.sayfayaVar(`masa_kamera_durum {"acik":false,"durum":"kapali"}`) })
	if dn.Durum().Kip != protokol.MasaDurumPencere {
		t.Fatal("kamerayi kapatmak pencereyi kapatmamali")
	}
	kameraAc(p)
	if !d.sayfayaVar(`masa_kamera_durum {"acik":false,"durum":"aciliyor"}`) {
		t.Fatal("istek alinir alinmaz sayfaya 'aciliyor' gitmeli (sayfanin 2 sn'lik 'yok' suresi)")
	}
	d.mu.Lock()
	k := d.sonKamera
	d.mu.Unlock()
	// "dur" sozu (masa_el): el kontrolu bekletilir, kamera acik kalir.
	p.sayfa("masa_el", map[string]any{"dur": true, "neden": "dur sözü"})
	p.sayfa("masa_el", map[string]any{"dur": false})
	kosulBekle(t, "dur sozu", func() bool {
		return d.oku(func(d *sahteDunya) bool {
			return len(k.beklet) == 1 && k.beklet[0] == "dur sözü" && d.kameraAcik == 1
		})
	})
	_ = k.Kapat() // oturum kendiliginden bitti (kamera cikarildi, ✕)
	kosulBekle(t, "bitis bildirilmeli", func() bool { return d.sayfayaVar(`"neden":"bitti"`) && !dn.Durum().Kamera })
	// Tepsiden "Kamerayı kapat": pencere acik kalir.
	kameraAc(p)
	dn.KameraKapat()
	kosulBekle(t, "tepsiden kapatma", func() bool {
		return d.oku(func(d *sahteDunya) bool { return d.kameraAcik == 0 }) && d.sayfayaVar(`"durum":"kapali","neden":"tepsi"`)
	})
	if g := dn.Durum(); g.Kamera || g.Kip != protokol.MasaDurumPencere {
		t.Fatalf("tepsiden kamera kapatma pencereyi kapatmamali: %+v", g)
	}
	// Ilk acilis (dosyalar indiriliyor): sayfaya "hazirlaniyor"; acilirken
	// "kamerayi kapat" denirse kurucunun ctx'i iptal edilir, oturum acilmaz.
	d.mu.Lock()
	d.kameraYavas = make(chan struct{})
	d.mu.Unlock()
	p.sayfa("masa_kamera", map[string]any{"ac": true})
	kosulBekle(t, "hazirlaniyor", func() bool { return d.sayfayaVar(`"durum":"hazirlaniyor"`) })
	p.sayfa("masa_kamera", map[string]any{"ac": false})
	kosulBekle(t, "acilis iptal", func() bool { return d.oku(func(d *sahteDunya) bool { return d.kameraIptal == 1 && d.kameraAcik == 0 }) })
	time.Sleep(50 * time.Millisecond)
	if g := dn.Durum(); g.Kamera {
		t.Fatalf("iptal edilen acilistan sonra kamera kapali olmali: %+v", g)
	}
	d.mu.Lock()
	d.kameraYavas = nil
	d.mu.Unlock()
	kameraAc(p)
	dn.Durdur()
	if !d.oku(func(d *sahteDunya) bool { return d.kameraAcik == 0 && d.pencereAcik == 0 && d.dinleyiciAcik == 0 }) {
		t.Fatalf("Durdur kamerayi da kapatmali: %+v", d)
	}
}

// TestDenetleyiciKalici: yerel duraklatma ve son ayar yeniden baslatmada
// kalir; cevrimdisi baslangicta son bilinen ayarla dinlenir.
func TestDenetleyiciKalici(t *testing.T) {
	d, dn := baslatSahte(t, func(d *sahteDunya, a *Ayar) {
		d.kayit = Kayit{Ajan: "aj_000000000001", Destek: "var", Konsol: &MerkezAyari{Dinleme: true, Hassasiyet: 4}}
	})
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: false, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if !d.oku(func(d *sahteDunya) bool { return d.sonHassasiyet == 4 && d.ayarSayi == 0 }) {
		t.Fatal("cevrimdisi: son bilinen hassasiyetle dinlemeli, ayar okumamali")
	}
	d2, dn2 := baslatSahte(t, func(d *sahteDunya, a *Ayar) {
		d.kayit = Kayit{YerelDuraklat: true, Ajan: "aj_000000000001", Destek: "var"}
	})
	dn2.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn2, protokol.MasaDurumDuraklatildi)
	time.Sleep(200 * time.Millisecond)
	if d2.oku(func(d *sahteDunya) bool { return d.dinleyiciBaslama != 0 }) {
		t.Fatal("yerel duraklatma yeniden baslatmada da gecerli olmali")
	}
}
