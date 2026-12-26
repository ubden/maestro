// Paket tarayici, Otonom Asama 3'un (gostererek ogretme) ajan tarafidir:
// sahibinin Chrome'unda gosterdigi isi playwright-cli ile kaydeder
// (recording-start/stop) ve Pi'nin isledigi betigi ayni Chrome'da tekrar
// eder (run-code). Chrome'a "Playwright Extension" uzerinden baglanilir
// (attach --extension=chrome); CDP portu acilmaz, cerez ve oturum cihazdan
// cikmaz. Kayit kodu gorev sonucuna konmaz: calisma klasorunde dosyada kalir,
// Pi onu "dosya al" ile alir.
//
// Gorunurluk: kayit baslayinca ve bitince tepsi balonu (Bildir), Chrome'da
// oturumun sekme grubu ("maestro-ogren", kirmizi) ve Pi'nin masa penceresine
// gonderdigi kayit gostergesi; sure siniri dolunca kayit kendiliginden biter.
package tarayici

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Oturum adlari (playwright-cli -s). Kayit ve tekrar ayri oturumlardir.
const (
	KayitOturumu  = "maestro-ogren"
	TekrarOturumu = "maestro-tekrar"
)

// Calistirici, playwright-cli'yi verilen klasorde argumanlarla calistirir ve
// standart ciktisini dondurur (hata: surec baslatilamadi ya da sifirdan farkli
// cikis; cikti yine de dondurulur).
type Calistirici func(ctx context.Context, dizin string, ortam []string, arg []string) ([]byte, error)

// belirtecAnahtari, baglamdaki eklenti belirtecinin anahtaridir.
type belirtecAnahtari struct{}

// belirtecli, playwright-cli cagrilarina Playwright Extension belirtecini
// (PLAYWRIGHT_MCP_EXTENSION_TOKEN) verir: belirtecle eklentinin baglanti
// sayfasi sahibine sormadan baglanir (tekrar icin). Belirtec gunluge, sonuca
// ve dosyaya yazilmaz; yalniz alt surecin ortamina girer.
func belirtecli(ctx context.Context, b string) context.Context {
	if b == "" {
		return ctx
	}
	return context.WithValue(ctx, belirtecAnahtari{}, b)
}

// Ayar, yoneticinin bagimliliklaridir.
type Ayar struct {
	// Dizin, calisma koku (kayitlar/, tekrar/, girdi/, cikti/ altinda).
	Dizin string
	// Calistir, playwright-cli'yi calistirir; nil ise AracVar false olur.
	Calistir Calistirici
	// AracVar, playwright-cli'nin bulundugunu soyler (nil: Calistir != nil).
	AracVar func() bool
	// EklentiVar, Chrome'da Playwright Extension kurulu mu (nil: kurulu sayilir).
	EklentiVar func() bool
	// Bildir, gorunur bildirimdir (tepsi balonu); nil olabilir.
	Bildir func(baslik, metin string)
	Gunluk *log.Logger
	Simdi  func() time.Time
}

type etkinKayit struct {
	ad, tarayici string
	adres        string // baslangic adresi: kaydin basina goto olarak eklenir
	baslangic    time.Time
	bitis        time.Time
	sayac        *time.Timer
}

// Yonetici, tek kayit ve tek tekrar yurutur.
type Yonetici struct {
	ayar Ayar

	mu     sync.Mutex
	kayit  *etkinKayit
	biten  *protokol.TarayiciSonuc // sure dolunca kendiliginden biten kaydin sonucu (bitir'e verilir)
	tekrar bool
}

// Yeni, yoneticiyi kurar.
func Yeni(a Ayar) *Yonetici {
	if a.Simdi == nil {
		a.Simdi = time.Now
	}
	if a.Gunluk == nil {
		a.Gunluk = log.New(io.Discard, "", 0)
	}
	return &Yonetici{ayar: a}
}

var (
	errArac    = errors.New(protokol.HataAracYok)
	errEklenti = errors.New(protokol.HataEklentiYok)
)

