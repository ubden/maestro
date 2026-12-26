package istemci

import (
	"context"
	"encoding/json"
	"os"
	"strings"

	"github.com/ubden/maestro/ajan/tv"
	"github.com/ubden/maestro/protokol"
)

// Asama 10: "tv" gorev ailesi (ajan/tv). Servis ya da konsol kipindeki ajan
// yurutur (oturum parcasi degil: ag isidir, ekrana erismez); Windows'ta ve
// Linux'ta aynidir. ADB eslesme anahtari ajanin veri klasorundedir
// (tv.AnahtarDosyasi; KorunmusYaz: Windows'ta yalniz SYSTEM ve
// Administrators, Linux'ta 0600).

// AgArayuzleri, ajanin merkeze bildirdigi (suzulmus) ag kartlaridir; tv
// kesfi ve deneme komutu (tv-dene) icin.
func AgArayuzleri() []protokol.AgArayuzu { return agArayuzleri() }

// tvEtkin, tv gorevlerinin bu surecte yurutulebildigini soyler.
func (i *Istemci) tvEtkin() bool {
	if i.ayar.OturumIsleri || i.ayar.TvKapali || i.ayar.VeriDizini == "" {
		return false
	}
	return strings.TrimSpace(os.Getenv("MAESTRO_TV_KAPALI")) != "1"
}

// tvAl, yurutucuyu (anahtari ilk gorevde yukleyerek) bir kez kurar.
func (i *Istemci) tvAl() *tv.TV {
	i.tvBir.Do(func() {
		host, _ := os.Hostname()
		a := tv.Ayar{
			VeriDizini:  i.ayar.VeriDizini,
			Gunluk:      i.gunluk,
			Arayuzler:   agArayuzleri,
			KorunmusYaz: KorunmusYaz,
			AnahtarAdi:  "maestro@" + host,
			HTTP:        i.aktarimIstemcisi(),
		}
		if f := i.ayar.TvAyar; f != nil {
			f(&a)
		}
		i.tv = tv.Yeni(a)
	})
	return i.tv
}

func (i *Istemci) tvYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	return i.tvAl().Yurut(ctx, arg, cikti)
}

// tvYetenegi, bilgi.yetenekler'e "tv" ve "tv_parcali" (kur: parcali paket,
// imza ve dil denetimi) ekler (etkinse).
func (i *Istemci) tvYetenegi(b *protokol.Bilgi) {
	if i.tvEtkin() {
		b.Yetenekler = append(b.Yetenekler, protokol.YetenekTv, protokol.YetenekTvParcali)
	}
}
