//go:build windows

package guncelleme

import (
	"strconv"
	"time"

	"golang.org/x/sys/windows"
)

var tickCount64 = windows.NewLazySystemDLL("kernel32.dll").NewProc("GetTickCount64")

// acilisKimligi, bu acilisin kimligidir: acilis ani (Unix saniye; saat
// kaymasi icin ayniAcilis iki dakika tolerans tanir).
func acilisKimligi() string {
	if tickCount64.Find() != nil {
		return ""
	}
	ms, _, _ := tickCount64.Call()
	gecen := time.Duration(ms) * time.Millisecond
	return strconv.FormatInt(time.Now().Add(-gecen).Unix(), 10)
}
