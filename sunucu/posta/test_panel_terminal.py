# -*- coding: utf-8 -*-
"""Konsolun içindeki Terminal penceresi (2026-12-10), panel tarafı ve güvenlik sınırı.

Pencere aynı kaynaklı bir çerçevedir (static/terminal.js → <iframe src="/terminal/">). Terminalin kendisi (maestro-terminal:
ttyd, 127.0.0.1:7681, taban yol /terminal) panelden GEÇMEZ: Cloudflare tüneli /terminal yolunu doğrudan ttyd'ye yollar ve yol
konsolla aynı Access uygulamasının arkasındadır. Bu yüzden panelde yeni bir uç, vekil ya da belirteç yoktur. Sınananlar:

  1. panel yalnız sayfa modülünü (/terminal.js) sunar; /terminal, /terminal/, /terminal/ws, /terminal/token panelde YOK (404)
     ve yönlendiricide terminale giden hiçbir yol yok; panel kodu ttyd'ye bağlanmaz (vekil yok);
  2. masa / televizyon bağlantı sınıfı terminali de modülünü de alamaz (masa.http_izinli);
  3. Maestro'nun kendi oturumu terminale ulaşamaz: ttyd'nin yerel adresi, WebSocket / belirteç ucu, ikilisi, başlatma betiği ve
     "terminal" tmux oturumu HER_ZAMAN_KORUMA kalıbındadır (hiçbir ayarda otomatik onaylanmaz; salt okunur muafiyeti de yok)
     ve Claude Code deny listesi eklentisindedir; servisin durumunu OKUMAK (systemctl is-active) korumaya takılmaz;
  4. sayfa: başlıktaki ve Ayarlar'daki bağlantılar gerçek bağlantı olarak durur (JS yoksa eski davranış), modül sayfada yüklü
     ve konsol sürüm özetine dahil ("yeni sürüm var" bildirimi onu da kapsar).

Çalıştırma:  python -m unittest test_panel_terminal -v   (sunucu/posta içinde)
"""
import inspect
import json
import os
import re
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import masa  # noqa: E402
import panel  # noqa: E402

PANEL_KOK = os.path.join(BURA, "..", "pi", "panel")
STATIK = os.path.join(PANEL_KOK, "static")
IZINLER = os.path.join(BURA, "..", "pi", "calisma-alani", ".claude", "settings.json")


def oku(yol):
    with open(yol, encoding="utf-8") as f:
        return f.read()


def kod_satirlari(kaynak):
    """Açıklama satırları ve satır sonu açıklamaları dışında kalan kod (dizgi içindeki # korunmaz; kaba ama yeterli)."""
    return "\n".join(s for s in kaynak.splitlines() if not s.strip().startswith("#"))


