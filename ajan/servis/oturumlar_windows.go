//go:build windows

package servis

import (
	"context"
	"errors"
	"fmt"
	"net"
	"os/exec"
	"os/user"
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

const (
	taramaAraligi     = 10 * time.Second // oturum olaylari kacirilirsa diye
	hizliCikis        = 30 * time.Second // bundan kisa yasayan parca "cokmus" sayilir
	enUzunYenidenBekl = 60 * time.Second
	kapanisBeklemesi  = 5 * time.Second
)

// CikisZatenCalisiyor, oturumda ayni onekli parca zaten calisirken yeni
// parcanin ciktigi koddur (tek ornek kilidi). Servis bunu cokme saymaz.
const CikisZatenCalisiyor = 3

// oturumKaydi, servisin izledigi tek kullanici oturumudur.
type oturumKaydi struct {
	kimlik    uint32
	kullanici string
	sid       string
	durum     uint32
	konsol    bool
	kilitli   bool

	dinleyici net.Listener
	baglanti  *yardimciBaglantisi
	surec     windows.Handle // izlenen parca sureci (baslatilan ya da benimsenen)
	pid       uint32
	baslama   time.Time
	yeniden   int
	ardisik   int
	sonraki   time.Time
	sonHata   string
	gorulmedi bool
}

// oturumYoneticisi, oturumlari bulur, her biri icin boru acar ve oturum
// parcasini baslatip denetler.
type oturumYoneticisi struct {
	s *Servis

	mu       sync.Mutex
	kayitlar map[uint32]*oturumKaydi
	kapandi  bool
	tetik    chan struct{}
}

func yeniOturumYoneticisi(s *Servis) *oturumYoneticisi {
	return &oturumYoneticisi{s: s, kayitlar: map[uint32]*oturumKaydi{}, tetik: make(chan struct{}, 1)}
}

// tetikle, yeniden taramayi ister (bloklamaz).
func (y *oturumYoneticisi) tetikle() {
	select {
	case y.tetik <- struct{}{}:
	default:
	}
}

// dongu, baslangicta, her tetikte ve 10 sn'de bir tarar.
func (y *oturumYoneticisi) dongu(dur <-chan struct{}) {
	t := time.NewTicker(taramaAraligi)
	defer t.Stop()
	y.tara()
	for {
		select {
		case <-dur:
			return
		case <-t.C:
		case <-y.tetik:
		}
		y.tara()
	}
}

// bulunanOturum, taramada gorulen oturumdur.
type bulunanOturum struct {
	wtsOturum
	sid string
}

// listele, kipine gore oturumlari bulur: servis kipinde butun etkilesimli
// oturumlar; onplan kipinde yalniz bu surecin oturumu (kullanici bu sureçtir).
func (y *oturumYoneticisi) listele() ([]bulunanOturum, error) {
	if y.s.ayar.Onplan {
		kimlik := oturumipc.GecerliOturum()
		o := wtsOturum{kimlik: kimlik, durum: windows.WTSActive, konsol: kimlik == windows.WTSGetActiveConsoleSessionId()}
		if k, a, kilit, err := oturumAyrintisi(kimlik); err == nil {
			o.kullanici, o.alan, o.kilitli = k, a, kilit
		}
		if o.kullanici == "" {
			if u, err := user.Current(); err == nil {
				o.kullanici = u.Username
				if i := strings.LastIndexByte(o.kullanici, '\\'); i >= 0 {
					o.kullanici = o.kullanici[i+1:]
				}
			}
		}
		sid, err := oturumipc.GecerliKullaniciSID()
		if err != nil {
			return nil, err
		}
		return []bulunanOturum{{wtsOturum: o, sid: sid}}, nil
	}
	liste, err := oturumlariListele()
	if err != nil {
		return nil, err
	}
	var sonuc []bulunanOturum
	for _, o := range liste {
		sid, err := oturumKullaniciSID(o.kimlik)
		if err != nil {
			continue // oturum kapaniyor ya da belirtec yok
		}
		sonuc = append(sonuc, bulunanOturum{wtsOturum: o, sid: sid})
	}
	return sonuc, nil
}

// boruSDDL, oturum borusunun erisim listesidir: servis kipinde SYSTEM tam,
// oturum kullanicisi yalniz istemci erisimi; onplan kipinde sunucu da bu
// kullanicidir, ona tam erisim verilir (yeni boru ornegi acabilmesi icin).
func (y *oturumYoneticisi) boruSDDL(sid string) string {
	if y.s.ayar.Onplan {
		return oturumipc.SDDL([]string{oturumipc.SIDSistem, sid}, nil)
	}
	return oturumipc.SDDL([]string{oturumipc.SIDSistem}, []string{sid})
}

// tara, oturum listesini gunceller, eksik borulari acar, parcasi olmayan
// oturumlarda parcayi baslatir.
func (y *oturumYoneticisi) tara() {
	liste, err := y.listele()
	if err != nil {
		y.s.gunluk.Printf("oturumlar listelenemedi: %v", err)
		return
	}
	degisti := false
	y.mu.Lock()
	if y.kapandi {
		y.mu.Unlock()
		return
	}
	for _, k := range y.kayitlar {
		k.gorulmedi = true
	}
	for _, o := range liste {
		k := y.kayitlar[o.kimlik]
		if k != nil && k.sid != o.sid {
			// Ayni kimlikle baska kullanici (oturum kapanip acilmis): eskiyi birak.
			y.kaldirKilitli(k)
			k = nil
		}
		if k == nil {
			k = &oturumKaydi{kimlik: o.kimlik, sid: o.sid}
			y.kayitlar[o.kimlik] = k
			degisti = true
			y.s.gunluk.Printf("oturum bulundu: %d (%s)", o.kimlik, o.kullanici)
		}
		if k.kullanici != o.kullanici || k.durum != o.durum || k.konsol != o.konsol || k.kilitli != o.kilitli {
			degisti = true
		}
		k.kullanici, k.durum, k.konsol, k.kilitli = o.kullanici, o.durum, o.konsol, o.kilitli
		k.gorulmedi = false
		if k.dinleyici == nil {
			yol := oturumipc.OturumBorusu(y.s.onek, k.kimlik)
			l, err := oturumipc.Dinle(yol, y.boruSDDL(k.sid))
			if err != nil {
				k.sonHata = "boru açılamadı: " + err.Error()
				y.s.gunluk.Printf("oturum %d borusu açılamadı (%s): %v", k.kimlik, yol, err)
			} else {
				k.dinleyici = l
				go y.kabulDongusu(k.kimlik, l)
			}
		}
	}
	for id, k := range y.kayitlar {
		if k.gorulmedi {
			y.s.gunluk.Printf("oturum kapandı: %d (%s)", id, k.kullanici)
			y.kaldirKilitli(k)
			degisti = true
		}
	}
	simdi := time.Now()
	var baslat []*oturumKaydi
	for _, k := range y.kayitlar {
		if k.dinleyici != nil && k.baglanti == nil && k.surec == 0 && !simdi.Before(k.sonraki) {
			baslat = append(baslat, k)
		}
	}
	y.mu.Unlock()

	for _, k := range baslat {
		y.parcaBaslat(k)
	}
	if degisti {
		y.s.bilgiDegisti()
	}
}

// kaldirKilitli, kaydi siler: boru kapanir, parcaya cik denir (y.mu tutulur).
func (y *oturumYoneticisi) kaldirKilitli(k *oturumKaydi) {
	delete(y.kayitlar, k.kimlik)
	if k.dinleyici != nil {
		_ = k.dinleyici.Close()
		k.dinleyici = nil
	}
	if k.baglanti != nil {
		_ = k.baglanti.kapanIste("oturum_kapandi")
		k.baglanti.kapat()
		k.baglanti = nil
	}
}

// parcaArgumanlari, oturum parcasinin komut satiri argumanlaridir.
func (y *oturumYoneticisi) parcaArgumanlari() []string {
	arg := []string{"oturum", "--boru-onek", y.s.onek}
	if y.s.ayar.Onplan {
		arg = append(arg, "--onplan")
		if y.s.ayar.Tepsisiz {
			arg = append(arg, "--tepsisiz")
		}
	}
	return arg
}

// parcaBaslat, oturumda parcayi baslatir ve surecini izlemeye alir.
func (y *oturumYoneticisi) parcaBaslat(k *oturumKaydi) {
	var (
		h   windows.Handle
		pid uint32
		err error
	)
	if y.s.ayar.Onplan {
		h, pid, err = y.cocukBaslat()
	} else {
		h, pid, err = kullaniciOlarakBaslat(k.kimlik, y.s.exe, y.parcaArgumanlari())
	}
	y.mu.Lock()
	defer y.mu.Unlock()
	if err != nil {
		k.sonHata = err.Error()
		k.ardisik++
		k.sonraki = time.Now().Add(yenidenBekleme(k.ardisik))
		y.s.gunluk.Printf("oturum %d parçası başlatılamadı: %v (%s sonra yeniden)", k.kimlik, err, yenidenBekleme(k.ardisik))
		return
	}
	if y.kayitlar[k.kimlik] != k || y.kapandi {
		// Bu arada oturum kapandi ya da servis duruyor.
		_ = windows.TerminateProcess(h, 1)
		windows.CloseHandle(h)
		return
	}
	k.surec, k.pid, k.baslama = h, pid, time.Now()
	k.sonHata = ""
	y.s.gunluk.Printf("oturum %d parçası başlatıldı (PID %d)", k.kimlik, pid)
	go y.izle(k, h, pid)
}

// cocukBaslat, onplan kipinde parcayi bu surecin cocugu olarak baslatir.
func (y *oturumYoneticisi) cocukBaslat() (windows.Handle, uint32, error) {
	var cmd *exec.Cmd
	if f := y.s.ayar.YardimciKomutu; f != nil {
		cmd = f(y.s.onek)
	} else {
		cmd = exec.Command(y.s.exe, y.parcaArgumanlari()...)
	}
	if cmd.SysProcAttr == nil {
		cmd.SysProcAttr = &syscall.SysProcAttr{}
	}
	cmd.SysProcAttr.CreationFlags |= windows.CREATE_NO_WINDOW
	if err := cmd.Start(); err != nil {
		return 0, 0, err
	}
	pid := uint32(cmd.Process.Pid)
	h, err := windows.OpenProcess(windows.SYNCHRONIZE|windows.PROCESS_QUERY_LIMITED_INFORMATION|windows.PROCESS_TERMINATE, false, pid)
	if err != nil {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		return 0, 0, err
	}
	go func() { _ = cmd.Wait() }()
	return h, pid, nil
}

// yenidenBekleme, ardisik n. cokmeden sonraki beklemedir: 1, 2, 4... en cok 60 sn.
func yenidenBekleme(n int) time.Duration {
	sure := time.Second
	for i := 1; i < n && sure < enUzunYenidenBekl; i++ {
		sure *= 2
	}
	if sure > enUzunYenidenBekl {
		sure = enUzunYenidenBekl
	}
	return sure
}

// izle, parca surecinin bitmesini bekler ve yeniden baslatmayi planlar.
// Tutamagi yalniz bu islev kapatir.
func (y *oturumYoneticisi) izle(k *oturumKaydi, h windows.Handle, pid uint32) {
	_, _ = windows.WaitForSingleObject(h, windows.INFINITE)
	var kod uint32
	_ = windows.GetExitCodeProcess(h, &kod)
	windows.CloseHandle(h)

	y.mu.Lock()
	if k.surec != h {
		y.mu.Unlock()
		return
	}
	k.surec, k.pid = 0, 0
	yasadi := time.Since(k.baslama)
	var bekle time.Duration
	switch {
	case kod == CikisZatenCalisiyor:
		bekle = 10 * time.Second
	case yasadi < hizliCikis:
		k.ardisik++
		bekle = yenidenBekleme(k.ardisik)
	default:
		k.ardisik = 0
		bekle = yenidenBekleme(1)
	}
	if kod != CikisZatenCalisiyor {
		k.yeniden++
	}
	k.sonraki = time.Now().Add(bekle)
	kapandi := y.kapandi
	y.mu.Unlock()
	if kapandi {
		return
	}
	y.s.gunluk.Printf("oturum %d parçası çıktı (PID %d, kod %d, %s yaşadı); %s sonra yeniden başlatılacak", k.kimlik, pid, kod, yasadi.Round(time.Second), bekle)
	time.AfterFunc(bekle, y.tetikle)
}

// kabulDongusu, oturum borusuna gelen baglantilari kabul eder.
func (y *oturumYoneticisi) kabulDongusu(kimlik uint32, l net.Listener) {
	for {
		conn, err := l.Accept()
		if err != nil {
			return
		}
		go y.baglantiKabul(kimlik, conn)
	}
}

// istemciDogrula, boruya baglanan surecin bu oturumdaki parca oldugunu
// denetler: surecin oturumu, imaj yolu (kurulu ikili) ve belirtec kullanicisi.
func (y *oturumYoneticisi) istemciDogrula(conn net.Conn, kimlik uint32, sid string) (uint32, error) {
	pid, err := oturumipc.IstemciPID(conn)
	if err != nil {
		return 0, fmt.Errorf("istemci süreci alınamadı: %w", err)
	}
	sk, err := oturumipc.SurecBilgisi(pid)
	if err != nil {
		return pid, err
	}
	if sk.Oturum != kimlik {
		return pid, fmt.Errorf("istemci başka oturumda (%d, beklenen %d)", sk.Oturum, kimlik)
	}
	if sk.SID == "" || !strings.EqualFold(sk.SID, sid) {
		return pid, fmt.Errorf("istemci başka bir kullanıcı (%s, beklenen %s)", sk.SID, sid)
	}
	if !oturumipc.YolEsit(sk.Imaj, y.s.exe) {
		if eskiParcaImaji(sk.Imaj, y.s.exe, oturumipc.YolEsit) {
			// Guncellemeden kalan eski parca (yedek ikiliden calisiyor): o
			// surup gittikce yeni parca baslayamaz (tek ornek kilidi).
			y.s.gunluk.Printf("oturum %d: eski sürümün parçası (%s, PID %d) sonlandırılıyor", kimlik, sk.Imaj, pid)
			surecSonlandirSonra(pid, 0, y.s.gunluk)
		}
		return pid, fmt.Errorf("istemci başka bir ikili (%s, beklenen %s)", sk.Imaj, y.s.exe)
	}
	return pid, nil
}

// surecSonlandirSonra, surec sure sonunda hala yasiyorsa sonlandirir.
// Tutamak hemen alinir; PID yeniden kullanilsa bile baska surec etkilenmez.
func surecSonlandirSonra(pid uint32, sure time.Duration, gunluk interface{ Printf(string, ...any) }) {
	h, err := windows.OpenProcess(windows.PROCESS_TERMINATE|windows.SYNCHRONIZE, false, pid)
	if err != nil {
		return // cikmis
	}
	go func() {
		defer windows.CloseHandle(h)
		if olay, _ := windows.WaitForSingleObject(h, uint32(sure.Milliseconds())); olay == windows.WAIT_OBJECT_0 {
			return // kendisi cikti
		}
		if err := windows.TerminateProcess(h, 1); err == nil {
			gunluk.Printf("eski parça sonlandırıldı (PID %d)", pid)
		}
	}()
}

// eskiParcalariSonlandir, guncellemeden sonra bu ikilinin yedeginden (.eski)
// ya da geri alinan kopyasindan (.bozuk) calisan surecleri (eski surumun
// oturum parcalari) sonlandirir; yerlerine yeni surumun parcasi baslar.
func (s *Servis) eskiParcalariSonlandir() {
	anlik, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return
	}
	defer windows.CloseHandle(anlik)
	var g windows.ProcessEntry32
	g.Size = uint32(unsafe.Sizeof(g))
	ben := windows.GetCurrentProcessId()
	for err = windows.Process32First(anlik, &g); err == nil; err = windows.Process32Next(anlik, &g) {
		ad := strings.ToLower(windows.UTF16ToString(g.ExeFile[:]))
		if g.ProcessID == ben || !strings.HasPrefix(ad, "maestro-ajan-istemci") {
			continue
		}
		sk, err := oturumipc.SurecBilgisi(g.ProcessID)
		if err != nil || !eskiParcaImaji(sk.Imaj, s.exe, oturumipc.YolEsit) {
			continue
		}
		s.gunluk.Printf("eski sürümün süreci sonlandırılıyor: %s (PID %d, oturum %d)", sk.Imaj, g.ProcessID, sk.Oturum)
		surecSonlandirSonra(g.ProcessID, 0, s.gunluk)
	}
}

