package komut

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// Gostererek ogretme: tarayici-kayit ve tarayici-tekrar. Kayit ve sahibinin
// Chrome'undaki tekrar yalniz ajanin ogretme izni aciksa calisir (merkez
// zorlar; --ayri tekrar izin istemez); kayit kodu merkezin gorev kaydina girmez, ajanda dosyada kalir
// ve Pi onu "dosya al" ile alir (maestro-ogren).

// ciftListesi, tekrarlanabilir ad=deger bayragidir.
type ciftListesi map[string]string

func (c ciftListesi) String() string { return "" }

func (c ciftListesi) Set(s string) error {
	ad, deger, var_ := strings.Cut(s, "=")
	ad = strings.TrimSpace(ad)
	if !var_ || ad == "" {
		return fmt.Errorf("ad=değer biçiminde olmalı: %q", s)
	}
	if _, cift := c[ad]; cift {
		return fmt.Errorf("aynı ad iki kez: %s", ad)
	}
	c[ad] = deger
	return nil
}

// tarayiciSonu, tarayici gorevinin hata kodunu cikis koduna cevirir.
func tarayiciSonu(b *protokol.Bitti, s *protokol.TarayiciSonuc) (int, error) {
	if b.Hata == "" && b.Kod == 0 {
		return 0, nil
	}
	ayrinti := ""
	if s != nil && s.Hata != "" {
		ayrinti = ": " + s.Hata
	}
	switch b.Hata {
	case protokol.HataAracYok:
		return 0, hataYap(CikisAracYok, "ajanda playwright-cli bulunamadı (npm install -g @playwright/cli@0.1.25)%s", ayrinti)
	case protokol.HataEklentiYok:
		return 0, hataYap(CikisAracYok, "Chrome'da Playwright Extension kurulu değil; sahibi kurar: %s", protokol.PlaywrightEklentiAdresi)
	case protokol.HataKayitSuruyor:
		return 0, hataYap(CikisKayitDurumu, "bu ajanda bir kayıt zaten sürüyor (önce bitir ya da iptal)%s", ayrinti)
	case protokol.HataKayitYok:
		return 0, hataYap(CikisKayitDurumu, "süren kayıt yok%s", ayrinti)
	case protokol.HataBaglanamadi:
		return 0, hataYap(CikisBaglanamadi, "tarayıcıya bağlanılamadı (eklentinin bağlantı sayfası onaylanmadı ya da süre doldu)%s", ayrinti)
	case protokol.HataBetikHatasi:
		return 0, hataYap(CikisBetikHatasi, "betik hatayla bitti%s", ayrinti)
	case protokol.HataGecersizArg:
		return 0, hataYap(CikisKullanim, "ajan argümanı geçersiz buldu%s", ayrinti)
	}
	return girdiSonu(b)
}

func tarayiciSonucYaz(cikis io.Writer, s protokol.TarayiciSonuc) {
	fmt.Fprintf(cikis, "Tarayıcı: %s → %s", s.Islem, s.Durum)
	if s.Ad != "" {
		fmt.Fprintf(cikis, " (%s)", s.Ad)
	}
	fmt.Fprintln(cikis)
	satir := func(ad, deger string) {
		if deger != "" {
			fmt.Fprintf(cikis, "  %s: %s\n", ad, deger)
		}
	}
	satir("Tarayıcı", s.Tarayici)
	satir("Başlangıç", s.Baslangic)
	satir("Bitiş", s.Bitis)
	if s.KalanSn > 0 {
		satir("Kalan", fmt.Sprintf("%d sn", s.KalanSn))
	}
	satir("Neden", s.Neden)
	satir("Dosya (ajanda)", s.Dosya)
	if s.Eylem > 0 {
		satir("Eylem", fmt.Sprint(s.Eylem))
	}
	satir("Değer", s.Deger)
	satir("Ekran görüntüsü (ajanda)", s.Ekran)
	satir("Hata", s.Hata)
	satir("Not", s.Not)
}

// tarayiciKayitKomut: tarayici-kayit <ajan> baslat <ad> [--sure SN] [--adres URL] [--ayri] | bitir | iptal | durum
func tarayiciKayitKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("tarayici-kayit", hataCikis)
	sure := fs.Int("sure", 0, "kaydın süre sınırı, saniye (30-1800; 0: 600)")
	adres := fs.String("adres", "", "başlangıç adresi (uzantıda yeni sekme)")
	ayri := fs.Bool("ayri", false, "sahibinin Chrome'u yerine ayrı, geçici profilli Chrome (sınama)")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	kullanimHatasi := hataYap(CikisKullanim, "kullanım: tarayici-kayit <ajan> baslat <ad> [--sure SN] [--adres URL] [--ayri] | bitir | iptal | durum")
	if fs.NArg() < 2 {
		return 0, kullanimHatasi
	}
	a := protokol.TarayiciArg{Oturum: *g.oturum, Adres: *adres, SureSn: *sure}
	if *ayri {
		a.Tarayici = protokol.TarayiciAyri
	}
	switch fs.Arg(1) {
	case "baslat":
		if fs.NArg() != 3 {
			return 0, kullanimHatasi
		}
		a.Islem, a.Ad = protokol.TarayiciKayitBaslat, fs.Arg(2)
	case "bitir":
		a.Islem = protokol.TarayiciKayitBitir
	case "iptal":
		a.Islem = protokol.TarayiciKayitIptal
	case "durum":
		a.Islem = protokol.TarayiciKayitDurum
	default:
		return 0, kullanimHatasi
	}
	if a.Islem != protokol.TarayiciKayitBaslat && fs.NArg() != 2 {
		return 0, kullanimHatasi
	}
	if err := protokol.TarayiciDenetle(a); err != nil {
		return 0, hataYap(CikisKullanim, "%v", err)
	}
	if *g.zaman == 0 && a.Islem == protokol.TarayiciKayitBaslat {
		*g.zaman = 240 // eklentinin baglanti sayfasini sahibi onaylar
	}
	return tarayiciGorev(g, fs.Arg(0), a, cikis, hataCikis)
}

