package sinama

// Asama 7.5 masa denetleyicisi, ucuca: gercek merkez (masa tuneli acik) +
// GERCEK panel (testdata/masa_panel.py; aiohttp'li Python yoksa atlanir) +
// gercek ajan istemcisi (bilet kaynagi) + bilet onbellegi + yerel vekil +
// masa denetleyicisi (ajan/masadenet). Mikrofon ve pencere yerine sahteler:
// "alkis" elle tetiklenir; pencerenin yerine sayfanin yaptigini yapan
// basliksiz bir istemci (sayfayi vekilden yukler, cerezli /ws'e baglanir,
// masa_merhaba yollar, karsilamayi alir, "kapat"ta masa_kapat yollar).
// Gercek WebView2 penceresiyle olani masa_zincir_windows_test.go'dadir
// (MAESTRO_MASA_SINAMA=1).

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/masadenet"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/ses"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

// sahteSayfa, masa penceresinin yerine gecen basliksiz sayfadir.
type sahteSayfa struct {
	t     *testing.T
	a     masadenet.PencereAyari
	c     *websocket.Conn
	bitti chan struct{}
	kapa  sync.Once

	mu         sync.Mutex
	gosterildi bool
	karsilama  string
	sesBayt    int
	durum      map[string]any
	gelenIleti []string
}

// sahteSayfaKurucu, sayfanin pencere acilinca yaptiklarini yapar: sayfayi
// ve konsol.js'i onekli adresten yukler (oturum cerezi), mutlak /ws'e cerez
// ve Origin ile baglanir. Her kurulan sayfa kanala verilir.
func sahteSayfaKurucu(t *testing.T, kanal chan *sahteSayfa) masadenet.PencereKurucu {
	return func(a masadenet.PencereAyari) (masadenet.Pencere, error) {
		y, err := http.Get(a.Adres)
		if err != nil {
			return nil, err
		}
		y.Body.Close()
		if y.StatusCode != 200 {
			return nil, fmt.Errorf("sayfa: HTTP %d", y.StatusCode)
		}
		var cerez string
		for _, c := range y.Cookies() {
			if c.Name == masavekil.CerezAdi {
				cerez = c.Value
			}
		}
		if cerez == "" {
			return nil, errors.New("sayfa oturum cerezi almadi")
		}
		ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
		defer iptal()
		h := http.Header{}
		h.Set("Origin", a.Koken)
		h.Set("Cookie", masavekil.CerezAdi+"="+cerez)
		c, _, err := websocket.Dial(ctx, strings.Replace(a.Koken, "http://", "ws://", 1)+"/ws", &websocket.DialOptions{HTTPHeader: h})
		if err != nil {
			return nil, err
		}
		s := &sahteSayfa{t: t, a: a, c: c, bitti: make(chan struct{})}
		go s.oku()
		kanal <- s
		return s, nil
	}
}

func (s *sahteSayfa) oku() {
	for {
		tur, veri, err := s.c.Read(context.Background())
		if err != nil {
			s.Kapat()
			return
		}
		if tur == websocket.MessageBinary {
			s.mu.Lock()
			s.sesBayt += len(veri)
			s.mu.Unlock()
			continue
		}
		var o map[string]any
		if json.Unmarshal(veri, &o) != nil {
			continue
		}
		switch o["t"] {
		case "masa_durum":
			s.mu.Lock()
			s.durum = o
			s.mu.Unlock()
			s.yolla(map[string]any{"t": "masa_merhaba", "nonce": "zincir-0123456789", "karsilama": true})
		case "masa_karsilama":
			s.mu.Lock()
			s.karsilama, _ = o["metin"].(string)
			s.mu.Unlock()
		}
	}
}

func (s *sahteSayfa) yolla(m map[string]any) {
	ham, _ := json.Marshal(m)
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	_ = s.c.Write(ctx, websocket.MessageText, ham)
}

// kapatSoz, sayfanin "kapat" sozundeki davranisidir: panele masa_kapat,
// pencere sahibine masa_kapat iletisi.
func (s *sahteSayfa) kapatSoz() {
	s.yolla(map[string]any{"t": "masa_kapat", "neden": "soz"})
	veri, _ := json.Marshal(map[string]string{"neden": "soz"})
	s.a.Ileti(masa.Ileti{T: "masa_kapat", Veri: veri})
}

func (s *sahteSayfa) Goster() error {
	s.mu.Lock()
	s.gosterildi = true
	s.mu.Unlock()
	return nil
}

func (s *sahteSayfa) Kapat() error {
	s.kapa.Do(func() {
		_ = s.c.Close(websocket.StatusNormalClosure, "")
		close(s.bitti)
	})
	return nil
}

func (s *sahteSayfa) Bitti() <-chan struct{} { return s.bitti }

// Gonder, pencere sahibinin sayfaya iletisidir (Asama 8.3: masa_birak,
// masa_kamera_durum); basliksiz sayfa yalniz sayar.
func (s *sahteSayfa) Gonder(t string, veri any) error {
	s.mu.Lock()
	s.gelenIleti = append(s.gelenIleti, t)
	s.mu.Unlock()
	return nil
}

