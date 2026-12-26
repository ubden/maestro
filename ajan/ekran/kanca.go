package ekran

import "sync/atomic"

// Yakalama kancasi (bindirme): Yakala (Maestro'nun ekran
// goruntusu gorevi) goruntuyu almadan once kancayi cagirir, aldiktan sonra
// kancanin dondurdugu geri alma islevini. Oturum parcasi bunu el
// bindirmesini (masa.MaestroYakalamasi: WDA_EXCLUDEFROMCAPTURE) yakalama
// suresince gizlemek icin kurar: el iskeleti (kamera verisinin turevi)
// Maestro'ya giden ekran goruntusune girmesin. Sahibinin kendi ekran
// goruntusu ve ekran paylasimi etkilenmez. Kancasiz (nil) davranis eskisi gibi.
var yakalamaKancasi atomic.Pointer[func() (func(), int)]

// YakalamaKancasiKur, kancayi kurar (nil: kaldirir).
func YakalamaKancasiKur(f func() (geriAl func(), gizlenen int)) {
	if f == nil {
		yakalamaKancasi.Store(nil)
		return
	}
	yakalamaKancasi.Store(&f)
}

// yakalamaOncesi, kanca varsa cagirir ve geri alma islevini doner.
func yakalamaOncesi() func() {
	k := yakalamaKancasi.Load()
	if k == nil {
		return func() {}
	}
	geri, _ := (*k)()
	if geri == nil {
		return func() {}
	}
	return geri
}
