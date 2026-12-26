//go:build linux

package istemci

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
)

// GorevIziOrtami, her gorev surecinin ortamina konan degiskenin adidir.
// Deger gorev basina rastgeledir; torunlar ortami devraldigi icin ajan sert
// olduyse sonraki acilista gorevin butun agaci bununla bulunur.
const GorevIziOrtami = "MAESTRO_GOREV_IZI"

// surecKaydi, suren gorev sureclerinin diskteki kaydidir (Linux): her gorev
// icin dizinde <iz>.json. Gorev normal bitince (ya da iptal edilince) kayit
// silinir; ajan sert olurse kayit kalir ve sonraki acilista supur, kaydi
// birakan ajan artik yasamiyorsa o gorevin geride kalan sureclerini oldurur.
type surecKaydi struct {
	dizin string
}

// gorevKaydi, tek gorevin kaydidir.
type gorevKaydi struct {
	Iz string `json:"iz"`
	// Pid, grup lideridir (pgid = pid); Baslangic, liderin /proc/<pid>/stat
	// baslangic zamanidir (pid yeniden kullanimini ayirmak icin).
	Pid       int    `json:"pid,omitempty"`
	Baslangic uint64 `json:"baslangic,omitempty"`
	// Ajan ve AjanBaslangic, kaydi yazan ajan surecidir: o hala yasiyorsa
	// (ayni veri dizinini kullanan ikinci bir ajan) kayda dokunulmaz.
	Ajan          int    `json:"ajan"`
	AjanBaslangic uint64 `json:"ajan_baslangic"`
	// Acilis, cekirdegin acilis kimligidir: yeniden baslatmadan sonra kayit
	// gecersizdir (surecler zaten yok).
	Acilis string `json:"acilis"`
}

// yeniSurecKaydi, dizini (yoksa 0700) kullanan kaydi dondurur; dizin bos ya
// da olusturulamazsa nil (kayitsiz calisilir).
func yeniSurecKaydi(dizin string) *surecKaydi {
	if dizin == "" {
		return nil
	}
	if err := os.MkdirAll(dizin, 0o700); err != nil {
		return nil
	}
	return &surecKaydi{dizin: dizin}
}

// hazirla, gorev icin iz uretir, ortamina ekler ve on kaydi yazar (surec
// baslamadan once: ajan tam o anda olurse de iz bilinir).
func (k *surecKaydi) hazirla(cmd *exec.Cmd) string {
	if k == nil {
		return ""
	}
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		return ""
	}
	iz := hex.EncodeToString(b[:])
	ortam := cmd.Env
	if ortam == nil {
		ortam = os.Environ()
	}
	cmd.Env = append(append([]string(nil), ortam...), GorevIziOrtami+"="+iz)
	k.yaz(gorevKaydi{Iz: iz})
	return iz
}

// basladi, liderin pid'ini ve baslangic zamanini kayda ekler.
func (k *surecKaydi) basladi(iz string, pid int) {
	if k == nil || iz == "" {
		return
	}
	r := gorevKaydi{Iz: iz, Pid: pid}
	if b, ok := procOku(pid); ok {
		r.Baslangic = b.baslangic
	}
	k.yaz(r)
}

// sil, gorevin kaydini siler.
func (k *surecKaydi) sil(iz string) {
	if k == nil || iz == "" {
		return
	}
	_ = os.Remove(filepath.Join(k.dizin, iz+".json"))
}

func (k *surecKaydi) yaz(r gorevKaydi) {
	r.Ajan = os.Getpid()
	if b, ok := procOku(r.Ajan); ok {
		r.AjanBaslangic = b.baslangic
	}
	r.Acilis = acilisKimligi()
	ham, err := json.Marshal(r)
	if err != nil {
		return
	}
	gecici := filepath.Join(k.dizin, "."+r.Iz+".tmp")
	if err := os.WriteFile(gecici, ham, 0o600); err != nil {
		return
	}
	_ = os.Rename(gecici, filepath.Join(k.dizin, r.Iz+".json"))
}

