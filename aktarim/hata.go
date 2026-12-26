package aktarim

import (
	"errors"
	"net/url"
)

// AdressizHata, net/http hatasindan adresi cikarir: Go'nun *url.Error metni
// istenen adresin tamamini yazar; hazir imzali adreste bu, suresi dolana dek
// o nesneyi okutan ya da yazdiran imzadir ve gorev ciktisina, gunluge ve
// modele gider. Metin "<islem> <konak>: <ic hata>" olur; ic hata Unwrap ile
// korunur (errors.Is, errors.As). *url.Error icermeyen hata aynen doner.
func AdressizHata(err error) error {
	var ue *url.Error
	if !errors.As(err, &ue) {
		return err
	}
	konak := "adres"
	if u, perr := url.Parse(ue.URL); perr == nil && u.Host != "" {
		konak = u.Host
	}
	return &adressizHata{islem: ue.Op, konak: konak, ic: AdressizHata(ue.Err)}
}

type adressizHata struct {
	islem, konak string
	ic           error
}

func (h *adressizHata) Error() string { return h.islem + " " + h.konak + ": " + h.ic.Error() }
func (h *adressizHata) Unwrap() error { return h.ic }
