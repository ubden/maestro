// Komut masa-yigin, sesli masaustunu (Asama 7.5) uretime dokunmadan elle
// denemek icin yerel bir yigin kurar: GERCEK panel (sunucu/pi/panel/panel.py;
// panel_yigin.py ile, sahte Claude ve sahte seslendirme), masa tuneli acik
// gercek merkez (sunucu/merkez, 127.0.0.1) ve o merkeze kayitli bir deneme
// ajan kimligi. Sonra masa-dene zincir bu yigina baglanir:
//
//	go run ./araclar/masa-yigin [--dizin D] [--tunel=false]
//	maestro-ajan-istemci masa-dene zincir --merkez <yazilan> --kimlik <yazilan>
//
// Standart girdiden komutlar: kart <komut> (onay karti acar), ayar
// dinleme=false hassasiyet=7 (konsoldaki ajan kartinin yerine), yanitlar,
// gunluk, q. Kurulu servise, uretim merkezine ve Pi'ye hicbir sey gitmez.
//
// --cloudflare rocket|eski|zorla merkezin onune Cloudflare Rocket Loader'in
// HTML yeniden yazimini benzeten bir katman koyar (cloudflare.go; Asama 7.5
// duzeltmesi, 0.5.0'daki opak pencere ve acilmayan WebSocket arizasi).
package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

func main() {
	os.Exit(calistir())
}

func depoKoku() string {
	_, dosya, _, ok := runtime.Caller(0)
	if ok {
		return filepath.Clean(filepath.Join(filepath.Dir(dosya), "..", ".."))
	}
	d, _ := os.Getwd()
	return d
}