// baglantiKabul, yeni parca baglantisini dogrular ve kaydeder.
func (y *oturumYoneticisi) baglantiKabul(kimlik uint32, conn net.Conn) {
	y.mu.Lock()
	k := y.kayitlar[kimlik]
	sid := ""
	if k != nil {
		sid = k.sid
	}
	y.mu.Unlock()
	if k == nil {
		_ = conn.Close()
		return
	}
	pid, err := y.istemciDogrula(conn, kimlik, sid)
	if err != nil {
		y.s.gunluk.Printf("oturum %d borusuna doğrulanmayan bağlantı reddedildi (PID %d): %v", kimlik, pid, err)
		_ = conn.Close()
		return
	}
	ok, merhaba, err := merhabaOku(conn)
	if err != nil {
		y.s.gunluk.Printf("oturum %d parçası merhaba demedi (PID %d): %v", kimlik, pid, err)
		_ = conn.Close()
		return
	}
	yazici := oturumipc.YeniYazici(conn)
	if merhaba.Surum != y.s.ayar.Surum {
		y.s.gunluk.Printf("oturum %d parçasının sürümü farklı (%s, servis %s); kapatılıyor", kimlik, merhaba.Surum, y.s.ayar.Surum)
		_ = yazici.Yaz(oturumipc.Ileti{T: oturumipc.TKapan, Neden: "surum_farkli"})
		_ = conn.Close()
		// Guncellemeden sonra eski surumun parcasi: kapan'a uymazsa 5 sn
		// sonra sonlandirilir ki yeni surumun parcasi baslayabilsin.
		surecSonlandirSonra(pid, 5*time.Second, y.s.gunluk)
		return
	}
	yb := yeniYardimciBaglantisi(conn, merhaba, y.s.gunluk)
	yb.oturum = kimlik // borunun dogrulanmis oturumu (merhaba'daki beyan degil)
	yb.biletIste = y.s.masaBileti
	yb.masaDegisti = y.s.bilgiDegisti
	// Asama 13.8: el kontrolunun firlatma istekleri merkeze servisin kimligiyle gider.
	yb.firlatIste = func(ctx context.Context, istek oturumipc.Ileti) oturumipc.Ileti {
		return firlatYaniti(ctx, y.s.ist, istek)
	}
	yb.basla(ok, func() { y.baglantiKoptu(kimlik, yb) })
	y.mu.Lock()
	k = y.kayitlar[kimlik]
	switch {
	case k == nil || y.kapandi:
		y.mu.Unlock()
		_ = yb.kapanIste("servis_duruyor")
		yb.kapat()
		return
	case k.baglanti != nil:
		y.mu.Unlock()
		_ = yb.kapanIste("zaten_bagli")
		yb.kapat()
		return
	}
	k.baglanti = yb
	k.sonHata = ""
	if k.surec == 0 {
		// Servisten once baslamis (onceki servis surecinin) parcasi: benimse.
		if h, err := windows.OpenProcess(windows.SYNCHRONIZE|windows.PROCESS_QUERY_LIMITED_INFORMATION|windows.PROCESS_TERMINATE, false, pid); err == nil {
			k.surec, k.pid, k.baslama = h, pid, time.Now()
			go y.izle(k, h, pid)
		}
	}
	y.mu.Unlock()
	_ = yb.yaz(oturumipc.Ileti{T: oturumipc.THosgeldin, Surum: y.s.ayar.Surum})
	d := y.s.durum()
	_ = yb.durumYolla(&d)
	y.s.gunluk.Printf("oturum %d parçası bağlandı (PID %d, kullanıcı %s)", kimlik, pid, merhaba.Kullanici)
	y.s.bilgiDegisti()
}

