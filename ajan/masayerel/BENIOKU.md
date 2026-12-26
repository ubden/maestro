# Yerel masa bileti: istemci sözleşmesi

Linux ajanı (servis kipi, root) aynı makinedeki **tek bir kullanıcının** süreçlerine kısa ömürlü masa bileti verir. Tarayıcısız bir ses istemcisi (ör. SENSEI) bu biletle Maestro panelinin masa akışına (konsolun `?masa=1` kipiyle aynı WebSocket) bağlanır. Ajanın belirteci servisten çıkmaz; istemci yalnız bileti görür. Tasarım ve güvenlik: [masa tasarımı](../MASA-TASARIM.md#linux-yerel-masa-bileti); tünelin kendisi: [`PROTOKOL.md`](../../protokol/PROTOKOL.md) "Masa tüneli".

## Açma ve tanı

Örneklerde izinli kullanıcı `ses`'tir.

```
sudo maestro-ajan-istemci servis-kur --masa-yerel ses      # systemd eki yazar, servisi yeniden başlatır
sudo -u ses maestro-ajan-istemci masa-bilet --durum         # {"t":"durum","bagli":true,...}
sudo -u ses maestro-ajan-istemci masa-bilet --bekle         # bilet yazar, Ctrl-C'ye dek tutar
sudo maestro-ajan-istemci servis-kur --masa-yerel-kapat       # kapatır
```

Soket: `/run/maestro-ajan/masa.sock` (`SOCK_STREAM`). Yalnız izinli kullanıcı bağlanabilir (dosya izni `0600` + çekirdekten uid denetimi); başka herkes (root dahil) `yetkisiz` alır. Açıkken ajan merkeze `masa_yerel` yeteneğini bildirir.

## Çerçeve

- Her ileti **tek satır UTF-8 JSON** ve `\n` ile biter; satır en çok **4096 bayt** (`\n` dahil).
- `t` alanı türdür. İstekler sırayla yanıtlanır: her isteğe tam bir satır yanıt gelir (aynı bağlantıda iki isteği art arda yazmak serbest, yanıtlar aynı sırayla gelir).
- `istek` isteğe bağlıdır (en çok 64 yazdırılabilir ASCII, boşluksuz); yanıtta aynen döner.
- Bilinmeyen yanıt alanlarını yok sayın (ileri uyum).

## İstekler ve yanıtlar

### Bilet

```json
{"t":"masa_bilet_iste","istek":"1"}
```

```json
{"t":"masa_bilet","istek":"1","bilet":"m1.0123456789abcdef.AbCd...43 harf","sure_sn":600,
 "bitis":"2030-01-01T12:10:00Z","tunel":"https://maestro.example.com/pwa/ajan/masa",
 "ajan_id":"aj_0123456789ab","ad":"Salon Pi","oturum":1000}
```

- `bilet` gizlidir: günlüğe, ekrana, URL'ye yazmayın. Biçim `m1.<16 onaltılık>.<43 base64url>`.
- `sure_sn`: biletin ömrü; bitişi **kendi tekdüze saatinizle** sayın (`time.monotonic()` + `sure_sn`). `bitis` ajanın saatiyle bilgi içindir.
- `tunel`: masa tünelinin kökü. `ajan_id`, `ad`: ekranda göstermek için. `oturum`: sizin uid'iniz (panel bu ajanın bu oturumu olarak görür).

Yenileme (ömrün bitmesine ~2 dk kala; açık WebSocket kapanmaz, eski bilet en çok 30 sn daha geçer):

```json
{"t":"masa_bilet_iste","istek":"2","yenile":"m1.0123456789abcdef.AbCd..."}
```

Yanıt aynı biçimde, yeni `bilet` ile. `bilet_gecersiz` dönerse yenilemeyi bırakıp yeni bilet isteyin.

### İptal

```json
{"t":"masa_bilet_iptal","istek":"3"}
```

```json
{"t":"masa_bilet_iptal","istek":"3"}
```

Bu kullanıcının (uid) **bütün** biletlerini düşürür; açık masa WebSocket'leri `4011 oturum_ayrildi` ile kapanır. Bağlantıyı kapatmak da aynı işi görür (aşağıda).

### Durum

```json
{"t":"durum","istek":"4"}
```

```json
{"t":"durum","istek":"4","bagli":true,"ajan_id":"aj_0123456789ab","ad":"Salon Pi",
 "tunel":"https://maestro.example.com/pwa/ajan/masa","oturum":1000,"surum":"1.0.0"}
```

Bilet istemez, sınırlara sayılmaz. `bagli:false`: ajan şu an merkeze bağlı değil (bilet isteği `cevrimdisi` döner).

### Hata

Hata yanıtı isteğin türünde gelir (`masa_bilet`, `masa_bilet_iptal`) ya da `t:"hata"` olur; başarı alanları yoktur:

```json
{"t":"masa_bilet","istek":"1","hata":"cevrimdisi","neden":"ajan merkeze bağlı değil"}
{"t":"hata","istek":"9","hata":"gecersiz_istek","neden":"bilinmeyen istek türü"}
{"t":"hata","hata":"yetkisiz"}
```

| `hata` | Ne zaman | İstemci ne yapmalı |
|---|---|---|
| `yetkisiz` | bağlanan süreç izinli kullanıcı değil; ilk satır, sonra bağlantı kapanır | yapılandırma hatası; yeniden denemeyin |
| `mesgul` | 4 eşzamanlı bağlantı dolu; ilk satır, sonra kapanır | eski bağlantılarınızı kapatın, sonra deneyin |
| `cevrimdisi` | ajan merkeze bağlı değil ya da merkez yanıt vermedi | birkaç sn sonra yeniden (geri çekilerek) |
| `masa_yok` | merkezde masa tüneli yapılandırılmamış | yeniden denemeyin; sahibine bildirin |
| `masa_kapali` | ajanda masa kapalı | yeniden denemeyin |
| `masa_izin_yok` | sahibi bu cihazdan Maestro'ya konuşmayı konsoldan kapattı (ajan izinleri) | ekranda "Bu cihazdan Maestro'ya konuşma kapalı" gösterin; sık yeniden denemeyin (`durum` isteği `izinler.masa`'yı bilet istemeden verir; açılınca deneyin) |
| `bilet_gecersiz` | `yenile`'deki bilet geçersiz ya da süresi dolmuş | `yenile`siz yeni bilet isteyin |
| `cok_fazla_istek` | dakikada 6 bilet (yenileme dahil) aşıldı, ya da merkezin sınırı | ~1 dk bekleyin |
| `gecersiz_istek` | bozuk JSON, bilinmeyen tür, uzun alan; satır 4096 baytı aşarsa bağlantı da kapanır | isteği düzeltin |
| `ic_hata` | merkezin yanıtı eksik | yeniden deneyin |

`neden` kısa Türkçe açıklamadır; ekranda gösterilebilir, ayrıştırmayın.

**Ajan izinleri:** `durum` yanıtı merkez biliyorsa `izinler: {masa, dinleme, el}` taşır. `masa` kapalıyken bilet `masa_izin_yok` alır; açık masa WebSocket'i izin kapatıldığı anda `4011 izin_kapali` ile kapanır (yeniden bağlanmayı denemeyin, durumu gösterin). Maestro'nun bu cihazı yönetmesi (komut, dosya) etkilenmez.

## Yaşam döngüsü kuralları

1. **Bileti kullandığınız sürece bağlantıyı açık tutun.** Bağlantı kapanınca (çıkış, çökme, zaman aşımı) ve biletiniz hâlâ geçerliyse ajan biletlerinizi iptal ettirir: masa WebSocket'iniz `4011 oturum_ayrildi` ile kapanır, HTTP istekleri `401` alır. (Aynı kullanıcının geçerli bilet tutan başka bir bağlantısı varsa iptal o da kapanınca yapılır; merkezin iptali kullanıcı başınadır.)
2. Bağlandıktan sonra ilk isteği **10 sn** içinde yazın; istekler arasında en çok **15 dk** boşluk olabilir (yenileme bunu zaten karşılar). Aşılırsa bağlantı kapanır.
3. Masa WebSocket'i yalnız konuşma süresince açık olsun: bağlantı açıkken Claude oturumu kapanmaz ve arka plan sonuçları seslenir; masa bağlantısı görünür sayıldıkça telefon bildirimleri bastırılır (bağlanınca `{"t":"gorunur","v":false}` yollayın). Konuşma bitince WebSocket'i ve soketi kapatın. **İstisna (etkin uç):** SENSEI ses istemcisi tek bir KALICI dinleme bağlantısı (`/ws?dinleme=1`) tutar; panel bu bağlantıyı görünür saymaz, Claude oturumunu onunla açık tutmaz ve (`ses_verebilir:false` diyene) ses yollamaz ([`PROTOKOL.md`](../../protokol/PROTOKOL.md) "SENSEI dinleme ucu"). Bileti o sürece açık tutar ve dakikada bir `bilet_al` ile yeniler (yenileme ~8 dk'da bir istek: 15 dk boşluk sınırına takılmaz).
4. Tünelden `401` gelirse ya da WebSocket `4011` ile kapanırsa yeni bilet alıp bir kez yeniden bağlanın.

## Tüneli kullanma

- Bilet **yalnız `X-Maestro-Bilet` başlığıyla** gider; URL'ye, sorguya ya da `Sec-WebSocket-Protocol`'e konmaz. `Cookie`, `Origin`, `Authorization` yollamayın (merkez atar; panel tarayıcı başlığı taşıyan masa isteğini reddeder).
- Yalnız HTTPS/WSS (sistem kökleriyle doğrulama). `tunel` `https://` ise WebSocket adresi `wss://` + aynı yol + `/ws`.
- İzinli yollar (merkez + panel listesi): `GET {tunel}/masa/ayar`, `POST {tunel}/api/stt-token`, `GET {tunel}/api/durum`, WebSocket `{tunel}/ws` (ve sayfa dosyaları). Gerisi `404`. Masa WebSocket'inin iletileri (`masa_merhaba`, `masa_durum`, `kullanici`, `onay_yanit`, `masa_tts`, `gorunur`, `masa_kapat` …) ve onay kuralı: [masa tasarımı](../MASA-TASARIM.md#onay-kuralı); kabul edilen iletilerin tam listesi `sunucu/pi/panel/masa.py` içindeki `GELEN` kümesidir.

## Python örneği (yalnız standart kitaplık)

```python
import json, socket, time

class MasaHatasi(Exception):
    def __init__(self, kod, neden=""):
        super().__init__(f"{kod}: {neden}")
        self.kod, self.neden = kod, neden

class YerelMasa:
    """Ajanın yerel masa bileti soketi. Bilet kullanıldığı sürece açık tutun."""

    def __init__(self, yol="/run/maestro-ajan/masa.sock", sure=30.0):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(sure)              # bilet isteği merkezde en çok 15 sn bekler
        self.s.connect(yol)
        self.r = self.s.makefile("rb")
        self.n = 0
        self.bilet, self.son = None, 0.0     # son: time.monotonic() ile bitiş

    def _istek(self, t, **alan):
        self.n += 1
        satir = json.dumps({"t": t, "istek": str(self.n), **alan}, separators=(",", ":")).encode() + b"\n"
        self.s.sendall(satir)
        yanit = self.r.readline(65536)
        if not yanit:
            raise ConnectionError("ajan bağlantıyı kapattı")
        y = json.loads(yanit)
        if y.get("hata"):
            raise MasaHatasi(y["hata"], y.get("neden", ""))
        return y

    def durum(self):
        return self._istek("durum")

    def bilet_al(self):
        """Geçerli bilet (ömrünün 2 dk'dan azı kaldıysa yeniler)."""
        if self.bilet and time.monotonic() < self.son - 120:
            return self.bilet
        try:
            y = self._istek("masa_bilet_iste", **({"yenile": self.bilet} if self.bilet else {}))
        except MasaHatasi as h:
            if h.kod != "bilet_gecersiz":
                raise
            y = self._istek("masa_bilet_iste")
        self.bilet, self.son = y["bilet"], time.monotonic() + y["sure_sn"]
        self.tunel, self.ajan_adi = y["tunel"], y["ad"]
        return self.bilet

    def iptal(self):
        self._istek("masa_bilet_iptal")
        self.bilet = None

    def kapat(self):                         # bileti de düşürür
        self.s.close()

# Kullanım (websockets kitaplığıyla):
#   m = YerelMasa(); b = m.bilet_al()
#   ws_adres = "wss" + m.tunel[len("https"):] + "/ws"
#   async with websockets.connect(ws_adres, additional_headers={"X-Maestro-Bilet": b}) as ws: ...
#   # her ~dakika m.bilet_al() (gerekirse yeniler); 4011/401'de yeni bilet + yeniden bağlan
#   m.kapat()
```

## Sınır

Ajanın aynı kullanıcı olarak çalıştırdığı bir görev (kabuk, Claude Code) de bu soketten bilet alabilir; bu yüzden soketi yalnız ses istemcisine ayrılmış bir kullanıcıya açın ve ajan görevlerini başka kullanıcıyla çalıştırın. Masa sınıfı "her zaman sor" işlerini onaylayamaz.
