//go:build !(windows && amd64)

package oge

import "context"

// Destekleniyor, bu sistemde oge okunabildigini soyler.
const Destekleniyor = false

// Oku bu sistemde yoktur.
func Oku(context.Context, uintptr, string) (Okuma, error) { return Okuma{}, ErrDesteklenmiyor }

// Yap bu sistemde yoktur.
func Yap(context.Context, string, Is) (Sonuc, error) { return Sonuc{}, ErrDesteklenmiyor }

// Birak bu sistemde bos istir.
func Birak() {}
