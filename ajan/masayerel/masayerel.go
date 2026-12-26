// Paket masayerel, Linux ajaninin (servis kipi, root) ayni makinedeki tek
// bir yerel kullaniciya masa bileti vermesidir. Windows'ta oturum parcasi bileti servisten adli boruyla alir
// (ajan/oturumipc); Linux'ta oturum parcasi yoktur: tarayicisiz bir ses
// istemcisi (ornegin bir Raspberry Pi'de) bileti bu paketin Unix
// alan soketinden alir ve merkezin masa tuneline (/pwa/ajan/masa/*)
// X-Maestro-Bilet ile baglanir. Ajanin uzun omurlu belirteci servisten
// cikmaz; sokete yalniz bilet, suresi, tunel adresi ve ajanin adi/kimligi
// yazilir.
//
// # Soket
//
// Varsayilan yol VarsayilanYol (/run/maestro-ajan/masa.sock). Dizini systemd
// olusturur (RuntimeDirectory=maestro-ajan, 0711, root); servis dizinin
// baglanti olmadigini, sahibinin kendisi oldugunu ve grup/digerlerinin
// yazamadigini denetler. Soket gecici adla dinlenir, izni 0600 ve sahibi
// izinli kullanici yapilir, sonra yerine adlandirilir (bekleme anindaki genis
// izin penceresi yok). Baglanan surecin kimligi cekirdekten (SO_PEERCRED)
// alinir; uid izinli kullanicininki degilse tek satir "yetkisiz" yazilip
// baglanti kapatilir. Bu denetim dosya izninden bagimsizdir (izinli
// kullanici soketin iznini genisletse de baskasi bilet alamaz).
//
// # Cerceveler
//
// oturumipc ile ayni satir bicimi: her satir tek JSON nesnesi, "\n" ile
// biter, "t" alani turudur. Alanlar ayridir (bitis, tunel, ajan adi
// oturumipc.Ileti'de yok) ve satir siniri EnBuyukIstek'tir (borunun 4 MiB'i
// degil). Istek-yanit sirayla: her istege tek satir yanit doner.
//
//	istemci -> ajan  masa_bilet_iste  {istek, yenile}
//	ajan -> istemci  masa_bilet       {istek, bilet, sure_sn, bitis, tunel, ajan_id, ad, oturum} | {istek, hata, neden}
//	istemci -> ajan  masa_bilet_iptal {istek}
//	ajan -> istemci  masa_bilet_iptal {istek} | {istek, hata, neden}
//	istemci -> ajan  durum            {istek}
//	ajan -> istemci  durum            {istek, bagli, ajan_id, ad, tunel, oturum, surum, izinler}
//	ajan -> istemci  hata             {istek, hata, neden}   bozuk istek; yetkisiz/mesgul/buyuk istekte sonra kapanir
//
// Biletin oturum alanina baglanan surecin uid'i yazilir (merkez ve panel
// bunu Windows oturum kimligi gibi tasir: X-Maestro-Masa-Oturum). Baglanti
// kapaninca o baglantinin aldigi bilet hala gecerliyse ve ayni kullanicinin
// gecerli bilet tutan baska baglantisi yoksa merkezden o oturumun biletleri
// iptal ettirilir (merkezin iptali oturum basinadir).
//
// Sozlesmenin Python istemcisi icin anlatimi: BENIOKU.md.
package masayerel

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"os"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
)