// Yurut, istemci.Yurutucu bicimindedir.
func (y *Yonetici) Yurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.TarayiciArg
	if len(ham) > 0 {
		if err := json.Unmarshal(ham, &a); err != nil {
			return -1, protokol.HataGecersizArg, nil
		}
	}
	if err := protokol.TarayiciDenetle(a); err != nil {
		cikti(protokol.AkisErr, err.Error()+"\n")
		return -1, protokol.HataGecersizArg, &protokol.TarayiciSonuc{Islem: a.Islem, Durum: "hata", Hata: err.Error()}
	}
	switch a.Islem {
	case protokol.TarayiciKayitBaslat:
		return y.kayitBaslat(ctx, a, cikti)
	case protokol.TarayiciKayitBitir:
		return y.kayitBitir(ctx, false, cikti)
	case protokol.TarayiciKayitIptal:
		return y.kayitBitir(ctx, true, cikti)
	case protokol.TarayiciKayitDurum:
		return 0, "", y.durum()
	case protokol.TarayiciTekrar:
		return y.tekrarYurut(ctx, a, cikti)
	}
	return -1, protokol.HataGecersizArg, nil
}

func (y *Yonetici) aracVar() bool {
	if y.ayar.Calistir == nil {
		return false
	}
	if y.ayar.AracVar != nil {
		return y.ayar.AracVar()
	}
	return true
}

func (y *Yonetici) eklentiVar() bool { return y.ayar.EklentiVar == nil || y.ayar.EklentiVar() }

func (y *Yonetici) bildir(baslik, metin string) {
	if y.ayar.Bildir != nil {
		y.ayar.Bildir(baslik, metin)
	}
}

// cliSonucu, playwright-cli --json ciktisidir.
type cliSonucu struct {
	Result  json.RawMessage `json:"result"`
	IsError bool            `json:"isError"`
	Error   string          `json:"error"`
}

// cli, playwright-cli'yi --json ile calistirir ve sonucu cozer.
func (y *Yonetici) cli(ctx context.Context, oturum string, arg ...string) (string, error) {
	tam := append([]string{"-s=" + oturum, "--json"}, arg...)
	var ortam []string
	if b, _ := ctx.Value(belirtecAnahtari{}).(string); b != "" {
		ortam = []string{"PLAYWRIGHT_MCP_EXTENSION_TOKEN=" + b}
	}
	cikti, err := y.ayar.Calistir(ctx, y.ayar.Dizin, ortam, tam)
	var s cliSonucu
	if jerr := json.Unmarshal(sonJSON(cikti), &s); jerr == nil {
		if s.IsError {
			return "", errors.New(kisalt(s.Error, 400))
		}
		var metin string
		if json.Unmarshal(s.Result, &metin) != nil {
			metin = string(s.Result)
		}
		if err == nil {
			return metin, nil
		}
	}
	if err != nil {
		ileti := strings.TrimSpace(string(cikti))
		if ileti == "" {
			ileti = err.Error()
		}
		return "", errors.New(kisalt(ileti, 400))
	}
	return strings.TrimSpace(string(cikti)), nil
}

// sonJSON, ciktidaki son JSON nesnesini ayirir (onunde uyari satirlari olabilir).
func sonJSON(b []byte) []byte {
	s := strings.TrimSpace(string(b))
	if i := strings.Index(s, "{"); i > 0 {
		s = s[i:]
	}
	return []byte(s)
}

func kisalt(s string, n int) string {
	s = strings.TrimSpace(s)
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}

// baglan, oturumu tarayiciya baglar: uzantida sahibinin Chrome'u
// (attach --extension=chrome), ayrida gecici profilli Chrome (open).
func (y *Yonetici) baglan(ctx context.Context, oturum, tarayici, adres string) error {
	// Ayni adli eski oturum (parca yeniden basladiysa) birakilir; hata onemsiz.
	_, _ = y.cli(ctx, oturum, "detach")
	_, _ = y.cli(ctx, oturum, "close")
	if tarayici == protokol.TarayiciAyri {
		arg := []string{"open"}
		if adres != "" {
			arg = append(arg, adres)
		}
		arg = append(arg, "--browser=chrome", "--headed")
		if _, err := y.cli(ctx, oturum, arg...); err != nil {
			return err
		}
		return nil
	}
	if _, err := y.cli(ctx, oturum, "attach", "--extension=chrome", "--session="+oturum, "--session-color=red"); err != nil {
		return err
	}
	// Oturumun kendi sekmesi (kirmizi grupta): sahibinin sekmelerine dokunulmaz.
	tab := []string{"tab-new"}
	if adres != "" {
		tab = append(tab, adres)
	}
	if _, err := y.cli(ctx, oturum, tab...); err != nil {
		return err
	}
	return nil
}

