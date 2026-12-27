package komut

import (
	"strings"
	"testing"
)

func TestGizliOku(t *testing.T) {
	t.Setenv("SINAMA_PAROLA", "ornek-deger")
	t.Setenv("SINAMA_BOS", "")
	if g, err := gizliOku("", "hostname"); g != nil || err != nil {
		t.Fatalf("bayraksiz: %v %v", g, err)
	}
	g, err := gizliOku(" SINAMA_PAROLA ", "net use $env:SINAMA_PAROLA")
	if err != nil || g["SINAMA_PAROLA"] != "ornek-deger" {
		t.Fatalf("okunmadi: %v %v", g, err)
	}
	for ad, komut := range map[string]string{"SINAMA_BOS": "x", "SINAMA_YOK": "x", "SINAMA_PAROLA": "net use ornek-deger", "SINAMA PAROLA": "x"} {
		_, err := gizliOku(ad, komut)
		if err == nil || strings.Contains(err.Error(), "ornek-deger") {
			t.Errorf("%s: hata beklenirdi, deger gecmemeli: %v", ad, err)
		}
	}
}
