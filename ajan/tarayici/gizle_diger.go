//go:build !windows

package tarayici

import "os/exec"

func gizle(*exec.Cmd) {}
