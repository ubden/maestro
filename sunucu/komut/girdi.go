package komut

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"os/user"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"text/tabwriter"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// Asama 9 komutlari: ekran, pencereler, pencere, fare, klavye, kisayol,
// kullanim. Hepsi ajan adini ilk konumsal argumanla alir.

// Asama 9 cikis kodlari.
const (
	CikisOturumKilitli  = 87 // oturum kilitli, bagli degil ya da guvenli masaustu
	CikisYukseltilmis   = 88 // hedef pencere yukseltilmis (yonetici); girdi verilemez
	CikisKullaniciEtkin = 89 // sahibi bilgisayari kullandi; is durduruldu
	CikisPencereYok     = 90 // pencere ya da monitor bulunamadi
	CikisCokPencere     = 91 // secime birden cok pencere uydu
	CikisYasakKisayol   = 92 // Ctrl+Alt+Del, Win+L gibi uretilmeyen akor
	CikisGoruntuBuyuk   = 93 // S3 yokken goruntu satir ici sinirdan buyuk
	CikisSinirAsildi    = 94 // metin, olay, sure ya da boyut siniri
	CikisOdakDegisti    = 95 // yazarken on plan penceresi degisti
	CikisDegistirici    = 96 // gorev baslarken Ctrl/Alt/Shift/Win basili
	// CikisKorunanPencere (0.7.11): hedef Maestro'nun onay yuzeyi (masa penceresi, konsol sekmesi). 97-108 televizyonun.
	CikisKorunanPencere = 109
)

const girdiKullanim = `Ekran ve girdi (Aşama 9; Windows ajanının kullanıcı oturumunda):
  ekran <ajan> [--monitor N | --pencere | --bolge x,y,g,y] [--olcek 0.5] [--en-buyuk PX]
               [--jpeg [--kalite 85]] [--imlec] [-o DOSYA|KLASÖR/] [--ustune-yaz] [--json]
      Tek kare ekran görüntüsü alır, bu bilgisayara yazar ve yolunu verir. Yanına
      <DOSYA>.json üst verisi yazılır (fare --goruntu bununla koordinat çevirir).
      Örnek: maestro-ajan ekran "Ana PC" --olcek 0.5 -o ~/gelen/
  pencereler <ajan> [--hepsi] [--json]
      Üst düzey pencereler (tutamaç, süreç, başlık, bölge, monitör, durum) ve monitörler.
  pencere <ajan> <işlem> [--tutamac H | --baslik B | --surec S] [--x N --y N]
          [--genislik N --yukseklik N] [--monitor N] [--json]
      İşlemler: odakla, kucult, buyut, geri, kapat, tasi, boyut, monitor,
      sonraki_monitor, onceki_monitor, yasla_sol, yasla_sag, yasla_ust, yasla_alt.
      Seçici yoksa ön plandaki pencere. Örnek: pencere "Ana PC" odakla --surec notepad
  fare <ajan> <işlem> [X Y] [--goreli] [--dugme sol|sag|orta] [--sayi N]
       [--hedef X,Y] [--sure 400ms] [--dikey N] [--yatay N] [--goruntu DOSYA]
       [--kullanici iptal|bildir] [--json]
      İşlemler: tasi, tikla, cift, sag, orta, bas, birak, surukle, tekerlek.
      X Y sanal masaüstü pikselidir; --goruntu ile ekran görüntüsünün pikselidir.
      Örnek: fare "Ana PC" tikla 640 360 --goruntu ~/gelen/ekran.png
  klavye <ajan> yaz [--gecikme 10ms] [--kullanici iptal|bildir] [--takilanlari-birak] -- <metin | ->
  klavye <ajan> tus <tuş+tuş...> [--tekrar N]
      Metin hiçbir günlüğe yazılmaz ("-": standart girdiden). Tuş adları: ctrl, shift,
      alt, win, enter, esc, tab, space, up/yukari, f5, a-z, 0-9, medya_oynat_duraklat...
      Örnek: klavye "Ana PC" tus ctrl+shift+esc    klavye "Ana PC" tus win+shift+left
  kisayol <ajan> <ad> [DEĞER] [--yon sonraki|onceki] [--sessiz=true|false]
          [--metin M | --metin -] [--hedef H [--hedef-arg A]] [--json]
  kisayol --liste
      Örnek: kisayol "Ana PC" ses_ayarla 30   kisayol "Ana PC" uygulama_ac --hedef notepad
             kisayol "Ana PC" adres_ac --hedef https://www.ornek.com/   (yalnız http/https; ajan 0.7.11+)
  kullanim [--ajan A] [--n 50] [--json]
      Merkezin ekran/girdi kullanım kaydı (kim, ne zaman, hangi ajan; piksel ve metin yok).
  Ortak: --kaynak AD (istek sahibi; ortam MAESTRO_KAYNAK), --zaman-asimi SN, --oturum K
`

// kaynakVarsayilan, istegin kaynagidir: MAESTRO_KAYNAK ya da
// "maestro-ajan:<kullanici>".
func kaynakVarsayilan() string {
	if k := strings.TrimSpace(os.Getenv("MAESTRO_KAYNAK")); k != "" {
		return k
	}
	ad := os.Getenv("USER")
	if u, err := user.Current(); err == nil && u.Username != "" {
		ad = u.Username
	}
	return "maestro-ajan:" + ad
}

type girdiOrtak struct {
	*ortak
	kaynak *string
	zaman  *int
	oturum *string
	json   *bool
}

func girdiBayraklari(ad string, hataCikis io.Writer) (*flag.FlagSet, *girdiOrtak) {
	fs := bayrakKumesi(ad, hataCikis)
	g := &girdiOrtak{ortak: ortakBayraklar(fs)}
	g.kaynak = fs.String("kaynak", kaynakVarsayilan(), "istek sahibi (kullanım kaydına yazılır)")
	g.zaman = fs.Int("zaman-asimi", 0, "saniye (0: varsayılan)")
	g.oturum = fs.String("oturum", "", "servis kipinde kullanıcı adı ya da oturum kimliği (boşsa etkin konsol oturumu)")
	g.json = fs.Bool("json", false, "sonucu JSON olarak ver")
	return fs, g
}

