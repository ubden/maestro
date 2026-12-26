//go:build !windows

package ekran

// Bu sistemde (Linux) ekran ve pencere islemleri yoktur; kumanda paketi
// gorevleri hic kaydetmez, ajan yetenekleri bildirmez ("desteklenmiyor").
// Sonraki adim icin notlar: X11'de yakalama XGetImage/XShm (ya da xwd),
// pencere listesi EWMH (_NET_CLIENT_LIST, _NET_ACTIVE_WINDOW), islemler
// _NET_WM_STATE ve XMoveResizeWindow; Wayland'de istemci baska pencereleri
// goremez: yakalama yalniz xdg-desktop-portal Screenshot/ScreenCast (sahibin
// onayi ister), pencere islemleri bilesik yoneticiye ozeldir (GNOME Shell
// eklentisi, KWin betigi, sway IPC).