// ayril, oturumu birakir: uzantida sekmeler acik kalir (sahibi gorur),
// ayrida tarayici kapanir.
func (y *Yonetici) ayril(oturum, tarayici string) {
	ctx, iptal := context.WithTimeout(context.Background(), 30*time.Second)
	defer iptal()
	if tarayici == protokol.TarayiciAyri {
		_, _ = y.cli(ctx, oturum, "close")
		return
	}
	_, _ = y.cli(ctx, oturum, "detach")
}

// anlikTemizle, playwright-cli'nin calisma klasorune biraktigi sayfa
// anliklarini (sayfa metni icerebilir) siler.
func (y *Yonetici) anlikTemizle() {
	_ = os.RemoveAll(filepath.Join(y.ayar.Dizin, ".playwright-cli"))
}

func zamanYaz(t time.Time) string { return t.UTC().Format(time.RFC3339) }

func (y *Yonetici) kayitBaslat(ctx context.Context, a protokol.TarayiciArg, cikti func(akis, veri string)) (int, string, any) {
	tarayici := a.Tarayici
	if tarayici == "" {
		tarayici = protokol.TarayiciUzanti
	}
	son := &protokol.TarayiciSonuc{Islem: a.Islem, Ad: a.Ad, Tarayici: tarayici}
	y.mu.Lock()
	if y.kayit != nil || y.tekrar {
		y.mu.Unlock()
		son.Durum, son.Hata = "hata", "bir kayıt ya da tekrar sürüyor"
		return -1, protokol.HataKayitSuruyor, son
	}
	y.kayit = &etkinKayit{ad: a.Ad, tarayici: tarayici} // yer tutulur; baglanirken ikinci istek gelmesin
	y.biten = nil
	y.mu.Unlock()
	birak := func() {
		y.mu.Lock()
		y.kayit = nil
		y.mu.Unlock()
	}
	if !y.aracVar() {
		birak()
		son.Durum, son.Hata = "hata", "playwright-cli bulunamadı"
		return -1, protokol.HataAracYok, son
	}
	if tarayici == protokol.TarayiciUzanti && !y.eklentiVar() {
		birak()
		son.Durum, son.Hata = "hata", "Chrome'da Playwright Extension yok: "+protokol.PlaywrightEklentiAdresi
		return -1, protokol.HataEklentiYok, son
	}
	if err := os.MkdirAll(filepath.Join(y.ayar.Dizin, "kayitlar"), 0o700); err != nil {
		birak()
		son.Durum, son.Hata = "hata", err.Error()
		return -1, protokol.HataIcHata, son
	}
	cikti(protokol.AkisOut, "tarayıcıya bağlanılıyor (eklentinin bağlantı sayfasını onaylayın)\n")
	ctx = belirtecli(ctx, a.Belirtec)
	if err := y.baglan(ctx, KayitOturumu, tarayici, a.Adres); err != nil {
		birak()
		y.ayril(KayitOturumu, tarayici)
		son.Durum, son.Hata = "hata", err.Error()
		return -1, protokol.HataBaglanamadi, son
	}
	if _, err := y.cli(ctx, KayitOturumu, "recording-start"); err != nil {
		birak()
		y.ayril(KayitOturumu, tarayici)
		son.Durum, son.Hata = "hata", err.Error()
		return -1, protokol.HataBaglanamadi, son
	}
	sure := a.SureSn
	if sure == 0 {
		sure = protokol.TarayiciVarsayilanSureSn
	}
	simdi := y.ayar.Simdi()
	k := &etkinKayit{ad: a.Ad, tarayici: tarayici, adres: a.Adres, baslangic: simdi, bitis: simdi.Add(time.Duration(sure) * time.Second)}
	k.sayac = time.AfterFunc(time.Duration(sure)*time.Second, func() { y.sureDoldu(k) })
	y.mu.Lock()
	y.kayit = k
	y.mu.Unlock()
	y.anlikTemizle()
	y.ayar.Gunluk.Printf("tarayıcı kaydı başladı: %s (%s, en çok %d sn)", a.Ad, tarayici, sure)
	y.bildir("● Maestro öğreniyor", fmt.Sprintf("Kayıt başladı: %s (en çok %d dk). İşi gösterin; bitince \"bitir\" deyin.", a.Ad, (sure+59)/60))
	son.Durum, son.Baslangic, son.Bitis, son.KalanSn = "kayitta", zamanYaz(k.baslangic), zamanYaz(k.bitis), sure
	return 0, "", son
}

