//go:build !linux

package istemci

import "os/exec"

// surecKaydi, Linux disinda yoktur: Windows'ta sahipsiz kalan gorev agacini
// "kapaninca oldur" is nesnesiyle cekirdek oldurur (surec_windows.go); diger
// Unix'lerde /proc olmadigi icin supurme yapilmaz.
type surecKaydi struct{}

func yeniSurecKaydi(string) *surecKaydi        { return nil }
func (k *surecKaydi) hazirla(*exec.Cmd) string { return "" }
func (k *surecKaydi) basladi(string, int)      {}
func (k *surecKaydi) sil(string)               {}
func (k *surecKaydi) supur() (int, error)      { return 0, nil }
