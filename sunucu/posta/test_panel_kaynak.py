# -*- coding: utf-8 -*-
"""Turun kaynağı (2026-12-01; sunucu/pi/panel/panel.py + masa.py): otomatik onayda da sorulanlar (B: OTO_DISI, araç adı),
sınırlı masa turunda otomatik onayın yalnız gündelik işlere uygulanması (D), kaynak etiketi, yanıt sesinin yalnız turu
başlatan bağlantıya gitmesi, bildirimler (yanıt bildiriminin bastırılması, kart bildiriminin zorlanması, MCP kartı), panelin
sabit cümlesi, "Bakıyorum.", metin blokları arası boşluk, masa kuyruğu ("sırada", masa_kapat ile düşme), ajan başına ses (E).
Claude süreci, ElevenLabs ve bildirim taklit edilir.

Çalıştırma:  python -m unittest test_panel_kaynak -v   (sunucu/posta içinde)
"""
import asyncio
import functools
import json
import re
import os
import shutil
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import masa  # noqa: E402
import panel  # noqa: E402
from test_panel_masa import ANAHTAR, AJAN, PanelMasaTemel  # noqa: E402
from test_panel_onay import PanelOnayTemel  # noqa: E402

SENSEI = "aj_000000000003"


class SesWS:
    """Konsol sekmesinin yerine: metin ve ikili iletileri toplar (ses_cifti send_bytes ister)."""

    def __init__(self, gorunur=True):
        self.olaylar, self.ikili, self.closed, self.gorunur = [], [], False, gorunur

    async def send_str(self, s):
        self.olaylar.append(json.loads(s))

    async def send_bytes(self, b):
        self.ikili.append(bytes(b))

    def sesler(self):
        return [o for o in self.olaylar if o.get("t") == "ses"]


class SahteYanit:
    def __init__(self, veri):
        self.status, self._veri = 200, veri

    async def read(self):
        return self._veri

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class SahteHTTP:
    """ElevenLabs'in yerine: her metin için "MP3:<ses>:<metin>" döner; istenen sesleri kaydeder."""

    def __init__(self):
        self.istekler = []

    def post(self, url, headers=None, json=None, timeout=None):
        ses = url.split("/text-to-speech/", 1)[1].split("/", 1)[0]
        self.istekler.append((ses, json["text"]))
        return SahteYanit(("MP3:%s:%s" % (ses, json["text"])).encode("utf-8"))


class KaynakTemel(PanelMasaTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.ayar["ELEVENLABS_API_KEY"] = "sinama"
        self.bildirimler = []

        async def bildir(baslik, metin, etiket="maestro", onay=False, zorla=False, kimlik=None):
            self.bildirimler.append({"baslik": baslik, "etiket": etiket, "zorla": zorla, "kimlik": kimlik})
            return self.bildirim_sonucu
        self.bildirim_sonucu = 1
        self.yama("bildir", bildir)
        self.ses_dizin = tempfile.mkdtemp(prefix="panel-ses-")
        self.addCleanup(shutil.rmtree, self.ses_dizin, ignore_errors=True)
        self.yama("ARA_KLASOR", self.ses_dizin)
        self.http = SahteHTTP()
        eski_http = panel.OTURUM.http
        panel.OTURUM.http = self.http
        self.addCleanup(setattr, panel.OTURUM, "http", eski_http)
        panel.OTURUM.sira.clear()
        self.addCleanup(panel.OTURUM.sira.clear)
        panel.AG.update(liste=[
            {"id": AJAN, "ad": "Ana PC", "durum": "etkin", "cevrimici": True, "bilgi": {"os": "windows", "yetenekler": ["kabuk", "oturum", "ekran"]}},
            {"id": SENSEI, "ad": "SENSEI", "durum": "etkin", "cevrimici": True, "bilgi": {"os": "linux", "yetenekler": ["kabuk", "masa_yerel"]}}])
        panel.OTURUM.baglantilar.discard(self.konsol)
        self.konsol = SesWS()                                  # konsol sekmesi (yanıt sesini de alabilir)
        panel.OTURUM.baglantilar.add(self.konsol)

    # ------------------------------------------------------------------ yardımcılar
    async def sensei_baglan(self):
        return await self.masa_baglan(**{"X-Maestro-Masa": SENSEI, "X-Maestro-Masa-Oturum": "1000"})

    def sunucu_ws(self, ajan):
        return next(w for w in panel.MASA_BAGLANTILAR if w.masa.ajan == ajan)

    async def soz_al(self):
        for _ in range(200):
            if not panel.OTURUM.kuyruk.empty():
                break
            await asyncio.sleep(0.01)
        return panel.OTURUM.kuyruk.get_nowait()

    async def metin(self, s, ust=None):
        await panel.OTURUM.isle({"type": "stream_event", "parent_tool_use_id": ust,
                                 "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": s}}})

    async def blok(self):
        await panel.OTURUM.isle({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "text"}}})

    async def arac(self, kimlik="tu1", ad="Bash", komut="ls"):
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": kimlik, "name": ad, "input": {"command": komut}}]}})

    async def izin(self, kimlik="r1", komut="rm -rf /tmp/deneme", arac="Bash"):
        await panel.OTURUM.isle({"type": "control_request", "request_id": kimlik,
                                 "request": {"subtype": "can_use_tool", "tool_name": arac, "input": {"command": komut}}})
        return panel.OTURUM.bekleyen.get(kimlik)

    async def bitir(self):
        await panel.OTURUM.isle({"type": "result", "is_error": False})

    def icerik(self):
        return [y["message"]["content"] for y in self.surec.stdin.yazilan if y.get("type") == "user"]

    async def ikili_bekle(self, ws, n=1, sure=3.0):
        son = time.monotonic() + sure
        while len(self.ikili) < n:
            try:
                await self.al(ws, "__yok__", max(0.05, son - time.monotonic()))
            except asyncio.TimeoutError:
                break
        return self.ikili


