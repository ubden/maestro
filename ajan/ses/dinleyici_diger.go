//go:build !(windows && (amd64 || arm64))

package ses

// Dinleyici, Windows disinda yer tutucudur; Baslat ErrDesteklenmiyor doner.
// Algilayici her sistemde kullanilabilir.
type Dinleyici struct{}

// Baslat bu sistemde desteklenmez.
func Baslat(DinleyiciAyari) (*Dinleyici, error) { return nil, ErrDesteklenmiyor }

// Aygitlar bu sistemde desteklenmez.
func Aygitlar() ([]AygitBilgisi, error) { return nil, ErrDesteklenmiyor }

func (d *Dinleyici) Duraklat()    {}
func (d *Dinleyici) Surdur()      {}
func (d *Dinleyici) Durdur()      {}
func (d *Dinleyici) Durum() Durum { return Durum{SonHata: ErrDesteklenmiyor.Error()} }
