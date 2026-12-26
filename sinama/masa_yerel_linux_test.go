//go:build linux

package sinama

// SENSEI (2026-11-30): Linux ajaninin yerel masa bileti soketi, ucuca:
// gercek merkez kodu (masa tuneli acik) + gercek ajan istemcisi (bilet
// kaynagi) + ajan/masayerel'in GERCEK Unix soketi (SO_PEERCRED) + sahte
// panel (masa_test.go). Tarayicisiz istemci (SENSEI'de Python) gibi: soketten
// bilet alir, merkezin masa tuneline vekilsiz, X-Maestro-Bilet ile HTTP ve
// WebSocket acar. Unix soketi ve cekirdek kimligi yalniz Linux'ta oldugu icin
// bu dosya yalniz Linux'ta derlenir (CI'nin Linux isi kosar). Gercek panelin
// uid'li masa bagintisini kabul ettigi masa_yerel_test.go'dadir.

import (
	"bufio"
	"context"
	"log"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/masayerel"
	"github.com/ubden/maestro/protokol"
)

// tunelWS, masa tunelinin WebSocket adresidir (tarayicisiz istemcinin yaptigi gibi).
func tunelWS(t *testing.T, tunel, bilet string) *websocket.Conn {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	h := map[string][]string{protokol.BaslikBilet: {bilet}}
	c, _, err := websocket.Dial(ctx, "ws"+strings.TrimPrefix(tunel, "http")+"/ws", &websocket.DialOptions{HTTPHeader: h})
	if err != nil {
		t.Fatalf("tunel WebSocket'i: %v", err)
	}
	t.Cleanup(func() { c.CloseNow() })
	return c
}

