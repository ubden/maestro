// Paket surum, derleme sirasinda yerlestirilen surum bilgisini tutar.
//
// Derlerken:
//
//	go build -ldflags "-X github.com/ubden/maestro/surum.Surum=1.2.3" ./...
package surum

// Surum, ikililerin bildirdigi surumdur. Etiketsiz derlemede "gelistirme" kalir.
var Surum = "gelistirme"
