//go:build !windows

package masadenet

import "errors"

// OturumIzle bu sistemde yoktur (oturum kilidi servisin durumundan alinir).
func OturumIzle(func(kilitli bool)) (func(), error) {
	return nil, errors.New("oturum izleyicisi yalnız Windows'ta")
}