func (s *sahteSayfa) karsilamaVar() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.gosterildi && s.karsilama != "" && s.sesBayt > 0
}

// sahteAlkis, mikrofonsuz dinleyicidir: kac kez baslatildigini/durduruldugunu
// sayar, "alkis"i elle verir.
type sahteAlkis struct {
	mu     sync.Mutex
	acik   int
	baslat int
	alkis  func()
	hass   int
}

func (s *sahteAlkis) kurucu() masadenet.DinleyiciKurucu {
	return func(i masadenet.DinleyiciIstegi, alkis func()) (masadenet.Dinleyici, error) {
		s.mu.Lock()
		defer s.mu.Unlock()
		s.acik++
		s.baslat++
		s.alkis, s.hass = alkis, i.Hassasiyet
		return sahteAlkisDinleyici{s}, nil
	}
}

type sahteAlkisDinleyici struct{ s *sahteAlkis }

func (d sahteAlkisDinleyici) Durdur() {
	d.s.mu.Lock()
	d.s.acik--
	d.s.mu.Unlock()
}
func (d sahteAlkisDinleyici) Durum() ses.Durum { return ses.Durum{Calisiyor: true} }

func (s *sahteAlkis) durum() (acik, baslat int) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.acik, s.baslat
}

func (s *sahteAlkis) cirp(t *testing.T) {
	t.Helper()
	s.mu.Lock()
	f := s.alkis
	s.mu.Unlock()
	if f == nil {
		t.Fatal("dinleyici hic baslamadi")
	}
	f()
}

type zincirKurulumu struct {
	dn       *masadenet.Denetleyici
	alkis    *sahteAlkis
	sayfalar chan *sahteSayfa
	onb      *masadenet.BiletOnbellegi
	mu       sync.Mutex
	bildirim []string
}

func (z *zincirKurulumu) bildirimler() []string {
	z.mu.Lock()
	defer z.mu.Unlock()
	return append([]string(nil), z.bildirim...)
}

// zincirKur, ajanin ve merkezin uzerine masa denetleyicisini kurar.
func zincirKur(t *testing.T, a *calisanAjan) *zincirKurulumu {
	t.Helper()
	z := &zincirKurulumu{alkis: &sahteAlkis{}, sayfalar: make(chan *sahteSayfa, 8)}
	k := &biletKaynagi{ist: a.ist, oturum: 1, merkez: a.kimlik.Merkez}
	z.onb = masadenet.YeniBiletOnbellegi(k.al)
	z.dn = masadenet.Baslat(masadenet.Ayar{
		Dinleyici: z.alkis.kurucu(),
		Vekil:     masadenet.GercekVekil(z.onb, nil),
		Pencere:   sahteSayfaKurucu(t, z.sayfalar),
		AyarOku:   masadenet.AyarOkuyucu(z.onb, nil),
		BiletUnut: func() { z.onb.Unut("") },
		Kayitci:   masadenet.DosyaKayitci{Yol: filepath.Join(t.TempDir(), "ayar.json")},
		Bildir: func(m string) {
			z.mu.Lock()
			z.bildirim = append(z.bildirim, m)
			z.mu.Unlock()
		},
		Sureler: masadenet.Sureler{AyarAraligi: 300 * time.Millisecond, AyarAraligiDestekYok: 300 * time.Millisecond, VekilBekleme: 500 * time.Millisecond},
	})
	t.Cleanup(z.dn.Durdur)
	// 2026-12-01: servis merkezin izinlerini de iletir (istemcide biliniyorsa).
	z.dn.ServisDurumu(masadenet.ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: a.kimlik.AjanID, Izinler: a.ist.Izinler()})
	return z
}

func (z *zincirKurulumu) kipBekle(t *testing.T, kip string) {
	t.Helper()
	bekle(t, 15*time.Second, "masa durumu "+kip+" olmadi", func() bool { return z.dn.Durum().Kip == kip })
}

