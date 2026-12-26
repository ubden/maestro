package tepsi

import "github.com/ubden/maestro/ajan/oturumipc"

// Gosterim, tepsinin gosterdigi durumdur.
type Gosterim struct {
	// Servis, servisle (boru) baglanti var mi.
	Servis bool
	// Durum, servisin son bildirdigi durumdur (yoksa nil).
	Durum *oturumipc.Durum
}

// Ayar, tepsinin sabit bilgileridir.
type Ayar struct {
	Surum string // parcanin surumu
	Exe   string // durdur/kaldir komutunda gosterilen ikili yolu
	// Masa (bos olabilir; Asama 7.5), masa bolumudur.
	Masa *MasaAyari
	// Kullanim (bos olabilir; Asama 9), "Maestro bu bilgisayari kullaniyor"
	// bolumudur (ekran goruntusu ve girdi gorevleri).
	Kullanim *KullanimAyari
}
