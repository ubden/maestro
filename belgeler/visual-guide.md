# Visual installation guide

[Türkçe](gorsel-kilavuz.md)

This guide starts with an empty SD card. At the end you chat in the console, approve your first task on a card and connect your first computer. You do not need to know Linux. Every step says what to do, what you should see and where to look if it does not work. The short version is in the [README](../README.md#install); every detail is in [`kurulum.md`](kurulum.md) (Turkish).

**What you need:** a Raspberry Pi 5 (4 GB or more), a power supply, a microSD card, a computer to write the card with, and a paid Claude plan or an Anthropic API key. To approve actions you also need a domain on Cloudflare or a Slack workspace.

**Check this first:** the [releases page](https://github.com/ubden/maestro/releases) must show at least one release. If it does not, `kur.sh` in step 4 cannot finish: it takes the program files from a signed tag and the hub from a release.

Which parts of this guide were really tried is written at the end: [What we tried and what we did not](#what-we-tried-and-what-we-did-not).

**The interface is in Turkish.** These are the words you will meet:

| On screen | Meaning | On screen | Meaning |
|---|---|---|---|
| Onayla | Approve | Ajanlar | Agents (connected computers) |
| Reddet | Reject | Ajan ekle | Add an agent |
| Onay gerekiyor | Approval needed | Ofis | Office |
| Onaylar | Approvals | Ayarlar | Settings |
| Onaylar kapalı | Approvals are off | çevrimiçi / çevrimdışı | online / offline |

Replace the example values with your own:

| Example | Meaning |
|---|---|
| `deniz` | Your user name on the Pi |
| `maestro.local` | The Pi's name on your home network |
| `maestro.example.com` | The console's address on the internet |
| `you@example.com` | The e-mail address you sign in to Access with |
| `your-team` | Your Cloudflare Zero Trust team name |

There are nine steps:

| Step | Where |
|---|---|
| [1. Prepare the SD card](#1-prepare-the-sd-card) | On your computer |
| [2. Connect to the Pi](#2-connect-to-the-pi) | On your computer |
| [3. Install Claude Code](#3-install-claude-code) | On the Pi |
| [4. Install Maestro](#4-install-maestro) | On the Pi |
| [5. Open the console](#5-open-the-console) | On your computer |
| [6. Set up approvals](#6-set-up-approvals) | In Cloudflare and on the Pi |
| [7. Approve your first card](#7-approve-your-first-card) | In the console |
| [8. Connect your first computer](#8-connect-your-first-computer) | On the Pi and on that computer |
| [9. Update, and go back if you need to](#9-update-and-go-back-if-you-need-to) | On the Pi |

## 1. Prepare the SD card

Install [Raspberry Pi Imager](https://www.raspberrypi.com/software/) on your computer, insert the card and go through the tabs in order:

| Tab | Your choice |
|---|---|
| **Device** | Raspberry Pi 5 |
| **OS** | Raspberry Pi OS Lite, 64-bit. The 64-bit version with a desktop also works |
| **Storage** | Your SD card. **Everything on the card is erased**; make sure you picked the right device |
| **Customisation** | Hostname: `maestro`. User: `deniz` and a strong password. Wi-Fi: your network, unless you use a cable. Remote access: turn on **Enable SSH** and select **Use password authentication** |
| **Writing** | **Write**, then confirm the warning about erasing |

**What you should see:** when writing ends, the **Done** tab opens. Select **Finish**, put the card in the Pi and power it on.

**If it does not work:** the names on screen can change between versions; [Raspberry Pi's own documentation](https://www.raspberrypi.com/documentation/computers/getting-started.html) is always current. If you skipped the Customisation tab, write the card again: the next step does not work unless SSH is on.

## 2. Connect to the Pi

Open a terminal on your computer (PowerShell on Windows):

```sh
ssh deniz@maestro.local
```

On the first connection it says that it does not know the key; type `yes`, then enter your password. Nothing appears on the screen while you type it. Then, on the Pi, update the system and install the packages Maestro needs:

```sh
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git curl python3-venv
uname -m && python3 --version
```

**What you should see:** the command line starts with `deniz@maestro`. The last command prints `aarch64` and `Python 3.11` or newer.

**If it does not work:**

- `maestro.local` cannot be found: give the Pi a few minutes to start. If that does not help, find its IP address in your router's device list and use it, for example `ssh deniz@192.168.1.20`.
- `Connection refused`: SSH is not on. Repeat step 1.
- It prints `armv7l` instead of `aarch64`: a 32-bit system is installed. Write the card again with the 64-bit version.

## 3. Install Claude Code

Claude Code produces Maestro's answers. On the Pi, without `sudo`:

```sh
curl -fsSL https://claude.ai/install.sh | bash
~/.local/bin/claude
```

The Pi has no browser, so the sign-in address is printed in the terminal. Open it in the browser on your computer, sign in, and paste the code you get into the terminal at `Paste code here if prompted`. When you are signed in, type `/exit` to leave.

**What you should see:** `~/.local/bin/claude --version` prints a version number, and `~/.local/bin/claude` does not ask you to sign in again.

**If it does not work:** the free Claude plan does not include Claude Code. For sign-in problems see the [Claude Code documentation](https://code.claude.com/docs/en/authentication); to use a long-lived token see [`kurulum.md`](kurulum.md#1-claude-code) (Turkish).

## 4. Install Maestro

On the Pi, as the user `deniz` (not as root):

```sh
git clone https://github.com/ubden/maestro maestro-kaynak
sh maestro-kaynak/sunucu/pi/kur.sh
```

The script asks for your `sudo` password when it needs it. What it does, step by step, is in [`kurulum.md`](kurulum.md#2-maestro) (Turkish).

**What you should see:** this is the output of our trial in a clean Debian 13 container:

```text
1/5 ayar ve güven dosyaları: /etc/maestro
2/5 program dosyaları (kurulum haritası)
  eklendi:     ~/maestro-panel/static/tv.js
  eklendi:     ~/maestro-panel/static/yedek.js
Tamam: 278 dosya kuruldu.
3/5 Python ortamı ve üçüncü taraf dosyaları
4/5 merkez: /usr/local/bin/maestro-merkez
5/5 servisler
Eksik: Claude Code (~/.local/bin/claude). Kurup 'claude' ile giriş yapmadan Maestro yanıt vermez.
Tamam. Konsol: http://127.0.0.1:8081
```

The five steps are: settings and trust files, program files ("278 files installed"), Python environment and third-party files, hub, services. The number of files depends on the release. The container had no Claude Code; if you did step 3, the `Eksik:` ("Missing") line does not appear. Now check the two services:

```sh
systemctl --user status maestro-panel maestro-merkez
curl -s http://127.0.0.1:8085/pwa/ajan/saglik
```

Both services must be `active (running)`. The second command prints `{"ok":true,"surum":"…"}`; `surum` is the version.

**If it does not work:** fix the problem and run `kur.sh` again; it does not touch the settings you already have.

| Message | What to do |
|---|---|
| `imzacılar dosyası yok … Hiçbir şey çekilmedi, kurulmadı` ("no signers file, nothing installed") | Your clone is old and has no signing key. Refresh it with `git -C ~/maestro-kaynak pull` and try again |
| `geçerli imzalı etiket yok; hiçbir şey kurulmadı` ("no valid signed tag, nothing installed") | The updater found no tag signed with a key your Pi trusts. If you follow your own fork, you have to sign the tag yourself: [Forks](guncelleme.md#çatallar) (Turkish) |
| `kur.sh: sürüm özetleri alınamadı` ("could not get the release checksums") | There is no published release, or GitHub cannot be reached. You can [build the hub from source](kurulum.md#kaynaktan-derleme-ve-çatal) (Turkish) |
| `bu klon ~/maestro klasöründe` ("this clone is in ~/maestro") | That folder is the assistant's workspace: `mv ~/maestro ~/maestro-kaynak` |
| Any other message | [Troubleshooting table](kurulum.md#sorun-giderme) (Turkish) |

## 5. Open the console

The panel listens only on the Pi itself; it does not open directly, not even from your home network. **On your computer**, open a new terminal and start an SSH tunnel:

```sh
ssh -N -L 8081:127.0.0.1:8081 deniz@maestro.local
```

After you enter the password, the command waits and prints nothing; leave the window open. Open <http://127.0.0.1:8081> in your browser and type "Hello" in the box at the bottom.

**What you should see:**

<p align="center"><img src="gorseller/ilk-acilis.png" width="820" alt="First opening after the installation: a red banner says that approvals are off, the chat is empty"></p>

The red banner at the top, **Onaylar kapalı** ("Approvals are off"), is not a fault; it goes away in step 6. Until then you can chat but not approve.

The `–` on the **Ofis** ("Office") and **Onaylar** ("Approvals") buttons says that Ortak, our own service, is not connected. It is not public, and Maestro works without it. At the bottom you should read **Altyapı tamam** ("Infrastructure OK"); the Altyapı list in the sidebar shows the tunnel and the web terminal as "kurulmadı" ("not installed") and does not count them as warnings.

**If it does not work:**

- The page does not open: the SSH window may have closed. If it says `Address already in use`, port 8081 is taken on your computer; use `-L 8082:127.0.0.1:8081` in the command and open <http://127.0.0.1:8082>.
- It says "mesaj gönderilemedi: … `.local/bin/claude`" ("message could not be sent"): step 3 is missing.
- No answer comes: look at `journalctl --user -u maestro-panel -n 50` on the Pi.

## 6. Set up approvals

Only you should be able to approve. That is why the console opens at an address where Cloudflare Access checks who you are. Approving through the SSH tunnel is blocked on purpose.

If you have no domain, you can use [Slack for approvals](kurulum.md#4b-onay-slack) (Turkish) and go on to step 7; but to connect a computer in step 8 you still need an `https` address that leads to the Pi.

```mermaid
flowchart LR
    siz["Your browser<br/>or phone"] --> access{"Cloudflare Access<br/>is it you?"}
    ajan["Connected computer<br/>(agent)"] -->|"/pwa/ajan<br/>no sign-in (Bypass)"| tunel["Cloudflare Tunnel"]
    access -->|"yes"| tunel
    tunel --> cf
    subgraph pi["Raspberry Pi"]
        cf["cloudflared"]
        merkez["Hub<br/>127.0.0.1:8085"]
        panel["Panel<br/>127.0.0.1:8081"]
        cf -->|"rule 1: ^/pwa/ajan"| merkez
        cf -->|"rule 2: everything else"| panel
    end
```

The menu names come from [Cloudflare's documentation](https://developers.cloudflare.com/cloudflare-one/) and can change. Keep the order: if you set up the door (Access) before the road (the tunnel), your console is never open without protection.

**a. Team name.** In the [Cloudflare dashboard](https://dash.cloudflare.com/), open **Zero Trust** and choose a team name. The free plan is enough, but it still asks for payment details ([documentation](https://developers.cloudflare.com/cloudflare-one/setup/)).

**b. The console's door.** **Zero Trust → Access controls → Applications → Create new application → Self-hosted and private → Add public hostname** ([documentation](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)):

- Address: `maestro.example.com`, path empty.
- Policy: Action **Allow**, rule **Emails** = `you@example.com`. Do not add anyone else. New accounts sign in with their Cloudflare account; if you want a code by e-mail instead, add **One-time PIN** under **Zero Trust → Integrations → Identity providers**.
- Save. Open the application with **Edit** and copy the **Application Audience (AUD) Tag** under **Additional settings**.

**c. The agents' path.** In the same place, create a second application: address `maestro.example.com`, path `/pwa/ajan`, policy Action **Bypass**, rule **Everyone**. An agent is a program and cannot get past a sign-in page; on this path it authenticates with its own token.

**d. The tunnel.** **Networking → Tunnels → Create a tunnel** ([documentation](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/)). Choose Debian and arm64 as the operating system and run the installation command you are given on the Pi. The long token in the command is the key to your tunnel; do not share it with anyone. The tunnel's status must be `Healthy`.

**e. The routes.** On the tunnel's **Routes** tab, add two routes with **Add route → Published application**. The first rule that matches wins, so the agents' route must be on top:

| Order | Address | Path | Service URL |
|---|---|---|---|
| 1 | `maestro.example.com` | `^/pwa/ajan` | `http://localhost:8085` |
| 2 | `maestro.example.com` | empty | `http://localhost:8081` |

**f. Tell Maestro.** Open the settings file on the Pi:

```sh
sudoedit /etc/maestro/ops.env
```

Leave the existing lines as they are and add these. Write the address without `https://`:

```ini
MAESTRO_KONSOL_ADRES=maestro.example.com
MAESTRO_CF_TAKIM=your-team.cloudflareaccess.com
MAESTRO_CF_AUD=<the AUD value you copied in b>
MAESTRO_SAHIP_EPOSTA=you@example.com
```

Save (in nano: Ctrl+O, Enter, Ctrl+X) and restart the panel:

```sh
systemctl --user restart maestro-panel
```

**What you should see:** open two addresses in your browser:

- `https://maestro.example.com` shows the Access sign-in first, then the console. The red **Onaylar kapalı** banner is gone.
- `https://maestro.example.com/pwa/ajan/saglik` prints `{"ok":true,"surum":"…"}` without asking you to sign in.

**If it does not work:**

| Symptom | Reason |
|---|---|
| "Oturum doğrulanamadı, sayfayı yenileyin" ("The session could not be verified, reload the page") | One of the values in `ops.env` is wrong. `MAESTRO_KONSOL_ADRES` must match the name in the browser, and `MAESTRO_CF_TAKIM` must end with `.cloudflareaccess.com` |
| "Bu bağlantı Cloudflare Access ile doğrulanmadı" ("This connection was not verified by Cloudflare Access") | You are still opening the console at `127.0.0.1` |
| `/pwa/ajan/saglik` shows a sign-in page | The Bypass application from c is missing or has the wrong path |
| `/pwa/ajan/saglik` says "404" | The tunnel routes are in the wrong order: `^/pwa/ajan` must be on top |

**Do not open port 8081 to the internet without Access.** Whoever gets into the console can run commands on all your connected computers.

## 7. Approve your first card

Open the console at `https://maestro.example.com` and ask for something harmless. The request in the picture means "Create an empty file called deneme.txt in the maestro folder." You can write it in English too:

> maestro klasöründe deneme.txt adında boş bir dosya oluştur.

**What you should see:** creating a file is a change, so Maestro stops and asks:

<p align="center"><img src="gorseller/onay-karti.png" width="530" alt="The first approval card: the command that will run, with the buttons Onayla (Approve) and Reddet (Reject) below it"></p>

The card shows the command itself. Decide by **reading the command**, not Maestro's explanation of it, then press **Onayla** ("Approve"). The card changes to "Onaylandı" ("Approved"), and Maestro does the work and writes the result. The command may not be the same every time; Claude can do the same thing with another tool. Check on the Pi:

```sh
ls -l ~/maestro/deneme.txt
```

This is what happens behind the scenes:

```mermaid
sequenceDiagram
    actor S as You
    participant M as Maestro
    participant K as Approval gate
    S->>M: Request
    M->>K: The command it wants to run
    alt only reads, or is on the allow list
        K-->>M: Passes without a card
    else anything else
        K->>S: Approval card
        S-->>K: Onayla (approve) or Reddet (reject)
        Note over S,K: Rejected after 5 minutes without an answer
        K-->>M: Decision
    end
    M->>S: Result
```

The same card opens on your phone; the address and the sign-in are the same:

<p align="center"><img src="gorseller/konsol-telefon.png" width="300" alt="The console on a phone: the chat and an approval card"></p>

**If it does not work:** if the card comes with a dimmed **Onayla** button, as below, step 6 is not complete. **Reddet** always works.

<p align="center"><img src="gorseller/onay-kapali.png" width="530" alt="The card before Access is set up: the Onayla button is dimmed and a banner says that approvals are off"></p>

What opens a card: [console](konsol.md#onay-kartı) (Turkish). What the card protects you from, and what it does not: [security model](guvenlik-modeli.md#english-summary).

## 8. Connect your first computer

A small program called an "agent" is installed on the computer you connect. Get a pairing code on the Pi; the name is up to you:

```sh
maestro-ajan kod --ad "Office PC"
```

```text
Eşleştirme kodu: 6ESQM58Y
Geçerlilik: 2026-12-24 06:29:23 (tek kullanımlık)
```

The first line is the code. It is valid for 15 minutes and works once. Download the agent for your system from the [latest release](https://github.com/ubden/maestro/releases/latest) and go to the download folder in the terminal (on Windows usually `cd $HOME\Downloads`). Put your own values in place of `<version>` and `<CODE>`.

**Windows** (open PowerShell with "Run as administrator"):

```powershell
Get-FileHash .\maestro-ajan-istemci-<version>-windows-amd64.exe
.\maestro-ajan-istemci-<version>-windows-amd64.exe kur --merkez https://maestro.example.com/pwa/ajan --kod <CODE> --guncelleme-kapali
```

The hash that the first command prints must match the one in the `SHA256SUMS` file on the release page. The file has no code signing certificate, so Windows warns about an "unknown publisher". The installer adds a firewall rule for the agent; the permissions for the microphone, the camera and the desktop window start switched off, and you can turn them on later in the console.

**Linux** (on 64-bit ARM devices such as a Raspberry Pi, the file name ends with `linux-arm64`):

```sh
sha256sum maestro-ajan-istemci-<version>-linux-amd64
chmod +x maestro-ajan-istemci-<version>-linux-amd64
sudo ./maestro-ajan-istemci-<version>-linux-amd64 servis-kur --merkez https://maestro.example.com/pwa/ajan --kod <CODE> --kullanici "$USER" --guncelleme-kapali
```

Tasks run as the account you give with `--kullanici`. `--guncelleme-kapali` ("updates off") is for an installation without S3 storage: without S3 an agent cannot update itself, and you install new versions yourself ([details](kurulum.md#6-ajanlar), Turkish).

**What you should see:** check with two commands on the Pi. The example below is the line of the Linux agent in our trial; yours shows the name you gave:

```sh
maestro-ajan liste
maestro-ajan calistir --ajan "Office PC" -- hostname
```

```text
AD      KİMLİK           DURUM      VARSAYILAN  SİSTEM       HOST       SÜRÜM       GÜNCELLEME  SON GÖRÜLME
Sunucu  aj_000000000001  çevrimiçi  evet        linux/amd64  sunucu-01  gelistirme  kapalı      2026-12-24 06:14:24
```

The state (`DURUM`) must be **çevrimiçi** ("online"), and the second command must print that computer's name. The **Ajanlar** ("Agents") window in the console shows the same information. Now you can ask in the chat "How much free disk space is there on Office PC?"

<p align="center"><img src="gorseller/ajanlar-genis.png" width="820" alt="The Agents window: four connected devices, three of them online"></p>

For the next computers you do not need to get a code on the Pi: **Ajan ekle** ("Add an agent") in that window makes the code, gives you the installation command with your code and address filled in, and links to the page where you download the agent. If you have set up S3, it shows a shorter command that downloads the agent itself.

**If it does not work:**

- A sign-in page or an HTML error during registration: go back to part c (Bypass) of step 6.
- `eşleştirme kodu geçersiz, süresi dolmuş ya da kullanılmış` ("the pairing code is invalid, expired or used"): get a new code on the Pi.
- The agent is offline: on Linux, look at `systemctl status maestro-ajan` on that computer; for anything else see [troubleshooting](kurulum.md#sorun-giderme) (Turkish).

## 9. Update, and go back if you need to

Nothing on the Pi updates by itself. First look at what would change:

```sh
maestro-guncelle fark
```

If there is nothing new, the output ends like this ("278 files the same", "the Pi matches the repository"):

```text
toplam 278 dosya: 278 aynı
Pi depoyla aynı.
```

If there are changes, install them and look at the result:

```sh
sudo -v && maestro-guncelle uygula
maestro-guncelle durum
```

**What you should see:** the last lines of `durum` ("status") say `uygula` ("apply") and `tamam` ("done"). The updater installs only a signed release and restarts the services that changed. If the release notes ask for it, run `kur.sh` again; that renews the hub and the Python packages.

**If it does not work:** take back the last update:

```sh
sudo -v && maestro-guncelle geri-al
```

If you have never updated, there is no version to go back to. `geri-al` says so, stops and touches no file.

Exit codes, forks and your own signing key: [`guncelleme.md`](guncelleme.md) (Turkish).

## What next

- Change how Maestro addresses you, the time zone and other settings: [`ayarlar.md`](ayarlar.md) (Turkish).
- In the console, look at **Ayarlar → İzinler ve onaylar** ("Settings → Permissions and approvals"). While **Otomatik onay** ("Automatic approval") is on, everyday commands run without asking you; do not turn it on before you [read what it does](konsol.md#otomatik-onay) (Turkish).
- Build a second device with a face: [SENSEI](../sensei/BENIOKU.md) (Turkish). Take Maestro to your television: [Fire TV](../tv/BENIOKU.md) (Turkish).
- Read the [security model](guvenlik-modeli.md#english-summary) before you extend your installation.

<p align="center"><img src="gorseller/ayarlar-genis.png" width="820" alt="The Settings window, page Permissions and approvals: automatic approval is off"></p>

## What we tried and what we did not

Maestro runs on our own Pi every day; the [Status table in the README](../README.md#status) says which features have been seen on a real device. The **installation from scratch** that this guide describes has not been done from start to finish on an empty Pi:

| Part | State |
|---|---|
| Where `kur.sh` stops, program files, Python environment, running it again | Tried in a clean Debian 13 container (amd64) |
| Answers of the panel and the hub, `maestro-guncelle fark` and `durum`, pairing code | Tried in the same container |
| Registering a Linux agent, running commands | Tried in the same container; not installed as a service, over `http://127.0.0.1` |
| Clean installation on arm64, starting from the SD card | **Not tried** |
| Start of the systemd services, also after a restart | Tried on a clean Ubuntu 24.04 (amd64, WSL) with the published `v0.8.0` |
| Signing in to Claude Code | **Not tried**; written from Claude Code's documentation |
| Downloading the hub from a GitHub release | Tried on the same Ubuntu |
| Step 6 with a new Cloudflare account | **Not tried**; the menu names come from Cloudflare's documentation |
| Installing the Linux agent as a service, `geri-al` | Tried on the same Ubuntu, over `http://127.0.0.1`. `geri-al` stops if the only installation is the first one: there is nothing older to go back to |

The screenshots show the real console; the names and data in them are invented.

**If you tried it, tell us.** It helps us whether it worked or not: [open an issue](https://github.com/ubden/maestro/issues/new/choose) and add your device, the version of the operating system, the number of the step where you got stuck and the message on the screen. Remove tokens, domain names and e-mail addresses. Report a vulnerability not there but through the private channel in [SECURITY.md](../SECURITY.md).
