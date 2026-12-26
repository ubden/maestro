//go:build !windows

package istemci

// kokBildir, Unix'te gerekmez (soy /proc'tan bulunur).
func kokBildir() {}

// disIseGir, Unix'te yoktur (is nesnesi Windows'a ozgu).
func disIseGir() error { return nil }