const (
	// VarsayilanYol, servisin soketidir (dizini systemd RuntimeDirectory).
	VarsayilanYol = "/run/maestro-ajan/masa.sock"
	// OrtamKullanici, servis --masa-yerel bayraginin ortam karsiligidir;
	// systemd eki (servis-kur --masa-yerel) bunu yazar.
	OrtamKullanici = "MAESTRO_MASA_YEREL"

	// EnBuyukIstek, tek istek satirinin en buyuk boyutudur ("\n" dahil).
	EnBuyukIstek = 4096
	// VarsayilanDakikadaBilet, butun baglantilar icin dakikada verilen en
	// cok bilettir (yenileme dahil; merkezin siniri ajan basina 30).
	VarsayilanDakikadaBilet = 6
	// VarsayilanEnCokBaglanti, es zamanli baglanti sinirdir.
	VarsayilanEnCokBaglanti = 4
	// VarsayilanIlkIstekSuresi, baglandiktan sonra ilk istegin gelmesi
	// gereken suredir.
	VarsayilanIlkIstekSuresi = 10 * time.Second
	// VarsayilanBostaSure, istekler arasindaki en uzun bekleyistir; bilet
	// omrunden (10 dk) uzun olmali ki yenilemeyi bekleyen istemci dusmesin.
	VarsayilanBostaSure = 15 * time.Minute

	yazmaSuresi     = 5 * time.Second
	enCokBozukIstek = 5   // bu kadar bozuk istekten sonra baglanti kapanir
	enUzunIstekKiml = 64  // istek alaninin en buyuk uzunlugu
	enUzunYenile    = 128 // merkezin yenile siniri
)

// Satir turleri.
const (
	TMasaBiletIste  = "masa_bilet_iste"
	TMasaBilet      = "masa_bilet"
	TMasaBiletIptal = "masa_bilet_iptal"
	TDurum          = "durum"
	THata           = "hata"
)

// ErrDesteklenmiyor, soketin olmadigi platformlarda (Linux disi) doner.
var ErrDesteklenmiyor = errors.New("yerel masa bileti soketi yalnız Linux'ta var")

// Istek, istemcinin tek satiridir.
type Istek struct {
	T string `json:"t"`
	// Istek, istemcinin sectigi kimliktir (en cok 64 yazdirilabilir ASCII
	// harf); yanitta aynen doner.
	Istek string `json:"istek,omitempty"`
	// Yenile, masa_bilet_iste'de yenilenecek gecerli bilettir (bos: yeni).
	Yenile string `json:"yenile,omitempty"`
}

// Yanit, ajanin tek satiridir. Hata doluysa basari alanlari bostur.
type Yanit struct {
	T     string `json:"t"`
	Istek string `json:"istek,omitempty"`

	// masa_bilet
	Bilet  string    `json:"bilet,omitempty"` // gizli: gunluge yazilmaz
	SureSn int       `json:"sure_sn,omitempty"`
	Bitis  time.Time `json:"bitis,omitzero"` // ajanin saatiyle (saniyeye kesik, UTC)

	// masa_bilet ve durum
	Tunel  string `json:"tunel,omitempty"` // https://.../pwa/ajan/masa
	AjanID string `json:"ajan_id,omitempty"`
	Ad     string `json:"ad,omitempty"`
	Oturum uint32 `json:"oturum,omitempty"` // bagli surecin uid'i

	// durum
	Bagli *bool  `json:"bagli,omitempty"`
	Surum string `json:"surum,omitempty"`
	// Izinler, merkezin bu ajan icin bildirdigi izinlerdir
	// (biliniyorsa). masa kapaliyken bilet istegi masa_izin_yok alir.
	Izinler *protokol.AjanIzinleri `json:"izinler,omitempty"`

	Hata  string `json:"hata,omitempty"`
	Neden string `json:"neden,omitempty"`
}

// Ajan, bileti merkezden isteyen ajandir (*istemci.Istemci).
type Ajan interface {
	MasaBiletIste(ctx context.Context, oturum uint32, yenile string) (*protokol.MasaBilet, error)
	MasaBiletIptal(oturum uint32) error
	Durum() istemci.Durum
}

// Ayar, sunucunun ayaridir.
type Ayar struct {
	// Yol, soketin yoludur (bos: VarsayilanYol).
	Yol string
	// Uid, bilet alabilecek tek kullanicidir.
	Uid uint32
	// Kullanici, Uid'in adidir (gunluk icin).
	Kullanici string
	// Ajan, bileti merkezden isteyen ajandir.
	Ajan Ajan
	// Surum, durum yanitinda bildirilen ajan surumudur.
	Surum  string
	Gunluk *log.Logger

	// Sinirlar (sifir: varsayilan).
	DakikadaBilet  int
	EnCokBaglanti  int
	IlkIstekSuresi time.Duration
	BostaSure      time.Duration

	// Simdi, saattir (bos: time.Now; sinama).
	Simdi func() time.Time
}

