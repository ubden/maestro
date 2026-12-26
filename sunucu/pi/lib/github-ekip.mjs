#!/usr/bin/env node
// Ekibin GitHub App kimliğiyle gh ve git: maestro-gh ve maestro-git'in arkasındaki sarmalayıcı. Bağımlılık yok (Node yerleşikleri).
// Ayarlar /etc/maestro/ops.env'dedir; root kabuğu okuyup boş ortamlı sürece verir (çağıranın ortamından gelmez):
//   EKIP_HESAPLAR  MAESTRO_GITHUB_HESAPLAR: izinli GitHub hesapları ve kuruluşları, virgüllü; ilki varsayılandır
//   EKIP_BOT       MAESTRO_GITHUB_BOT: commit'in yazarı ve işleyeni, "Ad <eposta>"
//   EKIP_ITME_DENETIMI  yalnız denetle kipinde: MAESTRO_ITME_DENETIMI, push'tan önce çalışan programın mutlak yolu
//   EKIP_SIR_APP_ID, EKIP_SIR_PRIVATE_KEY   yalnız belirtec kipinde: iki sırrın başvurusu (kasa yolu ya da yerel:<AD>)
// Pi'de /usr/local/lib/maestro/github-ekip.mjs (root'un dosyası). sbin/maestro-kimlikli (root) "gh" ve "git" kiplerinde ayrı
// süreçler açar; kasanın kimliği ve App'in özel anahtarı kullanıcının hiçbir sürecine (ortam, argüman, dosya) girmez:
//   1. karar     (kullanıcı, boş ortam, sır yok):  node github-ekip.mjs karar gh|git [--yapan <ad>] [--hesap <hesap>] <argümanlar>
//      Argümanları ve depo ayarını (git'te ve belirteçli gh'de bulunulan depo) denetler; reddederse Türkçe ileti ve sıfırdan farklı çıkış. Kabul ederse STDOUT'a TEK
//      satır: "hesap=<hesap> belirtec=<evet|hayir> kapsam=<okuma|yazma|yonetim> depo=<ad|->". Root kabuğu bu satırı sıkı
//      kalıpla denetler; kullanıcının başka hiçbir girdisi root sürece geçmez.
//      denetle   (kullanıcı, boş ortam; yalnız git push'ta ve EKIP_ITME_DENETIMI doluyken):  node github-ekip.mjs denetle git <argümanlar>
//      Programı klonun köküyle çalıştırır. 0 dışındaki her sonuçta çıkış 1: belirteç üretilmez, itme olmaz.
//   2. belirtec  (root, "/" dizininde, boş ortam):  node github-ekip.mjs belirtec <hesap> <kapsam> <depo|->
//      Sırlar kasadaysa (Infisical) STDIN'den kasanın kimliği gelir (iki satır: istemci kimliği, sır; kabuk /etc/maestro/
//      infisical.env'den okur), App'in kimliğini ve özel anahtarını kendisi okur. Sırlar bu cihazdaysa (yerel:<AD>) STDIN'in iki
//      satırı uygulama kimliği ve özel anahtardır (/etc/maestro/gizli.env; anahtarda satır sonları \\n yazılır). Hesap
//      EKIP_HESAPLAR'da yoksa durur. RS256 JWT imzalar, kurulum belirtecini alır ve STDOUT'a
//      yalnız belirteci yazar. Kapsam: okuma (OKUMA_IZINLERI) ve yazma (YAZMA_IZINLERI) belirli izinlerle ve depo biliniyorsa
//      yalnız o depoya; yonetim App'in bütün izinleriyle. İstenen izin App'te yoksa GitHub 422 döner: kapsam genişletilmez.
//   3. calistir  (kullanıcı, boş ortam; root kabuğunun ÇOCUĞU):  node github-ekip.mjs calistir belirtecli|belirtecsiz "<karar satırı>" gh|git <argümanlar>
//      Kararı yeniden verir ve 1. adımın satırıyla TAMAMINI karşılaştırır (arada değişen ayar, kapsam ya da depo yakalanır),
//      belirteci fd 3'ten okur (argüman ya da ortamla değil). gh'ye belirteç
//      ortamla DEĞİL, her çağrıda açılan 0700 GH_CONFIG_DIR'deki 0600 hosts.yml ile verilir (--jq'nun $ENV/env'i ve --template
//      görmez); git'e GH_TOKEN + credential helper ile. Çıkış kodu ya da sinyal olduğu gibi döner. Bu süreç belirteci İPTAL ETMEZ.
//   4. iptal     (root, "/" dizininde, boş ortam):  node github-ekip.mjs iptal   (belirteç STDIN'den)
//      Root kabuğu 3. adımı çocuk olarak bekler; çocuk nasıl biterse bitsin (olağan çıkış, sinyal, SIGKILL) ve kabuk TERM, INT,
//      HUP, QUIT, USR1 ya da USR2 alsa da belirteci bu kiple kendisi iptal eder (DELETE /installation/token). İptal kullanıcının
//      süreçlerine bağlı değildir.
//   Belirteç gerekmeyen komutta 2. ve 4. adım hiç çalışmaz. 2. adımın Infisical ve GitHub kısımları ile 4. adım, yalnız geçici
//   bağlantı hatasında adım başına en çok bir kez yinelenir (aşağıda "geçici bağlantı hatası"; süre sınırı bugünküyle aynı).
// gh kapsamı varsayılan rettir: yalnız GH_OKUMA'da açıkça yazılan biçim okuma, GH_YAZMA'dakiler yazma, geri kalan HER şey yonetim.
// git: belirteç YALNIZ clone, fetch, pull, push ve ls-remote'a verilir (credential helper ile; adrese ya da .git/config'e
// yazılmaz). Belirteçli komutta genel/sistem git ayarı ve öznitelik dosyaları kapalı, depo ayarı izin listesiyle denetlenir,
// uzak depo https://github.com/<izinli hesap>/... olmak zorundadır, clone hedefi ~/depolar ya da /tmp altındadır; kısmi klon
// (--filter) yoktur. Yazar ve işleyen bottur; "commit" iletisine sarmalayıcı tek bir "Yapan: <ad>" satırı yazar (bilgi notudur,
// kimlik kanıtı değildir). gh: auth, extension, alias, config ... ve --web (kısa gruplarda da) reddedilir; belirteçli gh komutu
// bir depo içinde çalışıyorsa o deponun ayarı da git'teki gibi denetlenir (gh'nin açtığı git o depoda belirteçle çalışabilir).
// Kurulum belirteci bir kullanıcı değildir: "gh api user" ve /user uçları 403 verir; kurulumun gördüğü depolar için
// "gh api /installation/repositories".
import { spawn, spawnSync } from 'node:child_process';
import crypto from 'node:crypto';
import { closeSync, existsSync, lstatSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, statSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Ayarlar: ayarla() doldurur (komut satırında ortamdan, ayarOku). İçe aktaranlar canlı bağlamayı görür.
export let HESAPLAR = Object.freeze([]);
export let VARSAYILAN_HESAP = '';
export let BOT_ADI = '';
export let BOT_EPOSTA = '';
let GITHUB_ADRES = /^(?!)/;
const KAPALI_KOD = 78;   // küme kapalı ya da ayarı eksik (ayar.py KAPALI_KOD)
const HESAP_KALIBI = /^[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?$/;
// Kasa (Infisical): istek biçimleri ~/.claude/bin/infisical.mjs ile aynı.
export const INFISICAL_ADRES = 'https://app.infisical.com';
const KASA_ORTAMI = 'prod';   // başvuruda @ortam yoksa
// Belirteç kapsamları. okuma: yalnız okuma izinleri. yazma: olağan yazma (içerik, PR, issue, actions, checks, statuses, iş akışı
// dosyası); depo yönetimi, secrets, kuruluş ayarı YOK. yonetim: istek gövdesi yok, App'in bütün izinleri ve bütün depoları.
export const KAPSAMLAR = Object.freeze(['okuma', 'yazma', 'yonetim']);
export const OKUMA_IZINLERI = Object.freeze({
  contents: 'read', metadata: 'read', pull_requests: 'read', issues: 'read', actions: 'read', checks: 'read', statuses: 'read',
});
export const YAZMA_IZINLERI = Object.freeze({
  contents: 'write', metadata: 'read', pull_requests: 'write', issues: 'write', actions: 'write', checks: 'write', statuses: 'write',
  workflows: 'write',
});
const API = 'https://api.github.com';
const GH_BASLIK = { accept: 'application/vnd.github+json', 'x-github-api-version': '2022-11-28' };
const BU_DOSYA = fileURLToPath(import.meta.url);
const WIN = process.platform === 'win32';

/** Kullanıcıya gösterilebilir hata: iletisi Türkçedir ve gizli değer içermez. */
export class EkipHatasi extends Error {
  constructor(ileti, kod = 1) { super(ileti); this.kod = kod; }
}

// ---------- ayarlar ----------

/** Hesapları ve botu yerleştirir. hesaplar: virgüllü metin ya da dizi (ilki varsayılan); bot: "Ad <eposta>" ya da boş. */
export function ayarla({ hesaplar = '', bot = '' } = {}) {
  const h = [...new Set((Array.isArray(hesaplar) ? hesaplar : String(hesaplar).split(',')).map((x) => String(x).trim().toLowerCase()).filter(Boolean))];
  if (!h.length) throw new EkipHatasi('GitHub kimliği ayarlanmamış (MAESTRO_GITHUB_HESAPLAR)', KAPALI_KOD);
  if (!h.every((x) => HESAP_KALIBI.test(x))) throw new EkipHatasi('MAESTRO_GITHUB_HESAPLAR geçersiz (GitHub hesap adları, virgüllü)', KAPALI_KOD);
  const b = /^([^<>\u0000-\u001f\u007f]{1,100}?)\s*<([^<>\s\u0000-\u001f\u007f]{3,200})>$/.exec(String(bot).trim());
  if (String(bot).trim() && !b) throw new EkipHatasi('MAESTRO_GITHUB_BOT "Ad <eposta>" biçiminde olmalı', KAPALI_KOD);
  HESAPLAR = Object.freeze(h);
  VARSAYILAN_HESAP = h[0];
  [BOT_ADI, BOT_EPOSTA] = b ? [b[1].trim(), b[2]] : ['', ''];
  GITHUB_ADRES = new RegExp(`^https:\\/\\/github\\.com\\/(${h.join('|')})\\/([A-Za-z0-9._-]+?)(?:\\.git)?\\/?$`, 'i');
}

const ayarOku = (ortam) => ayarla({ hesaplar: ortam.EKIP_HESAPLAR, bot: ortam.EKIP_BOT });
const hesapSecenekleri = () => HESAPLAR.join(' ya da ');
const adresOrnekleri = (ek = '...') => HESAPLAR.map((h) => `https://github.com/${h}/${ek}`).join(' ya da ');

// ---------- HTTP (yönlendirme izlenmez: belirteç ya da kimlik başka adrese taşınmasın) ----------

/** Bir isteğin, yinelemesi DAHİL, en uzun süresi (ms; yanıt gövdesi de içinde). Yineleme bu süreyi uzatmaz, kalanını kullanır. */
export const ISTEK_SURESI = 20000;

/** JSON isteği. Sınamada yerine sahtesi verilir (aynı imza). sure: bu denemenin zaman aşımı (ms). Yanıt başlığı geldikten
 *  sonraki hata (gövde okunamadı, zaman aşımı) atılmaz: govde null döner. Atılan hata bu yüzden hep yanıt başlığından öncedir. */
export async function jsonIstek(yontem, adres, { yetki, govde, basliklar = {}, sure = ISTEK_SURESI } = {}) {
  const h = { accept: 'application/json', 'user-agent': 'maestro-github-ekip', ...basliklar };
  if (yetki) h.authorization = yetki;
  if (govde !== undefined) h['content-type'] = 'application/json';
  const y = await fetch(adres, {
    method: yontem, headers: h, body: govde === undefined ? undefined : JSON.stringify(govde),
    redirect: 'error', signal: AbortSignal.timeout(sure),
  });
  return { durum: y.status, govde: await y.json().catch(() => null) };
}

/** GitHub REST çağrısı (yol "/..." ile başlar). */
export function githubIstek(yontem, yol, belirtec, govde, istek = jsonIstek) {
  return istek(yontem, API + yol, { yetki: 'Bearer ' + belirtec, govde, basliklar: GH_BASLIK });
}

// ---------- geçici bağlantı hatası: adım başına en çok bir yineleme ----------
// Ev hattında yeni bağlantıların bir kısmı anında düşebilir. Yinelenen YALNIZ yanıt başlığı gelmeden düşen geçici bağlantı
// hatasıdır (varsayılan ret: aşağıdaki iki kümede olmayan her hata). Yinelenmeyenler: her HTTP yanıtı (4xx, 5xx; iletisi
// bugünkü gibi), yönlendirme reddi (fetch: kodsuz "unexpected redirect"), sertifika/ad/TLS hataları (CERT_*, ERR_TLS_*,
// ERR_SSL_*), ad yok (ENOTFOUND), kendi zaman aşımımız (TimeoutError: isteğin süresi bitmiştir), yanıt gövdesi doğrulama
// hataları ve girdi retleri (bunlar EkipHatasi'dır, isteğin dışında atılır). Süre: her istek, yinelemesiyle birlikte, en çok
// ISTEK_SURESI sürer (bugünkü sınır); beklemeden sonra YINELEME_ASGARI'dan az kalırsa yinelenmez.

/** Yinelemeden önce bekleme (ms, aralıkta rastgele) ve yineleme için kalması gereken en az süre (ms). */
export const YINELEME_BEKLEME = Object.freeze([300, 800]);
export const YINELEME_ASGARI = 2000;
// İstek karşıya HİÇ gitmedi: TCP/TLS kurulmadı ya da ad geçici olarak çözülemedi. Kurulmuş TCP bağlantısında ICMP hataları
// Linux'ta yumuşak hatadır; yeniden iletim süresi (dakikalar) dolmadan, yani ISTEK_SURESI içinde, bu kodlarla dönmez.
const GITMEDI = new Set(['ECONNREFUSED', 'EAI_AGAIN', 'UND_ERR_CONNECT_TIMEOUT', 'ERR_SOCKET_CONNECTION_TIMEOUT', 'ENETUNREACH',
  'EHOSTUNREACH', 'ENETDOWN', 'EHOSTDOWN']);
// Yanıt başlığı gelmeden koptu; istek karşıya ulaşmış ve işlenmiş OLABİLİR (TLS el sıkışmasındaki kopma da "read ECONNRESET"tir).
const BELIRSIZ = new Set(['ECONNRESET', 'ECONNABORTED', 'EPIPE', 'ETIMEDOUT', 'UND_ERR_SOCKET']);
const kodSinifi = (kod) => (GITMEDI.has(kod) ? 'gitmedi' : BELIRSIZ.has(kod) ? 'belirsiz' : null);

/** fetch hatasının yineleme sınıfı: 'gitmedi' | 'belirsiz' | null (yinelenmez). fetch hatası TypeError('fetch failed') ve
 *  cause'unda { code, syscall }'dur; birden çok adres denendiyse cause AggregateError'dır (hepsi geçici olmalı, en zayıf sınıf). */
export function geciciHata(e) {
  for (let c = e, i = 0; c && typeof c === 'object' && i < 4; c = c.cause, i++) {
    if (c instanceof EkipHatasi) return null;
    if (Array.isArray(c.errors) && c.errors.length) {
      const s = c.errors.map((x) => kodSinifi(x?.code));
      return s.includes(null) ? null : s.includes('belirsiz') ? 'belirsiz' : 'gitmedi';
    }
    if (typeof c.code === 'string') return kodSinifi(c.code);
  }
  return null;
}

/** Yinelenip yine düşen isteğin son hatası (cause) ve deneme sayısı; iletiye yalnız sayı eklenir (hata metni değil). */
export class DenemeHatasi extends Error {
  constructor(neden, deneme) { super('ağ isteği yinelendi, yine düştü', { cause: neden }); this.deneme = deneme; }
}

/** Süre bütçesinin saati TEKDÜZEDİR (performance.now): sistem saatinin atlaması (NTP/chrony düzeltmesi, elle date) bütçeyi
 *  büyütmez. Date.now kullanılmaz. */
export const GERCEK_SAAT = Object.freeze({ simdi: () => performance.now(), bekle: (ms) => new Promise((r) => setTimeout(r, ms)), rastgele: () => Math.random() });

/** Bir adımın (Infisical, GitHub, iptal) istek işlevi: jsonIstek imzası, dördüncü argüman { yanEtkili }. Adım boyunca EN ÇOK
 *  BİR yineleme. Yan etkili istek (kurulum belirteci) yalnız 'gitmedi' sınıfında yinelenir: ilk istek GitHub'a hiç ulaşmamıştır,
 *  yanıtı kaybolmuş bir istek sahipsiz ikinci bir belirteç bırakmaz. Yinelendiyse son hata DenemeHatasi'yla sarılır. */
export function adimIstegi(istek, saat = GERCEK_SAAT) {
  let hak = 1;
  return async (yontem, adres, secenek = {}, { yanEtkili = false } = {}) => {
    const son = saat.simdi() + ISTEK_SURESI;
    for (let deneme = 1; ; deneme++) {
      try {
        // ilk deneme bugünkü gibi tam ISTEK_SURESI; yineleme kalanı alır. Ek savunma: bozuk ya da geri atlayan bir saat de bir
        // denemenin süresini ISTEK_SURESI'nin üstüne çıkaramaz.
        const sure = deneme === 1 ? ISTEK_SURESI : Math.min(ISTEK_SURESI, Math.max(1, Math.floor(son - saat.simdi())));
        return await istek(yontem, adres, { ...secenek, sure });
      } catch (e) {
        const sinif = geciciHata(e);
        if (deneme === 1 && hak > 0 && (sinif === 'gitmedi' || (sinif === 'belirsiz' && !yanEtkili))) {
          const [en, ust] = YINELEME_BEKLEME;
          const bekleme = Math.min(ust, en + Math.floor(saat.rastgele() * (ust - en + 1)));
          if (son - saat.simdi() - bekleme >= YINELEME_ASGARI) {
            hak--;
            await saat.bekle(bekleme);
            continue;
          }
        }
        throw deneme > 1 && !(e instanceof EkipHatasi) ? new DenemeHatasi(e, deneme) : e;
      }
    }
  };
}

async function ag(is, kim) {
  try { return await is(); } catch (h) {
    const e = h instanceof DenemeHatasi ? h.cause : h;
    if (e instanceof EkipHatasi) throw e;
    const ek = h instanceof DenemeHatasi ? ` (${h.deneme} deneme)` : '';
    if (e?.name === 'TimeoutError' || e?.name === 'AbortError') throw new EkipHatasi(`${kim} zamanında yanıt vermedi${ek}`);
    throw new EkipHatasi(`${kim} ile bağlantı kurulamadı ya da yönlendirme reddedildi${ek}`);
  }
}

// ---------- Infisical (yalnız root'taki "belirtec" sürecinde) ----------

/** Kasa başvurusu: proje[@ortam]/klasor…/AD. */
export function basvuruCoz(basvuru) {
  const b = /^([a-z0-9][a-z0-9-]{0,62})(?:@([a-z0-9-]{1,40}))?((?:\/[A-Za-z0-9_.-]{1,80}){1,8})$/.exec(String(basvuru ?? ''));
  if (!b) throw new EkipHatasi('GitHub sırlarının kasa başvurusu yok ya da geçersiz (MAESTRO_SIR_GITHUB_APP_ID, MAESTRO_SIR_GITHUB_PRIVATE_KEY)', KAPALI_KOD);
  const yol = b[3].slice(1).split('/'), ad = yol.pop();
  return { proje: b[1], ortam: b[2] || KASA_ORTAMI, klasor: '/' + yol.join('/'), ad };
}

/** Uygulama kimliğini ve özel anahtarı kasadan okur: universal-auth girişi, proje kimliği, klasör (ikisi aynı klasördeyse bir kez).
 *  Geçici bağlantı hatasında adım boyunca bir yineleme. Giriş POST'tur ama yinelenebilir: yanıtı kaybolan girişin erişim belirteci
 *  kimseye ulaşmaz ve süresiyle düşer (bugün de bu belirteçler iptal edilmez). */
export async function infisicalOku({ kimlik, basvurular, istek = jsonIstek, adres = INFISICAL_ADRES, saat }) {
  const b = { appId: basvuruCoz(basvurular?.appId), pem: basvuruCoz(basvurular?.pem) };
  if (!kimlik?.clientId || !kimlik?.clientSecret) throw new EkipHatasi('Infisical kimliği eksik');
  const ist = adimIstegi(istek, saat);
  return ag(async () => {
    const g = await ist('POST', adres + '/api/v1/auth/universal-auth/login', { govde: { clientId: kimlik.clientId, clientSecret: kimlik.clientSecret } });
    if (g.durum !== 200 || typeof g.govde?.accessToken !== 'string') throw new EkipHatasi(`Infisical girişi başarısız (HTTP ${g.durum})`);
    const yetki = 'Bearer ' + g.govde.accessToken;
    const p = await ist('GET', adres + '/api/v1/workspace', { yetki });
    const okunan = new Map(), cikti = {};
    for (const [alan, { proje: slug, ortam, klasor, ad }] of Object.entries(b)) {
      const yer = slug + (ortam === KASA_ORTAMI ? '' : '@' + ortam) + klasor;
      if (!okunan.has(yer)) {
        const proje = Array.isArray(p.govde?.workspaces) ? p.govde.workspaces.find((w) => w?.slug === slug) : null;
        if (p.durum !== 200 || !proje?.id) throw new EkipHatasi(`Infisical'de "${slug}" projesi okunamadı (HTTP ${p.durum})`);
        const q = new URLSearchParams({
          workspaceId: proje.id, environment: ortam, secretPath: klasor, expandSecretReferences: 'true', include_imports: 'true',
        });
        const s = await ist('GET', adres + '/api/v3/secrets/raw?' + q, { yetki });
        if (s.durum !== 200 || !s.govde) throw new EkipHatasi(`Infisical'den ${yer} okunamadı (HTTP ${s.durum})`);
        const d = {};
        for (const i of s.govde.imports || []) for (const x of i.secrets || []) d[x.secretKey] = x.secretValue;
        for (const x of s.govde.secrets || []) d[x.secretKey] = x.secretValue;
        okunan.set(yer, d);
      }
      cikti[alan] = okunan.get(yer)[ad];
      if (!cikti[alan]) throw new EkipHatasi(`Infisical'de ${yer}/${ad} yok`);
    }
    return cikti;
  }, 'Infisical');
}

/** Bu cihazdaki sırlar (gizli.env'in iki satırı): özel anahtarın satır sonları \\n yazılmıştır. */
export function yerelSir(appId, pem) {
  if (!appId || !pem) throw new EkipHatasi('gizli.env içinde GitHub uygulama kimliği ya da özel anahtar yok (yerel başvuru)', KAPALI_KOD);
  return { appId, pem: pem.replace(/\\n/g, '\n') };
}

// ---------- GitHub App belirteci ----------

const b64u = (x) => Buffer.from(x).toString('base64url');

/** GitHub App JWT'si (RS256): iat 60 sn geride (saat kayması), exp 9 dk ileride (GitHub sınırı 10 dk). */
export function jwtUret(appId, pem, simdi = Math.floor(Date.now() / 1000)) {
  const govde = b64u(JSON.stringify({ alg: 'RS256', typ: 'JWT' })) + '.' +
    b64u(JSON.stringify({ iat: simdi - 60, exp: simdi + 540, iss: String(appId).trim() }));
  return govde + '.' + crypto.sign('RSA-SHA256', Buffer.from(govde), pem).toString('base64url');
}

const kapsamIzinleri = (kapsam) => ({ okuma: OKUMA_IZINLERI, yazma: YAZMA_IZINLERI }[kapsam] ?? null);

/** Kurulum belirteci isteğinin gövdesi: okuma/yazma -> o kapsamın izinleri (+ depo biliniyorsa yalnız o depo); yonetim -> gövde
 *  yok (App'in bütün izinleri). Bilinmeyen kapsam reddedilir (sessizce genişletilmez). */
export function belirtecGovdesi(kapsam, depo) {
  if (kapsam === 'yonetim') return undefined;
  const izin = kapsamIzinleri(kapsam);
  if (!izin) throw new EkipHatasi(`bilinmeyen belirteç kapsamı: ${kapsam}`);
  return { permissions: { ...izin }, ...(depo ? { repositories: [depo] } : {}) };
}

/** Belirteç alınamadığında ileti. 422'de (istenen izin ya da depo kurulumda yok) kapsamın izinlerini ve sahibine söylenecek
 *  işi yazar. GitHub'ın iletisi gizli değer taşımaz; denetim karakterleri silinip kısaltılarak eklenir. */
export function belirtecHatasi(durum, govde, kapsam, depo) {
  const gm = typeof govde?.message === 'string' ? govde.message.replace(/[\u0000-\u001f\u007f\s]+/g, ' ').trim().slice(0, 200) : '';
  let ileti = `kurulum belirteci alınamadı (HTTP ${durum}, kapsam: ${kapsam}${depo && kapsam !== 'yonetim' ? `, depo: ${depo}` : ''})`;
  if (gm) ileti += `; GitHub: "${gm}"`;
  const izin = kapsamIzinleri(kapsam);
  if (durum === 422 && izin) {
    ileti += `. "${kapsam}" kapsamı şu izinleri ister: ${Object.entries(izin).map(([a, d]) => `${a}:${d}`).join(', ')}.` +
      ' Bunlardan biri ekibin GitHub App\'inde ya da bu hesabın kurulumunda yoksa sahibine söylenecek: "GitHub App\'ine bu izni' +
      ' verin (GitHub > Settings > Developer settings > GitHub Apps > uygulama > Permissions) ve kurulumda yeni izni onaylayın' +
      (depo ? `; ${depo} deposu kurulumda değilse kuruluma ekleyin` : '') + '." Kapsam kendiliğinden genişletilmez.';
  }
  return new EkipHatasi(ileti);
}

/** Hesabın kurulumu için 1 saatlik kurulum belirteci. Tek istek: 422 ya da başka hatada daha geniş kapsamla yeniden denenmez.
 *  Geçici bağlantı hatasında adım boyunca bir yineleme; belirteç isteği (POST) yalnız GitHub'a hiç gitmediyse yinelenir. */
export async function belirtecAl({ appId, pem, hesap, kapsam, depo = null, istek = jsonIstek, simdi, saat }) {
  if (!appId || !pem) throw new EkipHatasi('uygulama kimliği ya da özel anahtar yok');
  const govdeIstek = belirtecGovdesi(kapsam, depo);
  let jwt;
  try { jwt = jwtUret(appId, pem, simdi); } catch { throw new EkipHatasi('özel anahtar okunamadı (PEM biçimi)'); }
  const ist = adimIstegi(istek, saat);
  return ag(async () => {
    const k = await githubIstek('GET', '/app/installations?per_page=100', jwt, undefined, ist);
    if (k.durum !== 200 || !Array.isArray(k.govde)) throw new EkipHatasi(`kurulumlar okunamadı (HTTP ${k.durum})`);
    const kurulum = k.govde.find((x) => String(x?.account?.login || '').toLowerCase() === hesap && !x.suspended_at);
    if (!kurulum) throw new EkipHatasi(`"${hesap}" hesabında etkin kurulum yok`);
    const b = await githubIstek('POST', `/app/installations/${kurulum.id}/access_tokens`, jwt, govdeIstek,
      (y, a, s) => ist(y, a, s, { yanEtkili: true }));
    if (b.durum !== 201 || typeof b.govde?.token !== 'string') throw belirtecHatasi(b.durum, b.govde, kapsam, depo);
    return b.govde.token;
  }, 'GitHub');
}

/** Belirteci iptal eder; başarılıysa true. Geçici bağlantı hatasında bir yineleme: DELETE yeni belirteç üretmez, aynı belirteci
 *  ikinci kez iptal etmek zararsızdır (ilki ulaştıysa ikincisi 401 alır, sonuç false: yersiz uyarı). */
export async function belirtecIptal(belirtec, istek = jsonIstek, saat) {
  const y = await githubIstek('DELETE', '/installation/token', belirtec, undefined, adimIstegi(istek, saat));
  return y.durum === 204;
}

/** root: anahtarı kasadan okur (`yerel` verildiyse okumaz) ve belirteci üretir (iki adım, her birinin kendi yineleme hakkı). */
export async function belirtecUret({ kimlik, basvurular, yerel, hesap, kapsam, depo, istek = jsonIstek, simdi, saat }) {
  const { appId, pem } = yerel ?? await infisicalOku({ kimlik, basvurular, istek, saat });
  return belirtecAl({ appId, pem, hesap, kapsam, depo, istek, simdi, saat });
}

// ---------- hesap, adres ----------

/** --hesap <ad> / --hesap=<ad> seçeneğini tüketir ("--" sonrasına bakmaz); kalan argümanlar gh/git'e gider. */
export function hesapAyikla(args) {
  const kalan = [];
  let hesap = null;
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '--') { kalan.push(...args.slice(i)); break; }
    if (a === '--hesap' || a.startsWith('--hesap=')) {
      const deger = a === '--hesap' ? args[++i] : a.slice('--hesap='.length);
      if (!deger) throw new EkipHatasi(`--hesap bir değer ister (${hesapSecenekleri()})`);
      if (!HESAPLAR.includes(deger.toLowerCase())) throw new EkipHatasi(`bilinmeyen hesap: ${deger} (${hesapSecenekleri()})`);
      hesap = deger.toLowerCase();
      continue;
    }
    kalan.push(a);
  }
  return { hesap, args: kalan };
}