var sayiDeseni = regexp.MustCompile(`^-[0-9]`)

// girdiAyristir, bayraklari konumsal argumanlardan ayirir ("-1500" gibi eksi
// sayilar konumsaldir) ve cozer.
func girdiAyristir(fs *flag.FlagSet, arg []string) error {
	var bayraklar, konumsal []string
	for i := 0; i < len(arg); i++ {
		a := arg[i]
		if a == "--" {
			konumsal = append(konumsal, arg[i+1:]...)
			break
		}
		if strings.HasPrefix(a, "-") && len(a) > 1 && !sayiDeseni.MatchString(a) {
			bayraklar = append(bayraklar, a)
			ad := strings.TrimLeft(a, "-")
			if !strings.Contains(ad, "=") {
				if f := fs.Lookup(ad); f != nil {
					if b, ok := f.Value.(interface{ IsBoolFlag() bool }); !ok || !b.IsBoolFlag() {
						if i+1 < len(arg) {
							i++
							bayraklar = append(bayraklar, arg[i])
						}
					}
				}
			}
			continue
		}
		konumsal = append(konumsal, a)
	}
	return ayristir(fs, append(append(bayraklar, "--"), konumsal...))
}

func noktaCoz(s string) (int, int, error) {
	p := strings.Split(strings.TrimSpace(s), ",")
	if len(p) != 2 {
		return 0, 0, fmt.Errorf("nokta X,Y biçiminde olmalı: %q", s)
	}
	x, e1 := strconv.Atoi(strings.TrimSpace(p[0]))
	y, e2 := strconv.Atoi(strings.TrimSpace(p[1]))
	if e1 != nil || e2 != nil {
		return 0, 0, fmt.Errorf("nokta X,Y tamsayı olmalı: %q", s)
	}
	return x, y, nil
}

func bolgeCoz(s string) (protokol.Dikdortgen, error) {
	p := strings.Split(strings.TrimSpace(s), ",")
	if len(p) != 4 {
		return protokol.Dikdortgen{}, fmt.Errorf("bölge x,y,genişlik,yükseklik olmalı: %q", s)
	}
	var v [4]int
	for i, x := range p {
		n, err := strconv.Atoi(strings.TrimSpace(x))
		if err != nil {
			return protokol.Dikdortgen{}, fmt.Errorf("bölge tamsayı olmalı: %q", s)
		}
		v[i] = n
	}
	if v[2] <= 0 || v[3] <= 0 {
		return protokol.Dikdortgen{}, fmt.Errorf("bölgenin genişliği ve yüksekliği sıfırdan büyük olmalı: %q", s)
	}
	return protokol.Dikdortgen{Sol: v[0], Ust: v[1], Genislik: v[2], Yukseklik: v[3]}, nil
}

// asama9Kodu, Asama 9 hata kodlarini cikis koduna cevirir (yoksa false).
func asama9Kodu(b *protokol.Bitti) (int, error, bool) {
	ileti := map[string]struct {
		kod   int
		ileti string
	}{
		protokol.HataOturumKilitli:   {CikisOturumKilitli, "oturum kilitli ya da bağlı değil (kilit ekranı / UAC); ekrana ve girdiye erişilmez"},
		protokol.HataYukseltilmis:    {CikisYukseltilmis, "hedef pencere yükseltilmiş (yönetici) bir sürecin; Windows bu girdiyi engeller"},
		protokol.HataKullaniciEtkin:  {CikisKullaniciEtkin, "sahibi bu arada fareyi ya da klavyeyi kullandı; iş durduruldu"},
		protokol.HataPencereYok:      {CikisPencereYok, "pencere bulunamadı"},
		protokol.HataMonitorYok:      {CikisPencereYok, "monitör bulunamadı"},
		protokol.HataCokPencere:      {CikisCokPencere, "seçime birden çok pencere uydu; tutamaçla seçin"},
		protokol.HataYasakKisayol:    {CikisYasakKisayol, "bu tuş birleşimi üretilemez (Ctrl+Alt+Del) ya da üretilmez (Win+L: kilitle komutu)"},
		protokol.HataGoruntuBuyuk:    {CikisGoruntuBuyuk, "görüntü satır içi sınırdan büyük ve merkezde S3 yok; --olcek ya da --jpeg deneyin"},
		protokol.HataSinirAsildi:     {CikisSinirAsildi, "sınır aşıldı"},
		protokol.HataOdakDegisti:     {CikisOdakDegisti, "yazarken ön plandaki pencere değişti; yazma durduruldu"},
		protokol.HataDegisticiBasili: {CikisDegistirici, "Ctrl/Alt/Shift/Win basılı görünüyor; takılı kaldıysa --takilanlari-birak"},
		protokol.HataKabukPenceresi:  {CikisPencereYok, "masaüstü ya da görev çubuğu bu işleme açık değil"},
		protokol.HataGirdiMesgul:     {CikisMesgul, "bu oturumda başka bir fare/klavye görevi sürüyor"},
		protokol.HataKorunanPencere:  {CikisKorunanPencere, "hedef Maestro'nun kendi onay yüzeyi (masa penceresi ya da konsol sekmesi); fare ve klavye oraya girdi vermez"},
		protokol.HataOgeYok:          {CikisOgeYok, "öge yok, değişti ya da beklenen görünmedi; ögeleri yeniden okuyun"},
		protokol.HataCokOge:          {CikisCokOge, "ada birden çok öge uydu; numarasıyla (#N) seçin"},
		protokol.HataOgeIslem:        {CikisOgeIslem, "öge etkin değil ya da bu işi desteklemiyor"},
		protokol.HataOgeParola:       {CikisOgeIslem, "parola alanına ögeyle yazılmaz; parolayı sahibi girer"},
		protokol.HataOnayGerek:       {CikisOnayGerek, "bu düğme gönderir, para harcar ya da siler: adim-onayli ile, adını yazarak (sahibine sorulur)"},
		protokol.HataUygYanitsz:      {CikisUygYanitsz, "uygulama yanıt vermedi; iş yapılmış olabilir, yinelemeden önce ögeleri okuyun"},
	}
	if v, var_ := ileti[b.Hata]; var_ {
		return 0, hataYap(v.kod, "%s", v.ileti), true
	}
	return 0, nil, false
}

