# Security policy

[Türkçe](#güvenlik-politikası)

## Reporting a vulnerability

Use GitHub's private form: **[Report a vulnerability](https://github.com/ubden/maestro/security/advisories/new)** (Security tab → Advisories). Only the maintainers can read it. Please do not open a public issue, pull request or discussion.

Include:

- the version or commit, and the part (panel, hub, agent, SENSEI, TV app, updater);
- what an attacker needs to start with, and what they gain;
- steps or a small proof of concept that you ran on your own installation.

Remove real tokens, addresses and personal data from logs and screenshots.

**If you find a secret or personal data in this repository, report it the same way.** Do not post it in an issue, not even as a quote.

## What happens next

This is a small project, so these are goals, not guarantees: a first answer within 7 days, an assessment within 14 days, and a fix or a plan within 90 days. We tell you when a fix is released, publish an advisory and credit you if you wish. Please keep the report private until then. There is no bug bounty.

## Supported versions

Only the latest release and the current `main` branch get fixes.

## In scope

- Approving, or getting around, an approval card without being the owner
- Reaching the panel, the hub or an agent without valid credentials
- Making the updater or an agent install something that is not signed
- An agent, TV or desk window doing more than its permissions allow
- Secrets written to logs, screens or files that others can read

## Known limits, not vulnerabilities

These follow from the design and are described in [the security model](belgeler/guvenlik-modeli.md):

- Someone who already controls the Maestro user on the Pi, or the owner's Cloudflare Access session, controls Maestro.
- A program that already runs as you on Windows has the same rights there as you do.
- Settings that the owner loosened on purpose, for example broad automatic approval.

A way to *reach* one of these states from outside is in scope.

Test only on systems that you own. Do not test on other people's installations.

---

# Güvenlik politikası

## Açık bildirme

GitHub'ın özel formunu kullanın: **[Açık bildir](https://github.com/ubden/maestro/security/advisories/new)** (Security sekmesi → Advisories). Bildirimi yalnız bakıcılar okur. Herkese açık kayıt, PR ya da tartışma açmayın.

Şunları yazın: sürüm ya da commit ve parça (panel, merkez, ajan, SENSEI, TV uygulaması, güncelleyici); saldırganın başta neye ihtiyacı olduğu ve ne kazandığı; kendi kurulumunuzda denediğiniz adımlar. Günlüklerden ve ekran görüntülerinden gerçek belirteci, adresi ve kişisel veriyi çıkarın.

**Bu depoda gizli değer ya da kişisel veri bulursanız aynı yoldan bildirin.** Alıntı olarak bile herkese açık bir kayda yazmayın.

## Sonra ne olur

Küçük bir projeyiz; bunlar söz değil hedeftir: 7 günde ilk yanıt, 14 günde değerlendirme, 90 günde düzeltme ya da plan. Düzeltme yayınlanınca size haber verir, bir güvenlik duyurusu yayımlar ve isterseniz adınızı yazarız. O zamana kadar bildirimi gizli tutun. Ödül programı yoktur.

Yalnız son sürüm ve `main` dalının güncel hâli düzeltme alır. Kapsam ve bilinen sınırlar yukarıdaki listelerle aynıdır; Türkçe ayrıntı [güvenlik modelindedir](belgeler/guvenlik-modeli.md). Yalnız size ait sistemlerde deneme yapın.