/** Sıkı: yalnız https://github.com/<izinli hesap>/<depo>[.git] (kullanıcı adı, kapı, sorgu yok). Değilse null. */
export function githubAdresi(adres) {
  const m = GITHUB_ADRES.exec(String(adres ?? ''));
  if (!m || m[2] === '.' || m[2] === '..') return null;
  return { sahip: m[1].toLowerCase(), ad: m[2], depo: m[2].toLowerCase() };
}

/** Gevşek (yalnız hesap seçimi için): https, ssh ya da scp biçimli github adresinden sahip ve depo. */
export function adrestenDepo(adres) {
  const m = /(?:^|[/@.])github\.com[/:]+([A-Za-z0-9-]+)(?:\/([A-Za-z0-9._-]+?)(?:\.git)?)?\/?$/i.exec(String(adres || ''));
  return m ? { sahip: m[1].toLowerCase(), depo: m[2] ? m[2].toLowerCase() : null } : null;
}

const DEPO_ADI = /^[a-z0-9._-]+$/;
const temizDepo = (d) => (d && DEPO_ADI.test(d) && d !== '.' && d !== '..' ? d : null);

// ---------- gh ----------

const GH_KOMUTLAR = new Set(['api', 'browse', 'cache', 'gist', 'issue', 'label', 'org', 'pr', 'project', 'release', 'repo', 'ruleset',
  'run', 'search', 'secret', 'status', 'variable', 'workflow', 'attestation', 'completion', 'help', 'version']);