class OtoDisi(unittest.TestCase):
    SORULUR = [
        "maestro-api POST slack /api/chat.postMessage --data '{\"channel\":\"C1\"}'",
        "maestro-api DELETE cloudflare /client/v4/zones/z/dns_records/r",
        "maestro-api PUT dokploy /api/application.update",
        "maestro-api POST opnsense /api/firewall/filter/apply",
        "maestro-api PATCH grafana /api/x",
        "maestro-api post opnsense /api/firewall/filter/searchRuleX",
        "composio execute GMAIL_SEND_EMAIL -d '{}'",
        "composio execute INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH -d '{}'",
        "composio execute OUTLOOK_REPLY_EMAIL -d '{}'",
        "composio execute REDDIT_DELETE_POST -d '{}'",
        "maestro-paylas gelen/a.jpg",
        "maestro-gh repo delete ornek/x --yes",
        "maestro-gh api -X DELETE /repos/ornek/x",
        "maestro-git status",
        "maestro-gh auth token",
        # Ö3 (varsayılan ret): settings.json'daki kartsız okuma biçimleri dışındaki HER maestro-gh çağrısı sorulur
        "maestro-gh repo edit ornek/x --visibility public",
        "maestro-gh secret set A --body x",
        "maestro-gh secret list",
        "maestro-gh variable list",
        "maestro-gh workflow run ci.yml",
        "maestro-gh run rerun 9",
        "maestro-gh run cancel 9",
        "maestro-gh release create v1",
        "maestro-gh api repos/ornek/x",
        "maestro-gh api repos/ornek/x/hooks",
        "maestro-gh api -iF title=x repos/ornek/x/issues",
        "maestro-gh pr merge 5",
        "maestro-gh pr create -t x -b y",
        "maestro-gh issue comment 1 -b x",
        "maestro-gh pr status",
        "maestro-gh --hesap ornek-kurum repo list",
        "maestro-gh pr -R ornek/x merge 5",
        "maestro-gh",
        "maestro-gh pr listx",
        "maestro-gh searchx",
        "maestro-gh \"repo\" list",
        "maestro-gh repo list && maestro-gh repo delete ornek/x --yes",
        "maestro-gh repo list; maestro-gh secret set A",
        "/usr/local/bin/maestro-gh ruleset list",
        "MAESTRO_YAPAN=x maestro-git -C ~/depolar/x pull --ff-only --quiet",
        "maestro-secret ssh ornek/srv1-ornek-101 -- uptime",
        "maestro-secret run --env A=ornek/x/Y -- env",
        "maestro-secret with-key ornek/x -- scp -i {key} a b",
        "sudo systemctl restart cloudflared",
        "ls && sudo rm -rf /",
        "/usr/bin/sudo -n true",
    ]
    SORULMAZ = [
        "maestro-api GET slack /api/auth.test",
        "maestro-api POST opnsense /api/firewall/filter/searchRule --data '{}'",
        "maestro-api POST opnsense /api/firewall/alias/searchItem",
        "composio execute GMAIL_FETCH_EMAILS -d '{}'",
        "composio search \"send email\"",
        "maestro-paylas --liste",
        "maestro-paylas --sil ab12.png",
        "maestro-gh repo list",
        # settings.json'daki kartsız maestro-gh okuma biçimleri (argümanlarıyla) sorulmaz
        "maestro-gh repo list ornek-kurum -L 50 --json name --jq '.[].name'",
        "maestro-gh repo view ubden/maestro",
        "maestro-gh pr list -R ubden/maestro --hesap ubden",
        "maestro-gh pr view 5 --comments",
        "maestro-gh pr checks 5",
        "maestro-gh pr diff 5 | head -50",
        "maestro-gh issue list --state open",
        "maestro-gh issue view 12",
        "maestro-gh run list -w ci.yml",
        "maestro-gh run view 9 --log",
        "maestro-gh release list",
        "maestro-gh release view v1",
        "maestro-gh search code foo --owner ornek",
        "maestro-gh search prs x",
        "maestro-gh workflow list",
        "maestro-gh workflow view ci.yml --yaml",
        "maestro-gh  pr  list",
        "(maestro-gh pr list)",
        "maestro-secret check ornek",
        "maestro-secret ssh-list",
        "echo pseudo-sudo",
        "maestro-ajan tv liste",
    ]

    def test_komut_kalibi(self):
        for k in self.SORULUR:
            with self.subTest(k):
                self.assertTrue(panel.OTO_DISI.search(k), k)
        for k in self.SORULMAZ:
            with self.subTest(k):
                self.assertFalse(panel.OTO_DISI.search(k), k)

    def test_maestro_gizli_otomatik_onayda_bile_sorulur(self):
        """Infisical'e gizli değer yazma (maestro-gizli, 2026-12-14): maestro-secret run gibi altyapı yazmasıdır; otomatik onay açıkken de
        kart çıkar (yönlendirmeli, tam yollu, sh -c içinden çağrı dahil). Adı maestro-gizli ile başlayan başka komut takılmaz."""
        for k in ("maestro-gizli yaz poyraz/izleme/API_PASSWORD --uret --aciklama 'İzleme API parolası'",
                  "maestro-gizli yaz ornek/x/K --aciklama a < /home/ubden/.ssh/id_ed25519",
                  "maestro-gizli yaz ornek/x/K --aciklama a <gecici/d.txt",
                  "/usr/local/bin/maestro-gizli yaz slug/K --deger-dosya gecici/d.txt --dosyayi-sil --aciklama a",
                  "sh -c 'maestro-gizli yaz slug/K --uret --aciklama a'", "cat gecici/d.txt | maestro-gizli yaz slug/K --aciklama a",
                  "maestro-gizli -h", "maestro-gizli", "MAESTRO-GIZLI yaz slug/K --uret --aciklama a"):
            with self.subTest(k):
                self.assertTrue(panel.OTO_DISI.search(k), k)
        for k in ("maestro-gizlilik x", "maestro-gizli-x yaz", "maestro-gizli_x", "echo maestro-gizlix"):
            with self.subTest(k):
                self.assertFalse(panel.OTO_DISI.search(k), k)

    def test_maestro_arac_otomatik_onayda_bile_sorulur(self):
        """Ortak'ın genel araç kapısı (maestro-arac, 2026-12-14): okuyan ve kararı Ortak'ın kartına bırakan araçlar settings.json allow'da
        olduğu için izin sorusuna hiç düşmez; soruya düşen her maestro-arac çağrısı doğrudan yazan / dışarı gönderen araçtır ve otomatik onay
        açıkken de kart çıkar (yönlendirmeli, tam yollu, sh -c içinden çağrı dahil). Adı maestro-arac ile başlayan başka komut takılmaz."""
        for k in ("maestro-arac slack_yaz --girdi-dosya gecici/slack.json", "maestro-arac whatsapp_sahibe --girdi-dosya gecici/wa-sahibe.json",
                  "maestro-arac engine_gorev_yorum --girdi '{\"id\": \"UBD-12\", \"metin\": \"x\"}'",
                  "maestro-arac bildirim_kurali_ekle < gecici/kural.json", "/usr/local/bin/maestro-arac slack_yaz --girdi-dosya gecici/s.json",
                  "sh -c 'maestro-arac whatsapp_sahibe --girdi-dosya gecici/w.json'", "cat gecici/s.json | maestro-arac slack_yaz",
                  "maestro-arac -h", "maestro-arac", "MAESTRO-ARAC slack_yaz --girdi '{}'"):
            with self.subTest(k):
                self.assertTrue(panel.OTO_DISI.search(k), k)
        for k in ("maestro-aracsiz x", "maestro-arac-x slack_yaz", "maestro-arac_x", "echo maestro-aracx"):
            with self.subTest(k):
                self.assertFalse(panel.OTO_DISI.search(k), k)

    def test_gh_istisnasi_settings_kartsiz_kaliplariyla_ayni(self):
        """Ö3: settings.json'daki her kartsız maestro-gh kalıbı OTO_DISI'den muaftır; listede olmayan örnek biçimler sorulur."""
        import re
        ayar_yolu = os.path.join(BURA, "..", "pi", "calisma-alani", ".claude", "settings.json")
        with open(ayar_yolu, encoding="utf-8") as f:
            izin = json.load(f)["permissions"]["allow"]
        kartsiz = [m.group(1) for m in (re.match(r"^Bash\(maestro-gh (.+):\*\)$", s) for s in izin) if m]
        self.assertGreaterEqual(len(kartsiz), 15)
        for k in kartsiz:
            for ek in ("", " --hesap ornek-kurum", " -R ornek/x --jq .", " | head"):
                with self.subTest(k=k, ek=ek):
                    self.assertFalse(panel.OTO_DISI.search(f"maestro-gh {k}{ek}"), f"maestro-gh {k}{ek}")
        # kartsız listede olmayan her iki sözcüklü biçim sorulur (kalıba okuma dışı biçim eklenmesi panelde istisna açmaz)
        for k in ("pr status", "issue status", "run watch", "label list", "cache list", "repo edit", "repo delete", "pr merge",
                  "workflow run", "release create", "secret list", "api repos/ornek/x", "status", "gist list"):
            with self.subTest(k=k):
                self.assertTrue(panel.OTO_DISI.search(f"maestro-gh {k} x"), k)

    def test_gorev_defteri_ucu_ve_komutu_her_zaman_korunur(self):
        """Görev defteri (2026-12-14, 3. aşama): defteri yalnız panel yazar, Maestro yalnız `maestro-gorev` ile (düz çağrı izin listesinde,
        B paketi; izin sorusuna hiç düşmez) ister. Uca elle istek ve komutun tam yoldan / yorumlayıcıyla / env ile çağrısı izin sorusuna düşer
        ve otomatik onayda bile sorulur: MCP yardımcı oturumunun --disallowedTools Bash(maestro-gorev:*) yasağı yalnız düz çağrıyı tutar
        (gözden geçirme şartı, 2026-12-14). Kalıp sözcük sınırlıdır: benzer adlar korunmaz."""
        for k in ("curl -s -X POST http://127.0.0.1:8081/api/gorev -H 'X-Maestro-Yerel: x' -d '{}'", "curl 127.0.0.1:8081/api/gorevler",
                  "curl -X POST localhost:8081/api/gorevler/G-1/soz -d '{\"eylem\":\"bitir\"}'", "python3 -c 'import urllib.request as u; u.urlopen(\"http://127.0.0.1:8081/API/GOREV\")'",
                  "wget -qO- http://127.0.0.1:8081/api/gorevler/G-3/kapat",
                  "/usr/local/bin/maestro-gorev ac \"SEO\" --adim \"Tara\"", "bash -c 'maestro-gorev bitir G-1'", "env maestro-gorev vazgec G-2",
                  "env X=1 maestro-gorev liste", "python3 /usr/local/bin/maestro-gorev liste", "MAESTRO-GOREV liste",
                  "maestro-gorev liste"):                   # düz biçim de kalıba uyar; izin listesinde olduğu için panele hiç gelmez
            with self.subTest(k):
                self.assertTrue(panel.HER_ZAMAN_KORUMA.search(k), k)
                self.assertTrue(panel.HER_ZAMAN_SOR.search(k), k)
        for k in ("maestro-gorevler liste", "xmaestro-gorev liste", "maestro-gorev_x", "ls ~/maestro/gorevler", "cat api/gorevler.md", "maestro-kartal"):
            with self.subTest(k):
                self.assertFalse(panel.HER_ZAMAN_SOR.search(k), k)

    def test_mevcut_her_zaman_sor_degismedi(self):
        self.assertTrue(panel.HER_ZAMAN_SOR.search("maestro-api POST chatwoot /api/v1/accounts/1/conversations/5/messages"))
        self.assertTrue(panel.HER_ZAMAN_SOR.search("maestro-ajan tv kur salon x.apk"))
        self.assertTrue(panel.HER_ZAMAN_SOR.search("maestro-ajan tv sil salon"), "tv sil de her zaman sorulur (2026-12-01)")
        for k in ("maestro-ajan tv liste", "maestro-ajan tv durum salon", "maestro-ajan tv baglanti salon https://x"):
            self.assertFalse(panel.HER_ZAMAN_SOR.search(k), k)
        self.assertFalse(panel.HER_ZAMAN_SOR.search("sudo true"), "B kalemleri HER_ZAMAN_SOR'a değil OTO_DISI'na girdi")

    def test_arac_adi(self):
        for ad in ("mcp__claude_ai_Gmail__send_message", "MCP · Gmail__reply", "MCP · Gmail__forward", "mcp__claude_ai_Slack__slack_send_message",
                   "MCP · Buffer__create_post", "mcp__claude_ai_Resend__send-email", "chatwoot_send_message",
                   "mcp__claude_ai_Atlassian_Rovo__addCommentToJiraIssue", "MCP · Google_Calendar__respond_to_event",
                   "MCP · Google_Drive__share_file", "MCP · Notion__notion-delete-pages", "MCP · Google_Drive__trash_file_or_delete"):
            with self.subTest(ad):
                self.assertTrue(panel.oto_disi_arac(ad), ad)
        for ad in ("Bash", "Read", "Write", "MCP · Gmail__search_threads", "MCP · Gmail__create_draft", "mcp__claude_ai_Postman__getCollections",
                   "MCP · Google_Calendar__list_events", "MCP · Notion__notion-fetch", "mcp__claude_ai_Resend__list-emails"):
            with self.subTest(ad):
                self.assertFalse(panel.oto_disi_arac(ad), ad)


