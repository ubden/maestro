package servis

import (
	"testing"
	"time"
)

func TestSonGirdiYasi(t *testing.T) {
	simdi := time.Date(2026, 12, 11, 12, 0, 0, 0, time.UTC)
	if sonGirdiYasi(0, simdi) != nil || sonGirdiYasi(-1, simdi) != nil {
		t.Fatal("bilinmeyen son girdi nil olmali")
	}
	if y := sonGirdiYasi(simdi.Add(-90*time.Second).UnixMilli(), simdi); y == nil || *y != 90 {
		t.Fatalf("90 sn beklenirdi: %v", y)
	}
	if y := sonGirdiYasi(simdi.Add(5*time.Second).UnixMilli(), simdi); y == nil || *y != 0 {
		t.Fatalf("gelecekteki an 0 olmali: %v", y)
	}
}
