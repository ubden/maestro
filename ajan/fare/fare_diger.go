//go:build !windows

package fare

import "time"

// Gercek, Windows disinda her cagrida ErrDesteklenmiyor veren surucudur.
func Gercek() Surucu { return desteksiz{} }

// GercekEl, Windows disinda her cagrida ErrDesteklenmiyor veren surucudur.
func GercekEl() Surucu { return desteksiz{} }

type desteksiz struct{}

func (desteksiz) Tasi(Nokta, Dikdortgen) error    { return ErrDesteklenmiyor }
func (desteksiz) Dugme(Dugme, bool) error         { return ErrDesteklenmiyor }
func (desteksiz) Tekerlek(int, int) error         { return ErrDesteklenmiyor }
func (desteksiz) Konum() (Nokta, error)           { return Nokta{}, ErrDesteklenmiyor }
func (desteksiz) SanalEkran() (Dikdortgen, error) { return Dikdortgen{}, ErrDesteklenmiyor }

// SanalEkran bu sistemde desteklenmez.
func SanalEkran() (Dikdortgen, error) { return Dikdortgen{}, ErrDesteklenmiyor }

// DPIBilgisi, Windows'taki DPI farkindaligi bilgisidir (burada bos).
type DPIBilgisi struct {
	Surec, IsParcacigi string
	SurecV2            bool
}

// DPIDurumu bu sistemde bos doner.
func DPIDurumu() DPIBilgisi { return DPIBilgisi{Surec: "yok", IsParcacigi: "yok"} }

// SinaYabanciOlay bu sistemde desteklenmez.
func SinaYabanciOlay() error { return ErrDesteklenmiyor }

// FareOlayi, kullanicinin fare etkinligidir.
type FareOlayi struct {
	Zaman   time.Time
	Tur     string
	Enjekte bool
	Nokta   Nokta
}

// DinleyiciAyari, Dinleyici'nin ayarlaridir.
type DinleyiciAyari struct {
	Kisayollar []Kisayol
	Yedekler   [][]Kisayol
	Fare       func(FareOlayi)
	Kisayol    func(sira int)
	Imza       uintptr
}

// Dinleyici bu sistemde yoktur.
type Dinleyici struct{}

// Dinle bu sistemde desteklenmez.
func Dinle(DinleyiciAyari) (*Dinleyici, error) { return nil, ErrDesteklenmiyor }

func (d *Dinleyici) KisayolHatasi(int) error { return ErrDesteklenmiyor }

// KayitliKisayol bu sistemde yoktur.
func (d *Dinleyici) KayitliKisayol(int) (Kisayol, bool) { return Kisayol{}, false }
func (d *Dinleyici) Sayac() (bizim, harici uint64)      { return 0, 0 }
func (d *Dinleyici) SonHarici() time.Time               { return time.Time{} }
func (d *Dinleyici) SinaKisayol(int) error              { return ErrDesteklenmiyor }
func (d *Dinleyici) Durdur()                            {}