const GH_YASAK = new Set(['auth', 'extension', 'extensions', 'ext', 'alias', 'config', 'codespace', 'cs', 'ssh-key', 'gpg-key']);
const GH_BELIRTECSIZ = new Set(['help', 'version', 'completion']);
// gh kapsam sınıfları (VARSAYILAN RET). Sınıf yalnız ilk iki sözcüğe (komut, alt komut) bakar; alt komut yerinde seçenek varsa
// (gh pr -R x merge) sınıf yonetim olur. Buradaki alt komutların hepsi gh'de yaprak komuttur: arkasından gelen her şey o komutun
// argümanıdır, başka bir komuta dönüşmez. "search"ün bütün alt komutları (code, commits, issues, prs, repos) okumadır, gh'de
// yazan search yoktur. Okuma listesi settings.json'daki kartsız maestro-gh kalıplarının üst kümesidir (sınama dosyadan denetler);
// okuma listesine yalnız GitHub'da da yerelde de yan etkisi olmayan biçim girer.
export const GH_OKUMA = Object.freeze({
  pr: ['list', 'view', 'diff', 'checks', 'status'], issue: ['list', 'view', 'status'], repo: ['list', 'view'],
  run: ['list', 'view', 'watch'], release: ['list', 'view'], workflow: ['list', 'view'], label: ['list'], cache: ['list'],
  search: '*',
});
// Olağan yazma (YAZMA_IZINLERI yeter). Burada olmayan ve okuma da olmayan her biçim yonetim kapsamı alır: repo create|edit|
// delete|rename|archive|unarchive|transfer|fork|deploy-key|autolink, secret, variable, ruleset, gist, org, project, issue delete|
// transfer, gh api'nin GET dışı her çağrısı ve yönetim uçları, bilinmeyen alt komutlar.
export const GH_YAZMA = Object.freeze({
  pr: ['create', 'merge', 'close', 'reopen', 'edit', 'comment', 'review', 'ready', 'checkout', 'lock', 'unlock', 'update-branch', 'revert'],
  issue: ['create', 'close', 'reopen', 'edit', 'comment', 'pin', 'unpin', 'lock', 'unlock', 'develop'],
  release: ['create', 'edit', 'upload', 'delete', 'delete-asset', 'download'],
  run: ['rerun', 'cancel', 'delete', 'download'], workflow: ['run', 'enable', 'disable'],
  label: ['create', 'edit', 'delete', 'clone'], cache: ['delete'],
});
// gh api seçenekleri (gh 2.x, pflag kuralı): kısa bayraklar gruplanabilir (-iXPOST = -i -X POST), değer bitişik, "=" ile ya da
// sonraki argümanla gelir. Bilinmeyen seçenek gh'de hatadır; burada sınıfı yonetim yapar.
const GH_API_UZUN_DEGERLI = new Set(['method', 'header', 'raw-field', 'field', 'input', 'jq', 'template', 'cache', 'preview', 'hostname']);
const GH_API_UZUN_BAYRAK = new Set(['include', 'paginate', 'silent', 'slurp', 'verbose', 'help']);
const GH_API_KISA = { X: 'method', H: 'header', f: 'raw-field', F: 'field', q: 'jq', t: 'template', p: 'preview' };
const GH_API_KISA_BAYRAK = new Set(['i', 'h']);
// GET'te bile okuma izinlerini aşan (yönetim) uç yolu parçaları: kancalar, anahtarlar, secrets/variables, ortaklar ve davetler,
// kurallar ve korumalar, izinler, çalıştırıcılar, ekipler ve üyeler, ortamlar, güvenlik uyarıları, ayarlar ve denetim kaydı.
const GH_API_YONETIM_PARCA = new Set(['hooks', 'keys', 'secrets', 'variables', 'collaborators', 'outside_collaborators', 'invitations',
  'rulesets', 'protection', 'permissions', 'runners', 'runner-groups', 'teams', 'members', 'memberships', 'public_members',
  'environments', 'pages', 'traffic', 'vulnerability-alerts', 'automated-security-fixes', 'secret-scanning', 'code-scanning',
  'dependabot', 'security-advisories', 'autolinks', 'properties', 'settings', 'audit-log', 'credential-authorizations',
  'installations', 'interaction-limits', 'blocks', 'codespaces', 'copilot', 'packages', 'personal-access-tokens',
  'personal-access-token-requests', 'oidc', 'custom-properties', 'security-managers', 'organization-roles']);

/** gh depo biçimi (sahip/depo, github.com/sahip/depo ya da adres) -> { sahip, depo }. Başka sunucu reddedilir. */
function ghDepo(deger) {
  const d = String(deger ?? '');
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(d) || d.startsWith('git@')) {
    let host = null;
    try { host = d.startsWith('git@') ? d.slice(4).split(':')[0] : new URL(d).hostname; } catch { /* aşağıda */ }
    const a = String(host).toLowerCase() === 'github.com' ? adrestenDepo(d) : null;
    if (!a) throw new EkipHatasi(`-R/--repo yalnız github.com deposu olabilir: ${d}`);
    return a;
  }
  const p = d.split('/');
  if (p.length === 2 && p[0] && p[1]) return { sahip: p[0].toLowerCase(), depo: p[1].toLowerCase() };
  if (p.length === 3 && p[1] && p[2]) {
    if (p[0].toLowerCase() !== 'github.com') throw new EkipHatasi(`-R/--repo yalnız github.com deposu olabilir: ${d}`);
    return { sahip: p[1].toLowerCase(), depo: p[2].toLowerCase() };
  }
  return null;
}

/** gh api argümanlarından yöntem, uç nokta ve sınıflanamayan durum (gh'nin kuralı: alan ya da --input varsa POST, graphql her
 *  zaman POST). Kısa bayrak grupları pflag gibi çözülür; bilinmeyen seçenek, fazla konumlu argüman, yöntem değiştiren başlık
 *  (X-HTTP-Method-Override) "belirsiz" sayılır. */