// Kimlik, baglanan surecin cekirdekten alinan kimligidir (SO_PEERCRED).
type Kimlik struct {
	Uid, Gid uint32
	Pid      int32
}

// Sunucu, yerel masa bileti sunucusudur.
type Sunucu struct {
	ayar   Ayar
	gunluk *log.Logger
	ctx    context.Context
	iptal  context.CancelFunc
	wg     sync.WaitGroup

	// dinleyici ve temizle, platform kodunun doldurdugu alanlardir.
	dinleyici net.Listener
	temizle   func()

	// merkezMu, merkeze giden bilet isteklerini ve iptalleri siraya koyar:
	// kapanan baglantinin iptali sonradan verilen yeni bileti vurmasin, yeni
	// bilet isteği yoldaki iptalden once islenmesin.
	merkezMu sync.Mutex

	mu          sync.Mutex
	baglantilar map[*baglanti]struct{}
	istekler    []time.Time // son dakikadaki bilet istekleri
	kapandi     bool
}

// baglanti, kabul edilmis tek istemci baglantisidir.
type baglanti struct {
	c      net.Conn
	kimlik Kimlik
	bitis  time.Time // bu baglantinin aldigi son biletin bitisi (s.mu)
}

// yeni, sunucuyu kurar (dinlemez).
func yeni(a Ayar) (*Sunucu, error) {
	if a.Ajan == nil {
		return nil, errors.New("yerel masa: ajan verilmedi")
	}
	if a.Yol == "" {
		a.Yol = VarsayilanYol
	}
	if a.Gunluk == nil {
		a.Gunluk = log.New(os.Stderr, "maestro-ajan-istemci: ", log.LstdFlags)
	}
	if a.DakikadaBilet <= 0 {
		a.DakikadaBilet = VarsayilanDakikadaBilet
	}
	if a.EnCokBaglanti <= 0 {
		a.EnCokBaglanti = VarsayilanEnCokBaglanti
	}
	if a.IlkIstekSuresi <= 0 {
		a.IlkIstekSuresi = VarsayilanIlkIstekSuresi
	}
	if a.BostaSure <= 0 {
		a.BostaSure = VarsayilanBostaSure
	}
	if a.Simdi == nil {
		a.Simdi = time.Now
	}
	ctx, iptal := context.WithCancel(context.Background())
	return &Sunucu{ayar: a, gunluk: a.Gunluk, ctx: ctx, iptal: iptal, baglantilar: map[*baglanti]struct{}{}}, nil
}

// Yol, soketin yoludur.
func (s *Sunucu) Yol() string { return s.ayar.Yol }

// Kapat, dinlemeyi ve butun baglantilari kapatir (gecerli biletleri olan
// baglantilarin biletleri iptal ettirilir) ve soketi siler.
func (s *Sunucu) Kapat() error {
	s.mu.Lock()
	if s.kapandi {
		s.mu.Unlock()
		return nil
	}
	s.kapandi = true
	acik := make([]*baglanti, 0, len(s.baglantilar))
	for b := range s.baglantilar {
		acik = append(acik, b)
	}
	s.mu.Unlock()
	s.iptal() // merkezi bekleyen bilet istekleri hemen biter
	if s.dinleyici != nil {
		_ = s.dinleyici.Close()
	}
	for _, b := range acik {
		_ = b.c.Close()
	}
	s.wg.Wait()
	if s.temizle != nil {
		s.temizle()
	}
	return nil
}

// kabulEt, kimligi alinmis (ya da alinamamis) baglantiyi ayri goroutine'de
// isler.
func (s *Sunucu) kabulEt(c net.Conn, k Kimlik, kerr error) {
	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		s.kabul(c, k, kerr)
	}()
}

