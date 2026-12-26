package sinama

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"image/png"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"net/http/httputil"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kumanda"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/komut"
)

// Asama 9 uctan uca: gercek merkez + gercek ajan istemcisi (oturum isleri
// acik, kumanda sahte arkayla: hicbir girdi verilmez, ne verilecegi
// kaydedilir; ekran sentetik). Windows'ta servis + oturum parcasi uzerinden
// yol ayrica girdi_windows_test.go'da.

// kumandaliAjan, sahte arkali kumandayla ajan baslatir.
func (o *ortam) kumandaliAjan(ad string) (*calisanAjan, *kumanda.Sahte, *bytes.Buffer) {
	o.t.Helper()
	s := kumanda.YeniSahte()
	kg := &bytes.Buffer{}
	km := kumanda.Yeni(kumanda.Ayar{Arka: s, Gunluk: log.New(kg, "", 0), KilitBekleme: time.Second,
		Uyu: func(ctx context.Context, d time.Duration) error {
			if d > 0 {
				time.Sleep(min(d, time.Millisecond))
			}
			return ctx.Err()
		}})
	o.t.Cleanup(km.Kapat)
	a := o.ajanBaslat("", ad, func(a *istemci.Ayar) {
		a.OturumIsleri = true
		a.OturumGorevleri = km.IstemciGorevleri()
		a.Kilitle = func() error { return nil } // bu is istasyonu KILITLENMEZ
	})
	return a, s, kg
}

// yetenekBildiriyor, bilgide yetenegin bulundugunu soyler.
func yetenekBildiriyor(b protokol.Bilgi, y string) bool {
	for _, v := range b.Yetenekler {
		if v == y {
			return true
		}
	}
	return false
}

func (o *ortam) gorevDosyalari() string {
	o.t.Helper()
	var b strings.Builder
	l, _ := filepath.Glob(filepath.Join(o.veri, "gorevler", "*.json"))
	for _, y := range l {
		ham, _ := os.ReadFile(y)
		b.Write(ham)
	}
	return b.String()
}

func (o *ortam) kullanimKaydi() string {
	ham, _ := os.ReadFile(filepath.Join(o.veri, "kullanim.jsonl"))
	return string(ham)
}

