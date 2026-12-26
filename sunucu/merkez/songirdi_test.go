package merkez

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// 0.7.23: nabizdaki son kullanici girdisi ajan ozetine bilgi.son_girdi(_sn)
// olarak gelir; ajanin bilgi cercevesindeki ayni alanlar yok sayilir; alansiz
// nabiz (eski ajan, parca yok) degeri bilinmiyor yapar.
func TestNabizSonGirdi(t *testing.T) {
	m := sinamaMerkezi(t)
	sunucu := httptest.NewServer(m.Isleyici())
	defer sunucu.Close()
	a := kaydet(t, m, "Ana PC", "")
	c, _, err := wsBaglan(t, sunucu.URL, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatal(err)
	}
	defer c.CloseNow()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	yaz := func(msj protokol.Mesaj) {
		t.Helper()
		v, _ := protokol.Kodla(msj)
		if err := c.Write(ctx, websocket.MessageText, v); err != nil {
			t.Fatal(err)
		}
	}
	yaz(&protokol.Merhaba{Surum: "0.7.23", Protokol: 1, Bilgi: protokol.Bilgi{OS: "windows"}})
	if _, _, err := c.Read(ctx); err != nil {
		t.Fatalf("hosgeldin gelmedi: %v", err)
	}
	go func() {
		for {
			if _, _, err := c.Read(ctx); err != nil {
				return
			}
		}
	}()
	ozet := func() protokol.AjanOzeti {
		t.Helper()
		w := istekYap(m, "GET", "/yerel/ajan/"+a.AjanID, nil, m.yerelBaslik(), "")
		var o protokol.AjanOzeti
		if err := json.Unmarshal(w.Body.Bytes(), &o); err != nil {
			t.Fatalf("ozet okunamadi: %s", w.Body)
		}
		return o
	}

	// Ajan bilgi cercevesinde son girdi yollasa da merkez almaz.
	sahte, sahteSn := time.Now().UTC(), int64(1)
	yaz(&protokol.BilgiMesaji{Bilgi: protokol.Bilgi{OS: "windows", Host: "pc", SonGirdi: &sahte, SonGirdiSn: &sahteSn}})
	bekle(t, func() bool { return ozet().Bilgi.Host == "pc" }, "bilgi islenmedi")
	if o := ozet(); o.Bilgi.SonGirdi != nil || o.Bilgi.SonGirdiSn != nil {
		t.Fatalf("bilgi cercevesindeki son girdi yok sayilmaliydi: %+v", o.Bilgi)
	}
	if k := m.depo.bul(a.AjanID); k.Bilgi.SonGirdi != nil || k.Bilgi.SonGirdiSn != nil {
		t.Fatal("son girdi kayda yazilmamali")
	}

	sn := int64(42)
	yaz(&protokol.Nabiz{Yuk: &protokol.NabizYuku{SonGirdiSn: &sn}})
	bekle(t, func() bool { return ozet().Bilgi.SonGirdiSn != nil }, "son girdi ozete gelmedi")
	o := ozet()
	if *o.Bilgi.SonGirdiSn < 42 || *o.Bilgi.SonGirdiSn > 45 || o.Bilgi.SonGirdi == nil {
		t.Fatalf("son girdi yanlis: %+v", o.Bilgi)
	}
	if fark := time.Since(*o.Bilgi.SonGirdi); fark < 41*time.Second || fark > 46*time.Second {
		t.Fatalf("son girdi ani yanlis: %v once", fark)
	}

	// Bozuk deger ve alansiz nabiz: bilinmiyor.
	for _, y := range []*protokol.NabizYuku{{SonGirdiSn: i64(-5)}, {SonGirdiSn: &sn}, {GorevSayisi: 1}} {
		yaz(&protokol.Nabiz{Yuk: y})
	}
	bekle(t, func() bool { return ozet().Bilgi.SonGirdiSn == nil }, "alansiz nabiz son girdiyi temizlemeliydi")

	// Yuksuz nabiz degeri degistirmez.
	yaz(&protokol.Nabiz{Yuk: &protokol.NabizYuku{SonGirdiSn: i64(3)}})
	bekle(t, func() bool { return ozet().Bilgi.SonGirdiSn != nil }, "son girdi gelmedi")
	yaz(&protokol.Nabiz{})
	time.Sleep(100 * time.Millisecond)
	if ozet().Bilgi.SonGirdiSn == nil {
		t.Fatal("yuksuz nabiz son girdiyi silmemeli")
	}
}

func i64(v int64) *int64 { return &v }
