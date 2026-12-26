package tv

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"sort"
	"strings"
)

// Bu dosya APK'nin imza sertifikasinin SHA-256 ozetini saf Go ile okur (APK
// Signature Scheme v2/v3; source.android.com/docs/security/features/apksigning):
// zip'in sonundaki EOCD -> merkez dizinin ofseti -> hemen onundeki "APK
// Signing Block" ("APK Sig Block 42" sihri) -> kimlik-deger ciftleri -> v2
// (0x7109871a), v3 (0xf05368c0) ve v3.1 (0x1b93ad61) bloklari -> imzacilar ->
// imzali veri -> sertifikalar. Ozet, imzacinin ilk sertifikasinin DER
// baytlarinin SHA-256'sidir (apksigner'in "certificate SHA-256 digest"i).
//
// Imza burada KRIPTOGRAFIK OLARAK DOGRULANMAZ (icerik ozetleri ve imzanin
// kendisi): onu kurulumda Android yapar; v2/v3 blogu olan ve dogrulanamayan
// APK kurulmaz. Buradaki soru "Android'in dogrulayacagi imzaci hangi
// sertifikayi tasiyor"dur. Android'in hangi imzaciyi sectigi cihazin SDK'sina
// bagli olabildiginden (v3 imzacilarinin SDK araliklari, v3.1, eski
// cihazlarda v2) bloklardaki BUTUN imzacilarin sertifikalari toplanir; birden
// cok farkli sertifika varsa ozet "okunamadi" sayilir (--imza ile kurulmaz).

const (
	eocdImzasi    = 0x06054b50
	eocdEnKisa    = 22
	imzaBlokSihri = "APK Sig Block 42"
	imzaKimlikV2  = 0x7109871a
	imzaKimlikV3  = 0xf05368c0
	imzaKimlikV31 = 0x1b93ad61
	// imzaBlokEnCok, bellege okunan imza blogunun en buyugudur (gercek
	// bloklar birkac KiB'tir; hizalama dolgusu 4 KiB'i asmaz).
	imzaBlokEnCok = 16 << 20
)

var (
	errZipSonuYok   = errors.New("zip sonu (EOCD) bulunamadı")
	errZip64        = errors.New("zip64 desteklenmiyor")
	errZipBozuk     = errors.New("zip merkez dizini bozuk")
	errImzaBloguYok = errors.New("APK imza bloğu (v2/v3) yok: yalnız v1 (JAR) imzalı ya da imzasız")
	errImzaV2V3Yok  = errors.New("imza bloğunda v2/v3 imzası yok")
	errImzaBozuk    = errors.New("imza bloğu bozuk")
)

// cokSertifikaHatasi, imza bloklarinda birden cok farkli imzaci sertifikasi
// oldugunu soyler (anahtar dondurme ya da cok imzaci).
type cokSertifikaHatasi struct{ ozetler []string }

func (h *cokSertifikaHatasi) Error() string {
	k := make([]string, len(h.ozetler))
	for i, o := range h.ozetler {
		k[i] = o[:16] + "…"
	}
	return "birden çok imza sertifikası (anahtar döndürme ya da çok imzacı): " + strings.Join(k, ", ")
}

// zipSonu, zip'in "end of central directory" kaydidir.
type zipSonu struct {
	konum   int64 // EOCD'nin dosyadaki yeri
	cdOfset int64 // merkez dizinin basi
	cdBoyut int64
	girdi   int
}

// zipSonuBul, EOCD'yi sondan geriye arar (yorum en cok 64 KiB); yorum boyu
// dosyanin sonuyla tutan son kayit secilir. zip64 desteklenmez (kur'un
// paketleri 512 MiB'i asmaz).
func zipSonuBul(r io.ReaderAt, boyut int64) (zipSonu, error) {
	if boyut < eocdEnKisa {
		return zipSonu{}, errZipSonuYok
	}
	ara := min(boyut, eocdEnKisa+0xffff)
	t := make([]byte, ara)
	if _, err := r.ReadAt(t, boyut-ara); err != nil && !errors.Is(err, io.EOF) {
		return zipSonu{}, err
	}
	le := binary.LittleEndian
	for i := len(t) - eocdEnKisa; i >= 0; i-- {
		if le.Uint32(t[i:]) != eocdImzasi || i+eocdEnKisa+int(le.Uint16(t[i+20:])) != len(t) {
			continue
		}
		z := zipSonu{konum: boyut - ara + int64(i), girdi: int(le.Uint16(t[i+10:])), cdBoyut: int64(le.Uint32(t[i+12:])), cdOfset: int64(le.Uint32(t[i+16:]))}
		if z.girdi == 0xffff || z.cdBoyut == 0xffffffff || z.cdOfset == 0xffffffff {
			return zipSonu{}, errZip64
		}
		if z.cdOfset+z.cdBoyut > z.konum {
			return zipSonu{}, errZipBozuk
		}
		return z, nil
	}
	return zipSonu{}, errZipSonuYok
}