func TestEkranVeGirdiUctanUca(t *testing.T) {
	o, s3 := yeniAktarimOrtami(t)
	a, s, kg := o.kumandaliAjan("Ekran PC")
	id := a.kimlik.AjanID
	dizin := t.TempDir()

	t.Run("yetenekler merkezde", func(t *testing.T) {
		b := o.ajanBul(id).Bilgi
		for _, y := range []string{protokol.YetenekEkran, protokol.YetenekPencere, protokol.YetenekGirdi, protokol.YetenekKisayol} {
			if !yetenekBildiriyor(b, y) {
				t.Fatalf("%s yeteneği yok: %v", y, b.Yetenekler)
			}
		}
	})

	t.Run("büyük ekran görüntüsü S3 üzerinden dosyaya, nesne silinir", func(t *testing.T) {
		kod, out, errc := o.komut("ekran", id, "-o", dizin+string(filepath.Separator), "--json", "--kaynak", "sinama:buyuk")
		if kod != 0 {
			t.Fatalf("ekran: kod=%d out=%q err=%q", kod, out, errc)
		}
		var sonuc protokol.EkranSonuc
		if err := json.Unmarshal([]byte(out), &sonuc); err != nil {
			t.Fatal(err)
		}
		if sonuc.SatirIci || sonuc.Veri != "" || sonuc.Nesne != nil || sonuc.Genislik != 4480 || sonuc.Yukseklik != 1440 || !strings.HasPrefix(sonuc.Yol, dizin) {
			t.Fatalf("sonuç: %+v", sonuc)
		}
		ham, err := os.ReadFile(sonuc.Yol)
		if err != nil || ozet(ham) != sonuc.Sha256 || int64(len(ham)) != sonuc.Boyut {
			t.Fatalf("dosya: %v", err)
		}
		img, err := png.Decode(bytes.NewReader(ham))
		if err != nil || img.Bounds().Dx() != 4480 {
			t.Fatalf("PNG: %v", err)
		}
		bek := kumanda.SentetikPiksel(-1920+100, 50)
		r, g, b, _ := img.At(100, 50).RGBA()
		if byte(r>>8) != bek[2] || byte(g>>8) != bek[1] || byte(b>>8) != bek[0] {
			t.Fatalf("piksel (100,50) sentetik kaynakla tutmuyor")
		}
		if len(s3.Anahtarlar()) != 0 {
			t.Fatalf("diske yazılan görüntü S3'te kalmamalı: %v", s3.Anahtarlar())
		}
		if _, err := os.Stat(sonuc.Yol + ".json"); err != nil {
			t.Fatalf("üst veri dosyası yok: %v", err)
		}
		if g := o.gorevDosyalari(); strings.Contains(g, `"veri":"`) {
			t.Fatal("merkezin görev kaydında piksel olmamalı")
		}
	})

	var kucuk protokol.EkranSonuc
	t.Run("küçük ekran görüntüsü satır içi, piksel diske ve kayda girmez", func(t *testing.T) {
		kod, out, errc := o.komut("ekran", id, "--monitor", "2", "--olcek", "0.05", "-o", filepath.Join(dizin, "kucuk.png"), "--json")
		if kod != 0 || json.Unmarshal([]byte(out), &kucuk) != nil || !kucuk.SatirIci || kucuk.Veri != "" || kucuk.Genislik != 128 || kucuk.Yukseklik != 72 {
			t.Fatalf("küçük: kod=%d out=%q err=%q", kod, out, errc)
		}
		ham, _ := os.ReadFile(kucuk.Yol)
		if ozet(ham) != kucuk.Sha256 {
			t.Fatal("satır içi dosyanın özeti tutmuyor")
		}
		g := o.gorevDosyalari()
		if strings.Contains(g, base64.StdEncoding.EncodeToString(ham)[:64]) || !strings.Contains(g, `"veri_kaldirildi":true`) {
			t.Fatal("görev kaydı pikselleri tutmamalı, kaldırıldığını söylemeli")
		}
		k := o.kullanimKaydi()
		if !strings.Contains(k, "monitör 2, ölçek 0.05") || !strings.Contains(k, `"kaynak":"sinama:buyuk"`) {
			t.Fatalf("kullanım kaydı: %s", k)
		}
	})

	t.Run("pencereler ve pencere", func(t *testing.T) {
		kod, out, _ := o.komut("pencereler", id, "--json")
		var ps protokol.PencerelerSonuc
		if kod != 0 || json.Unmarshal([]byte(out), &ps) != nil || len(ps.Pencereler) != 3 || ps.OnPlan != "0x1001" {
			t.Fatalf("pencereler: %d %s", kod, out)
		}
		kod, out, errc := o.komut("pencere", id, "odakla", "--baslik", "gezgin")
		if kod != 0 || !strings.Contains(out, "Ön plan: \"Belgeler - Dosya Gezgini\"") {
			t.Fatalf("odakla: %d %q %q", kod, out, errc)
		}
		kod, _, errc = o.komut("pencere", id, "kucult", "--surec", "cmd")
		if kod != komut.CikisYukseltilmis || !strings.Contains(errc, "yükseltilmiş") {
			t.Fatalf("yükseltilmiş pencere: %d %q", kod, errc)
		}
		kod, _, _ = o.komut("pencere", id, "kapat", "--surec", "word")
		if kod != komut.CikisPencereYok {
			t.Fatalf("pencere yok: %d", kod)
		}
	})

	t.Run("fare: görüntü pikselinden sanal piksele", func(t *testing.T) {
		s.Temizle()
		kod, out, errc := o.komut("fare", id, "tikla", "64", "36", "--goruntu", kucuk.Yol)
		if kod != 0 {
			t.Fatalf("fare: %d %q %q", kod, out, errc)
		}
		bek := kucuk.GoruntudenSanala(64, 36)
		if !strings.Contains(strings.Join(s.Kayitlar(), ";"), "fare tasi "+strconv.Itoa(bek.X)+","+strconv.Itoa(bek.Y)) {
			t.Fatalf("hedef (%d,%d) kaydı yok: %v", bek.X, bek.Y, s.Kayitlar())
		}
	})

	gizli := "Çok Gizli Parola İıŞşĞğ 😀 #42"
	t.Run("klavye yaz: metin bayt bayt gider, hiçbir kayda girmez", func(t *testing.T) {
		o.komut("pencere", id, "odakla", "--surec", "notepad")
		s.Temizle()
		kod, out, errc := o.komut("klavye", id, "yaz", "--", gizli)
		n := utf8.RuneCountInString(gizli)
		if kod != 0 || !strings.Contains(out, "Yazıldı: "+strconv.Itoa(n)+" karakter") {
			t.Fatalf("yaz: %d %q %q", kod, out, errc)
		}
		if got := kumanda.Yazilan(s.Kayitlar()); got != gizli {
			t.Fatalf("yazılan %q, beklenen %q", got, gizli)
		}
		for ad, metin := range map[string]string{"merkez görev kayıtları": o.gorevDosyalari(), "kullanım kaydı": o.kullanimKaydi(),
			"merkez günlüğü": o.merkezGunluk.String(), "ajan günlüğü": a.gunluk.String(), "kumanda günlüğü": kg.String(), "komut çıktısı": out + errc} {
			for _, parca := range []string{"Gizli Parola", "Parola", "😀"} {
				if strings.Contains(metin, parca) {
					t.Fatalf("%s yazılan metni (%q) içeriyor", ad, parca)
				}
			}
		}
		if k := o.kullanimKaydi(); !strings.Contains(k, `"ozet":"yaz: `+strconv.Itoa(n)+` karakter (metin gizli)"`) || !strings.Contains(k, `"metin_gizli":true`) {
			t.Fatalf("kullanım kaydı özeti: %s", k)
		}
	})

	t.Run("klavye tuş ve yasak akor", func(t *testing.T) {
		s.Temizle()
		kod, out, _ := o.komut("klavye", id, "tus", "ctrl+shift+esc")
		if kod != 0 || !strings.Contains(out, "Tuş: ctrl+shift+esc") || len(s.Kayitlar()) != 6 {
			t.Fatalf("tuş: %d %q %v", kod, out, s.Kayitlar())
		}
		kod, _, errc := o.komut("klavye", id, "tus", "win+l")
		if kod != komut.CikisYasakKisayol || !strings.Contains(errc, "kilitle") {
			t.Fatalf("Win+L: %d %q", kod, errc)
		}
	})

	t.Run("kısayollar ve pano gizliliği", func(t *testing.T) {
		kod, out, _ := o.komut("kisayol", id, "ses_ayarla", "30", "--json")
		var ks protokol.KisayolSonuc
		if kod != 0 || json.Unmarshal([]byte(out), &ks) != nil || ks.Ses == nil || ks.Ses.Seviye != 30 || ks.Yontem != protokol.YontemAPI {
			t.Fatalf("ses_ayarla: %d %s", kod, out)
		}
		pano := "panodaki gizli değer 7731"
		if kod, _, errc := o.komut("kisayol", id, "pano_yaz", "--metin", pano); kod != 0 {
			t.Fatalf("pano_yaz: %d %q", kod, errc)
		}
		kod, out, _ = o.komut("kisayol", id, "pano_oku")
		if kod != 0 || !strings.Contains(out, pano) {
			t.Fatalf("pano_oku çağırana ulaşmalı: %d %q", kod, out)
		}
		if strings.Contains(o.gorevDosyalari(), pano) || strings.Contains(o.kullanimKaydi(), pano) || strings.Contains(o.merkezGunluk.String(), pano) {
			t.Fatal("pano içeriği merkezde saklanmamalı")
		}
		if kod, out, _ = o.komut("kisayol", id, "masaustu_goster"); kod != 0 || !strings.Contains(out, "(api)") {
			t.Fatalf("masaüstü: %d %q", kod, out)
		}
	})

	t.Run("kilitli oturum reddedilir", func(t *testing.T) {
		s.Kilitli = true
		defer func() { s.Kilitli = false }()
		for _, k := range [][]string{{"ekran", id, "-o", dizin + "/"}, {"klavye", id, "yaz", "--", "x"}, {"fare", id, "tikla"}, {"pencereler", id}} {
			if kod, _, errc := o.komut(k...); kod != komut.CikisOturumKilitli || !strings.Contains(errc, "kilit") {
				t.Fatalf("%v: %d %q", k[0], kod, errc)
			}
		}
		if kod, _, _ := o.komut("kisayol", id, "ses_durum"); kod != 0 {
			t.Fatalf("kilitliyken ses durumu okunabilmeli: %d", kod)
		}
	})

	t.Run("kullanım kaydı komutu", func(t *testing.T) {
		kod, out, errc := o.komut("kullanim", "--ajan", id, "--json")
		var l []protokol.KullanimKaydi
		if kod != 0 || json.Unmarshal([]byte(out), &l) != nil || len(l) < 10 {
			t.Fatalf("kullanim: %d %q %q", kod, out, errc)
		}
		for _, k := range l {
			if k.Ajan != id || k.Ozet == "" || k.Kaynak == "" {
				t.Fatalf("kayıt eksik: %+v", k)
			}
		}
	})
}