// girdiSonu, bitti cercevesini cikis koduna cevirir.
func girdiSonu(b *protokol.Bitti) (int, error) {
	if b.Hata == "" && b.Kod == 0 {
		return 0, nil
	}
	if k, err, var_ := asama9Kodu(b); var_ {
		return k, err
	}
	if b.Hata == protokol.HataDesteklenmiyor {
		return 0, hataYap(CikisDesteklenmiyor, "ajan bu görevi desteklemiyor (eski sürüm, Linux ya da oturum parçası yok)")
	}
	return bittiKodu(b)
}

// gorevCalistir, Asama 9 gorevini akisli yurutur; err akisini hataCikis'a yazar.
func (g *girdiOrtak) gorevCalistir(ajan, tur string, arg any, hataCikis io.Writer) (*protokol.Bitti, error) {
	ist, err := g.istemci()
	if err != nil {
		return nil, err
	}
	ham, err := json.Marshal(arg)
	if err != nil {
		return nil, hataYap(CikisGenel, "argüman hazırlanamadı: %v", err)
	}
	return ist.akisliGorev(protokol.GorevIstegi{Ajan: ajan, Tur: tur, Arg: ham, ZamanAsimiSn: *g.zaman, Kaynak: *g.kaynak}, func(c *protokol.Cikti) {
		io.WriteString(hataCikis, c.Veri)
	})
}

func jsonCikti(w io.Writer, v any) { jsonYazdir(w, v) }

// --- ekran ---

type ekranSecenek struct {
	ajan      string
	arg       protokol.EkranArg
	cikti     string // mutlak yol (dosya ya da / ile biten klasor)
	ustuneYaz bool
}

func ekranCoz(fs *flag.FlagSet, arg []string) (*ekranSecenek, error) {
	monitor := fs.Int("monitor", 0, "monitör numarası (1'den, soldan sağa)")
	pencere := fs.Bool("pencere", false, "yalnız ön plandaki pencere")
	bolge := fs.String("bolge", "", "x,y,genişlik,yükseklik (sanal masaüstü pikseli)")
	olcek := fs.Float64("olcek", 0, "0-1 arası küçültme (0: 1)")
	enBuyuk := fs.Int("en-buyuk", 0, "uzun kenar en çok bu kadar piksel")
	jpg := fs.Bool("jpeg", false, "PNG yerine JPEG")
	kalite := fs.Int("kalite", 0, "JPEG kalitesi 1-100 (0: 85)")
	imlec := fs.Bool("imlec", false, "imleci görüntüye çiz")
	cikti := fs.String("o", "", "çıktı dosyası ya da klasörü (/ ile biten; boşsa bu klasör)")
	ustune := fs.Bool("ustune-yaz", false, "aynı adlı dosyanın üzerine yaz")
	if err := girdiAyristir(fs, arg); err != nil {
		return nil, err
	}
	if fs.NArg() != 1 {
		return nil, hataYap(CikisKullanim, "kullanım: ekran <ajan> [--monitor N|--pencere|--bolge x,y,g,y] [--olcek 0.5] -o DOSYA")
	}
	s := &ekranSecenek{ajan: fs.Arg(0), ustuneYaz: *ustune}
	secim := 0
	if *monitor > 0 {
		s.arg.Alan, s.arg.Monitor = protokol.AlanMonitor, *monitor
		secim++
	}
	if *pencere {
		s.arg.Alan = protokol.AlanPencere
		secim++
	}
	if *bolge != "" {
		b, err := bolgeCoz(*bolge)
		if err != nil {
			return nil, hataYap(CikisKullanim, "%v", err)
		}
		s.arg.Alan, s.arg.Bolge = protokol.AlanBolge, &b
		secim++
	}
	if secim > 1 {
		return nil, hataYap(CikisKullanim, "--monitor, --pencere ve --bolge birlikte verilemez")
	}
	if *olcek < 0 || *olcek > 1 {
		return nil, hataYap(CikisKullanim, "--olcek 0 ile 1 arasında olmalı")
	}
	s.arg.Olcek, s.arg.EnBuyuk, s.arg.Imlec, s.arg.Kalite = *olcek, *enBuyuk, *imlec, *kalite
	if *jpg {
		s.arg.Bicim = protokol.BicimJPEG
	} else if *kalite != 0 {
		return nil, hataYap(CikisKullanim, "--kalite yalnız --jpeg ile")
	}
	hedef := *cikti
	if hedef == "" {
		hedef = "." + string(filepath.Separator)
	}
	ayiracla := strings.HasSuffix(hedef, "/") || strings.HasSuffix(hedef, string(filepath.Separator))
	mutlak, err := filepath.Abs(hedef)
	if err != nil {
		return nil, hataYap(CikisKullanim, "yol çözülemedi: %v", err)
	}
	if ayiracla {
		mutlak += string(filepath.Separator)
	}
	s.cikti = mutlak
	return s, nil
}

func ekranKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("ekran", hataCikis)
	s, err := ekranCoz(fs, arg)
	if err != nil {
		return 0, err
	}
	s.arg.Oturum = *g.oturum
	ist, err := g.istemci()
	if err != nil {
		return 0, err
	}
	istek := protokol.EkranIstegi{Ajan: s.ajan, Arg: s.arg, Yol: s.cikti, UstuneYaz: s.ustuneYaz, Kaynak: *g.kaynak, ZamanAsimiSn: *g.zaman}
	b, err := ist.akisliIslem("/yerel/ekran", istek, ciktiYazici(hataCikis, hataCikis))
	var h *hata
	if errors.As(err, &h) && strings.Contains(h.ileti, "HTTP 404") {
		// Eski merkez: /yerel/ekran yok. Gorev satir ici istenir, dosyayi
		// bu komut yazar.
		fmt.Fprintln(hataCikis, "[ekran] merkez /yerel/ekran ucunu bilmiyor (eski sürüm); görüntü satır içi isteniyor")
		b, err = ekranEskiMerkez(g, s, hataCikis)
	}
	if err != nil {
		return 0, err
	}
	var sonuc protokol.EkranSonuc
	_ = json.Unmarshal(b.Sonuc, &sonuc)
	if b.Hata != "" || b.Kod != 0 {
		return girdiSonu(b)
	}
	if sonuc.Yol != "" {
		ekranUstVeriYaz(sonuc)
	}
	if *g.json {
		jsonCikti(cikis, sonuc)
		return 0, nil
	}
	ekranYaz(cikis, sonuc)
	return 0, nil
}