// kabul, baglantiyi kapanana dek isler.
func (s *Sunucu) kabul(c net.Conn, k Kimlik, kerr error) {
	defer c.Close()
	if kerr != nil {
		s.gunluk.Printf("yerel masa: bağlanan sürecin kimliği alınamadı: %v", kerr)
		return
	}
	if k.Uid != s.ayar.Uid {
		// Ayrinti yazilmaz: izinli kullanicinin adi ve uid'i karsi tarafa gitmez.
		s.gunluk.Printf("yerel masa: izinsiz bağlantı reddedildi (uid %d, pid %d)", k.Uid, k.Pid)
		s.yaz(c, Yanit{T: THata, Hata: protokol.HataYetkisiz})
		return
	}
	b := &baglanti{c: c, kimlik: k}
	switch s.ekle(b) {
	case eklemeKapandi:
		return
	case eklemeDolu:
		s.gunluk.Printf("yerel masa: eş zamanlı bağlantı sınırı (%d) dolu; pid %d reddedildi", s.ayar.EnCokBaglanti, k.Pid)
		s.yaz(c, Yanit{T: THata, Hata: protokol.HataMesgul, Neden: "çok fazla eş zamanlı bağlantı"})
		return
	}
	defer s.cikar(b)
	s.dongu(b)
}

type eklemeSonucu int

const (
	eklendi eklemeSonucu = iota
	eklemeDolu
	eklemeKapandi
)

func (s *Sunucu) ekle(b *baglanti) eklemeSonucu {
	s.mu.Lock()
	defer s.mu.Unlock()
	switch {
	case s.kapandi:
		return eklemeKapandi
	case len(s.baglantilar) >= s.ayar.EnCokBaglanti:
		return eklemeDolu
	}
	s.baglantilar[b] = struct{}{}
	return eklendi
}

// cikar, kapanan baglantiyi kayittan cikarir; baglantinin bileti hala
// gecerliyse ve ayni kullanicinin gecerli bilet tutan baska baglantisi
// yoksa merkezden o oturumun biletlerini iptal ettirir.
func (s *Sunucu) cikar(b *baglanti) {
	s.merkezMu.Lock()
	defer s.merkezMu.Unlock()
	s.mu.Lock()
	delete(s.baglantilar, b)
	simdi := s.ayar.Simdi()
	iptal := simdi.Before(b.bitis)
	for o := range s.baglantilar {
		if o.kimlik.Uid == b.kimlik.Uid && simdi.Before(o.bitis) {
			iptal = false
		}
	}
	s.mu.Unlock()
	if !iptal {
		return
	}
	if err := s.ayar.Ajan.MasaBiletIptal(b.kimlik.Uid); err != nil {
		s.gunluk.Printf("yerel masa: bağlantı kapandı, biletler iptal ettirilemedi (uid %d): %v", b.kimlik.Uid, err)
		return
	}
	s.gunluk.Printf("yerel masa: bağlantı kapandı, biletler iptal ettirildi (uid %d, pid %d)", b.kimlik.Uid, b.kimlik.Pid)
}

// dongu, baglantinin isteklerini sirayla yanitlar.
func (s *Sunucu) dongu(b *baglanti) {
	r := bufio.NewReaderSize(b.c, EnBuyukIstek)
	sure := s.ayar.IlkIstekSuresi
	bozuk := 0
	for {
		_ = b.c.SetReadDeadline(time.Now().Add(sure))
		satir, err := r.ReadSlice('\n')
		if errors.Is(err, bufio.ErrBufferFull) {
			s.yaz(b.c, Yanit{T: THata, Hata: protokol.HataGecersizIstek, Neden: "istek çok büyük"})
			return
		}
		if err != nil {
			if !errors.Is(err, io.EOF) && !errors.Is(err, net.ErrClosed) && !errors.Is(err, io.ErrClosedPipe) && !errors.Is(err, os.ErrDeadlineExceeded) {
				s.gunluk.Printf("yerel masa: okuma hatası (pid %d): %v", b.kimlik.Pid, err)
			}
			return
		}
		sure = s.ayar.BostaSure
		satir = bytes.TrimSpace(satir)
		if len(satir) == 0 {
			continue
		}
		y, gecerli := s.isle(b, satir)
		if !gecerli {
			bozuk++
		}
		if err := s.yaz(b.c, y); err != nil {
			return
		}
		if bozuk >= enCokBozukIstek {
			return
		}
	}
}

