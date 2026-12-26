//go:build windows

package sinama

// Asama 7.3 masa tuneli, Windows zinciri: onplan servisi (gercek servis kodu,
// bu surecte) + oturum borusu + oturum parcasi (ayri surec; sinama ikilisi)
// icinde calisan tepsi vekili + gercek merkez + sahte panel. Parca, servisten
// gelen ham boru trafigini dosyaya kaydeder; ajan belirtecinin o trafikte hic
// bulunmadigi denetlenir.

import (
	"context"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
)

// masaServisi, ajani onplan servisiyle baslatir; servisin oturum parcasi masa
// vekilini acar. Vekilin adresini ve boru kaydi dosyasini dondurur.
func masaServisi(t *testing.T, z *masaZinciri, a *calisanAjan, masaKapali bool) (*calisanServis, string, string) {
	t.Helper()
	dizin := t.TempDir()
	adresDosyasi := filepath.Join(dizin, "vekil.txt")
	kayit := filepath.Join(dizin, "boru.kayit")
	cs := servisBaslat(t, a, func(s *servis.Ayar) {
		s.MasaKapali = masaKapali
		onceki := s.YardimciKomutu
		s.YardimciKomutu = func(onek string) *exec.Cmd {
			c := onceki(onek)
			c.Env = append(c.Env, "MAESTRO_SINAMA_MASA_VEKIL="+adresDosyasi, "MAESTRO_SINAMA_BORU_KAYIT="+kayit)
			return c
		}
	})
	z.o.cevrimiciBekle(a.kimlik.AjanID, true)
	cs.parcaBekle(t, 0)
	var adres string
	bekle(t, 30*time.Second, "parcadaki vekil adresini yazmadi", func() bool {
		b, err := os.ReadFile(adresDosyasi)
		adres = string(b)
		return err == nil && strings.HasPrefix(adres, "http://127.0.0.1:")
	})
	return cs, adres, kayit
}

// kokenOf, vekil adresinin kokenidir (http://127.0.0.1:<port>).
func kokenOf(adres string) string {
	i := strings.Index(adres[len("http://"):], "/")
	return adres[:len("http://")+i]
}

