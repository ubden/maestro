package klavye

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"
	"unicode/utf16"
	"unsafe"
)

// TestGirdiYerlesimi: Go yapisi Windows INPUT/KEYBDINPUT yerlesimiyle ayni
// (amd64/arm64: INPUT 40, birlesim 8'de, KEYBDINPUT 24, dwExtraInfo 16;
// 386: 28, 4, 16, 12) ve boyutu fare paketinin INPUT'uyla esit.
func TestGirdiYerlesimi(t *testing.T) {
	var g girdi
	got := [4]uintptr{unsafe.Sizeof(g), unsafe.Offsetof(g.Klavye), unsafe.Sizeof(g.Klavye), unsafe.Offsetof(g.Klavye.EkBilgi)}
	bek := [4]uintptr{40, 8, 24, 16}
	if unsafe.Sizeof(uintptr(0)) == 4 {
		bek = [4]uintptr{28, 4, 16, 12}
	}
	if got != bek {
		t.Fatalf("INPUT boyut/birleşim/KEYBDINPUT/dwExtraInfo = %v, beklenen %v", got, bek)
	}
	alanlar := []struct {
		ad          string
		konum, bekl uintptr
	}{
		{"wVk", unsafe.Offsetof(g.Klavye.VK), 0}, {"wScan", unsafe.Offsetof(g.Klavye.Tarama), 2},
		{"dwFlags", unsafe.Offsetof(g.Klavye.Bayrak), 4}, {"time", unsafe.Offsetof(g.Klavye.Zaman), 8},
	}
	for _, a := range alanlar {
		if a.konum != a.bekl {
			t.Errorf("KEYBDINPUT.%s konumu %d, beklenen %d", a.ad, a.konum, a.bekl)
		}
	}
	var k kbdllKancaSinama
	if unsafe.Sizeof(uintptr(0)) == 8 && (unsafe.Sizeof(k) != 24 || unsafe.Offsetof(k.EkBilgi) != 16) {
		t.Errorf("KBDLLHOOKSTRUCT boyut %d, dwExtraInfo %d (beklenen 24, 16)", unsafe.Sizeof(k), unsafe.Offsetof(k.EkBilgi))
	}
}

// kbdllKancaSinama, surucu_windows.go'daki KBDLLHOOKSTRUCT ile ayni yerlesim.
type kbdllKancaSinama struct {
	VK, Tarama, Bayrak, Zaman uint32
	EkBilgi                   uintptr
}

func TestGirdilerTurVeImza(t *testing.T) {
	a, _ := AkorCoz([]string{"ctrl+shift+esc"})
	k, _ := MetinOlaylari("ş😀")
	l := AkorOlaylari(a)
	for _, kr := range k {
		l = append(l, kr.Olaylar...)
	}
	g, err := girdiler(l)
	if err != nil {
		t.Fatal(err)
	}
	for i, x := range g {
		if x.Tur != girdiKlavye || x.Klavye.EkBilgi != Imza {
			t.Errorf("girdi %d: tür %d, ek bilgi %#x", i, x.Tur, x.Klavye.EkBilgi)
		}
	}
	for _, kotu := range []Olay{{VK: 0x41, Bayrak: 0x8}, {VK: 0x41, Tarama: 0x30, Bayrak: BayrakUnicode}, {Tarama: 0x30, Bayrak: BayrakUnicode | BayrakGenis}, {}} {
		if _, err := girdiler([]Olay{kotu}); err == nil {
			t.Errorf("kabul edildi: %v", kotu)
		}
	}
	if Imza != 0x4D414553 {
		t.Fatal("imza fare paketininkiyle aynı olmalı (MAES)")
	}
}