func calistir() int {
	dizin := flag.String("dizin", "", "yığının klasörü (boş: geçici)")
	python := flag.String("python", "python", "aiohttp'li Python")
	tunel := flag.Bool("tunel", true, "merkezde masa tüneli açık (false: masa_yok sınaması)")
	port := flag.Int("port", 0, "merkezin portu (0: rastgele)")
	cf := flag.String("cloudflare", "", "merkezin önünde Cloudflare Rocket Loader benzetimi: rocket, eski ya da zorla (boş: yok)")
	flag.Parse()
	kok := depoKoku()
	d := *dizin
	if d == "" {
		g, err := os.MkdirTemp("", "maestro-masa-yigin-")
		if err != nil {
			log.Print(err)
			return 1
		}
		d = g
		defer os.RemoveAll(d)
	}
	for _, alt := range []string{"panel", "merkez"} {
		_ = os.MkdirAll(filepath.Join(d, alt), 0o700)
	}

	// Panel.
	cmd := exec.Command(*python, "-u", "-B", filepath.Join(kok, "araclar", "masa-yigin", "panel_yigin.py"),
		"--panel", filepath.Join(kok, "sunucu", "pi", "panel"), "--dizin", filepath.Join(d, "panel"))
	cmd.Env = append(os.Environ(), "PYTHONIOENCODING=utf-8", "PYTHONDONTWRITEBYTECODE=1")
	cmd.Stderr = os.Stderr
	pin, _ := cmd.StdinPipe()
	pout, _ := cmd.StdoutPipe()
	if err := cmd.Start(); err != nil {
		log.Printf("panel başlatılamadı: %v", err)
		return 1
	}
	defer func() {
		_, _ = io.WriteString(pin, "{\"islem\":\"son\"}\n")
		_ = pin.Close()
		done := make(chan struct{})
		go func() { _ = cmd.Wait(); close(done) }()
		select {
		case <-done:
		case <-time.After(10 * time.Second):
			_ = cmd.Process.Kill()
		}
	}()
	satir := bufio.NewScanner(pout)
	satir.Buffer(make([]byte, 1<<20), 1<<24)
	if !satir.Scan() {
		log.Print("panel hazır demedi")
		return 1
	}
	var hazir struct {
		Hazir   bool   `json:"hazir"`
		Port    int    `json:"port"`
		Anahtar string `json:"anahtar_dosyasi"`
	}
	if err := json.Unmarshal(satir.Bytes(), &hazir); err != nil || !hazir.Hazir {
		log.Printf("panel: %s", satir.Text())
		return 1
	}
	panelAdr := "http://127.0.0.1:" + strconv.Itoa(hazir.Port)

	// Merkez.
	ayar := merkez.Ayar{VeriDizini: filepath.Join(d, "merkez"), Surum: "masa-yigin", Gunluk: log.New(os.Stderr, "merkez: ", log.Ltime)}
	if *tunel {
		ayar.MasaPanel, ayar.MasaPanelAnahtarDosyasi = panelAdr, hazir.Anahtar
	}
	m, err := merkez.Yeni(ayar)
	if err != nil {
		log.Printf("merkez: %v", err)
		return 1
	}
	defer m.Kapat()
	l, err := net.Listen("tcp4", "127.0.0.1:"+strconv.Itoa(*port))
	if err != nil {
		log.Printf("merkez dinleyemedi: %v", err)
		return 1
	}
	isleyici := m.Isleyici()
	switch *cf {
	case "":
	case "rocket", "eski", "zorla":
		isleyici = cloudflareBenzeri(isleyici, *cf, log.New(os.Stderr, "", log.Ltime).Printf)
	default:
		log.Printf("--cloudflare: rocket, eski ya da zorla")
		return 1
	}
	srv := &http.Server{Handler: isleyici, ReadHeaderTimeout: 10 * time.Second}
	go func() { _ = srv.Serve(l) }()
	defer srv.Close()
	taban := "http://" + l.Addr().String()

	// Deneme kimligi.
	anahtar, err := merkez.YerelAnahtarOku(ayar.VeriDizini)
	if err != nil {
		log.Print(err)
		return 1
	}
	kimlikDizini := filepath.Join(d, "kimlik")
	k, err := istemci.KimlikOku(kimlikDizini)
	if errors.Is(err, istemci.ErrKayitsiz) {
		kod, err := kodAl(taban, anahtar)
		if err != nil {
			log.Printf("eşleştirme kodu: %v", err)
			return 1
		}
		ctx, iptal := context.WithTimeout(context.Background(), 30*time.Second)
		k, err = istemci.Kaydol(ctx, taban+protokol.YolOneki+"/", kod, "Masa yığını", kimlikDizini, nil)
		iptal()
		if err != nil {
			log.Printf("kayıt: %v", err)
			return 1
		}
	} else if err != nil {
		log.Printf("kimlik: %v", err)
		return 1
	}
	fmt.Printf("\nYerel masa yığını hazır (tünel %v).\n  Panel:  %s\n  Merkez: %s\n  Ajan:   %s (%s)\n\nBaşka bir pencerede:\n  maestro-ajan-istemci masa-dene zincir --merkez %s --kimlik %s\n\n",
		*tunel, panelAdr, k.Merkez, k.AjanID, kimlikDizini, k.Merkez, kimlikDizini)
	fmt.Println("Komutlar: kart <komut> | ayar dinleme=true|false hassasiyet=1-10 | yanitlar | gunluk | q")

	sinyal, dur := signal.NotifyContext(context.Background(), os.Interrupt)
	defer dur()
	girdi := make(chan string)
	go func() {
		s := bufio.NewScanner(os.Stdin)
		for s.Scan() {
			girdi <- strings.TrimSpace(s.Text())
		}
		close(girdi)
	}()
	kartNo := 0
	for {
		var g string
		var ok bool
		select {
		case <-sinyal.Done():
			return 0
		case g, ok = <-girdi:
			if !ok {
				<-sinyal.Done()
				return 0
			}
		}
		komut, kalan, _ := strings.Cut(g, " ")
		var istek map[string]any
		switch komut {
		case "":
			continue
		case "q":
			return 0
		case "kart":
			kartNo++
			istek = map[string]any{"islem": "kart", "id": fmt.Sprintf("y%d", kartNo), "komut": kalan, "aciklama": "Yerel yığın deneme kartı"}
		case "ayar":
			istek = map[string]any{"islem": "masa_ayar", "ajan": k.AjanID}
			for _, p := range strings.Fields(kalan) {
				a, v, _ := strings.Cut(p, "=")
				switch a {
				case "dinleme":
					istek["dinleme"] = v == "true" || v == "1" || v == "acik"
				case "hassasiyet":
					n, _ := strconv.Atoi(v)
					istek["hassasiyet"] = n
				}
			}
		case "yanitlar", "gunluk":
			istek = map[string]any{"islem": komut}
		default:
			fmt.Println("bilinmeyen komut")
			continue
		}
		ham, _ := json.Marshal(istek)
		if _, err := pin.Write(append(ham, '\n')); err != nil || !satir.Scan() {
			fmt.Println("panel yanıt vermedi")
			return 1
		}
		fmt.Println(satir.Text())
	}
}

func kodAl(taban, anahtar string) (string, error) {
	ham, _ := json.Marshal(protokol.KodIstegi{Ad: "Masa yığını"})
	ist, _ := http.NewRequest("POST", taban+"/yerel/kod", bytes.NewReader(ham))
	ist.Header.Set(protokol.BaslikYerel, anahtar)
	y, err := http.DefaultClient.Do(ist)
	if err != nil {
		return "", err
	}
	defer y.Body.Close()
	var ky protokol.KodYaniti
	if err := json.NewDecoder(y.Body).Decode(&ky); err != nil {
		return "", err
	}
	if ky.Kod == "" {
		return "", fmt.Errorf("kod boş (HTTP %d)", y.StatusCode)
	}
	return ky.Kod, nil
}
