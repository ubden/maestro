package main

import (
	"bytes"
	"log"
	"strings"
	"testing"

	"github.com/ubden/maestro/sunucu/s3"
)

// S3 ayari ya da kimligi yoksa merkez dosya aktarimi olmadan calisir; yanlis
// ayar ise acilista soylenir.
func TestS3Depo(t *testing.T) {
	kimlikli := func(t *testing.T) {
		t.Setenv("AWS_ACCESS_KEY_ID", "SINAMA")
		t.Setenv("AWS_SECRET_ACCESS_KEY", "sinama-gizli")
	}
	for _, s := range []struct {
		ad       string
		kimlik   bool
		ayar     s3.Ayar
		acik     bool
		hata     bool
		gunlukte string
	}{
		{"kimlik yok", false, s3.Ayar{Adres: "https://s3.ornek.com", Kova: "ornek-kova"}, false, false, "AWS_ACCESS_KEY_ID"},
		{"ayar yok", true, s3.Ayar{Onek: s3.VarsayilanOnek}, false, false, "MAESTRO_S3_ENDPOINT"},
		{"kova yok", true, s3.Ayar{Adres: "https://s3.ornek.com"}, false, false, "MAESTRO_S3_BUCKET"},
		{"bolge yok", true, s3.Ayar{Adres: "https://s3.ornek.com", Kova: "ornek-kova"}, true, false, "https://s3.ornek.com/ornek-kova"},
		{"adres gecersiz", true, s3.Ayar{Adres: "s3.ornek.com", Kova: "ornek-kova"}, false, true, ""},
	} {
		t.Run(s.ad, func(t *testing.T) {
			t.Setenv("AWS_ACCESS_KEY_ID", "")
			t.Setenv("AWS_SECRET_ACCESS_KEY", "")
			if s.kimlik {
				kimlikli(t)
			}
			var g bytes.Buffer
			depo, err := s3Depo(s.ayar, log.New(&g, "", 0))
			if (err != nil) != s.hata || (depo != nil) != s.acik {
				t.Fatalf("depo %v, hata %v", depo != nil, err)
			}
			if !strings.Contains(g.String(), s.gunlukte) {
				t.Fatalf("gunluk: %q", g.String())
			}
			if strings.Contains(g.String(), "sinama-gizli") {
				t.Fatal("gizli deger gunluge yazilmamali")
			}
		})
	}
}

// Bos MAESTRO_ISTEMCI_IP_BASLIGI "basliga guvenme" demektir; varsayilana donmez.
func TestOrtamTanimliysa(t *testing.T) {
	if g := ortamTanimliysa("MAESTRO_SINAMA_YOK", "varsayilan"); g != "varsayilan" {
		t.Fatalf("tanimsiz: %q", g)
	}
	for _, d := range []string{"", " X-Real-Ip "} {
		t.Setenv("MAESTRO_SINAMA_VAR", d)
		if g := ortamTanimliysa("MAESTRO_SINAMA_VAR", "varsayilan"); g != strings.TrimSpace(d) {
			t.Fatalf("%q: %q", d, g)
		}
	}
}