func TestTusTablosu(t *testing.T) {
	bek := []struct {
		ad         string
		vk, tarama uint16
		genis      bool
		sinif      string
	}{
		{"ctrl", 0xA2, 0x1D, false, SinifCtrl}, {"rctrl", 0xA3, 0x1D, true, SinifCtrl}, {"shift", 0xA0, 0x2A, false, SinifShift},
		{"alt", 0xA4, 0x38, false, SinifAlt}, {"altgr", 0xA5, 0x38, true, SinifAlt}, {"win", 0x5B, 0x5B, true, SinifWin},
		{"enter", 0x0D, 0x1C, false, ""}, {"num_enter", 0x0D, 0x1C, true, ""}, {"esc", 0x1B, 0x01, false, ""},
		{"tab", 0x09, 0x0F, false, ""}, {"space", 0x20, 0x39, false, ""}, {"backspace", 0x08, 0x0E, false, ""},
		{"delete", 0x2E, 0x53, true, ""}, {"insert", 0x2D, 0x52, true, ""}, {"home", 0x24, 0x47, true, ""},
		{"end", 0x23, 0x4F, true, ""}, {"pageup", 0x21, 0x49, true, ""}, {"pagedown", 0x22, 0x51, true, ""},
		{"up", 0x26, 0x48, true, ""}, {"down", 0x28, 0x50, true, ""}, {"left", 0x25, 0x4B, true, ""}, {"right", 0x27, 0x4D, true, ""},
		{"f1", 0x70, 0x3B, false, ""}, {"f10", 0x79, 0x44, false, ""}, {"f11", 0x7A, 0x57, false, ""}, {"f12", 0x7B, 0x58, false, ""},
		{"f13", 0x7C, 0x64, false, ""}, {"f24", 0x87, 0x76, false, ""},
		{"a", 0x41, 0x1E, false, ""}, {"q", 0x51, 0x10, false, ""}, {"l", 0x4C, 0x26, false, ""}, {"z", 0x5A, 0x2C, false, ""},
		{"0", 0x30, 0x0B, false, ""}, {"1", 0x31, 0x02, false, ""}, {"9", 0x39, 0x0A, false, ""},
		{"num0", 0x60, 0x52, false, ""}, {"num5", 0x65, 0x4C, false, ""}, {"num_divide", 0x6F, 0x35, true, ""},
		{"medya_oynat_duraklat", 0xB3, 0x22, true, ""}, {"medya_sonraki", 0xB0, 0x19, true, ""}, {"medya_onceki", 0xB1, 0x10, true, ""},
		{"ses_ac", 0xAF, 0x30, true, ""}, {"ses_kis", 0xAE, 0x2E, true, ""}, {"ses_sessiz", 0xAD, 0x20, true, ""},
		{"printscreen", 0x2C, 0x37, true, ""}, {"plus", 0xBB, 0x0D, false, ""}, {"minus", 0xBD, 0x0C, false, ""},
	}
	for _, b := range bek {
		k, var_ := TusBul(b.ad)
		if !var_ || k.VK != b.vk || k.Tarama != b.tarama || k.Genis != b.genis || k.Sinif != b.sinif || k.Ad != b.ad {
			t.Errorf("%s: %+v (var %v), beklenen vk %#x tarama %#x genis %v sinif %q", b.ad, k, var_, b.vk, b.tarama, b.genis, b.sinif)
		}
	}
	for _, ad := range TusAdlari() {
		k := tablo[ad]
		if k.VK == 0 || k.Tarama == 0 {
			t.Errorf("%s: vk %#x tarama %#x", ad, k.VK, k.Tarama)
		}
	}
	for takma, ad := range TakmaAdlar() {
		if _, var_ := tablo[ad]; !var_ {
			t.Errorf("takma ad %q bilinmeyen tuşa gidiyor: %q", takma, ad)
		}
		if _, cakisma := tablo[takma]; cakisma {
			t.Errorf("takma ad %q bir tuş adını gölgeliyor", takma)
		}
	}
}

