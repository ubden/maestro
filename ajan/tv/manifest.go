package tv

import (
	"compress/flate"
	"encoding/binary"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"os"
	"unicode/utf16"
	"unicode/utf8"
)

// Bu dosya APK'nin ikili AndroidManifest.xml'inden (aapt/aapt2'nin derledigi
// "binary XML", AXML) yalniz kok <manifest> ogesinin package ozniteligini saf
// Go ile okur. "kur" bunu yalniz sonuc satirinda kullanir: var olan bir
// uygulamanin uzerine kurulunca (sonradan kurulanlar listesi degismez) hangi
// paketin guncellendigini yazmak icin. Okunan ad PaketGecerli'den gecmeli ve
// televizyonda oldugu dogrulanmalidir (kurulanPaket); okunamazsa sonuc satiri
// adi bilinmiyor der. Kurulum karari bu okumaya bagli degildir.
//
// Bicim (Android, libs/androidfw ResourceTypes.h): her parca ResChunk_header
// ile baslar (tur u16, baslik boyu u16, toplam boy u32; kucuk uclu). Dosya
// RES_XML_TYPE (0x0003) parcasidir; icinde once dizgi havuzu (0x0001: dizgi
// sayisi, bayraklar [UTF-8: 1<<8], dizgilerin basi, ofset tablosu; UTF-16
// dizgi u16 uzunluk + karakterler, UTF-8 dizgi UTF-16 uzunlugu + bayt
// uzunlugu + baytlar), sonra kaynak kimlikleri (0x0180) ve dugumler gelir.
// Ilk oge basi (0x0102) "manifest" olmalidir; ozniteliklerinden ad alanisiz
// "package"in degeri ham deger dizgisi ya da TYPE_STRING (0x03) tipli
// degerdir (Android'in kendi okuyucusu da package'i ad alanisiz arar).

const (
	// manifestEnCok, okunan AndroidManifest.xml'in en buyugudur (gercekleri
	// birkac yuz KiB'i gecmez).
	manifestEnCok = 4 << 20
	axmlDosya     = 0x0003
	axmlHavuz     = 0x0001
	axmlOgeBasi   = 0x0102
	axmlUTF8      = 1 << 8
	axmlYok       = 0xffffffff
	axmlDizgiTipi = 0x03
)

var (
	errManifestYok   = errors.New("kökte tek AndroidManifest.xml yok")
	errManifestBozuk = errors.New("AndroidManifest.xml okunamadı")
	errAxml          = errors.New("ikili AndroidManifest.xml çözülemedi")
)

// zipGirdisiOku, girdinin acilmis icerigini okur: yerel baslik, Store ya da
// Deflate, en cok enCok bayt; boyut ve CRC-32 denetlenir.
func zipGirdisiOku(r io.ReaderAt, boyut int64, g *zipGirdisi, enCok int64) ([]byte, error) {
	if g == nil {
		return nil, errManifestYok
	}
	if g.acik <= 0 || g.acik > enCok || g.sikisik < 0 || g.ofset < 0 || g.ofset > boyut-30 {
		return nil, errManifestBozuk
	}
	var yb [30]byte
	if _, err := r.ReadAt(yb[:], g.ofset); err != nil {
		return nil, errManifestBozuk
	}
	le := binary.LittleEndian
	if le.Uint32(yb[:]) != 0x04034b50 {
		return nil, errManifestBozuk
	}
	bas := g.ofset + 30 + int64(le.Uint16(yb[26:])) + int64(le.Uint16(yb[28:]))
	if bas > boyut || g.sikisik > boyut-bas {
		return nil, errManifestBozuk
	}
	var kaynak io.Reader = io.NewSectionReader(r, bas, g.sikisik)
	switch g.yontem {
	case 0: // Store
	case 8: // Deflate
		fr := flate.NewReader(kaynak)
		defer fr.Close()
		kaynak = fr
	default:
		return nil, errManifestBozuk
	}
	veri, err := io.ReadAll(io.LimitReader(kaynak, g.acik+1))
	if err != nil || int64(len(veri)) != g.acik || crc32.ChecksumIEEE(veri) != g.crc {
		return nil, errManifestBozuk
	}
	return veri, nil
}

// manifestPaketi, APK'nin (oz: ayni dosyanin zipOzetiOku ozeti) ikili
// AndroidManifest.xml'indeki paket adini okur; ad PaketGecerli olmalidir.
func manifestPaketi(r io.ReaderAt, boyut int64, oz *zipOzeti) (string, error) {
	if oz == nil {
		return "", errManifestYok
	}
	veri, err := zipGirdisiOku(r, boyut, oz.manifestGirdi, manifestEnCok)
	if err != nil {
		return "", err
	}
	p, err := axmlPaketi(veri)
	if err != nil {
		return "", err
	}
	if !PaketGecerli(p) {
		return "", fmt.Errorf("%w: paket adı geçersiz (%q)", errAxml, kisa(p, 60))
	}
	return p, nil
}

