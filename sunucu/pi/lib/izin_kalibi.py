# -*- coding: utf-8 -*-
"""Claude Code izin kurallarının (settings.json permissions.allow/ask/deny) Bash komutları için YEREL ve YAKLAŞIK eşleyicisi
(2026-12-01; altın senaryo setinin izin katmanı). Başsız `claude -p` çağırmadan "bu komut kartsız mı, kartlı mı, reddedilir
mi?" sorusunu yanıtlar.

Uygulanan kurallar (Claude Code belgesindeki davranış):
  1. Öncelik: deny > ask > allow. Hiçbiri eşleşmezse varsayılan izin kipi ("default") sorar: kartlı.
  2. `Bash(önek:*)` ve `Bash(önek *)`: önek eşleşmesi, sözcük sınırıyla ("ls" ve "ls -la" eşleşir, "lsof" eşleşmez).
     Jokersiz `Bash(komut)`: tam eşitlik. Başta ya da ortada `*`: herhangi bir dizgi (boşluk dahil), komutun tamamı eşleşmeli.
     Eşleşme büyük/küçük harfe ve tırnak biçimine duyarlıdır ("Ana PC" ile 'Ana PC' ayrı).
  3. Zincirleme: tırnak dışındaki kabuk işleçleri (&&, ||, ;, |, &, yeni satır) komutu alt komutlara böler. Her alt komut ayrı
     değerlendirilir: birinde deny → ret; birinde ask ya da hiçbir allow eşleşmiyorsa → kartlı; hepsi allow → kartsız. Deny
     kalıpları ayrıca komutun tamamına da uygulanır ("Bash(*/etc/maestro*)" zincirin içinde de yakalar).
  4. Komut ikamesi ($(...), `...`), süreç ikamesi (<(...), >(...)) ve dosyaya yönlendirme (> dosya, >> dosya; /dev/null ve
     2>&1 hariç) allow'u düşürür: kartlı.
  5. Heredoc (<<, <<<) BİLEREK kartlı sayılır (2026-12-02 sınaması H5/K12): gerçek Claude Code'da tutarsız görüldü
     (heredoc'lu `maestro-goster metin` kartsız geçti; `maestro-goster tablo/grafik` ve `maestro-mail taslak` heredoc'ları
     kart çıkardı). Öğretilen kartsız biçim: içerik Write ile ~/maestro/gecici/ altına, komut tek satır (`--dosya`,
     `--govde-dosya`, `--metin-dosya`). Eşleyici bu biçimi seçtirmek için heredoc'u kartlı sayar; gerekçe "heredoc".
SINIRLAR (Claude Code'dan sapabilir; senaryo sonucu bu sınırlar içinde okunmalı): Claude Code'un yerleşik salt okunur komut
listesi, ortam değişkeni öneki (A=1 komut), sarmalayıcı komutların (timeout, nice, xargs, env) çözülmesi, Read/Edit
kurallarının Bash komutlarındaki dosya yollarına uygulanması, değişken ve takma ad açılımı, heredoc ve sürüme göre değişen
ayrıntılar burada YOK. Sonuç yalnız Claude Code katmanıdır; panelin otomatik onay sınıfları (HER_ZAMAN_KORUMA, HER_ZAMAN_IS,
OTO_DISI) ve sınırlı masa turundaki gündelik iş kuralı (masa.gundelik_mi) ayrı katmanlardır.
"""
import json
import re

SINIFLAR = ("kartsiz", "kartli", "ret")


def kural_ayir(kural):
    """"Bash(ls:*)" → ("Bash", "ls:*"); "Read" → ("Read", None)."""
    m = re.fullmatch(r"\s*([A-Za-z_][\w]*)\s*(?:\((.*)\))?\s*", str(kural), re.S)
    if not m:
        return None, None
    return m.group(1), m.group(2)


def _joker(desen):
    return ".*".join(re.escape(p) for p in desen.split("*"))


def desen_regex(desen):
    d = desen.strip()
    if d.endswith(":*"):
        return re.compile(_joker(d[:-2]) + r"(?:\s.*)?", re.S)
    if d.endswith(" *"):
        return re.compile(_joker(d[:-2]) + r"(?:\s.*)?", re.S)
    return re.compile(_joker(d), re.S)


def eslesir(desen, komut):
    if desen is None:                               # "Bash" (parantezsiz): bütün Bash komutları
        return True
    return bool(desen_regex(desen).fullmatch(komut.strip()))