func TestTurkceTakmaAdlar(t *testing.T) {
	bek := map[string]string{
		"Sağ": "right", "SOL": "left", "AŞAĞI": "down", "yukarı": "up", "SİL": "delete", "Boşluk": "space", "Kontrol": "ctrl",
		"ESC": "esc", "Kaçış": "esc", "Giriş": "enter", "pgdn": "pagedown", "Sayfa Yukarı": "pageup", "geri-sil": "backspace",
		"Başlangıç": "home", "SON": "end", "Windows": "win", "ALTGR": "altgr", "oynat/duraklat": "", "oynat_duraklat": "medya_oynat_duraklat",
		"Sessiz": "ses_sessiz", "artı": "plus", "Eksi": "minus", "F5": "f5", "A": "a", "İ": "", "ş": "", "num_artı": "num_plus",
	}
	for girdi, ad := range bek {
		k, var_ := TusBul(girdi)
		if ad == "" {
			if var_ {
				t.Errorf("%q tuş olmamalı: %+v", girdi, k)
			}
			continue
		}
		if !var_ || k.Ad != ad {
			t.Errorf("%q → %+v (var %v), beklenen %s", girdi, k, var_, ad)
		}
	}
}

func TestAkorCoz(t *testing.T) {
	iyi := []struct {
		g   []string
		bek string
	}{
		{[]string{"ctrl+shift+esc"}, "ctrl+shift+esc"},
		{[]string{"ctrl", "shift", "esc"}, "ctrl+shift+esc"},
		{[]string{"win", "shift", "left"}, "win+shift+left"},
		{[]string{"esc", "ctrl"}, "ctrl+esc"},
		{[]string{"alt+tab"}, "alt+tab"},
		{[]string{" Win + D "}, "win+d"},
		{[]string{"ctrl", "arti"}, "ctrl+plus"},
		{[]string{"medya_oynat_duraklat"}, "medya_oynat_duraklat"},
		{[]string{"win"}, "win"},
		{[]string{"alt", "shift", "tab"}, "alt+shift+tab"},
	}
	for _, d := range iyi {
		a, err := AkorCoz(d.g)
		if err != nil || a.String() != d.bek {
			t.Errorf("%q → %v %v, beklenen %s", d.g, a, err, d.bek)
		}
	}
	kotu := [][]string{nil, {""}, {"ctrl+"}, {"ctrl++a"}, {"ctrl", "kontrol"}, {"ctrl", "bilinmez"},
		{"ctrl", "alt", "shift", "win", "a", "b", "c"}, {"ctrl+ş"}}
	for _, g := range kotu {
		if a, err := AkorCoz(g); err == nil {
			t.Errorf("%q kabul edildi: %v", g, a)
		}
	}
	if _, err := AkorCoz([]string{"ctrl+ş"}); err == nil || !strings.Contains(err.Error(), "klavye yaz") {
		t.Errorf("Türkçe harf ipucu: %v", err)
	}
	if _, err := AkorCoz([]string{"a", "b", "c", "d", "e", "f", "g"}); !errors.Is(err, ErrSinir) {
		t.Errorf("sınır: %v", err)
	}
}

func TestYasakListesi(t *testing.T) {
	yasak := [][]string{{"ctrl+alt+delete"}, {"ctrl+alt+del"}, {"rctrl+altgr+delete"}, {"ctrl+shift+alt+delete"},
		{"ctrl+alt+num_decimal"}, {"ctrl+alt+end"}, {"win+l"}, {"win+shift+l"}, {"rwin", "l"}}
	for _, g := range yasak {
		a, err := AkorCoz(g)
		if err != nil {
			t.Fatalf("%q: %v", g, err)
		}
		if y, neden := YasakMi(a); !y || neden == "" {
			t.Errorf("%q yasak olmalı", g)
		}
	}
	serbest := [][]string{{"ctrl+shift+esc"}, {"alt+f4"}, {"win+d"}, {"ctrl+l"}, {"alt+tab"}, {"ctrl+alt+t"}, {"win+shift+right"}, {"l"}, {"delete"}, {"ctrl+delete"}}
	for _, g := range serbest {
		a, err := AkorCoz(g)
		if err != nil {
			t.Fatalf("%q: %v", g, err)
		}
		if y, _ := YasakMi(a); y {
			t.Errorf("%q yasak olmamalı", g)
		}
	}
	a, _ := AkorCoz([]string{"win+l"})
	if y, neden := YasakMi(a); !y || !strings.Contains(neden, "kilitle") {
		t.Errorf("Win+L kilitle'yi önermeli: %q", neden)
	}
}

