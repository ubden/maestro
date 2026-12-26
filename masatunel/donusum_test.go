package masatunel

import "testing"

func TestDonusumYok(t *testing.T) {
	for _, d := range [][2]string{
		{"", "no-transform"},
		{"no-store", "no-store, no-transform"},
		{"public, max-age=86400", "public, max-age=86400, no-transform"},
		{"no-store, No-Transform", "no-store, No-Transform"},
	} {
		if g := DonusumYok(d[0]); g != d[1] {
			t.Errorf("DonusumYok(%q) = %q; beklenen %q", d[0], g, d[1])
		}
	}
}

func TestOzetliTurVeIzler(t *testing.T) {
	for tur, ok := range map[string]bool{
		"text/html; charset=utf-8": true, "text/javascript": true, "application/javascript; charset=utf-8": true,
		"application/json": false, "application/wasm": false, "image/png": false, "": false, "bozuk;;": false,
	} {
		if OzetliTur(tur) != ok {
			t.Errorf("OzetliTur(%q) != %v", tur, ok)
		}
	}
	if OzetDegeri([]byte("abc")) != "sha256=ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" {
		t.Error("ozet degeri")
	}
	// Rocket Loader'in bicimi (Cloudflare'in yeniden yazdigi sayfa).
	rl := `<script type="4f3c2a1b9d8e7f6a5b4c3d2e-text/javascript">x()</script><script src="app.js" type="4f3c2a1b9d8e7f6a5b4c3d2e-module"></script>` +
		`<script src="/cdn-cgi/scripts/7d0fa10a/cloudflare-static/rocket-loader.min.js" data-cf-settings="4f3c2a1b9d8e7f6a5b4c3d2e-|49" defer></script>`
	if iz, ok := HTMLDonusmus([]byte(rl)); !ok || iz == "" {
		t.Fatal("Rocket Loader izi bulunmali")
	}
	temiz := `<!doctype html><script>if (/(^|&)masa=1(&|$)/.test(location.search.slice(1))) {}</script><script type="module" src="konsol.js"></script>`
	if iz, ok := HTMLDonusmus([]byte(temiz)); ok {
		t.Fatalf("degismemis sayfada iz olmamali: %q", iz)
	}
}