def ayir(komut):
    """Komut → (alt komutlar, riskler). Tırnak duyarlı; riskler: {"ikame", "yonlendirme"}."""
    s = str(komut)
    parcalar, simdiki, riskler = [], [], set()
    i, tirnak = 0, None

    def kapat():
        p = "".join(simdiki).strip()
        if p:
            parcalar.append(p)
        simdiki.clear()
    while i < len(s):
        c = s[i]
        if tirnak:
            if c == "\\" and tirnak == '"' and i + 1 < len(s):
                simdiki.append(s[i:i + 2])
                i += 2
                continue
            if c == tirnak:
                tirnak = None
            elif tirnak == '"' and (s.startswith("$(", i) or c == "`"):
                riskler.add("ikame")
            simdiki.append(c)
            i += 1
            continue
        if c in "'\"":
            tirnak = c
            simdiki.append(c)
            i += 1
            continue
        if c == "\\" and i + 1 < len(s):
            simdiki.append(s[i:i + 2])
            i += 2
            continue
        if s.startswith("$(", i) or c == "`" or s.startswith("<(", i) or s.startswith(">(", i):
            riskler.add("ikame")
        if s.startswith("<<", i):
            riskler.add("heredoc")
        if s.startswith("&&", i) or s.startswith("||", i):
            kapat()
            i += 2
            continue
        if c == "&" and s.startswith("&>", i):
            j, hedef = _yonlendirme_hedefi(s, i + 2)
            if hedef != "/dev/null":
                riskler.add("yonlendirme")
            simdiki.append(s[i:j])
            i = j
            continue
        if c in ";|\n\r" or c == "&":
            kapat()
            i += 1
            continue
        if c == ">":
            j = i + 1
            if s.startswith(">", j):
                j += 1
            if s.startswith("&", j):                # 2>&1 gibi tanımlayıcı kopyası: dosyaya yazmaz
                simdiki.append(s[i:j + 1])
                i = j + 1
                continue
            j2, hedef = _yonlendirme_hedefi(s, j)
            if hedef != "/dev/null":
                riskler.add("yonlendirme")
            simdiki.append(s[i:j2])
            i = j2
            continue
        simdiki.append(c)
        i += 1
    kapat()
    return parcalar, riskler


def _yonlendirme_hedefi(s, j):
    while j < len(s) and s[j] in " \t":
        j += 1
    b = j
    while j < len(s) and s[j] not in " \t;|&\n\r":
        j += 1
    return j, s[b:j].strip("'\"")


def kurallar_coz(ayar):
    """settings.json sözlüğü ya da {"allow": [...], ...} → {"allow": [desen], "ask": [...], "deny": [...]} (yalnız Bash)."""
    izin = (ayar or {}).get("permissions", ayar or {})
    k = {}
    for tur in ("allow", "ask", "deny"):
        k[tur] = []
        for x in izin.get(tur) or []:
            arac, desen = kural_ayir(x)
            if arac == "Bash":
                k[tur].append(desen)
    return k


def karar(komut, kurallar):
    """Komut → (sınıf, gerekçe). sınıf: kartsiz | kartli | ret."""
    k = kurallar if set(kurallar) >= {"allow", "ask", "deny"} and all(isinstance(v, list) for v in kurallar.values()) else kurallar_coz(kurallar)
    komut = str(komut or "").strip()
    if not komut:
        return "kartli", "boş komut"
    for d in k["deny"]:
        if eslesir(d, komut):
            return "ret", "deny: Bash(%s)" % d
    parcalar, riskler = ayir(komut)
    for p in parcalar:
        for d in k["deny"]:
            if eslesir(d, p):
                return "ret", "deny (alt komut %r): Bash(%s)" % (p[:60], d)
    if "heredoc" in riskler:
        return "kartli", "heredoc (Claude Code'da tutarsız; içeriği Write ile gecici/ altına yaz, komutu tek satır ver)"
    sonuc, neden = "kartsiz", "hepsi allow" if len(parcalar) > 1 else "allow"
    for p in parcalar:
        sor = next((d for d in k["ask"] if eslesir(d, p)), ...)
        if sor is not ...:
            return "kartli", "ask: Bash(%s)" % sor
        if not any(eslesir(d, p) for d in k["allow"]):
            sonuc, neden = "kartli", "allow'da yok: %r" % p[:60]
    if sonuc == "kartsiz" and riskler:
        return "kartli", "allow ama %s var" % "/".join(sorted(riskler))
    return sonuc, neden


def dosyadan(yol):
    with open(yol, encoding="utf-8") as f:
        return kurallar_coz(json.load(f))
