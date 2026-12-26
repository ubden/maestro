package ekran

import "testing"

// TestYakalamaKancasi (bindirme): kanca kurulunca Yakala'dan once cagrilir,
// geri alma islevi yakalamadan sonra; kanca kaldirilinca hicbir sey.
func TestYakalamaKancasi(t *testing.T) {
	defer YakalamaKancasiKur(nil)
	var iz []string
	YakalamaKancasiKur(func() (func(), int) {
		iz = append(iz, "gizle")
		return func() { iz = append(iz, "geri") }, 1
	})
	geri := yakalamaOncesi()
	iz = append(iz, "yakala")
	geri()
	if len(iz) != 3 || iz[0] != "gizle" || iz[1] != "yakala" || iz[2] != "geri" {
		t.Fatalf("sıra: %v", iz)
	}
	YakalamaKancasiKur(nil)
	iz = nil
	yakalamaOncesi()()
	if len(iz) != 0 {
		t.Fatalf("kanca kaldırıldı ama çağrıldı: %v", iz)
	}
	YakalamaKancasiKur(func() (func(), int) { return nil, 0 })
	yakalamaOncesi()() // nil geri alma: panik yok
}
