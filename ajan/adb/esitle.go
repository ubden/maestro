package adb

import (
	"bufio"
	"context"
	"fmt"
	"io"
	"strconv"
	"strings"
	"time"
)

// Esitleme (sync) protokolunun yalniz dosya gonderme bolumu (SYNC.TXT):
// SEND "yol,kip" -> DATA parcalari (en cok 64 KiB) -> DONE mtime; cihaz OKAY
// ya da FAIL ileti ile yanitlar. Dosya cekme, listeleme ve silme BILEREK yok.

const esitlemeParca = 64 << 10

// ErrGonderilemedi, cihazin dosyayi kabul etmedigini (FAIL) soyler.
type GonderimHatasi struct{ Ileti string }

func (h *GonderimHatasi) Error() string { return "adb: cihaz dosyayı kabul etmedi: " + h.Ileti }

func esitlemeBasligi(kimlik string, n uint32) []byte {
	b := make([]byte, 8)
	copy(b, kimlik)
	le.PutUint32(b[4:], n)
	return b
}

// Gonder, r'deki veriyi cihazda uzakYol'a (kip: 0644 gibi izin bitleri)
// yazar. Yol mutlak olmali ve virgul ya da denetim karakteri icermemeli.
func (b *Baglanti) Gonder(ctx context.Context, uzakYol string, kip uint32, r io.Reader, mtime time.Time) error {
	if !strings.HasPrefix(uzakYol, "/") || strings.ContainsAny(uzakYol, ",\x00\n\r") || len(uzakYol) > 1024 {
		return fmt.Errorf("adb: uzak yol geçersiz: %q", uzakYol)
	}
	a, err := b.ac(ctx, "sync:")
	if err != nil {
		return err
	}
	defer a.Close()
	durdur := baglamaBagla(ctx, a)
	defer durdur()
	hata := func(err error) error {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return err
	}
	w := bufio.NewWriterSize(a, int(b.enBuyuk))
	yol := uzakYol + "," + strconv.FormatUint(uint64(0o100000|(kip&0o7777)), 10)
	if _, err := w.Write(append(esitlemeBasligi("SEND", uint32(len(yol))), yol...)); err != nil {
		return hata(err)
	}
	tampon := make([]byte, esitlemeParca)
	for {
		n, err := io.ReadFull(r, tampon)
		if n > 0 {
			if _, yerr := w.Write(append(esitlemeBasligi("DATA", uint32(n)), tampon[:n]...)); yerr != nil {
				return hata(yerr)
			}
		}
		if err == io.EOF || err == io.ErrUnexpectedEOF {
			break
		}
		if err != nil {
			return hata(err)
		}
	}
	if _, err := w.Write(esitlemeBasligi("DONE", uint32(mtime.Unix()))); err != nil {
		return hata(err)
	}
	if err := w.Flush(); err != nil {
		return hata(err)
	}
	var yanit [8]byte
	if _, err := io.ReadFull(a, yanit[:]); err != nil {
		return hata(fmt.Errorf("adb: gönderim yanıtı okunamadı: %w", err))
	}
	switch string(yanit[:4]) {
	case "OKAY":
		_, _ = a.Write(esitlemeBasligi("QUIT", 0))
		return nil
	case "FAIL":
		n := min(le.Uint32(yanit[4:]), 4096)
		ileti := make([]byte, n)
		_, _ = io.ReadFull(a, ileti)
		return &GonderimHatasi{Ileti: string(ileti)}
	}
	return fmt.Errorf("%w: beklenmeyen eşitleme yanıtı %q", ErrProtokol, yanit[:4])
}
