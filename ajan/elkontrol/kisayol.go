package elkontrol

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/fare"
)

// Asama 13: el hareketlerinin adlandirilmis kisayollari. Sayfa yalniz
// "kisayol" eylemi uretir (el.KisayolAdlari; serbest klavye yazimi yok). Go:
//
//   - denetler (el.KisayolDenetle: ad, yon, sinirlar);
//   - kapilar: ana anahtar (kisayol) kapaliysa, gercek fare duraklatmasi
//     suruyorsa, tiklama yasagi (TiklamaYok) varsa, "dur" beklerken yapmaz;
//   - ALISTIRMA kipinde yalniz gunluge ve sayfaya yazar (girdi yok);
//   - ic kisayol (kamera_kapat) el kontrolunu kapatir (klavye yok);
//   - otekileri tek bir goroutine'de, sirayla Ayar.Kisayol'a verir (kurulu
//     urunde kumanda.ElKisayol: onay yuzeyi on plandayken ya da imlecin
//     altindayken reddeder). Ayni (surekli olmayan) kisayol kisayolAraligi'ndan
//     sik gelirse atilir; kuyruk doluysa atilir (eylem birikip gec calismasin).
//     pencere_tasi adimlari birikir ve tek istekte (en cok ±400 px) gider.
//   - sonucu sayfaya (kisayol_sonuc) ve gunluge yazar.

// ElKisayolu, el hareketinin adlandirilmis kisayol istegidir.
type ElKisayolu struct {
	Ad, Yon      string
	Adim, DX, DY int
	// Imlec, istek anindaki imlec (alistirmada sanal): noktadaki pencere
	// denetimi ve tekerlegin gidecegi yer.
	Imlec *fare.Nokta
	// Tekerlek, el kontrolunun KENDI fare koprusuyle tekerlek verir
	// (yakinlastir/uzaklastir; imza "MAEL": el kontrolunun gercek fare
	// algilayicisi bunu kullanici faresi saymaz).
	Tekerlek func(dy int) error
}

func (k ElKisayolu) String() string {
	return el.Eylem{T: "kisayol", Ad: k.Ad, Yon: k.Yon, Adim: k.Adim, DX: k.DX, DY: k.DY}.String()
}

// KisayolYurutucu, el kisayolunu yurutur (kurulu urunde oturum parcasindaki
// kumanda.ElKisayol). Hata, sayfaya ve gunluge kisa neden olarak yazilir.
type KisayolYurutucu func(ctx context.Context, k ElKisayolu) error

const (
	kisayolKuyrugu = 8
	kisayolSuresi  = 3 * time.Second
	kisayolAraligi = 250 * time.Millisecond
	cimdikGunlugu  = time.Minute
)

// kisayolDurumu, oturumun kisayol yurutme durumudur.
type kisayolDurumu struct {
	bir   sync.Once
	kq    chan ElKisayolu
	tasiC chan struct{}

	mu             sync.Mutex
	son            map[string]time.Time
	tasiX, tasiY   int
	tasiImlec      *fare.Nokta
	sonCimdik      el.CimdikIstatistigi
	yazilanCimdik  int
	cimdikZamani   time.Time
	cimdikVarGelen bool
}

func surekli(ad string) bool {
	return ad == el.KisayolYakinlastir || ad == el.KisayolUzaklastir || ad == el.KisayolPencereTasi
}

// kisayolEylemi, sayfanin kisayol eylemini isler (kare'nin eylem dongusunden).
func (o *Oturum) kisayolEylemi(e el.Eylem) {
	if err := el.KisayolDenetle(e); err != nil {
		o.yaz("sayfanın kısayolu reddedildi: %v", err)
		o.kisayolSonucu(ElKisayolu{Ad: e.Ad}, false, err)
		return
	}
	ks := ElKisayolu{Ad: e.Ad, Yon: e.Yon, Adim: e.Adim, DX: e.DX, DY: e.DY}
	if el.MikrofonKisayolu(ks.Ad) {
		// Bindirme: mikrofon isareti fare/klavye girdisi degildir (kapilar ve
		// alistirma kipi uygulanmaz; ana anahtar kapaliyken sayfa uretmez).
		o.mikrofonKisayolu(ks)
		return
	}
	if n, err := o.f.Konum(); err == nil {
		ks.Imlec = &n
	}
	d := o.f.Durum()
	var neden string
	switch {
	case !d.AnahtarAcik:
		neden = "el kontrolü kapalı"
	case d.Duraklatildi:
		neden = "el kontrolü duraklatıldı (" + d.DuraklatmaNeden + ")"
	case o.a.TiklamaYok:
		neden = "tıklama ve kısayollar bu çalışmada kapalı"
	}
	if neden != "" {
		o.kisayolSonucu(ks, false, errors.New(neden))
		return
	}
	if o.a.Kip != KipGercek {
		o.kisayolSonucu(ks, true, nil)
		return
	}
	if el.IcKisayol(ks.Ad) {
		o.kisayolSonucu(ks, true, nil)
		o.cikisYolla("halka menü: " + el.KisayolEtiketi(ks.Ad))
		return
	}
	if o.a.Kisayol == nil {
		o.kisayolSonucu(ks, false, errors.New("kısayol yürütücüsü yok"))
		return
	}
	o.kisayolBaslat()
	ksd := &o.ks
	ksd.mu.Lock()
	if ks.Ad == el.KisayolPencereTasi {
		ksd.tasiX, ksd.tasiY, ksd.tasiImlec = ksd.tasiX+ks.DX, ksd.tasiY+ks.DY, ks.Imlec
		ksd.mu.Unlock()
		select {
		case ksd.tasiC <- struct{}{}:
		default: // zaten bekleyen bir tasima var: birikti
		}
		return
	}
	if !surekli(ks.Ad) {
		if t, var_ := ksd.son[ks.Ad]; var_ && time.Since(t) < kisayolAraligi {
			ksd.mu.Unlock()
			o.yaz("kısayol çok sık geldi, atıldı: %s", ks)
			return
		}
		ksd.son[ks.Ad] = time.Now()
	}
	ksd.mu.Unlock()
	select {
	case ksd.kq <- ks:
	default:
		o.kisayolSonucu(ks, false, errors.New("kısayol kuyruğu dolu"))
	}
}

