#!/usr/bin/env node
// Maestro API yedeği: Anthropic API anahtarını Infisical'e yazar.
// Anahtar gizli girişle sorulur (ekrana, kabuk geçmişine ve diske yazılmaz). Çalıştırma (sahibin bilgisayarında, depo kökünde):
//   node sunucu/pi/araclar/api-anahtari-kaydet.mjs <proje>[@ortam]/<klasör>/ANTHROPIC_API_KEY
// Başvuru, panelin okuduğuyla (ops.env: MAESTRO_SIR_ANTHROPIC_API_KEY) aynı olmalıdır.
// Panel anahtarın varlığını kendisi yoklar (Ayarlar → API yedeği); kaydettikten sonra "API yedeğini sına" ile denenir.
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { homedir } from 'node:os';

const BASVURU = process.argv[2] || '';
if (!/^[a-z0-9][a-z0-9-]*(?:@[a-z0-9-]+)?(?:\/[\w.-]+)*\/[A-Z][A-Z0-9_]*$/.test(BASVURU)) {
  console.error('Kullanım: node sunucu/pi/araclar/api-anahtari-kaydet.mjs <proje>[@ortam]/<klasör>/ANTHROPIC_API_KEY');
  process.exit(2);
}

const { parseRef, setSecrets } = await import(pathToFileURL(path.join(homedir(), '.claude', 'bin', 'infisical.mjs')).href);

function gizliOku(soru) {
  return new Promise((coz, ret) => {
    const g = process.stdin;
    if (!g.isTTY) return ret(new Error('Gizli giriş için etkileşimli bir uçbirim gerekli (anahtarı boruyla vermeyin).'));
    process.stdout.write(soru);
    g.setRawMode(true); g.resume(); g.setEncoding('utf8');
    let v = '';
    const bitir = (hata) => { g.setRawMode(false); g.pause(); g.off('data', oku); process.stdout.write('\n'); hata ? ret(hata) : coz(v); };
    const oku = (d) => {
      for (const c of d) {
        if (c === '\r' || c === '\n') return bitir();
        if (c === '\u0003') return bitir(new Error('vazgeçildi'));
        if (c === '\u007f' || c === '\b') v = v.slice(0, -1);
        else if (c >= ' ') v += c;
      }
    };
    g.on('data', oku);
  });
}

try {
  const anahtar = (await gizliOku('Anthropic API anahtarı (sk-ant-…; yazarken görünmez): ')).trim();
  if (!/^sk-ant-[\x21-\x7e]{20,300}$/.test(anahtar)) throw new Error('Bu bir Anthropic API anahtarına benzemiyor (sk-ant- ile başlamalı). Hiçbir şey yazılmadı.');
  const { slug, env, folder, key } = parseRef(BASVURU);
  const s = await setSecrets(slug, env, folder, [{ key, value: anahtar,
    comment: 'Maestro API yedeği: Anthropic API anahtarı. Abonelik sınırı dolunca Maestro paneli (Pi, maestro-panel) '
      + 'bu anahtarla sürer; aylık tavan ve günlük uyarı konsoldaki Ayarlar → API yedeği bölümünde. Silinirse ya da geçersizse yedek devreye girmez, '
      + 'Maestro abonelik sıfırlanana kadar bekler.' }]);
  console.log(`Kaydedildi: ${BASVURU} (${s.created ? 'yeni' : 'güncellendi'}). Konsolda Ayarlar → API yedeği → "API yedeğini sına".`);
} catch (h) {
  console.error('Kaydedilemedi: ' + (h && h.message ? h.message : h));
  process.exit(1);
}