// ekranEskiMerkez, eski merkezde ekran goruntusunu /yerel/gorev ile satir
// ici ister ve dosyayi kendisi yazar.
func ekranEskiMerkez(g *girdiOrtak, s *ekranSecenek, hataCikis io.Writer) (*protokol.Bitti, error) {
	a := s.arg
	a.SatirIciSiniri = protokol.EnCokSatirIciSiniri
	b, err := g.gorevCalistir(s.ajan, protokol.TurEkranGoruntusu, a, hataCikis)
	if err != nil || b.Hata != "" || b.Kod != 0 {
		return b, err
	}
	var sonuc protokol.EkranSonuc
	if err := json.Unmarshal(b.Sonuc, &sonuc); err != nil || !sonuc.SatirIci {
		return nil, hataYap(CikisGenel, "ajanın yanıtı anlaşılamadı")
	}
	veri, err := base64.StdEncoding.DecodeString(sonuc.Veri)
	if err != nil || int64(len(veri)) != sonuc.Boyut || ozetHex(veri) != sonuc.Sha256 {
		return nil, hataYap(CikisGorevHatasi, "görüntünün özeti tutmadı")
	}
	ad := "ekran-" + time.Now().Format("20060102-150405") + map[bool]string{true: ".jpg", false: ".png"}[sonuc.Bicim == protokol.BicimJPEG]
	dizin, dosya := filepath.Dir(s.cikti), filepath.Base(s.cikti)
	if b, err := os.Stat(s.cikti); strings.HasSuffix(s.cikti, string(filepath.Separator)) || (err == nil && b.IsDir()) {
		dizin, dosya = filepath.Clean(s.cikti), ad
	}
	if !s.ustuneYaz {
		dosya = aktarim.BosAdBul(dizin, dosya, func(y string) bool { _, err := os.Stat(y); return err == nil })
	}
	yol := filepath.Join(dizin, dosya)
	if err := os.WriteFile(yol, veri, 0o600); err != nil {
		return nil, hataYap(CikisGorevHatasi, "görüntü yazılamadı: %v", err)
	}
	sonuc.Veri, sonuc.Yol = "", yol
	ham, _ := json.Marshal(sonuc)
	b.Sonuc = ham
	return b, nil
}

func ozetHex(b []byte) string {
	t := sha256.Sum256(b)
	return hex.EncodeToString(t[:])
}

// ekranUstVeriYaz, goruntunun yanina <yol>.json yazar (fare --goruntu).
func ekranUstVeriYaz(s protokol.EkranSonuc) {
	s.Veri = ""
	ham, err := json.MarshalIndent(s, "", "  ")
	if err != nil {
		return
	}
	_ = os.WriteFile(s.Yol+".json", append(ham, '\n'), 0o600)
}

func ekranYaz(w io.Writer, s protokol.EkranSonuc) {
	fmt.Fprintf(w, "Ekran görüntüsü: %s\n", s.Yol)
	if s.Yol == "" && s.Nesne != nil {
		fmt.Fprintf(w, "  S3: %s (24 saat sonra silinir)\n", s.Nesne.Ref)
	}
	fmt.Fprintf(w, "  Görüntü: %dx%d %s, %s, SHA-256 %s\n", s.Genislik, s.Yukseklik, strings.ToUpper(s.Bicim), aktarim.BoyutYaz(s.Boyut), s.Sha256)
	fmt.Fprintf(w, "  Bölge (sanal masaüstü px): %v, ölçek %.4f\n", s.Bolge, s.Olcek)
	if s.Genislik > 0 && s.Yukseklik > 0 {
		fmt.Fprintf(w, "  Koordinat: x_sanal = %d + floor((x+0.5) × %d / %d), y_sanal = %d + floor((y+0.5) × %d / %d)  (ya da fare --goruntu %s)\n",
			s.Bolge.Sol, s.Bolge.Genislik, s.Genislik, s.Bolge.Ust, s.Bolge.Yukseklik, s.Yukseklik, s.Yol)
	}
	var m []string
	for _, x := range s.Monitorler {
		b := ""
		if x.Birincil {
			b = " birincil"
		}
		m = append(m, fmt.Sprintf("%d: %v %%%d%s", x.No, x.Bolge, int(x.Olcek*100+0.5), b))
	}
	fmt.Fprintf(w, "  Monitörler: %s\n", strings.Join(m, " · "))
	if s.OnPlan != nil {
		fmt.Fprintf(w, "  Ön plan: %q (%s, %s)\n", s.OnPlan.Baslik, s.OnPlan.Surec, s.OnPlan.Tutamac)
	}
	if s.Imlec != nil {
		fmt.Fprintf(w, "  İmleç: (%d,%d)\n", s.Imlec.X, s.Imlec.Y)
	}
	fmt.Fprintf(w, "  Süre: %d ms\n", s.SureMs)
}

// --- pencereler ---

func pencerelerKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("pencereler", hataCikis)
	hepsi := fs.Bool("hepsi", false, "uygulama penceresi olmayan görünür pencereleri de ver")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	if fs.NArg() != 1 {
		return 0, hataYap(CikisKullanim, "kullanım: pencereler <ajan> [--hepsi] [--json]")
	}
	b, err := g.gorevCalistir(fs.Arg(0), protokol.TurPencereler, protokol.PencerelerArg{Hepsi: *hepsi, Oturum: *g.oturum}, hataCikis)
	if err != nil {
		return 0, err
	}
	if b.Hata != "" || b.Kod != 0 {
		return girdiSonu(b)
	}
	var s protokol.PencerelerSonuc
	if err := json.Unmarshal(b.Sonuc, &s); err != nil {
		return 0, hataYap(CikisGenel, "ajanın yanıtı anlaşılamadı: %v", err)
	}
	if *g.json {
		jsonCikti(cikis, s)
		return 0, nil
	}
	tw := tabwriter.NewWriter(cikis, 0, 4, 2, ' ', 0)
	fmt.Fprintln(tw, "TUTAMAÇ\tSÜREÇ\tBAŞLIK\tBÖLGE\tMON\tDURUM")
	for _, p := range s.Pencereler {
		fmt.Fprintf(tw, "%s\t%s\t%s\t%v\t%d\t%s\n", p.Tutamac, p.Surec, kisaBaslik(p.Baslik), p.Bolge, p.Monitor, pencereDurumu(p))
	}
	_ = tw.Flush()
	for _, m := range s.Monitorler {
		fmt.Fprintf(cikis, "Monitör %d: %v (çalışma %v) %%%d%s\n", m.No, m.Bolge, m.Calisma, int(m.Olcek*100+0.5), map[bool]string{true: " birincil", false: ""}[m.Birincil])
	}
	return 0, nil
}

func kisaBaslik(s string) string {
	if r := []rune(s); len(r) > 60 {
		return string(r[:59]) + "…"
	}
	return s
}

func pencereDurumu(p protokol.PencereBilgisi) string {
	var d []string
	if p.OnPlan {
		d = append(d, "ön plan")
	}
	if p.Kucultulmus {
		d = append(d, "küçük")
	}
	if p.Buyutulmus {
		d = append(d, "büyük")
	}
	if p.Yukseltilmis {
		d = append(d, "yönetici")
	}
	if !p.Uygulama {
		d = append(d, "uygulama değil")
	}
	return strings.Join(d, ", ")
}

// --- pencere ---

func pencereCoz(fs *flag.FlagSet, arg []string) (string, protokol.PencereArg, error) {
	var a protokol.PencereArg
	fs.StringVar(&a.Tutamac, "tutamac", "", "pencere tutamacı (0x...)")
	fs.StringVar(&a.Baslik, "baslik", "", "başlıkta geçen (* ? joker)")
	fs.StringVar(&a.Surec, "surec", "", "süreç adı (notepad ya da notepad.exe)")
	x := fs.String("x", "", "taşı: sol kenar (sanal px)")
	y := fs.String("y", "", "taşı: üst kenar (sanal px)")
	fs.IntVar(&a.Genislik, "genislik", 0, "genişlik (px)")
	fs.IntVar(&a.Yukseklik, "yukseklik", 0, "yükseklik (px)")
	fs.IntVar(&a.Monitor, "monitor", 0, "monitor işlemi için hedef monitör")
	if err := girdiAyristir(fs, arg); err != nil {
		return "", a, err
	}
	if fs.NArg() != 2 {
		return "", a, hataYap(CikisKullanim, "kullanım: pencere <ajan> <işlem> [--tutamac H|--baslik B|--surec S] (işlemler: %s)", strings.Join(protokol.PencereIslemleri, ", "))
	}
	a.Islem = fs.Arg(1)
	gecerli := false
	for _, i := range protokol.PencereIslemleri {
		gecerli = gecerli || i == a.Islem
	}
	if !gecerli {
		return "", a, hataYap(CikisKullanim, "bilinmeyen işlem: %s (%s)", a.Islem, strings.Join(protokol.PencereIslemleri, ", "))
	}
	for _, d := range []struct {
		s string
		p **int
	}{{*x, &a.X}, {*y, &a.Y}} {
		if d.s == "" {
			continue
		}
		v, err := strconv.Atoi(d.s)
		if err != nil {
			return "", a, hataYap(CikisKullanim, "--x/--y tamsayı olmalı: %q", d.s)
		}
		*d.p = &v
	}
	if a.Islem == protokol.PencereTasi && (a.X == nil || a.Y == nil) {
		return "", a, hataYap(CikisKullanim, "tasi için --x ve --y gerekir")
	}
	if a.Islem == protokol.PencereBoyut && (a.Genislik <= 0 || a.Yukseklik <= 0) {
		return "", a, hataYap(CikisKullanim, "boyut için --genislik ve --yukseklik gerekir")
	}
	if a.Islem == protokol.PencereMonitor && a.Monitor <= 0 {
		return "", a, hataYap(CikisKullanim, "monitor için --monitor N gerekir")
	}
	return fs.Arg(0), a, nil
}

func pencereKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("pencere", hataCikis)
	ajan, a, err := pencereCoz(fs, arg)
	if err != nil {
		return 0, err
	}
	a.Oturum = *g.oturum
	b, err := g.gorevCalistir(ajan, protokol.TurPencere, a, hataCikis)
	if err != nil {
		return 0, err
	}
	var s protokol.PencereSonuc
	_ = json.Unmarshal(b.Sonuc, &s)
	if b.Hata == protokol.HataCokPencere && len(s.Adaylar) > 0 {
		fmt.Fprintln(hataCikis, "Adaylar:")
		for _, p := range s.Adaylar {
			fmt.Fprintf(hataCikis, "  %s  %s  %q\n", p.Tutamac, p.Surec, p.Baslik)
		}
	}
	if b.Hata != "" || b.Kod != 0 {
		return girdiSonu(b)
	}
	if *g.json {
		jsonCikti(cikis, s)
		return 0, nil
	}
	fmt.Fprintf(cikis, "Pencere: %s (%s)\n", a.Islem, s.Yontem)
	if s.Pencere != nil {
		fmt.Fprintf(cikis, "  %q (%s, %s) bölge %v, monitör %d %s\n", s.Pencere.Baslik, s.Pencere.Surec, s.Pencere.Tutamac, s.Pencere.Bolge, s.Pencere.Monitor, pencereDurumu(*s.Pencere))
	}
	if s.OnPlan != nil {
		fmt.Fprintf(cikis, "  Ön plan: %q (%s)\n", s.OnPlan.Baslik, s.OnPlan.Surec)
	}
	if s.Not != "" {
		fmt.Fprintf(cikis, "  Not: %s\n", s.Not)
	}
	return 0, nil
}

