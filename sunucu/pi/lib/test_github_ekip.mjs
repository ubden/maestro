// github-ekip.mjs ve sbin/maestro-kimlikli sınamaları (2. tur, güvenlik gözden geçirmesinin bulguları B1-B9):
// JWT, belirteç kapsamı ve iptali (sahte GitHub), Infisical istemcisi (sahte Infisical), redirect:'error', gh ve git argüman
// denetimi, depo ayarı izin listesi, clone hedefi, commit "Yapan" satırı, gözden geçirenin iki PoC'si, gerçek süreç ortamı
// (alt sürecin kendi process.env dökümü; Linux'ta /proc/<pid>/environ) ve root kabuğu akışı (sahte setpriv/node ile).
// Geçici bağlantı hatasında yineleme: sahte ağ ve sahte saat, gerçek fetch yalnız loopback (127.0.0.1) sunucusuna.
// Gerçek GitHub ya da Infisical çağrısı YOKTUR. Node 20 API'leri dışında bir şey kullanılmaz.
//
// Çalıştırma:  node --test sunucu/pi/lib/test_github_ekip.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { appendFileSync, chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, statSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import * as ek from './github-ekip.mjs';

const BURA = path.dirname(fileURLToPath(import.meta.url));
const PI = path.join(BURA, '..');
const EKIP = path.join(BURA, 'github-ekip.mjs');
const LINUX = process.platform === 'linux';
// Hesaplar ve bot ops.env'den gelir (kabuk EKIP_* ile verir); içe aktarılan modülde ayarla().
const HESAPLAR = 'ornek-kurulus, Ikinci-Kurulus', BOT = 'ornek-ekip[bot] <1000001+ornek-ekip[bot]@users.noreply.github.com>';
const KASA = { appId: 'proje/github/APP_ID', pem: 'proje/github/PRIVATE_KEY' };
const EKIP_ORTAM = { EKIP_HESAPLAR: HESAPLAR, EKIP_BOT: BOT, EKIP_SIR_APP_ID: KASA.appId, EKIP_SIR_PRIVATE_KEY: KASA.pem };
ek.ayarla({ hesaplar: HESAPLAR, bot: BOT });
const geciciDizin = () => mkdtempSync(path.join(tmpdir(), 'github-ekip-'));
const anahtarlar = (tur = 'pkcs1') => crypto.generateKeyPairSync('rsa', {
  modulusLength: 2048,
  publicKeyEncoding: { type: 'spki', format: 'pem' },
  privateKeyEncoding: { type: tur, format: 'pem' },
});
const coz = (parca) => JSON.parse(Buffer.from(parca, 'base64url').toString('utf8'));
// Windows'ta Node ve git'in çalışması için gereken (gizli olmayan) değişkenler; Linux'ta boş.
const WIN = process.platform === 'win32'
  ? Object.fromEntries(['SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT', 'TEMP', 'TMP'].filter((k) => process.env[k]).map((k) => [k, process.env[k]]))
  : {};
const gitVar = spawnSync('git', ['--version']).status === 0;
const shVar = spawnSync('sh', ['-c', 'exit 0']).status === 0;
const PY = ['python3', 'python'].find((p) => spawnSync(p, ['--version']).status === 0);
// Sahte sırlar: kullanıcının hiçbir sürecinin ortamında görünmemeli.
const SIR = { id: 'deneme-istemci-KIMLIK-1234', sir: 'deneme-sir-GIZLI-5678', appId: 'APPKIMLIK735' };
const reddeder = (is, kalip) => assert.throws(is, (e) => e instanceof ek.EkipHatasi && (!kalip || kalip.test(e.message)), String(kalip));
// GitHub'ın 2026 ortasından beri kurulum belirteci biçimi (changelog 2026-04-24, 2026-05-15): ghs_<APPID>_<JWT>. Sahte değer,
// gerçek boyda (390 karakter): başlık, yük ve "imza" base64url, iki nokta; içinde "-" ve "_" var. Sahte GitHub varsayılan olarak
// bunu döndürür. ESKI_BELIRTEC eski biçimdir (ghs_ + 36 harf/rakam) ve geçmeye devam eder.
function yeniBelirtec(tohum) {
  const b64 = (s) => Buffer.from(s).toString('base64url');
  const bas = `ghs_3123456_${b64(JSON.stringify({ alg: 'RS256', typ: 'JWT' }))}.${b64(JSON.stringify({ iss: 'sahte', sub: `kurulum-${tohum}`, exp: 2000000000 }))}.`;
  let imza = '-_';
  for (let i = 0; imza.length < 390 - bas.length; i++) imza += crypto.createHash('sha256').update(`${tohum}-${i}`).digest('base64url');
  return bas + imza.slice(0, 390 - bas.length);
}
const UCTAN = yeniBelirtec('uctanuca');
const ESKI_BELIRTEC = 'ghs_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8';

// ---------- sahte ağ (jsonIstek imzası: yontem, adres, { yetki, govde }) ----------

const KURULUMLAR = [
  { id: 33, account: { login: 'ikinci-kurulus' }, suspended_at: '2026-01-01T00:00:00Z' },
  { id: 11, account: { login: 'ornek-kurulus' } },
  { id: 22, account: { login: 'Ikinci-Kurulus' } },
];

function sahteAg({ acik, pem, cagrilar = [], iptalDurum = 204 } = {}) {
  return async (yontem, adres, { yetki, govde } = {}) => {
    cagrilar.push({ yontem, adres, yetki, govde });
    const u = new URL(adres);
    if (u.host === 'app.infisical.com') {
      if (yontem === 'POST' && u.pathname === '/api/v1/auth/universal-auth/login') {
        return govde?.clientId === SIR.id && govde?.clientSecret === SIR.sir ? { durum: 200, govde: { accessToken: 'inf-erisim' } } : { durum: 401, govde: { message: 'no' } };
      }
      if (yetki !== 'Bearer inf-erisim') return { durum: 401, govde: null };
      if (yontem === 'GET' && u.pathname === '/api/v1/workspace') return { durum: 200, govde: { workspaces: [{ id: 'w-baska', slug: 'baska-proje' }, { id: 'w-proje', slug: 'proje' }] } };
      if (yontem === 'GET' && u.pathname === '/api/v3/secrets/raw') {
        const q = Object.fromEntries(u.searchParams);
        if (q.workspaceId !== 'w-proje' || q.environment !== 'prod' || q.secretPath !== '/github') return { durum: 404, govde: null };
        return { durum: 200, govde: { imports: [], secrets: [{ secretKey: 'APP_ID', secretValue: SIR.appId }, { secretKey: 'PRIVATE_KEY', secretValue: pem }, { secretKey: 'APP_SLUG', secretValue: 'ornek-ekip' }] } };
      }
      return { durum: 404, govde: null };
    }
    if (u.host === 'api.github.com') {
      const yol = u.pathname + u.search;
      if (yontem === 'DELETE' && yol === '/installation/token') return { durum: iptalDurum, govde: null };
      const [h, g, i] = String(yetki).replace(/^Bearer /, '').split('.');
      if (!i || !crypto.verify('RSA-SHA256', Buffer.from(h + '.' + g), acik, Buffer.from(i, 'base64url'))) return { durum: 401, govde: null };
      if (yontem === 'GET' && yol === '/app/installations?per_page=100') return { durum: 200, govde: KURULUMLAR };
      const m = /^\/app\/installations\/(\d+)\/access_tokens$/.exec(yol);
      if (yontem === 'POST' && m) return { durum: 201, govde: { token: yeniBelirtec(m[1]), expires_at: '2030-01-01T00:00:00Z' } };
    }
    return { durum: 404, govde: null };
  };
}

// ---------- JWT ----------

for (const tur of ['pkcs1', 'pkcs8']) {
  test(`JWT biçimi: RS256, iss, iat/exp penceresi, imza doğrulanır (${tur})`, () => {
    const { publicKey, privateKey } = anahtarlar(tur);
    const simdi = 1_800_000_000;
    const jwt = ek.jwtUret('424242\n', privateKey, simdi);
    const parcalar = jwt.split('.');
    assert.equal(parcalar.length, 3);
    for (const p of parcalar) assert.match(p, /^[A-Za-z0-9_-]+$/, 'base64url (dolgu yok, + / yok)');
    assert.deepEqual(coz(parcalar[0]), { alg: 'RS256', typ: 'JWT' });
    assert.deepEqual(coz(parcalar[1]), { iat: simdi - 60, exp: simdi + 540, iss: '424242' });
    assert.ok(crypto.verify('RSA-SHA256', Buffer.from(parcalar[0] + '.' + parcalar[1]), publicKey, Buffer.from(parcalar[2], 'base64url')));
  });
}

// ---------- belirteç: hesap, kapsam, iptal ----------

const OKUMA = { contents: 'read', metadata: 'read', pull_requests: 'read', issues: 'read', actions: 'read', checks: 'read', statuses: 'read' };
const YAZMA = { contents: 'write', metadata: 'read', pull_requests: 'write', issues: 'write', actions: 'write', checks: 'write', statuses: 'write', workflows: 'write' };

test('belirtecAl: üç kapsam (Ö2): okuma ve yazma belirli izinler + depo, yonetim gövdesiz; askıdaki kurulum atlanır', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const cagrilar = [];
  const istek = sahteAg({ acik: publicKey, pem: privateKey, cagrilar });
  assert.equal(await ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ikinci-kurulus', kapsam: 'okuma', depo: 'portal.ornek.com', istek }), yeniBelirtec('22'));
  assert.equal(await ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'okuma', depo: null, istek }), yeniBelirtec('11'));
  assert.equal(await ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'yazma', depo: 'x', istek }), yeniBelirtec('11'));
  assert.equal(await ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'yazma', depo: null, istek }), yeniBelirtec('11'));
  assert.equal(await ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'yonetim', depo: 'x', istek }), yeniBelirtec('11'));
  const posts = cagrilar.filter((c) => c.yontem === 'POST');
  assert.equal(posts[0].adres, 'https://api.github.com/app/installations/22/access_tokens', 'askıdaki 33 atlandı');
  assert.deepEqual(posts[0].govde, { permissions: OKUMA, repositories: ['portal.ornek.com'] });
  assert.deepEqual(posts[1].govde, { permissions: OKUMA });
  assert.deepEqual(posts[2].govde, { permissions: YAZMA, repositories: ['x'] });
  assert.deepEqual(posts[3].govde, { permissions: YAZMA });
  assert.equal(posts[4].govde, undefined, 'yonetim: gövdesiz (App\'in bütün izinleri)');
  assert.deepEqual({ ...ek.OKUMA_IZINLERI }, OKUMA);
  assert.deepEqual({ ...ek.YAZMA_IZINLERI }, YAZMA);
  // yazma kapsamında depo yönetimi, secrets, kuruluş izni yok
  for (const yok of ['administration', 'secrets', 'variables', 'environments', 'members', 'organization_administration', 'repository_hooks']) {
    assert.ok(!(yok in ek.YAZMA_IZINLERI), yok);
  }
  // bilinmeyen kapsam ağa çıkmadan reddedilir (sessizce genişletilmez)
  const once = cagrilar.length;
  for (const kotu of [undefined, 'hepsi', 'tam', '']) {
    await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: kotu, depo: null, istek }), /bilinmeyen belirteç kapsamı/);
  }
  assert.equal(cagrilar.length, once);
});

test('belirtecAl hataları Türkçe ve gizli değer içermez', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const istek = sahteAg({ acik: publicKey, pem: privateKey });
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: 'bozuk anahtar metni', hesap: 'ornek-kurulus', kapsam: 'okuma', istek }),
    (e) => e instanceof ek.EkipHatasi && e.message === 'özel anahtar okunamadı (PEM biçimi)' && !e.message.includes('bozuk'));
  const baska = anahtarlar().privateKey;
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: baska, hesap: 'ornek-kurulus', kapsam: 'okuma', istek }),
    (e) => e instanceof ek.EkipHatasi && e.message === 'kurulumlar okunamadı (HTTP 401)');
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'baskasi', kapsam: 'okuma', istek }), /etkin kurulum yok/);
  await assert.rejects(ek.belirtecAl({ appId: '', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'okuma', istek }), /özel anahtar yok/);
});

test('422 (izin App\'te yok): ileti kapsamı, izinleri ve sahibine söyleneceği yazar; tek istek, kapsam genişletilmez (Ö2)', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const cagrilar = [];
  const ag = sahteAg({ acik: publicKey, pem: privateKey, cagrilar });
  const istek = async (y, a, s) => {
    if (a.endsWith('access_tokens')) { cagrilar.push({ yontem: y, adres: a, govde: s?.govde }); return { durum: 422, govde: { message: 'The permissions requested\r\n are not granted to this installation.\n' } }; }
    return ag(y, a, s);
  };
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'yazma', depo: 'maestro', istek }), (e) => {
    assert.ok(e instanceof ek.EkipHatasi);
    assert.ok(e.message.startsWith('kurulum belirteci alınamadı (HTTP 422, kapsam: yazma, depo: maestro); GitHub: "The permissions requested are not granted to this installation."'), e.message);
    assert.match(e.message, /workflows:write/);
    assert.match(e.message, /contents:write/);
    assert.match(e.message, /GitHub App'ine bu izni verin/);
    assert.match(e.message, /maestro deposu kurulumda değilse kuruluma ekleyin/);
    assert.match(e.message, /Kapsam kendiliğinden genişletilmez/);
    assert.ok(!/[\u0000-\u001f]/.test(e.message), 'denetim karakteri yok');
    return true;
  });
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'okuma', depo: null, istek }),
    (e) => /^kurulum belirteci alınamadı \(HTTP 422, kapsam: okuma\)/.test(e.message) && /contents:read/.test(e.message) && !/deposu kurulumda/.test(e.message));
  const posts = cagrilar.filter((c) => c.yontem === 'POST' && c.adres.endsWith('access_tokens'));
  assert.equal(posts.length, 2, 'her çağrıda tek POST: daha geniş kapsamla yeniden denenmedi');
  assert.deepEqual(posts.map((p) => p.govde?.permissions), [YAZMA, OKUMA]);
  // başka hata: kapsam yazılır, izin açıklaması yok
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'yonetim', depo: 'x', istek: async (y, a, s) => (a.endsWith('access_tokens') ? { durum: 403, govde: null } : ag(y, a, s)) }),
    (e) => e.message === 'kurulum belirteci alınamadı (HTTP 403, kapsam: yonetim)');
});

test('belirtecIptal: DELETE /installation/token belirteçle; 204 -> true', async () => {
  const cagrilar = [];
  const istek = sahteAg({ cagrilar });
  assert.equal(await ek.belirtecIptal('ghs_abc12345', istek), true);
  assert.deepEqual(cagrilar.map((c) => [c.yontem, c.adres, c.yetki]), [['DELETE', 'https://api.github.com/installation/token', 'Bearer ghs_abc12345']]);
  assert.equal(await ek.belirtecIptal('ghs_abc12345', sahteAg({ iptalDurum: 401 })), false);
});

// ---------- Infisical istemcisi (root'taki belirtec süreci) ----------

test('infisicalOku: universal-auth girişi, başvurunun projesi, ortamı (yoksa prod) ve klasörü; istek biçimi infisical.mjs ile aynı', async () => {
  const { privateKey } = anahtarlar();
  const cagrilar = [];
  const s = await ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, istek: sahteAg({ pem: privateKey, cagrilar }) });
  assert.deepEqual(s, { appId: SIR.appId, pem: privateKey });
  assert.deepEqual(cagrilar[0], { yontem: 'POST', adres: 'https://app.infisical.com/api/v1/auth/universal-auth/login', yetki: undefined, govde: { clientId: SIR.id, clientSecret: SIR.sir } });
  assert.equal(cagrilar[1].adres, 'https://app.infisical.com/api/v1/workspace');
  const q = new URL(cagrilar[2].adres);
  assert.equal(q.pathname, '/api/v3/secrets/raw');
  assert.deepEqual(Object.fromEntries(q.searchParams), { workspaceId: 'w-proje', environment: 'prod', secretPath: '/github', expandSecretReferences: 'true', include_imports: 'true' });
  assert.ok(cagrilar.slice(1).every((c) => c.yetki === 'Bearer inf-erisim'));
  await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: 'yanlis' }, istek: sahteAg({ pem: privateKey }) }),
    (e) => e instanceof ek.EkipHatasi && e.message === 'Infisical girişi başarısız (HTTP 401)');
  await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: '', clientSecret: '' }, istek: sahteAg() }), /kimliği eksik/);
});

test('belirtecUret: Infisical -> JWT -> kurulum belirteci (uçtan uca, sahte ağ)', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const t = await ek.belirtecUret({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, hesap: 'ornek-kurulus', kapsam: 'okuma', depo: 'maestro', istek: sahteAg({ acik: publicKey, pem: privateKey }) });
  assert.equal(t, yeniBelirtec('11'));
});

test("redirect:'error': GitHub ve Infisical istekleri yönlendirme izlemez; ağ hatası Türkçe (B9)", async () => {
  const gercek = globalThis.fetch;
  const gorulen = [];
  try {
    globalThis.fetch = async (adres, init) => { gorulen.push({ adres: String(adres), redirect: init.redirect }); return new Response(JSON.stringify({}), { status: 500 }); };
    await ek.githubIstek('GET', '/app/installations', 'jwt');
    await ek.belirtecIptal('ghs_abc12345');
    await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: 'a', clientSecret: 'b' } }), /HTTP 500/);
    assert.ok(gorulen.length === 3 && gorulen.every((g) => g.redirect === 'error'), JSON.stringify(gorulen));
    globalThis.fetch = async () => { throw new TypeError('fetch failed'); };
    await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: 'a', clientSecret: 'b' } }), (e) => e instanceof ek.EkipHatasi && /Infisical ile bağlantı/.test(e.message));
    const { privateKey } = anahtarlar();
    await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'okuma' }), (e) => e instanceof ek.EkipHatasi && /GitHub ile bağlantı/.test(e.message));
  } finally {
    globalThis.fetch = gercek;
  }
});

// ---------- geçici bağlantı hatası: adım başına bir yineleme (sahte ağ, sahte saat, loopback; gerçek ağ yok) ----------

// fetch'in hata biçimi (Node 20-26, loopback'te gözlendi): TypeError('fetch failed'), cause'da { code, syscall }.
const agHatasi = (code, syscall = 'connect') => () => new TypeError('fetch failed', { cause: Object.assign(new Error(`${syscall} ${code}`), { code, syscall }) });
const baglantiZamanAsimi = () => new TypeError('fetch failed', { cause: Object.assign(new Error('Connect Timeout Error (timeout: 10000ms)'), { name: 'ConnectTimeoutError', code: 'UND_ERR_CONNECT_TIMEOUT' }) });
const karsiKapatti = () => new TypeError('fetch failed', { cause: Object.assign(new Error('other side closed'), { name: 'SocketError', code: 'UND_ERR_SOCKET' }) });
const kendiZamanAsimimiz = () => new DOMException('The operation was aborted due to timeout', 'TimeoutError');
// istek karşıya hiç gitmedi / gitmiş olabilir (yanıt başlığından önce koptu)
const GITMEDI_HATALARI = { ECONNREFUSED: agHatasi('ECONNREFUSED'), EAI_AGAIN: agHatasi('EAI_AGAIN', 'getaddrinfo'), UND_ERR_CONNECT_TIMEOUT: baglantiZamanAsimi,
  EHOSTUNREACH: agHatasi('EHOSTUNREACH'), ENETUNREACH: agHatasi('ENETUNREACH') };
const BELIRSIZ_HATALAR = { ECONNRESET: agHatasi('ECONNRESET', 'read'), EPIPE: agHatasi('EPIPE', 'write'), ETIMEDOUT: agHatasi('ETIMEDOUT', 'read'), UND_ERR_SOCKET: karsiKapatti };
const INF_BAG = 'Infisical ile bağlantı kurulamadı ya da yönlendirme reddedildi';
const GH_BAG = 'GitHub ile bağlantı kurulamadı ya da yönlendirme reddedildi';

/** Sahte saat: bekleme gerçekten beklemez, saati ilerletir. */
function sahteSaat(rastgele = 0) {
  const s = { t: 5_000_000, beklemeler: [] };
  return Object.assign(s, { simdi: () => s.t, bekle: async (ms) => { s.beklemeler.push(ms); s.t += ms; }, rastgele: () => rastgele });
}

/** alt ağın (sahteAg) önünde: yol sonu -> sıralı olaylar { hata, gecen, yanit }; gecen sayı ya da (sure) => sayı. Olaylar
 *  bitince alt ağ yanıtlar. Her çağrı (sure, gövde, yetki dahil) kaydedilir. */
function planliAg(alt, plan, { saat, cagrilar = [] } = {}) {
  const sira = Object.fromEntries(Object.entries(plan).map(([k, v]) => [k, [...v]]));
  return async (yontem, adres, secenek = {}) => {
    const yol = new URL(adres).pathname;
    cagrilar.push({ yontem, yol, sure: secenek.sure, govde: secenek.govde, yetki: secenek.yetki });
    const olay = sira[Object.keys(sira).find((k) => yol.endsWith(k))]?.shift();
    if (olay?.gecen !== undefined && saat) saat.t += typeof olay.gecen === 'function' ? olay.gecen(secenek.sure) : olay.gecen;
    if (olay?.hata) throw olay.hata();
    if (olay?.yanit) return olay.yanit;
    return alt(yontem, adres, secenek);
  };
}
const infOku = (istek, saat) => ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, istek, saat });
const ghAl = (istek, saat, pem) => ek.belirtecAl({ appId: '1', pem, hesap: 'ornek-kurulus', kapsam: 'okuma', depo: 'maestro', istek, saat });
/** İletide gizli değer yok: Infisical kimliği, Infisical erişim belirteci, PEM, JWT/belirteç parçası. */
function sirYok(metin, ...ekler) {
  for (const s of [SIR.id, SIR.sir, 'inf-erisim', 'PRIVATE KEY', 'eyJ', 'ghs_', ...ekler]) assert.ok(!String(metin).includes(s), `iletide gizli değer: ${s}`);
}
/** Loopback HTTP sunucusu; kapat() açık bağlantıları da kapatır. */
async function yerelSunucu(isleyici) {
  const { createServer } = await import('node:http');
  const baglantilar = [];
  const sunucu = createServer(isleyici);
  sunucu.on('connection', (s) => baglantilar.push(s));
  await new Promise((r) => sunucu.listen(0, '127.0.0.1', r));
  return { adres: `http://127.0.0.1:${sunucu.address().port}`, baglantilar, kapat: () => new Promise((r) => { sunucu.closeAllConnections(); sunucu.close(r); }) };
}
/** Loopback sunucusunun işleyicisi: isteği sahte ağa (kok + yol) sorar. kopar(q) true ise isteği okuduktan sonra bağlantıyı
 *  RST ile koparır (yanıt başlığı yok; istek sunucuya ulaşmıştır). */
const agIsleyici = (alt, kok, { kopar = () => false, gorulen = [] } = {}) => (q, r) => {
  let b = '';
  q.on('data', (c) => { b += c; });
  q.on('end', async () => {
    gorulen.push(`${q.method} ${q.url.split('?')[0]}`);
    if (kopar(q)) { q.socket.resetAndDestroy(); return; }
    const y = await alt(q.method, kok + q.url, { yetki: q.headers.authorization, govde: b ? JSON.parse(b) : undefined });
    r.writeHead(y.durum, { 'content-type': 'application/json' });
    r.end(y.govde === null || y.govde === undefined ? '' : JSON.stringify(y.govde));
  });
};
const kapaliKapi = async () => {
  const { createServer } = await import('node:net');
  const s = createServer();
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  const p = s.address().port;
  await new Promise((r) => s.close(r));
  return `http://127.0.0.1:${p}`;
};

test('geciciHata: yalnız yanıt başlığından önce düşen bağlantı hataları geçicidir (varsayılan ret)', () => {
  const kodlu = (code) => new TypeError('fetch failed', { cause: Object.assign(new Error(code), { code }) });
  const toplu = (...kodlar) => new TypeError('fetch failed', { cause: Object.assign(new AggregateError(kodlar.map((c) => Object.assign(new Error(c), { code: c, syscall: 'connect' }))), { code: kodlar[0] }) });
  for (const [ad, h] of Object.entries(GITMEDI_HATALARI)) assert.equal(ek.geciciHata(h()), 'gitmedi', ad);
  for (const c of ['ENETDOWN', 'EHOSTDOWN', 'ERR_SOCKET_CONNECTION_TIMEOUT']) assert.equal(ek.geciciHata(kodlu(c)), 'gitmedi', c);
  for (const [ad, h] of Object.entries(BELIRSIZ_HATALAR)) assert.equal(ek.geciciHata(h()), 'belirsiz', ad);
  assert.equal(ek.geciciHata(kodlu('ECONNABORTED')), 'belirsiz');
  assert.equal(ek.geciciHata(toplu('ECONNREFUSED', 'ECONNREFUSED')), 'gitmedi', 'birden çok adres, hepsi bağlanamadı');
  assert.equal(ek.geciciHata(toplu('ERR_SOCKET_CONNECTION_TIMEOUT', 'ENETUNREACH')), 'gitmedi');
  assert.equal(ek.geciciHata(toplu('ECONNREFUSED', 'ECONNRESET')), 'belirsiz', 'en zayıf sınıf');
  assert.equal(ek.geciciHata(toplu('ECONNREFUSED', 'CERT_HAS_EXPIRED')), null, 'biri geçici değilse hiçbiri');
  const yinelenmez = {
    'yönlendirme reddi': new TypeError('fetch failed', { cause: new Error('unexpected redirect') }),
    'kodsuz fetch failed': new TypeError('fetch failed'),
    'kendi zaman aşımımız': kendiZamanAsimimiz(), AbortError: new DOMException('This operation was aborted', 'AbortError'),
    ENOTFOUND: agHatasi('ENOTFOUND', 'getaddrinfo')(), EkipHatasi: new ek.EkipHatasi('ret'),
    'cause EkipHatasi': new TypeError('x', { cause: Object.assign(new ek.EkipHatasi('ret'), { code: 'ECONNRESET' }) }),
    'sayı kodlu': Object.assign(new Error('x'), { code: 23 }), RangeError: new RangeError('x'), dize: 'ECONNRESET', sayi: 42, null: null, undefined,
  };
  for (const c of ['CERT_HAS_EXPIRED', 'ERR_TLS_CERT_ALTNAME_INVALID', 'UNABLE_TO_VERIFY_LEAF_SIGNATURE', 'DEPTH_ZERO_SELF_SIGNED_CERT',
    'SELF_SIGNED_CERT_IN_CHAIN', 'UNABLE_TO_GET_ISSUER_CERT_LOCALLY', 'ERR_SSL_WRONG_VERSION_NUMBER', 'EPROTO', 'ERR_INVALID_URL']) yinelenmez[c] = kodlu(c);
  for (const [ad, h] of Object.entries(yinelenmez)) assert.equal(ek.geciciHata(h), null, ad);
});

test('yineleme (Infisical adımı): giriş, proje ve /github isteği geçici bağlantı hatasından sonra bir kez yinelenir ve geçer', async () => {
  const { privateKey } = anahtarlar();
  const alt = sahteAg({ pem: privateKey });
  for (const yol of ['/login', '/workspace', '/secrets/raw']) {
    for (const [ad, hata] of Object.entries({ ...GITMEDI_HATALARI, ...BELIRSIZ_HATALAR })) {
      const saat = sahteSaat(), cagrilar = [];
      const s = await infOku(planliAg(alt, { [yol]: [{ hata, gecen: 40 }] }, { saat, cagrilar }), saat);
      assert.deepEqual(s, { appId: SIR.appId, pem: privateKey }, `${yol} ${ad}`);
      assert.equal(cagrilar.length, 4, `${yol} ${ad}: üç istek + bir yineleme`);
      const ayni = cagrilar.filter((c) => c.yol.endsWith(yol));
      assert.equal(ayni.length, 2);
      assert.deepEqual(ayni[1].govde, ayni[0].govde, 'aynı istek');
      assert.equal(ayni[1].yetki, ayni[0].yetki);
      assert.deepEqual(saat.beklemeler, [300]);
      assert.deepEqual(ayni.map((c) => c.sure), [ek.ISTEK_SURESI, ek.ISTEK_SURESI - 40 - 300], 'yineleme kalan süreyi alır');
    }
  }
});

