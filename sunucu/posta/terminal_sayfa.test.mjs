// terminal_sayfa.test.mjs — Konsolun içindeki Terminal penceresi (static/terminal.js TERMINAL-SAF): yer / boyut hesabı, yoklama
// ve bağlantı durumu, tuş satırının dizileri, bağlantı yakalama kuralı; ve güvenlik yapısı: pencere aynı kaynaklı bir çerçevedir,
// sayfa terminale yeni bir yol / vekil / belirteç eklemez, "yeni sekmede aç" her zaman durur, Esc kapatmaz, kapatma onaylıdır.
// Çalıştırma: node --test sunucu/posta/terminal_sayfa.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KOK = new URL("../pi/panel/static/", import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), "utf8");
const HTML = oku("index.html"), KAYNAK = oku("terminal.js");
const T = await import("../pi/panel/static/terminal.js");
const KOD = KAYNAK.split("\n").filter((s) => !s.trim().startsWith("//")).join("\n");       // açıklama satırları dışında

test("saf bölüm tarayıcıya dokunmaz", () => {
  const i = KAYNAK.indexOf("// TERMINAL-SAF-BAS"), j = KAYNAK.indexOf("// TERMINAL-SAF-SON");
  assert.ok(i > 0 && j > i);
  assert.doesNotMatch(KAYNAK.slice(KAYNAK.indexOf("\n", i) + 1, j), /\b(document|window|fetch|localStorage|location|innerHTML)\b/);
});

test("yer ve boyut: kayıt yoksa ortalanmış varsayılan; kayıt ekrana sığdırılır; bozuk kayıt yok sayılır", () => {
  assert.deepEqual(T.yerlesim(null, { g: 1440, y: 900 }), { x: 240, y: 150, g: 960, yuk: 600, buyuk: false });
  assert.deepEqual(T.yerlesim({ x: 40, y: 60, g: 800, yuk: 500, buyuk: true }, { g: 1440, y: 900 }), { x: 40, y: 60, g: 800, yuk: 500, buyuk: true });
  // ekran küçüldü: pencere taşmaz (kenarda 8 px kalır)
  assert.deepEqual(T.yerlesim({ x: 900, y: 700, g: 1200, yuk: 800 }, { g: 1024, y: 700 }), { x: 8, y: 8, g: 1008, yuk: 684, buyuk: false });
  // çok küçük istek en az boyuta çıkar; eksi konum kenara çekilir
  assert.deepEqual(T.yerlesim({ x: -500, y: -500, g: 10, yuk: 10 }, { g: 1440, y: 900 }), { x: 8, y: 8, g: T.EN_AZ_BOYUT.g, yuk: T.EN_AZ_BOYUT.y, buyuk: false });
  for (const bozuk of [{ x: "a", g: NaN, yuk: Infinity }, "metin", 5, []]) {
    const y = T.yerlesim(bozuk, { g: 1440, y: 900 });
    assert.deepEqual([y.g, y.yuk, y.buyuk], [960, 600, false], JSON.stringify(bozuk));
  }
  const dar = T.yerlesim(null, { g: 390, y: 800 });
  assert.ok(dar.x >= 0 && dar.x + dar.g <= 390 && dar.g >= 320, "dar ekranda da sığar");
});

test("yoklama: 2xx hazır, Access yönlendirmesi / 401 / 403 oturum, 404 ve 5xx kapalı, istek gitmediyse ağ", () => {
  assert.equal(T.yoklamaSonucu({ tur: "basic", durum: 200, tamam: true }), "hazir");
  assert.equal(T.yoklamaSonucu({ tur: "opaqueredirect", durum: 0, tamam: false }), "oturum");
  for (const d of [401, 403, 302]) assert.equal(T.yoklamaSonucu({ tur: "basic", durum: d, tamam: false }), "oturum", String(d));
  for (const d of [404, 500, 502, 503, 530]) assert.equal(T.yoklamaSonucu({ tur: "basic", durum: d, tamam: false }), "kapali", String(d));
  assert.equal(T.yoklamaSonucu({ hata: true }), "ag");
  assert.equal(T.yoklamaSonucu(null), "ag");
  assert.equal(T.YOKLAMA_YOLU, "/terminal/token");
});

