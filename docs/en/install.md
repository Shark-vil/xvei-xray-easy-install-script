# Installation

The wizard can also install [AmneziaWG 3.1 and WireGuard over WSS](vpn.md).
They require a running Docker Engine. On an existing XVEI setup, use the
**VPN** menu or `xvei vpn enable`.

## Supported systems

| system | status |
|---|---|
| Ubuntu 20.04 / 22.04 / 24.04 | ✅ supported |
| Debian 11 / 12 / 13 | ✅ supported |
| CentOS Stream 9 | ✅ supported |
| AlmaLinux / Rocky / RHEL 9, CentOS Stream 10, Fedora | ❓ not tested, probably works |
| CentOS 7, CentOS Stream 8, other EL8 | ❌ not supported (end of life, Python 3.6) |
| Alpine, systems without systemd | ❌ not supported |

On other systems the installer warns and asks before going on.

You need root access, systemd and Python 3.7+. Setup installs missing dependencies, including Python and `ss`, from the system repositories. Xray, Certbot, nginx
and additional services are installed based on the selected settings.

On CentOS the installer also turns on EPEL (certbot, tor and qrencode live
there), lets nginx use its local ports under SELinux, and turns on the
certificate renewal timer.

## Ways to install

Install `curl` first if it is missing: `apt-get update && apt-get -y install
curl` (Ubuntu / Debian) or `dnf -y install curl tar` (CentOS).

**Install with the wizard** to set up the script and selected services:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Shark-vil/xvei-xray-easy-install-script/master/xvei.sh) install
```

**Script only** — puts the script into `/usr/local/lib/xvei` and creates the
`xvei` command; nothing else is installed until you run `xvei install`:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Shark-vil/xvei-xray-easy-install-script/master/xvei.sh) help
```

**From a git clone** — the `xvei` command then points to the clone, and you
update it with `git pull`:

```bash
git clone https://github.com/Shark-vil/xvei-xray-easy-install-script.git
cd xvei-xray-easy-install-script
bash xvei.sh install
```

## Server with Xray already installed

If the server already has Xray with `/usr/local/etc/xray/config.json`,
`xvei install` adopts the existing configuration without restarting Xray.
If Python is missing, XVEI installs it first.

xvei works with that `config.json` as it is. It keeps no copy of its own, so
whatever you change in the file by hand is visible in xvei at once and stays
when you change something through xvei. You can:

- get links and QR codes for the existing connections, one per client;
- use the existing outbounds in rules and templates (if the config already has
  its own `warp_proxy` or `tor_proxy`, xvei uses it instead of starting its own);
- see, add and delete routing rules;
- add new [connection types](inbounds.md). Sharing port 443 requires a TLS
  inbound with fallbacks;
- remove inbounds and outbounds (not while a rule uses them).

xvei only stops or changes nginx, WARP, TOR and Hysteria2 if it started them
itself. Before its first change the original config is saved as
`config.json.xvei-orig`, comments included.

Not taken over (nothing changes, the reason is shown): Xray managed by a panel
(x-ui / 3x-ui), or `xray.service` that reads its config from another path or a
folder (`-confdir`).