// isle, tek istek satirinin yanitidir; ikinci deger istegin gecerli olup
// olmadigidir.
func (s *Sunucu) isle(b *baglanti, satir []byte) (Yanit, bool) {
	var ist Istek
	if err := json.Unmarshal(satir, &ist); err != nil {
		return Yanit{T: THata, Hata: protokol.HataGecersizIstek, Neden: "istek JSON değil"}, false
	}
	if !istekKimligiGecerli(ist.Istek) {
		return Yanit{T: THata, Hata: protokol.HataGecersizIstek, Neden: "istek alanı geçersiz"}, false
	}
	switch ist.T {
	case TMasaBiletIste:
		if len(ist.Yenile) > enUzunYenile {
			return Yanit{T: TMasaBilet, Istek: ist.Istek, Hata: protokol.HataGecersizIstek, Neden: "yenile alanı geçersiz"}, false
		}
		return s.biletVer(b, ist), true
	case TMasaBiletIptal:
		return s.biletIptal(b, ist), true
	case TDurum:
		return s.durum(b, ist), true
	}
	return Yanit{T: THata, Istek: ist.Istek, Hata: protokol.HataGecersizIstek, Neden: "bilinmeyen istek türü"}, false
}

// istekKimligiGecerli, istek alaninin yanitta guvenle aynen donebilecegini
// denetler.
func istekKimligiGecerli(k string) bool {
	if len(k) > enUzunIstekKiml {
		return false
	}
	for i := 0; i < len(k); i++ {
		if k[i] < 0x21 || k[i] > 0x7e {
			return false
		}
	}
	return true
}

// izinVer, bilet isteginin dakikalik sinira sigip sigmadigini soyler ve
// sigiyorsa sayar.
func (s *Sunucu) izinVer() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	simdi := s.ayar.Simdi()
	n := 0
	for _, z := range s.istekler {
		if simdi.Sub(z) < time.Minute {
			s.istekler[n] = z
			n++
		}
	}
	s.istekler = s.istekler[:n]
	if n >= s.ayar.DakikadaBilet {
		return false
	}
	s.istekler = append(s.istekler, simdi)
	return true
}

// biletVer, merkezden bilet ister (yenile doluysa o bileti yeniler).
func (s *Sunucu) biletVer(b *baglanti, ist Istek) Yanit {
	y := Yanit{T: TMasaBilet, Istek: ist.Istek}
	if !s.izinVer() {
		y.Hata, y.Neden = protokol.HataCokFazlaIstek, "çok fazla bilet isteği; biraz sonra yeniden deneyin"
		return y
	}
	s.merkezMu.Lock()
	defer s.merkezMu.Unlock()
	m, err := s.ayar.Ajan.MasaBiletIste(s.ctx, b.kimlik.Uid, ist.Yenile)
	switch {
	case errors.Is(err, istemci.ErrMasaKapali):
		y.Hata, y.Neden = protokol.HataMasaKapali, "masa kipi bu ajanda kapalı"
	case errors.Is(err, istemci.ErrMerkezeBagliDegil):
		y.Hata, y.Neden = protokol.HataCevrimdisi, "ajan merkeze bağlı değil"
	case errors.Is(err, istemci.ErrMerkezYanitsiz):
		y.Hata, y.Neden = protokol.HataCevrimdisi, "merkez yanıt vermedi"
	case err != nil:
		// Ayrinti (ic hata metni) karsi tarafa yazilmaz, gunluge yazilir.
		s.gunluk.Printf("yerel masa: bilet istenemedi (uid %d): %v", b.kimlik.Uid, err)
		y.Hata, y.Neden = protokol.HataCevrimdisi, "merkeze ulaşılamadı"
	case m == nil || (m.Hata == "" && (m.Bilet == "" || m.SureSn <= 0)):
		y.Hata, y.Neden = protokol.HataIcHata, "merkezin yanıtı eksik"
	case m.Hata != "":
		y.Hata, y.Neden = m.Hata, hataAciklamasi(m.Hata)
	}
	if y.Hata != "" {
		return y
	}
	bitis := s.ayar.Simdi().Add(time.Duration(m.SureSn) * time.Second)
	s.mu.Lock()
	b.bitis = bitis
	s.mu.Unlock()
	d := s.ayar.Ajan.Durum()
	y.Bilet, y.SureSn, y.Bitis = m.Bilet, m.SureSn, bitis.UTC().Truncate(time.Second)
	y.Tunel, y.AjanID, y.Ad, y.Oturum = tunelAdresi(d.Merkez), d.AjanID, d.Ad, b.kimlik.Uid
	if ist.Yenile == "" {
		s.gunluk.Printf("yerel masa: bilet verildi (uid %d, pid %d)", b.kimlik.Uid, b.kimlik.Pid)
	}
	return y
}