// --- fare ---

type fareSecenek struct {
	ajan    string
	arg     protokol.FareArg
	goruntu string
}

// goruntuUstVerisi, ekran komutunun yazdigi <goruntu>.json'u okur.
func goruntuUstVerisi(yol string) (protokol.EkranSonuc, error) {
	var s protokol.EkranSonuc
	aday := []string{yol}
	if !strings.HasSuffix(yol, ".json") {
		aday = append([]string{yol + ".json"}, aday...)
	}
	var son error
	for _, y := range aday {
		ham, err := os.ReadFile(y)
		if err != nil {
			son = err
			continue
		}
		if err := json.Unmarshal(ham, &s); err != nil || s.Genislik <= 0 || s.Bolge.Bos() {
			son = fmt.Errorf("%s ekran üst verisi değil", y)
			continue
		}
		return s, nil
	}
	return s, son
}

func fareCoz(fs *flag.FlagSet, arg []string) (*fareSecenek, error) {
	s := &fareSecenek{}
	a := &s.arg
	fs.StringVar(&a.Dugme, "dugme", "", "sol, sag ya da orta")
	fs.IntVar(&a.Sayi, "sayi", 0, "tık sayısı (1-3)")
	fs.BoolVar(&a.Goreli, "goreli", false, "X Y imlece göre fark")
	hedef := fs.String("hedef", "", "sürükle: bitiş X,Y")
	sure := fs.Duration("sure", 0, "taşıma/sürükleme süresi (örnek 400ms)")
	fs.IntVar(&a.Dikey, "dikey", 0, "tekerlek: dikey çentik (artı yukarı)")
	fs.IntVar(&a.Yatay, "yatay", 0, "tekerlek: yatay çentik (artı sağa)")
	fs.StringVar(&a.KullaniciGirdisi, "kullanici", "", "sahibi kullanırsa: iptal ya da bildir")
	fs.StringVar(&s.goruntu, "goruntu", "", "X Y bu ekran görüntüsünün pikseli (yanındaki .json üst verisiyle çevrilir)")
	if err := girdiAyristir(fs, arg); err != nil {
		return nil, err
	}
	if fs.NArg() != 2 && fs.NArg() != 4 {
		return nil, hataYap(CikisKullanim, "kullanım: fare <ajan> <işlem> [X Y] (işlemler: %s)", strings.Join(protokol.FareIslemleri, ", "))
	}
	s.ajan, a.Islem = fs.Arg(0), fs.Arg(1)
	gecerli := false
	for _, i := range protokol.FareIslemleri {
		gecerli = gecerli || i == a.Islem
	}
	if !gecerli {
		return nil, hataYap(CikisKullanim, "bilinmeyen fare işlemi: %s (%s)", a.Islem, strings.Join(protokol.FareIslemleri, ", "))
	}
	if fs.NArg() == 4 {
		x, e1 := strconv.Atoi(fs.Arg(2))
		y, e2 := strconv.Atoi(fs.Arg(3))
		if e1 != nil || e2 != nil {
			return nil, hataYap(CikisKullanim, "X Y tamsayı olmalı")
		}
		a.X, a.Y = &x, &y
	}
	if *hedef != "" {
		x, y, err := noktaCoz(*hedef)
		if err != nil {
			return nil, hataYap(CikisKullanim, "--hedef: %v", err)
		}
		a.HedefX, a.HedefY = &x, &y
	}
	if *sure < 0 {
		return nil, hataYap(CikisKullanim, "--sure eksi olamaz")
	}
	a.SureMs = int(sure.Milliseconds())
	if a.Islem == protokol.FareSurukle && a.HedefX == nil {
		return nil, hataYap(CikisKullanim, "surukle için --hedef X,Y gerekir")
	}
	if a.Islem == protokol.FareTasi && a.X == nil {
		return nil, hataYap(CikisKullanim, "tasi için X Y gerekir")
	}
	if a.Islem == protokol.FareTekerlek && a.Dikey == 0 && a.Yatay == 0 {
		return nil, hataYap(CikisKullanim, "tekerlek için --dikey ya da --yatay gerekir")
	}
	if s.goruntu != "" {
		if a.Goreli {
			return nil, hataYap(CikisKullanim, "--goruntu ile --goreli birlikte verilemez")
		}
		ust, err := goruntuUstVerisi(s.goruntu)
		if err != nil {
			return nil, hataYap(CikisDosyaYok, "ekran görüntüsünün üst verisi okunamadı (%s.json): %v", s.goruntu, err)
		}
		if a.X != nil {
			n := ust.GoruntudenSanala(*a.X, *a.Y)
			a.X, a.Y = &n.X, &n.Y
		}
		if a.HedefX != nil {
			n := ust.GoruntudenSanala(*a.HedefX, *a.HedefY)
			a.HedefX, a.HedefY = &n.X, &n.Y
		}
	}
	return s, nil
}

func fareKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("fare", hataCikis)
	s, err := fareCoz(fs, arg)
	if err != nil {
		return 0, err
	}
	s.arg.Oturum = *g.oturum
	b, err := g.gorevCalistir(s.ajan, protokol.TurFare, s.arg, hataCikis)
	if err != nil {
		return 0, err
	}
	var sonuc protokol.FareSonuc
	_ = json.Unmarshal(b.Sonuc, &sonuc)
	if b.Hata != "" || b.Kod != 0 {
		kullaniciYaz(hataCikis, sonuc.Kullanici)
		return girdiSonu(b)
	}
	if *g.json {
		jsonCikti(cikis, sonuc)
		return 0, nil
	}
	fmt.Fprintf(cikis, "Fare: %s, imleç (%d,%d), %d olay\n", sonuc.Islem, sonuc.Konum.X, sonuc.Konum.Y, sonuc.OlaySayisi)
	if sonuc.Pencere != nil {
		fmt.Fprintf(cikis, "  Pencere: %q (%s)\n", sonuc.Pencere.Baslik, sonuc.Pencere.Surec)
	}
	kullaniciYaz(cikis, sonuc.Kullanici)
	if sonuc.Not != "" {
		fmt.Fprintf(cikis, "  Not: %s\n", sonuc.Not)
	}
	return 0, nil
}