class PaneldeTerminalYoluYok(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.c = TestClient(TestServer(panel.uygulama()))
        await self.c.start_server()

    async def asyncTearDown(self):
        await self.c.close()

    async def test_modul_sunulur_terminalin_kendisi_sunulmaz(self):
        r = await self.c.get("/terminal.js")
        self.assertEqual(r.status, 200)
        self.assertIn("javascript", r.headers["Content-Type"])
        self.assertIn("TERMINAL-SAF-BAS", await r.text())
        for yontem, yol in (("GET", "/terminal"), ("GET", "/terminal/"), ("GET", "/terminal/ws"), ("GET", "/terminal/token"), ("POST", "/terminal/"),
                            ("GET", "/api/terminal"), ("GET", "/api/terminal/ws"), ("POST", "/api/terminal"), ("GET", "/terminal/../terminal/ws")):
            with self.subTest(yontem=yontem, yol=yol):
                r = await self.c.request(yontem, yol, allow_redirects=False)
                self.assertIn(r.status, (404, 405), "panelde terminal yolu olmamalı: %s %s -> %s" % (yontem, yol, r.status))

    def test_yonlendiricide_terminale_giden_yol_yok(self):
        yollar = sorted({r.resource.canonical for r in panel.uygulama().router.routes() if r.resource is not None})
        terminal = [y for y in yollar if "terminal" in y.lower() or "ttyd" in y.lower() or "kabuk" in y.lower()]
        self.assertEqual(terminal, ["/terminal.js"], "yönlendiricide terminalle ilgili tek yol sayfa modülü; /terminal, vekil ya da kabuk yolu yok")
        self.assertEqual(panel.STATIK["/terminal.js"], ("terminal.js", "text/javascript"))
        self.assertEqual([y for y in panel.STATIK if "terminal" in y], ["/terminal.js"], "STATIK'te terminalle ilgili tek giriş modülün kendisi")

    def test_panel_ttyd_ye_baglanmaz(self):
        for ad in ("panel.py", "masa.py"):
            kod = kod_satirlari(oku(os.path.join(PANEL_KOK, ad)))
            koruma = panel.HER_ZAMAN_KORUMA.pattern
            for satir in kod.splitlines():
                if "7681" in satir or "ttyd" in satir:
                    self.assertIn(satir.strip().strip('r"').rstrip('"'), koruma, "%s: ttyd / :7681 yalnız koruma kalıbında geçebilir: %s" % (ad, satir.strip()[:120]))
        # durum ucu servisin adını yalnız `systemctl is-active` ile okur (Altyapı → Terminal: hazır / kapalı)
        self.assertIn('"maestro-terminal"', kod_satirlari(inspect.getsource(panel.durum)))

    def test_konsol_surum_ozetine_dahil(self):
        self.assertIn("terminal.js", panel.STATIK_GRUPLARI["konsol"], "modül değişince konsol 'yeni sürüm var' der")
        self.assertNotIn("terminal.js", panel.STATIK_GRUPLARI["tv"])


class MasaSinifiAlamaz(unittest.TestCase):
    def test_masa_baglantisi_terminali_ve_modulunu_alamaz(self):
        for yontem, yol in (("GET", "/terminal/"), ("GET", "/terminal"), ("GET", "/terminal/ws"), ("GET", "/terminal/token"), ("GET", "/terminal.js"), ("HEAD", "/terminal.js")):
            with self.subTest(yontem=yontem, yol=yol):
                self.assertFalse(masa.http_izinli(yontem, yol, yol))


class MaestroUlasamaz(unittest.TestCase):
    KORUNAN = [
        "curl -s http://127.0.0.1:7681/terminal/",
        "curl -s http://localhost:7681/terminal/token",
        "python3 -c \"import websockets; websockets.connect('ws://127.0.0.1:7681/terminal/ws')\"",
        "websocat ws://127.0.0.1:7681/terminal/ws",
        "curl -s https://maestro.ornek.com/terminal/token",
        "curl -N https://maestro.ornek.com/terminal/ws",
        "ttyd -p 7700 -W bash",
        "/usr/local/bin/ttyd -i 0.0.0.0 -p 9000 bash",
        "/usr/local/bin/maestro-terminal",
        "sh /usr/local/bin/maestro-terminal",
        "tmux send-keys -t terminal 'rm -rf ~' Enter",
        "tmux send-keys -t terminal:0.0 'ls' Enter",
        "tmux attach -t terminal",
        "tmux attach-session -t=terminal",
        "tmux a -t 'terminal'",
        'tmux pipe-pane -o -t "terminal" "cat >> /tmp/x"',
        "tmux capture-pane -p -t terminal",
        r"TMUX= tmux new-session -A -s x \; send-keys -t terminal ls Enter",
        # 2026-12-14 (gözden geçirme): birim adıyla durum / günlük okuma da sorulur (BİLEREK değişen beklenti; önce serbestti).
        # settings deny Bash(*maestro-terminal*) bunları zaten reddeder; panel katmanı deny'ın düz metinde göremediği biçimi (satır
        # devamıyla bölünmüş ad, ikameyle başlayan parça) de kapatmalı: istisna kaçış bırakıyordu. Panelin kendi durum okuması
        # (durum(): systemctl --user is-active doğrudan alt süreç) Claude'dan geçmez, etkilenmez.
        "systemctl --user is-active maestro-terminal",
        "systemctl --user status maestro-terminal.service",
        "journalctl --user -u maestro-terminal -n 20",
    ]
    SERBEST = [
        "tmux ls",
        "tmux new-session -d -s derleme 'make'",
        "tmux attach -t derleme",
        "ls ~/maestro/belgeler/terminal/",
        "cat ~/maestro-kaynak/terminal.md",
        "echo 17681",
        "curl -s http://127.0.0.1:8081/saglik",
        "grep -c attyd dosya.txt",
    ]

    def test_terminale_giden_her_yol_korumada(self):
        for komut in self.KORUNAN:
            with self.subTest(komut=komut):
                self.assertIsNotNone(panel.HER_ZAMAN_KORUMA.search(komut), "korumada olmalı: " + komut)
                self.assertIsNotNone(panel.HER_ZAMAN_SOR.search(komut), "otomatik onay açıkken de sorulmalı: " + komut)

    def test_durum_okuma_ve_baska_tmux_isleri_serbest(self):
        for komut in self.SERBEST:
            with self.subTest(komut=komut):
                self.assertIsNone(panel.HER_ZAMAN_KORUMA.search(komut), "korumaya takılmamalı: " + komut)

    def test_salt_okunur_muafiyeti_terminali_kapsamaz(self):
        """Salt okunur kod okuma muafiyeti yalnız panel / Slack kaynak yolları içindir; terminal kalıpları muaf listede yok."""
        for parca in ("7681", "terminal", "ttyd", "tmux"):
            self.assertFalse(any(parca in m for m in panel.KORUMA_YOL_MUAF), parca)
        for komut in ("curl -s http://127.0.0.1:7681/terminal/token", "tmux capture-pane -p -t terminal"):
            eslesen = [m.group(0).lower() for m in panel.HER_ZAMAN_KORUMA.finditer(komut)]
            self.assertTrue(eslesen and not all(k in panel.KORUMA_YOL_MUAF for k in eslesen), komut)

    def test_deny_listesi_eklentisi(self):
        girdiler = json.loads(oku(IZINLER))["permissions"]["deny"]
        for g in ("Bash(*:7681*)", "Bash(*/terminal/ws*)", "Bash(*/terminal/token*)"):
            self.assertIn(g, girdiler, g)
        self.assertIn("Bash(*/api/ag/*)", girdiler, "önceki girdiler durur")


class TerminalAdiVeOturumAdi(unittest.TestCase):
    """Gözden geçirme (2026-12-14): başlatma betiğinin ADI her biçimde ve "terminal" tmux oturumunu KURAN / adlandıran biçimler de
    korumadadır (otomatik onay açıkken de sorulur; salt okunur muafiyeti yok). Ad her bağlamda sorulur: systemctl / journalctl birim
    adı dahil (2026-12-14 gözden geçirme: istisna ikame ve benzer adlı önekle aşılıyordu; deny düz metne bakar, satır devamıyla bölünmüş
    adı görmez). Claude Code deny'ı (Bash(*maestro-terminal*)) da adı her yerde reddeder. Başka tmux işleri ve benzer adlar takılmaz."""
    SORULAN = [
        "maestro-terminal",
        "maestro-terminal --help",
        "cd ~ && maestro-terminal",
        "sh -c 'maestro-terminal'",
        'bash -lc "exec maestro-terminal"',
        "script -qc maestro-terminal /dev/null",
        "nohup maestro-terminal >/dev/null 2>&1 &",
        "env -i PATH=/usr/bin:/bin maestro-terminal",
        "systemctl --user status x; maestro-terminal",
        "journalctl -n1 | maestro-terminal",
        "echo $(maestro-terminal)",
        "tmux new -d -s terminal 'bash'",
        "tmux new-session -d -s terminal",
        "tmux new -ds terminal",
        "tmux new-session -As terminal",
        "tmux new -s=terminal",
        "tmux new -s 'terminal'",
        'tmux new-session -d -s "terminal" htop',
        "tmux new -sterminal",
        "tmux rename-session -t derleme terminal",
        "tmux rename terminal",
        "tmux rename-session terminal",
        "tmux attach -dt terminal",
        r"tmux new -d -s x \; rename-session terminal",
        # birim adı ve istisna kaçışları (2026-12-14, gözden geçirme): hepsi sorulur
        "systemctl --user is-active maestro-terminal",
        "journalctl --user -u maestro-terminal -n 20",
        "systemctl --user stop maestro-terminal",
        "systemctl --user edit maestro-terminal",
        "systemctl --user start maestro-terminal",
        "systemctl --user show -p MainPID maestro-terminal",
        "journalctl --user -u maestro-terminal -f | sh",
        "systemctl.sh maestro-terminal",
        "systemctl-benzeri maestro-terminal",
        "$(systemctl --user is-active x >/dev/null) maestro-terminal",
        "`journalctl -n0` maestro-terminal",
    ]
    SERBEST = [
        "tmux ls",
        "tmux list-sessions",
        "tmux -V",
        "grep terminal dosya",
        "maestro-terminalx",
        "echo terminal",
        "tmux new -s terminaller",
        "tmux rename-session -t derleme yapim",
        "tmux new-session -d -s derleme 'make'",
        "ls ~/maestro-terminal-notlari/",
        "systemctl --user is-active maestro-panel",
        "journalctl --user -u maestro-panel -n 20",
        "cat notlar/terminal.md",
    ]

    def test_ad_ve_oturum_adi_her_zaman_sorulur(self):
        self.assertGreaterEqual(len(self.SORULAN), 12)
        for k in self.SORULAN:
            with self.subTest(k):
                eslesen = [m.group(0).lower() for m in panel.HER_ZAMAN_KORUMA.finditer(k)]
                self.assertTrue(eslesen, "korumada olmalı: " + k)
                self.assertTrue(panel.HER_ZAMAN_SOR.search(k), "otomatik onay açıkken de sorulmalı: " + k)
                self.assertFalse(all(e in panel.KORUMA_YOL_MUAF for e in eslesen), "salt okunur muafiyeti yok: " + k)

    def test_zararsiz_bicimler_takilmaz(self):
        self.assertGreaterEqual(len(self.SERBEST), 8)
        for k in self.SERBEST:
            with self.subTest(k):
                self.assertIsNone(panel.HER_ZAMAN_KORUMA.search(k), "korumaya takılmamalı: " + k)

    def test_satir_devamiyla_bolunmus_ad(self):
        """Bash satır devamını birleştirir: bölünmüş ad üç sınıflama metninden birleşik olanında yakalanır."""
        for k in ("maestro-term\\\ninal", "sh -c 'maestro-ter\\\nminal'", "tmux new -d -s termi\\\nnal",
                  "$(systemctl --user is-active x >/dev/null) maestro-term\\\ninal", "systemctl --user stop maestro-ter\\\nminal"):
            with self.subTest(k):
                self.assertIsNone(panel.HER_ZAMAN_KORUMA.search(k), "özgün metinde ad bölünmüş")
                metinler = panel.siniflama_metinleri(k)
                self.assertEqual(len(metinler), 3)
                self.assertTrue(any(panel.HER_ZAMAN_KORUMA.search(s) for s in metinler))
                self.assertTrue(any(panel.HER_ZAMAN_SOR.search(s) for s in metinler))

    def test_deny_satiri(self):
        ayar = json.loads(oku(IZINLER))["permissions"]
        self.assertEqual(ayar["deny"].count("Bash(*maestro-terminal*)"), 1)
        sys.path.insert(0, os.path.join(BURA, "..", "pi", "lib"))
        try:
            import izin_kalibi as ik
        finally:
            sys.path.pop(0)
        k = ik.kurallar_coz({"permissions": ayar})
        for komut in self.SORULAN[:11] + self.SORULAN[24:] + ["/usr/local/bin/maestro-terminal", "ls; maestro-terminal", "systemctl --user status maestro-terminal"]:
            with self.subTest(komut):
                self.assertEqual(ik.karar(komut, k)[0], "ret", komut)
        for komut in ("tmux ls", "echo terminal", "systemctl --user status maestro-panel"):
            with self.subTest(komut):
                self.assertNotEqual(ik.karar(komut, k)[0], "ret", komut)


class Sayfa(unittest.TestCase):
    def test_baglantilar_ve_modul(self):
        html = oku(os.path.join(STATIK, "index.html"))
        self.assertEqual(len(re.findall(r'href="/terminal/"', html)), 2, "başlık + Ayarlar → Cihazlar: gerçek bağlantılar durur")
        self.assertNotIn('src="terminal.js"', html, "v5: terminal.js ilk yüklemede istenmez")
        self.assertIn('<script type="module" src="tembel.js"></script>', html, "v5: modülü ilk tıkta / #terminal adresinde tembel.js yükler")
        tembel = oku(os.path.join(STATIK, "tembel.js"))
        self.assertIn("terminal: './terminal.js'", tembel)
        self.assertIn("export const TERMINAL_YOLU = '/terminal/';", tembel)
        js = oku(os.path.join(STATIK, "terminal.js"))
        kod = "\n".join(s for s in js.splitlines() if not s.strip().startswith("//"))
        self.assertIn("cerceve.src = TERMINAL_YOLU;", kod)
        self.assertNotIn("/api/", kod, "sayfa terminal için panel ucu çağırmaz")
        self.assertNotIn("7681", kod, "sayfada yerel adres yok")
        self.assertNotRegex(kod, r"new WebSocket|X-Maestro|Authorization")


if __name__ == "__main__":
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
