package merkez

import (
	"bytes"
	"context"
	"crypto/subtle"
	"encoding/base64"
	"encoding/json"
	"log"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// kaldirAjani, "Kaldir ve iptal et" akisini oynayan ham ajandir: durdurma
// kodunun ozetini saklar, kendini_kaldir'daki kodu ozetle dogrular.
type kaldirAjani struct {
	davranis string // kabul | red | kalir
	mu       sync.Mutex
	ozet     protokol.DurdurmaKoduArg
	kod      string // ajanin aldigi kod (sinama: hicbir yerde gorunmemeli)
	turler   []string
}

func (k *kaldirAjani) calis(c *websocket.Conn) {
	go func() {
		yaz := func(m protokol.Mesaj) {
			veri, _ := protokol.Kodla(m)
			_ = c.Write(context.Background(), websocket.MessageText, veri)
		}
		for {
			_, veri, err := c.Read(context.Background())
			if err != nil {
				return
			}
			m, err := protokol.Coz(veri)
			if err != nil {
				continue
			}
			g, ok := m.(*protokol.GorevMesaji)
			if !ok {
				continue
			}
			k.mu.Lock()
			k.turler = append(k.turler, g.Tur)
			k.mu.Unlock()
			switch g.Tur {
			case protokol.TurDurdurmaKodu:
				var a protokol.DurdurmaKoduArg
				json.Unmarshal(g.Arg, &a)
				k.mu.Lock()
				k.ozet = a
				k.mu.Unlock()
				s, _ := json.Marshal(protokol.DurdurmaKoduSonuc{Islem: a.Islem, Gecerlilik: time.Now().Add(time.Minute)})
				yaz(&protokol.Bitti{Gorev: g.Gorev, Sonuc: s})
			case protokol.TurKendiniKaldir:
				var a protokol.KendiniKaldirArg
				json.Unmarshal(g.Arg, &a)
				k.mu.Lock()
				k.kod = a.Kod
				oz := k.ozet
				k.mu.Unlock()
				tuz, _ := base64.StdEncoding.DecodeString(oz.Tuz)
				beklenen, _ := base64.StdEncoding.DecodeString(oz.Ozet)
				hesap, _ := protokol.DurdurmaOzeti(a.Kod, tuz, oz.Yineleme)
				tutuyor := oz.Islem == protokol.IslemKaldir && subtle.ConstantTimeCompare(hesap, beklenen) == 1
				if !tutuyor || k.davranis == "red" {
					yaz(&protokol.Bitti{Gorev: g.Gorev, Kod: -1, Hata: protokol.HataKodReddedildi})
					continue
				}
				s, _ := json.Marshal(protokol.KendiniKaldirSonuc{Kabul: true})
				yaz(&protokol.Bitti{Gorev: g.Gorev, Sonuc: s})
				if k.davranis == "kabul" {
					yaz(&protokol.Veda{Neden: protokol.VedaKaldirildi})
					_ = c.Close(websocket.StatusNormalClosure, protokol.VedaKaldirildi)
					return
				}
			default:
				yaz(&protokol.Bitti{Gorev: g.Gorev, Kod: -1, Hata: protokol.HataDesteklenmiyor})
			}
		}
	}()
}

func kaldirOrtami(t *testing.T) (*kopmaOrtami, func() string) {
	var gunluk bytes.Buffer
	var gmu sync.Mutex
	o := yeniKopmaOrtami(t, func(a *Ayar) {
		a.Gunluk = log.New(writerFunc(func(p []byte) (int, error) { gmu.Lock(); defer gmu.Unlock(); return gunluk.Write(p) }), "", 0)
	})
	return o, func() string { gmu.Lock(); defer gmu.Unlock(); return gunluk.String() }
}

var kaldirBilgi = protokol.Bilgi{OS: "windows", Host: "PC-1", Yetenekler: []string{protokol.YetenekKabuk, protokol.YetenekKendiniKaldir}}

func TestKendiniKaldirUcu(t *testing.T) {
	o, gunluk := kaldirOrtami(t)
	a := kaydet(t, o.m, "Eski Laptop", "")
	c := o.baglanBilgi(t, a, kaldirBilgi)
	defer c.CloseNow()
	ajan := &kaldirAjani{davranis: "kabul"}
	ajan.calis(c)

	w := istekYap(o.m, "POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: "eski laptop"}, o.m.yerelBaslik(), "")
	if w.Code != 200 {
		t.Fatalf("kaldir: %d %s", w.Code, w.Body)
	}
	var y protokol.KendiniKaldirYaniti
	json.Unmarshal(w.Body.Bytes(), &y)
	if !y.Ok || !y.Iptal || !y.Ayrildi || y.ID != a.AjanID || y.Ad != "Eski Laptop" {
		t.Fatalf("yanit: %#v", y)
	}
	ajan.mu.Lock()
	kod, turler := ajan.kod, append([]string(nil), ajan.turler...)
	ajan.mu.Unlock()
	if len(kod) != 8 || strings.Join(turler, ",") != protokol.TurDurdurmaKodu+","+protokol.TurKendiniKaldir {
		t.Fatalf("ajana giden gorevler: %v (kod uzunlugu %d)", turler, len(kod))
	}
	if ozet := o.m.depo.bul(a.AjanID); ozet == nil || ozet.Durum != protokol.DurumIptal {
		t.Fatalf("kimlik iptal edilmeli: %#v", ozet)
	}
	// Olaylar: veda (kaldirildi), iptal_edildi, kaldirildi (neden ayrildi).
	var gorulen []string
	son := time.After(3 * time.Second)
	for len(gorulen) < 20 {
		var ol protokol.Olay
		select {
		case ol = <-o.olay:
		case <-son:
		}
		if ol.Olay == "" {
			break
		}
		gorulen = append(gorulen, ol.Olay+":"+ol.Neden)
		if ol.Olay == protokol.OlayKaldirildi {
			if ol.Neden != protokol.KaldirmaAyrildi || ol.Ajan != a.AjanID || ol.Ad != "Eski Laptop" {
				t.Fatalf("kaldirildi olayi: %#v", ol)
			}
			break
		}
	}
	birlesik := strings.Join(gorulen, " ")
	if !strings.Contains(birlesik, "veda:kaldirildi") || !strings.Contains(birlesik, protokol.OlayIptalEdildi) || !strings.Contains(birlesik, "kaldirildi:ayrildi") {
		t.Fatalf("olaylar: %s", birlesik)
	}
	// Kod hicbir yerde gorunmez: yanit, gunluk, gorev dosyalari.
	bicimli := durdurmaKoduBicimle(kod)
	if strings.Contains(w.Body.String(), kod) || strings.Contains(w.Body.String(), bicimli) {
		t.Fatal("yanitta kod var")
	}
	g := gunluk()
	if strings.Contains(g, kod) || strings.Contains(g, bicimli) || !strings.Contains(g, "cihazdan kaldırıldı") {
		t.Fatalf("gunluk: %s", g)
	}
	dosyalar, _ := filepath.Glob(filepath.Join(o.m.ayar.VeriDizini, GorevlerKlasoru, "*.json"))
	if len(dosyalar) < 2 {
		t.Fatalf("iki gorev dosyasi beklenirdi: %v", dosyalar)
	}
	for _, d := range dosyalar {
		ham, _ := os.ReadFile(d)
		if bytes.Contains(ham, []byte(kod)) {
			t.Fatalf("gorev dosyasinda kod var: %s", d)
		}
	}
	// Iptal edilen ajan yeniden kaldirilamaz.
	if w := istekYap(o.m, "POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: a.AjanID}, o.m.yerelBaslik(), ""); w.Code != 404 {
		t.Fatalf("iptal edilen ajan 404 vermeli: %d", w.Code)
	}
}

func TestKendiniKaldirRedVeKapilar(t *testing.T) {
	o, _ := kaldirOrtami(t)

	t.Run("yetenek yoksa hic gorev gitmez", func(t *testing.T) {
		a := kaydet(t, o.m, "Eski Surum", "")
		c := o.baglan(t, a) // merhaba'da yetenek yok
		defer c.CloseNow()
		ajan := &kaldirAjani{davranis: "kabul"}
		ajan.calis(c)
		w := istekYap(o.m, "POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: a.AjanID}, o.m.yerelBaslik(), "")
		if w.Code != 409 || hataKodu(t, w) != protokol.HataYetenekYok {
			t.Fatalf("409 yetenek_yok beklenirdi: %d %s", w.Code, w.Body)
		}
		time.Sleep(100 * time.Millisecond)
		ajan.mu.Lock()
		defer ajan.mu.Unlock()
		if len(ajan.turler) != 0 || o.m.depo.bul(a.AjanID).Durum != protokol.DurumEtkin {
			t.Fatalf("gorev gitmemeli ve iptal olmamali: %v", ajan.turler)
		}
	})

	t.Run("cevrimdisi", func(t *testing.T) {
		a := kaydet(t, o.m, "Kapali PC", "")
		w := istekYap(o.m, "POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: a.AjanID}, o.m.yerelBaslik(), "")
		if w.Code != 409 || hataKodu(t, w) != protokol.HataCevrimdisi {
			t.Fatalf("409 cevrimdisi beklenirdi: %d %s", w.Code, w.Body)
		}
		if o.m.depo.bul(a.AjanID).Durum != protokol.DurumEtkin {
			t.Fatal("cevrimdisi ajan iptal edilmemeli")
		}
	})

	t.Run("ajan reddederse iptal yok", func(t *testing.T) {
		a := kaydet(t, o.m, "Ret PC", "")
		c := o.baglanBilgi(t, a, kaldirBilgi)
		defer c.CloseNow()
		(&kaldirAjani{davranis: "red"}).calis(c)
		w := istekYap(o.m, "POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: a.AjanID}, o.m.yerelBaslik(), "")
		if w.Code != 409 || hataKodu(t, w) != protokol.HataKodReddedildi {
			t.Fatalf("409 kod_reddedildi beklenirdi: %d %s", w.Code, w.Body)
		}
		if o.m.depo.bul(a.AjanID).Durum != protokol.DurumEtkin || o.m.baglantiBul(a.AjanID) == nil {
			t.Fatal("reddeden ajan iptal edilmemeli ve bagli kalmali")
		}
	})

	t.Run("kabul edip ayrilmayan ajan yine iptal edilir", func(t *testing.T) {
		eski := ayrilmaBeklemesi
		ayrilmaBeklemesi = 300 * time.Millisecond
		defer func() { ayrilmaBeklemesi = eski }()
		a := kaydet(t, o.m, "Inatci PC", "")
		c := o.baglanBilgi(t, a, kaldirBilgi)
		defer c.CloseNow()
		(&kaldirAjani{davranis: "kalir"}).calis(c)
		w := istekYap(o.m, "POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: a.AjanID}, o.m.yerelBaslik(), "")
		var y protokol.KendiniKaldirYaniti
		json.Unmarshal(w.Body.Bytes(), &y)
		if w.Code != 200 || !y.Iptal || y.Ayrildi {
			t.Fatalf("ayrilmadan iptal: %d %s", w.Code, w.Body)
		}
		if o.m.depo.bul(a.AjanID).Durum != protokol.DurumIptal {
			t.Fatal("kimlik iptal edilmeli")
		}
		bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) == nil }, "iptalden sonra baglanti dusmeli")
	})

	t.Run("genel gorev ucu kendini_kaldir kabul etmez", func(t *testing.T) {
		if w := istekYap(o.m, "POST", "/yerel/gorev", protokol.GorevIstegi{Tur: protokol.TurKendiniKaldir}, o.m.yerelBaslik(), ""); w.Code != 400 {
			t.Fatalf("/yerel/gorev kendini_kaldir reddetmeli: %d", w.Code)
		}
	})

	t.Run("ayni ajana es zamanli ikinci kaldirma", func(t *testing.T) {
		a := kaydet(t, o.m, "Cift PC", "")
		o.m.kaldiriliyor.Store(a.AjanID, struct{}{})
		defer o.m.kaldiriliyor.Delete(a.AjanID)
		c := o.baglanBilgi(t, a, kaldirBilgi)
		defer c.CloseNow()
		w := istekYap(o.m, "POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: a.AjanID}, o.m.yerelBaslik(), "")
		if w.Code != 409 || hataKodu(t, w) != protokol.HataKaldirmaSuruyor {
			t.Fatalf("409 kaldirma_suruyor beklenirdi: %d %s", w.Code, w.Body)
		}
	})
}