// sureDoldu, sure sinirinda kaydi kendiliginden bitirir.
func (y *Yonetici) sureDoldu(k *etkinKayit) {
	y.mu.Lock()
	if y.kayit != k {
		y.mu.Unlock()
		return
	}
	y.mu.Unlock()
	ctx, iptal := context.WithTimeout(context.Background(), 60*time.Second)
	defer iptal()
	s, _ := y.durdur(ctx, k, false, "sure_doldu")
	y.mu.Lock()
	y.biten = s
	y.mu.Unlock()
}

// durdur, kaydi durdurur, kodu dosyaya yazar (iptalde yazmaz) ve oturumu birakir.
func (y *Yonetici) durdur(ctx context.Context, k *etkinKayit, iptal bool, neden string) (*protokol.TarayiciSonuc, string) {
	y.mu.Lock()
	if y.kayit != k {
		y.mu.Unlock()
		return nil, protokol.HataKayitYok
	}
	y.kayit = nil
	y.mu.Unlock()
	if k.sayac != nil {
		k.sayac.Stop()
	}
	islem := protokol.TarayiciKayitBitir
	if iptal {
		islem = protokol.TarayiciKayitIptal
	}
	s := &protokol.TarayiciSonuc{Islem: islem, Ad: k.ad, Tarayici: k.tarayici, Neden: neden, Baslangic: zamanYaz(k.baslangic)}
	metin, err := y.cli(ctx, KayitOturumu, "recording-stop")
	y.ayril(KayitOturumu, k.tarayici)
	y.anlikTemizle()
	s.SureSn = int(y.ayar.Simdi().Sub(k.baslangic).Seconds())
	if iptal {
		s.Durum = "iptal"
		y.ayar.Gunluk.Printf("tarayıcı kaydı iptal edildi: %s", k.ad)
		y.bildir("Maestro öğrenmeyi bıraktı", "Kayıt iptal edildi: "+k.ad)
		return s, ""
	}
	if err != nil {
		s.Durum, s.Hata = "hata", err.Error()
		y.bildir("Maestro öğrenmeyi bıraktı", "Kayıt alınamadı: "+k.ad)
		return s, protokol.HataBaglanamadi
	}
	kod := KodAyikla(metin)
	if k.adres != "" && kod != "" {
		// Kaydedici acilis gezinmesini yazmaz; tekrar ayni sayfadan baslasin.
		ham, _ := json.Marshal(k.adres)
		kod = "await page.goto(" + string(ham) + ");\n" + kod
	}
	s.Eylem = EylemSay(kod)
	dosya := filepath.Join(y.ayar.Dizin, "kayitlar", k.ad+"-"+k.baslangic.Local().Format("20060102-150405")+".js")
	if err := os.WriteFile(dosya, []byte(kod), 0o600); err != nil {
		s.Durum, s.Hata = "hata", err.Error()
		return s, protokol.HataIcHata
	}
	s.Durum, s.Dosya = "bitti", dosya
	y.ayar.Gunluk.Printf("tarayıcı kaydı bitti: %s (%s, %d eylem, %d sn)", k.ad, neden, s.Eylem, s.SureSn)
	ek := ""
	if neden == "sure_doldu" {
		ek = " (süre doldu)"
	}
	y.bildir("Maestro öğrendi", fmt.Sprintf("Kayıt bitti%s: %s, %d adım.", ek, k.ad, s.Eylem))
	return s, ""
}

func (y *Yonetici) kayitBitir(ctx context.Context, iptal bool, cikti func(akis, veri string)) (int, string, any) {
	y.mu.Lock()
	k, biten := y.kayit, y.biten
	if k == nil {
		y.biten = nil
	}
	y.mu.Unlock()
	if k == nil {
		if biten != nil && !iptal {
			return 0, "", biten
		}
		if biten != nil && iptal && biten.Dosya != "" {
			_ = os.Remove(biten.Dosya)
			return 0, "", &protokol.TarayiciSonuc{Islem: protokol.TarayiciKayitIptal, Durum: "iptal", Ad: biten.Ad, Not: "süresi dolan kaydın dosyası silindi"}
		}
		if iptal {
			// Suren kayit yoksa iptal temizliktir: Pi ham kaydi aldiktan sonra
			// cagirir; yazilan degerleri tasiyabilecek ham dosyalar ajanda kalmaz.
			n := y.kayitlariSil()
			return 0, "", &protokol.TarayiciSonuc{Islem: protokol.TarayiciKayitIptal, Durum: "temizlendi", Eylem: n, Not: fmt.Sprintf("%d ham kayıt dosyası silindi", n)}
		}
		return -1, protokol.HataKayitYok, &protokol.TarayiciSonuc{Islem: protokol.TarayiciKayitBitir, Durum: "yok"}
	}
	if k.sayac == nil { // baglanma suruyor
		return -1, protokol.HataKayitSuruyor, &protokol.TarayiciSonuc{Islem: protokol.TarayiciKayitBitir, Durum: "hata", Hata: "kayıt henüz başlamadı (bağlanılıyor)"}
	}
	s, hata := y.durdur(ctx, k, iptal, "bitir")
	if hata != "" {
		return -1, hata, s
	}
	return 0, "", s
}

