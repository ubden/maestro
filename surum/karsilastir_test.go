package surum

import "testing"

func TestKarsilastir(t *testing.T) {
	denemeler := []struct {
		a, b string
		c    int
		ok   bool
	}{
		{"0.3.0", "0.4.0", -1, true},
		{"0.4.0", "0.3.0", 1, true},
		{"0.4.0", "0.4.0", 0, true},
		{"v1.2.3", "1.2.3", 0, true},
		{"1.10.0", "1.9.9", 1, true},
		{"1.0.0-alpha", "1.0.0", -1, true},
		{"1.0.0-alpha", "1.0.0-alpha.1", -1, true},
		{"1.0.0-alpha.1", "1.0.0-alpha.beta", -1, true},
		{"1.0.0-beta.2", "1.0.0-beta.11", -1, true},
		{"1.0.0-rc.1", "1.0.0", -1, true},
		{"0.0.0-a", "0.0.0-b", -1, true},
		{"1.0.0+derleme", "1.0.0", 0, true},
		{"gelistirme", "0.4.0", 0, false},
		{"0.4", "0.4.0", 0, false},
		{"01.2.3", "1.2.3", 0, false},
		{"1.2.3-", "1.2.3", 0, false},
		{"1.2.3-a..b", "1.2.3", 0, false},
	}
	for _, d := range denemeler {
		c, ok := Karsilastir(d.a, d.b)
		if c != d.c || ok != d.ok {
			t.Errorf("Karsilastir(%q,%q) = %d,%v; beklenen %d,%v", d.a, d.b, c, ok, d.c, d.ok)
		}
	}
}

func TestGelistirme(t *testing.T) {
	for s, beklenen := range map[string]bool{
		"gelistirme": true, "0.0.0-a": true, "0.0.0-sinama.1": true,
		"0.4.0": false, "0.0.0": false, "1.0.0-gelistirme": false, "": false, "Gelistirme": false,
	} {
		if Gelistirme(s) != beklenen {
			t.Errorf("Gelistirme(%q) = %v", s, !beklenen)
		}
	}
}