export function ghApiAyristir(args) {
  let yontem = null, alan = false, uc = null, belirsiz = false;
  const isle = (ad, deger) => {
    if (deger === undefined) { belirsiz = true; return; }
    if (ad === 'method') yontem = String(deger).toUpperCase();
    if (ad === 'raw-field' || ad === 'field' || ad === 'input') alan = true;
    if (ad === 'header' && /method-override/i.test(String(deger))) belirsiz = true;
  };
  const konumlu = (a) => { if (uc === null) uc = a; else belirsiz = true; };
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '--') { for (const k of args.slice(i + 1)) konumlu(k); break; }
    if (a.startsWith('--')) {
      const esit = a.indexOf('=');
      const ad = esit < 0 ? a.slice(2) : a.slice(2, esit);
      if (GH_API_UZUN_DEGERLI.has(ad)) isle(ad, esit < 0 ? args[++i] : a.slice(esit + 1));
      else if (!GH_API_UZUN_BAYRAK.has(ad)) belirsiz = true;
      continue;
    }
    if (a.startsWith('-') && a.length > 1) {
      for (let j = 1; j < a.length; j++) {
        if (GH_API_KISA_BAYRAK.has(a[j])) continue;
        const ad = GH_API_KISA[a[j]];
        if (!ad) { belirsiz = true; break; }
        const kalan = a.slice(j + 1);
        isle(ad, kalan.startsWith('=') ? kalan.slice(1) : (kalan || args[++i]));
        break;
      }
      continue;
    }
    konumlu(a);
  }
  if (uc === 'graphql') yontem = 'POST';
  return { yontem: yontem || (alan ? 'POST' : 'GET'), uc, belirsiz };
}

/** gh api uç noktası okuma izinlerini aşan bir (yönetim) ucu mu: yol parçalarından biri GH_API_YONETIM_PARCA'da, ya da app/,
 *  admin/, enterprises/ altında. Uç yoksa da yönetim (sınıflanamaz). */
