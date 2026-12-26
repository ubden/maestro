//go:build windows

package istemci

import (
	"errors"

	"golang.org/x/sys/windows"
)

// platformReddi, Winsock'un "connection refused" kodunu tanir.
func platformReddi(err error) bool {
	return errors.Is(err, windows.WSAECONNREFUSED)
}
