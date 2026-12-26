# Contributing to Maestro

[Türkçe](#maestroya-katkı)

Thank you for helping. Issues and pull requests are welcome in English or Turkish. Code comments, commit messages and the interface are in Turkish; if you do not write Turkish, use English and we will translate.

By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities [privately](SECURITY.md), never in an issue.

## Before you start

- **Small fix:** open a pull request.
- **New feature, new dependency, or a change to approvals, permissions, updates or the protocol:** open an issue first. We may say no to things that only one setup needs.
- **No real data.** Use invented names, `example.com` or `ornek.com`, and addresses from `192.0.2.0/24`, `198.51.100.0/24` or `203.0.113.0/24`. This includes logs and screenshots.

## Set up and test

You need Go 1.25, Python 3.11 or newer and Node.js 22 or newer.

```sh
git clone https://github.com/<you>/maestro && cd maestro
git switch -c kisa-konu
python3 -m venv .venv && . .venv/bin/activate
pip install -r sunucu/pi/requirements.txt pytest playwright
playwright install chromium
```

Run what your change touches; CI runs all of it.

```sh
gofmt -l .                      # must print nothing
CGO_ENABLED=0 go vet ./...
go test -p 1 -count=1 ./...
(cd sunucu/posta && python -m pytest -q test_panel_*.py test_masa.py test_ekart.py test_gorev_defteri.py)
(cd sunucu/pi/lib && python -m unittest discover -p "test_*.py")
node --test ajan/el/web/*.test.mjs sunucu/posta/*.test.mjs sunucu/pi/lib/test_*.mjs
```

Run the tests on Linux or WSL, from a clone on the Linux file system. `test_panel_kaynak.py` measures time and can fail on a busy machine; repeat it when the machine is idle.

For the TV app use JDK 17: `cd tv && ./gradlew testReleaseUnitTest`. For SENSEI see `sensei/GELISTIRME.md`. To see the console with sample data, run `python sunucu/posta/onizleme_konsol.py`. If your change alters how the console looks in the documentation, renew the pictures with `python sunucu/posta/onizleme_belge.py belgeler/gorseller` (needs `aiohttp`, `playwright` and once `playwright install chromium`) and look at each one before you commit it.

## What we look for

- One topic per pull request, with a test that fails without the change.
- The documentation changes in the same pull request as the behaviour. The two languages of the README and of the visual guide change together; `test_belgeler.py` checks links, pictures and steps.
- No new runtime dependency if the standard library can do it. A new one also needs a row in `THIRD_PARTY_NOTICES.md`.
- In the console: no `innerHTML`, `eval` or external addresses. Some tests read the source text, so a deliberate change updates its test too.
- You understand every line you submit, whichever tools you used to write it.

[`REVIEW.md`](REVIEW.md) has the full review rules.

## Sign off your commits

We use the [Developer Certificate of Origin](https://developercertificate.org/), not a contributor license agreement. Add a sign-off line with your own name to every commit:

```sh
git commit -s -m "Merkez: eşleştirme kodunun süresi ekranda"
```

The line `Signed-off-by: Your Name <you@example.com>` means that you agree to the certificate below. You can use your GitHub `noreply` address. If you forgot it, run `git rebase --signoff main` and force-push your branch.

Contributions are licensed under the project's license, [Apache-2.0](LICENSE). You keep your copyright.

## What happens to your pull request

1. A maintainer reads the diff and then approves the CI run. CI has no secrets on pull requests from forks.
2. Our review bot does not run on forks. A person reviews your change, usually within a week.
3. When it is ready, the maintainer moves your commits to a branch in this repository, keeping your authorship and your sign-off, and links it to your pull request.
4. There it takes the same path as our own changes: CI and the review bot, then quality checks, then technical approval, then a squash merge that names you as co-author.
5. It reaches users with the next signed release.

Your pull request may be closed instead of merged at step 3. That is expected; the link shows where your change went.

## Developer Certificate of Origin

```text
Developer Certificate of Origin
Version 1.1

Copyright (C) 2004, 2006 The Linux Foundation and its contributors.

Everyone is permitted to copy and distribute verbatim copies of this
license document, but changing it is not allowed.


Developer's Certificate of Origin 1.1

By making a contribution to this project, I certify that:

(a) The contribution was created in whole or in part by me and I
    have the right to submit it under the open source license
    indicated in the file; or

(b) The contribution is based upon previous work that, to the best
    of my knowledge, is covered under an appropriate open source
    license and I have the right under that license to submit that
    work with modifications, whether created in whole or in part
    by me, under the same open source license (unless I am
    permitted to submit under a different license), as indicated
    in the file; or

(c) The contribution was provided directly to me by some other
    person who certified (a), (b) or (c) and I have not modified
    it.

(d) I understand and agree that this project and the contribution
    are public and that a record of the contribution (including all
    personal information I submit with it, including my sign-off) is
    maintained indefinitely and may be redistributed consistent with
    this project or the open source license(s) involved.
```

---

# Maestro'ya katkı

Kayıt ve PR'ları Türkçe ya da İngilizce açabilirsiniz. Katılarak [davranış kurallarını](CODE_OF_CONDUCT.md) kabul etmiş olursunuz. Güvenlik açığını kayıt açarak değil [özel olarak](SECURITY.md) bildirin.

**Başlamadan önce**

- Küçük düzeltme için doğrudan PR açın.
- Yeni özellik, yeni bağımlılık ya da onay, izin, güncelleme ve protokol değişikliği için önce kayıt açın. Yalnız tek bir kurulumun işine yarayan şeyi almayabiliriz.
- Gerçek veri kullanmayın: uydurma ad, `ornek.com` ya da `example.com`, yukarıdaki belge adresleri. Günlük ve ekran görüntüsü de buna dahildir.

**Kurulum ve sınama** komutları yukarıdadır. Değişikliğinizin dokunduğu sınamaları koşun; CI hepsini koşar. Python sınamalarını Linux'ta ya da WSL'de, Linux diskindeki bir klonda koşun. `test_panel_kaynak.py` süre ölçer ve yoğun makinede düşebilir; makine boşken yineleyin.

**Beklediklerimiz:** PR başına tek konu ve o değişiklik olmadan düşen bir sınama; davranışla aynı PR'da belge (README'nin ve görsel kılavuzun iki dili birlikte değişir); standart kitaplık yetiyorsa yeni bağımlılık yok; konsolda `innerHTML`, `eval` ve dış adres yok; hangi araçla yazmış olursanız olun her satırı anlamış olmanız. İnceleme kurallarının tamamı [`REVIEW.md`](REVIEW.md) dosyasındadır.

**Commit onayı:** Katkı sözleşmesi (CLA) istemiyoruz, yukarıdaki Developer Certificate of Origin'i kullanıyoruz. Her commit'i `git commit -s` ile atın. Katkınız projenin lisansıyla ([Apache-2.0](LICENSE)) yayımlanır, telif hakkı sizde kalır.

**PR'ınızın yolu:** Bir bakıcı farkı okur, sonra CI'ı onaylar. İnceleme botu çatallarda çalışmaz; değişikliğinizi bir insan inceler. Hazır olunca commit'leriniz, yazar bilginiz ve onay satırınız korunarak bu depodaki bir dala alınır ve bizim değişikliklerimizle aynı sırayı izler: CI ve bot, kalite denetimi, teknik onay, sizi ortak yazar olarak anan tek commit'le birleştirme. Bu yüzden PR'ınız "birleştirildi" yerine "kapatıldı" görünebilir; bağlantı değişikliğin nereye gittiğini gösterir.
