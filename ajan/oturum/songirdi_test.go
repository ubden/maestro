package oturum

import (
	"bytes"
	"context"
	"encoding/json"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/oturumipc"
)

func TestGirdiSuzgeciMaestroGirdisiniAyiklar(t *testing.T) {
	t0 := time.Date(2026, 12, 11, 12, 0, 0, 0, time.UTC)
	s := &GirdiSuzgeci{}
	if g := s.Guncelle(time.Time{}, false, time.Time{}); !g.IsZero() {
		t.Fatal("okunamayan girdi bilinmiyor kalmali")
	}
	if g := s.Guncelle(t0, false, time.Time{}); !g.Equal(t0) {
		t.Fatalf("ilk gercek girdi alinmali: %v", g)
	}
	// Maestro'nun girdi gorevi suruyor: yeni girdi Maestro'nun sayilir.
	if g := s.Guncelle(t0.Add(30*time.Second), true, time.Time{}); !g.Equal(t0) {
		t.Fatalf("gorev surerken onceki deger kalmali: %v", g)
	}
	// Gorev t0+31'de bitti: pay (2 sn) icindeki girdi de Maestro'nun.
	bitis := t0.Add(31 * time.Second)
	if g := s.Guncelle(t0.Add(32*time.Second), false, bitis); !g.Equal(t0) {
		t.Fatalf("pay icindeki girdi ayiklanmali: %v", g)
	}
	// Paydan sonraki girdi kullanicinindir.
	if g := s.Guncelle(t0.Add(40*time.Second), false, bitis); !g.Equal(t0.Add(40 * time.Second)) {
		t.Fatalf("paydan sonraki girdi alinmali: %v", g)
	}
	// Geri giden deger (saat ayari) yok sayilir.
	if g := s.Guncelle(t0, false, time.Time{}); !g.Equal(t0.Add(40 * time.Second)) {
		t.Fatalf("eski deger yok sayilmali: %v", g)
	}
}

type tamponYazici struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (w *tamponYazici) Write(p []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	return w.b.Write(p)
}

func (w *tamponYazici) satirlar() []oturumipc.Ileti {
	w.mu.Lock()
	defer w.mu.Unlock()
	var l []oturumipc.Ileti
	for _, s := range strings.Split(strings.TrimSpace(w.b.String()), "\n") {
		if s == "" {
			continue
		}
		var m oturumipc.Ileti
		_ = json.Unmarshal([]byte(s), &m)
		l = append(l, m)
	}
	return l
}

func TestSonGirdiYayiniYalnizDegisinceYollar(t *testing.T) {
	var mu sync.Mutex
	degerler := []time.Time{time.UnixMilli(1_800_000_000_000), time.UnixMilli(1_800_000_000_400), time.UnixMilli(1_800_000_005_000), {}}
	i := 0
	oku := func() time.Time {
		mu.Lock()
		defer mu.Unlock()
		v := degerler[min(i, len(degerler)-1)]
		i++
		return v
	}
	w := &tamponYazici{}
	ctx, iptal := context.WithCancel(context.Background())
	bitti := make(chan struct{})
	go func() {
		sonGirdiYayini(ctx, oturumipc.YeniYazici(w), oku, 5*time.Millisecond)
		close(bitti)
	}()
	time.Sleep(80 * time.Millisecond)
	iptal()
	<-bitti
	l := w.satirlar()
	// ilk deger, +400 ms (yollanmaz), +5 sn, bilinmiyor (0)
	var ms []int64
	for _, m := range l {
		if m.T != oturumipc.TSonGirdi {
			t.Fatalf("beklenmeyen satir: %+v", m)
		}
		ms = append(ms, m.SonGirdi)
	}
	if len(ms) != 3 || ms[0] != 1_800_000_000_000 || ms[1] != 1_800_000_005_000 || ms[2] != 0 {
		t.Fatalf("yollanan degerler yanlis: %v", ms)
	}
}