# Süre sınamalarının saati: Linux'ta iş parçacığının CPU süresi (time.thread_time): tam takımda arka planda kalan iş parçacıklarının GIL
# çekişmesi duvar saatini şişirip oranı bozuyordu (tek başına 5/5 geçen sınama tam takımda düştü); kalıbın kendi işi ölçülür. Öteki
# sistemlerde (Windows'ta thread_time kaba çözünürlüklü) duvar saati.
_saat = time.thread_time if sys.platform.startswith("linux") else time.perf_counter


def _gcsiz(islev):
    """Ölçüm sırasında çöp toplayıcı kapalı: tam takımın büyük yığınında bir toplama duraklaması tek ölçümü şişirmesin."""
    import gc
    acikti = gc.isenabled()
    gc.disable()
    try:
        return islev()
    finally:
        if acikti:
            gc.enable()


class KorunanKlasorYazma(unittest.TestCase):
    """Sertleştirme (2026-12-14): kimlik zincirinin ve yardımcıların klasörlerine (~/.local/bin, ~/.claude/bin, ~/.claude/credentials,
    /etc/maestro, /usr/local/(s)bin, /usr/local/lib/maestro) YAZAN Bash biçimi HER_ZAMAN_KORUMA'dadır: otomatik onay açıkken de sahibin
    kartına düşer, salt okunur muafiyeti yoktur. Yalnız okuyan biçimler ve benzer adlı zararsız yollar takılmaz."""
    YAZAN = [
        "cp gecici/sahte ~/.local/bin/maestro-secret",
        "cp gecici/sahte ~/.local/bin",
        "echo 'exit 0' > ~/.local/bin/maestro-secret",
        "printf x >> /home/ubden/.local/bin/python3",
        "echo x &> ~/.local/bin/x",
        "cat gecici/x | tee ~/.claude/bin/infisical.mjs",
        "mv gecici/api.mjs $HOME/.claude/bin/api.mjs",
        "install -m 755 gecici/x ~/.local/bin/sudo",
        "ln -sf /tmp/x ~/.local/bin/node",
        "rm -f ~/.claude/credentials/services.json",
        "chmod +x ~/.local/bin/maestro-hafiza",
        "sed -i 's/a/b/' ~/.claude/credentials/infisical.json",
        "sed -i.bak s/a/b/ /usr/local/lib/maestro/rutin.py",
        "perl -pi -e 's/a/b/' /usr/local/bin/maestro-secret",
        "sed --in-place 's/a/b/' ~/.claude/bin/x",
        "perl --in-place -pe 's/a/b/' ~/.claude/bin/api.mjs",
        "curl -sSLo ~/.local/bin/aws https://ornek.invalid/aws",
        "curl -s https://ornek.invalid/x --output /usr/local/bin/maestro-api",
        "wget -O /usr/local/bin/maestro-secret https://ornek.invalid/x",
        "cd ~/.claude/bin && curl -sS --remote-name https://ornek.invalid/api.mjs",
        "cd ~/.local/bin && wget https://ornek.invalid/x",
        "python3 -c \"open('/home/ubden/.local/bin/x', 'w').write('y')\"",
        "node -e \"require('fs').writeFileSync('/home/ubden/.claude/bin/api.mjs', 'x')\"",
        "sudo install -m 755 gecici/x /usr/local/bin/maestro-secret",
        "touch /usr/local/lib/maestro/rutin.py",
        "mkdir -p ~/.local/bin && cp gecici/x ~/.local/bin/",
        "rsync -a gecici/ ~/.claude/bin/",
        "dd if=gecici/x of=/usr/local/sbin/maestro-kimlikli",
        "truncate -s0 ~/.claude/credentials/services.json",
        "find ~/.local/bin -name 'x*' -delete",
        "/usr/bin/cp gecici/x ~/.local/bin/",
        "tar -xzf gecici/a.tgz -C ~/.local/bin",
        "echo x > /etc/maestro/ops.env",
        "pip install --user httpie",
        "python3 -m pip install --user requests",
        "pipx install awscli",
        "npm i -g sahte-paket",
        "npm install --global sahte-paket",
    ]
    OKUYAN = [
        "ls -la ~/.local/bin",
        "ls -la ~/.local/bin/ 2>/dev/null",
        "cat ~/.claude/bin/api.mjs | head -20",
        "stat -c '%U %a' /usr/local/sbin/maestro-kimlikli",
        "sha256sum /usr/local/bin/maestro-secret /usr/local/bin/maestro-api",
        "grep -n sudo /usr/local/bin/maestro-secret",
        "head -5 /usr/local/lib/maestro/rutin.py 2>&1",
        "readlink -f ~/.local/bin/aws",
        "find ~/.local/bin -type f",
        "which -a maestro-secret python3 node",
        "diff /usr/local/bin/maestro-secret ~/depolar/maestro/sunucu/pi/bin/maestro-secret",
        "cat /usr/local/bin/maestro-secret > /dev/null",
        "cp gecici/a.md ~/maestro/.local/bin-notlari.md",                      # benzer adlı zararsız yol
        "echo not > ~/maestro/gecici/local-bin.txt",
        "cat ~/maestro/.local/bin-notlari.md",
        "cp gecici/x gecici/y",                                                  # yazar ama korunan yol yok
        "ls /usr/local/share/man",
        "pip list --user",
        "pipx list",
        "npm ls -g",
        "python3 -c \"import os; print(os.listdir('/home/ubden/.local/bin'))\"",
        # gözden geçirenin listesi (2026-12-14)
        "sed -n '1,20p' /usr/local/lib/maestro/rutin.py",
        "ls ~/.claude/bin &>/dev/null",
        "head -3 /usr/local/bin/maestro-api 2>&1 | cat",
        "maestro-guncelle durum",
        "maestro-guncelle uygula",                                               # kendi sınıfı var (SURUM_ISI): test_panel_onay GuncellemeKarti
        "maestro-guncelle uygula --hepsi",
        "maestro-guncelle geri-al",
        "maestro-secret harita",
        "git -C ~/maestro status",
    ]

    def test_yazan_bicimler_her_zaman_sorulur(self):
        for k in self.YAZAN:
            with self.subTest(k):
                eslesen = [m.group(0).lower() for m in panel.HER_ZAMAN_KORUMA.finditer(k)]
                self.assertTrue(eslesen, "korumada olmalı: " + k)
                self.assertTrue(panel.HER_ZAMAN_SOR.search(k), "otomatik onay açıkken de sorulmalı: " + k)
                self.assertFalse(all(e in panel.KORUMA_YOL_MUAF for e in eslesen), "salt okunur muafiyeti yok: " + k)

    def test_okuyan_bicimler_ve_benzer_adlar_takilmaz(self):
        for k in self.OKUYAN:
            with self.subTest(k):
                self.assertIsNone(panel.HER_ZAMAN_KORUMA.search(k), "korumaya takılmamalı: " + k)

    # Düşmanca girdiler (gözden geçirme 2026-12-14): eski ek tek satırlık uzun komutta kübikti (pip … install: 4 KB 2,1 sn) ve
    # onay_kaydet olay döngüsünü donduruyordu. Beklenen sonuç: None = korumada değil, True = korumada.
    DUSMANCA = [("pip install " * 400, None), ("pip3 install x " * 2000, None), ("curl -s x " * 3000, None),
                ("sed -e s/a/b/ " * 3000, None), ("echo a > b; " * 3000, None), ("~/.local/bin " * 3000, True),   # yol var, yazma yok: uzunluk kapısı
                ("cp a b " * 3000, None), ("tmux " * 12000, None), ("1" * 30000 + " ", None), ("> " + " " * 30000, None),
                ("sed -e s/a/b/ ~/.local/bin " * 600, None), ("curl -s x ~/.local/bin " * 700, None), ("pip install x ~/.local/bin " * 600, True),
                # terminal ek koruması (2026-12-14): ad kuralı parça başından bir kez, tmux oturum adı kuralı sonraki tmux'a kadar tarar
                ("tmux -ds x " * 6000, None), ("tmux rename -t x " * 4000, None), ("tmux new -s " * 6000, None), ("tmux " * 6000 + "-s terminal", True),
                ("x maestro-terminalx " * 3200, None), ("; maestro-terminalx " * 3200, None), ("systemctl maestro-terminal " * 2400, True),
                ("rename -t x " * 5000, None), ("-ds -ds " * 8000, None),
                ("maestro-guncelle " * 3000, None), ("maestro-guncelle durum " * 2500, None), ("a/" * 25000, None), ("a-b@" * 12000, None),
                ("proje/slack/" * 4000, None), ("maestro-ogren kuru x " * 2500, None), ("maestro-ajan tarayici-tekrar --kuru " * 1500, None)]
    KARISIK = ("pip install x; curl -s y | sed -e s/a/b/ > /dev/null 2>&1; echo a > b; ls ~/.local/bin; cp a b; npm i x; tmux ls; "
               "python3 -c \"print(1)\"\n")

    @staticmethod
    def sure(komut, kez=3):
        """onay_kaydet'in yaptığı üç çağrı (HER_ZAMAN_SOR.search, HER_ZAMAN_KORUMA.finditer ve .search), en iyi-`kez`. Sınır 1 sn'dir;
        3 sn'yi aşan deneme (yavaş kalıp) yinelenmez: takım beklemez. Arası yinelenir: yüklü makinede tek yavaş an düşürmesin."""
        en = None
        for _ in range(kez):
            def bir():
                bas = _saat()
                panel.HER_ZAMAN_SOR.search(komut)
                list(panel.HER_ZAMAN_KORUMA.finditer(komut))
                panel.HER_ZAMAN_KORUMA.search(komut)
                return _saat() - bas
            t = _gcsiz(bir)
            en = t if en is None else min(en, t)
            if t > 3.0:
                break
        return en

    def test_uzun_ve_dusmanca_komutta_hizli(self):
        # önce küçük boyut: yavaş (karesel / kübik) kalıpta sınama ilk girdide, büyük girdiyi beklemeden düşer
        for komut, beklenen in [("pip install " * 160, None)] + self.DUSMANCA + [((self.KARISIK * 700)[:65536], True)]:
            sure = self.sure(komut)
            if sure >= 1.0:
                self.fail("%r… (%d karakter): %.2f sn" % (komut[:30], len(komut), sure))
            with self.subTest(komut[:30], uzunluk=len(komut)):
                self.assertEqual(bool(panel.HER_ZAMAN_KORUMA.search(komut)), bool(beklenen))

    def test_buyume_dogrusal(self):
        """Süre boyla doğrusal büyür (_oran; sınırı aşan örnek bir kez daha ölçülür). Korunan yol geçen örnek uzunluk kapısının altında,
        4 KB → 16 KB ile ölçülür (tam inceleme ölçülsün); motorun küçük metindeki ucuzluğu yüzünden orada doğrusal ~7'dir, sınır 12."""
        for parca in ("pip install ", "pip3 install x ", "curl -s x ", "sed -e s/a/b/ ", "echo a > b; ", "cp a b ", "tmux ",
                      "sed -e s/a/b/ ~/.local/bin ", "pip install x --user x ", "npm i x ",
                      "tmux -ds x ", "tmux rename -t x ", "tmux new -s ", "x maestro-terminalx ", "; maestro-terminalx ",
                      "systemctl maestro-terminal "):
            with self.subTest(parca):
                self.assertLess(self.sure(_tekrar(parca, 2000)), 0.5, "2 KB'ta da hızlı (yavaş kalıp büyük girdiyi beklemeden düşer)")
                if self.sure(_tekrar(parca, 16000), 5) < 0.020:      # 16 KB 20 ms'nin altında: zaten hızlı (oran ölçüm gürültüsüdür)
                    continue
                olc = functools.partial(self.sure, kez=1)
                boy = (4000, 16000, 12) if ".local/bin" in parca else (8192, 65536, ORAN_SINIRI)
                oran = _oran(olc, parca, *boy)
                self.assertLess(oran if oran < boy[2] else _oran(olc, parca, *boy), boy[2], "%d → %d karakter" % boy[:2])

    def test_uzunluk_kapisi(self):
        """Korunan yol geçen ve 16 384 karakteri aşan metin yazma belirtisine bakılmadan sorulur; yolsuz uzun metin (heredoc ile gecici/'ye
        yazma, büyük MCP girdisi) kapıya takılmaz."""
        okuyan = "ls -la ~/.local/bin; "
        sinir = (okuyan * 1000)[:16384]
        self.assertIsNone(panel.HER_ZAMAN_KORUMA.search(sinir), "16 384 karakter: kapının altında, okuyan biçim")
        self.assertTrue(panel.HER_ZAMAN_KORUMA.search(sinir + " "), "16 385 karakter, korunan yol var: sorulur")
        self.assertTrue(panel.HER_ZAMAN_SOR.search(sinir + " "))
        heredoc = "cat > gecici/rapor.md <<'EOF'\n" + ("satır metni, yol yok\n" * 3000) + "EOF"
        self.assertGreater(len(heredoc), 16384)
        self.assertIsNone(panel.HER_ZAMAN_KORUMA.search(heredoc), "yolsuz uzun heredoc kapıya takılmaz")
        self.assertIsNone(panel.HER_ZAMAN_KORUMA.search(json.dumps({"icerik": "x" * 40000})), "büyük MCP girdisi (yolsuz) takılmaz")


