package sinama

// SENSEI (2026-11-30): Linux ajaninin yerel masa bileti, merkezde ve GERCEK
// panelde (sunucu/pi/panel/panel.py) degisiklik gerektirmeden kabul edilir.
// Bilet oturum alani olarak bileti alan surecin uid'ini (ornek 1000) tasir;
// merkez bunu isletim sistemine bakmadan X-Maestro-Masa-Oturum'a yazar, panel
// masa.sinifla ile (OTURUM_RE = [0-9]{1,10}, <= 2^32-1) masa bagintisi sayar.
// Tarayicisiz istemci gibi vekilsiz, X-Maestro-Bilet ile baglanilir. Unix
// soketi gerektirmedigi icin her isletim sisteminde kosar; aiohttp'li Python
// yoksa atlanir (gercekPanelBaslat).

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

func TestMasaYerelOturumuGercekPanel(t *testing.T) {
	p := gercekPanelBaslat(t)
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.MasaPanel = p.adres()
		a.MasaPanelAnahtarDosyasi = p.anahtar
		a.MasaDenetimAraligi = 50 * time.Millisecond
	})
	a := o.ajanBaslat("SENSEI", "")
	const uid = 1000 // Pi OS'ta ilk kullanicinin (ubden) uid'i
	ctx, iptal := context.WithTimeout(context.Background(), 30*time.Second)
	defer iptal()
	y, err := a.ist.MasaBiletIste(ctx, uid, "")
	if err != nil || y.Hata != "" || y.Bilet == "" {
		t.Fatalf("Linux ajanina (oturum = uid) bilet verilmeli: %#v %v", y, err)
	}
	tunel := strings.TrimRight(a.kimlik.Merkez, "/") + protokol.MasaYolu
	baslik := map[string]string{protokol.BaslikBilet: y.Bilet}

	// /masa/ayar yalniz masa sinifina acik (degilse 403): 200 ve ayar donmesi
	// panelin uid'li istegi masa bagintisi saydigini gosterir.
	d, govde, _ := masaGet(t, tunel+"/masa/ayar", baslik)
	if d != 200 || strings.TrimSpace(govde) != `{"dinleme": true, "hassasiyet": 5, "izinler": {"masa": true, "dinleme": true, "el": true, "ogretme": false}}` {
		t.Fatalf("masa/ayar: %d %s", d, govde)
	}
	if p.gunlukVar(t, "anahtar olmadan geldi") || p.gunlukVar(t, "biçimi geçersiz") {
		t.Fatal("panel istegi reddetmemeli (masa sinifi)")
	}

	// Masa WebSocket'i: panel baglaninca masa_durum'da ajani ve oturumu (uid) yazar.
	h := map[string][]string{protokol.BaslikBilet: {y.Bilet}}
	c, _, err := websocket.Dial(ctx, "ws"+strings.TrimPrefix(tunel, "http")+"/ws", &websocket.DialOptions{HTTPHeader: h})
	if err != nil {
		t.Fatalf("masa WebSocket'i: %v", err)
	}
	defer c.CloseNow()
	w := &masaWS{t: t, c: c}
	md := w.bekle("masa_durum", map[string]any{"oturum": float64(uid)}, nil)
	if md["ajan"] != a.kimlik.AjanID {
		t.Fatalf("masa_durum: %v", md)
	}
	if !p.gunlukVar(t, "masa bağlantısı açıldı: ajan="+a.kimlik.AjanID, "oturum=1000") {
		t.Fatal("panel gunlugunde uid'li masa baglantisi olmali")
	}

	// Oturum iptali (yerel soketin kopunca yaptigi) bileti dusurur.
	if err := a.ist.MasaBiletIptal(uid); err != nil {
		t.Fatal(err)
	}
	bekle(t, 5*time.Second, "iptal edilen bilet 401 almadi", func() bool {
		d, _, _ := masaGet(t, tunel+"/masa/ayar", baslik)
		return d == 401
	})
}
