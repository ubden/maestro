package aktarim

import (
	"bytes"
	"context"
	"errors"
	"net"
	"strings"
	"testing"
	"time"
)

// Hazir imzali adres (sorgudaki imza) hata metnine sizmaz.
func TestHataAdresiYazmaz(t *testing.T) {
	d, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	konak := d.Addr().String()
	d.Close() // kapali kapi
	eski := beklemeTabani
	beklemeTabani = time.Millisecond
	defer func() { beklemeTabani = eski }()

	adres := "http://" + konak + "/kova/gizli-ad?X-Amz-Signature=imza&X-Amz-Credential=kimlik"
	denetle := func(ad string, err error) {
		t.Helper()
		if err == nil {
			t.Fatalf("%s: kapalı kapıda hata beklenirdi", ad)
		}
		if m := err.Error(); strings.Contains(m, "X-Amz-") || strings.Contains(m, "?") || strings.Contains(m, "gizli-ad") {
			t.Errorf("%s: hata metni adresi yazdı: %s", ad, m)
		}
		if !strings.Contains(err.Error(), konak) {
			t.Errorf("%s: hata metni konağı söylemeli: %v", ad, err)
		}
		var ag net.Error
		if !errors.As(err, &ag) {
			t.Errorf("%s: iç ağ hatası korunmalı: %v", ad, err)
		}
	}
	_, _, err = Indir(context.Background(), nil, adres, &bytes.Buffer{}, nil)
	denetle("Indir", err)
	_, err = TekYukle(context.Background(), nil, adres, nil, bytes.NewReader([]byte("abc")), 3, nil)
	denetle("TekYukle", err)
	_, _, err = ParcaliYukle(context.Background(), nil, bytes.NewReader([]byte("abc")), 3, 3, func(int) (string, bool) { return adres, true }, nil)
	denetle("ParcaliYukle", err)

	iptalli, iptal := context.WithCancel(context.Background())
	iptal()
	if _, _, err = Indir(iptalli, nil, adres, &bytes.Buffer{}, nil); !errors.Is(err, context.Canceled) {
		t.Errorf("iptal hatası tanınmalı: %v", err)
	}
	// Cozulemeyen adresin kendisi de yazilmaz.
	_, _, err = Indir(context.Background(), nil, "http://ornek.com/%zz?X-Amz-Signature=imza", &bytes.Buffer{}, nil)
	if err == nil || strings.Contains(err.Error(), "X-Amz-") {
		t.Errorf("çözülemeyen adres yazıldı: %v", err)
	}
}