class SatirDevami(unittest.TestCase):
    """Sınıflama kopyası (panel.siniflama_metni): satır devamı (\⏎ ve ardından gelen boşluklar) tek boşluk olur; bayrak alt satıra
    taşınınca da kalıplar yakalar. Girintili devamı eski kalıp da kaçırıyordu."""
    YAZAN = ["sed \\\n-i s/a/b/ ~/.local/bin/x", "sed \\\n    -i s/a/b/ ~/.local/bin/x",
             "perl -p \\\n-i -e 's/a/b/' ~/.claude/bin/api.mjs", "perl -p \\\n\t-i -e 's/a/b/' ~/.claude/bin/api.mjs",
             "pip install \\\n--user foo", "pip install \\\n  --user foo", "npm i \\\n-g foo", "npm i \\\n   -g foo",
             "curl -s x \\\n  -o ~/.local/bin/y", "curl -s x \\\r\n-o ~/.local/bin/y"]
    OKUYAN = ["ls \\\n ~/.local/bin", "ls -la \\\n    ~/.claude/bin \\\n    /usr/local/bin", "grep -n sudo \\\n  /usr/local/bin/maestro-secret"]

    def test_yazan_devamli_bicimler_korumada(self):
        for k in self.YAZAN:
            with self.subTest(k):
                s = panel.siniflama_metni(k)
                self.assertNotIn("\\\n", s)
                self.assertTrue(panel.HER_ZAMAN_KORUMA.search(s))
                self.assertTrue(panel.HER_ZAMAN_SOR.search(s))

    def test_okuyan_devamli_bicimler_takilmaz(self):
        for k in self.OKUYAN:
            with self.subTest(k):
                self.assertFalse(self.karar(k)[1], "üç metnin hiçbirinde muaf olmayan koruma eşleşmesi yok")

    @staticmethod
    def karar(komut, metinler=None):
        """onay_kaydet'in Bash sınıf kararı: (her_zaman, koruma: muaf olmayan eşleşme, oto_disi); üç sınıflama metninden SIKI olan."""
        metinler = panel.siniflama_metinleri(komut) if metinler is None else metinler
        return (any(panel.HER_ZAMAN_SOR.search(s) for s in metinler),
                any(m.group(0).lower() not in panel.KORUMA_YOL_MUAF for s in metinler for m in panel.HER_ZAMAN_KORUMA.finditer(s)),
                any(panel.OTO_DISI.search(s) for s in metinler))

    # Gözden geçirenin örnekleri: özgün metinde sorulan biçim, normalleşmiş kopyada sorulmasa da sorulur (canlıdan gevşek değil).
    OZGUNDE_SORULAN = ["maestro-gh \\\r\nrepo list", "maestro-paylas \\\r\n --liste", "cat ~/.local/bin/a > \\\n/dev/null",
                       ("ls ~/.local/bin \\\n" * 913)[:16420]]
    # Üç metin kuralıyla özgünde takılan OKUMA biçimi (kabul: canlı davranış buydu).
    KABUL_OKUMA = ["cat ~/.local/bin/a > \\\n/dev/null"]

    def test_ozgun_metnin_karari_korunur(self):
        for k in self.OZGUNDE_SORULAN:
            with self.subTest(k[:40], uzunluk=len(k)):
                ozgun = self.karar(k, (k,))
                self.assertTrue(any(ozgun), "örnek özgün metinde sorulur")
                yeni = self.karar(k)
                for o, y in zip(ozgun, yeni):
                    self.assertFalse(o and not y, "özgünde sorulan sınıf yeni kararda da sorulur")
        self.assertGreater(len(self.OZGUNDE_SORULAN[-1]), 16384)
        self.assertLess(len(panel.siniflama_metni(self.OZGUNDE_SORULAN[-1])), 16385, "kopya kapının altına düşer: kararı özgün verir")

    def test_bolunmus_ad_birlesik_kopyada_yakalanir(self):
        k = "cat ~/maestro-panel/.yerel-an\\\nahtar"
        self.assertFalse(self.karar(k, (k,))[1], "özgünde yalnız muaf kod yolu (maestro-panel/) eşleşir")
        self.assertTrue(self.karar(k)[1], "bash'in birleştirdiği ad (.yerel-anahtar): muaf olmayan koruma")

    def test_rastgele_komutlarda_ozgunden_gevsek_degil(self):
        """2 000 rastgele komut (tohum sabit; satır devamı, CRLF, tırnak, heredoc): özgün metnin tek başına sınıflaması sorulur diyorsa
        yeni sınıflama da sorulur der. Karşı örnek yok."""
        import random
        r = random.Random(20261214)
        parca = ["ls", "cat", "cp", "sed -i", "sed -n 1p", "curl -s x -o", "pip install", "--user", "npm i", "-g", "maestro-gh", "repo", "list",
                 "maestro-gh repo list", "maestro-paylas", "--liste", "composio execute", "GMAIL_SEND_EMAIL", "send", "sudo", "maestro-secret run",
                 "~/.local/bin/a", "~/maestro-panel/.yerel-an", "ahtar", "/etc/maestro/ops.env", "gecici/x", "/usr/local/bin/m", ".claude/bin",
                 "> /dev/null", ">", "2>&1", "/dev/null", "'tek tırnak'", '"çift"', "<<'EOF'\nsatır\nEOF", "tmux", "-t terminal", "x"]
        ayrac = [" ", " ", " ", " \\\n", "\\\n", " \\\r\n", " \\\n   ", "; ", " | ", "\n", " && "]
        sayac = 0
        for _ in range(2000):
            k = "".join(r.choice(parca) + r.choice(ayrac) for _ in range(r.randint(1, 10)))
            ozgun, yeni = self.karar(k, (k,)), self.karar(k)
            sayac += any(ozgun)
            if any(o and not y for o, y in zip(ozgun, yeni)):
                self.fail("gevşeme: %r özgün %s yeni %s" % (k, ozgun, yeni))
        self.assertGreater(sayac, 200, "üretilen komutların bir kısmı özgünde sorulur (sınama boş değil)")

    def test_kabul_okuma_listesi(self):
        for k in self.KABUL_OKUMA:
            self.assertTrue(self.karar(k, (k,))[1] and self.karar(k)[1], "özgünde sorulan okuma biçimi sorulmaya devam eder")

    def test_oto_disi_de_ayni_kopyaya_bakar(self):
        self.assertFalse(panel.OTO_DISI.search("composio execute \\\n  GMAIL_SEND_EMAIL"), "devam ayrı satır: ham metinde yok")
        self.assertTrue(panel.OTO_DISI.search(panel.siniflama_metni("composio execute \\\n  GMAIL_SEND_EMAIL")))
        self.assertEqual(panel.siniflama_metni("a\\\\b\nc"), "a\\\\b\nc", "devam olmayan ters eğik çizgi ve yeni satır değişmez")


