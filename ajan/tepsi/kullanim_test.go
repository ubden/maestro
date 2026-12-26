package tepsi

import (
	"strings"
	"testing"
	"time"
)

func TestKullanimMetinleri(t *testing.T) {
	d, e := kullanimMetinleri(nil)
	if d != "Maestro bu bilgisayarı kullanmıyor" || e != "Son ekran görüntüsü: -" || kullanimIpucu(nil) != "" {
		t.Fatalf("boş: %q %q", d, e)
	}
	g := &KullanimGosterim{Kullaniyor: true, Tur: "kisayol", Ozet: "yaz: 12 karakter (metin gizli)"}
	if d, _ := kullanimMetinleri(g); d != "● Maestro bu bilgisayarı kullanıyor (kısayol)" || kullanimIpucu(g) != "Maestro bu bilgisayarı kullanıyor" {
		t.Fatalf("kullanıyor: %q", d)
	}
	simdi := time.Now()
	g = &KullanimGosterim{SonGirdi: simdi, SonEkran: simdi, EkranAlani: "monitör 2"}
	d, e = kullanimMetinleri(g)
	if !strings.HasPrefix(d, "Maestro son kullanım: ") || !strings.HasSuffix(e, " · monitör 2") || !strings.HasPrefix(kullanimIpucu(g), "ekran görüntüsü alındı ") {
		t.Fatalf("son: %q %q %q", d, e, kullanimIpucu(g))
	}
	if kullanimIpucu(&KullanimGosterim{SonEkran: simdi.Add(-time.Hour)}) != "" {
		t.Error("eski ekran görüntüsü ipucunda kalmamalı")
	}
}
