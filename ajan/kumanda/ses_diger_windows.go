//go:build windows && !amd64

package kumanda

import (
	"errors"

	"github.com/ubden/maestro/protokol"
)

// Core Audio cagrilari float argumani yazmacla gecirir; yalniz amd64'te
// sinandi. Diger mimarilerde ses tuslarina dusulur.
var errSesYok = errors.New("Core Audio bu mimaride kullanılmıyor (ses tuşlarına düşülür)")

func (gercek) Ses() (protokol.SesDurumu, error) { return protokol.SesDurumu{}, errSesYok }

func (gercek) SesAyarla(*int, *bool) (protokol.SesDurumu, error) {
	return protokol.SesDurumu{}, errSesYok
}
