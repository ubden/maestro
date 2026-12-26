//go:build windows

package guncelleme

import (
	"errors"
	"syscall"
)

// Gecici Windows paylasim/kilit hatalari: bir virusten koruma (ornegin
// Defender) taramasi dosyayi kisa sure acik tuttugunda atomik yeniden
// adlandirma ve durum dosyasi yazimi bu hatalarla basarisiz olabilir. Bunlar
// gecicidir; kisa bir beklemeyle yeniden denenir. Baska (mantik) hatalar
// yeniden denenmez.
const (
	errErisimReddedildi = syscall.Errno(5)  // ERROR_ACCESS_DENIED
	errPaylasimIhlali   = syscall.Errno(32) // ERROR_SHARING_VIOLATION
	errKilitIhlali      = syscall.Errno(33) // ERROR_LOCK_VIOLATION
)

// geciciHata, hatanin gecici bir Windows paylasim/kilit hatasi olup olmadigini
// soyler (os.PathError / os.LinkError gibi sarmalayicilarin icindeki
// syscall.Errno'ya errors.Is ile bakar).
func geciciHata(err error) bool {
	return errors.Is(err, errErisimReddedildi) ||
		errors.Is(err, errPaylasimIhlali) ||
		errors.Is(err, errKilitIhlali)
}