// baglantiKoptu, parca baglantisi kapaninca cagrilir.
func (y *oturumYoneticisi) baglantiKoptu(kimlik uint32, yb *yardimciBaglantisi) {
	y.mu.Lock()
	k := y.kayitlar[kimlik]
	if k == nil || k.baglanti != yb {
		y.mu.Unlock()
		return // reddedilen ya da yerine gecilmis baglanti
	}
	k.baglanti = nil
	kapandi := y.kapandi
	y.mu.Unlock()
	if kapandi {
		return
	}
	y.s.gunluk.Printf("oturum %d parçasının bağlantısı kapandı", kimlik)
	// O parcanin masa biletleri artik kullanilmaz: merkez iptal etsin.
	go func() { _ = y.s.ist.MasaBiletIptal(kimlik) }()
	y.s.bilgiDegisti()
	time.AfterFunc(2*time.Second, y.tetikle)
}

// kilitDegisti, oturum olayindaki kilit/acma bilgisini isler.
func (y *oturumYoneticisi) kilitDegisti(kimlik uint32, kilitli bool) {
	y.mu.Lock()
	k := y.kayitlar[kimlik]
	degisti := k != nil && k.kilitli != kilitli
	if k != nil {
		k.kilitli = kilitli
	}
	y.mu.Unlock()
	if degisti {
		y.s.bilgiDegisti()
	}
}