// kisayolBaslat, kisayol goroutine'ini (bir kez) baslatir; oturum kapaninca biter.
func (o *Oturum) kisayolBaslat() {
	o.ks.bir.Do(func() {
		o.ks.kq = make(chan ElKisayolu, kisayolKuyrugu)
		o.ks.tasiC = make(chan struct{}, 1)
		o.ks.son = map[string]time.Time{}
		go o.kisayolDongusu()
	})
}

func (o *Oturum) kisayolDongusu() {
	ctx, iptal := context.WithCancel(context.Background())
	defer iptal()
	go func() {
		select {
		case <-o.kapanis:
			iptal()
		case <-ctx.Done():
		}
	}()
	for {
		select {
		case <-o.kapanis:
			return
		case ks := <-o.ks.kq:
			o.kisayolYurut(ctx, ks)
		case <-o.ks.tasiC:
			o.ks.mu.Lock()
			dx := min(max(o.ks.tasiX, -el.EnCokTasimaPx), el.EnCokTasimaPx)
			dy := min(max(o.ks.tasiY, -el.EnCokTasimaPx), el.EnCokTasimaPx)
			o.ks.tasiX, o.ks.tasiY = o.ks.tasiX-dx, o.ks.tasiY-dy
			imlec := o.ks.tasiImlec
			kalan := o.ks.tasiX != 0 || o.ks.tasiY != 0
			o.ks.mu.Unlock()
			if dx != 0 || dy != 0 {
				o.kisayolYurut(ctx, ElKisayolu{Ad: el.KisayolPencereTasi, DX: dx, DY: dy, Imlec: imlec})
			}
			if kalan {
				select {
				case o.ks.tasiC <- struct{}{}:
				default:
				}
			}
		}
	}
}

func (o *Oturum) kisayolYurut(ctx context.Context, ks ElKisayolu) {
	if o.kapaniyor() {
		return
	}
	ks.Tekerlek = func(dy int) error { return o.f.Tekerlek(dy, 0) }
	c, bitti := context.WithTimeout(ctx, kisayolSuresi)
	err := o.a.Kisayol(c, ks)
	bitti()
	o.kisayolSonucu(ks, err == nil, err)
}

// kisayolSonucu, sonucu gunluge (pencere tasima basarisi haric), sayfaya ve
// kancaya yazar.
func (o *Oturum) kisayolSonucu(ks ElKisayolu, tamam bool, err error) {
	s := el.KisayolSonucu{Ad: ks.Ad, Tamam: tamam, Etiket: el.KisayolEtiketi(ks.Ad)}
	alistirma := o.a.Kip != KipGercek
	switch {
	case err != nil:
		s.Neden = err.Error()
		o.yaz("el kısayolu %s yapılmadı: %v", ks, err)
	case alistirma:
		s.Kip = KipAlistirma
		o.yaz("ALIŞTIRMA kısayol: %s (%s; gönderilmedi)", ks, s.Etiket)
	case ks.Ad != el.KisayolPencereTasi:
		o.yaz("el kısayolu: %s (%s)", ks, s.Etiket)
	}
	if p := o.pen(); p != nil {
		_ = p.Gonder("kisayol_sonuc", s)
	}
	if h := o.a.Kancalar.Kisayol; h != nil {
		h(ks, alistirma, err)
	}
}

// cimdikIstatistigi, sayfanin tik istatistigini dakikada en cok bir kez
// (sayi degistiyse) gunluge yazar; zorla: kapanista son durum.
func (o *Oturum) cimdikIstatistigi(ham json.RawMessage, zorla bool) {
	ksd := &o.ks
	ksd.mu.Lock()
	if ham != nil {
		var ist el.Istatistik
		if json.Unmarshal(ham, &ist) != nil || ist.Cimdik == nil {
			ksd.mu.Unlock()
			return
		}
		ksd.sonCimdik, ksd.cimdikVarGelen = *ist.Cimdik, true
	}
	c := ksd.sonCimdik
	yaz := ksd.cimdikVarGelen && c.Sayi != ksd.yazilanCimdik && (zorla || time.Since(ksd.cimdikZamani) >= cimdikGunlugu)
	if yaz {
		ksd.yazilanCimdik, ksd.cimdikZamani = c.Sayi, time.Now()
	}
	ksd.mu.Unlock()
	if yaz {
		o.yaz("%s", cimdikSatiri(c))
	}
}

func cimdikSatiri(c el.CimdikIstatistigi) string {
	return fmt.Sprintf("çimdik istatistiği: %d tık (%d sürükleme, %d uzun sağ tık); basma oranı ort %.2f, basılıyken en düşük ort %.2f; süre ort %.0f ms; basılıyken kayma ort %.1f px",
		c.Sayi, c.Surukleme, c.UzunSag, c.OranBasOrt, c.EnDusukOrt, c.SureOrtMs, c.KaymaOrtPx)
}