func TestAkorOlaylariSiraVeBayrak(t *testing.T) {
	a, _ := AkorCoz([]string{"win+shift+left"})
	l := AkorOlaylari(a)
	var s []string
	for _, o := range l {
		s = append(s, o.String())
	}
	bek := "vk5B/5Be↓ vkA0/2A↓ vk25/4Be↓ vk25/4Be↑ vkA0/2A↑ vk5B/5Be↑"
	if got := strings.Join(s, " "); got != bek {
		t.Fatalf("olaylar:\n %s\nbeklenen\n %s", got, bek)
	}
}

// metinCoz, olaylardan yazilan metni geri kurar (Unicode birimleri + Enter/Tab).
func metinCoz(t *testing.T, k []Karakter) string {
	t.Helper()
	var birimler []uint16
	var b strings.Builder
	bosalt := func() {
		b.WriteString(string(utf16.Decode(birimler)))
		birimler = nil
	}
	for _, kr := range k {
		for _, o := range kr.Olaylar {
			if o.Bayrak&BayrakBirak != 0 {
				continue
			}
			switch {
			case o.Bayrak&BayrakUnicode != 0:
				birimler = append(birimler, o.Tarama)
			case o.VK == 0x0D:
				bosalt()
				b.WriteByte('\n')
			case o.VK == 0x09:
				bosalt()
				b.WriteByte('\t')
			default:
				t.Fatalf("beklenmeyen olay %v", o)
			}
		}
	}
	bosalt()
	return b.String()
}

func TestMetinOlaylariTurkceVeVekilCiftleri(t *testing.T) {
	k, err := MetinOlaylari("İıŞşĞğÜüÖöÇç")
	if err != nil {
		t.Fatal(err)
	}
	bekBirim := []uint16{0x130, 0x131, 0x15E, 0x15F, 0x11E, 0x11F, 0xDC, 0xFC, 0xD6, 0xF6, 0xC7, 0xE7}
	if len(k) != len(bekBirim) {
		t.Fatalf("%d karakter", len(k))
	}
	for i, kr := range k {
		if len(kr.Olaylar) != 2 || kr.Olaylar[0] != (Olay{Tarama: bekBirim[i], Bayrak: BayrakUnicode}) || kr.Olaylar[1] != (Olay{Tarama: bekBirim[i], Bayrak: BayrakUnicode | BayrakBirak}) {
			t.Errorf("karakter %d: %v", i, kr.Olaylar)
		}
	}
	k, _ = MetinOlaylari("😀")
	var s []string
	for _, o := range k[0].Olaylar {
		s = append(s, o.String())
	}
	if got := strings.Join(s, " "); got != "U+D83D↓ U+D83D↑ U+DE00↓ U+DE00↑" {
		t.Fatalf("vekil çifti: %s", got)
	}
	for _, m := range []string{"Merhaba dünya, Çalışma İşi ığüşöç", "satır1\r\nsatır2\nsonra\tsekme", "𝔐𝔞𝔢𝔰𝔱𝔯𝔬 🇹🇷 é (birleşik)", "a\rb"} {
		k, err := MetinOlaylari(m)
		if err != nil {
			t.Fatalf("%q: %v", m, err)
		}
		bek := strings.ReplaceAll(strings.ReplaceAll(m, "\r\n", "\n"), "\r", "\n")
		if got := metinCoz(t, k); got != bek {
			t.Errorf("geri çözüm %q, beklenen %q", got, bek)
		}
	}
	for _, kotu := range []string{"zil\x07", "a\x00b", string([]byte{0xff, 0xfe}), strings.Repeat("ş", EnCokMetin+1)} {
		if _, err := MetinOlaylari(kotu); err == nil {
			t.Errorf("%q kabul edildi", kotu)
		}
	}
	if k, err := MetinOlaylari(strings.Repeat("ş", EnCokMetin)); err != nil || len(k) != EnCokMetin {
		t.Errorf("sınırda: %v", err)
	}
}