// TestEkranGirdiYetenekPazarligi: yeni merkez, yetenegi bildirmeyen ajana
// (eski surum ya da Linux) Asama 9 gorevi gondermez; eski merkezin yolu
// (/yerel/gorev ile ham gorev) yeni ajanda calisir.
func TestEkranGirdiYetenekPazarligi(t *testing.T) {
	o := yeniOrtam(t) // S3 yok
	eski := o.ajanBaslat("", "Eski PC")
	yeni, _, _ := o.kumandaliAjan("Yeni PC")

	t.Run("yetenek yoksa merkez reddeder, ajana gitmez", func(t *testing.T) {
		if yetenekBildiriyor(o.ajanBul(eski.kimlik.AjanID).Bilgi, protokol.YetenekGirdi) {
			t.Fatal("eski ajan girdi yeteneği bildirmemeli")
		}
		for _, tur := range []string{protokol.TurEkranGoruntusu, protokol.TurPencereler, protokol.TurPencere, protokol.TurFare, protokol.TurKlavye, protokol.TurKisayol} {
			s := o.gorevAkit(protokol.GorevIstegi{Ajan: eski.kimlik.AjanID, Tur: tur, Arg: json.RawMessage(`{"islem":"tus","tuslar":["a"]}`)})
			if s.durum != http.StatusConflict || s.hata.Hata != protokol.HataYetenekYok {
				t.Fatalf("%s: HTTP %d %+v", tur, s.durum, s.hata)
			}
		}
		kod, _, errc := o.komut("ekran", eski.kimlik.AjanID, "-o", t.TempDir()+"/")
		if kod != komut.CikisDesteklenmiyor || !strings.Contains(errc, "yeteneği bildirmiyor") {
			t.Fatalf("komut: %d %q", kod, errc)
		}
		if strings.Contains(eski.gunluk.String(), "görev başladı") {
			t.Fatal("görev eski ajana gitmemeliydi")
		}
	})

	t.Run("ajan yeni türü tanımıyorsa desteklenmiyor (eski ajan, eski merkez)", func(t *testing.T) {
		// Eski merkez yetenek denetimi yapmaz; eski ajan görevi tanımaz.
		kod, h, _ := eski.ist.GorevYurut(context.Background(), protokol.TurKlavye, json.RawMessage(`{"islem":"tus","tuslar":["a"]}`), func(string, string) {})
		if kod != -1 || h != protokol.HataDesteklenmiyor {
			t.Fatalf("eski ajan: %d %s", kod, h)
		}
	})

	t.Run("ham görev (eski merkezin yolu): satır içi görüntü bir kez, sonra kayıt temiz", func(t *testing.T) {
		arg, _ := json.Marshal(protokol.EkranArg{Olcek: 0.02, SatirIciSiniri: protokol.EnCokSatirIciSiniri})
		s := o.gorevAkit(protokol.GorevIstegi{Ajan: yeni.kimlik.AjanID, Tur: protokol.TurEkranGoruntusu, Arg: arg})
		var e protokol.EkranSonuc
		if s.bitti.Kod != 0 || json.Unmarshal(s.bitti.Sonuc, &e) != nil || !e.SatirIci || e.Veri == "" {
			t.Fatalf("satır içi: %+v", s.bitti)
		}
		veri, _ := base64.StdEncoding.DecodeString(e.Veri)
		if ozet(veri) != e.Sha256 {
			t.Fatal("özet")
		}
		d := o.gorevDurumu(s.gorev)
		var e2 protokol.EkranSonuc
		_ = json.Unmarshal(d.Sonuc, &e2)
		if e2.Veri != "" || !e2.VeriKaldirildi || e2.Sha256 != e.Sha256 {
			t.Fatalf("sonradan okunan görev pikselsiz olmalı: %+v", e2)
		}
		// S3 yokken buyuk goruntu: goruntu_buyuk (merkez satir ici siniri 640 KiB verir).
		kod, _, errc := o.komut("ekran", yeni.kimlik.AjanID, "-o", t.TempDir()+"/")
		if kod != komut.CikisGoruntuBuyuk || !strings.Contains(errc, "olcek") {
			t.Fatalf("S3'süz büyük görüntü: %d %q", kod, errc)
		}
	})

	t.Run("eski merkez (/yerel/ekran yok): komut satır içine düşer", func(t *testing.T) {
		hedef, _ := url.Parse(o.sunucu.URL)
		vekil := httputil.NewSingleHostReverseProxy(hedef)
		vekil.FlushInterval = -1
		yonlendir := vekil.Director
		vekil.Director = func(r *http.Request) {
			yonlendir(r)
			r.Header["X-Forwarded-For"] = nil // merkez tünelden gelen isteği reddeder; bu yerel bir vekil
		}
		eskiMerkez := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.URL.Path == "/yerel/ekran" {
				http.NotFound(w, r)
				return
			}
			vekil.ServeHTTP(w, r)
		}))
		defer eskiMerkez.Close()
		dizin := t.TempDir()
		var out, errc bytes.Buffer
		kod := komut.Calistir([]string{"ekran", "--merkez", eskiMerkez.URL, "--veri", o.veri, yeni.kimlik.AjanID, "--olcek", "0.02", "-o", dizin + "/", "--json"}, &out, &errc)
		var e protokol.EkranSonuc
		if kod != 0 || json.Unmarshal(out.Bytes(), &e) != nil || e.Yol == "" || !strings.Contains(errc.String(), "eski sürüm") {
			t.Fatalf("yedek yol: %d %q %q", kod, out.String(), errc.String())
		}
		ham, err := os.ReadFile(e.Yol)
		if err != nil || ozet(ham) != e.Sha256 {
			t.Fatalf("yedek yoldaki dosya: %v", err)
		}
		_, _ = io.Copy(io.Discard, &out)
	})
}
