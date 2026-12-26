package merkez

import (
	"encoding/json"
	"fmt"
	"net/http"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
)

// olayYayini, olaylari bagli dinleyicilere dagitir. Yavas dinleyici olay
// kaybeder; yayinlayan hic beklemez.
type olayYayini struct {
	mu          sync.Mutex
	dinleyenler map[chan protokol.Olay]struct{}
}

func yeniOlayYayini() *olayYayini {
	return &olayYayini{dinleyenler: map[chan protokol.Olay]struct{}{}}
}

func (y *olayYayini) abone() chan protokol.Olay {
	k := make(chan protokol.Olay, 64)
	y.mu.Lock()
	y.dinleyenler[k] = struct{}{}
	y.mu.Unlock()
	return k
}

func (y *olayYayini) ayril(k chan protokol.Olay) {
	y.mu.Lock()
	delete(y.dinleyenler, k)
	y.mu.Unlock()
}

func (y *olayYayini) yayinla(o protokol.Olay) {
	y.mu.Lock()
	defer y.mu.Unlock()
	for k := range y.dinleyenler {
		select {
		case k <- o:
		default:
		}
	}
}

// olaylarIsle, GET /yerel/olaylar: sunucu-gonderimli olay akisi.
func (m *Merkez) olaylarIsle(w http.ResponseWriter, r *http.Request) {
	denetci := http.NewResponseController(w)
	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Accel-Buffering", "no")
	w.WriteHeader(http.StatusOK)

	kanal := m.olaylar.abone()
	defer m.olaylar.ayril(kanal)

	fmt.Fprint(w, ": bagli\n\n")
	_ = denetci.Flush()

	canli := time.NewTicker(olayCanliTutma)
	defer canli.Stop()
	for {
		select {
		case <-r.Context().Done():
			return
		case <-m.kapandi:
			return
		case <-canli.C:
			if _, err := fmt.Fprint(w, ": nabiz\n\n"); err != nil {
				return
			}
		case o := <-kanal:
			veri, err := json.Marshal(o)
			if err != nil {
				continue
			}
			if _, err := fmt.Fprintf(w, "event: %s\ndata: %s\n\n", o.Olay, veri); err != nil {
				return
			}
		}
		if err := denetci.Flush(); err != nil {
			return
		}
	}
}