// dosyaManifestPaketi, diskteki APK'nin manifestindeki paket adidir
// (okunamazsa "").
func dosyaManifestPaketi(yol string) string {
	f, err := os.Open(yol)
	if err != nil {
		return ""
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil {
		return ""
	}
	oz, err := zipOzetiOku(f, st.Size())
	if err != nil {
		return ""
	}
	p, err := manifestPaketi(f, st.Size(), oz)
	if err != nil {
		return ""
	}
	return p
}

// axmlPaketi, ikili manifestin kok ogesinin package ozniteligini dondurur.
func axmlPaketi(b []byte) (string, error) {
	le := binary.LittleEndian
	if len(b) < 8 || le.Uint16(b) != axmlDosya {
		return "", errAxml
	}
	son := int64(len(b))
	if n := int64(le.Uint32(b[4:])); n < son { // bildirilen boy daha kisaysa ona gore
		son = n
	}
	i := int64(le.Uint16(b[2:]))
	if i < 8 || i > son {
		return "", errAxml
	}
	var havuz *dizgiHavuzu
	for i+8 <= son {
		tur, hb, boy := le.Uint16(b[i:]), int64(le.Uint16(b[i+2:])), int64(le.Uint32(b[i+4:]))
		if hb < 8 || hb > boy || boy > son-i {
			return "", errAxml
		}
		p := b[i : i+boy]
		switch tur {
		case axmlHavuz:
			if havuz == nil {
				h, err := dizgiHavuzuOku(p, int(hb))
				if err != nil {
					return "", err
				}
				havuz = h
			}
		case axmlOgeBasi:
			if havuz == nil {
				return "", errAxml
			}
			return manifestOgesi(p, int(hb), havuz)
		}
		i += boy
	}
	return "", errAxml
}

// dizgiHavuzu, AXML dizgi havuzu parcasidir.
type dizgiHavuzu struct {
	p        []byte // havuz parcasi (basligi dahil)
	ofsetler []byte // dizgi ofsetleri (u32, dizgilerin basina gore)
	bas      int64  // dizgilerin parca icindeki basi
	utf8     bool
}

func dizgiHavuzuOku(p []byte, hb int) (*dizgiHavuzu, error) {
	le := binary.LittleEndian
	if hb < 28 || hb > len(p) {
		return nil, errAxml
	}
	n, bayrak, bas := int64(le.Uint32(p[8:])), le.Uint32(p[16:]), int64(le.Uint32(p[20:]))
	if n > int64(len(p)-hb)/4 || bas > int64(len(p)) {
		return nil, errAxml
	}
	return &dizgiHavuzu{p: p, ofsetler: p[hb : hb+int(n)*4], bas: bas, utf8: bayrak&axmlUTF8 != 0}, nil
}

// al, i. dizgiyi dondurur (sinir disi ya da bozuksa false).
func (h *dizgiHavuzu) al(i uint32) (string, bool) {
	if int64(i) >= int64(len(h.ofsetler)/4) {
		return "", false
	}
	o := h.bas + int64(binary.LittleEndian.Uint32(h.ofsetler[4*int64(i):]))
	if o >= int64(len(h.p)) {
		return "", false
	}
	d := h.p[o:]
	if h.utf8 {
		_, k, ok := uzunluk8(d) // UTF-16 karakter sayisi (kullanilmaz)
		if !ok {
			return "", false
		}
		d = d[k:]
		n, k, ok := uzunluk8(d)
		if !ok || n > len(d)-k || !utf8.Valid(d[k:k+n]) {
			return "", false
		}
		return string(d[k : k+n]), true
	}
	n, k, ok := uzunluk16(d)
	if !ok || int64(n) > int64(len(d)-k)/2 {
		return "", false
	}
	u := make([]uint16, n)
	for j := range u {
		u[j] = binary.LittleEndian.Uint16(d[k+2*j:])
	}
	return string(utf16.Decode(u)), true
}

// uzunluk8, UTF-8 havuzundaki uzunluktur: 1 bayt; ust bit isaretliyse 2 bayt (15 bit).
func uzunluk8(d []byte) (n, k int, ok bool) {
	if len(d) < 1 {
		return 0, 0, false
	}
	if d[0]&0x80 == 0 {
		return int(d[0]), 1, true
	}
	if len(d) < 2 {
		return 0, 0, false
	}
	return int(d[0]&0x7f)<<8 | int(d[1]), 2, true
}

// uzunluk16, UTF-16 havuzundaki uzunluktur: u16; ust bit isaretliyse u32 (31 bit).
func uzunluk16(d []byte) (n, k int, ok bool) {
	if len(d) < 2 {
		return 0, 0, false
	}
	v := int(binary.LittleEndian.Uint16(d))
	if v&0x8000 == 0 {
		return v, 2, true
	}
	if len(d) < 4 {
		return 0, 0, false
	}
	return (v&0x7fff)<<16 | int(binary.LittleEndian.Uint16(d[2:])), 4, true
}

// manifestOgesi, ilk oge basi parcasindan (kok oge "manifest" olmali) ad
// alanisiz "package" ozniteliginin dizgi degerini okur.
func manifestOgesi(p []byte, hb int, h *dizgiHavuzu) (string, error) {
	le := binary.LittleEndian
	if hb+20 > len(p) {
		return "", errAxml
	}
	e := p[hb:]
	if ad, ok := h.al(le.Uint32(e[4:])); !ok || ad != "manifest" {
		return "", errAxml
	}
	bas, boy, say := int(le.Uint16(e[8:])), int(le.Uint16(e[10:])), int(le.Uint16(e[12:]))
	if boy < 20 {
		return "", errAxml
	}
	for j := 0; j < say; j++ {
		o := bas + j*boy
		if o+20 > len(e) {
			return "", errAxml
		}
		a := e[o:]
		if le.Uint32(a) != axmlYok {
			continue // ad alanli (android:...) oznitelik
		}
		if ad, ok := h.al(le.Uint32(a[4:])); !ok || ad != "package" {
			continue
		}
		if v := le.Uint32(a[8:]); v != axmlYok {
			if s, ok := h.al(v); ok {
				return s, nil
			}
		}
		if a[15] == axmlDizgiTipi {
			if s, ok := h.al(le.Uint32(a[16:])); ok {
				return s, nil
			}
		}
		return "", errAxml
	}
	return "", errAxml
}
