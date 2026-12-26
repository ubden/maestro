package sinama

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/sunucu/s3/sahte"
)

var sinamaS3Kimligi = s3.Kimlik{Erisim: "SINAMA", Gizli: "sinama-gizli"}

// yeniAktarimOrtami, sahte S3'lu merkez kurar. Tek parca siniri 1000 bayt,
// parca boyutu 256 bayt: cok parcali yukleme kucuk dosyalarla sinanir.
func yeniAktarimOrtami(t *testing.T) (*ortam, *sahte.Sunucu) {
	t.Helper()
	f := sahte.Yeni("ornek-maestro", "nbg1", sinamaS3Kimligi)
	sunucu := httptest.NewServer(f)
	t.Cleanup(sunucu.Close)
	ist, err := s3.Yeni(s3.Ayar{Adres: sunucu.URL, Bolge: "nbg1", Kova: "ornek-maestro", Onek: "aktarim/", Kimlik: sinamaS3Kimligi})
	if err != nil {
		t.Fatal(err)
	}
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.S3 = ist
		a.TekParcaSiniri = 1000
		a.ParcaBoyutu = 256
		a.TemizlikAraligi = -1
	})
	return o, f
}

// klasorler, ajan icin gecici masaustu/belgeler/indirilenler klasorleri kurar.
func klasorler(t *testing.T) map[string]string {
	kok := t.TempDir()
	m := map[string]string{}
	for _, k := range []string{protokol.KokMasaustu, protokol.KokBelgeler, protokol.KokIndirilenler} {
		m[k] = filepath.Join(kok, k)
		os.MkdirAll(m[k], 0o700)
	}
	return m
}

func klasorlu(k map[string]string) func(*istemci.Ayar) {
	return func(a *istemci.Ayar) { a.Klasorler = k }
}

func ozet(b []byte) string {
	t := sha256.Sum256(b)
	return hex.EncodeToString(t[:])
}

func icerik(n int, tohum byte) []byte {
	b := make([]byte, n)
	for i := range b {
		b[i] = byte(i)*31 + tohum
	}
	return b
}

var refDeseni = regexp.MustCompile(`s3://ornek-maestro/(aktarim/\d{4}-\d{2}-\d{2}/[0-9a-f]{16}/[^\n]+)`)