func kullaniciYaz(w io.Writer, k *protokol.KullaniciEtkinligi) {
	if !k.Var() {
		return
	}
	var ne []string
	if k.Fare {
		ne = append(ne, "fare")
	}
	if k.Klavye {
		ne = append(ne, "klavye")
	}
	fmt.Fprintf(w, "  Sahibi bu sırada kullandı: %s (%d ms sonra)\n", strings.Join(ne, ", "), k.IlkMs)
}

// --- klavye ---

const enCokStdin = 64 << 10

func klavyeCoz(fs *flag.FlagSet, arg []string, stdin io.Reader) (string, protokol.KlavyeArg, error) {
	var a protokol.KlavyeArg
	gecikme := fs.Duration("gecikme", 0, "yaz: karakter arası bekleme (en çok 200ms)")
	fs.IntVar(&a.Tekrar, "tekrar", 0, "tus: akor kaç kez (1-50)")
	fs.StringVar(&a.KullaniciGirdisi, "kullanici", "", "sahibi kullanırsa: iptal ya da bildir")
	fs.BoolVar(&a.TakilanlariBirak, "takilanlari-birak", false, "basılı görünen Ctrl/Alt/Shift/Win'i önce bırak")
	if err := girdiAyristir(fs, arg); err != nil {
		return "", a, err
	}
	if fs.NArg() < 3 {
		return "", a, hataYap(CikisKullanim, "kullanım: klavye <ajan> yaz -- <metin | ->  ya da  klavye <ajan> tus <tuş+tuş>")
	}
	a.Islem = fs.Arg(1)
	switch a.Islem {
	case protokol.KlavyeYaz:
		metin := strings.Join(fs.Args()[2:], " ")
		if metin == "-" {
			ham, err := io.ReadAll(io.LimitReader(stdin, enCokStdin+1))
			if err != nil || len(ham) > enCokStdin {
				return "", a, hataYap(CikisKullanim, "standart girdi okunamadı ya da 64 KiB'tan uzun")
			}
			metin = strings.TrimSuffix(strings.TrimSuffix(string(ham), "\n"), "\r")
		}
		a.Metin = metin
		if *gecikme < 0 || *gecikme > 200*time.Millisecond {
			return "", a, hataYap(CikisKullanim, "--gecikme 0-200ms olmalı")
		}
		a.GecikmeMs = int(gecikme.Milliseconds())
	case protokol.KlavyeTus:
		a.Tuslar = fs.Args()[2:]
	default:
		return "", a, hataYap(CikisKullanim, "klavye işlemi yaz ya da tus olmalı: %s", a.Islem)
	}
	return fs.Arg(0), a, nil
}

func klavyeKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("klavye", hataCikis)
	ajan, a, err := klavyeCoz(fs, arg, os.Stdin)
	if err != nil {
		return 0, err
	}
	a.Oturum = *g.oturum
	b, err := g.gorevCalistir(ajan, protokol.TurKlavye, a, hataCikis)
	if err != nil {
		return 0, err
	}
	var s protokol.KlavyeSonuc
	_ = json.Unmarshal(b.Sonuc, &s)
	if b.Hata != "" || b.Kod != 0 {
		if a.Islem == protokol.KlavyeYaz && s.Karakter > 0 {
			fmt.Fprintf(hataCikis, "  %d karakter yazılmıştı.\n", s.Karakter)
		}
		kullaniciYaz(hataCikis, s.Kullanici)
		return girdiSonu(b)
	}
	if *g.json {
		jsonCikti(cikis, s)
		return 0, nil
	}
	if a.Islem == protokol.KlavyeYaz {
		fmt.Fprintf(cikis, "Yazıldı: %d karakter (%d tuş olayı, %d ms)\n", s.Karakter, s.OlaySayisi, s.SureMs)
	} else {
		fmt.Fprintf(cikis, "Tuş: %s (%d olay)\n", strings.Join(s.Tuslar, "+"), s.OlaySayisi)
	}
	if s.Pencere != nil {
		fmt.Fprintf(cikis, "  Pencere: %q (%s)\n", s.Pencere.Baslik, s.Pencere.Surec)
	}
	if len(s.Birakilan) > 0 {
		fmt.Fprintf(cikis, "  Önce bırakılan: %s\n", strings.Join(s.Birakilan, ", "))
	}
	kullaniciYaz(cikis, s.Kullanici)
	return 0, nil
}

// --- kisayol ---