// adaylar, yonlendirme icin oturum listesidir.
func (y *oturumYoneticisi) adaylar() []oturumAdayi {
	y.mu.Lock()
	defer y.mu.Unlock()
	l := make([]oturumAdayi, 0, len(y.kayitlar))
	for _, k := range y.kayitlar {
		l = append(l, oturumAdayi{Kimlik: k.kimlik, Kullanici: k.kullanici, Etkin: k.durum == windows.WTSActive, Konsol: k.konsol, Bagli: k.baglanti != nil})
	}
	return l
}

// baglanti, oturumun bagli parcasidir (yoksa nil).
func (y *oturumYoneticisi) baglanti(kimlik uint32) *yardimciBaglantisi {
	y.mu.Lock()
	defer y.mu.Unlock()
	if k := y.kayitlar[kimlik]; k != nil {
		return k.baglanti
	}
	return nil
}

// ozetler, oturumlarin protokol ozetleridir (kimlige gore sirali).
func (y *oturumYoneticisi) ozetler() ([]protokol.OturumOzeti, bool) {
	y.mu.Lock()
	defer y.mu.Unlock()
	l := make([]protokol.OturumOzeti, 0, len(y.kayitlar))
	claude := false
	for _, k := range y.kayitlar {
		l = append(l, protokol.OturumOzeti{Kimlik: k.kimlik, Kullanici: k.kullanici, Etkin: k.durum == windows.WTSActive, Konsol: k.konsol, Kilitli: k.kilitli, Yardimci: k.baglanti != nil})
		if k.baglanti != nil && k.baglanti.merhaba.Claude {
			claude = true
		}
	}
	sort.Slice(l, func(i, j int) bool { return l[i].Kimlik < l[j].Kimlik })
	return l, claude
}