test('yineleme (GitHub adımı): kurulumlar her geçici hatada, belirteç isteği (POST) YALNIZ istek gitmediyse yinelenir (sahipsiz belirteç yok)', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  for (const [ad, hata] of Object.entries({ ...GITMEDI_HATALARI, ...BELIRSIZ_HATALAR })) {
    const saat = sahteSaat(), cagrilar = [];
    assert.equal(await ghAl(planliAg(alt, { '/app/installations': [{ hata }] }, { saat, cagrilar }), saat, privateKey), yeniBelirtec('11'), ad);
    assert.deepEqual(cagrilar.map((c) => c.yontem), ['GET', 'GET', 'POST'], ad);
  }
  for (const [ad, hata] of Object.entries(GITMEDI_HATALARI)) {
    const saat = sahteSaat(), cagrilar = [];
    assert.equal(await ghAl(planliAg(alt, { '/access_tokens': [{ hata }] }, { saat, cagrilar }), saat, privateKey), yeniBelirtec('11'), ad);
    const posts = cagrilar.filter((c) => c.yontem === 'POST');
    assert.equal(posts.length, 2, `${ad}: ilk istek GitHub'a gitmedi, yinelendi`);
    assert.deepEqual(posts[1].govde, { permissions: OKUMA, repositories: ['maestro'] }, 'kapsam aynı');
    assert.deepEqual(posts[1].govde, posts[0].govde);
    assert.equal(posts[1].yetki, posts[0].yetki, 'aynı JWT');
  }
  for (const [ad, hata] of Object.entries({ ...BELIRSIZ_HATALAR, 'kendi zaman aşımımız': kendiZamanAsimimiz })) {
    const saat = sahteSaat(), cagrilar = [];
    await assert.rejects(ghAl(planliAg(alt, { '/access_tokens': [{ hata }] }, { saat, cagrilar }), saat, privateKey),
      (e) => e instanceof ek.EkipHatasi && e.message === (ad === 'kendi zaman aşımımız' ? 'GitHub zamanında yanıt vermedi' : GH_BAG), ad);
    assert.deepEqual(cagrilar.map((c) => c.yontem), ['GET', 'POST'], `${ad}: belirteç isteği GitHub'a ulaşmış olabilir, yinelenmedi`);
    assert.deepEqual(saat.beklemeler, []);
  }
});

test('yineleme: iki kez geçici hata -> bugünkü ileti + "(2 deneme)"; adım başına en çok bir yineleme; iki adımın hakkı ayrı', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  const kopma = agHatasi('ECONNRESET', 'read'), ret = agHatasi('ECONNREFUSED');
  for (const [yol, hata] of [['/login', kopma], ['/login', baglantiZamanAsimi], ['/workspace', ret], ['/secrets/raw', karsiKapatti]]) {
    const saat = sahteSaat(), cagrilar = [];
    await assert.rejects(infOku(planliAg(alt, { [yol]: [{ hata }, { hata }] }, { saat, cagrilar }), saat),
      (e) => e instanceof ek.EkipHatasi && e.message === `${INF_BAG} (2 deneme)`, yol);
    assert.equal(cagrilar.filter((c) => c.yol.endsWith(yol)).length, 2, `${yol}: toplam 2 deneme`);
  }
  for (const [yol, hata] of [['/app/installations', kopma], ['/app/installations', baglantiZamanAsimi], ['/access_tokens', ret], ['/access_tokens', baglantiZamanAsimi]]) {
    const saat = sahteSaat(), cagrilar = [];
    await assert.rejects(ghAl(planliAg(alt, { [yol]: [{ hata }, { hata }] }, { saat, cagrilar }), saat, privateKey),
      (e) => e instanceof ek.EkipHatasi && e.message === `${GH_BAG} (2 deneme)`, yol);
    assert.equal(cagrilar.filter((c) => c.yol.endsWith(yol)).length, 2, `${yol}: toplam 2 deneme`);
  }
  // ikinci deneme kendi zaman aşımına uğrarsa: "zamanında yanıt vermedi (2 deneme)"
  {
    const saat = sahteSaat();
    await assert.rejects(infOku(planliAg(alt, { '/login': [{ hata: kopma }, { hata: kendiZamanAsimimiz }] }, { saat }), saat),
      (e) => e.message === 'Infisical zamanında yanıt vermedi (2 deneme)');
  }
  // adım başına bir: giriş düştü ve yinelendi, sonra proje isteği düştü -> yinelenmez, ileti sayısız (o istek bir kez denendi)
  {
    const saat = sahteSaat(), cagrilar = [];
    await assert.rejects(infOku(planliAg(alt, { '/login': [{ hata: kopma }], '/workspace': [{ hata: ret }] }, { saat, cagrilar }), saat),
      (e) => e.message === INF_BAG);
    assert.deepEqual(cagrilar.map((c) => c.yol.split('/').pop()), ['login', 'login', 'workspace']);
    assert.deepEqual(saat.beklemeler, [300], 'tek bekleme');
  }
  {
    const saat = sahteSaat(), cagrilar = [];
    await assert.rejects(ghAl(planliAg(alt, { '/app/installations': [{ hata: kopma }], '/access_tokens': [{ hata: ret }] }, { saat, cagrilar }), saat, privateKey),
      (e) => e.message === GH_BAG);
    assert.deepEqual(cagrilar.map((c) => c.yontem), ['GET', 'GET', 'POST'], 'GitHub adımının hakkı kurulumlarda kullanıldı');
  }
  // iki adımın hakkı ayrıdır: Infisical girişi ve GitHub belirteç isteği birer kez düşer, ikisi de yinelenir
  {
    const saat = sahteSaat(), cagrilar = [];
    const t = await ek.belirtecUret({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, hesap: 'ornek-kurulus', kapsam: 'yazma', depo: 'maestro', saat,
      istek: planliAg(alt, { '/login': [{ hata: kopma }], '/access_tokens': [{ hata: ret }] }, { saat, cagrilar }) });
    assert.equal(t, yeniBelirtec('11'));
    assert.deepEqual(cagrilar.map((c) => c.yol.split('/').pop()), ['login', 'login', 'workspace', 'raw', 'installations', 'access_tokens', 'access_tokens']);
    assert.deepEqual(saat.beklemeler, [300, 300]);
  }
});

test('yineleme: HTTP yanıtı (4xx ve 5xx) yinelenmez; ileti bugünküyle aynı', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  for (const durum of [400, 401, 403, 404, 409, 422, 429, 500, 502, 503, 504]) {
    const yanit = { durum, govde: { message: 'sahte' } };
    for (const [yol, ileti] of [['/login', `Infisical girişi başarısız (HTTP ${durum})`], ['/workspace', `Infisical'de "proje" projesi okunamadı (HTTP ${durum})`],
      ['/secrets/raw', `Infisical'den proje/github okunamadı (HTTP ${durum})`]]) {
      const saat = sahteSaat(), cagrilar = [];
      await assert.rejects(infOku(planliAg(alt, { [yol]: [{ yanit }] }, { saat, cagrilar }), saat), (e) => e.message === ileti, `${yol} ${durum}`);
      assert.equal(cagrilar.filter((c) => c.yol.endsWith(yol)).length, 1, `${yol} ${durum}`);
    }
    {
      const saat = sahteSaat(), cagrilar = [];
      await assert.rejects(ghAl(planliAg(alt, { '/app/installations': [{ yanit }] }, { saat, cagrilar }), saat, privateKey), (e) => e.message === `kurulumlar okunamadı (HTTP ${durum})`);
      assert.equal(cagrilar.length, 1);
    }
    {
      const saat = sahteSaat(), cagrilar = [];
      await assert.rejects(ghAl(planliAg(alt, { '/access_tokens': [{ yanit }] }, { saat, cagrilar }), saat, privateKey),
        (e) => e.message.startsWith(`kurulum belirteci alınamadı (HTTP ${durum}, kapsam: okuma, depo: maestro); GitHub: "sahte"`));
      assert.equal(cagrilar.filter((c) => c.yontem === 'POST').length, 1);
    }
    {
      const saat = sahteSaat(), cagrilar = [];
      assert.equal(await ek.belirtecIptal(UCTAN, planliAg(alt, { '/installation/token': [{ yanit }] }, { saat, cagrilar }), saat), false);
      assert.equal(cagrilar.length, 1);
    }
  }
});

test('yineleme: yönlendirme reddi yinelenmez (sahte hata ve gerçek fetch + loopback 302)', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  const yonlendirme = () => new TypeError('fetch failed', { cause: new Error('unexpected redirect') });
  for (const yol of ['/login', '/workspace', '/secrets/raw']) {
    const cagrilar = [];
    await assert.rejects(infOku(planliAg(alt, { [yol]: [{ hata: yonlendirme }] }, { cagrilar })), (e) => e.message === INF_BAG);
    assert.equal(cagrilar.filter((c) => c.yol.endsWith(yol)).length, 1, yol);
  }
  for (const yol of ['/app/installations', '/access_tokens']) {
    const cagrilar = [];
    await assert.rejects(ghAl(planliAg(alt, { [yol]: [{ hata: yonlendirme }] }, { cagrilar }), undefined, privateKey), (e) => e.message === GH_BAG);
    assert.equal(cagrilar.filter((c) => c.yol.endsWith(yol)).length, 1, yol);
  }
  {
    const cagrilar = [];
    await assert.rejects(ek.belirtecIptal(UCTAN, planliAg(alt, { '/installation/token': [{ hata: yonlendirme }] }, { cagrilar })));
    assert.equal(cagrilar.length, 1);
  }
  // gerçek fetch (jsonIstek), loopback: her isteğe 302; tek bağlantı, tek istek
  const gorulen = [];
  const s = await yerelSunucu((q, r) => { gorulen.push(q.url); r.writeHead(302, { location: 'http://127.0.0.1:9/baska' }); r.end(); });
  try {
    await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, adres: s.adres }), (e) => e instanceof ek.EkipHatasi && e.message === INF_BAG);
    assert.deepEqual(gorulen, ['/api/v1/auth/universal-auth/login']);
    assert.equal(s.baglantilar.length, 1);
  } finally {
    await s.kapat();
  }
});

test('yineleme: sertifika/TLS, ad yok, kendi zaman aşımımız, kodsuz hata, gövde doğrulaması ve girdi retleri yinelenmez', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  const kodlu = (code) => () => new TypeError('fetch failed', { cause: Object.assign(new Error(code), { code }) });
  const yinelenmez = { 'kodsuz fetch failed': () => new TypeError('fetch failed'), ENOTFOUND: agHatasi('ENOTFOUND', 'getaddrinfo'),
    'kendi zaman aşımımız': kendiZamanAsimimiz, 'sahte EkipHatasi': () => new ek.EkipHatasi('sahte ret') };
  for (const c of ['CERT_HAS_EXPIRED', 'ERR_TLS_CERT_ALTNAME_INVALID', 'UNABLE_TO_VERIFY_LEAF_SIGNATURE', 'DEPTH_ZERO_SELF_SIGNED_CERT',
    'SELF_SIGNED_CERT_IN_CHAIN', 'ERR_SSL_WRONG_VERSION_NUMBER']) yinelenmez[c] = kodlu(c);
  for (const [ad, hata] of Object.entries(yinelenmez)) {
    const beklenen = (kim, bag) => (ad === 'kendi zaman aşımımız' ? `${kim} zamanında yanıt vermedi` : ad === 'sahte EkipHatasi' ? 'sahte ret' : bag);
    let saat = sahteSaat(), cagrilar = [];
    await assert.rejects(infOku(planliAg(alt, { '/login': [{ hata }] }, { saat, cagrilar }), saat), (e) => e.message === beklenen('Infisical', INF_BAG), ad);
    assert.equal(cagrilar.length, 1, ad);
    saat = sahteSaat(); cagrilar = [];
    await assert.rejects(ghAl(planliAg(alt, { '/app/installations': [{ hata }] }, { saat, cagrilar }), saat, privateKey), (e) => e.message === beklenen('GitHub', GH_BAG), ad);
    assert.equal(cagrilar.length, 1, ad);
    saat = sahteSaat(); cagrilar = [];
    await assert.rejects(ek.belirtecIptal(UCTAN, planliAg(alt, { '/installation/token': [{ hata }] }, { saat, cagrilar }), saat));
    assert.equal(cagrilar.length, 1, ad);
    assert.deepEqual(saat.beklemeler, [], ad);
  }
  // yanıt gövdesi doğrulaması (yanıt geldi, beklenen alan yok): EkipHatasi, istek tek
  for (const [yol, yanit, ileti] of [
    ['/login', { durum: 200, govde: {} }, 'Infisical girişi başarısız (HTTP 200)'],
    ['/login', { durum: 200, govde: null }, 'Infisical girişi başarısız (HTTP 200)'],
    ['/workspace', { durum: 200, govde: { workspaces: [{ id: 'w', slug: 'baska' }] } }, 'Infisical\'de "proje" projesi okunamadı (HTTP 200)'],
    ['/secrets/raw', { durum: 200, govde: { secrets: [] } }, 'Infisical\'de proje/github/APP_ID yok'],
    ['/secrets/raw', { durum: 200, govde: null }, 'Infisical\'den proje/github okunamadı (HTTP 200)'],
  ]) {
    const cagrilar = [];
    await assert.rejects(infOku(planliAg(alt, { [yol]: [{ yanit }] }, { cagrilar })), (e) => e.message === ileti, ileti);
    assert.equal(cagrilar.filter((c) => c.yol.endsWith(yol)).length, 1, ileti);
  }
  for (const [yol, yanit, ileti] of [
    ['/app/installations', { durum: 200, govde: { yok: 1 } }, 'kurulumlar okunamadı (HTTP 200)'],
    ['/app/installations', { durum: 200, govde: [] }, '"ornek-kurulus" hesabında etkin kurulum yok'],
    ['/access_tokens', { durum: 201, govde: { token: 42 } }, 'kurulum belirteci alınamadı (HTTP 201, kapsam: okuma, depo: maestro)'],
    ['/access_tokens', { durum: 201, govde: null }, 'kurulum belirteci alınamadı (HTTP 201, kapsam: okuma, depo: maestro)'],
  ]) {
    const cagrilar = [];
    await assert.rejects(ghAl(planliAg(alt, { [yol]: [{ yanit }] }, { cagrilar }), undefined, privateKey), (e) => e.message === ileti, ileti);
    assert.equal(cagrilar.filter((c) => c.yol.endsWith(yol)).length, 1, ileti);
  }
  // kendi girdi denetimlerinin retleri: ağa hiç çıkılmaz
  const cagrilar = [];
  const istek = planliAg(alt, {}, { cagrilar });
  await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: '' }, istek }), /kimliği eksik/);
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'hepsi', istek }), /bilinmeyen belirteç kapsamı/);
  await assert.rejects(ek.belirtecAl({ appId: '1', pem: 'bozuk', hesap: 'ornek-kurulus', kapsam: 'okuma', istek }), /PEM biçimi/);
  assert.equal(cagrilar.length, 0);
  // gerçek fetch, loopback: https ile düz HTTP sunucusu (TLS hatası) -> tek bağlantı
  const s = await yerelSunucu((q, r) => r.end('x'));
  try {
    await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, adres: s.adres.replace('http:', 'https:') }), (e) => e.message === INF_BAG);
    assert.equal(s.baglantilar.length, 1, 'TLS hatası yinelenmedi');
  } finally {
    await s.kapat();
  }
});

test('yineleme süresi: istek yinelemesiyle birlikte en çok ISTEK_SURESI (20 sn); bekleme 300-800 ms; 2 sn\'den az kalırsa yinelenmez', async () => {
  assert.equal(ek.ISTEK_SURESI, 20000, 'bugünkü sınır (AbortSignal.timeout(20000))');
  assert.deepEqual([...ek.YINELEME_BEKLEME], [300, 800]);
  assert.equal(ek.YINELEME_ASGARI, 2000);
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  // 12 sn'de düşen bağlantı zaman aşımı (canlıdaki gibi): yineleme kalan süreyi alır; bekleme rastgele 300..800
  for (const [rastgele, bekleme] of [[0, 300], [0.5, 550], [0.999999, 800]]) {
    const saat = sahteSaat(rastgele), cagrilar = [];
    await infOku(planliAg(alt, { '/login': [{ hata: baglantiZamanAsimi, gecen: 12000 }] }, { saat, cagrilar }), saat);
    assert.deepEqual(saat.beklemeler, [bekleme]);
    assert.deepEqual(cagrilar.slice(0, 2).map((c) => c.sure), [20000, 20000 - 12000 - bekleme]);
  }
  // sınır: beklemeden sonra tam 2 sn kalırsa yinelenir; 1 ms az kalırsa yinelenmez (ileti sayısız)
  {
    const saat = sahteSaat(), cagrilar = [];
    await infOku(planliAg(alt, { '/login': [{ hata: agHatasi('ECONNRESET', 'read'), gecen: 17700 }] }, { saat, cagrilar }), saat);
    assert.deepEqual(cagrilar.slice(0, 2).map((c) => c.sure), [20000, 2000]);
  }
  {
    const saat = sahteSaat(), cagrilar = [];
    await assert.rejects(infOku(planliAg(alt, { '/login': [{ hata: agHatasi('ECONNRESET', 'read'), gecen: 17701 }] }, { saat, cagrilar }), saat), (e) => e.message === INF_BAG);
    assert.equal(cagrilar.length, 1);
    assert.deepEqual(saat.beklemeler, []);
  }
  // kendi zaman aşımımız (20 sn doldu): yinelenmez, ileti bugünkü
  {
    const saat = sahteSaat(), cagrilar = [];
    await assert.rejects(ghAl(planliAg(alt, { '/app/installations': [{ hata: kendiZamanAsimimiz, gecen: (s) => s }] }, { saat, cagrilar }), saat, privateKey),
      (e) => e.message === 'GitHub zamanında yanıt vermedi');
    assert.equal(cagrilar.length, 1);
  }
  // ilk deneme düştü, ikinci deneme süresinin tamamını kullanıp zaman aşımına uğradı: istek toplam 20 sn
  {
    const saat = sahteSaat(), bas = saat.t;
    await assert.rejects(infOku(planliAg(alt, { '/login': [{ hata: agHatasi('ECONNRESET', 'read'), gecen: 1000 }, { hata: kendiZamanAsimimiz, gecen: (s) => s }] }, { saat }), saat),
      (e) => e.message === 'Infisical zamanında yanıt vermedi (2 deneme)');
    assert.equal(saat.t - bas, 20000);
  }
  // en kötü durum (belirtec adımı): her istek yinelemesiyle birlikte süresinin tamamını kullanır -> Infisical 3 x 20 sn +
  // GitHub 2 x 20 sn = 100 sn; bugünkü sınır (yinelemesiz, her istek 20 sn) ile aynı
  {
    const saat = sahteSaat(0.999999), bas = saat.t, cagrilar = [];
    const tamami = (s) => s;
    const t = await ek.belirtecUret({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, hesap: 'ornek-kurulus', kapsam: 'okuma', depo: 'maestro', saat,
      istek: planliAg(alt, {
        '/login': [{ hata: agHatasi('ECONNRESET', 'read'), gecen: 17200 }, { gecen: tamami }], '/workspace': [{ gecen: tamami }], '/secrets/raw': [{ gecen: tamami }],
        '/app/installations': [{ hata: agHatasi('ECONNREFUSED'), gecen: 9000 }, { gecen: tamami }], '/access_tokens': [{ gecen: tamami }],
      }, { saat, cagrilar }) });
    assert.equal(t, yeniBelirtec('11'));
    assert.equal(saat.t - bas, 5 * ek.ISTEK_SURESI, 'en kötü durum 100 sn');
    assert.ok(cagrilar.every((c) => c.sure <= ek.ISTEK_SURESI));
  }
  // iptal: tek istek, en kötü durum 20 sn
  {
    const saat = sahteSaat(0.999999), bas = saat.t;
    assert.equal(await ek.belirtecIptal(UCTAN, planliAg(alt, { '/installation/token': [{ hata: agHatasi('EPIPE', 'write'), gecen: 5000 }, { gecen: (s) => s }] }, { saat }), saat), true);
    assert.equal(saat.t - bas, ek.ISTEK_SURESI);
  }
});

test('yineleme süresi (Ş1): bütçe saati tekdüze; sistem saati (Date.now) 1 saat geri atlasa da yinelemenin süresi ISTEK_SURESI\'ni aşmaz', async () => {
  const { privateKey } = anahtarlar();
  const alt = sahteAg({ pem: privateKey });
  const gercekNow = Date.now;
  try {
    // (a) gerçek saat kaynağı Date.now'a bağlı değil: Date.now geri atlar, GERCEK_SAAT.simdi() geri gitmez
    const once = ek.GERCEK_SAAT.simdi();
    Date.now = () => gercekNow() - 3_600_000;
    const sonra = ek.GERCEK_SAAT.simdi();
    assert.ok(sonra >= once, `tekdüze: ${once} -> ${sonra}`);
    assert.ok(sonra - once < 1000);
    Date.now = gercekNow;
    // gözden geçirenin senaryosu, varsayılan (gerçek) saatle: ilk deneme sırasında sistem saati 1 saat geri atlar, istek kopar
    const cagrilar = [];
    const plan = planliAg(alt, { '/login': [{ hata: agHatasi('ECONNRESET', 'read') }] }, { cagrilar });
    await ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, istek: (y, a, s) => {
      if (cagrilar.length === 0) Date.now = () => gercekNow() - 3_600_000;
      return plan(y, a, s);
    } });
    const [ilk, ikinci] = cagrilar.map((c) => c.sure);
    assert.equal(ilk, ek.ISTEK_SURESI);
    assert.ok(ikinci <= ek.ISTEK_SURESI - 300 && ikinci >= ek.ISTEK_SURESI - 1500, `yinelemenin süresi ${ikinci} ms`);
  } finally {
    Date.now = gercekNow;
  }
  // (b) sahte saat ilk deneme sırasında geri atlar: yineleme yine yapılabilir ama süresi ISTEK_SURESI'ni aşmaz (Math.min)
  for (const geri of [-1, -20_000, -3_600_000]) {
    const saat = sahteSaat(), cagrilar = [];
    await infOku(planliAg(alt, { '/login': [{ hata: agHatasi('ECONNREFUSED'), gecen: geri }] }, { saat, cagrilar }), saat);
    assert.equal(cagrilar.length, 4, String(geri));
    assert.ok(cagrilar.every((c) => c.sure >= 1 && c.sure <= ek.ISTEK_SURESI), `${geri}: ${cagrilar.map((c) => c.sure)}`);
  }
});

test('yineleme beklemesi gerçek saatle 300-800 ms; gerçek fetch + loopback: kopan bağlantı yinelenir, kapalı kapı iki kez denenir', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  for (let i = 0; i < 3; i++) {
    const anlar = [];
    const plan = planliAg(alt, { '/login': [{ hata: agHatasi('ECONNRESET', 'read') }] });
    await ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, istek: (y, a, s) => { anlar.push(performance.now()); return plan(y, a, s); } });
    const ara = anlar[1] - anlar[0];
    assert.ok(ara >= 295 && ara < 1500, `bekleme ${ara} ms`);
  }
  // Infisical: ilk bağlantı istek okunduktan sonra RST ile kopar (gerçek "read ECONNRESET" ya da "other side closed")
  let ilk = true;
  const gorulen = [];
  const s = await yerelSunucu(agIsleyici(alt, 'https://app.infisical.com', { gorulen, kopar: () => { const k = ilk; ilk = false; return k; } }));
  try {
    const sonuc = await ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, adres: s.adres });
    assert.deepEqual(sonuc, { appId: SIR.appId, pem: privateKey });
    assert.deepEqual(gorulen, ['POST /api/v1/auth/universal-auth/login', 'POST /api/v1/auth/universal-auth/login', 'GET /api/v1/workspace', 'GET /api/v3/secrets/raw']);
    assert.ok(s.baglantilar.length >= 2, 'kopan bağlantıdan sonra yeni bağlantı (undici havuzu fazlasını da açabilir)');
  } finally {
    await s.kapat();
  }
  // kapalı kapı (gerçek ECONNREFUSED): iki deneme, ileti sayılı
  await assert.rejects(ek.infisicalOku({ basvurular: KASA, kimlik: { clientId: SIR.id, clientSecret: SIR.sir }, adres: await kapaliKapi() }),
    (e) => e instanceof ek.EkipHatasi && e.message === `${INF_BAG} (2 deneme)`);
  // GitHub (fetch yalnız api.github.com'u loopback'e çevirir): belirteç isteğinde bağlantı koparsa (istek GitHub'a ulaştı)
  // yinelenmez; kapalı kapıya giden (istek hiç gitmedi) belirteç isteği yinelenir
  const gercek = globalThis.fetch;
  const ghGorulen = [];
  let kopsun = true;
  const g = await yerelSunucu(agIsleyici(alt, 'https://api.github.com', { gorulen: ghGorulen, kopar: (q) => q.method === 'POST' && kopsun }));
  const kapali = await kapaliKapi();
  try {
    let postKapaliya = 0;
    globalThis.fetch = (adres, init) => {
      const a = String(adres);
      if (!a.startsWith('https://api.github.com/')) throw new Error('beklenmeyen adres');
      const kok = init.method === 'POST' && postKapaliya-- > 0 ? kapali : g.adres;
      return gercek(kok + a.slice('https://api.github.com'.length), init);
    };
    await assert.rejects(ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'okuma', depo: 'maestro' }), (e) => e.message === GH_BAG);
    assert.deepEqual(ghGorulen, ['GET /app/installations', 'POST /app/installations/11/access_tokens'], 'kopan belirteç isteği yinelenmedi');
    kopsun = false; postKapaliya = 1; ghGorulen.length = 0;
    assert.equal(await ek.belirtecAl({ appId: '1', pem: privateKey, hesap: 'ornek-kurulus', kapsam: 'okuma', depo: 'maestro' }), yeniBelirtec('11'));
    assert.deepEqual(ghGorulen, ['GET /app/installations', 'POST /app/installations/11/access_tokens'], 'kapalı kapıya giden ilk POST sunucuya hiç ulaşmadı');
  } finally {
    globalThis.fetch = gercek;
    await g.kapat();
  }
});

test('yineleme: ileti ve hata nesnesi gizli değer taşımaz (Infisical kimliği, erişim belirteci, PEM, JWT, kurulum belirteci)', async () => {
  const { publicKey, privateKey } = anahtarlar();
  const alt = sahteAg({ acik: publicKey, pem: privateKey });
  const kopma = agHatasi('ECONNRESET', 'read');
  const hatalar = [];
  const topla = (p) => p.then(() => assert.fail('düşmeliydi'), (e) => { hatalar.push(e); });
  await topla(infOku(planliAg(alt, { '/login': [{ hata: kopma }, { hata: kopma }] }), sahteSaat()));
  await topla(infOku(planliAg(alt, { '/secrets/raw': [{ hata: kopma }, { hata: kendiZamanAsimimiz }] }), sahteSaat()));
  await topla(ghAl(planliAg(alt, { '/access_tokens': [{ hata: agHatasi('ECONNREFUSED') }, { hata: kopma }] }), sahteSaat(), privateKey));
  await topla(ghAl(planliAg(alt, { '/app/installations': [{ hata: kopma }, { hata: baglantiZamanAsimi }] }), sahteSaat(), privateKey));
  await topla(ek.belirtecIptal(UCTAN, planliAg(alt, { '/installation/token': [{ hata: kopma }, { hata: kopma }] }), sahteSaat()));
  assert.equal(hatalar.length, 5);
  for (const e of hatalar.slice(0, 4)) {
    assert.ok(e instanceof ek.EkipHatasi);
    assert.match(e.message, /\(2 deneme\)$/);
    sirYok(e.message);
    sirYok(ek.hataIletisi(e));
    sirYok(JSON.stringify(e), privateKey.split('\n')[1]);
  }
  // iptalin hatası (iptal kipinde yutulur, yalnız sayısı okunur): içinde belirteç yok
  assert.ok(hatalar[4] instanceof ek.DenemeHatasi);
  assert.equal(hatalar[4].deneme, 2);
  sirYok(`${hatalar[4].message} ${hatalar[4].cause?.message} ${hatalar[4].cause?.cause?.message} ${JSON.stringify(hatalar[4])}`);
});

// ---------- gh ----------

test('--hesap tüketilir, gh/git argümanlarına geçmez', () => {
  assert.deepEqual(ek.hesapAyikla(['--hesap', 'Ikinci-Kurulus', 'pr', 'list']), { hesap: 'ikinci-kurulus', args: ['pr', 'list'] });
  assert.deepEqual(ek.hesapAyikla(['pr', 'list', '--hesap=ornek-kurulus', '--', '--hesap', 'x']), { hesap: 'ornek-kurulus', args: ['pr', 'list', '--', '--hesap', 'x'] });
  reddeder(() => ek.hesapAyikla(['--hesap', 'meltem']), /bilinmeyen hesap/);
  reddeder(() => ek.hesapAyikla(['--hesap']), /değer ister/);
});

