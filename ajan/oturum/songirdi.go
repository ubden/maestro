package oturum

import (
	"context"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/oturumipc"
)

// 0.7.23: sahibin son kullanici girdisi (bagliama gore bildirim kanali).
// Parca oturumdaki son girdinin ANINI (GetLastInputInfo) okur ve servise
// son_girdi satiriyla yollar; tus, metin ya da fare konumu okunmaz/yollanmaz.

// MaestroGirdiPayi, Maestro'nun girdi gorevi bittikten sonra gorulen girdinin
// hala Maestro'ya sayildigi suredir (SendInput'un islenmesi gecikebilir).
const MaestroGirdiPayi = 2 * time.Second

// SonGirdiAraligi, parcanin son girdiyi okuma ve (degistiyse) yollama araligidir.
const SonGirdiAraligi = 10 * time.Second

// GirdiSuzgeci, isletim sisteminin son girdi anindan Maestro'nun kendi fare/
// klavye gorevlerini ayiklar: gorev surerken ya da bittikten sonraki
// MaestroGirdiPayi icinde gorulen girdi gercek kullanici girdisi sayilmaz,
// onceki gercek deger kalir. Es zamanli kullanilabilir.
type GirdiSuzgeci struct {
	mu     sync.Mutex
	gercek time.Time
}

// Guncelle, ham (isletim sisteminin son girdi ani; sifir: okunamadi),
// suruyor (Maestro'nun bir girdi gorevi suruyor) ve maestroSon (Maestro'nun son
// girdi gorevinin bitisi) ile gercek son kullanici girdisini dondurur
// (sifir: bilinmiyor).
func (s *GirdiSuzgeci) Guncelle(ham time.Time, suruyor bool, maestroSon time.Time) time.Time {
	s.mu.Lock()
	defer s.mu.Unlock()
	if ham.IsZero() || !ham.After(s.gercek) || suruyor {
		return s.gercek
	}
	if !maestroSon.IsZero() && !ham.After(maestroSon.Add(MaestroGirdiPayi)) {
		return s.gercek
	}
	s.gercek = ham
	return s.gercek
}

// sonGirdiYayini, son girdiyi aralikla okur; ilk okumada ve deger en az bir
// saniye degistiginde son_girdi satiri yollar. ctx bitince doner.
func sonGirdiYayini(ctx context.Context, y *oturumipc.Yazici, oku func() time.Time, aralik time.Duration) {
	var son int64 = -1
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		ms := int64(0)
		if v := oku(); !v.IsZero() {
			ms = v.UnixMilli()
		}
		if son < 0 || ms-son >= 1000 || son-ms >= 1000 || (ms == 0) != (son == 0) {
			if y.Yaz(oturumipc.Ileti{T: oturumipc.TSonGirdi, SonGirdi: ms}) != nil {
				return
			}
			son = ms
		}
		select {
		case <-ctx.Done():
			return
		case <-t.C:
		}
	}
}