// --- emniyet katmani ---

type sahteSurucu struct {
	mu       sync.Mutex
	olaylar  []Olay
	basili   map[uint16]bool
	hataSira int // bu siradaki Gonder cagrisi hata verir (0: hic)
	cagri    int
}

func (s *sahteSurucu) Gonder(l []Olay) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.cagri++
	if s.hataSira != 0 && s.cagri == s.hataSira {
		return errors.New("sahte SendInput hatası")
	}
	s.olaylar = append(s.olaylar, l...)
	if s.basili == nil {
		s.basili = map[uint16]bool{}
	}
	for _, o := range l {
		if o.Bayrak&BayrakUnicode == 0 {
			s.basili[o.VK] = o.Bayrak&BayrakBirak == 0
		}
	}
	return nil
}

func (s *sahteSurucu) Basili(vk uint16) (bool, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.basili[vk], nil
}

func (s *sahteSurucu) hicBasiliYok() []uint16 {
	s.mu.Lock()
	defer s.mu.Unlock()
	var l []uint16
	for vk, b := range s.basili {
		if b {
			l = append(l, vk)
		}
	}
	return l
}

func (s *sahteSurucu) al() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	var p []string
	for _, o := range s.olaylar {
		p = append(p, o.String())
	}
	s.olaylar = nil
	return strings.Join(p, " ")
}

type sahteSaat struct {
	mu sync.Mutex
	t  time.Time
}

func (s *sahteSaat) simdi() time.Time        { s.mu.Lock(); defer s.mu.Unlock(); return s.t }
func (s *sahteSaat) ilerlet(d time.Duration) { s.mu.Lock(); s.t = s.t.Add(d); s.mu.Unlock() }

func yeniSinama(t *testing.T, a Ayar) (*Klavye, *sahteSurucu, *sahteSaat) {
	t.Helper()
	s := &sahteSurucu{}
	saat := &sahteSaat{t: time.Unix(1000, 0)}
	a.Surucu = s
	a.saat = saat.simdi
	a.Bekle = func(ctx context.Context, _ time.Duration) error { return ctx.Err() }
	if a.Bekci == 0 {
		a.Bekci = time.Hour
	}
	k, err := Yeni(a)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(k.Kapat)
	return k, s, saat
}

func TestAkorBasarBirakirVeTekrarlar(t *testing.T) {
	k, s, _ := yeniSinama(t, Ayar{})
	a, _ := AkorCoz([]string{"alt+tab"})
	if err := k.Akor(context.Background(), a, 2, nil); err != nil {
		t.Fatal(err)
	}
	bek := "vkA4/38↓ vk09/0F↓ vk09/0F↑ vkA4/38↑ vkA4/38↓ vk09/0F↓ vk09/0F↑ vkA4/38↑"
	if got := s.al(); got != bek {
		t.Fatalf("akor:\n %s\nbeklenen\n %s", got, bek)
	}
	if len(k.Basili()) != 0 || len(s.hicBasiliYok()) != 0 {
		t.Fatal("tuş basılı kaldı")
	}
	if err := k.Akor(context.Background(), a, EnCokTekrar+1, nil); !errors.Is(err, ErrSinir) {
		t.Errorf("tekrar sınırı: %v", err)
	}
	y, _ := AkorCoz([]string{"ctrl+alt+delete"})
	if err := k.Akor(context.Background(), y, 1, nil); !errors.Is(err, ErrYasak) || s.al() != "" {
		t.Errorf("yasak akor gönderildi: %v", err)
	}
}

