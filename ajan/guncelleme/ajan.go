package guncelleme

import (
	"context"
	"encoding/json"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
)

// IstemciAjani, istemci.Istemci'yi guncelleyicinin Ajan arayuzune baglar.
// Ist, istemci kurulduktan sonra atanir (guncelleyici istemciden once kurulur).
type IstemciAjani struct {
	Ist *istemci.Istemci
	// Bilgi, guncelleme durumu degisince cagrilir (bossa Ist.BilgiGonder).
	Bilgi func()
}

func (a *IstemciAjani) MerkezAdresi() string {
	if a.Ist == nil {
		return ""
	}
	return a.Ist.MerkezAdresi()
}

func (a *IstemciAjani) Bagli() bool { return a.Ist != nil && a.Ist.Bagli() }

func (a *IstemciAjani) SurenGorevSayisi(haric ...string) int {
	if a.Ist == nil {
		return 0
	}
	return a.Ist.SurenGorevSayisi(haric...)
}

func (a *IstemciAjani) GorevKabulu(acik bool) {
	if a.Ist != nil {
		a.Ist.GorevKabulu(acik)
	}
}

func (a *IstemciAjani) BilgiDegisti() {
	if a.Bilgi != nil {
		a.Bilgi()
		return
	}
	if a.Ist != nil {
		go func() { _ = a.Ist.BilgiGonder() }()
	}
}

// IstemciAyari, istemci ayarina guncelleyicinin kancalarini ekler: baglaninca
// denetim, guncelleme_var ipucu, guncelle gorevi ve bilgi.guncelleme alani.
func (g *Guncelleyici) IstemciAyari(a *istemci.Ayar) {
	a.Baglaninca = g.Baglandi
	a.GuncellemeIpucu = g.Ipucu
	a.GuncelleGorevi = func(ctx context.Context, arg json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
		return g.GorevYurut(ctx, arg, cikti)
	}
	a.GuncellemeBilgisi = func() *protokol.GuncellemeBilgisi { return g.Bilgi() }
}
