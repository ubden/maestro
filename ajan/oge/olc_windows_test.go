//go:build windows && amd64

package oge

import (
	"context"
	"fmt"
	"path/filepath"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// olcum, gorunen uygulama pencerelerini iki kez okur: surec adi, sayi, sure.
func olcum(t *testing.T) {
	var l []uintptr
	sinirli := windows.NewCallback(func(h, _ uintptr) uintptr {
		g, _, _ := u32.NewProc("IsWindowVisible").Call(h)
		k, _, _ := u32.NewProc("IsIconic").Call(h)
		if g != 0 && k == 0 && yazi(h) != "" {
			l = append(l, h)
		}
		return 1
	})
	u32.NewProc("EnumWindows").Call(sinirli, 0)
	son := time.Now().Add(40 * time.Second)
	for _, h := range l {
		if time.Now().After(son) {
			break
		}
		var pid uint32
		u32.NewProc("GetWindowThreadProcessId").Call(h, uintptr(unsafe.Pointer(&pid)))
		ad := "?"
		if p, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid); err == nil {
			var b [260]uint16
			n := uint32(len(b))
			if windows.QueryFullProcessImageName(p, 0, &b[0], &n) == nil {
				ad = filepath.Base(windows.UTF16ToString(b[:n]))
			}
			_ = windows.CloseHandle(p)
		}
		satir := ""
		for i := 0; i < 2; i++ {
			bas := time.Now()
			o, err := Oku(context.Background(), h, fmt.Sprintf("0x%x", h))
			listelenen, islenen := 0, 0
			for _, x := range o.Ogeler {
				if Listelenir(x, false) {
					listelenen++
					if len(Islemler(x)) > 0 {
						islenen++
					}
				}
			}
			satir += fmt.Sprintf("  %d ms: %d bakılan, %d listelenen, %d işlenebilir, kesildi %v, hata %v", time.Since(bas).Milliseconds(), o.Bakilan, listelenen, islenen, o.Kesildi, err)
		}
		t.Logf("%-24s%s", ad, satir)
	}
}
