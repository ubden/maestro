//go:build windows

package ekran

import (
	"errors"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// Ondeki pencere yoneticiyse hata bunu soyler: "on plan kilidi" gibi yinelenen
// denemeyi cagiran bir hata donmez.
func TestOdakHatasi(t *testing.T) {
	if err := odakHatasi(false, false); !errors.Is(err, ErrOdakAlinamadi) {
		t.Errorf("olağan: %v", err)
	}
	hedef, onde := odakHatasi(true, true), odakHatasi(false, true)
	for _, err := range []error{hedef, onde} {
		if HataKodu(err) != protokol.HataYukseltilmis {
			t.Errorf("kod: %v", err)
		}
	}
	if hedef.Error() == onde.Error() {
		t.Error("hangi pencerenin yönetici olduğu anlaşılmıyor")
	}
}
