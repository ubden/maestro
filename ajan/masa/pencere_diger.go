//go:build !(windows && amd64)

package masa

// Pencere, Windows amd64 disinda bos bir yer tutucudur; Yeni her zaman
// ErrDesteklenmiyor doner, yontemler de ayni hatayi verir.
type Pencere struct{}

// CalismaZamaniSurumu bu sistemde desteklenmez.
func CalismaZamaniSurumu(string) (string, error) { return "", ErrDesteklenmiyor }

// Yeni bu sistemde desteklenmez.
func Yeni(Ayar) (*Pencere, error) {
	return nil, ErrDesteklenmiyor
}

func (p *Pencere) IletiIsleyici(func(Ileti))     {}
func (p *Pencere) IzinKaydi(func(IzinIstegi))    {}
func (p *Pencere) GezintiIsleyici(func(Gezinti)) {}
func (p *Pencere) EngelIsleyici(func(Engel))     {}
func (p *Pencere) BolgeIzlemi() BolgeIzlemi      { return BolgeIzlemi{} }
func (p *Pencere) Surecler() []uint32            { return nil }

func (p *Pencere) TiklanabilirBolgeler(float64, []Bolge) error { return ErrDesteklenmiyor }
func (p *Pencere) Goster() error                               { return ErrDesteklenmiyor }
func (p *Pencere) Gizle() error                                { return ErrDesteklenmiyor }
func (p *Pencere) TiklamaGecirgen(bool) error                  { return ErrDesteklenmiyor }
func (p *Pencere) Konumla(Konum) error                         { return ErrDesteklenmiyor }
func (p *Pencere) Dikdortgen() (Dikdortgen, error)             { return Dikdortgen{}, ErrDesteklenmiyor }
func (p *Pencere) Gonder(string, any) error                    { return ErrDesteklenmiyor }
func (p *Pencere) GonderJSON(string) error                     { return ErrDesteklenmiyor }
func (p *Pencere) Calistir(string) (string, error)             { return "", ErrDesteklenmiyor }
func (p *Pencere) AskiyaAl() error                             { return ErrDesteklenmiyor }
func (p *Pencere) Askida() (bool, error)                       { return false, ErrDesteklenmiyor }
func (p *Pencere) TarayiciPID() (uint32, error)                { return 0, ErrDesteklenmiyor }
func (p *Pencere) Tutamac() uintptr                            { return 0 }
func (p *Pencere) Hata() error                                 { return ErrDesteklenmiyor }
func (p *Pencere) Kapat() error                                { return nil }

var kapaliKanal = func() chan struct{} { k := make(chan struct{}); close(k); return k }()

// Bitti her zaman kapali bir kanaldir.
func (p *Pencere) Bitti() <-chan struct{} { return kapaliKanal }

// MaestroYakalamasi bu sistemde bir sey yapmaz (bindirme yok).
func MaestroYakalamasi() (func(), int) { return func() {}, 0 }

// YakalamaYakinligi bu sistemde desteklenmez.
func (p *Pencere) YakalamaYakinligi() (uint32, error) { return 0, ErrDesteklenmiyor }