export function ghApiYonetimUcu(uc) {
  if (!uc) return true;
  const yol = String(uc).replace(/^https:\/\/api\.github\.com/i, '').split(/[?#]/)[0].replace(/^\/+/, '').toLowerCase();
  const parcalar = yol.split('/').filter(Boolean);
  if (['app', 'admin', 'enterprises'].includes(parcalar[0])) return true;
  return parcalar.some((p) => GH_API_YONETIM_PARCA.has(p));
}

/** gh komutunun belirteç kapsamı (varsayılan ret): okuma | yazma | yonetim. */
export function ghKapsam(args, api = null) {
  const [komut, alt] = args;
  if (komut === 'api') {
    const a = api ?? ghApiAyristir(args.slice(1));
    return a.yontem === 'GET' && !a.belirsiz && !ghApiYonetimUcu(a.uc) ? 'okuma' : 'yonetim';
  }
  const sinif = (tablo) => {
    if (!Object.hasOwn(tablo, komut)) return false;
    return tablo[komut] === '*' || (typeof alt === 'string' && !alt.startsWith('-') && tablo[komut].includes(alt));
  };
  if (sinif(GH_OKUMA)) return 'okuma';
  if (sinif(GH_YAZMA)) return 'yazma';
  return 'yonetim';
}

/** gh komutunun kararı: { hesap, belirtec, kapsam, depo }. */
// gh'de her komutta değer alan kısa seçenekler (-R depo, -L sınır, -q jq). Kısa grupta bunlardan sonrası değerdir (pflag).
const GH_KISA_HEP_DEGERLI = new Set(['R', 'L', 'q']);

/** --web isteği mi: --web, --web=..., -w ve kısa grupta w (-cw, -yw, -vw). Grup soldan pflag gibi okunur: her yerde değer alan
 *  seçenekten ya da "="den sonrası değerdir. Başka kısa seçenekler bayrak sayılır (değerse yanlış ret olur, yanlış kabul olmaz).
 *  run list'te -w --workflow'dur (değer alır); api'de -w yoktur, gruplar ghApiAyristir'da çözülür. */
export function ghWebMi(a, komut, alt) {
  if (a === '--web' || a.startsWith('--web=')) return true;
  if (!/^-[^-]/.test(a)) return false;
  if (komut === 'run' && alt === 'list') return false;
  if (komut === 'api') return a === '-w' || a.startsWith('-w=');
  for (const h of a.slice(1)) {
    if (h === 'w') return true;
    if (h === '=' || GH_KISA_HEP_DEGERLI.has(h)) return false;
  }
  return false;
}

export function ghKarar(args, { originOku = () => '' } = {}) {
  const komut = args[0];
  if (komut === undefined || komut.startsWith('-')) {
    if (args.length === 1 && ['--version', '--help', '-h'].includes(komut)) return { hesap: VARSAYILAN_HESAP, belirtec: false, kapsam: 'okuma', depo: null };
    throw new EkipHatasi('gh: önce komut gelmeli (ör. "pr list")');
  }
  if (GH_YASAK.has(komut)) throw new EkipHatasi(`gh ${komut} bu sarmalayıcıda kullanılamaz`);
  if (komut === 'repo' && args[1] === 'clone') throw new EkipHatasi('gh repo clone kullanılamaz; depo için "maestro-git clone https://github.com/<sahip>/<depo> ~/depolar/<ad>"');
  if (!GH_KOMUTLAR.has(komut)) throw new EkipHatasi(`bilinmeyen gh komutu: ${komut} (gh eklentileri kapalı)`);
  const sonu = args.indexOf('--');
  const bas = sonu < 0 ? args : args.slice(0, sonu);
  const repolar = [];
  let sahipSecenegi = null;
  for (let i = 0; i < bas.length; i++) {
    const a = bas[i];
    if (ghWebMi(a, komut, args[1])) throw new EkipHatasi('gh --web/-w kullanılamaz (tarayıcı açılmaz)');
    if (a === '--show-token' || a.startsWith('--show-token=')) throw new EkipHatasi('gh --show-token kullanılamaz');
    if (a === '--hostname' || a.startsWith('--hostname=')) {
      const h = a === '--hostname' ? bas[i + 1] : a.slice('--hostname='.length);
      if (String(h ?? '').toLowerCase() !== 'github.com') throw new EkipHatasi('gh --hostname yalnız github.com olabilir');
    }
    if (a === '-R' || a === '--repo') { repolar.push(bas[i + 1]); i++; continue; }
    if (a.startsWith('--repo=')) repolar.push(a.slice('--repo='.length));
    else if (/^-R./.test(a)) repolar.push(a.slice(2).replace(/^=/, ''));
    if (a === '--owner') sahipSecenegi = bas[i + 1];
    else if (a.startsWith('--owner=')) sahipSecenegi = a.slice('--owner='.length);
  }
  if (repolar.length > 1) throw new EkipHatasi('-R/--repo bir kez verilebilir');
  if (GH_BELIRTECSIZ.has(komut)) return { hesap: VARSAYILAN_HESAP, belirtec: false, kapsam: 'okuma', depo: null };

  let api = null;
  if (komut === 'api') {
    api = ghApiAyristir(args.slice(1));
    if (api.uc && (/^[a-z][a-z0-9+.-]*:/i.test(api.uc) || api.uc.startsWith('//'))) {
      let u = null;
      try { u = new URL(api.uc.startsWith('//') ? 'https:' + api.uc : api.uc); } catch { /* aşağıda reddedilir */ }
      if (!u || u.protocol !== 'https:' || u.hostname.toLowerCase() !== 'api.github.com' || u.username || u.password || u.port) {
        throw new EkipHatasi('gh api: tam adresli uç nokta yalnız https://api.github.com olabilir');
      }
    }
  }

  // sahip: -R > api repos/<sahip>/ ya da orgs/<sahip>/ > --owner > "repo <alt> <sahip/depo>" > bulunulan deponun origin'i
  let bulunan = null;
  if (repolar.length) bulunan = ghDepo(repolar[0]);
  if (!bulunan && api?.uc) {
    const yol = api.uc.replace(/^https:\/\/api\.github\.com/i, '').replace(/^\/+/, '');
    const r = /^repos\/([A-Za-z0-9-]+)\/([A-Za-z0-9._-]+)/i.exec(yol);
    const o = /^orgs\/([A-Za-z0-9-]+)(?:[/?#]|$)/i.exec(yol);
    if (r) bulunan = { sahip: r[1].toLowerCase(), depo: r[2].toLowerCase() };
    else if (o) bulunan = { sahip: o[1].toLowerCase(), depo: null };
  }
  if (!bulunan && sahipSecenegi) bulunan = { sahip: String(sahipSecenegi).toLowerCase(), depo: null };
  if (!bulunan && komut === 'repo' && args[1]) {
    const adaylar = bas.slice(2).filter((a) => !a.startsWith('-')).map((a) => {
      try { return ghDepo(a) || (args[1] === 'list' ? { sahip: a.toLowerCase(), depo: null } : null); } catch { return null; }
    }).filter(Boolean);
    bulunan = adaylar.find((x) => x.sahip !== VARSAYILAN_HESAP && HESAPLAR.includes(x.sahip)) ?? adaylar[0] ?? null;
  }
  if (!bulunan) bulunan = adrestenDepo(originOku());
  const hesap = HESAPLAR.includes(bulunan?.sahip) ? bulunan.sahip : VARSAYILAN_HESAP;
  const depo = bulunan?.sahip === hesap ? temizDepo(bulunan.depo) : null;
  return { hesap, belirtec: true, kapsam: ghKapsam(args, api), depo };
}

// ---------- git: argümanlar ----------

// Alt komuttan önce izin verilen genel seçenekler (-C <dizin> ayrıca); başka her genel seçenek reddedilir.
const GIT_GENEL_BAYRAK = new Set(['--no-pager', '-P', '-p', '--paginate', '--no-replace-objects', '--literal-pathspecs',
  '--glob-pathspecs', '--noglob-pathspecs', '--icase-pathspecs', '--no-optional-locks', '--no-advice', '--version', '-v', '--help', '-h']);
const GIT_GENEL_YASAK = ['-c', '--config-env', '--exec-path', '--git-dir', '--work-tree', '--namespace', '--bare', '--attr-source',
  '--super-prefix', '--list-cmds'];
// Her alt komutta (-- öncesi) reddedilir; kısaltmalar da (--outp=...).
const HER_YERDE_YASAK = ['output', 'ext-diff', 'no-index'];

/** git argümanları: genel seçenekler, -C dizinleri, alt komut ve onun argümanları. */
export function gitAyristir(args) {
  const genel = [], dizinler = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '-C') {
      if (i + 1 >= args.length) throw new EkipHatasi('git -C bir dizin ister');
      dizinler.push(args[i + 1]); genel.push(a, args[i + 1]); i++; continue;
    }
    if (!a.startsWith('-')) return { genel, dizinler, alt: a, altIndeks: i, altArgs: args.slice(i + 1) };
    if (GIT_GENEL_BAYRAK.has(a)) { genel.push(a); continue; }
    const yasak = GIT_GENEL_YASAK.find((y) => a === y || a.startsWith(y + '=') || (y === '-c' && a.startsWith('-c')));
    throw new EkipHatasi(yasak ? `git genel seçeneği kullanılamaz: ${yasak}` : `bilinmeyen git genel seçeneği: ${a.split('=')[0]}`);
  }
  return { genel, dizinler, alt: null, altIndeks: args.length, altArgs: [] };
}

const uzunAd = (a) => a.slice(2).split('=')[0];
// Kullanıcının yazdığı uzun seçenek, yasak bir seçeneğin kendisi ya da kısaltması mı (git kısaltmaları kabul eder).
const yasakUzun = (ad, liste) => liste.find((y) => y === ad || (ad.length >= 2 && y.startsWith(ad)));

function herYerdeDenetle(altArgs) {
  for (const a of altArgs) {
    if (a === '--') break;
    if (!a.startsWith('--')) continue;
    const y = yasakUzun(uzunAd(a), HER_YERDE_YASAK);
    if (y) throw new EkipHatasi(`izin verilmeyen seçenek: --${y}`);
  }
}

const BELIRTECLI_GIT = new Set(['clone', 'fetch', 'pull', 'push', 'ls-remote']);
// Uzak depoya gitmeyen, belirteçsiz çalışan git komutları. Listede olmayan her komut (takma adlar dahil) reddedilir.
const YEREL_GIT = new Set(['status', 'log', 'diff', 'show', 'add', 'commit', 'branch', 'checkout', 'switch', 'restore', 'reset',
  'merge', 'rebase', 'tag', 'stash', 'rev-parse', 'rev-list', 'remote', 'config', 'sparse-checkout', 'worktree', 'init', 'mv', 'rm',
  'cherry-pick', 'revert', 'blame', 'shortlog', 'describe', 'grep', 'ls-files', 'ls-tree', 'cat-file', 'show-ref', 'for-each-ref',
  'reflog', 'clean', 'apply', 'am', 'format-patch', 'notes', 'merge-base', 'name-rev', 'diff-tree', 'diff-files', 'diff-index',
  'check-ignore', 'check-attr', 'count-objects', 'range-diff', 'whatchanged', 'version', 'help', 'var']);
const YASAK_GIT = ['credential', 'submodule', 'difftool', 'mergetool', 'bisect', 'filter-branch', 'daemon', 'instaweb', 'send-email', 'svn', 'p4'];

// Belirteçli git komutlarının seçenekleri. Uzun seçenekler TAM adla yazılmalıdır (kısaltma reddedilir); listede olmayan
// seçenek reddedilir. yasak: kısaltmasıyla birlikte reddedilir ve iletide adı geçer.
const ORTAK_YASAK = ['template', 'separate-git-dir', 'reference', 'reference-if-able', 'bundle-uri', 'upload-pack', 'receive-pack',
  'exec', 'recurse-submodules', 'recursive'];
const GIT_SECENEK = {
  clone: {
    bayrak: ['quiet', 'verbose', 'progress', 'no-progress', 'no-checkout', 'bare', 'mirror', 'single-branch', 'no-single-branch',
      'no-tags', 'tags', 'sparse', 'reject-shallow', 'no-reject-shallow', 'ipv4', 'ipv6', 'no-hardlinks'],
    degerli: ['origin', 'branch', 'depth', 'shallow-since', 'shallow-exclude', 'jobs', 'server-option', 'ref-format', 'revision'],
    kisaBayrak: 'qvn', kisaDegerli: 'obj', kisaYasak: 'cu', yasak: [...ORTAK_YASAK, 'config', 'filter'],
  },
  fetch: {
    bayrak: ['quiet', 'verbose', 'progress', 'no-progress', 'all', 'no-all', 'multiple', 'prune', 'no-prune', 'prune-tags', 'tags',
      'no-tags', 'force', 'dry-run', 'append', 'atomic', 'unshallow', 'update-shallow', 'ipv4', 'ipv6', 'set-upstream',
      'write-fetch-head', 'no-write-fetch-head', 'auto-maintenance', 'no-auto-maintenance', 'auto-gc', 'no-auto-gc',
      'write-commit-graph', 'no-write-commit-graph', 'show-forced-updates', 'no-show-forced-updates', 'keep', 'porcelain', 'prefetch'],
    degerli: ['depth', 'deepen', 'shallow-since', 'shallow-exclude', 'jobs', 'server-option', 'negotiation-tip'],
    kisaBayrak: 'qvafpPtnk46', kisaDegerli: 'jo', kisaYasak: 'u', yasak: [...ORTAK_YASAK, 'recurse-submodules-default', 'refmap', 'stdin', 'filter', 'refetch'],
  },
  pull: {
    bayrak: ['quiet', 'verbose', 'progress', 'no-progress', 'ff-only', 'no-rebase', 'autostash', 'no-autostash', 'stat', 'no-stat',
      'no-log', 'prune', 'no-prune', 'tags', 'no-tags', 'all', 'force', 'dry-run', 'ipv4', 'ipv6', 'unshallow', 'update-shallow',
      'keep', 'append', 'set-upstream', 'no-edit', 'no-verify'],
    degerli: ['depth', 'deepen', 'shallow-since', 'shallow-exclude', 'jobs', 'server-option'],
    kisaBayrak: 'qvnftk46', kisaDegerli: 'jo', kisaYasak: 'rsXe',
    yasak: [...ORTAK_YASAK, 'rebase', 'strategy', 'strategy-option', 'allow-unrelated-histories', 'no-ff', 'ff', 'no-ff-only', 'refmap'],
  },
  push: {
    bayrak: ['quiet', 'verbose', 'progress', 'no-progress', 'all', 'branches', 'mirror', 'tags', 'follow-tags', 'no-follow-tags',
      'atomic', 'no-atomic', 'force', 'force-if-includes', 'no-force-if-includes', 'force-with-lease', 'no-force-with-lease',
      'delete', 'dry-run', 'porcelain', 'set-upstream', 'prune', 'no-verify', 'verify', 'ipv4', 'ipv6', 'thin', 'no-thin'],
    degerli: ['repo', 'push-option'],
    kisaBayrak: 'qvfnud46', kisaDegerli: 'o', kisaYasak: '', yasak: ORTAK_YASAK,
  },
  'ls-remote': {
    bayrak: ['quiet', 'heads', 'branches', 'tags', 'refs', 'get-url', 'symref', 'exit-code'],
    degerli: ['sort', 'server-option'],
    kisaBayrak: 'qtb', kisaDegerli: 'o', kisaYasak: '', yasak: ORTAK_YASAK,
  },
};

/** Belirteçli bir git alt komutunun argümanları: { konumlu, degerler, bayraklar }. Bilinmeyen ya da yasak seçenek reddedilir. */
export function secenekAyristir(alt, liste) {
  const t = GIT_SECENEK[alt];
  const konumlu = [], degerler = {}, bayraklar = new Set();
  for (let i = 0; i < liste.length; i++) {
    const a = liste[i];
    if (a === '--') { konumlu.push(...liste.slice(i + 1)); break; }
    if (a.startsWith('--')) {
      const esit = a.indexOf('=');
      const ad = esit < 0 ? a.slice(2) : a.slice(2, esit);
      const yasak = yasakUzun(ad, t.yasak);
      if (yasak === 'filter') throw new EkipHatasi(`git ${alt}: --filter kullanılamaz (kısmi klon desteklenmez; seyrek klon için --depth 1 --sparse)`);
      if (yasak) throw new EkipHatasi(`git ${alt}: --${yasak} kullanılamaz`);
      if (t.bayrak.includes(ad)) { bayraklar.add(ad); continue; }
      if (t.degerli.includes(ad)) {
        if (esit < 0 && i + 1 >= liste.length) throw new EkipHatasi(`git ${alt}: --${ad} bir değer ister`);
        (degerler[ad] ??= []).push(esit >= 0 ? a.slice(esit + 1) : liste[++i]);
        continue;
      }
      throw new EkipHatasi(`git ${alt}: bilinmeyen ya da izin verilmeyen seçenek --${ad} (seçenekler tam adla yazılmalı)`);
    }
    if (a.startsWith('-') && a.length > 1) {
      for (let j = 1; j < a.length; j++) {
        const h = a[j];
        if (t.kisaYasak.includes(h)) throw new EkipHatasi(`git ${alt}: -${h} kullanılamaz`);
        if (t.kisaBayrak.includes(h)) { bayraklar.add('-' + h); continue; }
        if (t.kisaDegerli.includes(h)) {
          const deger = j + 1 < a.length ? a.slice(j + 1) : liste[++i];
          if (deger === undefined) throw new EkipHatasi(`git ${alt}: -${h} bir değer ister`);
          (degerler['-' + h] ??= []).push(deger);
          break;
        }
        throw new EkipHatasi(`git ${alt}: bilinmeyen ya da izin verilmeyen seçenek -${h}`);
      }
      continue;
    }
    konumlu.push(a);
  }
  return { konumlu, degerler, bayraklar };
}

// ---------- git: depo ayarı ----------

// Belirteçli komuttan önce depo ayarında (yerel + worktree + include edilenler) yalnız bunlar bulunabilir. Seyrek ve sığ klonun
// (clone --depth 1 --sparse, sparse-checkout set/disable) yazdığı anahtarlar yalnız git'in yazdığı değerlerle kabul edilir;
// kısmi klonun (--filter) anahtarları (remote.<ad>.promisor, partialclonefilter, extensions.partialclone) listede YOKTUR.
const DOGRU_YANLIS = /^(?:true|false)$/i;
const AYAR_DEGERI = [
  [/^core\.(?:sparsecheckout|sparsecheckoutcone)$/i, DOGRU_YANLIS],
  [/^index\.sparse$/i, DOGRU_YANLIS],
  [/^extensions\.worktreeconfig$/i, DOGRU_YANLIS],
  [/^core\.repositoryformatversion$/i, /^[01]$/],
];
const IZINLI_AYAR = [
  /^core\.(?:repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|symlinks|precomposeunicode|autocrlf|eol|sparsecheckout|sparsecheckoutcone)$/i,
  /^index\.sparse$/i,
  /^remote\..+\.(?:url|fetch|pushurl|tagopt)$/i,
  /^branch\..+\.(?:remote|merge|rebase)$/i,
  /^user\.(?:name|email)$/i,
  /^pull\.(?:rebase|ff)$/i,
  /^push\.(?:default|autosetupremote)$/i,
  /^fetch\.prune$/i,
  /^init\.defaultbranch$/i,
  /^extensions\.worktreeconfig$/i,
];

/** Belirteçsiz, genel/sistem ayarı kapalı git okuma çağrısı (karar için). */
export function gitOku(args, dizin, ortam = process.env) {
  const e = {};
  for (const [ad, deger] of Object.entries(ortam)) {
    const k = WIN ? ad.toUpperCase() : ad;
    if (k === 'PATH' || k === 'HOME' || (WIN && WIN_GECEN.has(k))) e[k] = deger;
  }
  Object.assign(e, { GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1', GIT_TERMINAL_PROMPT: '0', GIT_OPTIONAL_LOCKS: '0', LC_ALL: 'C' });
  return spawnSync('git', args, { cwd: dizin, env: e, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 15000, maxBuffer: 8 << 20 });
}

/** Dizin bir git deposundaysa { gitDizin, ortakDizin, ayarlar: [[anahtar, değer]] }, değilse null. */
export function depoBilgisi(dizin, git) {
  const r = git(['rev-parse', '--absolute-git-dir'], dizin);
  if (r.status !== 0) return null;
  const gitDizin = r.stdout.trim();
  const o = git(['rev-parse', '--path-format=absolute', '--git-common-dir'], dizin);
  const ortakDizin = o.status === 0 && o.stdout.trim() ? o.stdout.trim() : gitDizin;
  const l = git(['config', '--list', '--includes', '-z'], dizin);
  if (l.status !== 0) throw new EkipHatasi('depo ayarı okunamadı (git config)');
  const ayarlar = l.stdout.split('\0').filter(Boolean).map((g) => {
    const n = g.indexOf('\n');
    return n < 0 ? [g, ''] : [g.slice(0, n), g.slice(n + 1)];
  });
  return { gitDizin, ortakDizin, ayarlar };
}

/** Belirteçli komuttan önce: izin listesi dışındaki ayar, include, github dışı uzak adres ve info/attributes reddedilir. */
export function depoAyariDenetle(depo) {
  for (const [anahtar, deger] of depo.ayarlar) {
    if (/^include(?:if)?\./i.test(anahtar)) throw new EkipHatasi(`depo ayarında include kullanılamaz: ${anahtar}`);
    if (!IZINLI_AYAR.some((r) => r.test(anahtar))) throw new EkipHatasi(`depo ayarında izin verilmeyen anahtar: ${anahtar}`);
    const dk = AYAR_DEGERI.find(([r]) => r.test(anahtar));
    if (dk && !dk[1].test(deger)) throw new EkipHatasi(`depo ayarında ${anahtar} beklenmeyen değerde`);
    if (/^remote\..+\.(?:url|pushurl)$/i.test(anahtar) && !githubAdresi(deger)) {
      throw new EkipHatasi(`uzak depo ${adresOrnekleri()} değil: ${anahtar}`);
    }
    if (/^remote\..+\.fetch$/i.test(anahtar) && !/^\+?refs\/[^:\s]*:refs\/remotes\/[^:\s]+$/.test(deger)) {
      throw new EkipHatasi(`${anahtar} yalnız refs/remotes/ altına yazabilir`);
    }
  }
  for (const d of new Set([depo.gitDizin, depo.ortakDizin])) {
    const f = path.join(d, 'info', 'attributes');
    let st = null;
    try { st = lstatSync(f); } catch { /* yok */ }
    if (st && (!st.isFile() || st.size > 0)) throw new EkipHatasi(`depoda ${path.join(path.basename(d), 'info', 'attributes')} var; belirteçli komut çalıştırılmaz`);
  }
}

function uzaklar(ayarlar) {
  const m = new Map();
  for (const [k, v] of ayarlar) {
    const r = /^remote\.(.+)\.(url|pushurl)$/i.exec(k);
    if (!r) continue;
    const u = m.get(r[1]) ?? { url: null, pushurl: null };
    u[r[2].toLowerCase()] ??= v;
    m.set(r[1], u);
  }
  return m;
}

// ---------- git: clone hedefi ----------

/** clone hedefinin kökleri: ~/depolar, /tmp (sınamada MAESTRO_GIT_KOKLER ile değişir; canlıda ortam boştur). ~/maestro/gecici
 *  kök DEĞİLDİR: orası kartsız yazılabilir (settings.json Write(gecici/**)). */
export function gitKokleri(ortam = process.env) {
  if (ortam.MAESTRO_GIT_KOKLER) return ortam.MAESTRO_GIT_KOKLER.split(path.delimiter).filter(Boolean);
  const ev = ortam.HOME || os.homedir();
  return [path.join(ev, 'depolar'), '/tmp'];
}

/** Bağlantıları çözülmüş gerçek yol; yolun var olmayan sonu olduğu gibi eklenir. Asılı bağlantı reddedilir. */
export function gercekYol(p) {
  let mevcut = path.resolve(p);
  const ekler = [];
  for (;;) {
    try { return path.join(realpathSync(mevcut), ...ekler.reverse()); } catch (e) {
      if (e.code !== 'ENOENT' && e.code !== 'ENOTDIR') throw e;
      let bag = false;
      try { bag = lstatSync(mevcut).isSymbolicLink(); } catch { /* yok */ }
      if (bag) throw new EkipHatasi(`hedef yolunda çözülemeyen bağlantı var: ${mevcut}`);
    }
    const ust = path.dirname(mevcut);
    if (ust === mevcut) return path.resolve(p);
    ekler.push(path.basename(mevcut));
    mevcut = ust;
  }
}

const icinde = (kok, yol) => { const r = path.relative(kok, yol); return !!r && !r.startsWith('..') && !path.isAbsolute(r); };

/** clone hedefi köklerden birinin ALTINDA olmalı (bağlantılar çözülür), yoksa ya da boş bir dizin olmalı. */
export function cloneHedefiDenetle(dizin, hedefAd, kokler) {
  if (String(hedefAd).split(/[\\/]+/).includes('..')) throw new EkipHatasi('git clone: hedefte ".." kullanılamaz');
  const gercek = gercekYol(path.resolve(dizin, hedefAd));
  const gk = kokler.map((k) => { try { return realpathSync(k); } catch { return path.resolve(k); } });
  if (!gk.some((k) => icinde(k, gercek))) throw new EkipHatasi(`git clone: hedef şunlardan birinin altında olmalı: ${kokler.join(', ')}`);
  if (existsSync(gercek)) {
    const st = statSync(gercek);
    if (!st.isDirectory() || readdirSync(gercek).length) throw new EkipHatasi('git clone: hedef dizin var ve boş değil');
  }
  return gercek;
}

// ---------- git: commit ----------

const COMMIT_KAYNAK = { m: 'message', F: 'file', C: 'reuse-message', c: 'reedit-message' };
const COMMIT_DEGERLI_UZUN = ['message', 'file', 'reuse-message', 'reedit-message', 'template', 'author', 'date', 'cleanup', 'fixup',
  'squash', 'trailer', 'pathspec-from-file'];
const COMMIT_DEGERLI_KISA = 'mFCct';
const COMMIT_EKLI_KISA = 'uS';   // değeri yalnız bitişik (-uno, -S<anahtar>)

/** commit argümanlarından ileti kaynağı ve kaynak dışında kalan argümanlar. */
export function commitAyristir(liste) {
  const kalan = [];
  const kaynak = { m: [], F: [], C: [] };
  let amend = false, noEdit = false;
  for (let i = 0; i < liste.length; i++) {
    const a = liste[i];
    if (a === '--') { kalan.push(...liste.slice(i)); break; }
    if (a.startsWith('--')) {
      const esit = a.indexOf('=');
      const ham = esit < 0 ? a.slice(2) : a.slice(2, esit);
      const ad = COMMIT_DEGERLI_UZUN.find((u) => u === ham || (ham.length >= 2 && u.startsWith(ham))) ?? ham;
      if (ad === 'fixup' || ad === 'squash') throw new EkipHatasi('git commit: --fixup/--squash maestro-git ile kullanılamaz');
      if (COMMIT_DEGERLI_UZUN.includes(ad)) {
        if (esit < 0 && i + 1 >= liste.length) throw new EkipHatasi(`git commit: --${ad} bir değer ister`);
        const deger = esit >= 0 ? a.slice(esit + 1) : liste[++i];
        if (ad === 'message') kaynak.m.push(deger);
        else if (ad === 'file') kaynak.F.push(deger);
        else if (ad === 'reuse-message' || ad === 'reedit-message') kaynak.C.push(deger);
        else {
          if (ad === 'trailer' && /^\s*yapan\s*[:=]/i.test(deger)) throw new EkipHatasi('git commit: "Yapan" satırını sarmalayıcı yazar');
          kalan.push(`--${ad}=${deger}`);
        }
        continue;
      }
      if (ham === 'amend') amend = true;
      if (ham === 'no-edit') noEdit = true;
      kalan.push(a);
      continue;
    }
    if (a.startsWith('-') && a.length > 1) {
      let tut = '';
      for (let j = 1; j < a.length; j++) {
        const h = a[j];
        if (COMMIT_EKLI_KISA.includes(h)) { tut += a.slice(j); break; }
        if (COMMIT_DEGERLI_KISA.includes(h)) {
          const deger = j + 1 < a.length ? a.slice(j + 1) : liste[++i];
          if (deger === undefined) throw new EkipHatasi(`git commit: -${h} bir değer ister`);
          if (h === 't') { kalan.push('-t', deger); break; }
          kaynak[h === 'c' ? 'C' : h].push(deger);
          break;
        }
        tut += h;
      }
      if (tut) kalan.push('-' + tut);
      continue;
    }
    kalan.push(a);
  }
  const turler = ['m', 'F', 'C'].filter((t) => kaynak[t].length);
  if (turler.length > 1) throw new EkipHatasi('git commit: -m, -F ve -C birlikte kullanılamaz');
  if (kaynak.F.length > 1 || kaynak.C.length > 1) throw new EkipHatasi('git commit: -F ve -C bir kez verilebilir');
  let tur = turler[0] ?? null;
  if (!tur && amend && noEdit) tur = 'amend';
  else if (!tur && noEdit) tur = 'birlestirme';
  if (!tur) throw new EkipHatasi('git commit: ileti -m, -F, -C ya da --no-edit ile verilmeli (düzenleyici açılmaz)');
  return { tur, kaynak, kalan };
}

export function yapanAdi(deger) {
  const ad = String(deger ?? '').replace(/[\u0000-\u001f\u007f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80);
  return ad || 'Maestro';
}

/** İletideki bütün "Yapan:" satırlarını siler, boşlukları git gibi temizler ve sona tek "Yapan: <ad>" satırı ekler. */
export function yapanIleti(ileti, yapan) {
  const satirlar = String(ileti ?? '').replace(/\r\n?/g, '\n').split('\n')
    .filter((s) => !/^\s*yapan\s*:/i.test(s)).map((s) => s.replace(/\s+$/, ''));
  const temiz = [];
  for (const s of satirlar) if (s || (temiz.length && temiz.at(-1))) temiz.push(s);
  while (temiz.length && !temiz.at(-1)) temiz.pop();
  if (!temiz.length) throw new EkipHatasi('git commit: ileti boş');
  const govde = temiz.join('\n');
  const paragraflar = govde.split('\n\n');
  const son = paragraflar.at(-1).split('\n');
  const blok = paragraflar.length > 1 && son.every((s) => /^[A-Za-z0-9][A-Za-z0-9-]*:\s/.test(s));
  return govde + (blok ? '\n' : '\n\n') + `Yapan: ${yapanAdi(yapan)}\n`;
}

// ---------- git: karar ----------

/** git komutunun kararı: { hesap, belirtec, kapsam, depo, git: {...} }. */
export function gitKarar(args, { cwd, git, kokler }) {
  const p = gitAyristir(args);
  herYerdeDenetle(p.altArgs);
  const dizin = path.resolve(cwd, ...p.dizinler);
  const yerel = { hesap: VARSAYILAN_HESAP, belirtec: false, kapsam: 'okuma', depo: null, git: { ...p, dizin } };
  if (p.alt === null) return yerel;
  const yasak = YASAK_GIT.find((y) => p.alt === y || (y === 'credential' && p.alt.startsWith('credential')));
  if (yasak) throw new EkipHatasi(`git ${p.alt} maestro-git ile kullanılamaz`);
  if (YEREL_GIT.has(p.alt)) {
    if (p.alt === 'config') {
      const s = p.altArgs.slice(0, p.altArgs.includes('--') ? p.altArgs.indexOf('--') : undefined);
      if (!s.includes('--local')) throw new EkipHatasi('git config yalnız --local ile kullanılabilir');
      if (s.some((a) => /^--(?:global|system|file|blob|worktree)(?:=|$)/.test(a) || /^-f/.test(a))) throw new EkipHatasi('git config yalnız --local ile kullanılabilir');
    }
    if (p.alt === 'commit') yerel.git.commit = commitAyristir(p.altArgs);
    return yerel;
  }
  if (!BELIRTECLI_GIT.has(p.alt)) throw new EkipHatasi(`bilinmeyen ya da izin verilmeyen git komutu: ${p.alt}`);

  const s = secenekAyristir(p.alt, p.altArgs);
  const tam = { ...p, dizin, secenek: s };
  if (p.alt === 'clone') {
    if (s.konumlu.length < 1 || s.konumlu.length > 2) throw new EkipHatasi('git clone: <adres> [<hedef>] bekleniyor');
    const g = githubAdresi(s.konumlu[0]);
    if (!g) throw new EkipHatasi(`git clone: adres ${adresOrnekleri('<depo>')} olmalı`);
    const ad = s.konumlu[1] ?? (s.bayraklar.has('bare') || s.bayraklar.has('mirror') ? g.ad + '.git' : g.ad);
    tam.hedef = cloneHedefiDenetle(dizin, ad, kokler);
    return { hesap: g.sahip, belirtec: true, kapsam: 'okuma', depo: temizDepo(g.depo), git: tam };
  }

  const depo = depoBilgisi(dizin, git);
  if (depo) depoAyariDenetle(depo);
  const u = depo ? uzaklar(depo.ayarlar) : new Map();
  const coklu = (p.alt === 'fetch' || p.alt === 'pull') && (s.bayraklar.has('all') || s.bayraklar.has('multiple'));
  if (p.alt === 'fetch' || p.alt === 'pull') {
    for (const r of coklu ? [] : s.konumlu.slice(1)) {
      if (/[+:]/.test(r)) throw new EkipHatasi(`git ${p.alt}: refspec'te "+" ya da ":" kullanılamaz (yalnız dal adı): ${r}`);
    }
    if (coklu) for (const r of s.konumlu) if (!u.has(r)) throw new EkipHatasi(`tanımlı uzak depo değil: ${r}`);
  }
  const uzakAdres = (ad) => { const x = u.get(ad); return p.alt === 'push' ? (x.pushurl ?? x.url) : x.url; };
  const hedef = p.alt === 'push' && s.degerler.repo ? s.degerler.repo.at(-1) : (coklu ? undefined : s.konumlu[0]);
  let adres;
  if (hedef !== undefined) {
    if (githubAdresi(hedef)) adres = hedef;
    else if (u.has(hedef)) adres = uzakAdres(hedef);
    else throw new EkipHatasi(`uzak depo ${adresOrnekleri()} olmalı: ${hedef}`);
  } else {
    if (!depo) throw new EkipHatasi(`git ${p.alt}: depo dışında uzak depo adresi verilmeli`);
    const dal = git(['symbolic-ref', '-q', '--short', 'HEAD'], dizin);
    const dalAdi = dal.status === 0 ? dal.stdout.trim() : '';
    const kayit = dalAdi ? depo.ayarlar.find(([k]) => k === `branch.${dalAdi}.remote`) : null;
    const ad = kayit?.[1] || 'origin';
    if (!u.has(ad)) throw new EkipHatasi(`uzak depo tanımlı değil: ${ad}`);
    adres = uzakAdres(ad);
  }
  const g = githubAdresi(adres);
  if (!g) throw new EkipHatasi(`uzak depo ${adresOrnekleri()} olmalı`);
  return { hesap: g.sahip, belirtec: true, kapsam: p.alt === 'push' ? 'yazma' : 'okuma', depo: temizDepo(g.depo), git: tam };
}

// ---------- karar ----------

/** Bulunulan deponun origin adresi (gh hesap seçimi için); okunamazsa boş. */
export function originAdresi(dizin, git) {
  const r = git(['config', '--get', 'remote.origin.url'], dizin);
  return r.status === 0 ? r.stdout.trim() : '';
}

/** Komutun tam kararı. karar ve calistir aynı işlevi çağırır (calistir'da yeniden denetim). */
export function kararVer(arac, ham, ctx = {}) {
  if (arac !== 'gh' && arac !== 'git') throw new EkipHatasi('araç gh ya da git olmalı');
  const ortam = ctx.ortam ?? process.env;
  const cwd = ctx.cwd ?? process.cwd();
  const git = ctx.gitOku ?? ((a, d) => gitOku(a, d, ortam));
  let args = [...ham];
  let yapan = ortam.MAESTRO_YAPAN;
  if (arac === 'git' && args[0] === '--yapan') { yapan = args[1]; args = args.slice(2); }
  const ayik = hesapAyikla(args);
  args = ayik.args;
  const k = arac === 'gh'
    ? ghKarar(args, { originOku: ctx.originOku ?? (() => originAdresi(cwd, git)) })
    : gitKarar(args, { cwd, git, kokler: ctx.kokler ?? gitKokleri(ortam) });
  if (arac === 'gh' && k.belirtec) {
    // gh'nin açtığı git (pr checkout, repo sync ...) bulunulan depoda belirteçle çalışır: maestro-git'teki depo ayarı denetimi
    const d = depoBilgisi(cwd, git);
    if (d) depoAyariDenetle(d);
  }
  let { hesap, depo } = k;
  if (ayik.hesap && ayik.hesap !== hesap) { hesap = ayik.hesap; depo = null; }
  return { arac, args, yapan: yapanAdi(yapan), hesap, belirtec: k.belirtec, kapsam: k.belirtec ? k.kapsam : 'okuma', depo: temizDepo(depo), git: k.git };
}

/** karar kipinin tek satırı (root kabuğu bunu sıkı kalıpla denetler). */
export function kararSatiri(p) {
  return `hesap=${p.hesap} belirtec=${p.belirtec ? 'evet' : 'hayir'} kapsam=${p.kapsam} depo=${p.depo ?? '-'}`;
}

// ---------- alt süreç ortamı ----------

const GECEN = new Set(['PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LANGUAGE', 'TERM', 'TZ', 'TMPDIR', 'NO_COLOR']);
// Windows'ta (yalnız geliştirme/sınama) süreçlerin çalışması için gereken, gizli olmayan değişkenler.
const WIN_GECEN = new Set(['SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT', 'TEMP', 'TMP']);
// Belirteci yalnız github.com için ve yalnız "get" isteğinde verir; store/erase yok sayılır (belirteç kaydedilmez).
export const YARDIMCI = '!f() { test "$1" = get || exit 0; echo username=x-access-token; echo "password=$GH_TOKEN"; }; f';

/** gh/git'in ortamı: izin verilen birkaç değişken + bot kimliği + sertleştirme. Belirteç YALNIZ git'te GH_TOKEN olarak ortama
 *  girer (credential helper okur); gh'de ortamda yoktur (ghYapilandir: hosts.yml). Başka hiçbir şey geçmez. */
export function temizOrtam(ortam, { arac = 'git', belirtec = null, ghDizin = null } = {}) {
  const yeni = {};
  for (const [ad, deger] of Object.entries(ortam)) {
    const k = WIN ? ad.toUpperCase() : ad;
    if (GECEN.has(k) || k.startsWith('LC_') || (WIN && WIN_GECEN.has(k))) yeni[k] = deger;
  }
  const ayarlar = [['credential.helper', '']];   // boş değer: sistem/kullanıcı/depo ayarlarındaki bütün yardımcılar bu çağrıda silinir
  if (belirtec) {
    // gh'nin kendi açtığı git (pr checkout, pr create ...) gh'nin yardımcısını (gh auth git-credential, hosts.yml'den) kullanır
    if (arac === 'git') ayarlar.push(['credential.https://github.com.helper', YARDIMCI]);
    ayarlar.push(
      // belirteç kullanılırken depodan komut çalışmasın, alt modüle inilmesin
      ['core.hooksPath', '/dev/null'], ['core.fsmonitor', 'false'], ['core.attributesFile', '/dev/null'],
      ['fetch.recurseSubmodules', 'false'], ['submodule.recurse', 'false'], ['push.recurseSubmodules', 'no'], ['http.sslVerify', 'true']);
    Object.assign(yeni, { GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1', GIT_ATTR_NOSYSTEM: '1' });
  }
  Object.assign(yeni, {
    GIT_TERMINAL_PROMPT: '0',
    GIT_ALLOW_PROTOCOL: 'https',   // ssh/file/ext yok: kişisel SSH anahtarı ve yerel taşıma komutları kullanılamaz
    GIT_EDITOR: 'false',           // düzenleyici açılmaz (iletisiz commit beklemede kalmaz)
    // bot ayarlanmamışsa boş: git kişisel kimliğe düşmez, commit oluşturan komut durur
    GIT_AUTHOR_NAME: BOT_ADI, GIT_AUTHOR_EMAIL: BOT_EPOSTA, GIT_COMMITTER_NAME: BOT_ADI, GIT_COMMITTER_EMAIL: BOT_EPOSTA,
    GIT_CONFIG_COUNT: String(ayarlar.length),
  });
  ayarlar.forEach(([anahtar, deger], i) => { yeni[`GIT_CONFIG_KEY_${i}`] = anahtar; yeni[`GIT_CONFIG_VALUE_${i}`] = deger; });
  if (arac === 'gh') {
    Object.assign(yeni, { GH_PROMPT_DISABLED: '1', GH_NO_UPDATE_NOTIFIER: '1', GH_NO_EXTENSION_UPDATE_NOTIFIER: '1' });
    if (ghDizin) Object.assign(yeni, { GH_CONFIG_DIR: ghDizin, XDG_CONFIG_HOME: ghDizin, XDG_DATA_HOME: ghDizin, XDG_STATE_HOME: ghDizin, XDG_CACHE_HOME: ghDizin });
  }
  if (belirtec && arac === 'git') yeni.GH_TOKEN = belirtec;
  return yeni;
}

const yamlDize = (s) => JSON.stringify(String(s));   // YAML çift tırnaklı dize JSON dizesinin üst kümesidir

/** gh'nin belirteci: GH_CONFIG_DIR (her çağrıda açılan 0700 geçici dizin) içinde 0600 hosts.yml; gh belirteci ortamda bulamayınca
 *  buradan okur ve isteğe "Authorization: token ..." olarak koyar (gh 2.106.1 ile yerel sahte vekille, eski ve yeni ghs_<APPID>_<JWT>
 *  biçimli belirteçle doğrulandı; değer YAML çift tırnaklı dizedir, "." ve "-" kaçış istemez). Böylece gh'nin
 *  --jq ifadesindeki $ENV / env ve /proc/<pid>/environ belirteci görmez. config.yml'deki version "1", gh 2.40+'nın çoklu hesap
 *  göçünü atlatır (göç ağa çıkmaz ama dizine yazar); eski gh bilinmeyen anahtarları yok sayar. */
export function ghYapilandir(dizin, belirtec, host = 'github.com') {
  if (!BELIRTEC_KALIBI.test(belirtec)) throw new EkipHatasi('belirteç beklenmeyen biçimde');
  const b = yamlDize(belirtec), kul = yamlDize(BOT_ADI || 'x-access-token');
  writeFileSync(path.join(dizin, 'hosts.yml'), `${host}:\n    oauth_token: ${b}\n    user: ${kul}\n    git_protocol: https\n` +
    `    users:\n        ${kul}:\n            oauth_token: ${b}\n`, { mode: 0o600, flag: 'wx' });
  writeFileSync(path.join(dizin, 'config.yml'), 'version: "1"\n', { mode: 0o600, flag: 'wx' });
}

// ---------- çalıştırma ----------

/** gh/git'i çalıştırır: { kod, sinyal } (sinyalle bittiyse kod 128 + numara). */
export function surecBaslat(program, args, env, { cwd } = {}) {
  return new Promise((coz) => {
    const cocuk = spawn(program, args, { env, cwd, stdio: 'inherit' });
    const sinyaller = ['SIGINT', 'SIGTERM', 'SIGHUP'];
    const ilet = (s) => { try { cocuk.kill(s); } catch { /* bitti */ } };
    for (const s of sinyaller) process.on(s, ilet);
    const bitir = (sonuc) => { for (const s of sinyaller) process.off(s, ilet); coz(sonuc); };
    cocuk.on('error', (e) => { process.stderr.write(`maestro-${program}: ${program} çalıştırılamadı (${e.code || e.name})\n`); bitir({ kod: 127, sinyal: null }); });
    cocuk.on('close', (kod, sinyal) => bitir({ kod: kod ?? 128 + (os.constants.signals[sinyal] || 1), sinyal: sinyal ?? null }));
  });
}

/** commit için ileti dosyası: kaynağı okur, "Yapan" satırını tekler, geçici dosyaya yazar; son argümanları döndürür. */
function commitHazirla(plan, { dizin, git, stdinOku, geciciDizin }) {
  const { tur, kaynak, kalan } = plan.git.commit;
  let ileti;
  if (tur === 'm') ileti = kaynak.m.join('\n\n');
  else if (tur === 'F') ileti = kaynak.F[0] === '-' ? stdinOku() : readFileSync(path.resolve(dizin, kaynak.F[0]), 'utf8');
  else if (tur === 'C' || tur === 'amend') {
    const rev = tur === 'C' ? kaynak.C[0] : 'HEAD';
    const r = git(['log', '-1', '--format=%B', '--end-of-options', rev], dizin);
    if (r.status !== 0) throw new EkipHatasi(`git commit: ${rev} iletisi okunamadı`);
    ileti = r.stdout;
  } else {
    const r = git(['rev-parse', '--absolute-git-dir'], dizin);
    const f = r.status === 0 ? path.join(r.stdout.trim(), 'MERGE_MSG') : null;
    if (!f || !existsSync(f)) throw new EkipHatasi('git commit: ileti -m, -F ya da -C ile verilmeli');
    ileti = readFileSync(f, 'utf8');
  }
  const dosya = path.join(geciciDizin, 'ileti');
  writeFileSync(dosya, yapanIleti(ileti, plan.yapan), { mode: 0o600 });
  return [...plan.git.genel, 'commit', '-F', dosya, ...kalan];
}

/** gh ya da git'i ekibin kimliğiyle çalıştırır. Bağımlılıklar sınama için değiştirilebilir. Dönen: { kod, sinyal }.
 *  Belirteci İPTAL ETMEZ: iptal root kabuğunun işidir (maestro-kimlikli, "iptal" kipi); bu süreç SIGKILL alsa da iptal olur. */
export async function calistir(arac, ham, secenek = {}) {
  const { ortam = process.env, cwd = process.cwd(), belirtec = null, karar, baslat = surecBaslat, stdinOku = () => readFileSync(0, 'utf8') } = secenek;
  const plan = kararVer(arac, ham, { ...secenek, ortam, cwd });
  // root kabuğu karar satırını olduğu gibi verir (komut satırında zorunlu): hesap, belirteç, kapsam ve depo aynı olmalı
  if (plan.belirtec !== !!belirtec || (karar !== undefined && kararSatiri(plan) !== karar)) {
    throw new EkipHatasi('karar ile çalıştırma arasında komut ya da depo ayarı değişti; yeniden deneyin');
  }
  const git = secenek.gitOku ?? ((a, d) => gitOku(a, d, ortam));
  const temizlik = [];
  try {
    let args = plan.args;
    let ghDizin = null;
    if (arac === 'git' && plan.git.alt === 'commit') {
      if (!BOT_ADI) throw new EkipHatasi('commit için yazar yok: MAESTRO_GITHUB_BOT "Ad <eposta>" yazılmalı', KAPALI_KOD);
      const d = mkdtempSync(path.join(os.tmpdir(), 'maestro-git-'));
      temizlik.push(d);
      args = commitHazirla(plan, { dizin: plan.git.dizin, git, stdinOku, geciciDizin: d });
    } else if (arac === 'git' && plan.git.alt === 'pull') {
      const i = plan.git.altIndeks;   // yalnız ileri sarma: birleştirme ya da yeniden yazma yok
      args = [...args.slice(0, i + 1), '--ff-only', '--no-rebase', ...args.slice(i + 1)];
    } else if (arac === 'gh') {
      ghDizin = mkdtempSync(path.join(os.tmpdir(), 'maestro-gh-'));   // 0700
      temizlik.push(ghDizin);
      if (belirtec) ghYapilandir(ghDizin, belirtec);
    }
    return await baslat(arac, args, temizOrtam(ortam, { arac, belirtec, ghDizin }), { cwd });
  } finally {
    for (const d of temizlik) rmSync(d, { recursive: true, force: true });
  }
}

// ---------- itme denetimi (belirteç üretilmeden önce) ----------

/** Denetim programının en uzun süresi (ms). */
export const DENETIM_SURESI = 120000;

/** Program yalnız klonun kökünü alır: uzak depolarını, HEAD'i, dalları ve etiketleri görür. Bunların dışında kalan itmenin nedeni ya da
 *  null: tanımlı olmayan adres (özel klondan açık depoya), --mirror, hiçbir dalda ve etikette olmayan commit (başka deponun izlenen dalı, stash). */
function denetimDisi({ dizin, secenek: { konumlu, degerler, bayraklar } }, git) {
  if (bayraklar.has('mirror')) return '--mirror kullanılamaz';
  const tanimli = new Set();
  for (const [k, v] of depoBilgisi(dizin, git)?.ayarlar ?? []) {
    const g = /^remote\..+\.(?:url|pushurl)$/i.test(k) ? githubAdresi(v) : null;
    if (g) tanimli.add(`${g.sahip}/${g.depo}`);
  }
  for (const h of [...(degerler.repo ?? []), ...konumlu.slice(0, 1)]) {
    const g = githubAdresi(h);
    if (g && !tanimli.has(`${g.sahip}/${g.depo}`)) return 'adres bu klonda uzak depo olarak tanımlı değil';
  }
  if (bayraklar.has('delete') || bayraklar.has('-d')) return null;
  const ref = konumlu.slice(1);
  for (let i = 0; i < ref.length; i++) {
    if (ref[i] === 'tag' && i + 1 < ref.length) { i++; continue; }   // "tag <ad>": refs/tags/<ad>
    const kaynak = ref[i].replace(/^\+/, '').split(':')[0];
    if (!kaynak || kaynak.startsWith('^') || /^refs\/(?:heads|tags)\/[^*]*\*/.test(kaynak)) continue;   // silme, dışlama, dal ya da etiket kalıbı
    const c = git(['rev-parse', '--verify', '--quiet', '--end-of-options', `${kaynak}^{commit}`], dizin);
    const r = c.status === 0 ? git(['rev-list', '--max-count=1', c.stdout.trim(), '--not', 'HEAD', '--branches', '--tags'], dizin) : c;
    if (r.status !== 0 || r.stdout.trim()) return 'gönderilen commit hiçbir dalda ya da etikette değil';
  }
  return null;
}

/** push'tan önce cihazın denetim programı: `<yol> <klonun kökü>`; "/" dizininde, girdisi kapalı, çıktısı olduğu gibi, belirteçsiz.
 *  git'in genel ayarı push'taki gibi kapalıdır (ikisi aynı uzak adresi görür). Yalnız çıkış 0 kabuldür; başka her sonuç EkipHatasi. */
export async function itmeDenetle(ham, { ortam = process.env, cwd = process.cwd(), sure = DENETIM_SURESI } = {}) {
  const red = (neden) => new EkipHatasi(`itme denetimi ${neden}; itme yapılmadı`);
  const program = String(ortam.EKIP_ITME_DENETIMI ?? '');
  if (!/^\/.*[^/]$/.test(program)) throw red('çalıştırılamadı: MAESTRO_ITME_DENETIMI mutlak yol olmalı');
  const plan = kararVer('git', ham, { ortam, cwd }).git, { dizin } = plan;
  const kokOku = (secenek) => { const r = gitOku(['rev-parse', secenek], dizin, ortam); return r.status === 0 ? r.stdout.replace(/\r?\n$/, '') : ''; };
  const kok = kokOku('--show-toplevel') || kokOku('--absolute-git-dir');   // çalışma ağacı olmayan (bare) klonda deponun kendisi
  if (!kok) throw red('çalıştırılamadı: klonun kökü bulunamadı');
  const disi = denetimDisi(plan, (a, d) => gitOku(a, d, ortam));
  if (disi) throw red(`bu itmeyi göremez (${disi})`);
  const env = { GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1', GIT_TERMINAL_PROMPT: '0' };
  for (const ad of ['PATH', 'HOME', 'USER', 'LOGNAME', 'LANG']) if (ortam[ad] !== undefined) env[ad] = ortam[ad];
  const neden = await new Promise((coz) => {
    // kendi süreç kümesinde: süre dolunca ya da sinyal gelince alt süreçleriyle birlikte öldürülür
    const cocuk = spawn(program, [kok], { cwd: '/', env, stdio: ['ignore', 'inherit', 'inherit'], detached: true });
    let kesildi = null;
    const kes = (n) => { kesildi ??= n; try { process.kill(-cocuk.pid, 'SIGKILL'); } catch { /* bitti */ } };
    const saat = setTimeout(() => kes(`${sure / 1000} saniyede bitmedi`), sure);
    const sinyaller = ['SIGINT', 'SIGTERM', 'SIGHUP', 'SIGQUIT'], dur = () => kes('yarıda kesildi');
    for (const s of sinyaller) process.on(s, dur);
    const bitir = (n) => { clearTimeout(saat); for (const s of sinyaller) process.off(s, dur); coz(n); };
    cocuk.on('error', (e) => bitir(`çalıştırılamadı (${e.code || e.name}): ${program}`));
    cocuk.on('close', (kod, sinyal) => bitir(kesildi ?? (kod === 0 ? null : `geçmedi (${sinyal ? `sinyal ${sinyal}` : `çıkış ${kod}`})`)));
  });
  if (neden) throw red(neden);
}

// ---------- komut satırı ----------

export function hataIletisi(e) {
  if (e instanceof EkipHatasi) return e.message;
  if (e?.code === 'ENOENT') return 'dosya bulunamadı';
  return `beklenmeyen hata (${e?.name || 'bilinmiyor'})`;
}

// Belirteç opaktır: GitHub 2026 ortasından beri kurulum belirteci ghs_<APPID>_<JWT> biçimindedir (~390 karakter, "." ve "-"
// içerir; GitHub'ın önerdiği kalıp ghs_[A-Za-z0-9.\-_]{36,}). Kalıp biçimi doğrulamaz, belirtecin gömüldüğü yerleri korur
// (hosts.yml değeri, root kabuğunda heredoc ve printf satırı, HTTP başlığı, credential helper'ın "password=" satırı): yalnız
// [A-Za-z0-9._-], ilk karakter harf ya da rakam, uzunluk 8..2048. sbin/maestro-kimlikli'deki ekip_belirtec_gecerli AYNI kuraldır.
export const BELIRTEC_KALIBI = /^[A-Za-z0-9][A-Za-z0-9._-]{7,2047}$/;

async function ana([kip, ...geri], ortam = process.env) {
  if (kip === 'karar' || kip === 'belirtec' || kip === 'calistir' || kip === 'denetle') ayarOku(ortam);
  if (kip === 'karar') {
    const [arac, ...ham] = geri;
    process.stdout.write(kararSatiri(kararVer(arac, ham)) + '\n');
    return { kod: 0, sinyal: null };
  }
  if (kip === 'denetle') {
    if (geri[0] !== 'git') throw new EkipHatasi('kullanım: denetle git <argümanlar>');
    await itmeDenetle(geri.slice(1), { ortam });
    return { kod: 0, sinyal: null };
  }
  if (kip === 'belirtec') {
    const [hesap, kapsam, depo] = geri;
    if (geri.length !== 3 || !HESAPLAR.includes(hesap) || !KAPSAMLAR.includes(kapsam) || (depo !== '-' && !temizDepo(depo))) {
      throw new EkipHatasi('kullanım: belirtec <MAESTRO_GITHUB_HESAPLAR\'da yazılı hesap> <okuma|yazma|yonetim> <depo|->');
    }
    const basvurular = { appId: ortam.EKIP_SIR_APP_ID, pem: ortam.EKIP_SIR_PRIVATE_KEY };
    const [bir = '', iki = ''] = readFileSync(0, 'utf8').split(/\r?\n/).map((x) => x.trim());
    const kaynak = Object.values(basvurular).every((b) => String(b ?? '').startsWith('yerel:'))
      ? { yerel: yerelSir(bir, iki) } : { kimlik: { clientId: bir, clientSecret: iki }, basvurular };
    const belirtec = await belirtecUret({ ...kaynak, hesap, kapsam, depo: depo === '-' ? null : depo });
    if (!BELIRTEC_KALIBI.test(belirtec)) {
      // kullanılmayacak belirteç bir saat geçerli kalmasın: en iyi çabayla iptal (hatası yutulur, ileti aynı kalır)
      if (belirtec) { try { await belirtecIptal(belirtec); } catch { /* yutulur */ } }
      throw new EkipHatasi('GitHub beklenmeyen biçimde belirteç döndürdü');
    }
    process.stdout.write(belirtec);
    return { kod: 0, sinyal: null };
  }
  if (kip === 'calistir') {
    const [tur, karar, arac, ...ham] = geri;
    const kullanim = 'kullanım: calistir belirtecli|belirtecsiz "<karar satırı>" gh|git <argümanlar>';
    if ((tur !== 'belirtecli' && tur !== 'belirtecsiz') || typeof karar !== 'string' || !/^hesap=\S+ belirtec=\S+ kapsam=\S+ depo=\S+$/.test(karar)) {
      throw new EkipHatasi(kullanim);
    }
    let belirtec = null;
    if (tur === 'belirtecli') {
      try { belirtec = readFileSync(3, 'utf8').trim(); closeSync(3); } catch { belirtec = ''; }
      if (!BELIRTEC_KALIBI.test(belirtec)) throw new EkipHatasi('belirteç fd 3\'ten okunamadı');
    }
    return calistir(arac, ham, { belirtec, karar });
  }
  if (kip === 'iptal') {
    // root kabuğu çağırır ("/" dizininde, boş ortamla); belirteç yalnız STDIN'den. Başarısızlık yalnız uyarıdır (kabuk çıkış
    // kodunu değiştirmez); belirteç en geç bir saatte kendiliğinden geçersizleşir.
    if (geri.length) throw new EkipHatasi('kullanım: iptal (belirteç STDIN\'den)');
    const belirtec = readFileSync(0, 'utf8').trim();
    if (!BELIRTEC_KALIBI.test(belirtec)) throw new EkipHatasi('belirteç STDIN\'den okunamadı; iptal edilemedi');
    let tamam = false, deneme = 1;
    try { tamam = await belirtecIptal(belirtec); } catch (e) { if (e instanceof DenemeHatasi) deneme = e.deneme; }
    if (!tamam) throw new EkipHatasi(`belirteç iptal edilemedi (en geç 1 saatte kendiliğinden geçersizleşir${deneme > 1 ? `; ${deneme} deneme` : ''})`);
    return { kod: 0, sinyal: null };
  }
  throw new EkipHatasi('kullanım: github-ekip.mjs karar|denetle|belirtec|calistir|iptal ...');
}

let anaModul = false;
try { anaModul = !!process.argv[1] && realpathSync(process.argv[1]) === BU_DOSYA; } catch { /* içe aktarıldı */ }
if (anaModul) {
  const [kip, a, b] = process.argv.slice(2);
  const arac = kip === 'calistir' ? b : a;
  const ad = kip === 'belirtec' || kip === 'iptal' ? `github-ekip ${kip}` : ({ gh: 'maestro-gh', git: 'maestro-git' }[arac] || 'github-ekip');
  ana(process.argv.slice(2)).then(
    ({ kod, sinyal }) => {
      process.exitCode = kod;
      // gh/git sinyalle bittiyse aynı sinyalle çık (çağıran tam sonucu görsün); yakalanamayan sinyalde kod 128 + numara kalır.
      if (sinyal) { try { process.kill(process.pid, sinyal); } catch { /* kod kalır */ } }
    },
    (e) => { process.stderr.write(`${ad}: ${hataIletisi(e)}\n`); process.exitCode = e?.kod === KAPALI_KOD ? KAPALI_KOD : 1; },
  );
}
