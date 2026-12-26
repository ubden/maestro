//go:build windows

package tarayici

import (
	"os/exec"
	"syscall"

	"golang.org/x/sys/windows"
)

// gizle, oturum parcasindan (GUI) baslatilan node'un konsol penceresi acmasini onler.
func gizle(c *exec.Cmd) {
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
}