// TestAkorHatadaDegistiricilerBirakilir: surucu akorun ortasinda hata verince
// bizim bastigimiz degistiriciler yine birakilir (takili kalmaz).
func TestAkorHatadaDegistiricilerBirakilir(t *testing.T) {
	k, s, _ := yeniSinama(t, Ayar{})
	s.hataSira = 3 // ctrl↓, shift↓ verildi; esc↓ hata
	a, _ := AkorCoz([]string{"ctrl+shift+esc"})
	if err := k.Akor(context.Background(), a, 1, nil); err == nil {
		t.Fatal("hata beklenirdi")
	}
	got := s.al()
	if !strings.HasPrefix(got, "vkA2/1D↓ vkA0/2A↓") || !strings.Contains(got, "vkA2/1D↑") || !strings.Contains(got, "vkA0/2A↑") {
		t.Fatalf("değiştiriciler bırakılmadı: %s", got)
	}
	if l := s.hicBasiliYok(); len(l) != 0 {
		t.Fatalf("basılı kalan: %v", l)
	}
}

func TestAkorDenetleVeIptal(t *testing.T) {
	k, s, _ := yeniSinama(t, Ayar{})
	a, _ := AkorCoz([]string{"ctrl+c"})
	durdur := errors.New("kullanıcı etkin")
	if err := k.Akor(context.Background(), a, 3, func() error { return durdur }); !errors.Is(err, durdur) || s.al() != "" {
		t.Fatalf("denetle durdurmadı: %v", err)
	}
	ctx, iptal := context.WithCancel(context.Background())
	iptal()
	if err := k.Akor(ctx, a, 1, nil); !errors.Is(err, context.Canceled) {
		t.Fatalf("iptal: %v", err)
	}
	if len(s.hicBasiliYok()) != 0 {
		t.Fatal("basılı kaldı")
	}
}

// TestBekciBasiliTusuBirakir: bizim bastigimiz tus guncellemesiz Bekci'den
// uzun kalirsa birakilir (yarim kalan akor).
func TestBekciBasiliTusuBirakir(t *testing.T) {
	k, s, saat := yeniSinama(t, Ayar{Bekci: 2 * time.Second})
	ctrl := tablo["ctrl"]
	k.mu.Lock()
	_ = k.gonderKilitli([]Olay{basOlayi(ctrl)}, map[uint16]Tus{ctrl.VK: ctrl})
	k.mu.Unlock()
	s.al()
	saat.ilerlet(1500 * time.Millisecond)
	k.bekciDenetle()
	if s.al() != "" || len(k.Basili()) != 1 {
		t.Fatal("bekçi erken bıraktı")
	}
	saat.ilerlet(600 * time.Millisecond)
	k.bekciDenetle()
	if got := s.al(); got != "vkA2/1D↑" || len(k.Basili()) != 0 {
		t.Fatalf("bekçi bırakmadı: %q", got)
	}
	if _, b := k.Sayac(); b != 1 {
		t.Errorf("bekçi sayacı %d", b)
	}
}

func TestKapatHepsiniBirakirVeReddeder(t *testing.T) {
	k, s, _ := yeniSinama(t, Ayar{})
	shift, a := tablo["shift"], tablo["a"]
	k.mu.Lock()
	_ = k.gonderKilitli([]Olay{basOlayi(shift), basOlayi(a)}, map[uint16]Tus{shift.VK: shift, a.VK: a})
	k.mu.Unlock()
	s.al()
	k.Kapat()
	if got := s.al(); got != "vk41/1E↑ vkA0/2A↑" {
		t.Fatalf("kapanış sırası (önce normal, sonra değiştirici): %q", got)
	}
	ak, _ := AkorCoz([]string{"ctrl+c"})
	if err := k.Akor(context.Background(), ak, 1, nil); !errors.Is(err, ErrBitti) {
		t.Fatalf("kapalıyken: %v", err)
	}
	k.Kapat()
}

