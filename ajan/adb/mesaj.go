// Paket adb, Android Debug Bridge tel protokolunun Maestro'nun gerektirdigi
// alt kumesini, istemci (host) tarafindan, saf Go ile uygular (CGO yok;
// Windows ve Linux): CNXN el sikismasi, AUTH (imza ve RSAPUBLICKEY), akislar
// (OPEN/OKAY/WRTE/CLSE), "shell,v2" ve "shell:" (komut ciktisi ve cikis
// kodu), "exec:" (ham ikili cikti: screencap) ve yalniz dosya gondermek icin
// "sync:" (SEND/DATA/DONE). TLS (kablosuz hata ayiklama eslesmesi), USB ve
// adb sunucusu (5037) BILEREK yoktur: ajan cihazin TCP 5555 portuna dogrudan
// baglanir.
//
// Kaynak: AOSP packages/modules/adb (protocol.txt, SERVICES.TXT,
// SYNC.TXT, shell_protocol.h, android_pubkey.cpp). Bu paket komutun ne
// oldugunu bilmez: hangi komutlarin gonderilecegi (sabit liste, dogrulanmis
// argumanlar) ajan/tv'dedir.
package adb

import (
	"encoding/binary"
	"errors"
	"fmt"
	"io"
)

// Komutlar (baslikta, kucuk uclu).
const (
	KomutCNXN uint32 = 0x4e584e43
	KomutAUTH uint32 = 0x48545541
	KomutOPEN uint32 = 0x4e45504f
	KomutOKAY uint32 = 0x59414b4f
	KomutCLSE uint32 = 0x45534c43
	KomutWRTE uint32 = 0x45545257
	KomutSTLS uint32 = 0x534c5453
)

// AUTH turleri (arg0).
const (
	AuthJeton       = 1 // cihaz -> host: imzalanacak 20 bayt
	AuthImza        = 2 // host -> cihaz: jetonun RSA imzasi
	AuthAcikAnahtar = 3 // host -> cihaz: acik anahtar (cihaz kullaniciya sorar)
)

// Protokol surumleri.
const (
	SurumEski = 0x01000000 // her yukun saglamasi (bayt toplami) denetlenir
	SurumAtla = 0x01000001 // saglama atlanabilir (Android 9+)
)

const (
	// EnBuyukYuk, bizim onerdigimiz en buyuk yuk boyudur (cihaz kendi
	// sinirini CNXN'de bildirir, kucugu gecer).
	EnBuyukYuk = 256 << 10
	// sinirYuk, gelen tek yukun kabul edilen en buyuk boyudur (protokol
	// hatasina karsi; adb'nin MAX_PAYLOAD'u 1 MiB).
	sinirYuk   = 1 << 20
	baslikBoyu = 24
	jetonBoyu  = 20
)

var le = binary.LittleEndian

// ErrProtokol, karsi ucun protokole uymayan bir ileti yolladigini soyler.
var ErrProtokol = errors.New("adb: protokol hatası")

// Mesaj, tek ADB iletisidir.
type Mesaj struct {
	Komut uint32
	Arg0  uint32
	Arg1  uint32
	Veri  []byte
}

// KomutAdi, komutun dort harfli adidir (gunluk icin).
func KomutAdi(k uint32) string {
	var b [4]byte
	le.PutUint32(b[:], k)
	for _, c := range b {
		if c < 'A' || c > 'Z' {
			return fmt.Sprintf("0x%08x", k)
		}
	}
	return string(b[:])
}

func saglama(b []byte) uint32 {
	var t uint32
	for _, c := range b {
		t += uint32(c)
	}
	return t
}

// MesajYaz, iletiyi tek yazmada (baslik + yuk) yollar. Saglama her zaman
// hesaplanir (eski surumlu karsi uc denetler, yenisi yok sayar).
func MesajYaz(w io.Writer, m Mesaj) error {
	b := make([]byte, baslikBoyu+len(m.Veri))
	le.PutUint32(b[0:], m.Komut)
	le.PutUint32(b[4:], m.Arg0)
	le.PutUint32(b[8:], m.Arg1)
	le.PutUint32(b[12:], uint32(len(m.Veri)))
	le.PutUint32(b[16:], saglama(m.Veri))
	le.PutUint32(b[20:], m.Komut^0xffffffff)
	copy(b[baslikBoyu:], m.Veri)
	_, err := w.Write(b)
	return err
}

// MesajOku, tek iletiyi okur. saglamaDenetle verilirse (eski surum) yukun
// saglamasi denetlenir; sifir saglama her zaman kabul edilir (yeni surum).
func MesajOku(r io.Reader, saglamaDenetle bool) (Mesaj, error) {
	var b [baslikBoyu]byte
	if _, err := io.ReadFull(r, b[:]); err != nil {
		return Mesaj{}, err
	}
	m := Mesaj{Komut: le.Uint32(b[0:]), Arg0: le.Uint32(b[4:]), Arg1: le.Uint32(b[8:])}
	n, kontrol, sihir := le.Uint32(b[12:]), le.Uint32(b[16:]), le.Uint32(b[20:])
	if sihir != m.Komut^0xffffffff {
		return Mesaj{}, fmt.Errorf("%w: sihirli sayı tutmuyor (%s)", ErrProtokol, KomutAdi(m.Komut))
	}
	if n > sinirYuk {
		return Mesaj{}, fmt.Errorf("%w: yük çok büyük (%d bayt)", ErrProtokol, n)
	}
	if n > 0 {
		m.Veri = make([]byte, n)
		if _, err := io.ReadFull(r, m.Veri); err != nil {
			return Mesaj{}, err
		}
	}
	if saglamaDenetle && kontrol != 0 && kontrol != saglama(m.Veri) {
		return Mesaj{}, fmt.Errorf("%w: sağlama tutmuyor (%s)", ErrProtokol, KomutAdi(m.Komut))
	}
	return m, nil
}