// biletIptal, kullanicinin (oturumun) butun biletlerini iptal ettirir.
func (s *Sunucu) biletIptal(b *baglanti, ist Istek) Yanit {
	y := Yanit{T: TMasaBiletIptal, Istek: ist.Istek}
	s.merkezMu.Lock()
	defer s.merkezMu.Unlock()
	if err := s.ayar.Ajan.MasaBiletIptal(b.kimlik.Uid); err != nil {
		s.gunluk.Printf("yerel masa: biletler iptal ettirilemedi (uid %d): %v", b.kimlik.Uid, err)
		y.Hata, y.Neden = protokol.HataCevrimdisi, "merkeze ulaşılamadı"
		return y
	}
	s.mu.Lock()
	for o := range s.baglantilar {
		if o.kimlik.Uid == b.kimlik.Uid {
			o.bitis = time.Time{}
		}
	}
	s.mu.Unlock()
	s.gunluk.Printf("yerel masa: biletler istekle iptal ettirildi (uid %d, pid %d)", b.kimlik.Uid, b.kimlik.Pid)
	return y
}

// durum, ajanin baglanti durumunu ve tunel adresini yazar (bilet istemez).
func (s *Sunucu) durum(b *baglanti, ist Istek) Yanit {
	d := s.ayar.Ajan.Durum()
	bagli := d.Bagli
	y := Yanit{T: TDurum, Istek: ist.Istek, Bagli: &bagli, AjanID: d.AjanID, Ad: d.Ad, Tunel: tunelAdresi(d.Merkez),
		Oturum: b.kimlik.Uid, Surum: s.ayar.Surum}
	if a, ok := s.ayar.Ajan.(interface{ Izinler() *protokol.AjanIzinleri }); ok {
		y.Izinler = a.Izinler()
	}
	return y
}

// yaz, yaniti tek satir olarak yazar.
func (s *Sunucu) yaz(c net.Conn, y Yanit) error {
	ham, err := json.Marshal(y)
	if err != nil {
		return err
	}
	_ = c.SetWriteDeadline(time.Now().Add(yazmaSuresi))
	_, err = c.Write(append(ham, '\n'))
	return err
}

// tunelAdresi, merkezin taban adresinden masa tunelinin kokudur.
func tunelAdresi(merkez string) string {
	if merkez == "" {
		return ""
	}
	return strings.TrimRight(merkez, "/") + protokol.MasaYolu
}

// hataAciklamasi, merkezin masa hata kodunun Turkce aciklamasidir.
func hataAciklamasi(kod string) string {
	switch kod {
	case protokol.HataMasaYok:
		return "merkezde masa tüneli yapılandırılmamış"
	case protokol.HataMasaIzinYok:
		return "bu cihazdan Maestro'ya konuşma merkezden kapatıldı (konsoldan açılabilir)"
	case protokol.HataBiletGecersiz:
		return "yenilenmek istenen bilet geçersiz"
	case protokol.HataCokFazlaIstek:
		return "merkez çok fazla bilet isteği dedi"
	case protokol.HataGecersizIstek:
		return "merkez isteği geçersiz buldu"
	}
	return "merkez bileti vermedi"
}

// YetenekEkle, bilginin yeteneklerine masa_yerel'i (yoksa) ekler; servis
// yalniz soket acikken BilgiDuzenle'den cagirir.
func YetenekEkle(b *protokol.Bilgi) {
	for _, y := range b.Yetenekler {
		if y == protokol.YetenekMasaYerel {
			return
		}
	}
	b.Yetenekler = append(b.Yetenekler, protokol.YetenekMasaYerel)
}