func TestDosyaAktarimi(t *testing.T) {
	o, f := yeniAktarimOrtami(t)
	kA, kB := klasorler(t), klasorler(t)
	o.ajanBaslat("", "Kaynak PC", klasorlu(kA))
	b := o.ajanBaslat("", "Hedef PC", klasorlu(kB))

	tek := icerik(500, 1)
	os.WriteFile(filepath.Join(kA[protokol.KokMasaustu], "Rapor Ağustos.pdf"), tek, 0o600)
	var tekRef, tekAnahtar string

	t.Run("tek parca: desenle al", func(t *testing.T) {
		kod, out, errc := o.komut("dosya", "al", "--ajan", "kaynak", "ağustos")
		if kod != 0 {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		e := refDeseni.FindStringSubmatch(out)
		if e == nil || !strings.HasSuffix(e[1], "/Rapor Ağustos.pdf") {
			t.Fatalf("basvuru yazilmadi: %q", out)
		}
		tekRef, tekAnahtar = e[0], e[1]
		if got, ok := f.Nesne(tekAnahtar); !ok || !bytes.Equal(got, tek) {
			t.Fatalf("S3'teki nesne farkli: %d bayt", len(got))
		}
		if !strings.Contains(out, "SHA-256: "+ozet(tek)) || !strings.Contains(out, "Boyut: 500 B (500 bayt)") || !strings.Contains(out, "Geçerlilik:") {
			t.Fatalf("cikti eksik: %q", out)
		}
		if !strings.Contains(errc, "[arama] masaustu: 1 eşleşme") || !strings.Contains(errc, "[yukleme] %100") {
			t.Fatalf("arama ve ilerleme satirlari: %q", errc)
		}
		if f.Sayac("put") != 1 || f.Sayac("baslat") != 0 {
			t.Fatalf("tek PUT beklenirdi: put=%d baslat=%d", f.Sayac("put"), f.Sayac("baslat"))
		}
	})

	t.Run("cok parcali ve adres yenileme", func(t *testing.T) {
		buyuk := icerik(2000, 7) // 8 parca (256 bayt)
		yol := filepath.Join(kA[protokol.KokBelgeler], "büyük veri.bin")
		os.WriteFile(yol, buyuk, 0o600)
		f.ParcaReddet(3, 1) // 3 parca gecer, 4. "suresi doldu" ile reddedilir
		kod, out, errc := o.komut("dosya", "al", "--ajan", "kaynak", "--json", yol)
		if kod != 0 {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		var n protokol.AktarimNesnesi
		if err := json.Unmarshal([]byte(out), &n); err != nil || n.Boyut != 2000 || n.Sha256 != ozet(buyuk) || n.Ad != "büyük veri.bin" {
			t.Fatalf("json: %v %#v", err, n)
		}
		if got, _ := f.Nesne(n.Anahtar); !bytes.Equal(got, buyuk) {
			t.Fatalf("birlesen nesne farkli: %d bayt", len(got))
		}
		if !strings.Contains(errc, "çok parçalı yükleniyor") || !strings.Contains(errc, "adreslerin süresi doldu; kalan 5 parça için yeni adresler") {
			t.Fatalf("akis satirlari: %q", errc)
		}
		if f.Sayac("baslat") != 1 || f.Sayac("tamamla") != 1 || f.Sayac("parca") != 8 || f.YarimSayisi() != 0 {
			t.Fatalf("sayaclar: baslat=%d tamamla=%d parca=%d yarim=%d", f.Sayac("baslat"), f.Sayac("tamamla"), f.Sayac("parca"), f.YarimSayisi())
		}
	})

	t.Run("indirme ozet dogrulamasi ve ad cakismasi", func(t *testing.T) {
		kod, out, errc := o.komut("dosya", "gonder", "--ajan", "hedef", "--hedef", "belgeler", tekRef)
		hedef := filepath.Join(kB[protokol.KokBelgeler], "Rapor Ağustos.pdf")
		if got, _ := os.ReadFile(hedef); kod != 0 || !bytes.Equal(got, tek) || !strings.Contains(out, "(doğrulandı)") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		kod, out, _ = o.komut("dosya", "gonder", "--ajan", "hedef", "--hedef", "belgeler", tekRef)
		if kod != 0 || !strings.Contains(out, "Rapor Ağustos (2).pdf") {
			t.Fatalf("ikinci indirme \"(2)\" almali: %d %q", kod, out)
		}
		os.WriteFile(hedef, []byte("eski"), 0o600)
		kod, out, _ = o.komut("dosya", "gonder", "--ajan", "hedef", "--hedef", "belgeler", "--ustune-yaz", tekRef)
		if got, _ := os.ReadFile(hedef); kod != 0 || !bytes.Equal(got, tek) || strings.Contains(out, "(3)") {
			t.Fatalf("ustune yazma: %d %q", kod, out)
		}
		girdiler, _ := os.ReadDir(kB[protokol.KokBelgeler])
		if len(girdiler) != 2 {
			t.Fatalf("belgelerde iki dosya olmali: %v", girdiler)
		}
	})

	t.Run("ozet uyusmazligi yarim dosya birakmaz", func(t *testing.T) {
		f.Degistir(tekAnahtar, []byte("bozulmuş içerik"))
		kod, _, errc := o.komut("dosya", "gonder", "--ajan", "hedef", "--hedef", "masaustu", tekRef)
		if kod != 80 || !strings.Contains(errc, "özet uyuşmuyor") {
			t.Fatalf("kod=%d err=%q", kod, errc)
		}
		if girdiler, _ := os.ReadDir(kB[protokol.KokMasaustu]); len(girdiler) != 0 {
			t.Fatalf("masaustu bos kalmali: %v", girdiler)
		}
		f.Degistir(tekAnahtar, tek)
	})

	t.Run("aktar: yukle, indir, ac, sil", func(t *testing.T) {
		sunum := icerik(1500, 3)
		os.WriteFile(filepath.Join(kA[protokol.KokIndirilenler], "sunum.pptx"), sunum, 0o600)
		kod, out, errc := o.komut("dosya", "aktar", "--kaynak", "kaynak", "--hedef", "hedef", "--hedef-yol", "masaustu", "--ac", "sunum")
		hedef := filepath.Join(kB[protokol.KokMasaustu], "sunum.pptx")
		if got, _ := os.ReadFile(hedef); kod != 0 || !bytes.Equal(got, sunum) {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		if !strings.Contains(out, "Dosya açıldı.") || !strings.Contains(out, "Aktarım nesnesi silindi.") {
			t.Fatalf("cikti: %q", out)
		}
		if a := b.acilanlar(); len(a) != 1 || a[0] != hedef {
			t.Fatalf("acilan: %v", a)
		}
		for _, k := range f.Anahtarlar() {
			if strings.HasSuffix(k, "/sunum.pptx") {
				t.Fatalf("aktarilan nesne silinmedi: %s", k)
			}
		}
	})

	t.Run("birden cok aday: aktarim yok", func(t *testing.T) {
		os.WriteFile(filepath.Join(kA[protokol.KokMasaustu], "not-1.txt"), []byte("1"), 0o600)
		os.WriteFile(filepath.Join(kA[protokol.KokBelgeler], "not-2.txt"), []byte("2"), 0o600)
		onceki := f.Sayac("put")
		kod, out, errc := o.komut("dosya", "al", "--ajan", "kaynak", "not-*.txt")
		if kod != 81 || out != "" || !strings.Contains(errc, "Adaylar:") || !strings.Contains(errc, "not-1.txt") || !strings.Contains(errc, "not-2.txt") || !strings.Contains(errc, "Tam yolu verin.") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		if f.Sayac("put") != onceki {
			t.Fatal("birden cok adayda yukleme yapilmamali")
		}
		if kod, _, errc := o.komut("dosya", "al", "--ajan", "kaynak", "boyle-bir-dosya-yok"); kod != 82 || !strings.Contains(errc, "bulunamadı") {
			t.Fatalf("bulunamayan: %d %q", kod, errc)
		}
		if kod, _, errc := o.komut("dosya", "al", "--ajan", "kaynak", filepath.Join(kA[protokol.KokMasaustu], "yok.pdf")); kod != 82 {
			t.Fatalf("olmayan mutlak yol: %d %q", kod, errc)
		}
	})

	t.Run("indir-pi ve merkezden gonder", func(t *testing.T) {
		pi := t.TempDir()
		kod, out, errc := o.komut("dosya", "indir-pi", tekRef, pi+string(filepath.Separator))
		if got, _ := os.ReadFile(filepath.Join(pi, "Rapor Ağustos.pdf")); kod != 0 || !bytes.Equal(got, tek) {
			t.Fatalf("indir-pi: kod=%d out=%q err=%q", kod, out, errc)
		}
		yerel := filepath.Join(pi, "ek.bin")
		ek := icerik(1200, 9) // siniri asar: merkez de cok parcali yukler
		os.WriteFile(yerel, ek, 0o600)
		hedefDizin := filepath.Join(t.TempDir(), "yeni klasör")
		kod, out, errc = o.komut("dosya", "gonder", "--ajan", "hedef", "--hedef", hedefDizin+string(filepath.Separator), yerel)
		if got, _ := os.ReadFile(filepath.Join(hedefDizin, "ek.bin")); kod != 0 || !bytes.Equal(got, ek) || !strings.Contains(out, "(doğrulandı)") {
			t.Fatalf("merkezden gonder: kod=%d out=%q err=%q", kod, out, errc)
		}
		if kod, _, _ := o.komut("dosya", "gonder", "--ajan", "hedef", filepath.Join(pi, "yok.bin")); kod != 82 {
			t.Fatalf("olmayan yerel dosya 82 vermeli: %d", kod)
		}
		if kod, _, errc := o.komut("dosya", "gonder", "--ajan", "hedef", "s3://baska-kova/aktarim/x"); kod != 64 {
			t.Fatalf("baska kova reddedilmeli: %d %q", kod, errc)
		}
	})

	t.Run("temizle", func(t *testing.T) {
		eski := "aktarim/2026-11-01/00000000000000aa/eski.txt"
		f.Koy(eski, []byte("eski"), time.Now().Add(-48*time.Hour))
		f.YarimBaslat("aktarim/2026-11-01/00000000000000bb/yarim.bin", time.Now().Add(-30*time.Hour))
		f.YarimBaslat("aktarim/2026-11-29/00000000000000cc/yeni.bin", time.Now())
		kalan := len(f.Anahtarlar()) - 1
		kod, out, errc := o.komut("dosya", "temizle")
		if kod != 0 || !strings.Contains(out, "1 nesne silindi, 1 yarım yükleme iptal edildi") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		if _, ok := f.Nesne(eski); ok || len(f.Anahtarlar()) != kalan || f.YarimSayisi() != 1 {
			t.Fatalf("temizlik yanlis: %v yarim=%d", f.Anahtarlar(), f.YarimSayisi())
		}
	})

	t.Run("cevrimdisi hedef", func(t *testing.T) {
		b.durdur(t)
		o.cevrimiciBekle(b.kimlik.AjanID, false)
		onceki := f.Sayac("put")
		kod, _, errc := o.komut("dosya", "aktar", "--kaynak", "kaynak", "--hedef", "hedef", "ağustos")
		if kod != 74 || f.Sayac("put") != onceki {
			t.Fatalf("hedef cevrimdisiyken yukleme yapilmadan 74 donmeli: %d %q", kod, errc)
		}
	})
}

func TestDosyaS3Yok(t *testing.T) {
	o := yeniOrtam(t)
	o.ajanBaslat("", "S3suz")
	kod, _, errc := o.komut("dosya", "al", "--ajan", "s3suz", "rapor")
	if kod != 83 || !strings.Contains(errc, "S3 ayarı yok") {
		t.Fatalf("kod=%d err=%q", kod, errc)
	}
	// Diger ozellikler calismaya devam eder.
	if kod, out, _ := o.komut("calistir", "--kabuk", hizliKabuk(), "--", "echo", "tamam"); kod != 0 || strings.TrimSpace(out) != "tamam" {
		t.Fatalf("S3 yokken kabuk calismali: %d %q", kod, out)
	}
}