// TestMasaZinciriGercekPanel: alkis → vekil → sayfa (tunelden) → masa_merhaba
// → karsilama metni ve sesi; "kapat" → pencere kapanir, dinleme doner;
// konsoldan dinleme kapatilinca (panelin masa-ayar.json'u) dinleyici durur;
// bostayken bilet kullanimi az.
func TestMasaZinciriGercekPanel(t *testing.T) {
	p := gercekPanelBaslat(t)
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.MasaPanel = p.adres()
		a.MasaPanelAnahtarDosyasi = p.anahtar
		a.MasaDenetimAraligi = 50 * time.Millisecond
	})
	a := o.ajanBaslat("Masa Zincir", "")
	z := zincirKur(t, a)
	z.kipBekle(t, protokol.MasaDurumDinliyor)
	if acik, _ := z.alkis.durum(); acik != 1 {
		t.Fatalf("dinleyici acik olmali: %d", acik)
	}
	for tur := 1; tur <= 2; tur++ {
		z.alkis.cirp(t)
		var s *sahteSayfa
		select {
		case s = <-z.sayfalar:
		case <-time.After(15 * time.Second):
			t.Fatalf("%d. tur: sayfa acilmadi (durum %+v, bildirim %v)", tur, z.dn.Durum(), z.bildirimler())
		}
		bekle(t, 15*time.Second, "karsilama metni ve sesi gelmedi", s.karsilamaVar)
		if s.karsilama != "Merhaba efendim, bu bilgisayarın kullanımını devraldım." {
			t.Fatalf("karsilama: %q", s.karsilama)
		}
		if s.durum["ajan"] != a.kimlik.AjanID {
			t.Fatalf("panel masa baglantisini tanimadi: %v", s.durum)
		}
		g := z.dn.Durum()
		if g.Kip != protokol.MasaDurumPencere || !g.Dinliyor || !g.Mikrofon || g.Kamera {
			t.Fatalf("pencere acikken: %+v", g)
		}
		// Asama 8.3 karari: pencere acikken de dinler (ikinci cift alkis kapatir).
		if acik, _ := z.alkis.durum(); acik != 1 {
			t.Fatal("pencere acikken alkis dinleyicisi surmeli")
		}
		s.kapatSoz()
		z.kipBekle(t, protokol.MasaDurumDinliyor)
		select {
		case <-s.Bitti():
		case <-time.After(5 * time.Second):
			t.Fatal("sayfa kapatilmadi")
		}
		bekle(t, 5*time.Second, "panel masa_kapat'i almadi", func() bool { return p.gunlukVar(t, "masa penceresi kapanıyor", "ajan="+a.kimlik.AjanID) })
	}
	if acik, baslat := z.alkis.durum(); acik != 1 || baslat != 1 {
		t.Fatalf("dinleyici: acik %d, baslatma %d (beklenen 1, 1: pencere acilip kapanirken yeniden baslamaz)", acik, baslat)
	}
	// Konsoldan dinleme kapatildi (panelin ajan basina ayari).
	ayarDosyasi := filepath.Join(filepath.Dir(p.anahtar), "masa-ayar.json")
	ham, _ := json.Marshal(map[string]any{"ajanlar": map[string]any{a.kimlik.AjanID: map[string]any{"dinleme": false, "hassasiyet": 8}}})
	if err := os.WriteFile(ayarDosyasi, ham, 0o600); err != nil {
		t.Fatal(err)
	}
	z.kipBekle(t, protokol.MasaDurumKonsolKapali)
	if acik, _ := z.alkis.durum(); acik != 0 {
		t.Fatal("dinleme:false dinleyiciyi durdurmali")
	}
	// Elle acma yine calisir (tepsi menusu); hassasiyet konsoldan gelir.
	ham, _ = json.Marshal(map[string]any{"ajanlar": map[string]any{a.kimlik.AjanID: map[string]any{"dinleme": true, "hassasiyet": 8}}})
	_ = os.WriteFile(ayarDosyasi, ham, 0o600)
	z.kipBekle(t, protokol.MasaDurumDinliyor)
	if _, baslat := z.alkis.durum(); baslat != 2 || z.alkis.hass != 8 {
		t.Fatalf("hassasiyet 8 ile yeniden dinlemeli: %d %d", baslat, z.alkis.hass)
	}
	// Bilet: birkac ac/kapa + saniyede ~3 ayar okumasi; yine de az bilet.
	if n := z.onb.Alinan(); n > 3 {
		t.Fatalf("bilet onbellegi %d bilet aldi (beklenen en cok 3)", n)
	}
}

// TestMasaZinciriTunelsizMerkez: merkezde masa tuneli yoksa (masa_yok) ve
// panel /masa/ayar'i bilmiyorsa (404) dinleyici hic baslamaz; elle acma
// "masa tuneli kapali" bildirir, pencere kurulmaz.
func TestMasaZinciriTunelsizMerkez(t *testing.T) {
	t.Run("masa_yok", func(t *testing.T) {
		o := yeniOrtam(t)
		a := o.ajanBaslat("Tunelsiz", "")
		z := zincirKur(t, a)
		z.kipBekle(t, protokol.MasaDurumMerkezKapali)
		z.dn.Ac()
		bekle(t, 5*time.Second, "bildirim", func() bool { return len(z.bildirimler()) == 1 })
		if !strings.Contains(z.bildirimler()[0], "tüneli kapalı") {
			t.Fatalf("bildirim: %v", z.bildirimler())
		}
		time.Sleep(400 * time.Millisecond)
		if _, baslat := z.alkis.durum(); baslat != 0 || len(z.sayfalar) != 0 {
			t.Fatal("tunelsiz merkezde dinleyici ya da pencere olmamali")
		}
	})
	t.Run("panel_404", func(t *testing.T) {
		mz := yeniMasaZinciri(t) // sahte panel: /masa/ayar 404
		a := mz.o.ajanBaslat("Eski Panel", "")
		z := zincirKur(t, a)
		z.kipBekle(t, protokol.MasaDurumMerkezKapali)
		time.Sleep(400 * time.Millisecond)
		if _, baslat := z.alkis.durum(); baslat != 0 {
			t.Fatal("panel masa uclarini bilmiyorsa dinlenmemeli")
		}
	})
}
