package servis

import "time"

// sonGirdiYasi (0.7.23), parcanin bildirdigi son girdi anindan (Unix ms; 0
// bilinmiyor) nabiz yukundeki yasi (sn) hesaplar. Bilinmiyorsa nil; saat
// geri kaymissa (gelecekteki an) 0.
func sonGirdiYasi(ms int64, simdi time.Time) *int64 {
	if ms <= 0 {
		return nil
	}
	yas := int64(simdi.Sub(time.UnixMilli(ms)) / time.Second)
	if yas < 0 {
		yas = 0
	}
	return &yas
}