// masaDurumlari, bagli parcalarin son bildirdigi masa durumlaridir
// (oturuma gore sirali; Asama 7.5).
func (y *oturumYoneticisi) masaDurumlari() []oturumMasasi {
	y.mu.Lock()
	defer y.mu.Unlock()
	var l []oturumMasasi
	for _, k := range y.kayitlar {
		if k.baglanti == nil {
			continue
		}
		if m := k.baglanti.masa.Load(); m != nil {
			l = append(l, oturumMasasi{oturum: k.kimlik, masa: *m})
		}
	}
	sort.Slice(l, func(i, j int) bool { return l[i].oturum < l[j].oturum })
	return l
}

// durumlar, durum ozeti icin oturumlardir.
func (y *oturumYoneticisi) durumlar() []oturumipc.OturumDurumu {
	y.mu.Lock()
	defer y.mu.Unlock()
	l := make([]oturumipc.OturumDurumu, 0, len(y.kayitlar))
	for _, k := range y.kayitlar {
		d := oturumipc.OturumDurumu{
			OturumOzeti: protokol.OturumOzeti{Kimlik: k.kimlik, Kullanici: k.kullanici, Etkin: k.durum == windows.WTSActive, Konsol: k.konsol, Kilitli: k.kilitli, Yardimci: k.baglanti != nil},
			YardimciPID: k.pid, YenidenSayi: k.yeniden, SonHata: k.sonHata,
		}
		if k.baglanti != nil && k.pid == 0 {
			d.YardimciPID = uint32(k.baglanti.merhaba.PID)
		}
		if k.surec == 0 && k.baglanti == nil {
			if kalan := time.Until(k.sonraki); kalan > 0 {
				d.BirSonrakiSn = int(kalan.Seconds()) + 1
			}
		}
		l = append(l, d)
	}
	sort.Slice(l, func(i, j int) bool { return l[i].Kimlik < l[j].Kimlik })
	return l
}

