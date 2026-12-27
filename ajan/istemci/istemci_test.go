package istemci

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

// toplayici, gorev ciktisini akislara gore biriktirir.
type toplayici struct {
	mu  sync.Mutex
	out strings.Builder
	err strings.Builder
}

func (t *toplayici) yaz(akis, veri string) {
	t.mu.Lock()
	defer t.mu.Unlock()
	if akis == protokol.AkisErr {
		t.err.WriteString(veri)
	} else {
		t.out.WriteString(veri)
	}
}

func (t *toplayici) cikti() (string, string) {
	t.mu.Lock()
	defer t.mu.Unlock()
	return t.out.String(), t.err.String()
}

func argYap(t *testing.T, v any) json.RawMessage {
	t.Helper()
	ham, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return ham
}

func TestAkisYaziciUTF8Bolunmesi(t *testing.T) {
	metin := "ığüşöç İĞÜŞÖÇ € 日本語 🙂 son"
	ham := []byte(metin)
	// Her olasi bolme noktasinda parcalar birlesince ayni metin cikmali ve
	// hicbir parcada bozuk harf olmamali.
	for bol := 1; bol <= 5; bol++ {
		var parcalar []string
		y := &akisYazici{akis: "out", gonder: func(_, veri string) { parcalar = append(parcalar, veri) }}
		for i := 0; i < len(ham); i += bol {
			son := min(i+bol, len(ham))
			if n, err := y.Write(ham[i:son]); err != nil || n != son-i {
				t.Fatalf("Write: %d %v", n, err)
			}
		}
		y.bosalt()
		if got := strings.Join(parcalar, ""); got != metin {
			t.Fatalf("bolme %d: metin bozuldu: %q", bol, got)
		}
		for _, p := range parcalar {
			if strings.ContainsRune(p, '�') {
				t.Fatalf("bolme %d: parcada bozuk harf: %q", bol, p)
			}
		}
	}
	// UTF-8 olmayan baytlar: cikti her durumda gecerli UTF-8 olmali (Windows'ta
	// OEM kod sayfasindan cevrilir, baska yerde U+FFFD olur).
	var gelen string
	y := &akisYazici{akis: "out", gonder: func(_, veri string) { gelen += veri }}
	y.Write([]byte{'a', 0xFF, 'b', 0xC3})
	y.bosalt()
	if !utf8.ValidString(gelen) || !strings.HasPrefix(gelen, "a") || !strings.Contains(gelen, "b") || utf8.RuneCountInString(gelen) != 4 {
		t.Fatalf("gecersiz baytlar: %q", gelen)
	}
	if runtime.GOOS != "windows" && gelen != "a�b�" {
		t.Fatalf("gecersiz baytlar U+FFFD olmali: %q", gelen)
	}
}

func TestBeklemeAraligi(t *testing.T) {
	for deneme, taban := range []time.Duration{1, 2, 4, 8, 16, 32, 60, 60, 60} {
		taban *= time.Second
		for i := 0; i < 200; i++ {
			sure := bekleme(deneme)
			if sure < time.Duration(float64(taban)*0.8) || sure > time.Duration(float64(taban)*1.2) {
				t.Fatalf("deneme %d: %v, beklenen %v +-%%20", deneme, sure, taban)
			}
		}
	}
	if bekleme(1000) > 72*time.Second {
		t.Fatal("bekleme 60 sn +%20'yi asmamali")
	}
}