func TestMasaYerelUctanUca(t *testing.T) {
	z := yeniMasaZinciri(t)
	// Servis (main_unix.go) yetenegi yalniz soket acikken ekler; burada soket
	// hemen asagida acildigi icin dogrudan eklenir.
	a := z.o.ajanBaslat("SENSEI", "", func(ay *istemci.Ayar) { ay.BilgiDuzenle = masayerel.YetenekEkle })
	uid := uint32(os.Getuid())
	yol := filepath.Join(t.TempDir(), "masa.sock")
	gunluk := &guvenliTampon{}
	srv, err := masayerel.Baslat(masayerel.Ayar{Yol: yol, Uid: uid, Kullanici: "sinama", Ajan: a.ist, Surum: "sinama-ajan", Gunluk: log.New(gunluk, "", 0)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = srv.Kapat() })
	ctx, iptal := context.WithTimeout(context.Background(), 60*time.Second)
	defer iptal()
	tunel := strings.TrimRight(a.kimlik.Merkez, "/") + protokol.MasaYolu
	uidMetni := strconv.FormatUint(uint64(uid), 10)

	t.Run("a: masa_yerel yetenegi merkezde gorunur", func(t *testing.T) {
		bekle(t, 10*time.Second, "masa_yerel yetenegi merkezde gorunmedi", func() bool {
			return slices.Contains(z.o.ajanBul(a.kimlik.AjanID).Bilgi.Yetenekler, protokol.YetenekMasaYerel)
		})
	})

	t.Run("b: durum ajanin kimligini ve tunel adresini verir", func(t *testing.T) {
		c, err := masayerel.Baglan(ctx, yol)
		if err != nil {
			t.Fatal(err)
		}
		defer c.Kapat()
		d, err := c.Durum(ctx)
		if err != nil {
			t.Fatal(err)
		}
		if d.AjanID != a.kimlik.AjanID || d.Ad != "SENSEI" || d.Bagli == nil || !*d.Bagli || d.Tunel != tunel || d.Oturum != uid {
			t.Fatalf("durum: %#v (tunel %s)", d, tunel)
		}
	})

	t.Run("c: biletle tunelden HTTP 200 ve WebSocket; baglanti kapaninca 401 ve 4011", func(t *testing.T) {
		c, err := masayerel.Baglan(ctx, yol)
		if err != nil {
			t.Fatal(err)
		}
		y, err := c.BiletIste(ctx, "")
		if err != nil {
			t.Fatal(err)
		}
		if y.Tunel != tunel || y.SureSn != protokol.MasaBiletOmruSn || y.Oturum != uid || y.AjanID != a.kimlik.AjanID {
			t.Fatalf("bilet yaniti: %#v", y)
		}
		if d, govde, _ := masaGet(t, y.Tunel+"/konsol.js", map[string]string{protokol.BaslikBilet: y.Bilet}); d != 200 || !strings.Contains(govde, "new WebSocket") {
			t.Fatalf("biletle konsol.js: %d", d)
		}
		ph := z.panel.son(t, "/konsol.js").baslik
		if ph.Get(protokol.BaslikMasa) != a.kimlik.AjanID || ph.Get(protokol.BaslikMasaOturum) != uidMetni || ph.Get(protokol.BaslikYerel) != sinamaPanelAnahtari {
			t.Fatalf("panelin gordugu basliklar (oturum = uid %s): %v", uidMetni, ph)
		}
		if strings.Contains(strings.Join(ph.Values(protokol.BaslikBilet), ""), "m1.") {
			t.Fatal("bilet panele gitmemeli")
		}
		ws := tunelWS(t, y.Tunel, y.Bilet)
		yankiSina(t, ws, "merhaba sensei")
		if p := z.panel.son(t, "/ws").baslik; p.Get(protokol.BaslikMasaOturum) != uidMetni {
			t.Fatalf("WebSocket'te panelin gordugu oturum: %v", p)
		}

		// Yenileme ayni ailede: acik WebSocket kapanmaz.
		y2, err := c.BiletIste(ctx, y.Bilet)
		if err != nil || y2.Bilet == y.Bilet {
			t.Fatalf("yenileme: %#v %v", y2, err)
		}
		yankiSina(t, ws, "yenilemeden sonra")
		if d, _, _ := masaGet(t, y.Tunel+"/konsol.js", map[string]string{protokol.BaslikBilet: y2.Bilet}); d != 200 {
			t.Fatalf("yenilenen biletle: %d", d)
		}

		// Istemci kopar: ajan merkezden o kullanicinin biletlerini iptal ettirir.
		_ = c.Kapat()
		ke := kapanisBekle(t, ws)
		if ke.Code != protokol.KapanisMasaBilet || ke.Reason != "oturum_ayrildi" {
			t.Fatalf("4011 oturum_ayrildi beklenirdi: %v", ke)
		}
		for _, b := range []string{y.Bilet, y2.Bilet} {
			if d, _, _ := masaGet(t, y.Tunel+"/konsol.js", map[string]string{protokol.BaslikBilet: b}); d != 401 {
				t.Fatalf("baglanti kapandiktan sonra bilet 401 almali: %d", d)
			}
		}
		if !strings.Contains(gunluk.String(), "bağlantı kapandı, biletler iptal ettirildi (uid "+uidMetni) {
			t.Fatalf("ajan gunlugu:\n%s", gunluk.String())
		}
	})

	t.Run("d: acik iptal istegi", func(t *testing.T) {
		c, err := masayerel.Baglan(ctx, yol)
		if err != nil {
			t.Fatal(err)
		}
		defer c.Kapat()
		y, err := c.BiletIste(ctx, "")
		if err != nil {
			t.Fatal(err)
		}
		if d, _, _ := masaGet(t, y.Tunel+"/konsol.js", map[string]string{protokol.BaslikBilet: y.Bilet}); d != 200 {
			t.Fatalf("iptalden once: %d", d)
		}
		if err := c.Iptal(ctx); err != nil {
			t.Fatal(err)
		}
		// Iptal cercevesi ajandan merkeze ayni WebSocket'ten gider; merkez onu
		// sirayla isler, yine de kisa bir pay birakilir.
		bekle(t, 5*time.Second, "iptal edilen bilet 401 almadi", func() bool {
			d, _, _ := masaGet(t, y.Tunel+"/konsol.js", map[string]string{protokol.BaslikBilet: y.Bilet})
			return d == 401
		})
	})

	t.Run("e: ajan belirteci sokete hic yazilmaz", func(t *testing.T) {
		c, err := net.Dial("unix", yol)
		if err != nil {
			t.Fatal(err)
		}
		defer c.Close()
		_ = c.SetDeadline(time.Now().Add(30 * time.Second))
		if _, err := c.Write([]byte(`{"t":"durum","istek":"1"}` + "\n" + `{"t":"masa_bilet_iste","istek":"2"}` + "\n")); err != nil {
			t.Fatal(err)
		}
		r := bufio.NewReader(c)
		var ham strings.Builder
		for i := 0; i < 2; i++ {
			satir, err := r.ReadString('\n')
			if err != nil {
				t.Fatal(err)
			}
			ham.WriteString(satir)
		}
		if !strings.Contains(ham.String(), `"bilet":"m1.`) || strings.Contains(ham.String(), a.kimlik.Belirtec) {
			t.Fatalf("soket yanitlarinda bilet olmali, ajan belirteci olmamali:\n%s", ham.String())
		}
		if strings.Contains(gunluk.String(), "m1.") || strings.Contains(gunluk.String(), a.kimlik.Belirtec) {
			t.Fatal("ajanin yerel masa gunlugunde bilet ya da belirtec olmamali")
		}
	})
}
