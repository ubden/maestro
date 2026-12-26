# -*- coding: utf-8 -*-
"""Cloudflare Access belirteci (`Cf-Access-Jwt-Assertion`) doğrulaması; yalnız standart kitaplık.

Panelin posta onay ucu bu belirteci ister. Tünelden gelen gerçek tarayıcı isteğine belirteci Cloudflare ekler ve
Cloudflare'in özel anahtarıyla imzalar (RS256). Aynı cihazdaki bir süreç `Cf-Ray`, `Cf-Access-Authenticated-User-Email`
gibi başlıkları kendisi yazabilir, geçerli imzayı üretemez. Doğrulananlar:

- imza: takımın `https://<takım>.cloudflareaccess.com/cdn-cgi/access/certs` anahtarları (yalnız RSA, en az 2048 bit,
  PKCS#1 v1.5 + SHA-256; beklenen kodlama kurulup sabit zamanlı karşılaştırılır, imza ayrıştırılmaz),
- `iss` = https://<takım>.cloudflareaccess.com, `aud` yapılandırılan AUD etiketlerinden biri,
- `exp` / `nbf` / `iat` (60 sn saat payı), `type` varsa "app", `email` dolu.

Sınır (dürüstçe): doğrulama belirtecin taklit edilemeyeceğini kanıtlar; ele geçirilmiş geçerli bir belirtecin süresi
içinde yeniden kullanılmasını engellemez (bkz. BENIOKU "Güvenlik sınırı").
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time

TAKIM_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.cloudflareaccess\.com$")
_B64_RE = re.compile(r"^[A-Za-z0-9_-]*$")
_SHA256_DIGESTINFO = bytes.fromhex("3031300d060960864801650304020105000420")
EN_KUCUK_BIT = 2048
EN_UZUN_BELIRTEC = 16384


class ErisimHatasi(Exception):
    """Belirteç kabul edilmedi; `kod` kısa nedendir (belirtecin kendisini içermez)."""

    def __init__(self, kod):
        super().__init__(kod)
        self.kod = kod


class AnahtarYok(ErisimHatasi):
    """Belirtecin `kid` anahtarı eldeki listede yok: çağıran anahtarları yenileyip bir kez daha dener."""


def _b64(parca):
    if not _B64_RE.match(parca):
        raise ErisimHatasi("bicim")
    return base64.urlsafe_b64decode(parca + "=" * (-len(parca) % 4))


def _tamsayi(parca):
    return int.from_bytes(_b64(parca), "big")


def anahtarlar_coz(jwks):
    """`/cdn-cgi/access/certs` yanıtındaki JWK listesinden {kid: (n, e)} çıkarır; zayıf ya da RSA dışı anahtarlar atlanır."""
    sonuc = {}
    for k in (jwks or {}).get("keys") or []:
        try:
            if k.get("kty") != "RSA" or k.get("alg", "RS256") != "RS256" or not k.get("kid"):
                continue
            n, e = _tamsayi(k["n"]), _tamsayi(k["e"])
        except (KeyError, ValueError, TypeError, ErisimHatasi):
            continue
        if n.bit_length() >= EN_KUCUK_BIT and e == 65537:
            sonuc[str(k["kid"])] = (n, e)
    return sonuc


def rsa_dogrula(n, e, imza, ileti):
    """RSASSA-PKCS1-v1_5 / SHA-256 imza doğrulaması (yalnız açık anahtar işlemi)."""
    k = (n.bit_length() + 7) // 8
    if len(imza) != k:
        return False
    s = int.from_bytes(imza, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = _SHA256_DIGESTINFO + hashlib.sha256(ileti).digest()
    if k < len(t) + 11:
        return False
    beklenen = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, beklenen)


def dogrula(belirtec, anahtarlar, aud, takim, simdi=None, pay=60):
    """Belirteci doğrular ve iddialarını (claims) döndürür; geçmezse `ErisimHatasi` (ya da `AnahtarYok`) yükseltir.

    `anahtarlar`: `anahtarlar_coz` çıktısı. `aud`: kabul edilen AUD etiketleri (liste ya da virgüllü dizgi).
    `takim`: <takım>.cloudflareaccess.com."""
    if not TAKIM_RE.match(str(takim or "")):
        raise ErisimHatasi("takim")
    if isinstance(aud, str):
        aud = aud.split(",")
    kabul = {a.strip() for a in (aud or []) if a and a.strip()}
    if not kabul:
        raise ErisimHatasi("aud_ayari")
    belirtec = str(belirtec or "").strip()
    if not belirtec or len(belirtec) > EN_UZUN_BELIRTEC or belirtec.count(".") != 2:
        raise ErisimHatasi("belirtec_yok")
    bas64, govde64, imza64 = belirtec.split(".")
    try:
        bas, iddia = json.loads(_b64(bas64)), json.loads(_b64(govde64))
    except (ValueError, UnicodeDecodeError):
        raise ErisimHatasi("bicim") from None
    if not isinstance(bas, dict) or not isinstance(iddia, dict):
        raise ErisimHatasi("bicim")
    if bas.get("alg") != "RS256":                 # "none", HS256 ve diğerleri kabul edilmez
        raise ErisimHatasi("alg")
    anahtar = (anahtarlar or {}).get(str(bas.get("kid") or ""))
    if anahtar is None:
        raise AnahtarYok("anahtar_yok")
    if not rsa_dogrula(anahtar[0], anahtar[1], _b64(imza64), (bas64 + "." + govde64).encode("ascii")):
        raise ErisimHatasi("imza")
    if iddia.get("iss") != "https://" + takim:
        raise ErisimHatasi("iss")
    hedef = iddia.get("aud")
    hedef = [hedef] if isinstance(hedef, str) else hedef if isinstance(hedef, list) else []
    if not kabul.intersection(str(x) for x in hedef):
        raise ErisimHatasi("aud")
    simdi = time.time() if simdi is None else simdi
    try:
        exp = float(iddia["exp"])
    except (KeyError, TypeError, ValueError):
        raise ErisimHatasi("exp") from None
    if exp < simdi - pay:
        raise ErisimHatasi("suresi_doldu")
    for alan in ("nbf", "iat"):
        if alan in iddia:
            try:
                if float(iddia[alan]) > simdi + pay:
                    raise ErisimHatasi(alan)
            except (TypeError, ValueError):
                raise ErisimHatasi(alan) from None
    if "type" in iddia and iddia["type"] != "app":
        raise ErisimHatasi("tur")
    if "@" not in str(iddia.get("email") or ""):
        raise ErisimHatasi("eposta")
    return iddia