// tarayiciTekrarKomut: tarayici-tekrar <ajan> <betik dosyasi> [--param ad=deger]... [--param-dosya ad=yol]...
// [--dosya ad=ajandaki yol]... [--kuru] [--ayri] [--adres URL]
func tarayiciTekrarKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("tarayici-tekrar", hataCikis)
	param, paramDosya, dosyalar := ciftListesi{}, ciftListesi{}, ciftListesi{}
	fs.Var(param, "param", "betiğe giden değer: ad=değer (tekrarlanabilir)")
	fs.Var(paramDosya, "param-dosya", "değeri bu cihazdaki metin dosyasından: ad=yol (tekrarlanabilir)")
	fs.Var(dosyalar, "dosya", "ajandaki dosya: ad=yol (çalışma klasörüne kopyalanır)")
	kuru := fs.Bool("kuru", false, "kuru koşu: betikten son (yayın) düğmesine basmadan durmasını ister (betiğin uyduğu bir istektir; güvenlik sınırı değildir)")
	ayri := fs.Bool("ayri", false, "sahibinin Chrome'u yerine ayrı, geçici profilli Chrome (sınama)")
	adres := fs.String("adres", "", "başlangıç adresi")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	if fs.NArg() != 2 {
		return 0, hataYap(CikisKullanim, "kullanım: tarayici-tekrar <ajan> <betik dosyası> [--param ad=değer]... [--param-dosya ad=yol]... [--dosya ad=ajandaki yol]... [--kuru] [--ayri]")
	}
	betik, err := os.ReadFile(fs.Arg(1))
	if err != nil {
		return 0, hataYap(CikisDosyaYok, "betik okunamadı: %v", err)
	}
	for ad, yol := range paramDosya {
		if _, cift := param[ad]; cift {
			return 0, hataYap(CikisKullanim, "aynı ad hem --param hem --param-dosya: %s", ad)
		}
		ham, err := os.ReadFile(yol)
		if err != nil {
			return 0, hataYap(CikisDosyaYok, "parametre dosyası okunamadı (%s): %v", ad, err)
		}
		param[ad] = strings.TrimRight(string(ham), "\r\n")
	}
	a := protokol.TarayiciArg{Islem: protokol.TarayiciTekrar, Betik: string(betik), Kuru: *kuru, Adres: *adres, Oturum: *g.oturum}
	if len(param) > 0 {
		a.Param = param
	}
	if len(dosyalar) > 0 {
		a.Dosyalar = dosyalar
	}
	if *ayri {
		a.Tarayici = protokol.TarayiciAyri
	}
	if err := protokol.TarayiciDenetle(a); err != nil {
		return 0, hataYap(CikisKullanim, "%v", err)
	}
	if *g.zaman == 0 {
		*g.zaman = 300
	}
	return tarayiciGorev(g, fs.Arg(0), a, cikis, hataCikis)
}

// BelirtecOrtami, Playwright Extension belirtecinin okundugu ortam
// degiskenidir (komut satirina yazilmaz; sunucuda maestro-secret run ile verilir).
const BelirtecOrtami = "MAESTRO_TARAYICI_BELIRTEC"

func tarayiciGorev(g *girdiOrtak, ajan string, a protokol.TarayiciArg, cikis, hataCikis io.Writer) (int, error) {
	if a.Islem == protokol.TarayiciKayitBaslat || a.Islem == protokol.TarayiciTekrar {
		a.Belirtec = strings.TrimSpace(os.Getenv(BelirtecOrtami))
	}
	b, err := g.gorevCalistir(ajan, protokol.TurTarayici, a, hataCikis)
	if err != nil {
		return 0, err
	}
	var s protokol.TarayiciSonuc
	if len(b.Sonuc) > 0 {
		_ = json.Unmarshal(b.Sonuc, &s)
	}
	if *g.json && len(b.Sonuc) > 0 {
		jsonCikti(cikis, s)
	}
	if b.Hata != "" || b.Kod != 0 {
		return tarayiciSonu(b, &s)
	}
	if !*g.json {
		tarayiciSonucYaz(cikis, s)
	}
	return 0, nil
}
