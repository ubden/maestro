//go:build !windows

package guncelleme

import (
	"os"
	"strings"
)

// acilisKimligi, bu acilisin kimligidir: Linux'ta /proc/sys/kernel/random/boot_id;
// yoksa /proc/stat btime; o da yoksa bos (her baslama ayri acilis sayilir ve
// cokme sayaci calismaz; saglik suresi yine calisir).
func acilisKimligi() string {
	if b, err := os.ReadFile("/proc/sys/kernel/random/boot_id"); err == nil {
		if s := strings.TrimSpace(string(b)); s != "" {
			return s
		}
	}
	if b, err := os.ReadFile("/proc/stat"); err == nil {
		for _, satir := range strings.Split(string(b), "\n") {
			if v, ok := strings.CutPrefix(satir, "btime "); ok {
				return strings.TrimSpace(v)
			}
		}
	}
	return ""
}
