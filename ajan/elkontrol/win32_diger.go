//go:build !windows

package elkontrol

import (
	"errors"
	"time"

	"github.com/ubden/maestro/ajan/el"
)

var saatBaslangic = time.Now()

func pencereEkrani(uintptr) (el.Dikdortgen, int, bool) { return el.Dikdortgen{}, 0, false }

func saatUs() float64 { return float64(time.Since(saatBaslangic).Nanoseconds()) / 1e3 }

func panoyaYaz(string) error { return errors.New("pano bu sistemde yok") }

func monitorlerVeImlec() ([]MonitorBilgisi, *el.Nokta) { return nil, nil }

func bildirimDurumu() int { return -1 }