func TestKimlikYazOku(t *testing.T) {
	dizin := filepath.Join(t.TempDir(), "alt", "ajan")
	if _, err := KimlikOku(dizin); !errors.Is(err, ErrKayitsiz) {
		t.Fatalf("dosya yokken ErrKayitsiz beklenirdi: %v", err)
	}
	k := &Kimlik{Merkez: "http://127.0.0.1:8085", AjanID: "aj_0123456789ab", Belirtec: strings.Repeat("x", 43), Ad: "Ev PC", Durum: protokol.DurumEtkin}
	if err := KimlikYaz(dizin, k); err != nil {
		t.Fatal(err)
	}
	geri, err := KimlikOku(dizin)
	if err != nil || *geri != *k {
		t.Fatalf("kimlik farkli okundu: %#v %v", geri, err)
	}
	// Uzerine yazim (iptal durumu) calismali.
	k.Durum = protokol.DurumIptal
	if err := KimlikYaz(dizin, k); err != nil {
		t.Fatal(err)
	}
	if geri, _ := KimlikOku(dizin); geri == nil || geri.Durum != protokol.DurumIptal {
		t.Fatalf("iptal durumu yazilmadi: %#v", geri)
	}
	girdiler, _ := os.ReadDir(dizin)
	if len(girdiler) != 1 || girdiler[0].Name() != KimlikDosyasi {
		t.Fatalf("klasorde yalniz ajan.json olmali: %v", girdiler)
	}
	if runtime.GOOS != "windows" {
		bilgi, _ := os.Stat(filepath.Join(dizin, KimlikDosyasi))
		if bilgi.Mode().Perm() != 0o600 {
			t.Fatalf("kimlik dosyasi 0600 olmali: %v", bilgi.Mode().Perm())
		}
	}
	// Eksik dosya reddedilir.
	os.WriteFile(filepath.Join(dizin, KimlikDosyasi), []byte(`{"ajan_id":"aj_1"}`), 0o600)
	if _, err := KimlikOku(dizin); err == nil || errors.Is(err, ErrKayitsiz) {
		t.Fatalf("eksik kimlik hata vermeli: %v", err)
	}
}

func TestVeriDiziniSecimi(t *testing.T) {
	kok := t.TempDir()
	sistem := filepath.Join(kok, "sistem")
	kullanici := filepath.Join(kok, "kullanici")
	// Sistem klasoru yazilabiliyorsa o secilir.
	if got := veriDiziniSec(sistem, kullanici); got != sistem {
		t.Fatalf("yazilabilir sistem klasoru secilmeli: %s", got)
	}
	// Sistem klasoru olusturulamiyorsa (yolda dosya var) kullanici klasoru.
	engel := filepath.Join(kok, "engel")
	os.WriteFile(engel, []byte("x"), 0o600)
	if got := veriDiziniSec(filepath.Join(engel, "alt"), kullanici); got != kullanici {
		t.Fatalf("yazilamayan sistem klasorunde kullanici klasoru secilmeli: %s", got)
	}
	// Kullanici klasorunde kimlik varsa (ve sistemde yoksa) o secilir.
	os.MkdirAll(kullanici, 0o700)
	os.WriteFile(filepath.Join(kullanici, KimlikDosyasi), []byte("{}"), 0o600)
	if got := veriDiziniSec(sistem, kullanici); got != kullanici {
		t.Fatalf("kimligin bulundugu klasor secilmeli: %s", got)
	}
	os.WriteFile(filepath.Join(sistem, KimlikDosyasi), []byte("{}"), 0o600)
	if got := veriDiziniSec(sistem, kullanici); got != sistem {
		t.Fatalf("sistemde kimlik varsa sistem secilmeli: %s", got)
	}
}

func TestSihirliPaket(t *testing.T) {
	mac, _ := net.ParseMAC("aa:bb:cc:dd:ee:ff")
	paket := sihirliPaket(mac)
	if len(paket) != 102 {
		t.Fatalf("paket 102 bayt olmali: %d", len(paket))
	}
	if !bytes.Equal(paket[:6], bytes.Repeat([]byte{0xFF}, 6)) {
		t.Fatal("paket 6 x 0xFF ile baslamali")
	}
	for i := 0; i < 16; i++ {
		if !bytes.Equal(paket[6+i*6:12+i*6], mac) {
			t.Fatalf("%d. MAC tekrari yanlis", i)
		}
	}
}