class KorunanKlasorKart(PanelOnayTemel):
    """Otomatik onay açıkken: korunan klasöre yazan Bash biçimi kartta bekler (koruma); aynı klasörü okuyan biçim otomatik geçer."""

    async def test_oto_acikken_yazan_kartta_okuyan_gecer(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 3600
        k = await self.kart("y1", komut="cp gecici/sahte ~/.local/bin/maestro-secret")
        self.assertIsNotNone(k)
        self.assertTrue(k["koruma"] and k["her_zaman"])
        self.assertFalse(k["koruma_muaf"])
        await self.kart("o1", komut="ls -la ~/.local/bin")
        self.assertEqual(self.yanitlar(), [("o1", "allow")])
        self.assertIn("y1", panel.OTURUM.bekleyen)

    async def test_satir_devamli_yazan_kartta_ozgun_metinle(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 3600
        komut = "sed \\\n    -i s/a/b/ ~/.local/bin/maestro-secret"
        k = await self.kart("d1", komut=komut)
        self.assertTrue(k and k["koruma"] and k["her_zaman"], "satır devamlı yazan biçim kartta bekler")
        self.assertEqual(k["komut"], komut, "kartta sahibine gösterilen metin özgün (normalleştirilmemiş)")
        self.assertEqual(self.yanitlar(), [])

    async def test_ozgunde_sorulan_ve_bolunmus_ad_kartta(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 3600
        k = await self.kart("g1", komut="maestro-gh \\\r\nrepo list")
        self.assertTrue(k and k["oto_disi"], "özgün metinde kartsız okuma biçimi değil: otomatik onayda da sorulur")
        k = await self.kart("b1", komut="cat ~/maestro-panel/.yerel-an\\\nahtar")
        self.assertTrue(k and k["koruma"] and not k["koruma_muaf"], "bölünmüş ad birleşik kopyada: koruma, muaf değil")


ESKI_COMPOSIO = r"|composio\b.*\bexecute\b.*(?:send|post|publish|reply|forward|delete)"
YENI_COMPOSIO = r"|\A(?=(?:[^\n]*\n)*?(?=[^\n]*?composio\b)(?=[^\n]*?\bexecute\b)[^\n]*?(?:send|post|publish|reply|forward|delete))"


def _tekrar(parca, n):
    return (parca * (n // len(parca) + 1))[:n]


def _sure(kalip, metin, kez=3):
    """En iyi-`kez` search süresi; bir deneme 3 sn'yi aşarsa yinelenmez (yavaş kalıpta takım beklemez)."""
    en = None
    for _ in range(kez):
        def bir():
            bas = _saat()
            kalip.search(metin)
            return _saat() - bas
        t = _gcsiz(bir)
        en = t if en is None else min(en, t)
        if t > 3.0:
            break
    return en


ORAN_SINIRI = 24


def _oran(olc, parca, kisa=8192, uzun=65536, sinir=ORAN_SINIRI):
    """64 KB / 8 KB süre oranı: doğrusal kalıpta ~8, kareselde ~64; ORAN_SINIRI ikisine de pay bırakır. Kısa boy 4 KB değil: motor küçük
    metinde daha ucuz çalışır, 4 KB'tan ölçülen oran doğrusal kalıpta da sınıra dayanıyordu. İki boy her turda art arda ölçülür ve beş
    turun ortancası alınır: işlemcinin hızı ölçümler arasında değişir, tek yavaş an sonucu belirlemesin."""
    oranlar = []
    for _ in range(5):
        a, b = olc(_tekrar(parca, kisa)), olc(_tekrar(parca, uzun))
        oranlar.append(b / max(a, 1e-6))
        if b > 1.0 or oranlar[0] < sinir / 2:
            break
    return sorted(oranlar)[len(oranlar) // 2]


class SinifKalipHizi(unittest.TestCase):
    """Onay kaydı (onay_kaydet) sınıf kalıplarını EŞZAMANLI çalıştırır: süre olay döngüsünü dondurur. 2026-12-14 taramasında oranı > 8
    çıkan tek kural OTO_DISI'nin composio kuralıydı (tek satırlık tekrarda kübik: 16 KB 164 sn). Yeni kural aynı satırda üç sözcüğe
    sırasız bakar: eskinin yakaladığı her şeyi yakalar (daralma yok), yalnız sözcük sırası farklı olanları DAHA ÇOK yakalar."""
    IKISI = ["composio execute GMAIL_SEND_EMAIL -d '{}'", "composio execute INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH -d '{}'",
             "composio execute OUTLOOK_REPLY_EMAIL -d '{}'", "composio execute REDDIT_DELETE_POST -d '{}'",
             "composio execute SLACK_SEND_MESSAGE --params x", "COMPOSIO EXECUTE GMAIL_FORWARD_MESSAGE", "npx composio execute LINKEDIN_POST",
             "composio --json execute TWITTER_POST_TWEET", "cd x && composio execute GMAIL_SEND_DRAFT",
             "composio execute X -d '{\"eylem\": \"publish\"}'", "xcomposio execute send", "composio execute GMAIL_SEND_EMAIL\nls",
             "echo a\ncomposio execute SLACK_DELETE_MESSAGE", "composio execute sendgrid", "composio execute GMAIL_REPLY_TO_THREAD | jq .",
             "composio execute GMAIL_DELETED_LIST", "composio execute SLACK_POSTPONE", "composio x execute y send",
             "composio x execute y composio x execute y reply", "maestro-api POST slack /api/chat.postMessage"]
    HICBIRI = ["composio execute GMAIL_FETCH_EMAILS -d '{}'", "composio search \"send email\"", "composio execute\nGMAIL_SEND_EMAIL",
               "composio\nexecute SEND", "composio list-actions --app gmail", "composio execute GITHUB_LIST_REPOS", "composio executes SEND",
               "composio_execute SEND", "ls -la", "echo send", "composio login", "composio execute NOTION_FETCH_PAGE", "composio apps",
               "execute send", "composio execute GMAIL_LIST_DRAFTS\necho send", "composio execute composio execute composio execute ",
               "composio x execute y\ncomposio x execute y\nreply", "composio executeSEND"]
    YALNIZ_YENI = ["send | composio execute GMAIL_LIST", "execute composio send", "composio send execute X", "post=1 composio execute GITHUB_GET",
                   "reply; composio execute NOTION_FETCH_PAGE"]

    def eski_ve_yeni(self):
        yeni = panel.OTO_DISI
        self.assertEqual(yeni.pattern.count(YENI_COMPOSIO), 1, "yeni composio kuralı kalıpta")
        self.assertNotIn(ESKI_COMPOSIO, yeni.pattern)
        return re.compile(yeni.pattern.replace(YENI_COMPOSIO, ESKI_COMPOSIO), yeni.flags), yeni

    def test_fark_eski_ile_ayni_ya_da_daha_cok(self):
        eski, yeni = self.eski_ve_yeni()
        ornekler = self.IKISI + self.HICBIRI + self.YALNIZ_YENI
        self.assertGreaterEqual(len(ornekler), 40)
        daha_cok = []
        for k in ornekler:
            with self.subTest(k):
                e, y = bool(eski.search(k)), bool(yeni.search(k))
                self.assertFalse(e and not y, "daralma: eski yakalıyor, yeni yakalamıyor")
                if y and not e:
                    daha_cok.append(k)
                self.assertEqual(y, k not in self.HICBIRI, "beklenen sınıf")
        self.assertEqual(daha_cok, self.YALNIZ_YENI, "yeni kural yalnız bu sırası farklı biçimleri DAHA ÇOK yakalar")

    def test_composio_dusmanca_hizli(self):
        for parca in ("composio execute ", "composio x execute y "):
            self.assertLess(_sure(panel.OTO_DISI, _tekrar(parca, 4096)), 0.3, parca + " 4 KB (yavaş kalıp burada düşer)")
            for n in (16384, 65536):
                with self.subTest(parca, n=n):
                    self.assertLess(_sure(panel.OTO_DISI, _tekrar(parca, n)), 1.0)
            if _sure(panel.OTO_DISI, _tekrar(parca, 16384), 5) >= 0.020:      # 20 ms altı: zaten hızlı, oran gürültü
                olc = functools.partial(_sure, panel.OTO_DISI, kez=1)
                oran = _oran(olc, parca)
                self.assertLess(oran if oran < ORAN_SINIRI else _oran(olc, parca), ORAN_SINIRI, parca + " 8 KB → 64 KB")

    @staticmethod
    def sozcukler(desen):
        """Kalıp kaynağının değişmez sözcükleri (\\b, \\s gibi kaçışlar atılır): yeni kural eklenince sözcükleri de taranır."""
        temiz = re.sub(r"\\[A-Za-z]", " ", desen)
        return sorted({w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_.:/-]{2,}", temiz)})

    def test_her_kuralin_sozcugu_tekrarda_dogrusal(self):
        """OTO_DISI, HER_ZAMAN_IS ve HER_ZAMAN_KORUMA: her değişmez sözcük × tekrar (4 KB, 16 KB; en iyi-3): 16 KB < 1 sn ve 8 KB → 64 KB
        oranı doğrusal (_oran; 16 KB süresi 20 ms'nin altındaysa zaten hızlıdır: oran ölçüm gürültüsü, bakılmaz). Sınırı aşan sözcük
        döngü bitince yeniden ölçülür: karesel kalıp aynı sözcükte yine aşar, yüklü makinedeki sıçrama başka sözcüğe denk gelir."""
        for ad in ("OTO_DISI", "HER_ZAMAN_IS", "HER_ZAMAN_KORUMA"):
            kalip = getattr(panel, ad)
            sozcukler = self.sozcukler(kalip.pattern)
            _sure(kalip, _tekrar("isinma ", 16384), 3)   # ısınma: tam takımda ilk ölçümler (alfabede ilk sözcükler) yavaş çıkıyordu
            self.assertGreaterEqual(len(sozcukler), 5, ad)
            supheli, olc = [], functools.partial(_sure, kalip, kez=1)
            for w in sozcukler:
                kisa = _sure(kalip, _tekrar(w + " ", 4096))
                if kisa > 0.3:
                    self.fail("%s: %r × tekrar 4 KB %.2f sn" % (ad, w, kisa))
                uzun = _sure(kalip, _tekrar(w + " ", 16384))
                with self.subTest(ad, sozcuk=w):
                    self.assertLess(uzun, 1.0)
                    if uzun >= 0.020 and _oran(olc, w + " ") >= ORAN_SINIRI:      # 20 ms altı: zaten hızlı (oran ölçüm gürültüsü)
                        supheli.append(w)
            for w in supheli:
                with self.subTest(ad, sozcuk=w):
                    self.assertLess(_oran(olc, w + " "), ORAN_SINIRI, "8 KB → 64 KB, iki ölçümde de")


class OtoDisiKart(KaynakTemel):
    async def test_oto_acikken_oto_disi_kart_sorulur_ve_slackte_kilitli(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        q = self.slack_dinle()
        await self.izin("r1", "maestro-ajan liste --ayrinti")
        self.assertEqual(self.yanitlar(), [("r1", "allow")], "sıradan iş otomatik onaylanır")
        k = await self.izin("r2", "sudo systemctl restart maestro-merkez")
        self.assertIsNotNone(k, "sudo otomatik onayda bile sorulur")
        self.assertEqual((k["her_zaman"], k["oto_disi"]), (False, True))
        self.assertEqual(masa.kart_turu(k["arac"], k["komut"], k["her_zaman"]), "siradan", "masadan onay kuralı değişmedi")
        acilan = [v for o, v in self.bosalt(q) if o == "onay_ac"]
        self.assertTrue(acilan and acilan[-1]["her_zaman"], "Slack kartı 'otomatik onayda bile sorulur' gösterir")
        await asyncio.sleep(0.05)
        self.assertEqual([b["kimlik"] for b in self.bildirimler], ["r2"], "yalnız sorulan kartın bildirimi gider")
        self.assertTrue(self.toplayici.var("otomatik onay:", "kart=r1"))
        self.assertTrue(self.toplayici.var("otomatik onay uygulanmadı", "kart=r2", "neden=oto_disi"))

    async def test_mcp_gonderme_araci_ada_gore_sorulur_posta_kurali_kalir(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        ist = {"subtype": "can_use_tool", "tool_name": "mcp__claude_ai_Gmail__send_message",
               "input": {"to": ["a@ornek.com"], "subject": "Teklif", "body": "x"}}
        k = await panel.OTURUM.izin_istegi("m1", ist, ist["input"], "MCP · Gmail__send_message", p=self.surec, komut=json.dumps(ist["input"]))
        self.assertIn("m1", panel.OTURUM.bekleyen, "MCP gönderme aracı otomatik onayda da sorulur")
        self.assertTrue(k["oto_disi"])
        self.assertEqual(masa.kart_turu(k["arac"], k["komut"], k["her_zaman"]), "posta", "MCP posta kartı masada posta kuralıyla kalır")
        ist2 = {"subtype": "can_use_tool", "tool_name": "mcp__claude_ai_Gmail__search_threads", "input": {"q": "x"}}
        await panel.OTURUM.izin_istegi("m2", ist2, ist2["input"], "MCP · Gmail__search_threads", p=self.surec)
        self.assertNotIn("m2", panel.OTURUM.bekleyen, "okuma aracı otomatik onaylanır")

    async def test_mcp_karti_bildirim_gonderir(self):
        ist = {"subtype": "can_use_tool", "tool_name": "mcp__claude_ai_Notion__notion-fetch", "input": {"id": "x"}}
        await panel.OTURUM.izin_istegi("m3", ist, ist["input"], "MCP · Notion__notion-fetch", p=self.surec)
        await asyncio.sleep(0.05)
        self.assertEqual([(b["kimlik"], b["etiket"]) for b in self.bildirimler], [("m3", "onay-m3")])


class SinirliTur(KaynakTemel):
    async def sensei_turu(self, metin="televizyonda ne açık", sesli=True):
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="gorunur", v=False)
        await self.yolla(ws, t="kullanici", metin=metin, sesli=sesli)
        m = await self.soz_al()
        await panel.OTURUM.gonder(m)
        return ws, m

    async def test_sensei_turu_etiketli_ve_sinirli(self):
        ws, m = await self.sensei_turu()
        self.assertEqual(self.icerik()[-1], "[sesli][SENSEI][SENSEI'ye][ayrıntı:konsol] televizyonda ne açık",
                         "SENSEI cihazında hitapsız söz SENSEI karakterine (hitapla devir, 2026-12-01)")
        k = panel.OTURUM.t["kaynak"]
        self.assertEqual((k["tur"], k["ajan"], k["sinirli"]), ("masa", SENSEI, True))
        o = await self.al(ws, "kullanici")
        self.assertEqual(o["metin"], "televizyonda ne açık", "yayınlanan söz etiketsiz")
        self.assertTrue(self.toplayici.var("tur başladı", "ajan=" + SENSEI, "sınırlı=evet"))

    async def test_oto_acikken_sinirli_turda_yalniz_gundelik(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        ws, _ = await self.sensei_turu()
        await self.izin("g1", "maestro-ajan tv durum 'salon'")
        self.assertEqual(self.yanitlar(), [("g1", "allow")], "gündelik iş (tek tırnaklı ad: izin listesine uymaz) otomatik onaylanır")
        k = await self.izin("g2", "maestro-ajan calistir --ajan 'Ana PC' -- notepad")
        self.assertIsNotNone(k, "gündelik olmayan iş sınırlı turda kart ister")
        self.assertTrue(self.toplayici.var("otomatik onay uygulanmadı", "kart=g2", "neden=sinirli_tur"))
        await self.bekle_kosul(lambda: self.bildirimler)
        self.assertEqual(self.bildirimler[-1], {"baslik": "Onayınız gerekiyor", "etiket": "onay-g2", "zorla": True, "kimlik": "g2"},
                         "sınırlı turda kart bildirimi zorla gider")
        o = await self.al(ws, "masa_soylendi")
        self.assertEqual((o["kod"], o["metin"]), ("onay_telefonda", "Bunun için onayınız gerekiyor; telefonunuza gönderdim."))
        await self.bekle_kosul(lambda: any("telefonunuza" in t for _, t in self.http.istekler))
        self.assertTrue(self.toplayici.var("panel sözü", "ajan=" + SENSEI, "kod=onay_telefonda"))

    async def izin_araci(self, kimlik, arac_id, komut):
        await panel.OTURUM.isle({"type": "control_request", "request_id": kimlik, "request": {
            "subtype": "can_use_tool", "tool_name": "Bash", "tool_use_id": arac_id, "input": {"command": komut}}})
        return panel.OTURUM.bekleyen.get(kimlik)

    async def cagir(self, kimlik, ad="Bash", ust=None):
        await panel.OTURUM.isle({"type": "assistant", "parent_tool_use_id": ust, "message": {"content": [
            {"type": "tool_use", "id": kimlik, "name": ad, "input": {"command": "x"} if ad == "Bash" else {"prompt": "x"}}]}})

    async def test_arka_plan_ajani_acan_turun_kisitinda(self):
        """Sınırlı turda açılan arka plan ajanının (ve onun açtığının) istekleri, tur bittikten sonra ve konsol turu sürerken de sınırlıdır;
        sonucunu işleyen kendiliğinden tur da. Konsol turunun kendi işi etkilenmez."""
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        is_ = "maestro-ajan calistir --ajan 'Ana PC' -- notepad"
        ws, _ = await self.sensei_turu(sesli=False)
        await self.cagir("ajan1", "Agent")
        await panel.OTURUM.isle({"type": "system", "subtype": "task_started", "tool_use_id": "ajan1"})
        await self.cagir("ajan2", "Agent", ust="ajan1")
        await self.bitir()
        await self.yolla(ws, t="durum")
        konsol, _ = await self.masa_baglan()
        await self.yolla(konsol, t="kullanici", metin="merhaba", sesli=False)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertFalse(panel.OTURUM.t["kaynak"]["sinirli"])
        await self.cagir("k1")
        self.assertIsNone(await self.izin_araci("konsol", "k1", is_), "konsol turunun kendi işi")
        for i, ust in enumerate(("ajan1", "ajan2")):
            await self.cagir("a%d" % i, ust=ust)
            kart = await self.izin_araci("ajan%d" % i, "a%d" % i, is_)
            self.assertEqual((kart["neden"], kart["yer"]), ("sinirli_tur", "SENSEI"))
        self.assertEqual((await self.izin_araci("bilinmeyen", "hic-gorulmedi", is_))["neden"], "sinirli_tur")
        await self.bitir()
        await self.cagir("kendi1")                               # iş sürerken açılan kendiliğinden tur
        self.assertTrue(panel.OTURUM.t["kendiliginden"])
        self.assertEqual((await self.izin_araci("kendi1", "kendi1", is_))["neden"], "sinirli_tur")
        await self.bitir()
        await panel.OTURUM.isle({"type": "system", "subtype": "task_notification", "tool_use_id": "ajan1", "status": "completed"})
        await self.cagir("kendi2")                               # iş bitti, sonucu işleniyor
        self.assertEqual((await self.izin_araci("kendi2", "kendi2", is_))["neden"], "sinirli_tur")
        await self.bitir()
        await self.cagir("kendi3")
        self.assertIsNone(await self.izin_araci("kendi3", "kendi3", is_), "kısıt sonraki turlara taşınmaz")

    async def test_arka_plan_isinin_kaydi_sinirli_buyur(self):
        o = panel.OTURUM
        o.arkaplan.add("suren")
        self.addCleanup(o.arkaplan.discard, "suren")
        self.addCleanup(o.is_kaynak.clear)
        o.is_kaydet("suren", {"sinirli": True})
        for i in range(2000):
            o.is_kaydet("x%d" % i, {})
        self.assertLess(len(o.is_kaynak), 520)
        self.assertEqual(o.kisitli_is(), {"sinirli": True})

    async def test_bildirim_gitmediyse_konsol_cumlesi(self):
        self.bildirim_sonucu = 0
        ws, _ = await self.sensei_turu(sesli=False)
        await self.izin("g3", "maestro-ajan calistir --ajan 'Ana PC' -- notepad")
        o = await self.al(ws, "masa_soylendi")
        self.assertEqual(o["kod"], "onay_konsolda")
        await self.al(ws, "ses", masa="soyle", kod="onay_konsolda")

    async def test_ana_pc_masasi_sinirli_degil(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="kullanici", metin="not defterini aç", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertEqual(self.icerik()[-1], "[sesli][Ana PC] not defterini aç")
        self.assertFalse(panel.OTURUM.t["kaynak"]["sinirli"])
        await self.izin("a1", "maestro-ajan calistir --ajan 'Ana PC' -- notepad")
        self.assertEqual(self.yanitlar(), [("a1", "allow")], "Ana PC masasında bugünkü davranış")

    async def test_kart_bildirimi_masa_turunda_zorla_konsolda_degil(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="kullanici", metin="not defterini aç", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        await self.izin("z1", "maestro-ajan calistir --ajan 'Ana PC' -- notepad")
        await self.bekle_kosul(lambda: self.bildirimler)
        self.assertEqual((self.bildirimler[-1]["kimlik"], self.bildirimler[-1]["zorla"]), ("z1", True))
        await self.sessiz(ws, "masa_soylendi")
        await self.bitir()
        await panel.OTURUM.gonder({"metin": "x", "sesli": False, "ekler": [], "ws": self.konsol})
        await self.izin("z2", "maestro-ajan calistir --ajan 'Ana PC' -- notepad")
        await self.bekle_kosul(lambda: len(self.bildirimler) >= 2)
        self.assertEqual((self.bildirimler[-1]["kimlik"], self.bildirimler[-1]["zorla"]), ("z2", False))

    async def test_ayar_ile_degisir(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        self.ayar["MAESTRO_MASA_OTO_SINIRLI"] = "kapali"
        await self.sensei_turu()
        await self.izin("k1", "maestro-ajan calistir --ajan 'Ana PC' -- notepad")
        self.assertEqual(self.yanitlar(), [("k1", "allow")], "kapali: SENSEI turu da sınırsız")

    async def test_konsol_turu_sinirsiz(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        await panel.OTURUM.gonder({"metin": "x", "sesli": False, "ekler": [], "ws": self.konsol})
        self.assertEqual(self.icerik()[-1], "x")
        await self.izin("c1", "maestro-ajan calistir --ajan 'Ana PC' -- notepad")
        self.assertEqual(self.yanitlar(), [("c1", "allow")])


class SesYonu(KaynakTemel):
    async def test_sensei_turunun_sesi_yalniz_senseiye(self):
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="saat kaç", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        await self.metin("Saat on dört otuz, patron. ")
        await self.bitir()
        await self.al(ws, "ses", sira=0)
        self.assertEqual(self.konsol.sesler(), [], "konsol sekmesi SENSEI'nin turunu çalmaz")
        self.assertEqual(self.konsol.ikili, [])
        await asyncio.sleep(0.05)
        self.assertNotIn("yanit", [b["etiket"] for b in self.bildirimler], "ses masada çaldı: yanıt bildirimi yok")
        self.assertTrue(self.toplayici.var("tur bitti", "ajan=" + SENSEI, "en çok 1 bağlantı", "yanıt bildirimi gönderilmedi"))

    async def test_konsol_turunun_sesi_yalniz_konsola(self):
        ws, _ = await self.sensei_baglan()
        await panel.OTURUM.gonder({"metin": "saat kaç", "sesli": True, "ekler": [], "ws": self.konsol})
        await self.metin("Saat on dört otuz, patron. ")
        await self.bitir()
        self.assertEqual(len(self.konsol.sesler()), 1)
        await self.sessiz(ws, "ses")
        await asyncio.sleep(0.05)
        self.assertIn("yanit", [b["etiket"] for b in self.bildirimler], "konsol turunda yanıt bildirimi bugünkü gibi")

    async def test_kendiliginden_tur_herkese(self):
        ws, _ = await self.sensei_baglan()
        panel.OTURUM.son_sesli = True
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "x"}]}})
        self.assertIsNone(panel.OTURUM.t["kaynak"])
        await self.metin("Arka plandaki iş bitti, patron. ")
        await self.bitir()
        self.assertEqual(len(self.konsol.sesler()), 1)
        await self.al(ws, "ses", sira=0)

    async def test_kaynak_kapandiysa_ayni_ajanin_baglantisina(self):
        ws1, _ = await self.sensei_baglan()
        eski = self.sunucu_ws(SENSEI)
        k = {"tur": "masa", "ws": eski, "ajan": SENSEI, "ad": "SENSEI", "sinirli": True, "ses_id": None}
        await ws1.close()
        await self.bekle_kosul(lambda: eski not in panel.OTURUM.baglantilar)
        ws2, _ = await self.sensei_baglan()
        yeni = self.sunucu_ws(SENSEI)
        self.assertEqual(panel.OTURUM.ses_hedefleri(k), [yeni])
        kk = {"tur": "konsol", "ws": SesWS(), "ajan": None}
        self.assertEqual(panel.OTURUM.ses_hedefleri(kk), [self.konsol], "konsol sekmesi yenilendiyse görünür sekmeye")

    async def test_ajan_basina_ses(self):
        self.ayar["MAESTRO_MASA_SESLERI"] = SENSEI + "=SenseiSes0123"
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="merhaba", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        await self.metin("Merhaba patron, buradayım. ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], "SenseiSes0123")
        await panel.OTURUM.gonder({"metin": "x", "sesli": True, "ekler": [], "ws": self.konsol})
        await self.metin("Konsolda varsayılan ses çalar. ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], panel.SES_ID)


class TurAyrintilari(KaynakTemel):
    # Ara söz (2026-12-01, ara_soz.Politika): sabit "Bakıyorum." yerine aracın türüne göre kategori havuzundan tek söz; LLM'in
    # kendi önsözü varsa söz yok. Eşik (araç çağrısından sonra 1,5 sn) sınamada 0: söz araç çağrısında hemen.
    async def test_ara_soz_ilk_aracta_kategoriden_bir_kez(self):
        self.ayar["MAESTRO_ARA_ESIK"] = "arac=0"
        await panel.OTURUM.gonder({"metin": "disk ne durumda", "sesli": True, "ekler": [], "ws": self.konsol})
        await self.arac("tu1")
        await self.arac("tu2")
        await self.metin("Disk yarı yarıya dolu, patron. ")
        await self.bitir()
        metinler = [t for _, t in self.http.istekler]
        havuz = panel.ara_politika.HAVUZ["maestro"]["okuma"]
        self.assertEqual(sum(1 for m in metinler if m in havuz), 1, "turda tek ilk söz")
        self.assertIn(metinler[0], havuz, "ilk ses okuma kategorisinden")
        a = [o for o in self.konsol.olaylar if o.get("t") == "ara_soz"]
        self.assertEqual([(o["metin"], o["kategori"]) for o in a], [(metinler[0], "okuma")])
        self.assertTrue(os.listdir(self.ses_dizin), "önbelleğe yazıldı")

    async def test_once_cumle_soylendiyse_ara_soz_yok(self):
        self.ayar["MAESTRO_ARA_ESIK"] = "arac=0"
        await panel.OTURUM.gonder({"metin": "disk", "sesli": True, "ekler": [], "ws": self.konsol})
        await self.metin("Takvime bakıyorum.")
        await self.arac("tu1")
        await self.bitir()
        self.assertEqual([t for _, t in self.http.istekler], ["Takvime bakıyorum."], "LLM'in önsözü varsa ara söz yok")
        self.assertFalse([o for o in self.konsol.olaylar if o.get("t") == "ara_soz"])

    async def test_yazili_turda_ilk_ara_soz_yok(self):
        self.ayar["MAESTRO_ARA_ESIK"] = "arac=0"
        await panel.OTURUM.gonder({"metin": "disk", "sesli": False, "ekler": [], "ws": self.konsol})
        await self.arac("tu1")
        await self.bitir()
        self.assertFalse([o for o in self.konsol.olaylar if o.get("t") == "ara_soz"])

    async def test_ara_soz_esik_dolmadan_soylenmez(self):
        await panel.OTURUM.gonder({"metin": "disk", "sesli": True, "ekler": [], "ws": self.konsol})
        await self.arac("tu1")                              # varsayılan eşik 1,5 sn: araç çağrısı anında söz yok
        self.assertFalse([o for o in self.konsol.olaylar if o.get("t") == "ara_soz"])
        panel.OTURUM.t["ara"].t0 -= 2                       # sahte saat: tur 2 sn önce başlamış
        r = await panel.OTURUM.ara_soz_dene(panel.OTURUM.t)
        self.assertEqual(r[0], "okuma")
        self.assertIsNone(await panel.OTURUM.ara_soz_dene(panel.OTURUM.t), "aynı kademe ikinci kez yok")
        await self.bitir()

    async def test_metin_bloklari_arasi_bosluk(self):
        await panel.OTURUM.gonder({"metin": "x", "sesli": False, "ekler": [], "ws": self.konsol})
        await self.blok()
        await self.metin("Bakıyorum.")
        await self.arac("tu1")
        await self.blok()
        await self.metin("Üç dosya var.")
        self.assertEqual(panel.OTURUM.t["metin"], "Bakıyorum. Üç dosya var.")
        self.assertEqual([o["metin"] for o in self.konsol.olaylar if o.get("t") == "delta"], ["Bakıyorum.", " Üç dosya var."])
        await self.blok()
        await self.metin(" Zaten boşlukla başlıyor.")
        self.assertTrue(panel.OTURUM.t["metin"].endswith("var. Zaten boşlukla başlıyor."), "çift boşluk eklenmez")


class Kuyruk(KaynakTemel):
    async def test_mesgulken_sirada_ve_masa_kapatinca_duser(self):
        panel.OTURUM.mesgul = True
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="birinci", sesli=True)
        o = await self.al(ws, "masa_sira")
        self.assertEqual(o["n"], 1)
        await self.yolla(ws, t="kullanici", metin="ikinci", sesli=True)
        self.assertEqual((await self.al(ws, "masa_sira"))["n"], 2)
        self.assertEqual(len(panel.OTURUM.sira), 2)
        await self.yolla(ws, t="masa_kapat", neden="sessizlik")
        await self.bekle_kosul(lambda: not panel.OTURUM.sira)
        self.assertTrue(self.toplayici.var("masa penceresi kapanıyor", "kuyruktan 2 söz düşürüldü"))
        dusen = [panel.OTURUM.kuyruk.get_nowait() for _ in range(panel.OTURUM.kuyruk.qsize())]
        self.assertTrue(all(m.get("dus") for m in dusen))

    async def test_calistir_dusen_sozu_atlar(self):
        panel.OTURUM.mesgul = False
        gonderilen = []

        async def gonder(m):
            gonderilen.append(m["metin"])
        self.yama_oturum("gonder", gonder)
        a = {"metin": "a", "masa": SENSEI}
        b = {"metin": "b", "masa": SENSEI}
        panel.OTURUM.sira_ekle(a)
        panel.OTURUM.sira_ekle(b)
        panel.OTURUM.sira_dusur(lambda m: m is a)
        g = asyncio.create_task(panel.OTURUM.calistir())
        await self.bekle_kosul(lambda: gonderilen)
        g.cancel()
        self.assertEqual(gonderilen, ["b"])
        self.assertTrue(self.toplayici.var("kuyruktaki söz düşürüldü", "ajan=" + SENSEI))

    async def test_bos_iken_sira_olayi_yok(self):
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="tek", sesli=True)
        await self.sessiz(ws, "masa_sira")

    def yama_oturum(self, ad, deger):
        setattr(panel.OTURUM, ad, deger)
        self.addCleanup(delattr, panel.OTURUM, ad)


class Bildirim(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":
        loop_factory = asyncio.SelectorEventLoop

    async def test_gunluk(self):
        satirlar = []
        import logging

        class T(logging.Handler):
            def emit(self, k):
                satirlar.append(k.getMessage())
        h = T()
        panel.GUNLUK.addHandler(h)
        eski_duzey = panel.GUNLUK.level
        panel.GUNLUK.setLevel(logging.DEBUG)
        self.addCleanup(panel.GUNLUK.setLevel, eski_duzey)
        self.addCleanup(panel.GUNLUK.removeHandler, h)
        eski = (panel.aboneler, panel._push_gonder, panel.gorunen_var)
        self.addCleanup(lambda: (setattr(panel, "aboneler", eski[0]), setattr(panel, "_push_gonder", eski[1]), setattr(panel, "gorunen_var", eski[2])))
        panel.aboneler = lambda: []
        self.assertEqual(await panel.bildir("Maestro", "x", "yanit"), 0)
        panel.aboneler = lambda: [{"endpoint": "https://e/1"}]
        panel.gorunen_var = lambda: True
        self.assertEqual(await panel.bildir("Maestro", "x", "yanit"), 0)
        panel._push_gonder = lambda a, v: "ok"
        self.assertEqual(await panel.bildir("Onayınız gerekiyor", "gizli-komut-metni", "onay", onay=True, zorla=True, kimlik="r9"), 1)
        self.assertTrue(any("abone yok" in s for s in satirlar))
        self.assertTrue(any("bastırıldı" in s and "etiket=yanit" in s for s in satirlar))
        self.assertTrue(any("bildirim gönderildi" in s and "kart=r9" in s and "zorla=evet" in s and "1/1" in s for s in satirlar))
        self.assertFalse(any("gizli-komut-metni" in s for s in satirlar), "bildirim metni günlüğe yazılmaz")


if __name__ == "__main__":
    unittest.main(verbosity=2)