test("bağlantı durumu: ttyd katmanından ve yoklamadan; yalnız bağlı / yeniden bağlanırken kapatma onayı", () => {
  assert.deepEqual(["Reconnecting...", "Connection Closed", "Press ⏎ to Reconnect", "120x40", "", null].map(T.katmanHali), ["yeniden", "yeniden", "bitti", "", "", ""]);
  const d = (c, s) => { const p = T.pencereDurumu(c, s); return [p.ad, p.sinif, p.ortu, p.oturumAcik]; };
  assert.deepEqual(d("yukleniyor", "bilinmiyor"), ["yukleniyor", "soluk", false, false]);
  assert.deepEqual(d("bagli", "hazir"), ["bagli", "iyi", false, true]);
  assert.deepEqual(d("bagli", "bilinmiyor"), ["bagli", "iyi", false, true]);
  assert.deepEqual(d("yeniden", "hazir"), ["yeniden", "uyari", false, true]);
  assert.deepEqual(d("bitti", "hazir"), ["bitti", "uyari", false, false]);
  assert.deepEqual(d("yabanci", "hazir"), ["yabanci", "kotu", true, false]);
  assert.deepEqual(d("yeniden", "kapali"), ["kapali", "kotu", true, false], "bağlantı koptu ve servis yok: terminal örtülür");
  assert.deepEqual(d("yukleniyor", "kapali"), ["kapali", "kotu", true, false]);
  assert.deepEqual(d("bagli", "kapali"), ["bagli", "iyi", false, true], "terminal bağlıyken tek kötü yoklama onu örtmez");
  assert.deepEqual(d("bagli", "oturum"), ["bagli", "iyi", false, true]);
  assert.deepEqual(d("yeniden", "oturum"), ["oturum", "kotu", true, false], "Access oturumu bitti");
  assert.deepEqual(d("erisilemez", "hazir"), ["oturum", "kotu", true, false], "çerçeve başka kaynağa (giriş sayfası) gitti");
  assert.deepEqual(d("bagli", "ag"), ["ag", "kotu", false, true], "ağ koptu ama terminal ekranda: örtülmez");
  assert.deepEqual(d("yukleniyor", "ag"), ["ag", "kotu", true, false]);
  for (const ad of ["oturum", "kapali", "ag", "yabanci"]) assert.ok(T.ortuMetni(ad).length > 30, ad + ": ne yapılacağı yazılı");
  assert.match(T.ortuMetni("oturum"), /yeni sekmede/);
  assert.equal(T.ortuMetni("bagli"), "");
});

test("tuş satırı: Esc, Tab, Ctrl, oklar ve dizileri; yapışık Ctrl denetim karakteri üretir", () => {
  assert.deepEqual(T.TUSLAR.map((t) => t.ad), ["esc", "tab", "ctrl", "sol", "asagi", "yukari", "sag", "ctrl-c", "boru", "bolu", "tire", "tilde"]);
  assert.deepEqual(T.TUSLAR.filter((t) => t.yapisik).map((t) => t.ad), ["ctrl"]);
  for (const t of T.TUSLAR) assert.ok(t.etiket && t.ipucu, t.ad);
  assert.deepEqual(["esc", "tab", "ctrl-c", "boru", "bolu", "tire", "tilde"].map((a) => T.tusDizisi(a)), ["\x1b", "\t", "\x03", "|", "/", "-", "~"]);
  assert.deepEqual(["yukari", "asagi", "sag", "sol"].map((a) => T.tusDizisi(a)), ["\x1b[A", "\x1b[B", "\x1b[C", "\x1b[D"]);
  assert.deepEqual(["yukari", "sol"].map((a) => T.tusDizisi(a, { uygulamaImleci: true })), ["\x1bOA", "\x1bOD"], "uygulama imleç kipi (vim, less)");
  assert.deepEqual(["yukari", "sag"].map((a) => T.tusDizisi(a, { ctrl: true })), ["\x1b[1;5A", "\x1b[1;5C"], "Ctrl + ok");
  assert.equal(T.tusDizisi("ctrl"), "", "Ctrl tek başına bir şey yazmaz");
  assert.equal(T.tusDizisi("uydurma"), "");
  assert.deepEqual(["c", "C", "d", "z", "a", "l", "[", "\\", " ", "?"].map(T.ctrlKarakteri), ["\x03", "\x03", "\x04", "\x1a", "\x01", "\x0c", "\x1b", "\x1c", "\x00", "\x7f"]);
  assert.deepEqual(["1", "ç", "", "ab", null].map(T.ctrlKarakteri), ["", "", "", "", ""]);
});

test("bağlantı yakalama: yalnız /terminal/ ve düz tık; Ctrl / orta tık / yeni sekme tarayıcıya kalır", () => {
  assert.equal(T.terminalBaglantisi("/terminal/", { button: 0 }), true);
  assert.equal(T.terminalBaglantisi("/terminal/", {}), true);
  for (const o of [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }, { button: 0, hedef: "_blank" }]) assert.equal(T.terminalBaglantisi("/terminal/", o), false, JSON.stringify(o));
  for (const h of ["/terminal", "/terminal/x", "https://kotu.example/terminal/", "//kotu.example/terminal/", "#terminal", "", null]) assert.equal(T.terminalBaglantisi(h, { button: 0 }), false, String(h));
});

