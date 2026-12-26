//go:build !linux

package masayerel

import "context"

// Baslat, Linux disinda ErrDesteklenmiyor doner (Windows'ta oturum parcasi
// bileti adli boruyla alir: ajan/oturumipc).
func Baslat(Ayar) (*Sunucu, error) { return nil, ErrDesteklenmiyor }

// Baglan, Linux disinda ErrDesteklenmiyor doner.
func Baglan(context.Context, string) (*Istemci, error) { return nil, ErrDesteklenmiyor }