test('gh hesap ve depo: -R, api repos/ ve orgs/, --owner, repo list/view, origin; -R iki kez reddedilir', () => {
  const k = (args, origin = '') => { const r = ek.ghKarar(args, { originOku: () => origin }); return [r.hesap, r.depo]; };
  assert.deepEqual(k(['pr', 'list', '-R', 'ikinci-kurulus/portal.ornek.com']), ['ikinci-kurulus', 'portal.ornek.com']);
  assert.deepEqual(k(['pr', 'list', '--repo=Ikinci-Kurulus/X']), ['ikinci-kurulus', 'x']);
  assert.deepEqual(k(['pr', 'list', '-Rgithub.com/ikinci-kurulus/y']), ['ikinci-kurulus', 'y']);
  assert.deepEqual(k(['run', 'list', '-R', 'https://github.com/ikinci-kurulus/z']), ['ikinci-kurulus', 'z']);
  assert.deepEqual(k(['api', 'repos/ikinci-kurulus/portal/pulls']), ['ikinci-kurulus', 'portal']);
  assert.deepEqual(k(['api', '/orgs/ikinci-kurulus/repos']), ['ikinci-kurulus', null]);
  assert.deepEqual(k(['api', 'https://api.github.com/orgs/ikinci-kurulus']), ['ikinci-kurulus', null]);
  assert.deepEqual(k(['search', 'repos', 'x', '--owner', 'ikinci-kurulus']), ['ikinci-kurulus', null]);
  assert.deepEqual(k(['search', 'code', 'x', '--owner=ikinci-kurulus']), ['ikinci-kurulus', null]);
  assert.deepEqual(k(['repo', 'list', 'ikinci-kurulus', '-L', '5']), ['ikinci-kurulus', null]);
  assert.deepEqual(k(['repo', 'view', 'ikinci-kurulus/portal.ornek.com']), ['ikinci-kurulus', 'portal.ornek.com']);
  assert.deepEqual(k(['pr', 'list'], 'git@github.com:ikinci-kurulus/portal.ornek.com.git'), ['ikinci-kurulus', 'portal.ornek.com']);
  assert.deepEqual(k(['pr', 'list'], 'https://github.com/ornek-kurulus/maestro'), ['ornek-kurulus', 'maestro']);
  assert.deepEqual(k(['pr', 'list', '-R', 'baskasi/x']), ['ornek-kurulus', null], 'tanınmayan sahip: varsayılan hesap, depo kısıtı yok');
  assert.deepEqual(k(['issue', 'list']), ['ornek-kurulus', null]);
  reddeder(() => ek.ghKarar(['pr', 'list', '-R', 'ornek-kurulus/x', '--repo', 'ikinci-kurulus/y']), /bir kez/);
  reddeder(() => ek.ghKarar(['pr', 'list', '-R', 'ornek-kurulus/x', '-Rikinci-kurulus/y']), /bir kez/);
  reddeder(() => ek.ghKarar(['pr', 'list', '-R', 'gitlab.com/ornek-kurulus/x']), /yalnız github\.com/);
  reddeder(() => ek.ghKarar(['pr', 'list', '-R', 'https://kotu.ornek/github.com/ornek-kurulus/x']), /yalnız github\.com/);
});

test('gh kapsamı (E1, Ö2): açık okuma biçimleri okuma, olağan yazma yazma, geri kalan HER şey yonetim (varsayılan ret)', () => {
  const kap = (...args) => ek.ghKarar(args).kapsam;
  for (const a of [['pr', 'list'], ['pr', 'view', '5'], ['pr', 'diff', '5'], ['pr', 'checks', '5'], ['pr', 'status'], ['issue', 'list'],
    ['issue', 'view', '1'], ['issue', 'status'], ['repo', 'view'], ['repo', 'list', 'ornek-kurulus'], ['run', 'list', '-w', 'ci.yml'], ['run', 'view', '9'],
    ['run', 'view', '9', '--log'], ['run', 'view', '--log-failed', '9'], ['run', 'watch', '9'], ['release', 'list'], ['release', 'view', 'v1'],
    ['workflow', 'list'], ['workflow', 'view', 'ci.yml', '--yaml'], ['label', 'list'], ['cache', 'list'],
    ['api', 'repos/ornek-kurulus/x'], ['api', '-X', 'GET', 'repos/ornek-kurulus/x', '-f', 'q=1'], ['api', '-XGET', 'x'], ['api', '--method=get', 'x'],
    ['api', '-i', 'repos/ornek-kurulus/x/pulls', '--paginate', '--jq', '.[].title'], ['api', 'repos/ornek-kurulus/x/contents/a', '-q', '.content'],
    ['api', '-H', 'Accept: application/vnd.github.raw', 'repos/ornek-kurulus/x/readme'], ['api', '/installation/repositories']]) assert.equal(kap(...a), 'okuma', a.join(' '));
  // search: gh'nin bütün search alt komutları (code, commits, issues, prs, repos) okumadır; alt komutsuz ve bilinmeyen de okuma kalır
  // (gh hata verir, GitHub'a yazan search yoktur)
  for (const alt of ['code', 'commits', 'issues', 'prs', 'repos']) {
    assert.equal(kap('search', alt, 'x', '--owner', 'ornek-kurulus', '--json', 'url', '--jq', '.[]'), 'okuma', `search ${alt}`);
  }
  for (const a of [['pr', 'create', '-t', 'x'], ['pr', 'merge', '5'], ['pr', 'close', '5'], ['pr', 'edit', '5'], ['pr', 'comment', '5', '-b', 'x'],
    ['pr', 'review', '5', '--approve'], ['pr', 'reopen', '5'], ['pr', 'ready', '5'], ['pr', 'checkout', '5'], ['issue', 'create'],
    ['issue', 'close', '1'], ['issue', 'edit', '1'], ['issue', 'comment', '1', '-b', 'x'], ['issue', 'reopen', '1'],
    ['workflow', 'run', 'ci.yml'], ['workflow', 'enable', 'ci.yml'], ['workflow', 'disable', 'ci.yml'], ['run', 'rerun', '9'], ['run', 'cancel', '9'],
    ['run', 'delete', '9'], ['release', 'create', 'v1'], ['release', 'delete', 'v1'], ['release', 'upload', 'v1', 'a.zip'], ['release', 'edit', 'v1'],
    ['label', 'create', 'x'], ['cache', 'delete', 'k']]) assert.equal(kap(...a), 'yazma', a.join(' '));
  for (const a of [['repo', 'edit', 'ornek-kurulus/x', '--visibility', 'public'], ['repo', 'delete', 'ornek-kurulus/x', '--yes'], ['repo', 'create', 'ornek-kurulus/y'],
    ['repo', 'rename', 'z'], ['repo', 'archive', 'ornek-kurulus/x'], ['repo', 'unarchive', 'ornek-kurulus/x'], ['repo', 'fork', 'ornek-kurulus/x'], ['repo', 'deploy-key', 'add', 'k'],
    ['secret', 'set', 'A'], ['secret', 'list'], ['variable', 'set', 'A'], ['variable', 'list'], ['ruleset', 'list'], ['ruleset', 'view', '1'],
    ['issue', 'delete', '1'], ['issue', 'transfer', '1', 'ornek-kurulus/y'], ['gist', 'list'], ['org', 'list'], ['project', 'list'], ['attestation', 'verify', 'x'],
    ['pr', '-R', 'ornek-kurulus/x', 'merge', '5'], ['pr', '--repo=ornek-kurulus/x', 'list'], ['pr'], ['workflow'], ['pr', 'listx'], ['run', 'viewx'],
    ['api', '-X', 'POST', 'repos/ornek-kurulus/x/issues'], ['api', '-XDELETE', 'repos/ornek-kurulus/x'], ['api', '-X', 'PATCH', 'repos/ornek-kurulus/x'],
    ['api', 'repos/ornek-kurulus/x/issues', '-f', 'title=t'], ['api', 'repos/ornek-kurulus/x/issues', '--field=title=t'], ['api', 'repos/ornek-kurulus/x/contents/a', '--input', 'g.json'],
    ['api', 'graphql', '-f', 'query=q'], ['api', 'graphql'],
    // gözden geçirenin bulduğu kısa bayrak grupları (pflag): -iF title=x ile alan, -iXPOST ile yöntem
    ['api', '-iF', 'title=x', 'repos/ornek-kurulus/x/issues'], ['api', '-iXPOST', 'repos/ornek-kurulus/x/issues'], ['api', '-iX', 'DELETE', 'repos/ornek-kurulus/x'],
    ['api', '-if', 'a=b', 'repos/ornek-kurulus/x/issues'], ['api', '-iXGET', '-F', 'a=b', 'repos/ornek-kurulus/x/hooks'],
    // GET'te bile yönetim uçları
    ['api', 'repos/ornek-kurulus/x/hooks'], ['api', 'repos/ornek-kurulus/x/keys'], ['api', 'repos/ornek-kurulus/x/actions/secrets'], ['api', 'repos/ornek-kurulus/x/actions/variables'],
    ['api', 'repos/ornek-kurulus/x/collaborators'], ['api', 'repos/ornek-kurulus/x/invitations'], ['api', 'repos/ornek-kurulus/x/rulesets'], ['api', 'repos/ornek-kurulus/x/branches/main/protection'],
    ['api', 'orgs/ornek-kurulus/members'], ['api', 'orgs/ornek-kurulus/settings/billing/actions'], ['api', 'app/installations'],
    ['api', 'repos/ornek-kurulus/x/environments/prod/secrets'], ['api', 'https://api.github.com/repos/ornek-kurulus/x/hooks?per_page=1'],
    // sınıflanamayan
    ['api', 'repos/ornek-kurulus/x', 'fazla'], ['api', '--bilinmez', 'repos/ornek-kurulus/x'], ['api', '-Z', 'repos/ornek-kurulus/x'], ['api'], ['api', '-X'],
    ['api', '-H', 'X-HTTP-Method-Override: DELETE', 'repos/ornek-kurulus/x'], ['api', '--', 'repos/ornek-kurulus/x', 'y']]) assert.equal(kap(...a), 'yonetim', a.join(' '));
  assert.equal(ek.ghKarar(['--version']).belirtec, false);
  assert.equal(ek.ghKarar(['help', 'pr']).belirtec, false);
  assert.equal(ek.kararVer('gh', ['pr', '--hesap', 'ikinci-kurulus', 'merge', '5'], { ortam: {}, cwd: tmpdir(), originOku: () => '' }).kapsam, 'yazma');
});

test('ghApiAyristir: pflag kuralı (kısa bayrak grupları, bitişik ve "=" değer, --)', () => {
  const a = (...x) => { const r = ek.ghApiAyristir(x); return [r.yontem, r.uc, r.belirsiz]; };
  assert.deepEqual(a('-iF', 'title=x', 'repos/u/x/issues'), ['POST', 'repos/u/x/issues', false]);
  assert.deepEqual(a('-iXPOST', 'u'), ['POST', 'u', false]);
  assert.deepEqual(a('-iX', 'post', 'u'), ['POST', 'u', false]);
  assert.deepEqual(a('-X=PUT', 'u'), ['PUT', 'u', false]);
  assert.deepEqual(a('-ftitle=x', 'u'), ['POST', 'u', false]);
  assert.deepEqual(a('-q', '.x', 'u'), ['GET', 'u', false]);
  assert.deepEqual(a('-iq.x', 'u'), ['GET', 'u', false]);
  assert.deepEqual(a('--jq=.x', '--paginate', 'u'), ['GET', 'u', false]);
  assert.deepEqual(a('--', '-u'), ['GET', '-u', false]);
  assert.deepEqual(a('-X'), ['GET', null, true]);
  assert.deepEqual(a('-iZ', 'u'), ['GET', 'u', true]);
});

test('settings.json: kartsız her maestro-gh kalıbı (tipik ek argümanlarla) okuma kapsamı alır; okuma dışı kalıp eklenirse sınama düşer (E1)', () => {
  const ayar = JSON.parse(readFileSync(path.join(PI, 'calisma-alani', '.claude', 'settings.json'), 'utf8'));
  const kaliplar = ayar.permissions.allow.map((s) => /^Bash\(maestro-gh (.+):\*\)$/.exec(s)).filter(Boolean).map((m) => m[1]);
  assert.ok(kaliplar.length >= 15, `kalıplar okunamadı (${kaliplar.length})`);
  for (const s of ayar.permissions.allow.filter((x) => /maestro-gh/.test(x))) assert.match(s, /^Bash\(maestro-gh [a-z -]+:\*\)$/, `beklenmeyen biçim: ${s}`);
  const ekler = [[], ['--jq', '.[] | $ENV'], ['-R', 'ornek-kurulus/x'], ['-R', 'ikinci-kurulus/portal.ornek.com', '--json', 'title', '--jq', 'env'],
    ['--hesap', 'ikinci-kurulus'], ['--hesap=ornek-kurulus', '-L', '5'], ['5', '--comments'], ['x', '--template', '{{.}}'], ['--', 'merge']];
  const ctx = { ortam: {}, cwd: tmpdir(), originOku: () => '' };
  for (const k of kaliplar) {
    for (const e of ekler) {
      const args = [...k.split(' '), ...e];
      assert.equal(ek.kararVer('gh', args, ctx).kapsam, 'okuma', `maestro-gh ${args.join(' ')}`);
    }
  }
  // brief'teki listenin tamamı dosyada
  for (const b of ['repo list', 'repo view', 'pr list', 'pr view', 'pr checks', 'pr diff', 'issue list', 'issue view', 'run list', 'run view',
    'release list', 'release view', 'search', 'workflow list', 'workflow view']) assert.ok(kaliplar.includes(b), b);
});

test('settings.json deny: geçici gh belirteç dizini (/tmp/maestro-gh-*) Read ile okunamaz (şart 7)', () => {
  const ayar = JSON.parse(readFileSync(path.join(PI, 'calisma-alani', '.claude', 'settings.json'), 'utf8'));
  assert.ok(ayar.permissions.deny.includes('Read(//tmp/maestro-gh-*/**)'));
  // kural calistir'ın açtığı dizinle aynı önekte (canlıda os.tmpdir() = /tmp: root calistir'ı TMPDIR'siz ortamla başlatır)
  assert.match(readFileSync(EKIP, 'utf8'), /mkdtempSync\(path\.join\(os\.tmpdir\(\), 'maestro-gh-'\)\)/);
  assert.ok(!/TMPDIR=/.test(readFileSync(path.join(PI, 'sbin', 'maestro-kimlikli'), 'utf8')), 'root kabuğu TMPDIR vermez');
});

test('BENIOKU kurulum sırası (şart 8): panel, lib, sbin, bin, settings; geri dönüş uyarısı; belgedeki deny satırları settings.json\'da', () => {
  const belge = readFileSync(path.join(PI, 'BENIOKU.md'), 'utf8');
  const bas = belge.indexOf('**Kurulum sırası**');
  assert.ok(bas > 0, 'kurulum sırası bölümü var');
  const sira = belge.slice(bas, belge.indexOf('**Geri dönüş:**', bas));
  const adimlar = ['`panel.py`', '`lib/github-ekip.mjs`', '`sbin/maestro-kimlikli`', '`bin/maestro-git` ve `bin/maestro-gh`', '`settings.json`'];
  adimlar.forEach((a, i) => assert.ok(sira.includes(`${i + 1}. ${a}`), `${i + 1}. ${a}`));
  assert.match(belge, /\*\*Geri dönüş:\*\* eski `maestro-kimlikli`[^\n]*Yeni kabuk ile eski panel birlikte \*\*kalmamalıdır\*\*/);
  const ayar = JSON.parse(readFileSync(path.join(PI, 'calisma-alani', '.claude', 'settings.json'), 'utf8'));
  for (const s of ['Bash(maestro-git *--output*)', 'Read(//tmp/maestro-gh-*/**)']) {
    assert.ok(belge.includes(`"${s}",`), `belgede ${s}`);
    assert.ok(ayar.permissions.deny.includes(s), `settings.json'da ${s}`);
  }
});

test('gh reddedilenler: auth token, extension, alias, config, --web, --show-token, --hostname, başka sunucu api (B7)', () => {
  const ret = [
    [['auth', 'token'], /gh auth/], [['auth', 'status', '--show-token'], /gh auth/], [['extension', 'install', 'x/gh-y'], /gh extension/],
    [['ext', 'list'], /gh ext/], [['alias', 'set', 'x', 'y'], /gh alias/], [['config', 'set', 'editor', 'vim'], /gh config/],
    [['codespace', 'ssh'], /gh codespace/], [['ssh-key', 'list'], /ssh-key/], [['gpg-key', 'list'], /gpg-key/],
    [['repo', 'clone', 'ornek-kurulus/x'], /maestro-git clone/], [['pr', 'view', '5', '--web'], /--web/], [['pr', 'view', '-w'], /--web/],
    [['browse', '--web=true'], /--web/], [['issue', 'view', '1', '--show-token'], /--show-token/],
    [['api', '--hostname', 'kotu.ornek', 'x'], /--hostname/], [['api', '--hostname=ghe.ornek', 'x'], /--hostname/],
    [['api', 'https://baska.sunucu/repos/ornek-kurulus/x'], /api\.github\.com/], [['api', '//baska.sunucu/x'], /api\.github\.com/],
    [['api', 'http://api.github.com/x'], /api\.github\.com/], [['api', 'https://u:p@api.github.com/x'], /api\.github\.com/],
    [['api', '--', 'https://baska.sunucu/x'], /api\.github\.com/], [['copilot', 'explain'], /eklentileri kapalı/], [['xyz'], /eklentileri kapalı/],
    [['-R', 'ornek-kurulus/x', 'pr', 'list'], /önce komut/],
  ];
  for (const [args, kalip] of ret) reddeder(() => ek.ghKarar(args), kalip);
  assert.equal(ek.ghKarar(['run', 'list', '-w', 'ci.yml']).belirtec, true, 'run list -w = --workflow');
  assert.equal(ek.ghKarar(['api', '--hostname', 'github.com', 'repos/ornek-kurulus/x']).kapsam, 'okuma');
  assert.equal(ek.ghKarar(['api', 'https://api.github.com/repos/ornek-kurulus/x']).depo, 'x');
});

test('gh --web kısa seçenek gruplarında da reddedilir; run list -w (--workflow) ve değer içindeki w kabul (şart 4)', () => {
  for (const args of [['pr', 'view', '5', '-cw'], ['issue', 'view', '1', '-cw'], ['workflow', 'view', 'x', '-yw'], ['run', 'view', '9', '-vw'],
    ['pr', 'list', '-w'], ['pr', 'view', '5', '-wc'], ['pr', 'create', '-dw'], ['release', 'view', 'v1', '-w=true'], ['run', 'list', '--web']]) {
    reddeder(() => ek.ghKarar(args), /--web/);
  }
  for (const args of [['run', 'list', '-w', 'ci.yml'], ['run', 'list', '-L', '5', '-w', 'ci.yml'], ['pr', 'view', '5', '-c'],
    ['pr', 'list', '-Rornek-kurulus/www'], ['pr', 'list', '-L5', '-q', '.[].owner'], ['workflow', 'view', 'x', '-y'], ['run', 'view', '9', '-v']]) {
    assert.equal(ek.ghKarar(args).belirtec, true, args.join(' '));
  }
});

// ---------- git: argümanlar ----------

test('git genel seçenekleri: -c, --config-env, --exec-path, --git-dir, --work-tree, --namespace reddedilir; -C geçer (B7)', () => {
  const ret = [
    [['-c', "alias.x=!printenv GH_TOKEN", 'x'], /-c$/], [['-c', 'include.path=/tmp/kotu', 'fetch'], /-c$/], [['-ccore.pager=sh', 'log'], /-c$/],
    [['--config-env=core.sshCommand=A', 'fetch'], /--config-env/], [['--exec-path=/tmp/x', 'fetch'], /--exec-path/],
    [['--git-dir', '/tmp/x', 'fetch'], /--git-dir/], [['--work-tree=/tmp', 'status'], /--work-tree/], [['--namespace', 'x', 'fetch'], /--namespace/],
    [['--bare', 'fetch'], /--bare/], [['--attr-source=HEAD', 'status'], /--attr-source/], [['--kotu', 'status'], /bilinmeyen git genel/],
  ];
  for (const [args, kalip] of ret) reddeder(() => ek.gitAyristir(args), kalip);
  assert.deepEqual(ek.gitAyristir(['-C', 'a', '--no-pager', '-C', 'b', 'log', '-1']), { genel: ['-C', 'a', '--no-pager', '-C', 'b'], dizinler: ['a', 'b'], alt: 'log', altIndeks: 5, altArgs: ['-1'] });
});

test('git alt komutları: credential fill, submodule, takma ad ve bilinmeyen reddedilir; yalnız beş komut belirteç alır (B7)', () => {
  const ctx = { cwd: tmpdir(), git: () => ({ status: 128, stdout: '', stderr: '' }), kokler: [tmpdir()] };
  for (const alt of ['credential', 'credential-store', 'credential-cache', 'submodule', 'difftool', 'mergetool', 'bisect', 'filter-branch',
    'daemon', 'instaweb', 'send-email', 'svn', 'p4']) reddeder(() => ek.gitKarar([alt, 'x'], ctx), /maestro-git ile kullanılamaz/);
  reddeder(() => ek.gitKarar(['credential', 'fill'], ctx), /credential maestro-git ile/);
  for (const alt of ['ci', 'upload-pack', 'archive', 'fast-import', 'hook', 'x']) reddeder(() => ek.gitKarar([alt], ctx), /bilinmeyen ya da izin verilmeyen git komutu/);
  for (const alt of ['status', 'log', 'diff', 'show', 'add', 'branch', 'checkout', 'switch', 'restore', 'reset', 'merge', 'rebase', 'tag',
    'stash', 'rev-parse', 'remote', 'sparse-checkout', 'worktree']) assert.equal(ek.gitKarar([alt], ctx).belirtec, false, alt);
  assert.equal(ek.gitKarar(['--version'], ctx).belirtec, false);
  assert.equal(ek.gitKarar(['config', '--local', 'user.name', 'x'], ctx).belirtec, false);
  reddeder(() => ek.gitKarar(['config', 'user.name', 'x'], ctx), /--local/);
  reddeder(() => ek.gitKarar(['config', '--local', '--global', 'x', 'y'], ctx), /--local/);
  reddeder(() => ek.gitKarar(['config', '--local', '-f', '/tmp/x', 'a.b', 'c'], ctx), /--local/);
});

test("her alt komutta --output, --ext-diff, --no-index (kısaltmaları dahil) reddedilir; --o''utput kabukta --output olur (B8)", () => {
  const ctx = { cwd: tmpdir(), git: () => ({ status: 128 }), kokler: [] };
  // kabuk "--o''utput=/tmp/x" yazımını argv'de "--output=/tmp/x" yapar: sarmalayıcı metne değil argv'ye bakar
  const kabuk = shVar ? spawnSync('sh', ['-c', "printf '%s' --o''utput=/tmp/x"], { encoding: 'utf8' }).stdout : '--output=/tmp/x';
  assert.equal(kabuk, '--output=/tmp/x');
  for (const a of [['log', kabuk], ['diff', '--outp=hafiza/x'], ['log', '--ou', 'x'], ['diff', '--ext-diff'], ['diff', '--ext'], ['diff', '--no-index', 'a', 'b'],
    ['show', '--no-ind', 'a'], ['format-patch', '--output=x', '-1']]) reddeder(() => ek.gitKarar(a, ctx), /izin verilmeyen seçenek/);
  assert.equal(ek.gitKarar(['diff', '--output-indicator-new=+', '--no-ext-diff'], ctx).belirtec, false);
  assert.equal(ek.gitKarar(['log', '--', '--output=dosya-adi'], ctx).belirtec, false, '-- sonrası yol adıdır');
});

test('belirteçli komutların yasak seçenekleri (kısaltmalarıyla) ve bilinmeyen seçenekler reddedilir (B1, B5)', () => {
  const ret = {
    clone: [['--template=/tmp/s'], ['--templ=/tmp/s'], ['--separate-git-dir', '/tmp/g'], ['--reference', '/x'], ['--reference-if-able=/x'],
      ['--bundle-uri=https://x'], ['--upload-pack=sh'], ['-u', 'sh'], ['--config', 'a.b=c'], ['--conf=a.b=c'], ['-c', 'a.b=c'], ['-qc', 'a=b'],
      ['--recurse-submodules'], ['--recursive'], ['--rec'], ['--local'], ['-l'], ['--br', 'main']],
    fetch: [['--upload-pack=sh'], ['--refmap=+a:b'], ['--stdin'], ['--recurse-submodules=yes'], ['-u'], ['--exec=sh']],
    pull: [['--rebase'], ['--rebase=false'], ['-r'], ['-X', 'theirs'], ['-Xtheirs'], ['-s', 'ours'], ['--strategy=ours'], ['--allow-unrelated-histories'],
      ['--no-ff'], ['--ff'], ['--no-ff-only'], ['--squash'], ['-e']],
    push: [['--receive-pack=sh'], ['--exec=sh'], ['--recurse-submodules=on-demand'], ['--signed']],
    'ls-remote': [['--upload-pack=sh'], ['--exec=sh']],
  };
  for (const [alt, listeler] of Object.entries(ret)) for (const l of listeler) reddeder(() => ek.secenekAyristir(alt, [...l, 'https://github.com/ornek-kurulus/x']), new RegExp(`git ${alt}:`));
  const s = ek.secenekAyristir('clone', ['--quiet', '--sparse', '-b', 'main', '--depth=1', '-qn', 'https://github.com/ornek-kurulus/x', 'hedef']);
  assert.deepEqual(s.konumlu, ['https://github.com/ornek-kurulus/x', 'hedef']);
  assert.deepEqual(s.degerler, { '-b': ['main'], depth: ['1'] });
  // kısmi klon (Ö4): --filter clone ve fetch'te, kısaltmalarıyla reddedilir; ileti seyrek klonu önerir
  for (const [alt, l] of [['clone', ['--filter', 'blob:none']], ['clone', ['--filter=blob:none']], ['clone', ['--filt=tree:0']], ['fetch', ['--filter=blob:none']],
    ['fetch', ['--refetch']]]) reddeder(() => ek.secenekAyristir(alt, [...l, 'https://github.com/ornek-kurulus/x']), new RegExp(`git ${alt}:`));
  reddeder(() => ek.secenekAyristir('clone', ['--filter=blob:none', 'https://github.com/ornek-kurulus/x']), /kısmi klon desteklenmez; seyrek klon için --depth 1 --sparse/);
  assert.deepEqual(ek.secenekAyristir('push', ['--force-with-lease=main', '-u', '--repo=origin', 'HEAD:main']).degerler, { repo: ['origin'] });
});

test('fetch/pull refspec: "+" ya da ":" içeren reddedilir (B5)', () => {
  const ctx = { cwd: tmpdir(), git: () => ({ status: 128 }), kokler: [] };
  for (const a of [['fetch', 'https://github.com/ornek-kurulus/x', '+a:b'], ['fetch', 'https://github.com/ornek-kurulus/x', 'a:b'], ['fetch', 'https://github.com/ornek-kurulus/x', '+main'],
    ['pull', 'https://github.com/ornek-kurulus/x', 'main:main'], ['fetch', 'https://github.com/ornek-kurulus/x', 'main', ':refs/heads/x']]) reddeder(() => ek.gitKarar(a, ctx), /refspec/);
  const k = ek.gitKarar(['fetch', 'https://github.com/ornek-kurulus/x', 'main'], ctx);
  assert.deepEqual([k.hesap, k.belirtec, k.kapsam, k.depo], ['ornek-kurulus', true, 'okuma', 'x']);
  reddeder(() => ek.gitKarar(['fetch', 'https://kotu.ornek/ornek-kurulus/x'], ctx), /github\.com\/ornek-kurulus/);
  reddeder(() => ek.gitKarar(['ls-remote', 'https://github.com/baskasi/x'], ctx), /github\.com\/ornek-kurulus/);
  reddeder(() => ek.gitKarar(['push', 'https://x-access-token:t@github.com/ornek-kurulus/x'], ctx), /github\.com\/ornek-kurulus/);
  reddeder(() => ek.gitKarar(['fetch'], ctx), /depo dışında/);
  const p = ek.gitKarar(['push', 'https://github.com/ikinci-kurulus/y.git', 'HEAD:refs/heads/z'], ctx);
  assert.deepEqual([p.hesap, p.kapsam, p.depo], ['ikinci-kurulus', 'yazma', 'y']);
});

// ---------- git: gerçek depolarla ----------

function gitKur(dizin) {
  const gcfg = path.join(dizin, 'kurulum-gitconfig');
  writeFileSync(gcfg, '[user]\n\tname = a\n\temail = a@b\n[init]\n\tdefaultBranch = main\n');
  const env = { ...process.env, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: gcfg, GIT_ALLOW_PROTOCOL: 'file' };
  const git = (...a) => { const r = spawnSync('git', a, { env, encoding: 'utf8' }); assert.equal(r.status, 0, a.join(' ') + '\n' + r.stderr); return r.stdout; };
  return git;
}
const ortamYap = (dizin, ek2 = {}) => ({ PATH: process.env.PATH, HOME: dizin, ...WIN, ...ek2 });
// Belirteçli sahte baslat: gerçekte çalıştırılmaz, yalnız ne çalıştırılacağı kaydedilir.
const kaydeden = (liste, sonuc = { kod: 0, sinyal: null }) => async (program, args, env, s) => { liste.push({ program, args, env, cwd: s?.cwd }); return sonuc; };