func kisayolCoz(fs *flag.FlagSet, arg []string, stdin io.Reader) (string, protokol.KisayolArg, bool, error) {
	var a protokol.KisayolArg
	liste := fs.Bool("liste", false, "kısayol adlarını yaz")
	fs.StringVar(&a.Yon, "yon", "", "uygulama_degistir: sonraki ya da onceki")
	sessiz := fs.String("sessiz", "", "ses_sessiz: true/false (boşsa tersine çevirir)")
	metin := fs.String("metin", "", "pano_yaz metni (\"-\": standart girdi)")
	fs.StringVar(&a.Hedef, "hedef", "", "uygulama_ac: program adı, yolu ya da adres")
	fs.StringVar(&a.HedefArg, "hedef-arg", "", "uygulama_ac: argümanlar")
	if err := girdiAyristir(fs, arg); err != nil {
		return "", a, false, err
	}
	if *liste {
		return "", a, true, nil
	}
	if fs.NArg() < 2 || fs.NArg() > 3 {
		return "", a, false, hataYap(CikisKullanim, "kullanım: kisayol <ajan> <ad> [DEĞER] (adlar: kisayol --liste)")
	}
	a.Ad = fs.Arg(1)
	gecerli := false
	for _, ad := range protokol.KisayolAdlari {
		gecerli = gecerli || ad == a.Ad
	}
	if !gecerli {
		return "", a, false, hataYap(CikisKullanim, "bilinmeyen kısayol: %s (kisayol --liste)", a.Ad)
	}
	if fs.NArg() == 3 {
		v, err := strconv.Atoi(fs.Arg(2))
		if err != nil {
			return "", a, false, hataYap(CikisKullanim, "değer tamsayı olmalı: %q", fs.Arg(2))
		}
		a.Deger = &v
	}
	if *sessiz != "" {
		v, err := strconv.ParseBool(*sessiz)
		if err != nil {
			return "", a, false, hataYap(CikisKullanim, "--sessiz true ya da false olmalı")
		}
		a.Sessiz = &v
	}
	if *metin == "-" {
		ham, err := io.ReadAll(io.LimitReader(stdin, protokol.EnCokPano+1))
		if err != nil || len(ham) > protokol.EnCokPano {
			return "", a, false, hataYap(CikisKullanim, "standart girdi okunamadı ya da 64 KiB'tan uzun")
		}
		*metin = string(ham)
	}
	a.Metin = *metin
	if a.Ad == protokol.KisayolSesAyarla && a.Deger == nil {
		return "", a, false, hataYap(CikisKullanim, "ses_ayarla için 0-100 değer gerekir (örnek: kisayol \"Ana PC\" ses_ayarla 30)")
	}
	if a.Ad == protokol.KisayolUygulamaAc && strings.TrimSpace(a.Hedef) == "" {
		return "", a, false, hataYap(CikisKullanim, "uygulama_ac için --hedef gerekir")
	}
	if a.Ad == protokol.KisayolAdresAc { // 0.7.11: yalniz http/https adres, arguman yok (ajan da denetler)
		if err := protokol.AdresDenetle(a.Hedef); err != nil {
			return "", a, false, hataYap(CikisKullanim, "adres_ac --hedef <http/https adres>: %v", err)
		}
		if a.HedefArg != "" || a.Deger != nil || a.Metin != "" {
			return "", a, false, hataYap(CikisKullanim, "adres_ac yalnız --hedef alır")
		}
	}
	if a.Ad == protokol.KisayolPanoYaz && a.Metin == "" {
		return "", a, false, hataYap(CikisKullanim, "pano_yaz için --metin gerekir")
	}
	return fs.Arg(0), a, false, nil
}

func kisayolKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("kisayol", hataCikis)
	ajan, a, liste, err := kisayolCoz(fs, arg, os.Stdin)
	if err != nil {
		return 0, err
	}
	if liste {
		for _, ad := range protokol.KisayolAdlari {
			fmt.Fprintln(cikis, ad)
		}
		return 0, nil
	}
	a.Oturum = *g.oturum
	b, err := g.gorevCalistir(ajan, protokol.TurKisayol, a, hataCikis)
	if err != nil {
		return 0, err
	}
	var s protokol.KisayolSonuc
	_ = json.Unmarshal(b.Sonuc, &s)
	if b.Hata != "" || b.Kod != 0 {
		return girdiSonu(b)
	}
	if *g.json {
		jsonCikti(cikis, s)
		return 0, nil
	}
	fmt.Fprintf(cikis, "Kısayol: %s (%s)\n", s.Ad, s.Yontem)
	if s.Ses != nil {
		fmt.Fprintf(cikis, "  Ses: %d%s\n", s.Ses.Seviye, map[bool]string{true: " (sessiz)", false: ""}[s.Ses.Sessiz])
	}
	if s.Parlaklik != nil {
		fmt.Fprintf(cikis, "  Parlaklık: %d\n", *s.Parlaklik)
	}
	if s.Pano != nil {
		fmt.Fprintf(cikis, "  Pano (%d karakter):\n%s\n", s.Uzunluk, *s.Pano)
	} else if s.Ad == protokol.KisayolPanoYaz {
		fmt.Fprintf(cikis, "  Panoya %d karakter yazıldı.\n", s.Uzunluk)
	}
	if s.PID != 0 {
		fmt.Fprintf(cikis, "  Süreç: %d\n", s.PID)
	}
	if s.OnPlan != nil {
		fmt.Fprintf(cikis, "  Ön plan: %q (%s)\n", s.OnPlan.Baslik, s.OnPlan.Surec)
	}
	if s.Not != "" {
		fmt.Fprintf(cikis, "  Not: %s\n", s.Not)
	}
	return 0, nil
}

// --- kullanim ---

func kullanimKomut(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("kullanim", hataCikis)
	o := ortakBayraklar(fs)
	ajan := fs.String("ajan", "", "yalnız bu ajan")
	n := fs.Int("n", 50, "son kaç kayıt (en çok 500)")
	hamJSON := fs.Bool("json", false, "JSON olarak ver")
	if err := ayristir(fs, arg); err != nil {
		return err
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	q := url.Values{"n": {strconv.Itoa(*n)}}
	if *ajan != "" {
		q.Set("ajan", *ajan)
	}
	yanit, err := ist.istek(context.Background(), http.MethodGet, "/yerel/kullanim?"+q.Encode(), nil)
	if err != nil {
		return err
	}
	var l []protokol.KullanimKaydi
	if err := jsonOku(yanit, &l); err != nil {
		return err
	}
	if *hamJSON {
		jsonCikti(cikis, l)
		return nil
	}
	if len(l) == 0 {
		fmt.Fprintln(cikis, "Kullanım kaydı boş.")
		return nil
	}
	tw := tabwriter.NewWriter(cikis, 0, 4, 2, ' ', 0)
	fmt.Fprintln(tw, "ZAMAN\tOLAY\tAJAN\tTÜR\tÖZET\tİSTEYEN\tSONUÇ")
	for _, k := range l {
		sonuc := ""
		if k.Kod != nil {
			sonuc = "tamam"
			if k.Hata != "" {
				sonuc = k.Hata
			} else if *k.Kod != 0 {
				sonuc = fmt.Sprintf("kod %d", *k.Kod)
			}
		}
		fmt.Fprintf(tw, "%s\t%s\t%s\t%s\t%s\t%s\t%s\n", k.Zaman.Local().Format("2006-01-02 15:04:05"), k.Olay, k.AjanAd, k.Tur, k.Ozet, k.Kaynak, sonuc)
	}
	return tw.Flush()
}