// yayinla, bagli butun parcalara durum iter.
func (y *oturumYoneticisi) yayinla(d *oturumipc.Durum) {
	y.mu.Lock()
	var l []*yardimciBaglantisi
	for _, k := range y.kayitlar {
		if k.baglanti != nil {
			l = append(l, k.baglanti)
		}
	}
	y.mu.Unlock()
	for _, yb := range l {
		_ = yb.durumYolla(d)
	}
}

// kapat, butun parcalara cik der, en cok 5 sn bekler, kalanlari sonlandirir
// ve borulari kapatir.
func (y *oturumYoneticisi) kapat(neden string) {
	y.mu.Lock()
	y.kapandi = true
	var surecler []windows.Handle
	for _, k := range y.kayitlar {
		if k.baglanti != nil {
			_ = k.baglanti.kapanIste(neden)
		}
		if k.surec != 0 {
			// Izleyici tutamagi kapatmasin diye kopyasi alinir.
			var kopya windows.Handle
			if err := windows.DuplicateHandle(windows.CurrentProcess(), k.surec, windows.CurrentProcess(), &kopya, 0, false, windows.DUPLICATE_SAME_ACCESS); err == nil {
				surecler = append(surecler, kopya)
			}
		}
	}
	y.mu.Unlock()
	son := time.Now().Add(kapanisBeklemesi)
	for _, h := range surecler {
		kalan := time.Until(son)
		if kalan < 0 {
			kalan = 0
		}
		if olay, _ := windows.WaitForSingleObject(h, uint32(kalan.Milliseconds())); olay != windows.WAIT_OBJECT_0 {
			_ = windows.TerminateProcess(h, 1)
		}
		windows.CloseHandle(h)
	}
	y.mu.Lock()
	for _, k := range y.kayitlar {
		if k.dinleyici != nil {
			_ = k.dinleyici.Close()
			k.dinleyici = nil
		}
		if k.baglanti != nil {
			k.baglanti.kapat()
		}
	}
	y.mu.Unlock()
}

// errSurecYok, parcanin sureci izlenmiyorken doner.
var errSurecYok = errors.New("oturum parçası çalışmıyor")

// parcaSonlandir, oturumun parca surecini sonlandirir (sinama ve tani icin).
func (y *oturumYoneticisi) parcaSonlandir(kimlik uint32) error {
	y.mu.Lock()
	defer y.mu.Unlock()
	k := y.kayitlar[kimlik]
	if k == nil || k.surec == 0 {
		return errSurecYok
	}
	return windows.TerminateProcess(k.surec, 1)
}
