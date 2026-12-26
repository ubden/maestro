//go:build !windows && !linux

package istemci

import "syscall"

// olumSinyali, Linux disindaki Unix'lerde yoktur (Pdeathsig Linux'a ozgu).
func olumSinyali(*syscall.SysProcAttr) bool { return false }
