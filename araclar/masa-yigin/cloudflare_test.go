package main

import (
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"github.com/ubden/maestro/masatunel"
)

// TestRocketYazGercekSayfa: benzetim uretimde gorulen bicimi verir (her
// betik "<onek>-text/javascript" ya da "<onek>-module", sonda /cdn-cgi/
// yukleyicisi) ve vekilin iz denetimi bunu yakalar.
func TestRocketYazGercekSayfa(t *testing.T) {
	ham, err := os.ReadFile(filepath.Join(depoKoku(), "sunucu", "pi", "panel", "static", "index.html"))
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := masatunel.HTMLDonusmus(ham); ok {
		t.Fatal("panelin kendi sayfasinda degisiklik izi olmamali")
	}
	yeni := string(rocketYaz(ham))
	betikler := regexp.MustCompile(`<script\b[^>]*>`).FindAllString(yeni, -1)
	if len(betikler) < 3 {
		t.Fatalf("betik sayisi %d", len(betikler))
	}
	for _, b := range betikler[:len(betikler)-1] {
		if !strings.Contains(b, `type="`+rocketTuru+`-text/javascript"`) && !strings.Contains(b, `type="`+rocketTuru+`-module"`) {
			t.Errorf("yeniden yazilmamis betik: %s", b)
		}
	}
	if !strings.Contains(betikler[len(betikler)-1], "/cdn-cgi/scripts/7d0fa10a/cloudflare-static/rocket-loader.min.js") {
		t.Fatalf("yukleyici: %s", betikler[len(betikler)-1])
	}
	if _, ok := masatunel.HTMLDonusmus([]byte(yeni)); !ok {
		t.Fatal("vekilin iz denetimi benzetimi yakalamali")
	}
}
