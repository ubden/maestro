//go:build !windows

package kumanda

// Destekleniyor, bu sistemde gercek arkanin olmadigini soyler: Linux'ta
// ajan Asama 9 gorevlerini kaydetmez ve yetenekleri bildirmez, merkez de bu
// ajana gondermez (yetenek_yok); eski yol olarak gelen gorev "desteklenmiyor"
// ile biter. Sonraki adim icin gerekenler (X11: XTest + XGetImage + EWMH;
// Wayland: xdg-desktop-portal RemoteDesktop/Screenshot ya da uinput) icin
// ajan/ekran/diger.go ve ajan/klavye/diger.go'ya bakin.
const Destekleniyor = false

// Gercek bu sistemde yoktur.
func Gercek() Arka { return nil }