test("sayfa: bağlantılar duruyor (JS yoksa yeni sayfada açılır), modül yüklü, masa kipinde kurulmaz", () => {
  assert.match(HTML, /<a class="kisayol" href="\/terminal\/" aria-haspopup="dialog"[^>]*>Terminal<\/a>/, "başlıktaki bağlantı gerçek bağlantı olarak durur");
  assert.equal((HTML.match(/href="\/terminal\/"/g) || []).length, 2, "başlık + Ayarlar → Cihazlar");
  assert.ok(!HTML.includes('src="terminal.js"'), "v5: terminal.js ilk yüklemede istenmez");
  assert.ok(HTML.includes('<script type="module" src="tembel.js"></script>'), "v5: modülü ilk tıkta / #terminal adresinde tembel.js yükler (tembel_sayfa.test.mjs)");
  assert.match(KAYNAK, /document\.documentElement\.dataset\.masa !== '1'\) kur\(\);/, "masa / televizyon kipinde pencere kurulmaz");
});

test("güvenlik yapısı: aynı kaynaklı çerçeve; yeni yol, vekil, belirteç ya da gizli değer yok", () => {
  assert.equal(T.TERMINAL_YOLU, "/terminal/");
  assert.match(KOD, /cerceve = el\('iframe', 'tm-cerceve'\)/);
  assert.match(KOD, /cerceve\.src = TERMINAL_YOLU;/, "çerçeve yalnız /terminal/ açar (sabit, göreli: aynı kaynak)");
  assert.equal((KOD.match(/\.src = /g) || []).length, 1, "çerçevenin adresi tek yerde atanır");
  assert.doesNotMatch(KOD, /https?:\/\/(?!www\.w3\.org)/, "başka kaynağa giden adres yok");
  assert.doesNotMatch(KOD, /new WebSocket|EventSource|postMessage/, "sayfa terminale kendi bağlantısını açmaz");
  const istekler = [...KOD.matchAll(/fetch\(([^,)]+)/g)].map((m) => m[1].trim());
  assert.deepEqual(istekler, ["YOKLAMA_YOLU"], "tek ağ isteği: ttyd'nin belirteç ucuna yoklama");
  assert.match(KOD, /fetch\(YOKLAMA_YOLU, \{ credentials: 'same-origin', cache: 'no-store', redirect: 'manual' \}\)/, "yoklama yönlendirmeyi izlemez (Access girişi algılanır)");
  assert.doesNotMatch(KOD, /\/api\//, "panel uçlarına dokunmaz: terminal panelden geçmez");
  assert.doesNotMatch(KOD, /X-Maestro|Authorization|CF_Authorization|document\.cookie|:7681/, "kimlik başlığı, çerez ya da yerel adres yok");
  assert.doesNotMatch(KOD, /sandbox/, "çerçeve kum havuzunda değil: aynı kaynakta allow-same-origin + allow-scripts zaten yalıtmaz, yanıltıcı olurdu");
  // yeni sekme her zaman var: başlıkta ve hata örtüsünde, noopener ile
  assert.equal((KOD.match(/target = '_blank'; \w+\.rel = 'noopener'/g) || []).length, 2);
});

test("pencere davranışı: Esc kapatmaz, kapatma onaylı, tuşlar konsola sızmaz, odak geri verilir, boyut hatırlanır", () => {
  assert.match(KOD, /pencere\.addEventListener\('keydown', \(e\) => \{\s*e\.stopPropagation\(\);/, "pencere çubuğundaki tuşlar konsol kısayollarına gitmez");
  assert.doesNotMatch(KOD, /'Escape'\)[^\n]*kapat\(/, "Esc pencereyi kapatmaz");
  assert.match(KOD, /if \(!zorla && pencereDurumu\(cerceveHali\(\), S\.servis\)\.oturumAcik\) \{ onay\.hidden = false;/, "oturum açıkken kapatma onay ister");
  assert.match(KOD, /kapatD\.addEventListener\('click', \(\) => kapat\(false\)\)/);
  assert.match(KOD, /onayKapat\.addEventListener\('click', \(\) => kapat\(true\)\)/);
  assert.match(KOD, /document\.addEventListener\('focusin'/, "odak koruması");
  assert.match(KOD, /localStorage\.setItem\(KAYIT_ANAHTARI/, "yer / boyut / büyütme kaydı");
  assert.match(KOD, /setPointerCapture/, "taşıma ve boyutlandırma işaretçi yakalayarak");
  assert.match(KOD, /\.tm-pencere\[data-surukle\] \.tm-cerceve\{pointer-events:none\}/, "sürüklerken çerçeve işaretçi olayı yutmaz");
  assert.match(KOD, /@media \(max-width:760px\)\{\s*\.tm-pencere,\.tm-pencere\[data-buyuk="1"\]\{inset:0!important;width:100vw!important;height:100dvh!important/, "telefonda tam ekran");
  assert.match(KOD, /visualViewport/, "ekran klavyesi açılınca tuş satırı görünür kalır");
  assert.match(KOD, /tuslar\.addEventListener\('pointerdown'[\s\S]{0,160}e\.preventDefault\(\); tusBas/, "tuş satırı odağı terminalden almaz");
  assert.match(KOD, /location\.hash === '#terminal'\) ac\(\)/, "#terminal adresi");
});