func TestYazSinirVeDenetle(t *testing.T) {
	k, s, _ := yeniSinama(t, Ayar{})
	n, err := k.Yaz(context.Background(), "Aş\n", 0, nil)
	if err != nil || n != 3 {
		t.Fatalf("yaz: %d %v", n, err)
	}
	if got := s.al(); got != "U+0041↓ U+0041↑ U+015F↓ U+015F↑ vk0D/1C↓ vk0D/1C↑" {
		t.Fatalf("yaz olayları: %s", got)
	}
	say := 0
	n, err = k.Yaz(context.Background(), "abcdef", 0, func() error {
		say++
		if say == 4 {
			return errors.New("odak değişti")
		}
		return nil
	})
	if err == nil || n != 3 {
		t.Fatalf("denetle 4. karakterde durdurmalı: %d %v", n, err)
	}
	if _, err := k.Yaz(context.Background(), "x", EnCokGecikme+time.Millisecond, nil); !errors.Is(err, ErrSinir) {
		t.Fatalf("gecikme sınırı: %v", err)
	}
	k2, _, _ := yeniSinama(t, Ayar{EnCokOlay: 10})
	if n, err := k2.Yaz(context.Background(), "abcdefgh", 0, nil); !errors.Is(err, ErrSinir) || n != 5 {
		t.Fatalf("olay sınırı: %d %v", n, err)
	}
}

func TestBasiliDegistiricilerVeBirakma(t *testing.T) {
	s := &sahteSurucu{basili: map[uint16]bool{0xA2: true, 0x5B: true, 0x41: true}}
	l, err := BasiliDegistiriciler(s)
	if err != nil || fmt.Sprint(l) != "[ctrl win]" {
		t.Fatalf("basılı: %v %v", l, err)
	}
	if err := DegistiricileriBirak(s, l); err != nil {
		t.Fatal(err)
	}
	if got := s.al(); got != "vkA2/1D↑ vk5B/5Be↑" {
		t.Fatalf("bırakma: %s", got)
	}
	if err := DegistiricileriBirak(s, []string{"a"}); err == nil {
		t.Error("değiştirici olmayan kabul edildi")
	}
}

// Gercek sinamada (0.6.0) yeni acilmis pencerede ilk harf bozuldu: Unicode
// paketleri araliksiz gidince yavas uygulama sonraki paketin harfini okuyor.
// Yaz, gecikme verilmese de ilk karakterden sonra uzun, sonrakilerde taban
// bekleme koyar; son karakterden sonra beklemez.
func TestYazTabanBeklemesi(t *testing.T) {
	k, _, _ := yeniSinama(t, Ayar{})
	var beklemeler []time.Duration
	k.a.Bekle = func(ctx context.Context, d time.Duration) error {
		beklemeler = append(beklemeler, d)
		return ctx.Err()
	}
	if n, err := k.Yaz(context.Background(), "abcd", 0, nil); err != nil || n != 4 {
		t.Fatalf("yaz: %d, %v", n, err)
	}
	istenen := []time.Duration{IlkKarakterGecikme, TabanGecikme, TabanGecikme}
	if len(beklemeler) != len(istenen) {
		t.Fatalf("bekleme sayısı %d, istenen %d: %v", len(beklemeler), len(istenen), beklemeler)
	}
	for i := range istenen {
		if beklemeler[i] != istenen[i] {
			t.Fatalf("bekleme %d: %v, istenen %v", i, beklemeler[i], istenen[i])
		}
	}
	beklemeler = nil
	if _, err := k.Yaz(context.Background(), "abc", 150*time.Millisecond, nil); err != nil {
		t.Fatal(err)
	}
	if len(beklemeler) != 2 || beklemeler[0] != 150*time.Millisecond || beklemeler[1] != 150*time.Millisecond {
		t.Fatalf("açık gecikme korunmalı: %v", beklemeler)
	}
}
