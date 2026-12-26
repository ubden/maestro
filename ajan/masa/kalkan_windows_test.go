//go:build windows

package masa

import "testing"

// Kancalar gercekten kurulup kaldirilir (girdi uretilmez: gercek fareye dokunulmaz); pencere sayisi sayilir.
func TestKalkanKancasiKurulurVeKalkar(t *testing.T) {
	kalkanAc()
	kurulu, _, hata := KalkanDurumu()
	kalkanAc() // ikinci masa (el penceresi)
	kalkanKapat()
	ikinci, _, _ := KalkanDurumu()
	kalkanKapat()
	sonra, _, _ := KalkanDurumu()
	if !kurulu {
		t.Fatalf("kalkan kurulmadı: %s", hata)
	}
	if !ikinci {
		t.Fatal("bir pencere hâlâ açıkken kalkan kalkmamalı")
	}
	if sonra {
		t.Fatal("son pencere kapanınca kalkan kalkmalı")
	}
	kalkanKapat() // fazladan kapatma zararsız
	if k, _, _ := KalkanDurumu(); k {
		t.Fatal("fazladan kapatma kalkanı açmamalı")
	}
}

func TestMasaPenceresiHaritadan(t *testing.T) {
	const sahte = uintptr(0x7ffe1234)
	if masaPenceresi(sahte) || masaPenceresi(0) {
		t.Fatal("kayıtsız pencere masa sayılmamalı")
	}
	pencereler.Store(sahte, &Pencere{})
	defer pencereler.Delete(sahte)
	if !masaPenceresi(sahte) {
		t.Fatal("kayıtlı masa penceresi tanınmalı")
	}
}