// kayitlariSil, calisma klasorundeki ham kayit dosyalarini ve kalan ekran
// goruntulerini siler; silinen kayit sayisini dondurur.
func (y *Yonetici) kayitlariSil() int {
	n := 0
	l, _ := filepath.Glob(filepath.Join(y.ayar.Dizin, "kayitlar", "*.js"))
	for _, f := range l {
		if os.Remove(f) == nil {
			n++
		}
	}
	e, _ := filepath.Glob(filepath.Join(y.ayar.Dizin, "cikti", "*.png"))
	for _, f := range e {
		_ = os.Remove(f)
	}
	return n
}

func (y *Yonetici) durum() *protokol.TarayiciSonuc {
	y.mu.Lock()
	defer y.mu.Unlock()
	s := &protokol.TarayiciSonuc{Islem: protokol.TarayiciKayitDurum, Durum: "yok"}
	if k := y.kayit; k != nil && k.sayac != nil {
		s.Durum, s.Ad, s.Tarayici, s.Baslangic, s.Bitis = "kayitta", k.ad, k.tarayici, zamanYaz(k.baslangic), zamanYaz(k.bitis)
		if kalan := int(k.bitis.Sub(y.ayar.Simdi()).Seconds()); kalan > 0 {
			s.KalanSn = kalan
		}
	} else if b := y.biten; b != nil {
		s.Durum, s.Ad, s.Neden, s.Dosya, s.Eylem = "bitti", b.Ad, b.Neden, b.Dosya, b.Eylem
	} else if y.tekrar {
		s.Durum = "tekrar"
	}
	return s
}

// KodAyikla, recording-stop sonucundaki ```js blogunu ayirir (blok yoksa
// "await" satirlari alinir).
func KodAyikla(metin string) string {
	if i := strings.Index(metin, "```js"); i >= 0 {
		govde := metin[i+len("```js"):]
		if j := strings.Index(govde, "```"); j >= 0 {
			govde = govde[:j]
		}
		return strings.TrimSpace(govde) + "\n"
	}
	var l []string
	for _, s := range strings.Split(metin, "\n") {
		if strings.HasPrefix(strings.TrimSpace(s), "await ") {
			l = append(l, strings.TrimSpace(s))
		}
	}
	if len(l) == 0 {
		return ""
	}
	return strings.Join(l, "\n") + "\n"
}

// EylemSay, koddaki "await" ile baslayan satirlari sayar.
func EylemSay(kod string) int {
	n := 0
	for _, s := range strings.Split(kod, "\n") {
		if strings.HasPrefix(strings.TrimSpace(s), "await ") {
			n++
		}
	}
	return n
}

// BetikKur, tekrar betigini run-code'un istedigi bicime koyar: degerler
// JSON olarak P'ye girer, govdeye metin olarak karismaz.
func BetikKur(govde string, p map[string]any) (string, error) {
	ham, err := json.Marshal(p)
	if err != nil {
		return "", err
	}
	return "async page => {\n  const P = " + string(ham) + ";\n" + govde + "\n}\n", nil
}

