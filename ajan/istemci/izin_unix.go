//go:build !windows

package istemci

import "os"

// dosyaKoru, dosyayi yalniz sahibine acar (0600).
func dosyaKoru(yol string) error {
	return os.Chmod(yol, 0o600)
}
