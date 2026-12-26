# -*- coding: utf-8 -*-
"""Taslak önizlemesini, `sandbox` özellikli bir iframe'de gösterilecek kendi kendine yeten
HTML parçasına çevirir. Betik yok, dış kaynak yok; her şey kaçışlanır. Taslağın gövde
HTML'i yalnız izin listeli süzgeçten (`html_suz`) geçtikten sonra eklenir."""
from __future__ import annotations

import html as _html
import re
from html.parser import HTMLParser

IZINLI = {"p", "br", "b", "strong", "i", "em", "u", "a", "ul", "ol", "li", "blockquote", "div", "span",
          "table", "tr", "td", "th"}
_BOS = {"br"}
# İçeriği de (metni dahil) tümüyle atılan etiketler.
_ICERIK_AT = {"script", "style", "head", "title", "noscript", "template", "svg", "math", "object",
              "iframe", "frameset", "applet", "select", "textarea", "xmp"}
_HREF_RE = re.compile(r"^(https?://|mailto:)[^\s\x00-\x1f\"'<>`]*$", re.I)


class _Suzgec(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.p, self.yigin, self.atla = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in _ICERIK_AT:
            self.atla += 1
            return
        if self.atla or tag not in IZINLI:
            return
        if tag in _BOS:
            self.p.append("<br>")
            return
        if tag == "a":
            href = ""
            for ad, deger in attrs:
                if ad == "href" and deger:
                    href = deger.strip()
            if _HREF_RE.match(href):
                self.p.append(f'<a href="{_html.escape(href, quote=True)}" rel="noopener noreferrer nofollow">')
            else:
                self.p.append("<a>")
        else:
            self.p.append(f"<{tag}>")
        self.yigin.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag in _ICERIK_AT:
            return
        self.handle_starttag(tag, attrs)
        if tag in IZINLI and tag not in _BOS and not self.atla:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in _ICERIK_AT:
            self.atla = max(0, self.atla - 1)
            return
        if self.atla or tag not in IZINLI or tag in _BOS or tag not in self.yigin:
            return
        while self.yigin:   # arada açık kalanları da kapat: çıktı hep dengeli olsun
            acik = self.yigin.pop()
            self.p.append(f"</{acik}>")
            if acik == tag:
                break

    def handle_data(self, data):
        if not self.atla:
            self.p.append(_html.escape(data, quote=True))

    def sonuc(self):
        while self.yigin:
            self.p.append(f"</{self.yigin.pop()}>")
        return "".join(self.p)


def html_suz(icerik):
    """İzin listeli HTML süzgeci. Kalan etiketler: p, br, b, strong, i, em, u, a (yalnız
    http/https/mailto `href`), ul, ol, li, blockquote, div, span, table, tr, td, th; hiçbirinde
    başka öznitelik kalmaz. Stil, görsel, betik, olay işleyici, yorum ve bilinmeyen etiketler
    atılır (bilinmeyen etiketin metni kaçışlanarak kalır; script/style/head içeriği kalmaz)."""
    s = _Suzgec()
    try:
        s.feed(str(icerik or ""))
        s.close()
    except Exception:
        pass
    return s.sonuc()


def insan_boyut(n):
    """Bayt sayısını okunur boyuta çevirir (1,5 MB gibi)."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "?"
    for birim in ("B", "KB", "MB", "GB"):
        if n < 1024 or birim == "GB":
            return f"{int(n)} B" if birim == "B" else f"{n:.1f} {birim}".replace(".", ",")
        n /= 1024


_STIL = {
    "kap": "font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;font-size:14px;line-height:1.5;"
           "color:#e6e8eb;background:#14171c;border:1px solid #2b3038;border-radius:10px;padding:16px;"
           "max-width:860px;word-break:break-word;overflow-wrap:anywhere",
    "tablo": "border-collapse:collapse;width:100%;margin:0 0 12px 0",
    "etiket": "color:#8b94a3;padding:3px 12px 3px 0;vertical-align:top;white-space:nowrap;width:1%;"
              "font-weight:600;text-align:left",
    "deger": "padding:3px 0;vertical-align:top;color:#e6e8eb",
    "uyari": "background:#3a2a10;border:1px solid #8a5a12;color:#ffd58a;border-radius:8px;padding:8px 12px;"
             "margin:0 0 12px 0",
    "govde": "background:#1b1f26;border:1px solid #2b3038;border-radius:8px;padding:12px 14px;color:#e6e8eb",
    "kucuk": "color:#8b94a3;font-size:12px",
    "ozet": "color:#8b94a3;font-size:12px;font-family:ui-monospace,Consolas,monospace;margin:10px 0 0 0;"
            "word-break:break-all",
}


def _k(deger):
    return _html.escape(str(deger if deger is not None else ""), quote=True)


def _satir(etiket, deger_html):
    return (f'<tr><th style="{_STIL["etiket"]}">{_k(etiket)}</th>'
            f'<td style="{_STIL["deger"]}">{deger_html}</td></tr>')


def _liste(degerler):
    if isinstance(degerler, str):
        degerler = [degerler]
    return "<br>".join(_k(d) for d in (degerler or [])) or f'<span style="{_STIL["kucuk"]}">(yok)</span>'


def onizleme_html(onizleme):
    """`posta.onizleme()` sözlüğünden HTML parçası üretir: Kimden / Kime / Bilgi / Konu / ekler
    (ad + okunur boyut) / uyarılar / gövde. Satır içi CSS, koyu zemine uygun; betik ve dış kaynak
    içermez. Tüm alanlar kaçışlanır, gövde `html_suz` süzgecinden geçer."""
    o = onizleme or {}
    g = o.get("gonderen")
    gonderen = (g.get("metin") or g.get("adres") or "") if isinstance(g, dict) else (g or "")
    p = [f'<div style="{_STIL["kap"]}">', f'<table style="{_STIL["tablo"]}">']
    p.append(_satir("Kimden", _k(gonderen)))
    p.append(_satir("Kime", _liste(o.get("kime"))))
    if o.get("bilgi"):
        p.append(_satir("Bilgi", _liste(o.get("bilgi"))))
    if o.get("gizli"):
        p.append(_satir("Gizli", _liste(o.get("gizli"))))
    p.append(_satir("Konu", f"<b>{_k(o.get('konu'))}</b>" if o.get("konu")
                    else f'<span style="{_STIL["kucuk"]}">(konu yok)</span>'))
    ekler = o.get("ekler") or []
    if ekler:
        p.append(_satir("Ekler", "<br>".join(
            f"{_k(e.get('ad'))} <span style=\"{_STIL['kucuk']}\">({_k(insan_boyut(e.get('boyut')))}"
            f"{', satır içi' if e.get('satir_ici') else ''})</span>" for e in ekler)))
    p.append("</table>")
    uyarilar = o.get("uyarilar") or []
    if uyarilar:
        p.append(f'<div style="{_STIL["uyari"]}"><b>Uyarılar</b><ul style="margin:4px 0 0 0;padding-left:20px">'
                 + "".join(f"<li>{_k(u)}</li>" for u in uyarilar) + "</ul></div>")
    if o.get("yanit_mi"):
        p.append(f'<div style="{_STIL["kucuk"]};margin:0 0 6px 0">Yanıt taslağı'
                 f'{": aşağıda alıntılanan geçmiş de gönderilecek" if o.get("alinti_var") else ""}.</div>')
    govde = html_suz(o.get("govde_html")) if o.get("govde_html") else \
        _k(o.get("govde_metin")).replace("\n", "<br>")
    p.append(f'<div style="{_STIL["govde"]}">{govde or "<i>(gövde boş)</i>"}</div>')
    if o.get("ozet"):
        p.append(f'<div style="{_STIL["ozet"]}">Özet (SHA-256): {_k(o.get("ozet"))}</div>')
    p.append("</div>")
    return "".join(p)
