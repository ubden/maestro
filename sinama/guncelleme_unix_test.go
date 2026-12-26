//go:build !windows

package sinama

import (
	"os/exec"
	"syscall"
	"testing"
	"time"
)

// servisArgumanlari, Linux'ta systemd'nin calistirdigi servis kipidir.
func servisArgumanlari(veri, _ string) []string {
	return []string{"servis", "--veri", veri}
}

func surecGrubu(*exec.Cmd) {}

// parcaBekle, Linux'ta oturum parcasi yoktur.
func parcaBekle(*testing.T, string, string, int) int { return 0 }

// nazikDurdur, systemd gibi SIGTERM yollar (ajan veda eder); olmazsa oldurur.
func nazikDurdur(t *testing.T, _ *ortam, d *denetci, _, _ string) {
	d.birak()
	if p := d.pid(); p != 0 {
		_ = syscall.Kill(p, syscall.SIGTERM)
	}
	select {
	case <-d.bitti:
	case <-time.After(20 * time.Second):
		d.oldur()
		<-d.bitti
	}
}
