<h1 align="center">Maestro</h1>

<p align="center"><b>A personal AI assistant that runs on your own Raspberry Pi and works on your own computers.</b></p>

<p align="center"><a href="belgeler/visual-guide.md"><b>Visual installation guide</b></a> · <a href="#look-around-without-installing">Try it with sample data</a> · <a href="#install">Install</a> · <a href="#security">Security</a> · <a href="README.tr.md">Türkçe</a></p>

<p align="center">
  <a href="https://github.com/ubden/maestro/actions/workflows/sinama.yml"><img alt="tests" src="https://github.com/ubden/maestro/actions/workflows/sinama.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/ubden/maestro/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/ubden/maestro"></a>
  <a href="LICENSE"><img alt="license: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue"></a>
</p>

<p align="center"><img src="belgeler/gorseller/konsol-genis.png" width="760" alt="Maestro console: a chat in which Maestro asks for approval before deleting old log files"></p>

You talk to Maestro in a web console. It runs [Claude Code](https://code.claude.com/docs/en/overview) on a Raspberry Pi and carries out work through small agents on your Windows and Linux machines: it runs commands, moves files and looks at the screen. Anything that changes something important waits for your approval on a card.

Claude Code is all it needs. If you want a multi-agent setup, you can also use [Harness](https://github.com/harness/harness) alongside it; this is optional and Maestro has no ready-made connection to it.

It is for one person who has a Raspberry Pi and a few computers and wants an assistant that runs at home. It is not a multi-user product or a hosted service.

<table>
<tr>
<td rowspan="2" width="34%"><img src="belgeler/gorseller/konsol-telefon.png" alt="The console on a phone with an approval card"><br><sub>The same console on your phone.</sub></td>
<td><img src="belgeler/gorseller/onay-karti.png" alt="Approval card: Maestro shows the command it wants to run, with approve and reject buttons"><br><sub>Changes wait for you. The card shows the exact command; <b>Onayla</b> approves it, <b>Reddet</b> rejects it.</sub></td>
</tr>
<tr>
<td><img src="belgeler/gorseller/ajanlar-genis.png" alt="The Agents window: four connected devices, three of them online"><br><sub>Your computers, each connected through a small agent.</sub></td>
</tr>
<tr>
<td><img src="belgeler/gorseller/sensei-konusuyor.png" alt="SENSEI: an animated face on a small screen, with the text it is speaking"></td>
<td><b>SENSEI</b> (optional) is a second Raspberry Pi with a 3.5" screen: a face that speaks, with timers, alarms and announcements. <a href="sensei/BENIOKU.md">Guide</a> (Turkish).</td>
</tr>
</table>

> **Ubden Engine.** Maestro works together with the Ubden Engine infrastructure, our platform for teams of AI agents. You can [request a demo here](https://www.ubden.com/services/software-development/products/engine).

> **Language.** The interface, the assistant's instructions, code comments and detailed docs are in Turkish. This README, the [visual installation guide](belgeler/visual-guide.md), the security policy and the contribution guide are also in English. Issues and pull requests are welcome in either language.

## Look around without installing

This starts the console with sample data. It needs Python 3.11 or newer and connects to nothing.

```sh
git clone https://github.com/ubden/maestro
cd maestro
python3 -m venv .venv && . .venv/bin/activate
pip install aiohttp
python sunucu/posta/onizleme_konsol.py
```

Open <http://127.0.0.1:8765>. On Windows, activate with `.venv\Scripts\activate`.

## Architecture

```mermaid
flowchart LR
    you["You<br/>browser or phone"]
    slack["Slack (optional)"]
    tunnel["Cloudflare Tunnel and Access<br/>(optional)"]
    subgraph pi["Raspberry Pi"]
        panel["Panel<br/>console, approval cards, routines"]
        claude["Claude Code session"]
        hub["Hub<br/>agent registry and tasks"]
        memory["Local memory"]
    end
    subgraph devices["Your devices"]
        win["Windows agent"]
        lin["Linux agent"]
        sensei["SENSEI<br/>second Pi with a small display"]
    end
    tv["Fire TV"]
    you --> tunnel --> panel
    you -->|"SSH tunnel"| panel
    slack <--> panel
    panel <--> claude
    claude --> hub
    claude --> memory
    win -->|"outbound WebSocket"| tunnel
    lin --> tunnel
    sensei --> tunnel
    tunnel -->|"/pwa/ajan"| hub
    win -->|"ADB, same network"| tv
```

| Part | What it does | Code |
|---|---|---|
| **Panel** (Python) | Serves the console, keeps the Claude Code session, shows approval cards, runs routines and the task list | `sunucu/pi/panel/` |
| **Hub**, *merkez* (Go) | Registers agents, sends them tasks, relays the desk window | `sunucu/merkez/`, `sunucu/cmd/` |
| **Agents**, *ajan* (Go) | Run on Windows as a service with a tray icon, on Linux as a systemd service. They connect outwards and open no port | `ajan/` |
| **SENSEI** (Python) | An optional second Raspberry Pi with a 3.5" screen: a face, timers, alarms and announcements | `sensei/` |
| **Fire TV app** (Kotlin) | Optional: shows Maestro on the TV and lets you talk through the remote | `tv/` |

More: [`belgeler/mimari.md`](belgeler/mimari.md).

## Status

Maestro runs every day in its maintainers' own setup. The rows below say what has been seen working on real devices and what has only passed tests.

| Feature | Real devices | Only tests |
|---|:---:|:---:|
| Console chat, approval cards from browser and phone | ✓ | |
| Agents: pairing, commands, Claude Code tasks, signed self-update | ✓ | |
| Screenshots, window, mouse and keyboard control on Windows | ✓ | |
| File transfer between the Pi and an agent (needs S3) | ✓ | |
| Agent-to-agent transfer, Wake-on-LAN | | ✓ |
| Fire TV over ADB: status, keys, volume, apps, sleep | ✓ | |
| Fire TV app with push-to-talk | | ✓ |
| Slack approval cards | ✓ | |
| Work started from a Slack direct message | | ✓ |
| Desk window opened with a double clap | ✓ | |
| Approving by voice in the desk window | | ✓ |
| Hand control with a camera | | ✓ |
| SENSEI: face, timers, alarms, announcements | ✓ | |
| Routines | | ✓ |
| Installation with `kur.sh`, without our private layer | | ✓ |

## Install

**First time?** The [visual installation guide](belgeler/visual-guide.md) goes from an empty SD card to your first approval and your first connected computer, with pictures. The steps below are the short version. We have tried a clean installation in a Debian 13 container and, with the published `v0.8.0` release, on Ubuntu 24.04 (amd64, WSL), but not yet on an empty Raspberry Pi: [what we tried and what we did not](belgeler/visual-guide.md#what-we-tried-and-what-we-did-not).

### What you need

- A Raspberry Pi 5 with 64-bit Raspberry Pi OS (Debian 13). Other 64-bit Debian-based systems with systemd should work but are not what we run.
- 4 GB of RAM or more, Python 3.11 or newer, `git`, `curl`, `sudo`.
- [Claude Code](https://code.claude.com/docs/en/setup) with your own Claude plan or your own API key. Maestro does not include it.
- To approve actions: your own domain on Cloudflare with [Access](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/), or a Slack workspace. **Without either, Maestro can chat and read, but approval cards can only be rejected.**

### 1. Install Maestro on the Pi

Log in as the user that will run Maestro. Do not use root.

```sh
sudo apt install -y git curl python3-venv
curl -fsSL https://claude.ai/install.sh | bash
~/.local/bin/claude          # sign in once, then leave with /exit
git clone https://github.com/ubden/maestro maestro-kaynak
sh maestro-kaynak/sunucu/pi/kur.sh
```

`kur.sh` writes the settings file, installs the program files from the latest signed tag, downloads the hub from the latest release and starts two user services: `maestro-panel` and `maestro-merkez`. You can run it again at any time. Do not clone into `~/maestro`: that folder is the assistant's workspace, and the script stops if you do.

### 2. Open the console

The panel listens only on the Pi itself. From your computer:

```sh
ssh -N -L 8081:127.0.0.1:8081 <user>@<pi>
```

Open <http://127.0.0.1:8081> and say hello.

### 3. Turn on approvals and remote access

1. Create an Access application for your host name that allows only your e-mail address. Add a second application for the path `/pwa/ajan` with a **Bypass** policy: agents authenticate with their own token there.
2. Create a Cloudflare Tunnel on the Pi and give it two rules for the host name, in this order: path `^/pwa/ajan` to `http://localhost:8085`, everything else to `http://localhost:8081`.
3. Put the values in `/etc/maestro/ops.env` (`sudoedit /etc/maestro/ops.env`), then run `systemctl --user restart maestro-panel`:

```ini
MAESTRO_KONSOL_ADRES=maestro.example.com
MAESTRO_CF_TAKIM=your-team.cloudflareaccess.com
MAESTRO_CF_AUD=<audience tag of the Access application>
MAESTRO_SAHIP_EPOSTA=you@example.com
```

Click by click: [visual guide, step 6](belgeler/visual-guide.md#6-set-up-approvals). The Slack alternative and troubleshooting: [`belgeler/kurulum.md`](belgeler/kurulum.md) (Turkish).

### 4. Add a computer

Get a code on the Pi. It has 8 characters, works once and expires after 15 minutes.

```sh
maestro-ajan kod --ad "Office PC"
```

Download the agent for your system from the [latest release](https://github.com/ubden/maestro/releases/latest), then:

```powershell
# Windows, in an elevated PowerShell
.\maestro-ajan-istemci-<version>-windows-amd64.exe kur --merkez https://maestro.example.com/pwa/ajan --kod <CODE> --guncelleme-kapali
```

```sh
# Linux
chmod +x maestro-ajan-istemci-<version>-linux-amd64
sudo ./maestro-ajan-istemci-<version>-linux-amd64 servis-kur --merkez https://maestro.example.com/pwa/ajan --kod <CODE> --kullanici "$USER" --guncelleme-kapali
```

Check it with `maestro-ajan liste`. On Linux, `--kullanici` sets the account that tasks run as. Without it the installer takes the account that called `sudo`; if you are logged in as root, tasks run as root. Leave out `--guncelleme-kapali` ("updates off") only if you set up S3 for agent updates.

### Known gaps in a fresh installation

- Agents update themselves only when the hub has S3 storage with the signed releases. Without S3, you update agents by hand: [steps](belgeler/kurulum.md#6-ajanlar) (Turkish).
- File transfer needs S3.
- Hands-free conversation in the console needs voice detection files that the installer does not download yet. Typing works without them.
- The wake word service, web terminal, SENSEI and the TV app are not set up by `kur.sh`; each has its own guide.
- Most of the assistant's skills are written for Turkish.

## Settings

Maestro reads each setting in this order: value saved from the console (needs Ortak), `/etc/maestro/ops.env`, environment, built-in default. `maestro-ayar listele` shows every setting, its value and where it came from; for secrets it only says whether they are set. Secrets go to `/etc/maestro/gizli.env`, which only root can read.

| Setting | Default | Meaning |
|---|---|---|
| `MAESTRO_KULLANICI` | set by `kur.sh` | Linux user that runs Maestro |
| `MAESTRO_KUMELER` | empty | Integrations to turn on: `ortak`, `engine`, `slack`, `posta`, `s3`, `grafana`, `zabbix`, `github`, `ses` |
| `MAESTRO_KONSOL_ADRES` | empty (this machine only) | Public host name of the console |
| `MAESTRO_CF_TAKIM`, `MAESTRO_CF_AUD`, `MAESTRO_SAHIP_EPOSTA` | empty (approvals off) | Cloudflare Access team, audience and owner |
| `MAESTRO_HITAP` | `Efendim` | How Maestro addresses you |
| `MAESTRO_SAAT_DILIMI` | the device's time zone | Time zone for times and routines |
| `MAESTRO_SES` | empty (voice off) | ElevenLabs voice ID |

Settings that decide who may approve or where updates come from can never be changed from the console. Full list: [`belgeler/ayarlar.md`](belgeler/ayarlar.md).

## Optional integrations

Everything here is off by default. Maestro runs without any of it.

| Integration | Adds | Without it |
|---|---|---|
| **Ortak**, our shared memory service | Shared memory and documents, settings from the console | Local memory on the Pi, settings in `ops.env` |
| **S3-compatible storage** | File transfer, agent self-update | Manual agent updates |
| **Engine**, our agent team server | Handing work to other AI agents | Maestro does the work itself |
| **Infisical** | Secrets come from a vault | Secrets in `/etc/maestro/gizli.env` |
| **Slack** | Approvals and messages in your own direct message | Approvals in the console |
| **ElevenLabs** | Speech recognition and voice | Text only |
| **Microsoft 365, Zabbix, Grafana, GitHub** | Mail drafts with preview, alerts, dashboards, repositories | Not available |

Ortak and Engine are our own services and are not public at the moment. The integration points are in the code, but you cannot use them without those services.

## How our own setup differs

We run Maestro from this repository, with one addition. Scripts and notes that only make sense for our infrastructure are in a separate private repository (`ubden-deploys`), which the updater installs on top. Memory and documents are in Ortak, backed by S3. Secrets are in a vault.

**You need none of this.** In your installation memory stays on the Pi (`~/maestro/hafiza`), settings are in `/etc/maestro/ops.env` and secrets in `/etc/maestro/gizli.env`. Nothing of yours goes into this repository. Keep scripts that are only for you in a private repository of your own; the updater can install it on top in the same way. Where each kind of data lives: [`belgeler/ayarlar.md`](belgeler/ayarlar.md#hangi-veri-nerede-durur) (Turkish).

**This repository contains no personal data.** Names, companies, addresses and IDs in tests and examples are invented. If you find something that looks real, please [report it privately](SECURITY.md).

## Updates

- **Pi.** Nothing is installed by itself. `maestro-guncelle fark` shows what would change, `sudo -v && maestro-guncelle uygula` installs it, `maestro-guncelle geri-al` goes back. The updater accepts only commits that a maintainer has released with a signed tag; it checks the signature against `/etc/maestro/guncelle-imzacilar` on your Pi, not against a file in the repository. After an update, run `kur.sh` again if the release notes ask for it: it renews the hub and the Python packages.
- **Agents.** They accept only releases with a valid Ed25519 signature, never go back to an older release, and return to the previous version if the new one does not start.
- **SENSEI and the TV app** are updated by hand.

Forks can use their own signing key or turn the check off: [`belgeler/guncelleme.md`](belgeler/guncelleme.md).

## Security

Maestro can run commands on every connected computer. Read this before you install it:

- **The Pi is the key to everything.** The panel, Claude and the scripts run as the same Linux user. Whoever controls that user controls Maestro and all connected agents. Do not share the Pi with others.
- **The approval card is the boundary.** Everyday reads and small actions run without a card; the rest waits for you. Read the command on the card before you approve it.
- **Claude can be misled** by text in a web page, mail or file. Keep the default permissions strict and automatic approval narrow.
- Approve risky cards from another device, not from the computer the work runs on.

The full model and its limits: [`belgeler/guvenlik-modeli.md`](belgeler/guvenlik-modeli.md). To report a vulnerability, see [`SECURITY.md`](SECURITY.md).

## Contributing

Bug reports, fixes, translations and device reports are welcome. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md): how to run the tests, sign off your commits and what happens to your pull request.

## License

[Apache License 2.0](LICENSE). Third-party components: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

The names Ubden, Maestro and SENSEI and the logos are not covered by the license. If you publish a modified version, use your own name: [`TRADEMARKS.md`](TRADEMARKS.md).

Maestro is not affiliated with Anthropic. Claude Code is a separate product that you install and use under Anthropic's terms, with your own account. If you build a service for other people, use an API key.
