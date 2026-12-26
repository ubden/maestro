//go:build windows && (amd64 || arm64)

package ses

import (
	"encoding/binary"
	"testing"
)

func dalgaBicimi(etiket, kanal uint16, hz uint32, bit uint16, alt uint16) []byte {
	b := make([]byte, 40)
	binary.LittleEndian.PutUint16(b[0:], etiket)
	binary.LittleEndian.PutUint16(b[2:], kanal)
	binary.LittleEndian.PutUint32(b[4:], hz)
	binary.LittleEndian.PutUint16(b[12:], kanal*bit/8)
	binary.LittleEndian.PutUint32(b[8:], hz*uint32(kanal*bit/8))
	binary.LittleEndian.PutUint16(b[14:], bit)
	if etiket == 0xFFFE {
		binary.LittleEndian.PutUint16(b[16:], 22)
		binary.LittleEndian.PutUint16(b[18:], bit)
		binary.LittleEndian.PutUint32(b[24:], uint32(alt))
		copy(b[28:], []byte{0x00, 0x00, 0x10, 0x00, 0x80, 0x00, 0x00, 0xAA, 0x00, 0x38, 0x9B, 0x71})
	}
	return b
}

func TestBicimCoz(t *testing.T) {
	durumlar := []struct {
		b    []byte
		tur  OrnekTuru
		hata bool
	}{
		{dalgaBicimi(0xFFFE, 2, 48000, 32, 3), OrnekFloat32, false},
		{dalgaBicimi(0xFFFE, 1, 44100, 16, 1), OrnekPCM16, false},
		{dalgaBicimi(0xFFFE, 4, 96000, 24, 1), OrnekPCM24, false},
		{dalgaBicimi(3, 2, 48000, 32, 0)[:18], OrnekFloat32, false},
		{dalgaBicimi(1, 1, 16000, 16, 0)[:18], OrnekPCM16, false},
		{dalgaBicimi(0xFFFE, 2, 48000, 8, 1), 0, true},
	}
	for i, d := range durumlar {
		if n := bicimUzunlugu(d.b[:18]); n > len(d.b) {
			t.Fatalf("%d: uzunluk %d > %d", i, n, len(d.b))
		} else if (len(d.b) == 40) != (n == 40) {
			t.Errorf("%d: başlıktan uzunluk %d, veri %d", i, n, len(d.b))
		}
		b, err := bicimCoz(d.b[:bicimUzunlugu(d.b[:18])])
		if d.hata {
			if err == nil {
				t.Errorf("%d: hata bekleniyordu", i)
			}
			continue
		}
		if err != nil || b.Tur != d.tur || b.Blok == 0 || b.Hz == 0 {
			t.Errorf("%d: %+v %v, tür %v bekleniyordu", i, b, err, d.tur)
		}
	}
}
