//go:build !windows

package istemci

import "os/exec"

// claudeKomutu, claude surecini hazirlar (Unix'te kisayol cozumu gerekmez).
func claudeKomutu(yol string, arg []string) (*exec.Cmd, error) {
	return exec.Command(yol, arg...), nil
}