// dilim, uzunluk onekli (uint32, kucuk uclu) alanlari okur; tasma denetimli.
type dilim []byte

func (d *dilim) onekli() (dilim, bool) {
	if len(*d) < 4 {
		return nil, false
	}
	n := uint64(binary.LittleEndian.Uint32(*d))
	if n > uint64(len(*d)-4) {
		return nil, false
	}
	v := (*d)[4 : 4+n]
	*d = (*d)[4+n:]
	return v, true
}

// imzaciSertifikalari, v2/v3/v3.1 blogunun degerindeki her imzacinin ilk
// sertifikasini (DER) dondurur. Imzaci: imzali veri (ozetler, sertifikalar,
// ...), imzalar, acik anahtar; v2 ve v3'te imzali verinin ilk iki alani aynidir.
func imzaciSertifikalari(deger []byte) ([][]byte, error) {
	d := dilim(deger)
	imzacilar, ok := d.onekli()
	if !ok {
		return nil, errImzaBozuk
	}
	var l [][]byte
	for len(imzacilar) > 0 {
		imzaci, ok := imzacilar.onekli()
		if !ok {
			return nil, errImzaBozuk
		}
		veri, ok := imzaci.onekli()
		if !ok {
			return nil, errImzaBozuk
		}
		if _, ok := veri.onekli(); !ok { // ozetler
			return nil, errImzaBozuk
		}
		sertifikalar, ok := veri.onekli()
		if !ok {
			return nil, errImzaBozuk
		}
		ilk, ok := sertifikalar.onekli()
		if !ok || len(ilk) == 0 {
			return nil, errImzaBozuk
		}
		l = append(l, ilk)
	}
	if len(l) == 0 {
		return nil, errImzaBozuk
	}
	return l, nil
}

// apkImzasi, APK'nin imza sertifikasinin SHA-256 ozetini (64 kucuk hex)
// okur. Blok yoksa errImzaBloguYok; birden cok farkli sertifika varsa
// *cokSertifikaHatasi.
func apkImzasi(r io.ReaderAt, boyut int64) (string, error) {
	z, err := zipSonuBul(r, boyut)
	if err != nil {
		return "", err
	}
	if z.cdOfset < 32 {
		return "", errImzaBloguYok
	}
	var son [24]byte
	if _, err := r.ReadAt(son[:], z.cdOfset-24); err != nil {
		return "", errZipBozuk
	}
	if string(son[8:]) != imzaBlokSihri {
		return "", errImzaBloguYok
	}
	le := binary.LittleEndian
	blokBoyu := le.Uint64(son[:8])
	if blokBoyu < 24 || blokBoyu > imzaBlokEnCok || int64(blokBoyu)+8 > z.cdOfset {
		return "", errImzaBozuk
	}
	blok := make([]byte, blokBoyu+8)
	if _, err := r.ReadAt(blok, z.cdOfset-int64(blokBoyu)-8); err != nil {
		return "", errImzaBozuk
	}
	if le.Uint64(blok) != blokBoyu {
		return "", errImzaBozuk
	}
	ciftler := blok[8 : len(blok)-24]
	bloklar := map[uint32][]byte{}
	for len(ciftler) > 0 {
		if len(ciftler) < 12 {
			return "", errImzaBozuk
		}
		n := le.Uint64(ciftler)
		if n < 4 || n > uint64(len(ciftler)-8) {
			return "", errImzaBozuk
		}
		kimlik := le.Uint32(ciftler[8:])
		if _, var_ := bloklar[kimlik]; var_ {
			return "", fmt.Errorf("%w: kimlik %#x iki kez var", errImzaBozuk, kimlik)
		}
		bloklar[kimlik] = ciftler[12 : 8+n]
		ciftler = ciftler[8+n:]
	}
	ozetler := map[string]bool{}
	var_ := false
	for _, kimlik := range []uint32{imzaKimlikV2, imzaKimlikV3, imzaKimlikV31} {
		deger, ok := bloklar[kimlik]
		if !ok {
			continue
		}
		var_ = true
		l, err := imzaciSertifikalari(deger)
		if err != nil {
			return "", err
		}
		for _, s := range l {
			o := sha256.Sum256(s)
			ozetler[hex.EncodeToString(o[:])] = true
		}
	}
	if !var_ {
		return "", errImzaV2V3Yok
	}
	if len(ozetler) != 1 {
		h := &cokSertifikaHatasi{}
		for o := range ozetler {
			h.ozetler = append(h.ozetler, o)
		}
		sort.Strings(h.ozetler)
		return "", h
	}
	for o := range ozetler {
		return o, nil
	}
	return "", errImzaBozuk
}