func TestWolGonderim(t *testing.T) {
	dinleyici, err := net.ListenPacket("udp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer dinleyici.Close()
	eski := wolPort
	wolPort = dinleyici.LocalAddr().(*net.UDPAddr).Port
	defer func() { wolPort = eski }()

	var top toplayici
	kod, hata, sonuc := wolYurut(context.Background(), argYap(t, protokol.WolArg{Mac: "AA-BB-CC-DD-EE-FF", Yayin: "127.0.0.1"}), top.yaz)
	if kod != 0 || hata != "" {
		_, e := top.cikti()
		t.Fatalf("wol basarisiz: %d %q %s", kod, hata, e)
	}
	s := sonuc.(protokol.WolSonuc)
	if s.PaketSayisi != 3 || len(s.Hedefler) != 1 || s.Hedefler[0] != "127.0.0.1" {
		t.Fatalf("sonuc yanlis: %#v", s)
	}
	mac, _ := net.ParseMAC("aa:bb:cc:dd:ee:ff")
	beklenen := sihirliPaket(mac)
	tampon := make([]byte, 256)
	for i := 0; i < 3; i++ {
		dinleyici.SetReadDeadline(time.Now().Add(3 * time.Second))
		n, _, err := dinleyici.ReadFrom(tampon)
		if err != nil {
			t.Fatalf("%d. paket gelmedi: %v", i+1, err)
		}
		if !bytes.Equal(tampon[:n], beklenen) {
			t.Fatalf("%d. paket sihirli paket degil", i+1)
		}
	}
	dinleyici.SetReadDeadline(time.Now().Add(300 * time.Millisecond))
	if _, _, err := dinleyici.ReadFrom(tampon); err == nil {
		t.Fatal("3'ten fazla paket geldi")
	}

	for _, kotu := range []protokol.WolArg{{Mac: ""}, {Mac: "aa:bb"}, {Mac: "aa:bb:cc:dd:ee:ff:00:11"}, {Mac: "aa:bb:cc:dd:ee:ff", Yayin: "bozuk"}} {
		if kod, hata, _ := wolYurut(context.Background(), argYap(t, kotu), top.yaz); kod != -1 || hata != protokol.HataGecersizArg {
			t.Errorf("%#v gecersiz_arg vermeli: %d %q", kotu, kod, hata)
		}
	}
}

func TestYayinHedefleri(t *testing.T) {
	hedefler := yayinHedefleri()
	if len(hedefler) == 0 || hedefler[0].hedef != "255.255.255.255" || hedefler[0].yerel != "" {
		t.Fatalf("ilk hedef sinirli yayin olmali: %#v", hedefler)
	}
	for _, h := range hedefler {
		if ip := net.ParseIP(h.hedef); ip == nil || ip.To4() == nil {
			t.Errorf("hedef IPv4 degil: %q", h.hedef)
		}
	}
}

func TestYokla(t *testing.T) {
	dinleyici, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	acik := dinleyici.Addr().(*net.TCPAddr).Port
	var top toplayici

	kod, hata, sonuc := yoklaYurut(context.Background(), argYap(t, protokol.YoklaArg{Adres: "127.0.0.1", Port: acik}), top.yaz)
	if s := sonuc.(protokol.YoklaSonuc); kod != 0 || hata != "" || !s.Ayakta || s.Ms < 0 {
		t.Fatalf("acik port ayakta olmali: %d %q %#v", kod, hata, s)
	}
	dinleyici.Close()
	// Kapali port: port verildiyse "ayakta" hayir.
	kod, hata, sonuc = yoklaYurut(context.Background(), argYap(t, protokol.YoklaArg{Adres: "127.0.0.1", Port: acik}), top.yaz)
	if s := sonuc.(protokol.YoklaSonuc); kod != 0 || hata != "" || s.Ayakta {
		t.Fatalf("kapali port ayakta olmamali: %d %q %#v", kod, hata, s)
	}
	// Port verilmezse: geri dongude portlar acik ya da "refused" doner, ikisi de ayakta demek.
	kod, hata, sonuc = yoklaYurut(context.Background(), argYap(t, protokol.YoklaArg{Adres: "127.0.0.1"}), top.yaz)
	if s := sonuc.(protokol.YoklaSonuc); kod != 0 || hata != "" || !s.Ayakta {
		t.Fatalf("geri dongu portsuz yoklamada ayakta olmali: %d %q %#v", kod, hata, s)
	}
	for _, kotu := range []protokol.YoklaArg{{Adres: ""}, {Adres: "x", Port: 70000}, {Adres: "x", Port: -1}} {
		if kod, hata, _ := yoklaYurut(context.Background(), argYap(t, kotu), top.yaz); kod != -1 || hata != protokol.HataGecersizArg {
			t.Errorf("%#v gecersiz_arg vermeli: %d %q", kotu, kod, hata)
		}
	}
}

func TestReddedildiMi(t *testing.T) {
	// Kapali bir geri dongu portuna baglanti "refused" vermeli.
	d, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	adres := d.Addr().String()
	d.Close()
	_, err = net.DialTimeout("tcp4", adres, 5*time.Second)
	if err == nil {
		t.Skip("port beklenmedik sekilde acik")
	}
	if !reddedildiMi(err) {
		t.Fatalf("kapali port hatasi red olarak taninmali: %v", err)
	}
	if reddedildiMi(nil) || reddedildiMi(context.DeadlineExceeded) {
		t.Fatal("red olmayan hata red sayildi")
	}
}

func TestDosyaBul(t *testing.T) {
	kok := t.TempDir()
	yaz := func(goreli, icerik string) {
		yol := filepath.Join(kok, filepath.FromSlash(goreli))
		os.MkdirAll(filepath.Dir(yol), 0o700)
		if err := os.WriteFile(yol, []byte(icerik), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	yaz("rapor.pdf", "12345")
	yaz("alt/Rapor-2026.PDF", "1")
	yaz("alt/derin/notlar.txt", "abc")
	yaz("alt/derin/rapor taslak.docx", "")
	os.MkdirAll(filepath.Join(kok, "rapor.pdf.klasor"), 0o700)

	bul := func(a protokol.DosyaBulArg) ([]protokol.Dosya, int, string) {
		var top toplayici
		kod, hata, sonuc := dosyaBulYurut(context.Background(), argYap(t, a), top.yaz)
		if sonuc == nil {
			return nil, kod, hata
		}
		return sonuc.(protokol.DosyaBulSonuc).Dosyalar, kod, hata
	}
	adlar := func(dosyalar []protokol.Dosya) []string {
		var l []string
		for _, d := range dosyalar {
			g, _ := filepath.Rel(kok, d.Yol)
			l = append(l, filepath.ToSlash(g))
		}
		return l
	}

	dosyalar, kod, hata := bul(protokol.DosyaBulArg{Desen: "*.pdf", Kok: kok})
	if kod != 0 || hata != "" || len(dosyalar) != 2 {
		t.Fatalf("*.pdf iki dosya bulmali (harf duyarsiz, klasorler haric): %v %d %q", adlar(dosyalar), kod, hata)
	}
	for _, d := range dosyalar {
		if !filepath.IsAbs(d.Yol) {
			t.Errorf("yol mutlak olmali: %s", d.Yol)
		}
		if _, err := time.Parse(time.RFC3339, d.Degisim); err != nil {
			t.Errorf("degisim RFC 3339 olmali: %q", d.Degisim)
		}
		if strings.HasSuffix(d.Yol, "rapor.pdf") && d.Boyut != 5 {
			t.Errorf("boyut yanlis: %d", d.Boyut)
		}
	}
	// Jokersiz desen adin icinde aranir.
	if dosyalar, _, _ := bul(protokol.DosyaBulArg{Desen: "RAPOR", Kok: kok}); len(dosyalar) != 3 {
		t.Fatalf("\"RAPOR\" uc dosya bulmali: %v", adlar(dosyalar))
	}
	if dosyalar, _, _ := bul(protokol.DosyaBulArg{Desen: "*", Kok: kok, EnCok: 2}); len(dosyalar) != 2 {
		t.Fatalf("en_cok siniri uygulanmali: %v", adlar(dosyalar))
	}
	if dosyalar, kod, _ := bul(protokol.DosyaBulArg{Desen: "*.yok", Kok: kok}); kod != 0 || dosyalar == nil || len(dosyalar) != 0 {
		t.Fatalf("eslesme yoksa bos liste donmeli: %v %d", dosyalar, kod)
	}
	for _, kotu := range []protokol.DosyaBulArg{
		{Desen: "", Kok: kok}, {Desen: "*", Kok: ""}, {Desen: "*", Kok: "goreli/yol"},
		{Desen: "[", Kok: kok}, {Desen: "*", Kok: filepath.Join(kok, "yok")},
	} {
		if _, kod, hata := bul(kotu); kod != -1 || hata != protokol.HataGecersizArg {
			t.Errorf("%#v gecersiz_arg vermeli: %d %q", kotu, kod, hata)
		}
	}
	// Iptal edilen arama yarida kesilir.
	ctx, iptal := context.WithCancel(context.Background())
	iptal()
	var top toplayici
	if kod, _, sonuc := dosyaBulYurut(ctx, argYap(t, protokol.DosyaBulArg{Desen: "*", Kok: kok}), top.yaz); kod != -1 || sonuc != nil {
		t.Fatalf("iptal edilen arama -1 donmeli: %d %v", kod, sonuc)
	}
}

func TestDesenUyar(t *testing.T) {
	evet := [][2]string{{"*.PDF", "a.pdf"}, {"rapor", "Yillik Rapor.docx"}, {"r?por*", "RAPOR.txt"}, {"*", "x"}}
	hayir := [][2]string{{"*.pdf", "a.pdfx"}, {"rapor", "ropar"}, {"a?", "a"}}
	for _, d := range evet {
		if !desenUyar(d[0], d[1]) {
			t.Errorf("%q, %q ile uymali", d[0], d[1])
		}
	}
	for _, d := range hayir {
		if desenUyar(d[0], d[1]) {
			t.Errorf("%q, %q ile uymamali", d[0], d[1])
		}
	}
}

// --- kabuk ---

// sinamaKabugu, bu isletim sisteminde her zaman bulunan hizli kabugu ve
// ona uygun komutlari verir.
func sinamaKabugu() (kabuk, uzunKomut string) {
	if runtime.GOOS == "windows" {
		return protokol.KabukCmd, "ping -n 60 127.0.0.1 >nul"
	}
	return protokol.KabukSh, "sleep 60"
}

func TestKabukCiktiVeCikisKodu(t *testing.T) {
	kabuk, _ := sinamaKabugu()
	var top toplayici
	kod, hata, _ := kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: "echo merhaba", Kabuk: kabuk}), top.yaz)
	out, errc := top.cikti()
	if kod != 0 || hata != "" || strings.TrimSpace(out) != "merhaba" || errc != "" {
		t.Fatalf("echo: kod=%d hata=%q out=%q err=%q", kod, hata, out, errc)
	}

	top = toplayici{}
	kod, hata, _ = kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: "echo hata 1>&2 & exit 3", Kabuk: kabuk}), top.yaz)
	if runtime.GOOS != "windows" {
		top = toplayici{}
		kod, hata, _ = kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: "echo hata 1>&2; exit 3", Kabuk: kabuk}), top.yaz)
	}
	out, errc = top.cikti()
	if kod != 3 || hata != "" || strings.TrimSpace(errc) != "hata" || out != "" {
		t.Fatalf("exit 3: kod=%d hata=%q out=%q err=%q", kod, hata, out, errc)
	}

	// Calisma klasoru.
	dizin := t.TempDir()
	komut := "pwd"
	if runtime.GOOS == "windows" {
		komut = "cd"
	}
	top = toplayici{}
	kod, _, _ = kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: komut, Kabuk: kabuk, Dizin: dizin}), top.yaz)
	out, _ = top.cikti()
	gercek, _ := filepath.EvalSymlinks(dizin)
	if got, _ := filepath.EvalSymlinks(strings.TrimSpace(out)); kod != 0 || !strings.EqualFold(got, gercek) {
		t.Fatalf("calisma klasoru yanlis: %q, beklenen %q (kod %d)", out, dizin, kod)
	}

	hatalar := []struct {
		arg  protokol.KabukArg
		hata string
	}{
		{protokol.KabukArg{Komut: "  "}, protokol.HataGecersizArg},
		{protokol.KabukArg{Komut: "echo x", Kabuk: "fish"}, protokol.HataGecersizArg},
		{protokol.KabukArg{Komut: "echo x", Kabuk: kabuk, Dizin: filepath.Join(dizin, "yok")}, protokol.HataBaslatilamadi},
	}
	for _, d := range hatalar {
		top = toplayici{}
		if kod, hata, _ := kabukYurut(context.Background(), argYap(t, d.arg), top.yaz); kod != -1 || hata != d.hata {
			t.Errorf("%#v: kod=%d hata=%q, beklenen -1 %q", d.arg, kod, hata, d.hata)
		}
	}
}

