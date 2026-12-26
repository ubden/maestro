package servis

import (
	"context"
	"encoding/json"
	"testing"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

type sahteFirlatAjani struct {
	gelen *protokol.FirlatIste
	err   error
}

func (s *sahteFirlatAjani) FirlatHedefleri(context.Context) (*protokol.FirlatHedefler, error) {
	if s.err != nil {
		return nil, s.err
	}
	return &protokol.FirlatHedefler{Hedefler: []protokol.FirlatHedefi{{ID: "tv_0000000000b1", Ad: "Salon TV", Tur: "tv", Kabul: []string{"baglanti"}}}}, nil
}

func (s *sahteFirlatAjani) Firlat(_ context.Context, i protokol.FirlatIste) (*protokol.FirlatSonuc, error) {
	s.gelen = &i
	if s.err != nil {
		return nil, s.err
	}
	return &protokol.FirlatSonuc{HedefAd: "Salon TV", Ozet: "bağlantı açıldı"}, nil
}

// Asama 13.8: servis parcanin firlat_iste satirini merkeze iletir; parcanin
// verdigi istek kimligi merkeze gitmez (servis kendi kimligini koyar).
func TestFirlatYaniti(t *testing.T) {
	a := &sahteFirlatAjani{}
	ham, _ := json.Marshal(oturumipc.FirlatHedeflerArg{Hedefler: true})
	y := firlatYaniti(context.Background(), a, oturumipc.Ileti{Istek: "p1", Arg: ham})
	var h protokol.FirlatHedefler
	if y.Hata != "" || json.Unmarshal(y.Sonuc, &h) != nil || len(h.Hedefler) != 1 {
		t.Fatalf("%+v", y)
	}
	ham, _ = json.Marshal(protokol.FirlatIste{Istek: "parcanin", Hedef: "tv_0000000000b1", Icerik: protokol.FirlatIcerik{Tur: "baglanti", Baglanti: "https://ornek.com/"}})
	y = firlatYaniti(context.Background(), a, oturumipc.Ileti{Istek: "p2", Arg: ham})
	var s protokol.FirlatSonuc
	if y.Hata != "" || json.Unmarshal(y.Sonuc, &s) != nil || s.Ozet != "bağlantı açıldı" || a.gelen == nil || a.gelen.Istek != "" || a.gelen.Hedef != "tv_0000000000b1" {
		t.Fatalf("%+v %+v", y, a.gelen)
	}
	if y := firlatYaniti(context.Background(), a, oturumipc.Ileti{Arg: json.RawMessage(`{"icerik":{}}`)}); y.Hata != protokol.HataGecersizIstek {
		t.Fatalf("hedefsiz istek: %+v", y)
	}
	a.err = istemci.ErrMerkezeBagliDegil
	if y := firlatYaniti(context.Background(), a, oturumipc.Ileti{Arg: ham}); y.Hata != protokol.HataCevrimdisi {
		t.Fatalf("bağlı değil: %+v", y)
	}
}
