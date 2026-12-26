package adb

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
)

// Kabuk protokolu (shell_protocol.h, "shell,v2"): her paket
// [kimlik:1][boy:4 kucuk uclu][veri]. Cihaz shell_v2 bildirmiyorsa eski
// "shell:" servisi kullanilir (cikis kodu bilinmez).
const (
	kabukStdin      = 0
	kabukStdout     = 1
	kabukStderr     = 2
	kabukCikis      = 3
	kabukStdinKapat = 4
)

// ErrCiktiBuyuk, komut ciktisinin verilen siniri astigini soyler.
var ErrCiktiBuyuk = errors.New("adb: komut çıktısı sınırı aştı")

// KabukSonucu, tek komutun sonucudur.
type KabukSonucu struct {
	Cikis []byte
	Hata  []byte
	// Kod, cikis kodudur; KodVar false ise (eski "shell:" servisi) bilinmez ve 0'dir.
	Kod    int
	KodVar bool
}

// Kabuk, komutu cihazda calistirir ve bitmesini bekler. Komut sabit ve
// dogrulanmis olmalidir: bu paket komutu yorumlamaz, "sh -c" ile calisir.
// sinir, stdout+stderr icin en cok bayttir (0: 4 MiB).
func (b *Baglanti) Kabuk(ctx context.Context, komut string, sinir int) (*KabukSonucu, error) {
	if sinir <= 0 {
		sinir = 4 << 20
	}
	if !b.Ozellik("shell_v2") {
		var c bytes.Buffer
		a, err := b.ac(ctx, "shell:"+komut)
		if err != nil {
			return nil, err
		}
		defer a.Close()
		durdur := baglamaBagla(ctx, a)
		defer durdur()
		if _, err := io.Copy(&sinirliYazici{w: &c, kalan: int64(sinir)}, a); err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			return nil, err
		}
		return &KabukSonucu{Cikis: c.Bytes()}, nil
	}
	a, err := b.ac(ctx, "shell,v2,raw:"+komut)
	if err != nil {
		return nil, err
	}
	defer a.Close()
	durdur := baglamaBagla(ctx, a)
	defer durdur()
	// Komut stdin okumasin: hemen kapat.
	if _, err := a.Write([]byte{kabukStdinKapat, 0, 0, 0, 0}); err != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, err
	}
	s := &KabukSonucu{}
	r := bufio.NewReader(a)
	toplam := 0
	for {
		var bas [5]byte
		if _, err := io.ReadFull(r, bas[:]); err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			if errors.Is(err, io.EOF) && s.KodVar {
				return s, nil
			}
			if errors.Is(err, io.EOF) || errors.Is(err, io.ErrUnexpectedEOF) {
				return s, fmt.Errorf("%w: komut çıkış kodu bildirilmeden kapandı", ErrKapandi)
			}
			return nil, err
		}
		n := int(le.Uint32(bas[1:]))
		if n > sinirYuk {
			return nil, fmt.Errorf("%w: kabuk paketi çok büyük", ErrProtokol)
		}
		veri := make([]byte, n)
		if _, err := io.ReadFull(r, veri); err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			return nil, err
		}
		switch bas[0] {
		case kabukStdout, kabukStderr:
			toplam += n
			if toplam > sinir {
				return nil, ErrCiktiBuyuk
			}
			if bas[0] == kabukStdout {
				s.Cikis = append(s.Cikis, veri...)
			} else {
				s.Hata = append(s.Hata, veri...)
			}
		case kabukCikis:
			if n >= 1 {
				s.Kod, s.KodVar = int(veri[0]), true
			}
			return s, nil
		}
	}
}

// Calistir, "exec:" servisiyle komutun ham ciktisini w'ye akitir (screencap
// -p gibi ikili cikti; PTY ve kabuk protokolu yok). sinir asilirsa
// ErrCiktiBuyuk. Yazilan bayt sayisini dondurur.
func (b *Baglanti) Calistir(ctx context.Context, komut string, w io.Writer, sinir int64) (int64, error) {
	a, err := b.ac(ctx, "exec:"+komut)
	if err != nil {
		return 0, err
	}
	defer a.Close()
	durdur := baglamaBagla(ctx, a)
	defer durdur()
	n, err := io.Copy(&sinirliYazici{w: w, kalan: sinir}, a)
	if err != nil && ctx.Err() != nil {
		return n, ctx.Err()
	}
	return n, err
}

type sinirliYazici struct {
	w     io.Writer
	kalan int64
}

func (s *sinirliYazici) Write(p []byte) (int, error) {
	if int64(len(p)) > s.kalan {
		return 0, ErrCiktiBuyuk
	}
	s.kalan -= int64(len(p))
	return s.w.Write(p)
}
