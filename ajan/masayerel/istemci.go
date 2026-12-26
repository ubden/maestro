package masayerel

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"strconv"
	"sync"
	"time"
)

// istemciSuresi, baglamda bitis yoksa tek istegin en uzun suresidir (merkez
// bilet isteginde en cok 15 sn bekletir).
const istemciSuresi = 30 * time.Second

// Hata, ajanin hata yanitidir (hata kodu ve Turkce neden).
type Hata struct {
	Kod   string
	Neden string
}

func (h *Hata) Error() string {
	if h.Neden == "" {
		return "yerel masa: " + h.Kod
	}
	return "yerel masa: " + h.Kod + " (" + h.Neden + ")"
}

// Istemci, yerel masa bileti soketinin istemcisidir (tani komutu ve
// sinamalar; Python istemcisi ayni satirlari konusur). Bilet
// tutan baglanti acik kalmalidir: kapaninca ajan bileti iptal ettirir.
// Yazma ya da okuma yarida kalirsa (baglam iptali, zaman asimi) baglanti
// kapatilir: siradaki istek eski yaniti okumasin.
type Istemci struct {
	c     net.Conn
	r     *bufio.Reader
	mu    sync.Mutex
	sayac int
	bozuk error
}

// YeniIstemci, acik baglantiyi istemci yapar.
func YeniIstemci(c net.Conn) *Istemci {
	return &Istemci{c: c, r: bufio.NewReaderSize(c, 64<<10)}
}

// Kapat, baglantiyi kapatir (ajan gecerli bileti iptal ettirir).
func (i *Istemci) Kapat() error { return i.c.Close() }

// istek, tek satir yollar ve tek satir yanit okur. Yanit hata tasiyorsa
// yanitla birlikte *Hata doner.
func (i *Istemci) istek(ctx context.Context, ist Istek) (*Yanit, error) {
	i.mu.Lock()
	defer i.mu.Unlock()
	if i.bozuk != nil {
		return nil, i.bozuk
	}
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	i.sayac++
	ist.Istek = strconv.Itoa(i.sayac)
	son, var_ := ctx.Deadline()
	if !var_ {
		son = time.Now().Add(istemciSuresi)
	}
	_ = i.c.SetDeadline(son)
	defer func() { _ = i.c.SetDeadline(time.Time{}) }()
	dur := context.AfterFunc(ctx, func() { _ = i.c.SetDeadline(time.Unix(1, 0)) })
	defer dur()
	ham, _ := json.Marshal(ist)
	if _, err := i.c.Write(append(ham, '\n')); err != nil {
		return nil, i.kir(ctx, err)
	}
	satir, err := i.r.ReadBytes('\n')
	if err != nil {
		if errors.Is(err, io.EOF) && len(satir) == 0 {
			return nil, i.kir(ctx, errors.New("yerel masa: ajan bağlantıyı kapattı"))
		}
		return nil, i.kir(ctx, err)
	}
	var y Yanit
	if err := json.Unmarshal(satir, &y); err != nil {
		return nil, fmt.Errorf("yerel masa: yanıt çözülemedi: %w", err)
	}
	if y.Hata != "" {
		return &y, &Hata{Kod: y.Hata, Neden: y.Neden}
	}
	if y.T != yanitTuru(ist.T) || y.Istek != ist.Istek {
		return &y, fmt.Errorf("yerel masa: beklenmeyen yanıt (%s)", y.T)
	}
	return &y, nil
}

// kir, yarida kalan istekten sonra baglantiyi kapatir (i.mu tutulur) ve
// donulecek hatayi verir.
func (i *Istemci) kir(ctx context.Context, err error) error {
	if ctx.Err() != nil {
		err = ctx.Err()
	}
	i.bozuk = fmt.Errorf("yerel masa: bağlantı kullanılamaz (önceki istek yarıda kaldı: %w)", err)
	_ = i.c.Close()
	return err
}

// yanitTuru, istek turunun basarili yanit turudur.
func yanitTuru(t string) string {
	if t == TMasaBiletIste {
		return TMasaBilet
	}
	return t
}

// BiletIste, yeni bilet ister (yenile doluysa o bileti yeniler).
func (i *Istemci) BiletIste(ctx context.Context, yenile string) (*Yanit, error) {
	return i.istek(ctx, Istek{T: TMasaBiletIste, Yenile: yenile})
}

// Iptal, kullanicinin butun masa biletlerini iptal ettirir.
func (i *Istemci) Iptal(ctx context.Context) error {
	_, err := i.istek(ctx, Istek{T: TMasaBiletIptal})
	return err
}

// Durum, ajanin baglanti durumunu ve tunel adresini sorar.
func (i *Istemci) Durum(ctx context.Context) (*Yanit, error) {
	return i.istek(ctx, Istek{T: TDurum})
}