func (y *Yonetici) tekrarYurut(ctx context.Context, a protokol.TarayiciArg, cikti func(akis, veri string)) (int, string, any) {
	tarayici := a.Tarayici
	if tarayici == "" {
		tarayici = protokol.TarayiciUzanti
	}
	son := &protokol.TarayiciSonuc{Islem: a.Islem, Tarayici: tarayici}
	y.mu.Lock()
	if y.kayit != nil || y.tekrar {
		y.mu.Unlock()
		son.Durum, son.Hata = "hata", "bir kayıt ya da tekrar sürüyor"
		return -1, protokol.HataKayitSuruyor, son
	}
	y.tekrar = true
	y.mu.Unlock()
	defer func() {
		y.mu.Lock()
		y.tekrar = false
		y.mu.Unlock()
	}()
	if !y.aracVar() {
		son.Durum, son.Hata = "hata", "playwright-cli bulunamadı"
		return -1, protokol.HataAracYok, son
	}
	if tarayici == protokol.TarayiciUzanti && !y.eklentiVar() {
		son.Durum, son.Hata = "hata", "Chrome'da Playwright Extension yok: "+protokol.PlaywrightEklentiAdresi
		return -1, protokol.HataEklentiYok, son
	}
	damga := y.ayar.Simdi().Local().Format("20060102-150405")
	girdi := filepath.Join(y.ayar.Dizin, "girdi", damga)
	ciktiDiz := filepath.Join(y.ayar.Dizin, "cikti")
	tekrarDiz := filepath.Join(y.ayar.Dizin, "tekrar")
	for _, d := range []string{girdi, ciktiDiz, tekrarDiz} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			son.Durum, son.Hata = "hata", err.Error()
			return -1, protokol.HataIcHata, son
		}
	}
	defer os.RemoveAll(girdi)
	p := map[string]any{}
	for k, v := range a.Param {
		p[k] = v
	}
	for k, yol := range a.Dosyalar {
		hedef := filepath.Join(girdi, filepath.Base(yol))
		if err := dosyaKopyala(yol, hedef); err != nil {
			son.Durum, son.Hata = "hata", fmt.Sprintf("dosya %s: %v", k, err)
			return -1, protokol.HataDosyaYok, son
		}
		p[k] = hedef
	}
	ekran := filepath.Join(ciktiDiz, "tekrar-"+damga+".png")
	p["kuru"] = a.Kuru
	p["ekran"] = ekran
	betik, err := BetikKur(a.Betik, p)
	if err != nil {
		son.Durum, son.Hata = "hata", err.Error()
		return -1, protokol.HataIcHata, son
	}
	betikDosya := filepath.Join(tekrarDiz, "tekrar-"+damga+".js")
	if err := os.WriteFile(betikDosya, []byte(betik), 0o600); err != nil {
		son.Durum, son.Hata = "hata", err.Error()
		return -1, protokol.HataIcHata, son
	}
	defer os.Remove(betikDosya) // degerleri tasir
	cikti(protokol.AkisOut, "tarayıcıya bağlanılıyor\n")
	ctx = belirtecli(ctx, a.Belirtec)
	if err := y.baglan(ctx, TekrarOturumu, tarayici, a.Adres); err != nil {
		y.ayril(TekrarOturumu, tarayici)
		son.Durum, son.Hata = "hata", err.Error()
		return -1, protokol.HataBaglanamadi, son
	}
	y.ayar.Gunluk.Printf("tarayıcı tekrarı başladı (%s, kuru=%v, %d bayt betik)", tarayici, a.Kuru, len(a.Betik))
	deger, err := y.cli(ctx, TekrarOturumu, "run-code", "--filename="+betikDosya)
	y.ayril(TekrarOturumu, tarayici)
	y.anlikTemizle()
	if _, serr := os.Stat(ekran); serr == nil {
		son.Ekran = ekran
	}
	if err != nil {
		son.Durum, son.Hata = "hata", err.Error()
		y.ayar.Gunluk.Printf("tarayıcı tekrarı hatayla bitti: %s", kisalt(err.Error(), 200))
		return -1, protokol.HataBetikHatasi, son
	}
	son.Deger = kisalt(degerCoz(deger), 2000)
	son.Durum = "tamam"
	if a.Kuru {
		son.Durum = "kuru_tamam"
	}
	y.ayar.Gunluk.Printf("tarayıcı tekrarı bitti (%s)", son.Durum)
	return 0, "", son
}

// degerCoz, run-code sonucunu (JSON metni olabilir) duz metne cevirir.
func degerCoz(s string) string {
	var m string
	if json.Unmarshal([]byte(s), &m) == nil {
		return m
	}
	return s
}

func dosyaKopyala(kaynak, hedef string) error {
	bilgi, err := os.Stat(kaynak)
	if err != nil {
		return err
	}
	if !bilgi.Mode().IsRegular() {
		return errors.New("düz dosya değil")
	}
	if bilgi.Size() > 200<<20 {
		return errors.New("200 MiB'den büyük")
	}
	g, err := os.Open(kaynak)
	if err != nil {
		return err
	}
	defer g.Close()
	c, err := os.OpenFile(hedef, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	if _, err := io.Copy(c, g); err != nil {
		c.Close()
		return err
	}
	return c.Close()
}
