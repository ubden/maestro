//go:build !windows

package klavye

import "time"

// Gercek, Windows disinda her cagrida ErrDesteklenmiyor veren surucudur.
// Linux icin sonraki adim: X11'de XTest (XTestFakeKeyEvent) ya da uinput
// (/dev/uinput, root ya da input grubu); Wayland'de yalniz uinput ya da
// masaustunun uzak masaustu portali (org.freedesktop.portal.RemoteDesktop)
// kullanilabilir.
func Gercek() Surucu { return desteksiz{} }

type desteksiz struct{}

func (desteksiz) Gonder([]Olay) error         { return ErrDesteklenmiyor }
func (desteksiz) Basili(uint16) (bool, error) { return false, ErrDesteklenmiyor }

// Dinleyici bu sistemde yoktur.
type Dinleyici struct{}

// Dinle bu sistemde desteklenmez.
func Dinle() (*Dinleyici, error) { return nil, ErrDesteklenmiyor }

// SonHarici bu sistemde sifirdir.
func (d *Dinleyici) SonHarici() time.Time { return time.Time{} }

// Sayac bu sistemde sifirdir.
func (d *Dinleyici) Sayac() (bizim, harici uint64) { return 0, 0 }

// Durdur bu sistemde bir sey yapmaz.
func (d *Dinleyici) Durdur() {}
