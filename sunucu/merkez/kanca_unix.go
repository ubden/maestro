//go:build !windows

package merkez

import (
	"context"
	"os/exec"
)

// kancaKomutu, kancayi /bin/sh -c ile hazirlar.
func kancaKomutu(ctx context.Context, komut string) *exec.Cmd {
	return exec.CommandContext(ctx, "/bin/sh", "-c", komut)
}
