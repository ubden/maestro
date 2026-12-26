package kumanda

import (
	"context"
	"encoding/json"

	"github.com/ubden/maestro/ajan/istemci"
)

// IstemciGorevleri, gorevleri istemci.Ayar.OturumGorevleri bicimine cevirir.
func (k *Kumanda) IstemciGorevleri() map[string]istemci.Yurutucu {
	m := map[string]istemci.Yurutucu{}
	for tur, y := range k.Gorevler() {
		m[tur] = func(ctx context.Context, arg json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
			return y(ctx, arg, cikti)
		}
	}
	return m
}