func TestKabukTurkceCikti(t *testing.T) {
	// cmd.exe, OEM kod sayfasinda olmayan harfleri (437: g-breve, noktasiz i, s-cedilla) daha yazarken kaybeder; GitHub
	// Windows kosuculari 437 kullanir. Turkce Windows (857) ve Linux icin sinama gecerlidir; kosucuda atlanir.
	if runtime.GOOS == "windows" && os.Getenv("GITHUB_ACTIONS") == "true" {
		t.Skip("GitHub Windows kosucusu OEM 437: cmd Turkce harfleri yazamaz")
	}
	kabuk, _ := sinamaKabugu()
	var top toplayici
	kod, _, _ := kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: "echo çğıöşü İĞÜŞÖÇ", Kabuk: kabuk}), top.yaz)
	out, _ := top.cikti()
	if kod != 0 || strings.TrimSpace(out) != "çğıöşü İĞÜŞÖÇ" {
		t.Fatalf("Turkce harfler bozuldu: kod=%d %q", kod, out)
	}
}

func TestKabukVarsayilanPowerShell(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("yalniz Windows")
	}
	var top toplayici
	kod, hata, _ := kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: "Write-Output ('ps:' + (1+2)); Write-Output 'şğı'; exit 5"}), top.yaz)
	out, errc := top.cikti()
	if kod != 5 || hata != "" || !strings.Contains(out, "ps:3") || !strings.Contains(out, "şğı") {
		t.Fatalf("powershell: kod=%d hata=%q out=%q err=%q", kod, hata, out, errc)
	}
}

