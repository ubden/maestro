package masavekil

import (
	"context"
	"encoding/json"
	"log"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/coder/websocket"
)

const elOnayi = `{"t":"onay_yanit","id":"k1","karar":"izin","kaynak":"el","ozet":"o"}`

// TestDokunusKaniti: zorunlu kipte elle onay ancak masa penceresinde yeni bir
// gercek basma gorulduyse merkeze gider; reddetme, sesle onay ve oteki
// iletiler her zaman gider. izle kipi engellemez, yalniz gunluge yazar.
func TestDokunusKaniti(t *testing.T) {
	hic := func() time.Time { return time.Time{} }
	eski := func() time.Time { return time.Now().Add(-DokunusSuresi - time.Second) }
	yeni := func() time.Time { return time.Now().Add(-200 * time.Millisecond) }
	buyuk := `{"t":"onay_yanit","id":"k1","karar":"izin","kaynak":"el","ek":"` + strings.Repeat("a", 100<<10) + `"}`
	buyukSoz := `{"t":"kullanici","metin":"onay_yanit izin el ` + strings.Repeat("a", 100<<10) + `"}`
	for _, d := range []struct {
		ad, kip string
		dokunus func() time.Time
		ileti   string
		gider   bool
		gunluk  string
	}{
		{"zorunlu, basma yok", DokunusZorunlu, hic, elOnayi, false, "hiç görülmedi"},
		{"zorunlu, basma eski", DokunusZorunlu, eski, elOnayi, false, "REDDEDİLDİ"},
		{"zorunlu, basma yeni", DokunusZorunlu, yeni, elOnayi, true, "gerçek basma görüldü"},
		{"zorunlu, reddetme", DokunusZorunlu, hic, `{"t":"onay_yanit","id":"k1","karar":"ret","kaynak":"el"}`, true, ""},
		{"zorunlu, sesle onay", DokunusZorunlu, hic, `{"t":"onay_yanit","id":"k1","karar":"izin","kaynak":"ses"}`, true, ""},
		{"zorunlu, kaynak bildirilmemiş", DokunusZorunlu, hic, `{"t":"onay_yanit","id":"k1","karar":"izin"}`, false, "REDDEDİLDİ"},
		{"zorunlu, kaçışlı tür", DokunusZorunlu, hic, `{"t":"onay\u005fyanit","id":"k1","karar":"izin","kaynak":"el"}`, false, "REDDEDİLDİ"},
		{"zorunlu, yinelenen alan (son değer geçerli)", DokunusZorunlu, hic, `{"t":"onay_yanit","id":"k1","karar":"ret","karar":"izin","kaynak":"el"}`, false, "REDDEDİLDİ"},
		{"zorunlu, büyük harfli alan örtmez", DokunusZorunlu, hic, `{"t":"onay_yanit","id":"k1","karar":"izin","KARAR":"ret","kaynak":"el","Kaynak":"ses"}`, false, "REDDEDİLDİ"},
		{"zorunlu, 64 KiB üstü onay", DokunusZorunlu, hic, buyuk, false, "REDDEDİLDİ"},
		{"zorunlu, içinde onay_yanit geçen uzun söz", DokunusZorunlu, hic, buyukSoz, true, ""},
		{"zorunlu, öteki ileti", DokunusZorunlu, hic, `{"t":"kes"}`, true, ""},
		{"bilinmeyen kip zorunlu sayılır", "zorunluu", hic, elOnayi, false, "REDDEDİLDİ"},
		{"izle, basma yok", DokunusIzle, hic, elOnayi, true, "kip izle, onay iletildi"},
		{"izle, basma var", DokunusIzle, yeni, elOnayi, true, "gerçek basma görüldü"},
		{"boş kip izle sayılır", "", hic, elOnayi, true, "kip izle, onay iletildi"},
		{"kapalı", DokunusKapali, hic, elOnayi, true, ""},
	} {
		t.Run(d.ad, func(t *testing.T) {
			g := &kilitliYazici{}
			m := yeniSahteMerkez(t)
			v, _ := vekilKur(t, m, func(a *Ayar, k *sahteKaynak) {
				a.Dokunus, a.Gunluk, k.dokunus = d.dokunus, log.New(g, "", 0), d.kip
			})
			ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
			defer iptal()
			c, _, err := websocket.Dial(ctx, "ws://"+v.host+"/"+v.onek+"/ws", nil)
			if err != nil {
				t.Fatal(err)
			}
			defer c.CloseNow()
			c.SetReadLimit(1 << 20)
			if err := c.Write(ctx, websocket.MessageText, []byte(d.ileti)); err != nil {
				t.Fatal(err)
			}
			_, y, err := c.Read(ctx)
			if err != nil {
				t.Fatal(err)
			}
			if d.gider {
				if string(y) != "yanki:"+d.ileti {
					t.Fatalf("merkeze aynen gitmeliydi: %.200s", y)
				}
			} else {
				var r map[string]string
				if err := json.Unmarshal(y, &r); err != nil || r["t"] != "masa_onay_red" || r["id"] != "k1" || r["kod"] != "dokunus" || r["metin"] == "" {
					t.Fatalf("sayfa masa_onay_red almalı: %.200s", y)
				}
				// Merkeze hic gitmedi: sonraki yanki bir sonraki iletinindir.
				if err := c.Write(ctx, websocket.MessageText, []byte(`{"t":"kes"}`)); err != nil {
					t.Fatal(err)
				}
				if _, y, err := c.Read(ctx); err != nil || string(y) != `yanki:{"t":"kes"}` {
					t.Fatalf("reddedilen onay merkeze gitmiş: %.200s %v", y, err)
				}
			}
			if s := g.String(); d.gunluk != "" && !strings.Contains(s, d.gunluk) || d.gunluk == "" && strings.Contains(s, "elle onay") {
				t.Fatalf("günlük %q beklenirdi: %s", d.gunluk, s)
			}
		})
	}
}

// TestDokunusAyristirilamayan: JSON olmayan metin zorunlu kipte gecmez (panelle
// farkli okunabilir), ikili ileti gecer (panel yalniz metin okur).
func TestDokunusAyristirilamayan(t *testing.T) {
	v := &Vekil{ayar: Ayar{Dokunus: func() time.Time { return time.Time{} }}}
	if gecir, yanit := v.dokunusSuz(DokunusZorunlu, websocket.MessageText, []byte(`{"t":"onay_yanit","karar":"izin","x":NaN}`)); gecir || !json.Valid(yanit) {
		t.Fatalf("ayrıştırılamayan ileti: %v %s", gecir, yanit)
	}
	if gecir, _ := v.dokunusSuz(DokunusZorunlu, websocket.MessageBinary, []byte(elOnayi)); !gecir {
		t.Fatal("ikili ileti geçmeli")
	}
}

// TestDokunusKipiYeniBiletle: acik baglantida kip degisikligi yeni biletle gecerli olur.
func TestDokunusKipiYeniBiletle(t *testing.T) {
	var n atomic.Int32
	v := &Vekil{ayar: Ayar{Dokunus: func() time.Time { n.Add(1); return time.Time{} }}}
	v.bilet = &etkinBilet{Bilet: Bilet{Deger: "b", DokunusKaniti: DokunusZorunlu}}
	if gecir, _ := v.dokunusSuz(DokunusIzle, websocket.MessageText, []byte(elOnayi)); gecir || n.Load() != 1 {
		t.Fatalf("yeni biletin kipi geçerli olmalı: %v", gecir)
	}
}
