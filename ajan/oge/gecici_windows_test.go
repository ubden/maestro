//go:build windows && amd64

package oge

import (
	"bufio"
	"context"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"
	"unsafe"
)

func TestGeciciCocuk(t *testing.T) {
	if os.Getenv("OGE_COCUK") == "" {
		t.Skip()
	}
	ekCocuk = 60
	d := denemePenceresi(t)
	fmt.Printf("HWND=%d\n", d.ana)
	time.Sleep(40 * time.Second)
}

func TestGeciciKlasik(t *testing.T) {
	if os.Getenv("OGE_EVRE") == "" && os.Getenv("GITHUB_ACTIONS") == "" {
		t.Skip()
	}
	c := exec.Command(os.Args[0], "-test.run", "TestGeciciCocuk$")
	c.Env = append(os.Environ(), "OGE_COCUK=1")
	p, _ := c.StdoutPipe()
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { _ = c.Process.Kill(); _ = c.Wait() }()
	var h uintptr
	for s := bufio.NewScanner(p); s.Scan(); {
		if x, ok := strings.CutPrefix(s.Text(), "HWND="); ok {
			n, _ := strconv.Atoi(x)
			h = uintptr(n)
			break
		}
	}
	time.Sleep(time.Second)
	eski := onbellekOzellikleri
	defer func() { onbellekOzellikleri = eski }()
	kumeler := map[string][]int{"yalnız tür": {30003}, "temel": {30001, 30003, 30005, 30010, 30022}, "hepsi": eski}
	son := time.Now().Add(25 * time.Second)
	for tur := 0; tur < 3 && time.Now().Before(son); tur++ {
		for _, ad := range []string{"yalnız tür", "temel", "hepsi"} {
			_ = calistir(context.Background(), func(i *istemci) {
				onbellekOzellikleri = kumeler[ad]
				c, err := i.istek(treeScopeSubtree)
				if err != nil {
					return
				}
				defer c.birak()
				b := time.Now()
				var kok *nesne
				r, _, _ := syscall.SyscallN(i.uia.yontem(uiaElementFromHandleBuildCache), uintptr(unsafe.Pointer(i.uia)), h, uintptr(unsafe.Pointer(c)), uintptr(unsafe.Pointer(&kok)))
				t.Logf("%-11s %v hr=%x", ad, time.Since(b).Round(time.Millisecond), uint32(r))
				kok.birak()
			})
		}
	}
	b := time.Now()
	o, err := Oku(context.Background(), h, "0xk")
	t.Logf("Oku: %d öge %v %v", len(o.Ogeler), time.Since(b).Round(time.Millisecond), err)
	if os.Getenv("GITHUB_ACTIONS") != "" {
		t.Fatal("geçici ölçüm: çıktıyı görmek için düşer")
	}
}