func TestMasaTuneliServisBorusuUzerinden(t *testing.T) {
	z := yeniMasaZinciri(t)
	a := z.o.ajanKaydet("Servis Masa", "")
	_, adres, kayit := masaServisi(t, z, a, false)
	koken := kokenOf(adres)

	// a: statik dosya zincirin tamamindan (sayfa -> parcadaki vekil -> merkez -> panel).
	d, govde, h := masaGet(t, adres+"?masa=1", nil)
	if d != 200 || !strings.Contains(govde, "<title>Maestro</title>") {
		t.Fatalf("sayfa: %d %q", d, govde)
	}
	var cerez string
	for _, c := range (&http.Response{Header: h}).Cookies() {
		if c.Name == masavekil.CerezAdi {
			cerez = c.Value
		}
	}
	if cerez == "" {
		t.Fatal("giris sayfasi oturum cerezi koymali")
	}
	if d, _, _ := masaGet(t, adres+"konsol.js", nil); d != 200 {
		t.Fatalf("konsol.js: %d", d)
	}

	// b: sayfanin mutlak /ws yolu, cerez ve Origin ile.
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Second)
	defer iptal()
	hh := http.Header{}
	hh.Set("Origin", koken)
	hh.Set("Cookie", masavekil.CerezAdi+"="+cerez)
	c, _, err := websocket.Dial(ctx, strings.Replace(koken, "http://", "ws://", 1)+"/ws", &websocket.DialOptions{HTTPHeader: hh})
	if err != nil {
		t.Fatalf("WebSocket: %v", err)
	}
	defer c.CloseNow()
	yankiSina(t, c, "servis uzerinden merhaba")

	// c: panel ajan kimligini, DOGRULANMIS oturumu ve yerel anahtari gordu.
	for _, hedef := range []string{"/?masa=1", "/ws"} {
		ph := z.panel.son(t, hedef).baslik
		if ph.Get(protokol.BaslikMasa) != a.kimlik.AjanID || ph.Get(protokol.BaslikYerel) != sinamaPanelAnahtari ||
			ph.Get(protokol.BaslikMasaOturum) != strconv.FormatUint(uint64(oturumipc.GecerliOturum()), 10) {
			t.Fatalf("%s: panelin gordugu basliklar: %v", hedef, ph)
		}
		if ph.Get("Cookie") != "" || ph.Get(protokol.BaslikBilet) != "" || ph.Get("Origin") != "" {
			t.Fatalf("%s: panel cerez, bilet ya da Origin gormemeli: %v", hedef, ph)
		}
	}

	// i: onek bilinmeden vekil kullanilamaz.
	onceki := z.masaya.Load()
	if d, _, _ := masaGet(t, koken+"/konsol.js", nil); d != 404 {
		t.Fatalf("oneksiz istek 404 almali: %d", d)
	}
	if z.masaya.Load() != onceki {
		t.Fatal("oneksiz istek merkeze gitmemeli")
	}

	// j: ajan belirteci kullanici oturumundaki parcaya inen boru trafiginde yok.
	c.Close(websocket.StatusNormalClosure, "")
	var trafik string
	bekle(t, 10*time.Second, "boru kaydi bilet yanitini icermeli", func() bool {
		b, _ := os.ReadFile(kayit)
		trafik = string(b)
		return strings.Contains(trafik, `"t":"masa_bilet"`) && strings.Contains(trafik, `"bilet":"m1.`)
	})
	if !strings.Contains(trafik, `"t":"hosgeldin"`) || !strings.Contains(trafik, `"t":"durum"`) {
		t.Fatalf("kayit servisten gelen butun satirlari icermeli:\n%.2000s", trafik)
	}
	if strings.Contains(trafik, a.kimlik.Belirtec) {
		t.Fatal("ajan belirteci oturum borusuna inmemeli")
	}
	if !strings.Contains(trafik, `"merkez":"`+a.kimlik.Merkez) {
		t.Fatalf("bilet yaniti merkez adresini tasimali:\n%.2000s", trafik)
	}
	// Merkezin ve servisin gunluklerinde bilet yok.
	for _, satir := range strings.Split(trafik, "\n") {
		if i := strings.Index(satir, `"bilet":"`); i >= 0 {
			bilet := satir[i+len(`"bilet":"`):]
			bilet = bilet[:strings.IndexByte(bilet, '"')]
			gizli := bilet[strings.LastIndexByte(bilet, '.')+1:]
			if strings.Contains(z.o.merkezGunluk.String(), gizli) {
				t.Fatal("merkez gunlugunde bilet olmamali")
			}
		}
	}
}

func TestMasaTuneliServisteKapali(t *testing.T) {
	z := yeniMasaZinciri(t)
	a := z.o.ajanKaydet("Kapali Masa", "")
	_, adres, kayit := masaServisi(t, z, a, true)
	if d, _, _ := masaGet(t, adres, nil); d != 503 {
		t.Fatalf("masa kapali serviste vekil 503 vermeli: %d", d)
	}
	if n := z.masaya.Load(); n != 0 {
		t.Fatalf("merkezin masa agacina istek gitmemeli: %d", n)
	}
	b, _ := os.ReadFile(kayit)
	if !strings.Contains(string(b), `"hata":"masa_kapali"`) || strings.Contains(string(b), `"bilet":"`) {
		t.Fatalf("servis masa_kapali ile yanitlamali, bilet vermemeli:\n%.2000s", b)
	}
	if strings.Contains(z.o.merkezGunluk.String(), "masa bileti verildi") {
		t.Fatal("merkeze bilet istegi gitmemeli")
	}
}