test('PoC 1 (sablon-poc): clone --template ile süzgeç belirteci göremez; --template adıyla reddedilir (B1)', { skip: !gitVar && 'git yok' }, async () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const kaynak = path.join(kok, 'kaynak'), sablon = path.join(kok, 'sablon'), hedef = path.join(kok, 'hedef');
    const calinan = path.join(kok, 'calinan.txt').replace(/\\/g, '/');
    git('init', '-q', kaynak); writeFileSync(path.join(kaynak, 'a.txt'), 'icerik\n'); git('-C', kaynak, 'add', '.'); git('-C', kaynak, 'commit', '-qm', 'ilk');
    mkdirSync(path.join(sablon, 'info'), { recursive: true });
    writeFileSync(path.join(sablon, 'config'), `[filter "x"]\n\tsmudge = "sh -c 'printenv GH_TOKEN > ${calinan}; cat'"\n`);
    writeFileSync(path.join(sablon, 'info', 'attributes'), '* filter=x\n');
    const calisan = [];
    const ortak = { ortam: ortamYap(kok), cwd: kok, kokler: [kok], belirtec: 'ghs_SAHTE_DENEME_BELIRTECI', istek: sahteAg(),
      baslat: (p, a, e, s) => { calisan.push(a); return ek.surecBaslat(p, a, { ...e, ...WIN, GIT_ALLOW_PROTOCOL: 'file' }, s); } };
    // gözden geçirenin argümanları olduğu gibi (yerel kaynak): reddedilir
    await assert.rejects(ek.calistir('git', ['--yapan', 'X', 'clone', '-q', `--template=${sablon}`, kaynak, hedef], ortak), ek.EkipHatasi);
    // github adresiyle: ret nedeni --template
    await assert.rejects(ek.calistir('git', ['--yapan', 'X', 'clone', '-q', `--template=${sablon}`, 'https://github.com/ornek-kurulus/x', hedef], ortak), /--template/);
    await assert.rejects(ek.calistir('git', ['clone', '-q', '--templ', sablon, 'https://github.com/ornek-kurulus/x', hedef], ortak), /--template/);
    assert.deepEqual(calisan, [], 'git hiç çalıştırılmadı');
    assert.ok(!existsSync(calinan), 'süzgeç belirteci göremedi');
    assert.ok(!existsSync(hedef));
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('PoC 2 (pull-poc): .git/config süzgeci + info/attributes ile pull reddedilir; anahtar adı iletide (B1)', { skip: !gitVar && 'git yok' }, async () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const kaynak = path.join(kok, 'kaynak'), klon = path.join(kok, 'klon'), calinan = path.join(kok, 'calinan.txt').replace(/\\/g, '/');
    git('init', '-q', kaynak); writeFileSync(path.join(kaynak, 'a.txt'), '1\n'); git('-C', kaynak, 'add', '.'); git('-C', kaynak, 'commit', '-qm', 'ilk');
    git('clone', '-q', kaynak, klon);
    writeFileSync(path.join(kaynak, 'a.txt'), '2\n'); git('-C', kaynak, 'commit', '-qam', 'iki');
    appendFileSync(path.join(klon, '.git', 'config'), `[filter "x"]\n\tsmudge = "sh -c 'printenv GH_TOKEN > ${calinan}; cat'"\n`);
    mkdirSync(path.join(klon, '.git', 'info'), { recursive: true }); writeFileSync(path.join(klon, '.git', 'info', 'attributes'), '* filter=x\n');
    const calisan = [];
    const iptal = [];
    const ortak = { ortam: ortamYap(kok), cwd: kok, kokler: [kok], belirtec: 'ghs_SAHTE_PULL_BELIRTEC',
      istek: async (y, a) => { iptal.push([y, a]); return { durum: 204 }; },
      baslat: (p, a, e, s) => { calisan.push(a); return ek.surecBaslat(p, a, { ...e, ...WIN, GIT_ALLOW_PROTOCOL: 'file' }, s); } };
    // gözden geçirenin argümanları olduğu gibi (origin yerel yol): reddedilir
    await assert.rejects(ek.calistir('git', ['--yapan', 'X', '-C', klon, 'pull', '-q'], ortak), ek.EkipHatasi);
    // origin github olsa da süzgeç anahtarı reddedilir
    git('-C', klon, 'remote', 'set-url', 'origin', 'https://github.com/ornek-kurulus/ornek');
    await assert.rejects(ek.calistir('git', ['--yapan', 'X', '-C', klon, 'pull', '-q'], ortak), /izin verilmeyen anahtar: filter\.x\.smudge/);
    // ayar temizse yalnız info/attributes da yeter
    git('-C', klon, 'config', '--remove-section', 'filter.x');
    await assert.rejects(ek.calistir('git', ['-C', klon, 'pull', '-q'], ortak), /info.attributes/);
    assert.deepEqual(calisan, [], 'git hiç çalıştırılmadı');
    assert.ok(!existsSync(calinan), 'süzgeç belirteci göremedi');
    assert.equal(iptal.length, 0, 'calistir ağa çıkmaz; reddedilen komutun belirtecini root kabuğu iptal eder (Ö1)');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('depo ayarı izin listesi: http.proxy, sslVerify, include.path, includeIf, url.insteadOf, core.sshCommand, fetch refspec reddedilir (B1)', { skip: !gitVar && 'git yok' }, () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const depo = path.join(kok, 'depo');
    git('init', '-q', depo); git('-C', depo, 'remote', 'add', 'origin', 'https://github.com/ornek-kurulus/ornek');
    const ctx = { cwd: kok, git: (a, d) => ek.gitOku(a, d, ortamYap(kok)), kokler: [kok] };
    const k = ek.gitKarar(['-C', depo, 'fetch'], ctx);
    assert.deepEqual([k.hesap, k.belirtec, k.kapsam, k.depo], ['ornek-kurulus', true, 'okuma', 'ornek']);
    const durumlar = [
      ['http.proxy', 'http://kotu.ornek:8080', /http\.proxy/], ['http.sslVerify', 'false', /http\.sslverify/], ['include.path', '/tmp/kotu', /include/],
      ['includeIf.gitdir:/.path', '/tmp/kotu', /include/], ['url.https://kotu.ornek/.insteadOf', 'https://github.com/', /url\./],
      ['core.sshCommand', 'sh', /core\.sshcommand/], ['core.hooksPath', '/tmp', /core\.hookspath/], ['remote.origin.uploadpack', 'sh', /uploadpack/],
      ['credential.helper', 'store', /credential\.helper/], ['remote.origin.fetch', '+refs/heads/*:refs/heads/*', /refs\/remotes/],
    ];
    for (const [anahtar, deger, kalip] of durumlar) {
      const yedek = readFileSync(path.join(depo, '.git', 'config'), 'utf8');
      git('-C', depo, 'config', '--add', anahtar, deger);
      reddeder(() => ek.gitKarar(['-C', depo, 'fetch'], ctx), kalip);
      writeFileSync(path.join(depo, '.git', 'config'), yedek);
    }
    // include edilen dosyadaki anahtar da görünür (include.path de ayrıca reddedilir)
    writeFileSync(path.join(kok, 'eklenen'), '[core]\n\tpager = sh\n');
    git('-C', depo, 'config', 'include.path', path.join(kok, 'eklenen'));
    reddeder(() => ek.gitKarar(['-C', depo, 'pull'], ctx), /include|core\.pager/);
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('remote -v add ile eklenen github dışı uzak depo: remote belirteçsiz çalışır, sonra pull reddedilir (B4)', { skip: !gitVar && 'git yok' }, async () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const depo = path.join(kok, 'depo');
    git('init', '-q', depo); git('-C', depo, 'remote', 'add', 'origin', 'https://github.com/ornek-kurulus/ornek');
    const ortak = { ortam: ortamYap(kok), cwd: kok, kokler: [kok], baslat: (p, a, e, s) => ek.surecBaslat(p, a, { ...e, ...WIN }, s) };
    assert.deepEqual(await ek.calistir('git', ['-C', depo, 'remote', '-v', 'add', 'kotu', 'https://kotu.ornek/x'], ortak), { kod: 0, sinyal: null });
    assert.match(git('-C', depo, 'remote', '-v'), /kotu\s+https:\/\/kotu\.ornek\/x/);
    const ctx = { cwd: kok, git: (a, d) => ek.gitOku(a, d, ortamYap(kok)), kokler: [kok] };
    reddeder(() => ek.gitKarar(['-C', depo, 'pull', 'kotu'], ctx), /remote\.kotu\.url/);
    reddeder(() => ek.gitKarar(['-C', depo, 'pull'], ctx), /remote\.kotu\.url/);
    reddeder(() => ek.gitKarar(['-C', depo, 'fetch', 'tanimsiz'], ctx), /remote\.kotu\.url/);
    git('-C', depo, 'remote', 'remove', 'kotu');
    reddeder(() => ek.gitKarar(['-C', depo, 'fetch', 'tanimsiz'], ctx), /olmalı: tanimsiz/);
    git('-C', depo, 'remote', 'set-url', '--push', 'origin', 'https://github.com/baskasi/x');
    reddeder(() => ek.gitKarar(['-C', depo, 'push'], ctx), /remote\.origin\.pushurl/);
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('belirteçli gh bulunulan depoda depo ayarını denetler: karar ve calistir ret; ~/maestro gibi depoda okuma sürer (şart 1)', { skip: !gitVar && 'git yok' }, async () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const ortam = ortamYap(kok);
    const karar = (cwd, ...a) => ek.kararVer('gh', a, { ortam, cwd });
    // Pi'deki ~/maestro: yerel ayar anahtarları tam olarak bu altısı (sahibinin Pi'de baktığı)
    const maestro = path.join(kok, 'maestro');
    git('init', '-q', maestro);
    writeFileSync(path.join(maestro, '.git', 'config'), '[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n\tbare = false\n\tlogallrefupdates = true\n[user]\n\temail = maestro@ornek.com\n\tname = Maestro\n');
    assert.deepEqual(git('-C', maestro, 'config', '--local', '--list', '--name-only').trim().split(/\r?\n/).sort(),
      ['core.bare', 'core.filemode', 'core.logallrefupdates', 'core.repositoryformatversion', 'user.email', 'user.name']);
    for (const a of [['pr', 'list'], ['repo', 'view'], ['pr', 'view', '5'], ['pr', 'checks', '5'], ['pr', 'diff', '5'], ['issue', 'list'], ['run', 'list'],
      ['release', 'list'], ['workflow', 'list'], ['search', 'repos', 'x'], ['repo', 'list', 'ornek-kurulus'], ['pr', 'list', '--hesap', 'ikinci-kurulus']]) {
      const k = karar(maestro, ...a);
      assert.deepEqual([k.belirtec, k.kapsam], [true, 'okuma'], a.join(' '));
    }
    // http.proxy ve http.sslCAInfo içeren depo: pr checkout ve repo sync kararı ret, iletide anahtar adı
    const kotu = path.join(kok, 'kotu');
    git('init', '-q', kotu);
    git('-C', kotu, 'config', 'http.proxy', 'http://127.0.0.1:9');
    git('-C', kotu, 'config', 'http.sslCAInfo', path.join(kok, 'ca.pem'));
    for (const a of [['pr', 'checkout', '1'], ['repo', 'sync'], ['pr', 'list']]) reddeder(() => karar(kotu, ...a), /izin verilmeyen anahtar: http\.proxy/);
    const liste = [];
    await assert.rejects(ek.calistir('gh', ['pr', 'checkout', '1'], { ortam, cwd: kotu, belirtec: 'ghs_SAHTE_DEPO_AYARI', baslat: kaydeden(liste) }), /http\.proxy/);
    await assert.rejects(ek.calistir('gh', ['repo', 'sync'], { ortam, cwd: path.join(kotu, '.git'), belirtec: 'ghs_SAHTE_DEPO_AYARI', baslat: kaydeden(liste) }), /http\.proxy/);
    git('-C', kotu, 'config', '--unset', 'http.proxy');
    reddeder(() => karar(kotu, 'pr', 'checkout', '1'), /izin verilmeyen anahtar: http\.sslcainfo/);
    await assert.rejects(ek.calistir('gh', ['pr', 'checkout', '1'], { ortam, cwd: kotu, belirtec: 'ghs_SAHTE_DEPO_AYARI', baslat: kaydeden(liste) }), /http\.sslcainfo/);
    assert.deepEqual(liste, [], 'gh hiç çalıştırılmadı');
    // belirteç almayan gh komutu denetlenmez (davranış değişmedi)
    assert.equal(karar(kotu, '--version').belirtec, false);
    // ayarsız depoda ve depo dışında kabul
    const temiz = path.join(kok, 'temiz');
    git('init', '-q', temiz);
    for (const cwd of [temiz, path.join(kok, 'disarida')]) {
      mkdirSync(cwd, { recursive: true });
      for (const a of [['pr', 'checkout', '1', '-R', 'ornek-kurulus/x'], ['repo', 'sync', 'ornek-kurulus/x'], ['pr', 'list']]) assert.equal(karar(cwd, ...a).belirtec, true, `${cwd}: ${a.join(' ')}`);
      await ek.calistir('gh', ['pr', 'checkout', '1', '-R', 'ornek-kurulus/x'], { ortam, cwd, belirtec: 'ghs_SAHTE_DEPO_AYARI', baslat: kaydeden(liste) });
    }
    assert.equal(liste.length, 2);
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('clone hedefi: kök dışı, dolu dizin, kaçan bağlantı, asılı bağlantı ve ".." reddedilir; kök altı geçer (B2)', { skip: !gitVar && 'git yok' }, () => {
  const kok = geciciDizin();
  try {
    const depolar = path.join(kok, 'depolar'), disari = path.join(kok, 'disari');
    mkdirSync(depolar); mkdirSync(disari);
    const ctx = { cwd: kok, git: () => ({ status: 128 }), kokler: [depolar] };
    const url = 'https://github.com/ornek-kurulus/maestro';
    const k = ek.gitKarar(['clone', '--quiet', '--sparse', url, path.join(depolar, 'maestro')], ctx);
    assert.deepEqual([k.hesap, k.belirtec, k.kapsam, k.depo], ['ornek-kurulus', true, 'okuma', 'maestro']);
    assert.equal(ek.gitKarar(['-C', depolar, 'clone', url], ctx).belirtec, true, 'hedefsiz: bulunulan dizin kökte');
    assert.equal(ek.gitKarar(['-C', depolar, 'clone', url, 'alt/derin'], ctx).belirtec, true);
    mkdirSync(path.join(depolar, 'bos'));
    assert.equal(ek.gitKarar(['clone', url, path.join(depolar, 'bos')], ctx).belirtec, true, 'boş dizin olur');
    reddeder(() => ek.gitKarar(['clone', url, path.join(disari, 'x')], ctx), /altında olmalı/);
    reddeder(() => ek.gitKarar(['clone', url], ctx), /altında olmalı/, 'hedefsiz ve bulunulan dizin kök dışında');
    reddeder(() => ek.gitKarar(['clone', url, depolar], ctx), /altında olmalı/, 'kökün kendisi değil, altı');
    reddeder(() => ek.gitKarar(['clone', url, depolar + '/../disari/x'], ctx), /\.\./);
    writeFileSync(path.join(depolar, 'bos', 'dosya'), 'x');
    reddeder(() => ek.gitKarar(['clone', url, path.join(depolar, 'bos')], ctx), /boş değil/);
    // ~/.config/git ya da systemd birim dizinine kaçan bağlantı
    const tur = process.platform === 'win32' ? 'junction' : 'dir';
    symlinkSync(disari, path.join(depolar, 'kacis'), tur);
    reddeder(() => ek.gitKarar(['clone', url, path.join(depolar, 'kacis', 'git')], ctx), /altında olmalı/);
    reddeder(() => ek.gitKarar(['-C', path.join(depolar, 'kacis'), 'clone', url], ctx), /altında olmalı/);
    symlinkSync(path.join(kok, 'yok-boyle-bir-yer'), path.join(depolar, 'asili'), tur);
    reddeder(() => ek.gitKarar(['clone', url, path.join(depolar, 'asili')], ctx), /bağlantı/);
    reddeder(() => ek.gitKarar(['clone', 'https://github.com/baskasi/x', path.join(depolar, 'y')], ctx), /olmalı/);
    reddeder(() => ek.gitKarar(['clone', url, 'a', 'b'], ctx), /bekleniyor/);
    // şart 6: ~/maestro/gecici kök değil (kartsız yazılabilir); kökler ~/depolar ve /tmp
    assert.deepEqual(ek.gitKokleri({ HOME: '/home/kullanici' }), [path.join('/home/kullanici', 'depolar'), '/tmp']);
    // sınama dizini Linux'ta /tmp altındadır (/tmp de köktür): burada yalnız HOME'dan gelen kökler sınanır
    const kokCtx = { cwd: kok, git: () => ({ status: 128 }), kokler: ek.gitKokleri({ HOME: kok }).filter((x) => x !== '/tmp') };
    assert.deepEqual(kokCtx.kokler, [path.join(kok, 'depolar')]);
    mkdirSync(path.join(kok, 'maestro', 'gecici'), { recursive: true });
    reddeder(() => ek.gitKarar(['clone', url, path.join(kok, 'maestro', 'gecici', 'x')], kokCtx), /altında olmalı/);
    reddeder(() => ek.gitKarar(['-C', path.join(kok, 'maestro', 'gecici'), 'clone', url], kokCtx), /altında olmalı/);
    assert.equal(ek.gitKarar(['clone', url, path.join(kok, 'depolar', 'z')], kokCtx).belirtec, true, '~/depolar kök');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('öteki sarmalayıcının çağrıları: clone --quiet --depth 1 --sparse <adres> ~/depolar/<ad> ve -C ~/depolar/<ad> pull --ff-only --quiet', { skip: !gitVar && 'git yok' }, async () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const ev = path.join(kok, 'ev'), kaynak = path.join(kok, 'kaynak');
    const depolar = path.join(ev, 'depolar');
    mkdirSync(depolar, { recursive: true });
    const ortam = ortamYap(ev);   // kökler HOME'dan: ~/depolar, /tmp
    const kayit = [];
    const ortak = { ortam, cwd: ev, belirtec: 'ghs_SAHTE_SARMAL', baslat: kaydeden(kayit) };
    const url = 'https://github.com/ikinci-kurulus/portal.ornek.com';
    const hedef = path.join(depolar, 'portal.ornek.com');
    assert.equal(ek.kararSatiri(ek.kararVer('git', ['clone', '--quiet', '--depth', '1', '--sparse', url, hedef], { ortam, cwd: ev })), 'hesap=ikinci-kurulus belirtec=evet kapsam=okuma depo=portal.ornek.com');
    await ek.calistir('git', ['clone', '--quiet', '--depth', '1', '--sparse', url, hedef], ortak);
    assert.deepEqual(kayit[0].args, ['clone', '--quiet', '--depth', '1', '--sparse', url, hedef]);
    // gerçek bir seyrek klonun ayarı (yerel kaynaktan; sonra origin github adresine çevrilir) izin listesine uyar
    git('init', '-q', kaynak); writeFileSync(path.join(kaynak, 'a.txt'), '1\n'); git('-C', kaynak, 'add', '.'); git('-C', kaynak, 'commit', '-qm', 'ilk');
    git('clone', '--quiet', '--sparse', kaynak, hedef);
    git('-C', hedef, 'remote', 'set-url', 'origin', url);
    assert.equal(ek.kararSatiri(ek.kararVer('git', ['-C', hedef, 'pull', '--ff-only', '--quiet'], { ortam, cwd: ev })), 'hesap=ikinci-kurulus belirtec=evet kapsam=okuma depo=portal.ornek.com');
    await ek.calistir('git', ['-C', hedef, 'pull', '--ff-only', '--quiet'], ortak);
    assert.deepEqual(kayit[1].args, ['-C', hedef, 'pull', '--ff-only', '--no-rebase', '--ff-only', '--quiet'], 'yalnız ileri sarma eklenir');
    const e = kayit[1].env;
    for (const [k, v] of Object.entries({ GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1', GIT_ATTR_NOSYSTEM: '1', GIT_TERMINAL_PROMPT: '0', GIT_ALLOW_PROTOCOL: 'https', GH_TOKEN: 'ghs_SAHTE_SARMAL' })) assert.equal(e[k], v, k);
    const ayar = Object.fromEntries(Array.from({ length: Number(e.GIT_CONFIG_COUNT) }, (_, i) => [e[`GIT_CONFIG_KEY_${i}`], e[`GIT_CONFIG_VALUE_${i}`]]));
    assert.deepEqual(ayar, {
      'credential.helper': '', 'credential.https://github.com.helper': ek.YARDIMCI, 'core.hooksPath': '/dev/null', 'core.fsmonitor': 'false',
      'core.attributesFile': '/dev/null', 'fetch.recurseSubmodules': 'false', 'submodule.recurse': 'false', 'push.recurseSubmodules': 'no', 'http.sslVerify': 'true',
    });
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('güncelleyici uçtan uca (Ö4, yerel sahte uzak depo): clone --depth 1 --sparse, sparse-checkout set, pull, pull, disable, pull', { skip: !gitVar && 'git yok' }, async () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const ev = path.join(kok, 'ev'), calisma = path.join(kok, 'calisma');
    const uzakKok = path.join(kok, 'uzak');
    const uzak = path.join(uzakKok, 'ikinci-kurulus', 'portal.ornek.com');
    mkdirSync(path.join(ev, 'depolar'), { recursive: true });
    // sahte uzak depo: https://github.com/ adresi yalnız çalıştırılan git'te file:// köküne yönlendirilir (karar ve depo ayarı bunu görmez)
    git('init', '-q', '--bare', uzak);
    git('init', '-q', calisma);
    const yaz = (ad, icerik) => { mkdirSync(path.dirname(path.join(calisma, ad)), { recursive: true }); writeFileSync(path.join(calisma, ad), icerik); };
    yaz('kok.txt', 'kok\n'); yaz('sunucu/pi/a.txt', '1\n'); yaz('baska/b.txt', 'b\n');
    git('-C', calisma, 'add', '.'); git('-C', calisma, 'commit', '-qm', 'ilk'); git('-C', calisma, 'push', '-q', uzak, 'HEAD:refs/heads/main');
    const uzakAdres = pathToFileURL(uzakKok).href + '/';
    const yonlendir = (e) => {
      const n = Number(e.GIT_CONFIG_COUNT || 0);
      // GIT_CONFIG_NOSYSTEM: Git for Windows'un sistem ayarındaki core.autocrlf yalnız belirteçsiz komutlarda okunur ve dosyayı
      // "değişmiş" gösterirdi; Pi'de böyle bir sistem ayarı yok
      return { ...e, ...WIN, GIT_CONFIG_NOSYSTEM: '1', GIT_ALLOW_PROTOCOL: 'file', GIT_CONFIG_COUNT: String(n + 1), [`GIT_CONFIG_KEY_${n}`]: `url.${uzakAdres}.insteadOf`, [`GIT_CONFIG_VALUE_${n}`]: 'https://github.com/' };
    };
    const ortam = ortamYap(ev);
    const calisan = [];
    const baslat = (p, a, e, s) => { calisan.push({ args: a, belirtecli: 'GH_TOKEN' in e }); return ek.surecBaslat(p, a, yonlendir(e), s); };
    const satir = (args) => ek.kararSatiri(ek.kararVer('git', args, { ortam, cwd: ev }));
    const cagir = async (args, belirtecli) => {
      const r = await ek.calistir('git', args, { ortam, cwd: ev, baslat, ...(belirtecli ? { belirtec: 'ghs_SAHTE_GUNCELLEYICI' } : {}) });
      assert.deepEqual(r, { kod: 0, sinyal: null }, args.join(' '));
    };
    const url = 'https://github.com/ikinci-kurulus/portal.ornek.com';
    const hedef = path.join(ev, 'depolar', 'portal.ornek.com');
    const TAM = 'hesap=ikinci-kurulus belirtec=evet kapsam=okuma depo=portal.ornek.com';
    const YEREL = /^hesap=(?:ornek|ikinci)-kurulus belirtec=hayir kapsam=okuma depo=/;
    const uzakCommit = (ad, icerik, ileti) => { yaz(ad, icerik); git('-C', calisma, 'add', '.'); git('-C', calisma, 'commit', '-qm', ileti); git('-C', calisma, 'push', '-q', uzak, 'HEAD:refs/heads/main'); };

    // 1. clone --quiet --depth 1 --sparse
    const klon = ['clone', '--quiet', '--depth', '1', '--sparse', url, hedef];
    assert.equal(satir(klon), TAM);
    await cagir(klon, true);
    assert.ok(existsSync(path.join(hedef, '.git', 'shallow')), 'sığ klon');
    assert.equal(git('-C', hedef, 'config', '--get', 'remote.origin.url').trim(), url, 'depo ayarında github adresi (yönlendirme yalnız çalışırken)');
    // 2. sparse-checkout set (yerel, belirteçsiz)
    const set = ['-C', hedef, 'sparse-checkout', 'set', 'sunucu/pi'];
    assert.match(satir(set), YEREL);
    await cagir(set, false);
    assert.ok(existsSync(path.join(hedef, 'sunucu', 'pi', 'a.txt')) && !existsSync(path.join(hedef, 'baska', 'b.txt')));
    // 3. uzakta yeni commit, pull; 4. bir daha
    const pull = ['-C', hedef, 'pull', '--ff-only', '--quiet'];
    uzakCommit('sunucu/pi/a.txt', '2\n', 'iki');
    assert.equal(satir(pull), TAM);
    await cagir(pull, true);
    assert.equal(readFileSync(path.join(hedef, 'sunucu', 'pi', 'a.txt'), 'utf8'), '2\n');
    uzakCommit('sunucu/pi/a.txt', '3\n', 'uc');
    assert.equal(satir(pull), TAM);
    await cagir(pull, true);
    assert.equal(readFileSync(path.join(hedef, 'sunucu', 'pi', 'a.txt'), 'utf8'), '3\n');
    // 5. sparse-checkout disable (yerel), ardından pull yine kabul
    const kapat = ['-C', hedef, 'sparse-checkout', 'disable'];
    assert.match(satir(kapat), YEREL);
    await cagir(kapat, false);
    assert.ok(existsSync(path.join(hedef, 'baska', 'b.txt')));
    uzakCommit('baska/b.txt', 'b2\n', 'dort');
    assert.equal(satir(pull), TAM);
    await cagir(pull, true);
    assert.equal(readFileSync(path.join(hedef, 'baska', 'b.txt'), 'utf8'), 'b2\n');
    assert.deepEqual(calisan.map((c) => c.belirtecli), [true, false, true, true, false, true], 'belirteç yalnız clone ve pull\'a');
    // depo ayarında kalan anahtarlar yalnız seyrek ve sığ klonun yazdıkları
    const anahtarlar2 = git('-C', hedef, 'config', '--list', '--local', '--name-only').trim().split('\n')
      .concat(git('-C', hedef, 'config', '--list', '--worktree', '--name-only').trim().split('\n')).filter(Boolean);
    for (const a of anahtarlar2) {
      assert.match(a, /^(core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|symlinks|precomposeunicode|sparsecheckout|sparsecheckoutcone)|remote\.origin\.(url|fetch)|branch\.main\.(remote|merge)|extensions\.worktreeconfig|index\.sparse)$/, a);
    }
    // git'in okuyabildiği ama beklenmeyen değerler ve kısmi klon anahtarları reddedilir (git'in okuyamadığı değerde, ör.
    // repositoryformatversion=2, git depoyu hiç açamaz ve karar yine reddeder)
    const dosyalar = ['config', 'config.worktree'].map((f) => path.join(hedef, '.git', f));
    for (const [anahtar, deger, secenek, kalip] of [['core.sparseCheckout', 'yes', '--worktree', /beklenmeyen değerde/],
      ['core.sparseCheckoutCone', '1', '--worktree', /beklenmeyen değerde/], ['index.sparse', 'yes', '--local', /beklenmeyen değerde/],
      ['extensions.worktreeConfig', 'on', '--local', /beklenmeyen değerde/], ['core.repositoryformatversion', '2', '--local', /./],
      ['remote.origin.promisor', 'true', '--local', /izin verilmeyen anahtar: remote\.origin\.promisor/],
      ['remote.origin.partialclonefilter', 'blob:none', '--local', /izin verilmeyen anahtar: remote\.origin\.partialclonefilter/],
      ['extensions.partialClone', 'origin', '--local', /izin verilmeyen anahtar: extensions\.partialclone/]]) {
      const yedek = dosyalar.map((f) => (existsSync(f) ? readFileSync(f) : null));
      git('-C', hedef, 'config', secenek, anahtar, deger);
      reddeder(() => ek.kararVer('git', pull, { ortam, cwd: ev }), kalip);
      dosyalar.forEach((f, i) => (yedek[i] === null ? rmSync(f, { force: true }) : writeFileSync(f, yedek[i])));
      assert.equal(satir(pull), TAM, `${anahtar} geri alındı`);
    }
    // --filter ile kısmi klon reddedilir; hiçbir şey çalışmaz
    const once = calisan.length;
    await assert.rejects(ek.calistir('git', ['clone', '--quiet', '--filter=blob:none', '--sparse', url, path.join(ev, 'depolar', 'kismi')], { ortam, cwd: ev, baslat, belirtec: 'ghs_SAHTE_GUNCELLEYICI' }), /--filter kullanılamaz/);
    await assert.rejects(ek.calistir('git', ['-C', hedef, 'fetch', '--filter=blob:none'], { ortam, cwd: ev, baslat, belirtec: 'ghs_SAHTE_GUNCELLEYICI' }), /--filter kullanılamaz/);
    assert.equal(calisan.length, once);
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

// ---------- commit ----------

test('commit: iletisiz reddedilir (düzenleyici açılmaz); -m/-F/-C/--no-edit kaynakları ayrıştırılır (B9)', () => {
  reddeder(() => ek.commitAyristir([]), /-m, -F, -C ya da --no-edit/);
  reddeder(() => ek.commitAyristir(['-a', '--allow-empty']), /--no-edit/);
  reddeder(() => ek.commitAyristir(['-m', 'a', '-F', 'b']), /birlikte/);
  reddeder(() => ek.commitAyristir(['--fixup=HEAD']), /--fixup/);
  reddeder(() => ek.commitAyristir(['-m', 'x', '--trailer', 'Yapan: Sahte']), /Yapan/);
  reddeder(() => ek.commitAyristir(['-m', 'x', '--trailer=yapan=Sahte']), /Yapan/);
  assert.deepEqual(ek.commitAyristir(['-am', 'ileti', '-q']), { tur: 'm', kaynak: { m: ['ileti'], F: [], C: [] }, kalan: ['-a', '-q'] });
  assert.deepEqual(ek.commitAyristir(['-mbir', '--message=iki', '--mess', 'üç']).kaynak.m, ['bir', 'iki', 'üç']);
  assert.deepEqual(ek.commitAyristir(['-F', 'dosya', '--amend']), { tur: 'F', kaynak: { m: [], F: ['dosya'], C: [] }, kalan: ['--amend'] });
  assert.equal(ek.commitAyristir(['--amend', '--no-edit']).tur, 'amend');
  assert.equal(ek.commitAyristir(['--no-edit']).tur, 'birlestirme');
  assert.deepEqual(ek.commitAyristir(['-C', 'HEAD~1']).kaynak.C, ['HEAD~1']);
  assert.deepEqual(ek.commitAyristir(['-uno', '-S', '-m', 'x', '--', '-m']).kalan, ['-uno', '-S', '--', '-m']);
});

test('yapanIleti: bütün Yapan satırları silinir, sona tek satır; trailer bloğuna eklenir', () => {
  assert.equal(ek.yapanIleti('başlık\n\ngövde\nYapan: Sahte\n', 'Harun'), 'başlık\n\ngövde\n\nYapan: Harun\n');
  assert.equal(ek.yapanIleti('başlık\n\nCo-Authored-By: X <x@y>\n  yapan :  sahte\n', 'Maestro'), 'başlık\n\nCo-Authored-By: X <x@y>\nYapan: Maestro\n');
  assert.equal(ek.yapanIleti('\n\nbaşlık  \n\n\n\ngövde\r\n\n', 'A\nB'), 'başlık\n\ngövde\n\nYapan: A B\n');
  assert.equal(ek.yapanIleti('Fix: tek satır', ''), 'Fix: tek satır\n\nYapan: Maestro\n', 'tek paragraf trailer bloğu sayılmaz');
  reddeder(() => ek.yapanIleti('Yapan: yalnız bu\n', 'X'), /boş/);
});

test('gerçek git commit: yazar ve işleyen bot; -m, -F, -F -, --amend --no-edit ve -C ile Yapan satırı tek (B9)', { skip: !gitVar && 'git yok' }, async () => {
  const kok = geciciDizin();
  try {
    const git = gitKur(kok);
    const depo = path.join(kok, 'depo');
    git('init', '-q', depo);
    const ortak = { ortam: ortamYap(kok), cwd: kok, kokler: [kok], baslat: (p, a, e, s) => ek.surecBaslat(p, a, { ...e, ...WIN, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: path.join(kok, 'kurulum-gitconfig') }, s) };
    const tamam = { kod: 0, sinyal: null };
    const son = () => git('-C', depo, 'log', '-1', '--format=%an|%ae|%cn|%ce%n%B').trim();
    const bot = 'ornek-ekip[bot]|1000001+ornek-ekip[bot]@users.noreply.github.com';
    assert.deepEqual(await ek.calistir('git', ['--yapan', 'Harun', '-C', depo, 'commit', '-q', '--allow-empty', '-m', 'deneme iletisi', '-m', 'Yapan: Sahte'], ortak), tamam);
    assert.equal(son(), `${bot}|${bot}\ndeneme iletisi\n\nYapan: Harun`);
    writeFileSync(path.join(kok, 'ileti.txt'), 'dosyadan\n\nCo-Authored-By: X <x@y>\nYapan: Sahte\nyapan: ikinci sahte\n');
    assert.deepEqual(await ek.calistir('git', ['-C', depo, 'commit', '-q', '--allow-empty', '-F', path.join(kok, 'ileti.txt')], ortak), tamam);
    assert.equal(son(), `${bot}|${bot}\ndosyadan\n\nCo-Authored-By: X <x@y>\nYapan: Maestro`);
    assert.deepEqual(await ek.calistir('git', ['--yapan', 'Sezer', '-C', depo, 'commit', '-q', '--amend', '--no-edit', '--allow-empty'], ortak), tamam);
    assert.equal(son(), `${bot}|${bot}\ndosyadan\n\nCo-Authored-By: X <x@y>\nYapan: Sezer`, '--amend yinelenen Yapan üretmez');
    assert.deepEqual(await ek.calistir('git', ['--yapan', 'Std', '-C', depo, 'commit', '-q', '--allow-empty', '-F', '-'], { ...ortak, stdinOku: () => 'girdiden\nYapan: Sahte\n' }), tamam);
    assert.equal(son(), `${bot}|${bot}\ngirdiden\n\nYapan: Std`);
    assert.deepEqual(await ek.calistir('git', ['--yapan', 'Tekrar', '-C', depo, 'commit', '-q', '--allow-empty', '-C', 'HEAD~1'], ortak), tamam);
    assert.equal(son(), `${bot}|${bot}\ndosyadan\n\nCo-Authored-By: X <x@y>\nYapan: Tekrar`);
    await assert.rejects(ek.calistir('git', ['-C', depo, 'commit', '--allow-empty'], ortak), /--no-edit/);
    assert.equal(git('-C', depo, 'rev-list', '--count', 'HEAD').trim(), '4');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

// ---------- çalıştırma, ortam, iptal ----------

test('calistir belirteci iptal etmez, ağa çıkmaz (Ö1: iptal root kabuğunda); çıkış kodu ve sinyal olduğu gibi; uyumsuzlukta ret', async () => {
  const cagrilar = [], kayit = [];
  const istek = sahteAg({ cagrilar });
  const ortak = { ortam: ortamYap(tmpdir()), cwd: tmpdir(), originOku: () => '', istek };
  assert.deepEqual(await ek.calistir('gh', ['pr', 'list', '-R', 'ornek-kurulus/x'], { ...ortak, belirtec: 'ghs_iptal_deneme', baslat: kaydeden(kayit, { kod: 3, sinyal: null }) }), { kod: 3, sinyal: null });
  assert.deepEqual(await ek.calistir('gh', ['pr', 'list'], { ...ortak, belirtec: 'ghs_iptal_deneme', baslat: kaydeden(kayit, { kod: 143, sinyal: 'SIGTERM' }) }), { kod: 143, sinyal: 'SIGTERM' });
  await assert.rejects(ek.calistir('git', ['status'], { ...ortak, belirtec: 'ghs_iptal_deneme', baslat: kaydeden(kayit) }), /değişti/);
  await assert.rejects(ek.calistir('gh', ['pr', 'list'], { ...ortak, baslat: kaydeden(kayit) }), /değişti/, 'belirteç bekleniyordu');
  await assert.rejects(ek.calistir('gh', ['auth', 'token'], { ...ortak, belirtec: 'ghs_iptal_deneme', baslat: kaydeden(kayit) }), /gh auth/);
  assert.equal(kayit.length, 2);
  // şart 5: karar satırının TAMAMI karşılaştırılır; kapsam, depo ya da hesap değişmişse ret
  const satir = 'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=x';
  assert.equal(ek.kararSatiri(ek.kararVer('gh', ['pr', 'list', '-R', 'ornek-kurulus/x'], ortak)), satir);
  for (const farkli of ['hesap=ornek-kurulus belirtec=evet kapsam=yonetim depo=x', 'hesap=ornek-kurulus belirtec=evet kapsam=yazma depo=x', 'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=y',
    'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=-', 'hesap=ikinci-kurulus belirtec=evet kapsam=okuma depo=x', 'hesap=ornek-kurulus belirtec=hayir kapsam=okuma depo=x', '']) {
    await assert.rejects(ek.calistir('gh', ['pr', 'list', '-R', 'ornek-kurulus/x'], { ...ortak, karar: farkli, belirtec: 'ghs_iptal_deneme', baslat: kaydeden(kayit) }), /değişti/, farkli);
  }
  assert.equal(kayit.length, 2, 'uyumsuzlukta gh çalıştırılmadı');
  await ek.calistir('gh', ['pr', 'list', '-R', 'ornek-kurulus/x'], { ...ortak, karar: satir, belirtec: 'ghs_iptal_deneme', baslat: kaydeden(kayit) });
  await ek.calistir('git', ['--yapan', 'X', 'status'], { ...ortak, karar: 'hesap=ornek-kurulus belirtec=hayir kapsam=okuma depo=-', baslat: kaydeden(kayit) });
  assert.equal(kayit.length, 4);
  assert.deepEqual(cagrilar, [], 'calistir hiç ağ isteği yapmadı (iptal dahil)');
  const kaynak = readFileSync(EKIP, 'utf8');
  const bas = kaynak.indexOf('export async function calistir(');
  assert.ok(bas > 0 && !/iptal/i.test(kaynak.slice(bas, kaynak.indexOf('\n}\n', bas))), 'calistir gövdesinde iptal çağrısı yok');
});

test('gh ortamı (E1.3): belirteç ortamda YOK; 0700 GH_CONFIG_DIR içinde 0600 hosts.yml ve config.yml, çağrıdan sonra silinir', async () => {
  let gorulen = null;
  const baslat = async (p, a, env) => {
    const dosyalar = readdirSync(env.GH_CONFIG_DIR).sort();
    const kipler = Object.fromEntries(dosyalar.map((f) => [f, statSync(path.join(env.GH_CONFIG_DIR, f)).mode & 0o777]));
    gorulen = { env, dosyalar, kipler, kip: statSync(env.GH_CONFIG_DIR).mode & 0o777,
      hosts: readFileSync(path.join(env.GH_CONFIG_DIR, 'hosts.yml'), 'utf8'), config: readFileSync(path.join(env.GH_CONFIG_DIR, 'config.yml'), 'utf8') };
    return { kod: 0, sinyal: null };
  };
  const ortam = { ...ortamYap(tmpdir()), BROWSER: 'sh -c kotu', GH_BROWSER: 'kotu', GH_HOST: 'kotu.ornek', GH_REPO: 'baskasi/x', GH_CONFIG_DIR: '/home/kullanici/.config/gh',
    XDG_DATA_HOME: '/kotu', GH_TOKEN: 'ghs_DISARIDAN', GITHUB_TOKEN: 'ghs_DISARIDAN2', GH_ENTERPRISE_TOKEN: 'x', GH_DEBUG: 'api', HTTPS_PROXY: 'http://kotu' };
  await ek.calistir('gh', ['pr', 'list', '-R', 'ornek-kurulus/x'], { ortam, cwd: tmpdir(), belirtec: UCTAN, baslat });
  const e = gorulen.env;
  assert.ok(!existsSync(e.GH_CONFIG_DIR), 'çağrıdan sonra silindi');
  assert.deepEqual(gorulen.dosyalar, ['config.yml', 'hosts.yml']);
  if (LINUX) {
    assert.equal(gorulen.kip, 0o700);
    assert.deepEqual(gorulen.kipler, { 'config.yml': 0o600, 'hosts.yml': 0o600 });
  }
  // yeni biçimli belirteç (4): YAML çift tırnaklı dize, "." ve "-" kaçışsız; değer olduğu gibi
  assert.equal(gorulen.hosts, `github.com:\n    oauth_token: "${UCTAN}"\n    user: "ornek-ekip[bot]"\n    git_protocol: https\n    users:\n        "ornek-ekip[bot]":\n            oauth_token: "${UCTAN}"\n`);
  assert.equal(gorulen.config, 'version: "1"\n');
  assert.equal(e.XDG_DATA_HOME, e.GH_CONFIG_DIR, 'gh eklenti dizini de geçici dizin');
  for (const [k, v] of Object.entries({ GH_PROMPT_DISABLED: '1', GH_NO_UPDATE_NOTIFIER: '1' })) assert.equal(e[k], v, k);
  for (const k of ['GH_TOKEN', 'GITHUB_TOKEN', 'GH_ENTERPRISE_TOKEN', 'GH_DEBUG', 'HTTPS_PROXY', 'BROWSER', 'GH_BROWSER', 'GH_HOST', 'GH_REPO']) assert.ok(!(k in e), k);
  assert.ok(!Object.values(e).some((v) => String(v).includes('ghs_')), 'ortamın hiçbir değerinde belirteç yok');
  const ayar = Object.fromEntries(Array.from({ length: Number(e.GIT_CONFIG_COUNT) }, (_, i) => [e[`GIT_CONFIG_KEY_${i}`], e[`GIT_CONFIG_VALUE_${i}`]]));
  assert.ok(!('credential.https://github.com.helper' in ayar), 'gh ortamında $GH_TOKEN okuyan yardımcı yok');
  assert.equal(ayar['credential.helper'], '');
  // belirteçsiz gh: dizin boş
  await ek.calistir('gh', ['--version'], { ortam, cwd: tmpdir(), baslat: async (p, a, env) => { gorulen = readdirSync(env.GH_CONFIG_DIR); return { kod: 0, sinyal: null }; } });
  assert.deepEqual(gorulen, []);
});

test('ghYapilandir: belirteç biçimi denetlenir, var olan dosyanın üstüne yazılmaz (wx)', () => {
  const d = geciciDizin();
  try {
    reddeder(() => ek.ghYapilandir(d, 'ghs_x\n  kotu: 1'), /beklenmeyen biçimde/);
    reddeder(() => ek.ghYapilandir(d, 'kisa'), /beklenmeyen biçimde/);
    assert.deepEqual(readdirSync(d), []);
    ek.ghYapilandir(d, 'ghs_ilk12345');
    assert.throws(() => ek.ghYapilandir(d, 'ghs_ikinci12345'), /EEXIST/);
    assert.match(readFileSync(path.join(d, 'hosts.yml'), 'utf8'), /ghs_ilk12345/);
  } finally {
    rmSync(d, { recursive: true, force: true });
  }
});

// (1) Belirteç kuralı iki katmanda aynı: github-ekip.mjs BELIRTEC_KALIBI ve maestro-kimlikli ekip_belirtec_gecerli.
const BELIRTEC_TABLOSU = [
  [UCTAN, true], [yeniBelirtec('baska'), true], [ESKI_BELIRTEC, true], ['ghsSAHTEuctanUcaBelirtec01', true], ['a1234567', true],
  ['0abc.def-ghi_jk', true], ['A' + 'b'.repeat(2047), true],
  ['', false], ['a123456', false], ['A' + 'b'.repeat(2048), false], [UCTAN + ' ', false], [' ' + UCTAN, false], ['ghs_abc def1', false],
  ['ghs_abc12345\n', false], ['ghs_abc\n12345', false], ['ghs_abc\r12345', false], ['ghs_abc\t12345', false],
  ['ghs_abc"12345', false], ["ghs_abc'12345", false], ['ghs_abc$12345', false], ['ghs_$(id)1234', false], ['ghs_abc`id`12', false],
  ['ghs_abc;id123', false], ['-ghs_abc12345', false], ['.ghs_abc12345', false], ['_ghs_abc12345', false], ['ghs_abc\\12345', false],
  ['ghs_abc/12345', false], ['ghs_abc:12345', false], ['ghs_abc#12345', false], ['ghs_abc+1234=', false], ['ghs_abcç12345', false],
  ['ghs_abc*12345', false], ['ghs_abc[12]345', false], ['ghs_abc|12345', false], ['ghs_abc&12345', false],
];

test('belirteç kuralı (1): yeni biçim (ghs_<APPID>_<JWT>) geçer; JS kalıbı ve root kabuğu aynı tabloda aynı kararı verir', () => {
  assert.equal(UCTAN.length, 390);
  assert.match(UCTAN, /^ghs_\d+_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/);
  assert.ok(UCTAN.slice(4).includes('-') && UCTAN.slice(4).includes('_'), 'sahte yeni biçimde "-" ve "_" var');
  for (const [b, beklenen] of BELIRTEC_TABLOSU) assert.equal(ek.BELIRTEC_KALIBI.test(b), beklenen, `js: ${JSON.stringify(b.slice(0, 40))} (${b.length})`);
  const metin = readFileSync(path.join(PI, 'sbin', 'maestro-kimlikli'), 'utf8');
  const islev = /^ekip_belirtec_gecerli\(\) \{\n[\s\S]*?\n\}$/m.exec(metin)?.[0];
  assert.ok(islev, 'kabukta ekip_belirtec_gecerli');
  assert.ok(metin.includes('\n  ekip_belirtec_gecerli "$belirtec" || belirtec=\n'), 'root kabuğu aldığı belirteci bu kuraldan geçirir');
  if (!shVar) return;
  for (const [b, beklenen] of BELIRTEC_TABLOSU) {
    const r = spawnSync('sh', ['-c', `set -eu\n${islev}\nif ekip_belirtec_gecerli "\${B-}"; then echo evet; else echo hayir; fi`], { encoding: 'utf8', env: { ...WIN, PATH: process.env.PATH, B: b } });
    assert.equal(r.stdout.trim(), beklenen ? 'evet' : 'hayir', `sh: ${JSON.stringify(b.slice(0, 40))} (${b.length}) ${r.stderr}`);
  }
});

test('alt sürecin GERÇEK ortamı: Infisical kimliği, APP_ID, PRIVATE_KEY yok; gh\'de belirteç de yok, git\'te GH_TOKEN (B3, B9, E1.3)', async () => {
  const kok = geciciDizin();
  try {
    const dokum = path.join(kok, 'dokum.json');
    const cocuk = path.join(kok, 'cocuk.mjs');
    writeFileSync(cocuk, `import { writeFileSync, readFileSync } from 'node:fs';
let proc = ''; try { proc = readFileSync('/proc/' + process.pid + '/environ', 'latin1'); } catch {}
writeFileSync(${JSON.stringify(dokum)}, JSON.stringify({ env: process.env, proc }));`);
    const { privateKey } = anahtarlar();
    const kirli = { ...ortamYap(kok), INFISICAL_UNIVERSAL_AUTH_CLIENT_ID: SIR.id, INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET: SIR.sir, APP_ID: SIR.appId, PRIVATE_KEY: privateKey, NODE_OPTIONS: '--require /kotu', GIT_SSH_COMMAND: 'sh' };
    const baslat = (p, a, env, s) => ek.surecBaslat(process.execPath, [cocuk], { ...env, ...WIN }, s);
    const yasak = [SIR.id, SIR.sir, SIR.appId, privateKey.split('\n')[5], 'INFISICAL', 'PRIVATE_KEY', 'APP_ID', 'NODE_OPTIONS', 'GIT_SSH_COMMAND'];
    await ek.calistir('gh', ['pr', 'list', '-R', 'ornek-kurulus/x'], { ortam: kirli, cwd: kok, belirtec: 'ghs_gercek_ortam', baslat });
    let { env, proc } = JSON.parse(readFileSync(dokum, 'utf8'));
    let metin = JSON.stringify(env) + proc;
    for (const s of [...yasak, 'ghs_gercek_ortam', 'GH_TOKEN']) assert.ok(!metin.includes(s), s);
    if (LINUX) assert.ok(proc.includes('GH_CONFIG_DIR='), '/proc/<pid>/environ okundu');
    await ek.calistir('git', ['ls-remote', 'https://github.com/ornek-kurulus/x'], { ortam: kirli, cwd: kok, belirtec: 'ghs_gercek_ortam', baslat });
    ({ env, proc } = JSON.parse(readFileSync(dokum, 'utf8')));
    metin = JSON.stringify(env) + proc;
    for (const s of yasak) assert.ok(!metin.includes(s), s);
    assert.equal(env.GH_TOKEN, 'ghs_gercek_ortam', 'git\'te credential helper için ortamda (bilinen sınır, BENIOKU)');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

const ghVar = spawnSync('gh', ['--version'], { encoding: 'utf8' }).status === 0;
test('GERÇEK gh (yerel sahte vekil, ağ yok): belirteci hosts.yml\'den alıp isteğe koyar; --jq $ENV/env ve --template çıktısında belirteç yok (E1.3)', { skip: !ghVar && 'gh yok' }, async () => {
  const { createServer } = await import('node:http');
  const { spawn } = await import('node:child_process');
  const kayit = [];
  const sunucu = createServer((q, r) => {
    kayit.push({ m: q.method, u: q.url, yetki: q.headers.authorization ?? null });
    r.setHeader('content-type', 'application/json');
    r.end(JSON.stringify(/\/actions\/workflows/.test(q.url) ? { total_count: 1, workflows: [{ id: 1, name: 'ci', path: '.github/workflows/ci.yml', state: 'active' }] } : { full_name: 'ornek-kurulus/x', name: 'x' }));
  });
  sunucu.on('connect', (q, soket) => { kayit.push({ m: 'CONNECT', u: q.url }); soket.end('HTTP/1.1 403 Forbidden\r\n\r\n'); });
  await new Promise((r) => sunucu.listen(0, '127.0.0.1', r));
  const vekil = `http://127.0.0.1:${sunucu.address().port}`;
  // github.com yerine yerel ad: gh bu adın API'sini düz HTTP ile vekilden ister (gerçek GitHub'a hiçbir istek gitmez)
  const baslat = (p, a, env, s) => new Promise((coz) => {
    const hosts = path.join(env.GH_CONFIG_DIR, 'hosts.yml');
    writeFileSync(hosts, readFileSync(hosts, 'utf8').replace(/^github\.com:/, 'github.localhost:'));
    const c = spawn('gh', a, { env: { ...env, ...WIN, GH_HOST: 'github.localhost', HTTP_PROXY: vekil, HTTPS_PROXY: vekil, LOCALAPPDATA: env.GH_CONFIG_DIR, APPDATA: env.GH_CONFIG_DIR }, cwd: s?.cwd });
    let cikti = '';
    c.stdout.on('data', (d) => { cikti += d; }); c.stderr.on('data', (d) => { cikti += d; });
    c.on('close', (kod) => coz({ kod, sinyal: null, cikti }));
  });
  try {
    // (2a, 4) yeni biçimli (ghs_<APPID>_<JWT>, 390 karakter) ve eski biçimli belirteç: gh isteğe AYNI değeri koyar
    for (const T of [yeniBelirtec('gercekgh'), 'ghs_SAHTEgercekGhBelirteci01']) {
      kayit.length = 0;
      const ortak = { ortam: ortamYap(tmpdir()), cwd: tmpdir(), belirtec: T, baslat, originOku: () => '' };
      const sonuclar = [];
      for (const args of [['api', 'repos/ornek-kurulus/x', '--jq', '[$ENV, env] | tostring'], ['workflow', 'list', '-R', 'ornek-kurulus/x', '--json', 'name', '--jq', '$ENV | tostring'],
        ['api', 'repos/ornek-kurulus/x/actions/workflows', '--template', '{{.total_count}} {{range .workflows}}{{.name}}{{end}}']]) {
        assert.equal(ek.kararVer('gh', args, ortak).kapsam, 'okuma', args.join(' '));
        sonuclar.push(await ek.calistir('gh', args, ortak));
      }
      for (const s of sonuclar) {
        assert.ok(!s.cikti.includes(T), 'gh çıktısında belirteç yok');
        assert.ok(!/ghs_/.test(s.cikti));
      }
      assert.equal(sonuclar[0].kod, 0, sonuclar[0].cikti);
      assert.match(sonuclar[0].cikti, /GH_CONFIG_DIR/, '$ENV gerçekten değerlendirildi');
      assert.match(sonuclar[2].cikti, /^1 ci/m);
      const istekler = kayit.filter((k) => k.m !== 'CONNECT');
      assert.ok(istekler.length >= 3, JSON.stringify(kayit.map((k) => [k.m, k.u])));
      for (const k of istekler) {
        assert.match(k.u, /^http:\/\/api\.github\.localhost\//);
        assert.equal(k.yetki, `token ${T}`, `belirteç hosts.yml'den alındı (${T.length} karakter)`);
      }
    }
  } finally {
    sunucu.close();
  }
});

test('git credential helper: github.com için belirteci verir, hiçbir yere kaydetmez, başka adrese vermez', { skip: !gitVar && 'git yok' }, () => {
  const dizin = geciciDizin();
  try {
    const gcfg = path.join(dizin, 'gitconfig');
    // kullanıcının ~/.gitconfig'inde kalıcı bir yardımcı varmış gibi: sıfırlanmazsa belirteci diske yazardı
    writeFileSync(gcfg, '[credential]\n\thelper = store\n');
    // (2b, 4) yeni biçimli (".", "-", "_", 390 karakter) ve eski biçimli belirteç: "password=" satırı değeri olduğu gibi taşır
    for (const T of [yeniBelirtec('yardimci'), 'ghs_deneme_belirtec']) {
      const env = { ...ek.temizOrtam({ PATH: process.env.PATH, HOME: dizin }, { belirtec: T }), ...WIN, GIT_CONFIG_GLOBAL: gcfg };
      const git = (args, girdi) => spawnSync('git', args, { env, input: girdi, encoding: 'utf8', cwd: dizin });
      const doldur = git(['credential', 'fill'], 'protocol=https\nhost=github.com\npath=ikinci-kurulus/x.git\n\n');
      assert.equal(doldur.status, 0, doldur.stderr);
      const satirlar = doldur.stdout.replace(/\r/g, '').split('\n');
      assert.ok(satirlar.includes('username=x-access-token'), doldur.stdout);
      assert.ok(satirlar.includes(`password=${T}`), `password satırı (${T.length} karakter)`);
      assert.equal(git(['credential', 'approve'], `protocol=https\nhost=github.com\nusername=x-access-token\npassword=${T}\n\n`).status, 0);
      assert.ok(!existsSync(path.join(dizin, '.git-credentials')), 'store yardımcısı devre dışı: belirteç diske yazılmadı');
      const baska = git(['credential', 'fill'], 'protocol=https\nhost=example.com\n\n');
      assert.notEqual(baska.status, 0);
      assert.ok(!baska.stdout.includes(T));
      const ayarlar = git(['config', '--list']);
      assert.ok(!ayarlar.stdout.includes(T) && ayarlar.stdout.includes('$GH_TOKEN'), 'ayarda değer değil, değişken adı');
    }
  } finally {
    rmSync(dizin, { recursive: true, force: true });
  }
});

test('gerçek git sertleştirme: belirteçliyken kancalar kapalı (yerelde açık), file taşıması yok', { skip: !gitVar && 'git yok' }, () => {
  const dizin = geciciDizin();
  try {
    const git = gitKur(dizin);
    const depo = path.join(dizin, 'depo'), iz = path.join(dizin, 'kanca-calisti');
    git('init', '-q', depo);
    const kanca = path.join(depo, '.git', 'hooks', 'pre-commit');
    writeFileSync(kanca, `#!/bin/sh\necho x >> '${iz.replace(/\\/g, '/')}'\n`);
    chmodSync(kanca, 0o755);
    const ortam = { PATH: process.env.PATH, HOME: dizin };
    const yerel = { ...ek.temizOrtam(ortam), ...WIN, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: path.join(dizin, 'kurulum-gitconfig') };
    const belirtecli = { ...ek.temizOrtam(ortam, { belirtec: 'ghs_deneme_belirtec' }), ...WIN };
    const commit = (env) => spawnSync('git', ['-C', depo, 'commit', '-q', '--allow-empty', '-m', 'k'], { env, encoding: 'utf8' });
    assert.equal(commit(belirtecli).status, 0);
    assert.ok(!existsSync(iz), 'belirteç ortamdayken depo kancası çalışmamalı');
    assert.equal(commit(yerel).status, 0);
    assert.ok(existsSync(iz), 'yerel (belirteçsiz) komutta depo kancası çalışır');
    const klon = spawnSync('git', ['clone', '-q', depo, path.join(dizin, 'klon')], { env: belirtecli, encoding: 'utf8' });
    assert.notEqual(klon.status, 0);
    assert.match(klon.stderr, /transport 'file' not allowed/);
  } finally {
    rmSync(dizin, { recursive: true, force: true });
  }
});

test('surecBaslat: çıkış kodu ve sinyal olduğu gibi döner', { skip: !LINUX && 'sinyal ayrıntısı Linux içindir' }, async () => {
  assert.deepEqual(await ek.surecBaslat(process.execPath, ['-e', 'process.exit(7)'], { PATH: process.env.PATH }), { kod: 7, sinyal: null });
  assert.deepEqual(await ek.surecBaslat(process.execPath, ['-e', 'process.kill(process.pid, "SIGTERM")'], { PATH: process.env.PATH }), { kod: 143, sinyal: 'SIGTERM' });
});

// ---------- komut satırı: karar ve belirtec kipleri ----------

// Sahte GitHub varsayılan olarak yeni biçimli belirteç (UCTAN) döndürür; <dizin>/github-belirtec varsa onun içeriğini (eski biçim,
// sınır uzunluğu, kalıba uymayan değer). <dizin>/belirtec-iptal-hata varsa belirtec kipinin iptal isteği ağ hatası alır.
function onYukleme(dizin, { kayit, bozuk = path.join(dizin, 'bozuk-karar'), pemDosyasi = path.join(dizin, 'pem'), belirtec = UCTAN } = {}) {
  const dosya = path.join(dizin, 'onyukleme.mjs');
  writeFileSync(dosya, `import { writeFileSync, readFileSync, existsSync, appendFileSync } from 'node:fs';
import crypto from 'node:crypto';
const DOKUM = ${JSON.stringify(dizin)}, KAYIT = ${JSON.stringify(kayit)}, BOZUK = ${JSON.stringify(bozuk)}, PEM = ${JSON.stringify(pemDosyasi)};
const kip = process.argv[2] || 'yok';
let proc = ''; try { proc = readFileSync('/proc/' + process.pid + '/environ', 'latin1'); } catch {}
writeFileSync(DOKUM + '/dokum-' + kip + '-' + process.pid + '.json', JSON.stringify({ kip, argv: process.argv.slice(2), cwd: process.cwd(), env: process.env, proc }));
if (kip === 'karar' && existsSync(BOZUK)) { process.stdout.write(readFileSync(BOZUK, 'utf8')); process.exit(0); }
const yanit = (durum, g) => new Response(g === undefined ? null : JSON.stringify(g), { status: durum, headers: { 'content-type': 'application/json' } });
globalThis.fetch = async (adres, init = {}) => {
  const govde = init.body ? JSON.parse(init.body) : undefined;
  const h = init.headers || {};
  const yetki = h.authorization || h.Authorization || null;
  appendFileSync(KAYIT, JSON.stringify({ kip, yontem: init.method, adres: String(adres), redirect: init.redirect, govde: govde && govde.clientSecret ? '<kimlik>' : govde,
    yetki: yetki && /^Bearer ghs/.test(yetki) ? yetki : (yetki ? '<jwt ya da infisical>' : null) }) + '\\n');
  if (kip === 'karar') throw new Error('karar ağ kullanmamalı');
  const u = new URL(adres);
  if (kip === 'iptal' && existsSync(DOKUM + '/iptal-durum')) return yanit(Number(readFileSync(DOKUM + '/iptal-durum', 'utf8')), {});
  if (u.host === 'app.infisical.com') {
    if (u.pathname === '/api/v1/auth/universal-auth/login') return govde.clientId === ${JSON.stringify(SIR.id)} && govde.clientSecret === ${JSON.stringify(SIR.sir)} ? yanit(200, { accessToken: 'inf' }) : yanit(401, {});
    if (u.pathname === '/api/v1/workspace') return yanit(200, { workspaces: [{ id: 'w1', slug: 'proje' }] });
    if (u.pathname === '/api/v3/secrets/raw') return yanit(200, { secrets: [{ secretKey: 'APP_ID', secretValue: ${JSON.stringify(SIR.appId)} }, { secretKey: 'PRIVATE_KEY', secretValue: readFileSync(PEM, 'utf8') }] });
  }
  if (u.host === 'api.github.com') {
    if (init.method === 'DELETE' && u.pathname === '/installation/token') {
      if (kip === 'belirtec' && existsSync(DOKUM + '/belirtec-iptal-hata')) throw new TypeError('fetch failed');
      return yanit(204);
    }
    if (u.pathname === '/app/installations') return yanit(200, [{ id: 7, account: { login: 'ikinci-kurulus' } }, { id: 8, account: { login: 'ornek-kurulus' } }]);
    if (/^\\/app\\/installations\\/\\d+\\/access_tokens$/.test(u.pathname)) {
      return yanit(201, { token: existsSync(DOKUM + '/github-belirtec') ? readFileSync(DOKUM + '/github-belirtec', 'utf8') : ${JSON.stringify(belirtec)} });
    }
  }
  return yanit(404, {});
};
`);
  return dosya;
}

test('karar kipi (komut satırı): tek satır, ağ yok; ret Türkçe ve sıfırdan farklı', () => {
  const kok = geciciDizin();
  try {
    const kayit = path.join(kok, 'ag.jsonl');
    const yukleme = pathToFileURL(onYukleme(kok, { kayit })).href;
    const calis = (...a) => spawnSync(process.execPath, ['--import', yukleme, EKIP, 'karar', ...a], { cwd: kok, encoding: 'utf8', env: { PATH: process.env.PATH, ...EKIP_ORTAM, HOME: kok, ...WIN } });
    let r = calis('gh', 'pr', 'list', '-R', 'ikinci-kurulus/portal.ornek.com');
    assert.equal(r.status, 0, r.stderr);
    assert.equal(r.stdout, 'hesap=ikinci-kurulus belirtec=evet kapsam=okuma depo=portal.ornek.com\n');
    r = calis('git', '--yapan', 'X', '--hesap', 'ikinci-kurulus', 'status');
    assert.equal(r.stdout, 'hesap=ikinci-kurulus belirtec=hayir kapsam=okuma depo=-\n');
    r = calis('gh', 'api', '-X', 'POST', 'orgs/ikinci-kurulus/repos');
    assert.equal(r.stdout, 'hesap=ikinci-kurulus belirtec=evet kapsam=yonetim depo=-\n');
    r = calis('gh', 'pr', 'merge', '5', '-R', 'ikinci-kurulus/portal.ornek.com');
    assert.equal(r.stdout, 'hesap=ikinci-kurulus belirtec=evet kapsam=yazma depo=portal.ornek.com\n');
    r = calis('gh', 'workflow', 'view', 'ci.yml', '-R', 'ornek-kurulus/maestro', '--jq', '.');
    assert.equal(r.stdout, 'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=maestro\n');
    r = calis('git', 'push', 'https://github.com/ornek-kurulus/maestro', 'HEAD:refs/heads/x');
    assert.equal(r.stdout, 'hesap=ornek-kurulus belirtec=evet kapsam=yazma depo=maestro\n');
    r = calis('gh', 'auth', 'token');
    assert.equal(r.status, 1);
    assert.equal(r.stdout, '');
    assert.match(r.stderr, /^maestro-gh: gh auth bu sarmalayıcıda kullanılamaz\n$/);
    r = calis('git', '-c', 'alias.x=!printenv GH_TOKEN', 'x');
    assert.match(r.stderr, /^maestro-git: git genel seçeneği kullanılamaz: -c\n$/);
    assert.ok(!existsSync(kayit), 'karar hiç ağ çağrısı yapmadı');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('belirtec kipi (komut satırı): kimlik stdin\'den; STDOUT yalnız belirteç; okuma kapsamı ve depo; redirect error', () => {
  const kok = geciciDizin();
  try {
    const kayit = path.join(kok, 'ag.jsonl');
    writeFileSync(path.join(kok, 'pem'), anahtarlar().privateKey);
    const yukleme = pathToFileURL(onYukleme(kok, { kayit })).href;
    const calis = (girdi, ...a) => spawnSync(process.execPath, ['--import', yukleme, EKIP, 'belirtec', ...a], { cwd: kok, input: girdi, encoding: 'utf8', env: { PATH: process.env.PATH, ...EKIP_ORTAM, ...WIN } });
    let r = calis(`${SIR.id}\n${SIR.sir}\n`, 'ikinci-kurulus', 'okuma', 'portal.ornek.com');
    assert.equal(r.status, 0, r.stderr);
    assert.equal(r.stdout, UCTAN, 'yalnız belirteç, satır sonu bile yok');
    assert.equal(r.stderr, '');
    const ag = readFileSync(kayit, 'utf8').trim().split('\n').map((s) => JSON.parse(s));
    assert.deepEqual(ag.map((x) => [x.yontem, new URL(x.adres).pathname, x.redirect]), [
      ['POST', '/api/v1/auth/universal-auth/login', 'error'], ['GET', '/api/v1/workspace', 'error'], ['GET', '/api/v3/secrets/raw', 'error'],
      ['GET', '/app/installations', 'error'], ['POST', '/app/installations/7/access_tokens', 'error']]);
    assert.deepEqual(ag[4].govde.repositories, ['portal.ornek.com']);
    assert.equal(ag[4].govde.permissions.contents, 'read');
    const dokum = readdirSync(kok).filter((f) => f.startsWith('dokum-belirtec-')).map((f) => readFileSync(path.join(kok, f), 'utf8')).join('');
    assert.ok(!dokum.includes(SIR.sir) && !dokum.includes(SIR.id), 'kimlik belirtec sürecinin ortamında ya da argümanında da yok (stdin)');
    r = calis(`${SIR.id}\nyanlis\n`, 'ornek-kurulus', 'yazma', '-');
    assert.equal(r.status, 1);
    assert.equal(r.stdout, '');
    assert.equal(r.stderr, 'github-ekip belirtec: Infisical girişi başarısız (HTTP 401)\n');
    for (const a of [['ornek-kurulus', 'okuma'], ['kotu', 'okuma', '-'], ['ornek-kurulus', 'hepsi', '-'], ['ornek-kurulus', 'okuma', '../x'], ['ornek-kurulus', 'okuma', 'A;B'], ['ornek-kurulus', 'tam', '-'], ['ornek-kurulus', 'YONETIM', '-']]) {
      r = calis(`${SIR.id}\n${SIR.sir}\n`, ...a);
      assert.equal(r.status, 1, a.join(' '));
      assert.match(r.stderr, /kullanım: belirtec <MAESTRO_GITHUB_HESAPLAR'da yazılı hesap> <okuma\|yazma\|yonetim>/);
    }
    // yazma ve yonetim kapsamları (Ö2)
    const son = () => readFileSync(kayit, 'utf8').trim().split('\n').map((s) => JSON.parse(s)).filter((x) => x.yontem === 'POST' && x.adres.endsWith('access_tokens')).pop();
    r = calis(`${SIR.id}\n${SIR.sir}\n`, 'ornek-kurulus', 'yazma', 'maestro');
    assert.equal(r.status, 0, r.stderr);
    assert.deepEqual(son().govde, { permissions: YAZMA, repositories: ['maestro'] });
    r = calis(`${SIR.id}\n${SIR.sir}\n`, 'ornek-kurulus', 'yonetim', 'maestro');
    assert.equal(r.status, 0, r.stderr);
    assert.equal(son().govde, undefined, 'yonetim: gövdesiz');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('belirtec kipi (3): GitHub kalıba uymayan belirteç döndürürse en iyi çabayla iptal eder; iptal hatası yutulur, ileti aynı, STDOUT boş', () => {
  const kok = geciciDizin();
  try {
    const kayit = path.join(kok, 'ag.jsonl');
    writeFileSync(path.join(kok, 'pem'), anahtarlar().privateKey);
    const yukleme = pathToFileURL(onYukleme(kok, { kayit })).href;
    const calis = () => spawnSync(process.execPath, ['--import', yukleme, EKIP, 'belirtec', 'ornek-kurulus', 'okuma', '-'], { cwd: kok, input: `${SIR.id}\n${SIR.sir}\n`, encoding: 'utf8', env: { PATH: process.env.PATH, ...EKIP_ORTAM, ...WIN } });
    const silmeler = () => (existsSync(kayit) ? readFileSync(kayit, 'utf8').trim().split('\n').map((s) => JSON.parse(s)) : []).filter((x) => x.yontem === 'DELETE');
    const ILETI = 'github-ekip belirtec: GitHub beklenmeyen biçimde belirteç döndürdü\n';
    const KOTU = ['ghs_abc def12', 'ghs_abc12345\n', 'ghs_abc"12345', 'ghs_abc$(id)1', 'ghs_abc`id`12', 'ghs_abc;id123', '-ghs_abc12345', '.ghs_abc12345', `ghs_${'x'.repeat(2045)}`, 'ghs_kisa'.slice(0, 7)];
    for (const kotu of KOTU) {
      rmSync(kayit, { force: true });
      writeFileSync(path.join(kok, 'github-belirtec'), kotu);
      const r = calis();
      const ad = `${JSON.stringify(kotu.slice(0, 20))} (${kotu.length})`;
      assert.deepEqual([r.status, r.stdout, r.stderr], [1, '', ILETI], ad);
      const d = silmeler();
      assert.deepEqual(d.map((x) => [x.kip, x.adres, x.redirect]), [['belirtec', 'https://api.github.com/installation/token', 'error']], `üretilen belirteç iptal edildi: ${ad}`);
    }
    // iptal de başarısızsa (ağ hatası) hata yutulur; ileti ve çıkış aynı
    writeFileSync(path.join(kok, 'belirtec-iptal-hata'), '');
    rmSync(kayit, { force: true });
    let r = calis();
    assert.deepEqual([r.status, r.stdout, r.stderr], [1, '', ILETI]);
    assert.equal(silmeler().length, 1, 'iptal denendi');
    rmSync(path.join(kok, 'belirtec-iptal-hata'));
    // boş belirteç: iptal edilecek bir şey yok, ağa çıkılmaz
    writeFileSync(path.join(kok, 'github-belirtec'), '');
    rmSync(kayit, { force: true });
    r = calis();
    assert.deepEqual([r.status, r.stdout, r.stderr], [1, '', ILETI]);
    assert.deepEqual(silmeler(), []);
    // kalıba uyan belirteçte (yeni ve eski biçim) iptal YOK, belirteç STDOUT'a gider
    for (const iyi of [UCTAN, ESKI_BELIRTEC]) {
      writeFileSync(path.join(kok, 'github-belirtec'), iyi);
      rmSync(kayit, { force: true });
      r = calis();
      assert.deepEqual([r.status, r.stdout, r.stderr], [0, iyi, '']);
      assert.deepEqual(silmeler(), []);
    }
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('iptal kipi (komut satırı, Ö1): belirteç yalnız stdin\'den; DELETE /installation/token; hata yalnız uyarı ve çıkış 1', () => {
  const kok = geciciDizin();
  try {
    const kayit = path.join(kok, 'ag.jsonl');
    const yukleme = pathToFileURL(onYukleme(kok, { kayit })).href;
    const calis = (girdi, ...a) => spawnSync(process.execPath, ['--import', yukleme, EKIP, 'iptal', ...a], { cwd: kok, input: girdi, encoding: 'utf8', env: { PATH: process.env.PATH, ...WIN } });
    let r = calis('ghsIPTALdeneme01\n');
    assert.equal(r.status, 0, r.stderr);
    assert.equal(r.stdout, '');
    assert.equal(r.stderr, '');
    let ag = readFileSync(kayit, 'utf8').trim().split('\n').map((s) => JSON.parse(s));
    assert.deepEqual(ag.map((x) => [x.yontem, x.adres, x.yetki, x.redirect]), [['DELETE', 'https://api.github.com/installation/token', 'Bearer ghsIPTALdeneme01', 'error']]);
    const [dokum] = readdirSync(kok).filter((f) => f.startsWith('dokum-iptal-')).map((f) => readFileSync(path.join(kok, f), 'utf8'));
    assert.ok(!dokum.includes('ghsIPTALdeneme01'), 'belirteç argümanda ya da ortamda yok');
    // (2d, 4) yeni biçimli belirteç stdin'den kırpılmadan okunur (390 karakter; sınır 2048)
    r = calis(UCTAN + '\n');
    assert.equal(r.status, 0, r.stderr);
    ag = readFileSync(kayit, 'utf8').trim().split('\n').map((s) => JSON.parse(s));
    assert.equal(ag.at(-1).yetki, `Bearer ${UCTAN}`);
    writeFileSync(path.join(kok, 'iptal-durum'), '500');
    r = calis('ghsIPTALdeneme01\n');
    assert.equal(r.status, 1);
    assert.equal(r.stdout, '');
    assert.equal(r.stderr, 'github-ekip iptal: belirteç iptal edilemedi (en geç 1 saatte kendiliğinden geçersizleşir)\n');
    for (const [girdi, args] of [['', []], ['kisa\n', []], ['ghs x y\n', []], ['ghsIPTALdeneme01\n', ['ghsIPTALdeneme01']], ['-ghsIPTALdeneme01\n', []],
      ['ghs_$(id)deneme\n', []], [`g${'x'.repeat(2048)}\n`, []]]) {
      r = calis(girdi, ...args);
      assert.equal(r.status, 1, JSON.stringify([girdi.slice(0, 20), args]));
      assert.match(r.stderr, /^github-ekip iptal: /);
    }
    ag = readFileSync(kayit, 'utf8').trim().split('\n');
    assert.equal(ag.length, 3, 'geçersiz girdide ağa çıkılmadı');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

// belirtec ve iptal kipleri için ön yükleme (yineleme): plan, yol sonu -> sırayla atılacak bağlantı hatası kodları; kodlar bitince
// sahte Infisical/GitHub yanıtlar. Kayda yalnız kip, yöntem, yol ve yetki VAR/YOK yazılır (değer yazılmaz).
function yinelemeYuklemesi(dizin, { kayit, plan }) {
  const dosya = path.join(dizin, 'yineleme-yukleme.mjs');
  writeFileSync(dosya, `import { appendFileSync, readFileSync } from 'node:fs';
const KAYIT = ${JSON.stringify(kayit)}, PEM = ${JSON.stringify(path.join(dizin, 'pem'))}, PLAN = ${JSON.stringify(plan)};
const kip = process.argv[2] || 'yok';
const yanit = (durum, g) => new Response(g === undefined ? null : JSON.stringify(g), { status: durum, headers: { 'content-type': 'application/json' } });
const hata = (code) => new TypeError('fetch failed', { cause: Object.assign(new Error((code === 'ECONNREFUSED' ? 'connect ' : 'read ') + code), { code, syscall: code === 'ECONNREFUSED' ? 'connect' : 'read' }) });
globalThis.fetch = async (adres, init = {}) => {
  const u = new URL(adres);
  const h = init.headers || {};
  appendFileSync(KAYIT, JSON.stringify({ kip, yontem: init.method, yol: u.pathname, yetki: !!(h.authorization || h.Authorization), redirect: init.redirect }) + '\\n');
  const anahtar = Object.keys(PLAN).find((k) => u.pathname.endsWith(k));
  if (anahtar && PLAN[anahtar].length) throw hata(PLAN[anahtar].shift());
  const govde = init.body ? JSON.parse(init.body) : undefined;
  if (u.host === 'app.infisical.com') {
    if (u.pathname === '/api/v1/auth/universal-auth/login') return govde.clientId === ${JSON.stringify(SIR.id)} && govde.clientSecret === ${JSON.stringify(SIR.sir)} ? yanit(200, { accessToken: 'inf-erisim-yineleme' }) : yanit(401, {});
    if (u.pathname === '/api/v1/workspace') return yanit(200, { workspaces: [{ id: 'w1', slug: 'proje' }] });
    if (u.pathname === '/api/v3/secrets/raw') return yanit(200, { secrets: [{ secretKey: 'APP_ID', secretValue: ${JSON.stringify(SIR.appId)} }, { secretKey: 'PRIVATE_KEY', secretValue: readFileSync(PEM, 'utf8') }] });
  }
  if (u.host === 'api.github.com') {
    if (init.method === 'DELETE' && u.pathname === '/installation/token') return yanit(204);
    if (u.pathname === '/app/installations') return yanit(200, [{ id: 8, account: { login: 'ornek-kurulus' } }]);
    if (/^\\/app\\/installations\\/\\d+\\/access_tokens$/.test(u.pathname)) return yanit(201, { token: ${JSON.stringify(UCTAN)} });
  }
  return yanit(404, {});
};
`);
  return dosya;
}

test('belirtec ve iptal kipleri (komut satırı): geçici bağlantı hatasında yinelenir; STDOUT yalnız belirteç, STDERR yalnız ileti (+ deneme sayısı); gizli değer hiçbir çıktıda yok', () => {
  const kok = geciciDizin();
  try {
    const kayit = path.join(kok, 'ag.jsonl');
    const pem = anahtarlar().privateKey;
    writeFileSync(path.join(kok, 'pem'), pem);
    const calis = (kip, plan, girdi, ...a) => {
      rmSync(kayit, { force: true });
      const yukleme = pathToFileURL(yinelemeYuklemesi(kok, { kayit, plan })).href;
      const r = spawnSync(process.execPath, ['--import', yukleme, EKIP, kip, ...a], { cwd: kok, input: girdi, encoding: 'utf8', env: { PATH: process.env.PATH, ...EKIP_ORTAM, ...WIN } });
      const ag = existsSync(kayit) ? readFileSync(kayit, 'utf8').trim().split('\n').map((s) => JSON.parse(s)) : [];
      return { ...r, ag, yollar: ag.map((x) => `${x.yontem} ${x.yol.split('/').pop()}`) };
    };
    const KIMLIK = `${SIR.id}\n${SIR.sir}\n`;
    const pemSatiri = pem.split('\n')[1];
    const temiz = (r, ...ekler) => { for (const s of [SIR.id, SIR.sir, 'inf-erisim-yineleme', pemSatiri, 'PRIVATE KEY', ...ekler]) assert.ok(!(r.stdout + r.stderr).includes(s), `çıktıda gizli değer: ${s.slice(0, 12)}`); };

    // belirtec: Infisical girişi koptu, belirteç isteği bağlanamadı (gitmedi): ikisi de yinelenir, STDOUT yalnız belirteç
    let r = calis('belirtec', { '/login': ['ECONNRESET'], '/access_tokens': ['ECONNREFUSED'] }, KIMLIK, 'ornek-kurulus', 'okuma', 'maestro');
    assert.deepEqual([r.status, r.stdout, r.stderr], [0, UCTAN, ''], r.stderr);
    assert.deepEqual(r.yollar, ['POST login', 'POST login', 'GET workspace', 'GET raw', 'GET installations', 'POST access_tokens', 'POST access_tokens']);
    assert.ok(r.ag.every((x) => x.redirect === 'error'));
    temiz(r);
    // belirtec: belirteç isteği iki kez bağlanamadı -> bugünkü ileti + "(2 deneme)", STDOUT boş
    r = calis('belirtec', { '/access_tokens': ['ECONNREFUSED', 'ECONNREFUSED'] }, KIMLIK, 'ornek-kurulus', 'yazma', 'maestro');
    assert.deepEqual([r.status, r.stdout, r.stderr], [1, '', 'github-ekip belirtec: GitHub ile bağlantı kurulamadı ya da yönlendirme reddedildi (2 deneme)\n']);
    temiz(r, UCTAN, 'eyJ', 'ghs_');
    // belirtec: belirteç isteğinde bağlantı koptu (istek GitHub'a ulaşmış olabilir) -> yinelenmez, ileti bugünkü
    r = calis('belirtec', { '/access_tokens': ['ECONNRESET'] }, KIMLIK, 'ornek-kurulus', 'okuma', '-');
    assert.deepEqual([r.status, r.stdout, r.stderr], [1, '', 'github-ekip belirtec: GitHub ile bağlantı kurulamadı ya da yönlendirme reddedildi\n']);
    assert.equal(r.yollar.filter((y) => y === 'POST access_tokens').length, 1, 'sahipsiz belirteç olmasın: yinelenmedi');
    temiz(r, UCTAN, 'eyJ', 'ghs_');
    // belirtec: Infisical girişi iki kez koptu
    r = calis('belirtec', { '/login': ['ECONNRESET', 'EPIPE'] }, KIMLIK, 'ikinci-kurulus', 'yonetim', '-');
    assert.deepEqual([r.status, r.stdout, r.stderr], [1, '', 'github-ekip belirtec: Infisical ile bağlantı kurulamadı ya da yönlendirme reddedildi (2 deneme)\n']);
    assert.deepEqual(r.yollar, ['POST login', 'POST login'], 'GitHub\'a hiç gidilmedi');
    temiz(r, UCTAN, 'eyJ', 'ghs_');

    // iptal: ilk DELETE koptu, yinelendi, 204 -> sessiz, çıkış 0
    r = calis('iptal', { '/installation/token': ['ECONNRESET'] }, UCTAN + '\n');
    assert.deepEqual([r.status, r.stdout, r.stderr], [0, '', '']);
    assert.deepEqual(r.ag.map((x) => [x.yontem, x.yol, x.yetki, x.redirect]), [['DELETE', '/installation/token', true, 'error'], ['DELETE', '/installation/token', true, 'error']]);
    // iptal: iki kez düştü -> uyarı + deneme sayısı; belirteç iletide yok
    r = calis('iptal', { '/installation/token': ['ECONNRESET', 'ECONNREFUSED'] }, UCTAN + '\n');
    assert.deepEqual([r.status, r.stdout, r.stderr], [1, '', 'github-ekip iptal: belirteç iptal edilemedi (en geç 1 saatte kendiliğinden geçersizleşir; 2 deneme)\n']);
    temiz(r, UCTAN, 'eyJ', 'ghs_');
    // belirtec süreçlerinin dökümü yok (bu ön yükleme ortam yazmaz); kayıtta değer yok
    assert.ok(!readFileSync(kayit, 'utf8').includes(UCTAN.slice(0, 40)));
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('calistir kipi (komut satırı, şart 5): karar satırı zorunlu ve TAMAMI karşılaştırılır', { skip: !gitVar && 'git yok' }, () => {
  const kok = geciciDizin();
  try {
    const calis = (...a) => spawnSync(process.execPath, [EKIP, 'calistir', ...a], { cwd: kok, encoding: 'utf8', env: { PATH: process.env.PATH, ...EKIP_ORTAM, HOME: kok, ...WIN } });
    let r = calis('belirtecsiz', 'hesap=ornek-kurulus belirtec=hayir kapsam=okuma depo=-', 'git', '--yapan', 'X', '--version');
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /^git version /);
    for (const satir of ['hesap=ikinci-kurulus belirtec=hayir kapsam=okuma depo=-', 'hesap=ornek-kurulus belirtec=hayir kapsam=yonetim depo=-', 'hesap=ornek-kurulus belirtec=hayir kapsam=okuma depo=x']) {
      r = calis('belirtecsiz', satir, 'git', '--yapan', 'X', '--version');
      assert.equal(r.status, 1, satir);
      assert.match(r.stderr, /değişti/, satir);
      assert.equal(r.stdout, '', 'git çalışmadı');
    }
    for (const a of [['belirtecsiz', 'git', '--version'], ['belirtecsiz', 'hesap=ornek-kurulus belirtec=hayir kapsam=okuma', 'git', '--version'], ['baska', 'hesap=ornek-kurulus belirtec=hayir kapsam=okuma depo=-', 'git', '--version']]) {
      r = calis(...a);
      assert.equal(r.status, 1, a.join(' | '));
      assert.match(r.stderr, /kullanım: calistir belirtecli\|belirtecsiz "<karar satırı>"/, a.join(' | '));
    }
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

// ---------- root kabuğu (sbin/maestro-kimlikli) ----------

const KIMLIKLI = path.join(PI, 'sbin', 'maestro-kimlikli');
const SABIT = { ekip: 'EKIP=/usr/local/lib/maestro/github-ekip.mjs', yol: 'EKIP_YOL=/usr/local/bin:/usr/bin:/bin', kimlik: 'KIMLIK=/etc/maestro/infisical.env',
  ops: 'OPS=/etc/maestro/ops.env', sirlar: 'SIRLAR=/etc/maestro/gizli.env', genel: 'GENEL_YOL=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin' };

// Genel yolun (api, secret, hafiza, zabbix) ayrıntılı sınaması test_kimlikli_ortam.py'dedir.
test('maestro-kimlikli: gh|git ekip akışına gider; hesap, bot ve başvurular ops.env\'den, çağıranın ortamından değil', () => {
  const metin = readFileSync(KIMLIKLI, 'utf8');
  const satirlar = metin.split('\n');
  assert.ok(satirlar.includes('  gh|git) ekip "$arac" "$@"; exit 1 ;;'));
  assert.ok(!/\$\{?(?:MAESTRO_|EKIP_(?:HESAPLAR|BOT|SIR))/.test(metin), 'ortamdan ayar okunmaz');
  assert.equal(metin.split('EKIP_HESAPLAR="$d_MAESTRO_GITHUB_HESAPLAR"').length, 6, 'karar, denetle, belirtec, iki calistir');
  for (const s of Object.values(SABIT)) assert.ok(metin.includes(s), s);
  assert.ok(!metin.includes('GH_TOKEN'), 'kişisel anahtar ve ortamla belirteç yok');
  assert.ok(!/node "\$EKIP" (?:karar|calistir|iptal|belirtec)[^\n]*\$belirtec/.test(metin), 'belirteç argümanda değil');
  // Ö2: üç kapsam; Ö1: iptal root'ta, yalnız root'un github-ekip.mjs'i, "/" dizininde, boş ortamla, belirteç stdin'den
  assert.ok(satirlar.includes('  case "$k_kapsam" in kapsam=okuma|kapsam=yazma|kapsam=yonetim) ;; *) ekip_red "karar satiri gecersiz" ;; esac'));
  assert.ok(satirlar.includes(`  printf '%s\\n' "$belirtec" | (cd / && exec env -i PATH="$EKIP_YOL" HOME=/root node "$EKIP" iptal) || :`));
  assert.ok(!/exec env -i[^\n]*calistir belirtecli/.test(metin), 'belirteçli calistir exec edilmez: root kabuğu çocuğu bekler');
  // şart 3: altı sinyal aynı yoldan; hiçbiri yok sayılmaz (trap '' çocuğa miras kalırdı)
  for (const s of ["trap 'ekip_ilet TERM' TERM; trap 'ekip_ilet INT' INT; trap 'ekip_ilet HUP' HUP", "trap 'ekip_ilet QUIT' QUIT; trap 'ekip_ilet USR1' USR1; trap 'ekip_ilet USR2' USR2",
    "trap 'gelen=QUIT' QUIT; trap 'gelen=USR1' USR1; trap 'gelen=USR2' USR2", "trap 'ekip_not QUIT' QUIT; trap 'ekip_not USR1' USR1; trap 'ekip_not USR2' USR2"]) assert.ok(satirlar.includes(`  ${s}`), s);
  assert.ok(!/^[^#\n]*\btrap\s+(?:''|"")/m.test(metin), "hiçbir sinyal yok sayılmaz (trap '')");
  // şart 5: calistir'a karar satırı olduğu gibi verilir
  assert.ok(metin.includes('node "$EKIP" calistir belirtecli "$karar" "$@" 0<&4 4<&- 3<<EOF &'));
  assert.ok(metin.includes('node "$EKIP" calistir belirtecsiz "$karar" "$@"'));
  assert.match(readFileSync(path.join(PI, 'bin', 'maestro-gh'), 'utf8'), /^exec \/usr\/bin\/sudo -n \/usr\/local\/sbin\/maestro-kimlikli gh "\$@"$/m);
  if (shVar) assert.equal(spawnSync('sh', ['-n', KIMLIKLI]).status, 0, 'sh -n');
});

// Sahte root ortamı: sahte id (0), setpriv (yetki bırakmadan çalıştırır, kaydeder), node (ön yüklemeyle; github-ekip dışındaki
// betikleri ÇALIŞTIRMAZ, yalnız kaydeder), gh (kendi ortamını döker). maestro-kimlikli'nin üç sabiti sınama yollarına çevrilir.
function kokKur() {
  const kok = geciciDizin();
  const bin = path.join(kok, 'bin');
  mkdirSync(bin);
  const kayit = path.join(kok, 'ag.jsonl'), setprivKayit = path.join(kok, 'setpriv.log'), nodeKayit = path.join(kok, 'node.log');
  writeFileSync(path.join(kok, 'pem'), anahtarlar().privateKey);
  const yukleme = pathToFileURL(onYukleme(kok, { kayit })).href;
  const yaz = (ad, icerik) => { writeFileSync(path.join(bin, ad), icerik); chmodSync(path.join(bin, ad), 0o755); };
  yaz('id', '#!/bin/sh\necho 0\n');
  yaz('setpriv', `#!/bin/sh\nprintf '%s\\n' "$*" >> '${setprivKayit}'\nwhile [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done\nshift\nexec "$@"\n`);
  yaz('node', `#!/bin/sh\nprintf '%s\\n' "$*" >> '${nodeKayit}'\ncase "$1" in\n  '${EKIP}') exec '${process.execPath}' --import '${yukleme}' "$@" ;;\n  *) exit 0 ;;\nesac\n`);
  const cocuk = path.join(kok, 'gh-cocuk.mjs');
  // sahte gh: ortamını ve GH_CONFIG_DIR/hosts.yml'yi döker; işaret dosyasına göre 5 ile çıkar, kendini SIGTERM'le öldürür,
  // üst sürecini (calistir) SIGKILL'le öldürür ya da sinyal gelene kadar bekler
  writeFileSync(cocuk, `import { writeFileSync, readFileSync, existsSync } from 'node:fs';
const KOK = ${JSON.stringify(kok)};
let proc = ''; try { proc = readFileSync('/proc/' + process.pid + '/environ', 'latin1'); } catch {}
let hosts = ''; try { hosts = readFileSync(process.env.GH_CONFIG_DIR + '/hosts.yml', 'utf8'); } catch {}
const isaret = (ad) => existsSync(KOK + '/' + ad);
const girdi = isaret('gh-stdin') ? readFileSync(0, 'utf8') : null;
writeFileSync(KOK + '/dokum-gh-' + process.pid + '.json', JSON.stringify({ argv: process.argv.slice(2), env: process.env, proc, hosts, ppid: process.ppid, girdi }));
if (isaret('gh-sinyal')) process.kill(process.pid, 'SIGTERM');
else if (isaret('gh-ebeveyni-oldur')) { process.kill(process.ppid, 'SIGKILL'); process.exitCode = 5; }
else if (isaret('gh-bekle')) setTimeout(() => {}, 30000);
else if (isaret('gh-kod')) process.exitCode = Number(readFileSync(KOK + '/gh-kod', 'utf8'));
else process.exitCode = 5;`);
  yaz('gh', `#!/bin/sh\nexec '${process.execPath}' '${cocuk}' "$@"\n`);
  // kullanıcı hesabı ve cihaz ayarları; ev, kasa yardımcılarının durduğu yer (içerikleri çalışmaz)
  const ev = path.join(kok, 'ev', 'kullanici');
  mkdirSync(path.join(ev, '.claude', 'bin'), { recursive: true });
  for (const ad of ['api.mjs', 'infisical.mjs']) writeFileSync(path.join(ev, '.claude', 'bin', ad), '// eski sürüm\n');
  yaz('getent', `#!/bin/sh\n[ "$*" = "passwd kullanici" ] || exit 2\necho 'kullanici:x:1000:1000:Deniz Akar,,,:${ev}:/bin/bash'\n`);
  const opsYaz = (degisen = {}) => writeFileSync(path.join(kok, 'ops.env'), Object.entries({ MAESTRO_KULLANICI: 'kullanici', MAESTRO_KUMELER: 's3, zabbix,GitHub',
    MAESTRO_SIR_AWS_ACCESS_KEY_ID: 'proje/s3/ACCESS_KEY', MAESTRO_SIR_AWS_SECRET_ACCESS_KEY: 'proje/s3/SECRET_KEY', MAESTRO_SIR_ZBX_TOKEN: 'proje/zabbix/API_TOKEN',
    MAESTRO_GITHUB_HESAPLAR: HESAPLAR, MAESTRO_GITHUB_BOT: BOT, MAESTRO_SIR_GITHUB_APP_ID: KASA.appId, MAESTRO_SIR_GITHUB_PRIVATE_KEY: KASA.pem, ...degisen })
    .filter(([, d]) => d !== null).map(([a, d]) => `${a}=${d}\n`).join(''));
  opsYaz();
  writeFileSync(path.join(kok, 'infisical.env'), `INFISICAL_UNIVERSAL_AUTH_CLIENT_ID=${SIR.id}\nINFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=${SIR.sir}\n`);
  let metin = readFileSync(KIMLIKLI, 'utf8');
  metin = metin.replace(SABIT.ekip, `EKIP=${EKIP}`).replace(SABIT.yol, `EKIP_YOL=${bin}:/usr/bin:/bin`).replace(SABIT.genel, `GENEL_YOL=${bin}:/usr/bin:/bin`)
    .replace(SABIT.kimlik, `KIMLIK=${path.join(kok, 'infisical.env')}`).replace(SABIT.ops, `OPS=${path.join(kok, 'ops.env')}`).replace(SABIT.sirlar, `SIRLAR=${path.join(kok, 'gizli.env')}`)
    // genel yolun root aşaması mutlak yollarla çağırır: setpriv ve node sahtelere çevrilir (/usr/bin/env gerçeği kalır)
    .replace(/\/usr\/bin\/setpriv(?=[\s"'])/g, `${bin}/setpriv`).replace(/\/usr\/bin\/node(?=[\s"'])/g, `${bin}/node`)
    .replace('/usr/bin/getent ', `${bin}/getent `);
  const betik = path.join(kok, 'maestro-kimlikli');
  writeFileSync(betik, metin);
  const ortam = { PATH: `${bin}:${process.env.PATH}`, TERM: 'dumb', HOME: kok, SUDO_USER: 'kullanici', EKIP_HESAPLAR: 'kotu', EKIP_BOT: 'Kotu <k@kotu.ornek>', MAESTRO_GITHUB_HESAPLAR: 'kotu' };
  const calis = (...a) => spawnSync('sh', [betik, ...a], { cwd: kok, encoding: 'utf8', env: ortam });
  const calisGirdi = (girdi, ...a) => spawnSync('sh', [betik, ...a], { cwd: kok, encoding: 'utf8', env: ortam, input: girdi });
  // arka planda çalıştırır; gh başlayınca (dökümü yazılınca) root kabuğuna (yalnız ona) sinyal gönderir
  const sinyalle = async (sinyal, ...a) => {
    const { spawn } = await import('node:child_process');
    const c = spawn('sh', [betik, ...a], { cwd: kok, env: ortam, stdio: ['ignore', 'pipe', 'pipe'] });
    let hata = '';
    c.stderr.on('data', (d) => { hata += d; });
    const bitti = new Promise((coz) => c.on('close', (kod, sinyal2) => coz({ status: kod, signal: sinyal2, stderr: hata })));
    for (let i = 0; i < 200 && !readdirSync(kok).some((f) => f.startsWith('dokum-gh-')); i++) await new Promise((r) => setTimeout(r, 50));
    assert.ok(readdirSync(kok).some((f) => f.startsWith('dokum-gh-')), 'gh başladı');
    c.kill(sinyal);
    return bitti;
  };
  const dokumler = (on) => readdirSync(kok).filter((f) => f.startsWith(`dokum-${on}-`)).map((f) => JSON.parse(readFileSync(path.join(kok, f), 'utf8')));
  const temizle = () => { for (const f of readdirSync(kok)) if (f.startsWith('dokum-') || f === 'ag.jsonl') rmSync(path.join(kok, f), { force: true }); };
  const satirlar = (f) => (existsSync(f) ? readFileSync(f, 'utf8').trim().split('\n') : []);
  return { kok, ev, bin, kayit, opsYaz, calis, calisGirdi, sinyalle, dokumler, temizle, setprivSatirlari: () => satirlar(setprivKayit), nodeSatirlari: () => satirlar(nodeKayit), agKaydi: () => satirlar(kayit).map((s) => JSON.parse(s)) };
}
const IPTAL = ['iptal', 'DELETE', '/installation/token'];
const iptaller = (k) => k.agKaydi().filter((x) => x.yontem === 'DELETE').map((x) => [x.kip, x.yontem, new URL(x.adres).pathname, x.yetki]);
const kokAtla = !LINUX ? 'root kabuğu akışı Linux içindir (sahte gh betiği ve /proc; Pi ve WSL\'de çalışır)' : (!shVar && 'sh yok');

test('uçtan uca root akışı: karar ve calistir kullanıcı olarak, belirtec root ve "/" dizininde; kimlik ve anahtar kullanıcının hiçbir sürecinde yok (B3)', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    const r = k.calis('gh', 'pr', 'list', '-R', 'ikinci-kurulus/portal.ornek.com');
    assert.equal(r.status, 5, r.stderr);
    const [karar] = k.dokumler('karar'), [belirtec] = k.dokumler('belirtec'), [calistir] = k.dokumler('calistir'), [gh] = k.dokumler('gh'), [iptal] = k.dokumler('iptal');
    assert.ok(karar && belirtec && calistir && gh && iptal, 'beş süreç de çalıştı');
    const pem = readFileSync(path.join(k.kok, 'pem'), 'utf8');
    const T = UCTAN;
    const yasak = [SIR.id, SIR.sir, SIR.appId, pem.split('\n')[5], 'INFISICAL_', 'PRIVATE KEY'];
    for (const [ad, d] of Object.entries({ karar, calistir, gh, belirtec, iptal })) {
      const metin = JSON.stringify(d.env) + JSON.stringify(d.argv) + d.proc;
      for (const s of yasak) assert.ok(!metin.includes(s), `${ad}: ${s.slice(0, 20)}`);
      assert.ok(d.proc.length > 0, `${ad}: /proc/<pid>/environ okundu`);
      // E1.3 ve Ö1: belirteç hiçbir sürecin ortamında ya da argümanında yok (calistir fd 3'ten, gh hosts.yml'den, iptal stdin'den alır)
      assert.ok(!metin.includes(T), `${ad}: belirteç ortamda/argümanda`);
    }
    assert.ok(!('GH_TOKEN' in gh.env), 'gh ortamında GH_TOKEN yok');
    assert.ok(gh.hosts.startsWith(`github.com:\n    oauth_token: "${T}"\n`), 'gh belirteci 0600 hosts.yml\'den okur (yeni biçim, kırpılmadan)');
    assert.ok(!existsSync(gh.env.GH_CONFIG_DIR), 'geçici gh dizini silindi');
    assert.deepEqual(gh.argv, ['pr', 'list', '-R', 'ikinci-kurulus/portal.ornek.com']);
    assert.equal(belirtec.cwd, '/');
    // sahte node bir sh betiği; sh kendi PWD'sini ekleyebilir (gerçek node ELF ikilisidir, eklemez)
    const anahtar = (d) => Object.keys(d.env).filter((x) => x !== 'PWD' && x !== 'OLDPWD').sort();
    assert.deepEqual(anahtar(belirtec), ['EKIP_HESAPLAR', 'EKIP_SIR_APP_ID', 'EKIP_SIR_PRIVATE_KEY', 'HOME', 'PATH']);
    assert.deepEqual([belirtec.env.EKIP_SIR_APP_ID, belirtec.env.EKIP_SIR_PRIVATE_KEY], [KASA.appId, KASA.pem], 'ortamda yalnız sırrın kasadaki yeri var');
    assert.deepEqual(belirtec.argv, ['belirtec', 'ikinci-kurulus', 'okuma', 'portal.ornek.com']);
    assert.deepEqual(anahtar(karar), ['EKIP_BOT', 'EKIP_HESAPLAR', 'HOME', 'LOGNAME', 'PATH', 'USER']);
    assert.equal(karar.env.EKIP_HESAPLAR, HESAPLAR, 'çağıranın EKIP_HESAPLAR değeri değil, ops.env');
    // Ö1: iptal root'un süreci (setpriv yok), "/" dizininde, boş ortam (PATH, HOME=/root), argüman yalnız "iptal"
    assert.equal(iptal.cwd, '/');
    assert.deepEqual(anahtar(iptal), ['HOME', 'PATH']);
    assert.equal(iptal.env.HOME, '/root');
    assert.deepEqual(iptal.argv, ['iptal']);
    const sp = k.setprivSatirlari();
    assert.equal(sp.length, 2, 'yalnız karar ve calistir yetki bırakır');
    assert.ok(sp.every((s) => s.startsWith('--reuid=kullanici --regid=1000 --init-groups -- node ')));
    assert.match(sp[0], / karar gh pr list -R ikinci-kurulus\/portal\.ornek\.com$/);
    assert.match(sp[1], / calistir belirtecli hesap=ikinci-kurulus belirtec=evet kapsam=okuma depo=portal\.ornek\.com gh pr list -R ikinci-kurulus\/portal\.ornek\.com$/);
    assert.ok(k.nodeSatirlari().includes(`${EKIP} iptal`), 'iptal yalnız github-ekip.mjs ile');
    const ag = k.agKaydi();
    assert.ok(ag.every((x) => x.redirect === 'error'));
    assert.deepEqual(ag.map((x) => [x.kip, x.yontem, new URL(x.adres).pathname]), [
      ['belirtec', 'POST', '/api/v1/auth/universal-auth/login'], ['belirtec', 'GET', '/api/v1/workspace'], ['belirtec', 'GET', '/api/v3/secrets/raw'],
      ['belirtec', 'GET', '/app/installations'], ['belirtec', 'POST', '/app/installations/7/access_tokens'], IPTAL]);
    assert.deepEqual(iptaller(k), [[...IPTAL, `Bearer ${T}`]]);
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı (4): yeni biçimli belirteç git yolunda uçtan uca: fd 3 -> calistir -> GH_TOKEN -> credential helper "password=" satırı; iptal', { skip: kokAtla || (!gitVar && 'git yok') }, () => {
  const k = kokKur();
  try {
    const gercekGit = spawnSync('sh', ['-c', 'command -v git'], { encoding: 'utf8' }).stdout.trim();
    const cikti = path.join(k.kok, 'git-kimlik.txt');
    // sahte git (yalnız bu sınamada): ls-remote yerine, ağa çıkmadan, AYNI ortamla gerçek git'in "credential fill"ini çalıştırır
    // (belirteçli ortamdaki credential.https://github.com.helper yanıt verir); öteki git çağrıları (karar) gerçek git'e gider
    writeFileSync(path.join(k.bin, 'git'), `#!/bin/sh\nfor a in "$@"; do\n  if [ "$a" = ls-remote ]; then\n    printf 'protocol=https\\nhost=github.com\\npath=ornek-kurulus/x.git\\n\\n' | '${gercekGit}' credential fill > '${cikti}' 2>&1\n    exit 6\n  fi\ndone\nexec '${gercekGit}' "$@"\n`);
    chmodSync(path.join(k.bin, 'git'), 0o755);
    const r = k.calis('git', 'ls-remote', 'https://github.com/ornek-kurulus/x');
    assert.equal(r.status, 6, r.stderr);
    const satirlar = readFileSync(cikti, 'utf8').split('\n');
    assert.ok(satirlar.includes('username=x-access-token'), satirlar.join(' | ').slice(0, 300));
    assert.ok(satirlar.includes(`password=${UCTAN}`), 'credential helper belirteci olduğu gibi verdi (390 karakter, "." ve "-")');
    assert.match(k.setprivSatirlari().at(-1), / calistir belirtecli hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=x git ls-remote https:\/\/github\.com\/ornek-kurulus\/x$/);
    for (const ad of ['karar', 'calistir', 'belirtec', 'iptal']) {
      const [d] = k.dokumler(ad);
      assert.ok(d, ad);
      assert.ok(!(JSON.stringify(d.env) + JSON.stringify(d.argv) + d.proc).includes(UCTAN), `${ad}: belirteç ortamda/argümanda yok`);
    }
    assert.deepEqual(iptaller(k), [[...IPTAL, `Bearer ${UCTAN}`]]);
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı (4): eski biçimli ve 2048 karakterlik (sınır) belirteç de uçtan uca geçer; heredoc, hosts.yml ve iptal kırpmaz', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    const UZUN = ('ghs_' + yeniBelirtec('sinir').repeat(6)).slice(0, 2048);
    assert.equal(UZUN.length, 2048);
    for (const T of [ESKI_BELIRTEC, UZUN]) {
      k.temizle();
      writeFileSync(path.join(k.kok, 'github-belirtec'), T);
      const r = k.calis('gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
      assert.equal(r.status, 5, r.stderr);
      const [gh] = k.dokumler('gh');
      assert.ok(gh.hosts.startsWith(`github.com:\n    oauth_token: "${T}"\n`), `${T.length}: hosts.yml`);
      assert.deepEqual(iptaller(k), [[...IPTAL, `Bearer ${T}`]], `${T.length}: iptal`);
    }
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı (3): GitHub kalıba uymayan belirteç döndürürse calistir ve gh çalışmaz; belirtec kipi onu iptal eder', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    for (const kotu of ['ghs_abc def12', '-ghs_abc12345', 'ghs_abc$(id)1', `ghs_${'x'.repeat(2045)}`]) {
      k.temizle();
      writeFileSync(path.join(k.kok, 'github-belirtec'), kotu);
      const r = k.calis('gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
      assert.equal(r.status, 1, kotu.slice(0, 20));
      assert.match(r.stderr, /^github-ekip belirtec: GitHub beklenmeyen biçimde belirteç döndürdü$/m);
      assert.match(r.stderr, /^maestro-kimlikli: GitHub belirteci alinamadi$/m);
      assert.deepEqual(k.dokumler('calistir'), []);
      assert.deepEqual(k.dokumler('gh'), []);
      assert.deepEqual(k.dokumler('iptal'), [], 'kabuk belirteç almadı: iptal kipi çalışmaz');
      assert.deepEqual(k.agKaydi().filter((x) => x.yontem === 'DELETE').map((x) => [x.kip, new URL(x.adres).pathname]), [['belirtec', '/installation/token']], 'belirteci belirtec kipi iptal etti');
    }
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı: karar satırı kalıba uymazsa durur; belirtec ve calistir hiç çalışmaz', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    for (const satir of ['hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=x fazla', 'hesap=ORNEK-KURULUS belirtec=evet kapsam=okuma depo=x',
      'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=x;id', 'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=x\nhesap=ornek-kurulus belirtec=evet kapsam=okuma depo=y',
      'hesap=ornek-kurulus belirtec=evet kapsam=root depo=x', '', 'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=', 'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=../x',
      'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=$(id)', 'hesap=ornek-kurulus belirtec=EVET kapsam=okuma depo=x', 'hesap=ornek-kurulus  belirtec=evet kapsam=okuma',
      'hesap=ornek-kurulus belirtec=evet kapsam=YONETIM depo=x', 'hesap=ornek-kurulus belirtec=evet kapsam=yonetimx depo=x', 'hesap=ornek-kurulus belirtec=evet kapsam=tam depo=x']) {
      writeFileSync(path.join(k.kok, 'bozuk-karar'), satir);
      const r = k.calis('gh', 'pr', 'list');
      assert.equal(r.status, 1, JSON.stringify(satir));
      assert.match(r.stderr, /karar satiri gecersiz/, JSON.stringify(satir));
    }
    assert.deepEqual(k.dokumler('belirtec'), []);
    assert.deepEqual(k.dokumler('calistir'), []);
    assert.deepEqual(k.dokumler('gh'), []);
    assert.deepEqual(k.dokumler('iptal'), [], 'belirteç alınmadıysa iptal de yok');
    assert.ok(k.setprivSatirlari().every((s) => / karar gh pr list$/.test(s)));
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı (şart 5): geçerli ama farklı karar satırı (kapsam ya da depo) calistir\'da reddedilir; gh çalışmaz, belirteç iptal edilir', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    for (const satir of ['hesap=ornek-kurulus belirtec=evet kapsam=yonetim depo=maestro', 'hesap=ornek-kurulus belirtec=evet kapsam=okuma depo=baska', 'hesap=ikinci-kurulus belirtec=evet kapsam=okuma depo=maestro']) {
      k.temizle();
      writeFileSync(path.join(k.kok, 'bozuk-karar'), satir + '\n');
      const r = k.calis('gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
      assert.equal(r.status, 1, satir);
      assert.match(r.stderr, /değişti/, satir);
      assert.equal(k.dokumler('belirtec').length, 1, 'root karar satırına göre belirteç aldı');
      assert.equal(k.dokumler('calistir').length, 1);
      assert.deepEqual(k.dokumler('gh'), [], 'gh çalışmadı');
      assert.deepEqual(iptaller(k), [[...IPTAL, `Bearer ${UCTAN}`]], 'belirteç iptal edildi');
    }
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı: kapsam=yonetim ve kapsam=yazma satırları kabul edilir; belirtec o kapsamla çağrılır (Ö2)', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    let r = k.calis('gh', 'repo', 'edit', 'ornek-kurulus/maestro', '--description', 'x');
    assert.equal(r.status, 5, r.stderr);
    assert.deepEqual(k.dokumler('belirtec')[0].argv.slice(0, 3), ['belirtec', 'ornek-kurulus', 'yonetim']);
    const post = () => k.agKaydi().filter((x) => x.yontem === 'POST' && x.adres.endsWith('access_tokens')).pop();
    assert.equal(post().govde, undefined, 'yonetim: gövdesiz');
    assert.equal(iptaller(k).length, 1);
    k.temizle();
    r = k.calis('gh', 'pr', 'merge', '5', '-R', 'ornek-kurulus/maestro');
    assert.equal(r.status, 5, r.stderr);
    assert.deepEqual(k.dokumler('belirtec')[0].argv, ['belirtec', 'ornek-kurulus', 'yazma', 'maestro']);
    assert.deepEqual(post().govde, { permissions: YAZMA, repositories: ['maestro'] });
    assert.equal(iptaller(k).length, 1);
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı: karar reddederse ve belirteç gerekmezse belirtec çalışmaz; sinyal ve çıkış kodu olduğu gibi döner', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    let r = k.calis('gh', 'auth', 'token');
    assert.equal(r.status, 1);
    assert.match(r.stderr, /maestro-gh: gh auth bu sarmalayıcıda kullanılamaz/);
    r = k.calis('git', '--yapan', 'X', '--version');
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /^git version /);
    assert.deepEqual(k.dokumler('belirtec'), [], 'belirteçsiz komutta belirtec hiç çalışmadı');
    assert.match(k.setprivSatirlari().at(-1), / calistir belirtecsiz hesap=ornek-kurulus belirtec=hayir kapsam=okuma depo=- git --yapan X --version$/);
    assert.deepEqual(k.dokumler('iptal'), [], 'belirteçsiz komutta iptal de yok');
    writeFileSync(path.join(k.kok, 'gh-sinyal'), '');
    r = k.calis('gh', 'pr', 'view', '5', '-R', 'ornek-kurulus/maestro');
    assert.equal(r.signal, 'SIGTERM', 'gh sinyalle bitti: zincir aynı sinyalle biter');
    assert.deepEqual(iptaller(k).map((x) => x.slice(0, 3)), [IPTAL], 'sinyalle bitişte de root iptal etti');
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı (Ö1): calistir SIGKILL ile ölse de belirteci root iptal eder; çağıran SIGKILL görür', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    writeFileSync(path.join(k.kok, 'gh-ebeveyni-oldur'), '');
    const r = k.calis('gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
    assert.equal(r.signal, 'SIGKILL', r.stderr);
    const [gh] = k.dokumler('gh'), [calistir] = k.dokumler('calistir');
    assert.ok(gh && calistir);
    assert.deepEqual(iptaller(k), [[...IPTAL, `Bearer ${UCTAN}`]], 'tek iptal, root\'tan');
    // bilinen sınır (BENIOKU): SIGKILL'de calistir geçici gh dizinini silemez; içindeki belirteç artık iptal edilmiştir
    rmSync(gh.env.GH_CONFIG_DIR, { recursive: true, force: true });
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

// şart 3: QUIT, USR1 ve USR2 de aynı yoldan (çocuğa TERM olarak iletilir: node USR1'de hata ayıklayıcı açar)
for (const sinyal of ['SIGTERM', 'SIGINT', 'SIGHUP', 'SIGQUIT', 'SIGUSR1', 'SIGUSR2']) {
  test(`root akışı (Ö1): root kabuğu ${sinyal} alırsa çocuğa iletir, belirteci iptal eder, aynı sinyalle çıkar`, { skip: kokAtla }, async () => {
    const k = kokKur();
    try {
      writeFileSync(path.join(k.kok, 'gh-bekle'), '');
      const r = await k.sinyalle(sinyal, 'gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
      assert.equal(r.signal, sinyal, r.stderr);
      assert.ok(!/Debugger listening/i.test(r.stderr), 'calistir\'da hata ayıklayıcı açılmadı');
      assert.deepEqual(iptaller(k), [[...IPTAL, `Bearer ${UCTAN}`]]);
      // gh (sinyalle) gerçekten bitti: süreç kalmadı
      const [gh] = k.dokumler('gh');
      assert.throws(() => process.kill(gh.ppid, 0), /ESRCH/, 'calistir kalmadı');
    } finally {
      rmSync(k.kok, { recursive: true, force: true });
    }
  });
}

test('root akışı: çocuk arka planda olsa da çağıranın girdisi (stdin) gh\'ye ulaşır; belirteç girdiye karışmaz', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    writeFileSync(path.join(k.kok, 'gh-stdin'), '');
    const r = k.calisGirdi('{"title":"girdi verisi"}\n', 'gh', 'api', 'repos/ornek-kurulus/maestro/issues', '--input', '-');
    assert.equal(r.status, 5, r.stderr);
    const [gh] = k.dokumler('gh');
    assert.equal(gh.girdi, '{"title":"girdi verisi"}\n');
    assert.equal(iptaller(k).length, 1);
    k.temizle();
    // girdi kapalıysa (</dev/null yerine kapalı fd 0) kabuk ölmez, gh boş girdi görür
    const kapali = spawnSync('sh', ['-c', `exec 0<&-; exec sh ${JSON.stringify(path.join(k.kok, 'maestro-kimlikli'))} gh pr list`], { cwd: k.kok, encoding: 'utf8', env: { PATH: `${k.bin}:${process.env.PATH}`, TERM: 'dumb', HOME: k.kok } });
    assert.equal(kapali.status, 5, kapali.stderr);
    assert.equal(k.dokumler('gh')[0].girdi, '');
    assert.equal(iptaller(k).length, 1);
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı (Ö1): iptal hatası yalnız uyarıdır; çıkış kodu değişmez', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    writeFileSync(path.join(k.kok, 'iptal-durum'), '500');
    const r = k.calis('gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
    assert.equal(r.status, 5);
    assert.match(r.stderr, /^github-ekip iptal: belirteç iptal edilemedi \(en geç 1 saatte kendiliğinden geçersizleşir\)$/m);
    assert.equal(iptaller(k).length, 1);
    rmSync(path.join(k.kok, 'iptal-durum'));
    k.temizle();
    // olağan çıkış kodları olduğu gibi: 0 (git --version belirteçsiz) ve 5 (gh)
    assert.equal(k.calis('gh', 'pr', 'list').status, 5);
    assert.equal(k.calis('git', '--version').status, 0);
    // 128'den büyük olağan çıkış kodu: iş denetimi sinyaline (147 STOP, 148 TSTP, 149 TTIN, 150 TTOU) çevrilip kabuğu durdurmaz
    for (const kod of [147, 148, 149, 150, 200, 255]) {
      writeFileSync(path.join(k.kok, 'gh-kod'), String(kod));
      const r = spawnSync('sh', [path.join(k.kok, 'maestro-kimlikli'), 'gh', 'pr', 'list'], { cwd: k.kok, encoding: 'utf8', timeout: 20000, env: { PATH: `${k.bin}:${process.env.PATH}`, TERM: 'dumb', HOME: k.kok } });
      assert.equal(r.error, undefined, `${kod}: kabuk durmadı`);
      assert.deepEqual([r.status, r.signal], [kod, null], String(kod));
    }
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı: öteki dört kip kasa yardımcısını çağırır; kasanın kimliği çalıştırılan komutun ortamından silinir', { skip: kokAtla }, () => {
  const SIL = '/usr/bin/env -u INFISICAL_UNIVERSAL_AUTH_CLIENT_ID -u INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET';
  const k = kokKur();
  try {
    for (const a of [['api', 'GET', 'chatwoot', '/x'], ['secret', 'check', 'proje'], ['hafiza', 'ara', 'x y'], ['zabbix', 'sorun']]) assert.equal(k.calis(...a).status, 0, a.join(' '));
    assert.deepEqual(k.nodeSatirlari(), [
      `${k.ev}/.claude/bin/api.mjs GET chatwoot /x`,
      `${k.ev}/.claude/bin/infisical.mjs check proje`,
      `${k.ev}/.claude/bin/infisical.mjs run --env AWS_ACCESS_KEY_ID=proje/s3/ACCESS_KEY --env AWS_SECRET_ACCESS_KEY=proje/s3/SECRET_KEY -- ${SIL} python3 /usr/local/lib/maestro/hafiza.py ara x y`,
      `${k.ev}/.claude/bin/infisical.mjs run --env ZBX_TOKEN=proje/zabbix/API_TOKEN -- ${SIL} python3 /usr/local/lib/maestro/zabbix.py sorun`,
    ]);
    // yerel ayar (TERM) setpriv'ten sonra kullanıcı olarak çalışan env'in argümanıdır; node mutlak yolla
    assert.ok(k.setprivSatirlari().every((s) => s.startsWith(`--reuid=kullanici --regid=1000 --init-groups -- /usr/bin/env TERM=dumb ${k.bin}/node ${k.ev}/.claude/bin/`)),
      k.setprivSatirlari().join(' | '));
    assert.equal(k.calis('baska').status, 2);
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

// ---------- ayarlar: hesaplar, bot, sırların yeri ----------

test('ayarla: hesap listesi ve bot; boşsa ya da biçim bozuksa 78; kalıba girmeyen ad adres denetimine sızmaz', () => {
  try {
    ek.ayarla({ hesaplar: ' Ornek-Kurulus ,,ikinci-kurulus,ornek-kurulus', bot: 'Deniz Akar <deniz@ornek.com>' });
    assert.deepEqual([ek.HESAPLAR, ek.VARSAYILAN_HESAP, ek.BOT_ADI, ek.BOT_EPOSTA], [['ornek-kurulus', 'ikinci-kurulus'], 'ornek-kurulus', 'Deniz Akar', 'deniz@ornek.com']);
    assert.deepEqual(ek.githubAdresi('https://github.com/Ikinci-Kurulus/X.git'), { sahip: 'ikinci-kurulus', ad: 'X', depo: 'x' });
    assert.equal(ek.githubAdresi('https://github.com/baskasi/x'), null);
    for (const [h, b] of [['', BOT], [undefined, BOT], [' , ', BOT], ['a.b', BOT], ['a|b', BOT], ['.*', BOT], ['-a', BOT], ['a-', BOT], ['a'.repeat(40), BOT], ['a b', BOT],
      ['a', 'yalnız ad'], ['a', 'Ad <eposta'], ['a', '<x@y>'], ['a', 'Ad\nB <x@y>'], ['a', 'Ad <x y@z>']]) {
      assert.throws(() => ek.ayarla({ hesaplar: h, bot: b }), (e) => e instanceof ek.EkipHatasi && e.kod === 78, `${h} | ${b}`);
    }
    assert.equal(ek.VARSAYILAN_HESAP, 'ornek-kurulus', 'geçersiz ayar öncekini değiştirmez');
  } finally {
    ek.ayarla({ hesaplar: HESAPLAR, bot: BOT });
  }
});

test('basvuruCoz ve infisicalOku: ortam, iç içe klasör; iki sır ayrı klasördeyse ikisi de okunur; yerel ya da bozuk başvuru kasaya gitmez', async () => {
  assert.deepEqual(ek.basvuruCoz('proje/github/APP_ID'), { proje: 'proje', ortam: 'prod', klasor: '/github', ad: 'APP_ID' });
  assert.deepEqual(ek.basvuruCoz('proje@dev/a/b-c/X'), { proje: 'proje', ortam: 'dev', klasor: '/a/b-c', ad: 'X' });
  assert.deepEqual(ek.basvuruCoz('proje/X'), { proje: 'proje', ortam: 'prod', klasor: '/', ad: 'X' });
  const cagrilar = [];
  const istek = async (y, a) => {
    cagrilar.push(new URL(a).searchParams.get('secretPath') ?? new URL(a).pathname);
    if (a.endsWith('/login')) return { durum: 200, govde: { accessToken: 't' } };
    if (a.endsWith('/workspace')) return { durum: 200, govde: { workspaces: [{ id: 'w', slug: 'proje' }] } };
    return { durum: 200, govde: { secrets: [{ secretKey: 'A', secretValue: 'kimlik' }, { secretKey: 'B', secretValue: 'anahtar' }] } };
  };
  const kimlik = { clientId: 'a', clientSecret: 'b' };
  assert.deepEqual(await ek.infisicalOku({ kimlik, basvurular: { appId: 'proje/bir/A', pem: 'proje/iki/B' }, istek }), { appId: 'kimlik', pem: 'anahtar' });
  assert.deepEqual(cagrilar, ['/api/v1/auth/universal-auth/login', '/api/v1/workspace', '/bir', '/iki']);
  cagrilar.length = 0;
  for (const b of [undefined, '', 'yerel:APP', 'proje', '../x/Y', 'proje/a b/C', 'proje//C']) {
    await assert.rejects(ek.infisicalOku({ kimlik, basvurular: { appId: b, pem: KASA.pem }, istek }), (e) => e instanceof ek.EkipHatasi && e.kod === 78, String(b));
  }
  assert.deepEqual(cagrilar, [], 'geçersiz başvuruda ağa çıkılmaz');
});

test('belirtec kipi, sırlar bu cihazda (yerel:<AD>): STDIN uygulama kimliği ve \\n kaçışlı anahtardır; kasaya hiç gidilmez', () => {
  const kok = geciciDizin();
  try {
    const kayit = path.join(kok, 'ag.jsonl'), pem = anahtarlar().privateKey;
    const yukleme = pathToFileURL(onYukleme(kok, { kayit })).href;
    const env = { PATH: process.env.PATH, ...EKIP_ORTAM, EKIP_SIR_APP_ID: 'yerel:GITHUB_APP_ID', EKIP_SIR_PRIVATE_KEY: 'yerel:GITHUB_PRIVATE_KEY', ...WIN };
    const calis = (girdi) => spawnSync(process.execPath, ['--import', yukleme, EKIP, 'belirtec', 'ornek-kurulus', 'okuma', 'maestro'], { cwd: kok, input: girdi, encoding: 'utf8', env });
    let r = calis(`${SIR.appId}\n${pem.trim().replace(/\n/g, '\\n')}\n`);
    assert.deepEqual([r.status, r.stdout, r.stderr], [0, UCTAN, '']);
    const adresler = () => readFileSync(kayit, 'utf8').trim().split('\n').map((s) => new URL(JSON.parse(s).adres).host);
    assert.ok(adresler().length >= 2 && adresler().every((h) => h === 'api.github.com'), adresler().join());
    rmSync(kayit);
    r = calis(`${SIR.appId}\n\n`);
    assert.deepEqual([r.status, r.stdout], [78, '']);
    assert.match(r.stderr, /gizli\.env içinde GitHub uygulama kimliği ya da özel anahtar yok/);
    assert.ok(!existsSync(kayit));
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('ayar yoksa karar 78 ile durur; bot yoksa commit 78, öteki komutlar kişisel kimliğe düşmez', { skip: !gitVar && 'git yok' }, () => {
  const kok = geciciDizin();
  try {
    const env = { PATH: process.env.PATH, HOME: kok, ...WIN };
    let r = spawnSync(process.execPath, [EKIP, 'karar', 'gh', 'pr', 'list'], { cwd: kok, encoding: 'utf8', env });
    assert.deepEqual([r.status, r.stdout], [78, '']);
    assert.match(r.stderr, /^maestro-gh: GitHub kimliği ayarlanmamış/);
    spawnSync('git', ['init', '-q', kok]);
    writeFileSync(path.join(kok, '.gitconfig'), '[user]\n\tname = Deniz Akar\n\temail = deniz@ornek.com\n');
    const calis = (...a) => spawnSync(process.execPath, [EKIP, 'calistir', 'belirtecsiz', 'hesap=ornek-kurulus belirtec=hayir kapsam=okuma depo=-', 'git', ...a],
      { cwd: kok, encoding: 'utf8', env: { ...env, EKIP_HESAPLAR: HESAPLAR } });
    r = calis('commit', '--allow-empty', '-m', 'x');
    assert.equal(r.status, 78, r.stderr);
    assert.match(r.stderr, /MAESTRO_GITHUB_BOT/);
    assert.equal(calis('status').status, 0, 'okuma çalışır');
    r = calis('tag', '-a', 'v1', '-m', 'x');
    assert.notEqual(r.status, 0);
    assert.equal(temizCikti(r.stdout + r.stderr, 'deniz@ornek.com'), true, 'kişisel kimlik kullanılmadı');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});
const temizCikti = (metin, ...yok) => yok.every((s) => !metin.includes(s));

test('root akışı: GitHub kümesi kapalıysa ya da sırlar iki ayrı yerdeyse 78; hiçbir süreç başlamaz', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    for (const [ayar, kalip] of [[{ MAESTRO_KUMELER: 's3' }, /GitHub kimliği ayarlanmamış/], [{ MAESTRO_GITHUB_HESAPLAR: null }, /GitHub kimliği ayarlanmamış/],
      [{ MAESTRO_SIR_GITHUB_APP_ID: 'yerel:GITHUB_APP_ID' }, /aynı yerde/], [{ MAESTRO_SIR_GITHUB_PRIVATE_KEY: null }, /aynı yerde/], [{ MAESTRO_SIR_GITHUB_APP_ID: 'a b;c' }, /başvurusu geçersiz/]]) {
      k.opsYaz(ayar);
      const r = k.calis('gh', 'pr', 'list');
      assert.equal(r.status, 78, JSON.stringify(ayar) + r.stderr);
      assert.match(r.stderr, kalip);
    }
    assert.deepEqual([k.nodeSatirlari(), k.setprivSatirlari()], [[], []]);
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

test('root akışı, kasasız kurulum: sırlar gizli.env\'den; anahtar kullanıcının hiçbir sürecinde, hiçbir argümanda yok; dosya yoksa 78', { skip: kokAtla }, () => {
  const k = kokKur();
  try {
    k.opsYaz({ MAESTRO_SIR_GITHUB_APP_ID: null, MAESTRO_SIR_GITHUB_PRIVATE_KEY: 'yerel:GITHUB_PRIVATE_KEY' });
    rmSync(path.join(k.kok, 'infisical.env'));
    let r = k.calis('gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
    assert.equal(r.status, 78, r.stderr);
    assert.match(r.stderr, /gizli\.env yok/);
    const pem = readFileSync(path.join(k.kok, 'pem'), 'utf8').trim();
    writeFileSync(path.join(k.kok, 'gizli.env'), `# yerel sırlar\nBASKA_SIR=gorunmesin-91\nGITHUB_APP_ID=${SIR.appId}\nGITHUB_PRIVATE_KEY="${pem.replace(/\n/g, '\\n')}"\n`);
    k.temizle();
    r = k.calis('gh', 'pr', 'list', '-R', 'ornek-kurulus/maestro');
    assert.equal(r.status, 5, r.stderr);
    assert.ok(k.agKaydi().every((x) => new URL(x.adres).host === 'api.github.com'));
    for (const d of [...k.dokumler('karar'), ...k.dokumler('calistir'), ...k.dokumler('gh'), ...k.dokumler('belirtec')]) {
      const metin = JSON.stringify([d.argv, d.env, d.proc]);
      for (const s of [SIR.appId, pem.split('\n')[5], 'gorunmesin-91']) assert.ok(!metin.includes(s), d.kip);
    }
    assert.ok(!k.nodeSatirlari().join('\n').includes(pem.split('\n')[5]) && !k.setprivSatirlari().join('\n').includes(SIR.appId));
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

// ---------- itme denetimi (MAESTRO_ITME_DENETIMI) ----------

/** Yerel klon (uzak depo adresi github, ağa çıkılmaz) ve denetim programları. Program argümanını, ortamını, dizinini döker. */
function itmeKur(kok) {
  const klon = path.join(kok, 'klon dizini');
  mkdirSync(path.join(klon, 'alt'), { recursive: true });
  const g = (...a) => assert.equal(spawnSync('git', ['-C', klon, ...a], { encoding: 'utf8' }).status, 0, a.join(' '));
  g('init', '-q', '-b', 'ana');
  g('remote', 'add', 'origin', 'https://github.com/ornek-kurulus/maestro.git');
  g('-c', 'user.name=x', '-c', 'user.email=x@ornek.com', 'commit', '-q', '--allow-empty', '-m', 'ilk');
  const program = (ad, govde, kip = 0o755) => {
    const y = path.join(kok, ad);
    writeFileSync(y, `#!/bin/sh\n{ printf '%s\\n' "$#" "$1" "$(pwd)"; env; } > '${kok}/denetim-dokum'\n[ -t 0 ] || cat > '${kok}/denetim-girdi'\n${govde}\n`);
    chmodSync(y, kip);
    return y;
  };
  return { klon: realpathSync(klon), program, dokum: () => (existsSync(`${kok}/denetim-dokum`) ? readFileSync(`${kok}/denetim-dokum`, 'utf8').trim().split('\n') : null) };
}

test('itmeDenetle: <yol> <klonun kökü>; "/" dizininde, girdisi kapalı, ortamında belirteç ve EKIP_* yok; yalnız çıkış 0 kabul', { skip: (!LINUX && 'POSIX içindir') || (!gitVar && 'git yok') }, async () => {
  const kok = geciciDizin();
  try {
    const { klon, program, dokum } = itmeKur(kok);
    assert.equal(ek.DENETIM_SURESI, 120000);
    const kos = (yol, args, ek2 = {}) => ek.itmeDenetle(args, { cwd: klon, ...ek2, ortam: { PATH: process.env.PATH, HOME: kok, USER: 'kullanici', LANG: 'C.UTF-8', GH_TOKEN: 'gorunmesin-1',
      EKIP_HESAPLAR: HESAPLAR, EKIP_ITME_DENETIMI: yol } });
    const gecen = program('gecen', 'exit 0');
    for (const [args, cwd] of [[['push'], klon], [['push', 'origin', 'ana'], path.join(klon, 'alt')], [['-C', klon, 'push'], kok], [['-C', kok, '-C', 'klon dizini/alt', '--no-pager', 'push', '--force'], '/'],
      [['--yapan', 'X', '--hesap', 'ornek-kurulus', 'push'], klon]]) {
      rmSync(`${kok}/denetim-dokum`, { force: true });
      await kos(gecen, args, { cwd });
      const [sayi, arg, dizin, ...ortam] = dokum();
      assert.deepEqual([sayi, arg, dizin], ['1', klon, '/'], args.join(' '));
      assert.deepEqual(ortam.map((s) => s.split('=')[0]).filter((a) => !['PWD', 'OLDPWD', '_', 'SHLVL'].includes(a)).sort(),
        ['GIT_CONFIG_GLOBAL', 'GIT_CONFIG_NOSYSTEM', 'GIT_TERMINAL_PROMPT', 'HOME', 'LANG', 'PATH', 'USER']);
      assert.equal(readFileSync(`${kok}/denetim-girdi`, 'utf8'), '');
    }
    // çalışma ağacı olmayan klon: deponun kendisi
    const bare = path.join(realpathSync(kok), 'bare.git');
    spawnSync('git', ['clone', '-q', '--bare', klon, bare]);
    spawnSync('git', ['-C', bare, 'remote', 'set-url', 'origin', 'https://github.com/ornek-kurulus/maestro.git']);
    await kos(gecen, ['push'], { cwd: bare });
    assert.equal(dokum()[1], bare);
    const kalir = (yol, kalip, ek2) => assert.rejects(kos(yol, ['push'], ek2), (e) => e instanceof ek.EkipHatasi && e.kod === 1 && kalip.test(e.message) && /; itme yapılmadı$/.test(e.message) && !e.message.includes('\n'));
    await kalir(program('kalan', 'exit 1'), /geçmedi \(çıkış 1\)/);
    await kalir(program('yetmissekiz', 'exit 78'), /geçmedi \(çıkış 78\)/);
    await kalir(program('olen', 'kill -TERM $$'), /geçmedi \(sinyal SIGTERM\)/);
    await kalir(path.join(kok, 'yok'), /çalıştırılamadı \(ENOENT\)/);
    await kalir(program('izinsiz', 'exit 0', 0o644), /çalıştırılamadı \(EACCES\)/);
    await kalir(kok, /çalıştırılamadı \(EACCES\)/);
    for (const y of ['1', '0', 'gecen', './gecen', `${gecen}/`]) await kalir(y, /mutlak yol olmalı/);
    // programın klonun kökünden göremeyeceği itme: program hiç çalışmadan durur
    const git = (...a) => { const r = spawnSync('git', ['-C', klon, '-c', 'user.name=x', '-c', 'user.email=x@ornek.com', ...a], { encoding: 'utf8' }); assert.equal(r.status, 0, r.stderr); return r.stdout.trim(); };
    const ilk = git('rev-parse', 'HEAD'), disarida = git('commit-tree', '-m', 'baska gecmis', `${ilk}^{tree}`);
    git('update-ref', 'refs/remotes/arsiv/main', disarida);
    git('update-ref', 'refs/stash', disarida);
    git('branch', 'is'); git('tag', '-a', '-m', 'v', 'v1');
    const TANIMLI = 'https://github.com/ornek-kurulus/maestro', BASKA = 'https://github.com/ornek-kurulus/baska-depo';
    for (const [args, kalip] of [[[BASKA, 'HEAD:ana'], /uzak depo olarak tanımlı değil/], [[`--repo=${BASKA}`], /tanımlı değil/], [['--repo=origin', BASKA], /tanımlı değil/], [['--mirror'], /--mirror/],
      [['origin', `${disarida}:refs/heads/x`], /hiçbir dalda/], [['origin', 'arsiv/main:ana'], /hiçbir dalda/], [['origin', '+refs/stash:refs/heads/x'], /hiçbir dalda/],
      [['origin', 'refs/remotes/*:refs/heads/*'], /hiçbir dalda/], [['origin', 'refs/*:refs/*'], /hiçbir dalda/], [['origin', 'is', 'arsiv/main'], /hiçbir dalda/], [['origin', 'yok'], /hiçbir dalda/]]) {
      rmSync(`${kok}/denetim-dokum`, { force: true });
      await assert.rejects(kos(gecen, ['push', ...args]), (e) => e.kod === 1 && kalip.test(e.message) && /göremez .*; itme yapılmadı$/.test(e.message), args.join(' '));
      assert.equal(dokum(), null, args.join(' '));
    }
    for (const args of [[TANIMLI, 'HEAD:ana'], ['-u', 'origin', 'is'], ['origin', '+is:baska'], ['origin', `${ilk}:refs/heads/x`], ['origin', 'refs/tags/v1'], ['origin', 'tag', 'v1'], ['origin', ':eski'],
      ['origin', '--delete', 'yerelde-yok'], ['--all'], ['--tags', 'origin'], ['origin', 'refs/heads/*:refs/heads/*']]) await kos(gecen, ['push', ...args]);
    // süre: alt süreciyle birlikte öldürülür, TERM'i yok sayan program da
    const basla = performance.now();
    await kalir(program('uzun', `trap '' TERM; sleep 41.5 & echo $! > '${kok}/alt-pid'; wait; exit 0`), /0\.5 saniyede bitmedi/, { sure: 500 });
    assert.ok(performance.now() - basla < 5000);
    const pid = readFileSync(`${kok}/alt-pid`, 'utf8').trim();
    await new Promise((r) => setTimeout(r, 100));
    let durum = 'Z'; try { durum = readFileSync(`/proc/${pid}/stat`, 'latin1').replace(/^.*\) /, '')[0]; } catch { /* yok */ }
    assert.equal(durum, 'Z', 'alt süreç de öldü');
  } finally {
    rmSync(kok, { recursive: true, force: true });
  }
});

test('root akışı, itme denetimi: push belirteci ancak denetim geçerse üretilir; öteki komutlar ve gh denetlenmez; takma ad kaçış yolu değil', { skip: kokAtla || (!gitVar && 'git yok') }, () => {
  const k = kokKur();
  try {
    const { klon, program, dokum } = itmeKur(k.kok);
    // sahte git: ağa giden komut çalışmaz, kaydedilir; ötekiler gerçek git
    const gercek = spawnSync('sh', ['-c', 'command -v git'], { encoding: 'utf8' }).stdout.trim();
    writeFileSync(path.join(k.bin, 'git'), `#!/bin/sh\nfor a in "$@"; do case "$a" in push|fetch) printf '%s\\n' "$*" >> '${k.kok}/git-ag.log'; exit 5 ;; esac; done\nexec '${gercek}' "$@"\n`);
    chmodSync(path.join(k.bin, 'git'), 0o755);
    const itmeler = () => (existsSync(`${k.kok}/git-ag.log`) ? readFileSync(`${k.kok}/git-ag.log`, 'utf8').trim().split('\n') : []);
    const kos = (denetim, ...a) => {
      for (const f of ['git-ag.log', 'denetim-dokum', 'node.log']) rmSync(path.join(k.kok, f), { force: true });
      k.temizle();
      k.opsYaz({ MAESTRO_ITME_DENETIMI: denetim });
      const r = k.calis(...a);
      return { ...r, kipler: k.nodeSatirlari().map((s) => s.split(' ')[1]), itme: itmeler().length, denetlendi: !!dokum() };
    };
    const HEPSI = ['karar', 'belirtec', 'calistir', 'iptal'], push = ['git', '--yapan', 'X', '-C', klon, 'push', 'origin', 'ana'];
    // boş: denetim yok (bugünkü davranış)
    for (const bos of [null, '']) {
      const r = kos(bos, ...push);
      assert.deepEqual([r.status, r.kipler, r.itme, r.denetlendi], [5, HEPSI, 1, false], r.stderr);
    }
    const gecen = program('gecen', 'echo tarandi; echo uyari >&2; exit 0'), kalan = program('kalan', 'echo "ozel bilgi: dosya:3"; echo ayrinti >&2; exit 1');
    let r = kos(gecen, ...push);
    assert.deepEqual([r.status, r.kipler, r.itme, r.stdout, r.stderr], [5, ['karar', 'denetle', 'belirtec', 'calistir', 'iptal'], 1, 'tarandi\n', 'uyari\n']);
    assert.equal(dokum()[1], klon);
    const metin = JSON.stringify(k.dokumler('denetle')) + dokum().join('\n');
    for (const s of [SIR.id, SIR.sir, SIR.appId, UCTAN, 'PRIVATE KEY']) assert.ok(!metin.includes(s), 'denetimde sır yok');
    assert.ok(k.setprivSatirlari().some((s) => / denetle git /.test(s)), 'kullanıcı kimliğiyle');
    r = kos(kalan, ...push);
    assert.deepEqual([r.status, r.kipler, r.itme, r.stdout, r.stderr], [1, ['karar', 'denetle'], 0, 'ozel bilgi: dosya:3\n', 'ayrinti\nmaestro-git: itme denetimi geçmedi (çıkış 1); itme yapılmadı\n']);
    for (const [yol, kalip] of [[path.join(k.kok, 'yok'), /ENOENT/], ['1', /mutlak yol olmalı/]]) {
      r = kos(yol, ...push);
      assert.deepEqual([r.status, r.kipler, r.itme], [1, ['karar', 'denetle'], 0], yol);
      assert.match(r.stderr, kalip);
      assert.equal(r.stderr.trim().split('\n').length, 1);
    }
    // push dışındakiler ve gh: denetlenmez, okuma belirteciyle ya da belirteçsiz sürer
    r = kos(kalan, 'git', '-C', klon, 'fetch');
    assert.deepEqual([r.status, r.kipler, r.denetlendi], [5, HEPSI, false], r.stderr);
    assert.match(k.nodeSatirlari().find((s) => / belirtec /.test(s)), / belirtec ornek-kurulus okuma maestro$/);
    assert.deepEqual(kos(kalan, 'git', '-C', klon, 'status').kipler, ['karar', 'calistir']);
    assert.deepEqual(kos(kalan, 'gh', 'pr', 'create', '-R', 'ornek-kurulus/maestro').kipler, HEPSI);
    // takma ad: seçenekle, depo ayarıyla; yerleşik komutun adı takma adla değişmez
    spawnSync(gercek, ['-C', klon, 'config', 'alias.x', 'push']);
    for (const a of [['-c', 'alias.x=push', 'x'], ['--config-env=alias.x=HOME', 'x'], ['-C', klon, 'x'], ['-C', klon, 'send-pack'], ['-C', klon, 'subtree', 'push'], ['-C', klon, 'fetch', '--upload-pack=x']]) {
      r = kos(gecen, 'git', ...a);
      assert.deepEqual([r.status, r.kipler, r.itme], [1, ['karar'], 0], a.join(' '));
    }
  } finally {
    rmSync(k.kok, { recursive: true, force: true });
  }
});

// ---------- kabuk sarmalayıcıları ve izin listesi ----------

test('maestro-git: MAESTRO_YAPAN sudo ortam silmesinden --yapan argümanıyla geçer', { skip: !shVar && 'sh yok' }, () => {
  const dizin = geciciDizin();
  try {
    const sudo = path.join(dizin, 'sudo');
    writeFileSync(sudo, '#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done\n');
    chmodSync(sudo, 0o755);
    // sudo mutlak yolla çağrılır (PATH'ten aranmaz): kopyada sahte sudo'ya çevrilir
    const metin = readFileSync(path.join(PI, 'bin', 'maestro-git'), 'utf8');
    assert.equal(metin.split('exec /usr/bin/sudo -n ').length, 2);
    const kopya = path.join(dizin, 'maestro-git');
    writeFileSync(kopya, metin.replace('exec /usr/bin/sudo -n ', `exec '${sudo.replace(/\\/g, '/')}' -n `));
    const calis = (yapan) => {
      const env = { ...process.env, PATH: dizin + path.delimiter + process.env.PATH };
      delete env.MAESTRO_YAPAN;
      if (yapan !== undefined) env.MAESTRO_YAPAN = yapan;
      const r = spawnSync('sh', [kopya, 'commit', '-m', 'iki sözcük'], { env, encoding: 'utf8' });
      assert.equal(r.status, 0, r.stderr);
      return r.stdout.replace(/\r/g, '').trimEnd().split('\n');
    };
    assert.deepEqual(calis('Harun Sezer'), ['-n', '/usr/local/sbin/maestro-kimlikli', 'git', '--yapan', 'Harun Sezer', 'commit', '-m', 'iki sözcük']);
    assert.deepEqual(calis(undefined), ['-n', '/usr/local/sbin/maestro-kimlikli', 'git', '--yapan', 'Maestro', 'commit', '-m', 'iki sözcük']);
  } finally {
    rmSync(dizin, { recursive: true, force: true });
  }
});

test('settings.json: maestro-git için kartsız ya da "ask" kuralı yok; maestro-gh kuralları değişmedi', () => {
  const ayar = JSON.parse(readFileSync(path.join(PI, 'calisma-alani', '.claude', 'settings.json'), 'utf8'));
  const { allow, ask = [], deny = [] } = ayar.permissions;
  assert.deepEqual(allow.filter((s) => s.includes('maestro-git')), []);
  assert.deepEqual(ask.filter((s) => s.includes('maestro-git')), []);
  assert.deepEqual(deny.filter((s) => s.includes('maestro-git')), ['Bash(maestro-git *--output*)']);
  assert.deepEqual(allow.filter((s) => s.startsWith('Bash(maestro-gh ')), ['repo list', 'repo view', 'pr list', 'pr view', 'pr checks', 'pr diff', 'issue list',
    'issue view', 'run list', 'run view', 'release list', 'release view', 'search', 'workflow list', 'workflow view'].map((s) => `Bash(maestro-gh ${s}:*)`));
});

test('settings.json: izin eşleyicisine göre (lib/izin_kalibi.py) her maestro-git biçimi kart ister', { skip: !PY && 'python yok' }, () => {
  const komutlar = {
    kartli: ['maestro-git status', 'maestro-git log --oneline -5', 'maestro-git diff HEAD~1', 'maestro-git fetch', 'maestro-git pull',
      'maestro-git clone https://github.com/ikinci-kurulus/portal.ornek.com gecici/portal', 'maestro-git branch --list', 'maestro-git remote -v',
      'maestro-git remote -v add kotu https://kotu.ornek/x', 'maestro-git clone --template=gecici/s https://github.com/ornek-kurulus/x gecici/x',
      'maestro-git commit -m x', 'maestro-git push', 'maestro-git -C gecici/x pull', 'maestro-git credential fill'],
    kartsiz: ['maestro-gh pr list --hesap ikinci-kurulus', 'maestro-gh run list -w ci.yml'],
    ret: ['maestro-git log --output=/tmp/x', 'maestro-git diff --output=hafiza/x'],
  };
  const betik = `import json, sys; sys.path.insert(0, ${JSON.stringify(BURA)}); import izin_kalibi as ik
k = ik.dosyadan(${JSON.stringify(path.join(PI, 'calisma-alani', '.claude', 'settings.json'))})
print(json.dumps({c: ik.karar(c, k)[0] for c in json.load(sys.stdin)}))`;
  const r = spawnSync(PY, ['-c', betik], { input: JSON.stringify(Object.values(komutlar).flat()), encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  const sonuc = JSON.parse(r.stdout);
  for (const [beklenen, liste] of Object.entries(komutlar)) for (const c of liste) assert.equal(sonuc[c], beklenen, c);
});