// supur, kaydi birakan ajani artik yasamayan gorevlerin geride kalan
// sureclerini SIGKILL ile oldurur ve kayitlarini siler; oldurulen surec
// sayisini dondurur. Ajan acilirken (gorev almadan once) bir kez cagrilir.
//
// Hedef: ortaminda gorevin izi olan her surec; ayrica gorevin surec
// grubundaki surecler (iz ortamini silen torunlar icin). Grup yalniz grubun
// bize ait oldugu biliniyorsa hedeftir: lider yasiyorsa baslangic zamani
// kayitla ayni olmali; lider olmusse grup numarasi (pgid) bir surec grubu
// olarak kullanildikca cekirdek o pid'i yeniden dagitmaz, gruptakiler
// bizimdir.
func (k *surecKaydi) supur() (int, error) {
	if k == nil {
		return 0, nil
	}
	girdiler, err := os.ReadDir(k.dizin)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return 0, nil
		}
		return 0, err
	}
	acilis := acilisKimligi()
	var kayitlar []gorevKaydi
	var silinecek []string
	for _, g := range girdiler {
		ad := g.Name()
		yol := filepath.Join(k.dizin, ad)
		if strings.HasPrefix(ad, ".") && strings.HasSuffix(ad, ".tmp") {
			silinecek = append(silinecek, yol)
			continue
		}
		if !strings.HasSuffix(ad, ".json") {
			continue
		}
		ham, err := os.ReadFile(yol)
		var r gorevKaydi
		if err != nil || json.Unmarshal(ham, &r) != nil || !gecerliIz(r.Iz) {
			silinecek = append(silinecek, yol)
			continue
		}
		if r.Acilis != acilis {
			silinecek = append(silinecek, yol) // yeniden baslatma: surecler yok
			continue
		}
		if r.Ajan != os.Getpid() {
			if b, ok := procOku(r.Ajan); ok && b.baslangic == r.AjanBaslangic {
				continue // kaydi yazan ajan yasiyor: onun gorevi
			}
		}
		kayitlar = append(kayitlar, r)
		silinecek = append(silinecek, yol)
	}
	oldurulen := 0
	if len(kayitlar) > 0 {
		// Oldurulen surec arada cocuk dogurmus olabilir: hedef kalmayana dek
		// (en cok bes tur) yeniden tara.
		for tur := 0; tur < 5; tur++ {
			hedefler := supurHedefleri(kayitlar)
			if len(hedefler) == 0 {
				break
			}
			for _, pid := range hedefler {
				if syscall.Kill(pid, syscall.SIGKILL) == nil {
					oldurulen++
				}
			}
		}
	}
	for _, yol := range silinecek {
		_ = os.Remove(yol)
	}
	return oldurulen, nil
}

// supurHedefleri, kayitlardaki gorevlere ait yasayan sureclerdir.
func supurHedefleri(kayitlar []gorevKaydi) []int {
	surecler := procTara()
	izler := map[string]bool{}
	gruplar := map[int]bool{}
	for _, r := range kayitlar {
		izler[GorevIziOrtami+"="+r.Iz] = true
		if r.Pid <= 1 || r.Baslangic == 0 {
			continue
		}
		if lider, var_ := surecler[r.Pid]; var_ && lider.baslangic != r.Baslangic {
			continue // pid yeniden kullanilmis: grup baskasinin
		}
		gruplar[r.Pid] = true
	}
	ben := os.Getpid()
	var hedef []int
	for pid, b := range surecler {
		if pid == ben || pid <= 1 || b.zombi {
			continue
		}
		if gruplar[b.pgid] || ortamdaIzVar(pid, izler) {
			hedef = append(hedef, pid)
		}
	}
	return hedef
}

// ortamdaIzVar, surecin ilk ortaminda (/proc/<pid>/environ) izlerden biri
// var mi? Okunamayan (baska kullanici, root olmayan ajan) surec atlanir.
func ortamdaIzVar(pid int, izler map[string]bool) bool {
	f, err := os.Open("/proc/" + strconv.Itoa(pid) + "/environ")
	if err != nil {
		return false
	}
	defer f.Close()
	ham, err := io.ReadAll(io.LimitReader(f, 1<<20))
	if err != nil {
		return false
	}
	for _, d := range bytes.Split(ham, []byte{0}) {
		if bytes.HasPrefix(d, []byte(GorevIziOrtami+"=")) && izler[string(d)] {
			return true
		}
	}
	return false
}

// procBilgi, /proc/<pid>/stat'tan okunanlardir.
type procBilgi struct {
	pgid      int
	baslangic uint64
	zombi     bool
}

// procOku, /proc/<pid>/stat'i okur. Ad alani bosluk ve parantez icerebilir;
// alanlar son ')'dan sonra sayilir: durum(3) ppid(4) pgrp(5) ... starttime(22).
func procOku(pid int) (procBilgi, bool) {
	ham, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
	if err != nil {
		return procBilgi{}, false
	}
	s := string(ham)
	i := strings.LastIndexByte(s, ')')
	if i < 0 {
		return procBilgi{}, false
	}
	alan := strings.Fields(s[i+1:])
	if len(alan) < 20 {
		return procBilgi{}, false
	}
	pgid, err1 := strconv.Atoi(alan[2])
	bas, err2 := strconv.ParseUint(alan[19], 10, 64)
	if err1 != nil || err2 != nil {
		return procBilgi{}, false
	}
	return procBilgi{pgid: pgid, baslangic: bas, zombi: alan[0] == "Z"}, true
}

// procTara, /proc'taki butun surecleri okur.
func procTara() map[int]procBilgi {
	girdiler, err := os.ReadDir("/proc")
	if err != nil {
		return nil
	}
	m := make(map[int]procBilgi, len(girdiler))
	for _, g := range girdiler {
		pid, err := strconv.Atoi(g.Name())
		if err != nil {
			continue
		}
		if b, ok := procOku(pid); ok {
			m[pid] = b
		}
	}
	return m
}

func acilisKimligi() string {
	ham, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(ham))
}

func gecerliIz(iz string) bool {
	if len(iz) != 32 {
		return false
	}
	_, err := hex.DecodeString(iz)
	return err == nil
}

// olumSinyali, dogrudan cocuga ajan olunce SIGKILL yollatir (Pdeathsig).
func olumSinyali(a *syscall.SysProcAttr) bool {
	a.Pdeathsig = syscall.SIGKILL
	return true
}