func TestKabukIptalSureciOldurur(t *testing.T) {
	kabuk, uzun := sinamaKabugu()
	ctx, iptal := context.WithCancel(context.Background())
	var top toplayici
	bitti := make(chan int, 1)
	basla := time.Now()
	go func() {
		kod, _, _ := kabukYurut(ctx, argYap(t, protokol.KabukArg{Komut: "echo basladi && " + uzun, Kabuk: kabuk}), top.yaz)
		bitti <- kod
	}()
	// Komutun basladigini gor, sonra iptal et.
	for {
		if out, _ := top.cikti(); strings.Contains(out, "basladi") {
			break
		}
		if time.Since(basla) > 15*time.Second {
			t.Fatal("komut baslamadi")
		}
		time.Sleep(20 * time.Millisecond)
	}
	iptal()
	select {
	case kod := <-bitti:
		if kod != -1 {
			t.Fatalf("iptal edilen komut -1 donmeli: %d", kod)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("iptal edilen komut donmedi (surec oldurulmedi)")
	}
	if gecen := time.Since(basla); gecen > 20*time.Second {
		t.Fatalf("iptal cok uzun surdu: %v", gecen)
	}
}

func TestBilgiTopla(t *testing.T) {
	b := BilgiTopla()
	if b.OS != runtime.GOOS || b.Arch != runtime.GOARCH || b.Host == "" {
		t.Fatalf("bilgi eksik: %#v", b)
	}
	beklenen := "kabuk,kabuk_gizli,dosya,wol,yokla"
	if ClaudeBul() != "" {
		beklenen = "kabuk,kabuk_gizli,claude,dosya,wol,yokla"
	}
	if strings.Join(b.Yetenekler, ",") != beklenen {
		t.Fatalf("yetenekler: %v, beklenen %s", b.Yetenekler, beklenen)
	}
	// Claude ikilisi verilince yetenek bildirilir.
	sahte := filepath.Join(t.TempDir(), "claude")
	os.WriteFile(sahte, []byte("x"), 0o700)
	if y := (&Istemci{ayar: Ayar{Claude: sahte}}).bilgi().Yetenekler; strings.Join(y, ",") != "kabuk,kabuk_gizli,claude,dosya,wol,yokla,izin" { // izin
		t.Fatalf("ayarli claude ile yetenekler: %v", y)
	}
	if runtime.GOOS == "windows" {
		if b.Uyanma == nil || b.Uyanma.HizliBaslatma == nil {
			t.Fatalf("Windows'ta Hizli Baslatma tanilamasi olmali: %#v", b.Uyanma)
		}
	}
	if b.Ag == nil {
		t.Fatal("ag listesi nil olmamali (JSON'da [] gorunmeli)")
	}
	for _, a := range b.Ag {
		if _, err := net.ParseMAC(a.Mac); err != nil {
			t.Errorf("mac gecersiz: %q", a.Mac)
		}
		if _, _, err := net.ParseCIDR(a.CIDR); err != nil || net.ParseIP(a.IP) == nil {
			t.Errorf("ag adresi gecersiz: %#v", a)
		}
	}
}

func TestDesteklenenTurler(t *testing.T) {
	i := &Istemci{}
	for _, tur := range []string{protokol.TurKabuk, protokol.TurYokla, protokol.TurWol, protokol.TurDosyaBul, protokol.TurClaude, protokol.TurDosyaYukle, protokol.TurDosyaIndir} {
		if _, ok := i.yurutucuBul(tur); !ok {
			t.Errorf("%s desteklenmeli", tur)
		}
	}
	for _, tur := range []string{protokol.TurKilitle, protokol.TurGuncelle, "bilinmeyen"} {
		if _, ok := i.yurutucuBul(tur); ok {
			t.Errorf("%s bu asamada desteklenmemeli", tur)
		}
	}
}

func TestKabukGizliDeger(t *testing.T) {
	kabuk, _ := sinamaKabugu()
	komut := `echo "[$SINAMA_GIZLI]"; test "$SINAMA_GIZLI" = "deger 1=2" && echo geldi; test -n "$PATH" && echo yol`
	if runtime.GOOS == "windows" {
		komut = `echo [%SINAMA_GIZLI%]& (if "%SINAMA_GIZLI%"=="deger 1=2" echo geldi)& if defined PATH echo yol`
	}
	var top toplayici
	kod, hata, _ := kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: komut, Kabuk: kabuk, Gizli: map[string]string{"SINAMA_GIZLI": "deger 1=2"}}), top.yaz)
	out, errc := top.cikti()
	if kod != 0 || hata != "" || !strings.Contains(out, "[•••]") || !strings.Contains(out, "geldi") || !strings.Contains(out, "yol") {
		t.Fatalf("kod=%d hata=%q out=%q err=%q", kod, hata, out, errc)
	}
	for _, g := range []map[string]string{{"A B": "x"}, {"": "x"}, {"A": ""}, {"A": "x\x00y"}} {
		top = toplayici{}
		if kod, hata, _ := kabukYurut(context.Background(), argYap(t, protokol.KabukArg{Komut: "echo x", Kabuk: kabuk, Gizli: g}), top.yaz); kod != -1 || hata != protokol.HataGecersizArg {
			t.Errorf("%q: kod=%d hata=%q", g, kod, hata)
		}
	}
}
