# Commands and arguments

This page lists the public XVEI commands, their arguments, defaults and examples.
Run the commands as root on the VPS. For the initial setup, follow
[Getting started](getting-started.md).

| Task | Commands |
|---|---|
| Open the menu, install or apply settings | [Setup](#setup), [set-meta](#set-meta) |
| Add or remove a connection | [add-inbound](#add-inbound), [inbound-mode](#inbound-mode), [remove-inbound](#remove-inbound) |
| Configure a DNS connection | [XDNS arguments](#xdns-options), [xdns](#xdns) |
| Get client details | [links](#links), [qr](#qr), [client-config](#client-config) |
| Route traffic | [add-outbound](#add-outbound), [remove-outbound](#remove-outbound), [rule](#rule), [template](#template) |
| Configure the website on your domain | [site](#site) |
| Check services or open ports | [status and show-config](#status), [firewall](#firewall), [monitor](#monitor) |
| Back up or restore settings | [backup](#backup) |
| Update components or address lists | [check-updates and self-update](#updates), [geo and update-geo](#geo) |
| Uninstall XVEI | [remove](#remove) |

**Reading command syntax.** Replace `<value>`, omit `[value]` when needed,
choose one of `xray|native`, and repeat arguments marked with `...`.
Leave out the brackets themselves. Quote share links and values with spaces.
Substitute your actual domains, addresses and credentials in the examples.

## Setup { #setup }

| Command | What it does |
|---|---|
| `xvei`, `xvei edit`, `xvei menu` | Opens the interactive menu. If XVEI is not set up, offers installation or adoption of an existing Xray configuration. |
| `xvei install` | Runs the setup wizard. On the first run with a compatible Xray setup, adopts it so you can add connections from the menu or CLI. |
| `xvei apply` | Applies saved settings, checks the configuration and starts or restarts services as needed. Use it after fixing DNS or ports if the first start failed. |
| `xvei repair` | Repairs Xray's access to its config and Let's Encrypt certificate, validates the config and restarts Xray. |
| `xvei help`, `xvei -h`, `xvei --help` | Lists commands. Use `xvei add-inbound --help` for connection options. |

If a previous change is pending, inspect it with `xvei show-config /usr/local/etc/xray/.xvei-config.new.json` before running `xvei apply`. The output can contain credentials.

### `set-meta` { #set-meta }

`xvei set-meta [--domain D] [--email E] [--server-ip IP] [--cert-mode MODE] [--cert-fullchain FILE] [--cert-privkey FILE]`

Updates site-wide settings and applies the changes. You can combine flags.
Omitted flags leave their fields unchanged.

| Argument | What it sets |
|---|---|
| `--domain D` | Domain for TLS connections and certificate issuance. Use `--domain ''` to clear it if the setup can run without a domain. |
| `--email E` | Let's Encrypt contact email. |
| `--server-ip IP` | IP address for client links. XVEI detects it only when empty. |
| `--cert-mode MODE` | Recorded certificate mode. XVEI uses `none`, `letsencrypt` and `selfsigned`. |
| `--cert-fullchain FILE` | Path to the PEM certificate chain. |
| `--cert-privkey FILE` | Path to the PEM private key. |

The certificate fields update XVEI's stored state. When applying managed TLS
services, XVEI may update those fields after checking or issuing the certificate.

```bash
xvei set-meta --domain proxy.example.com --email admin@example.com
```

## Connections and client profiles { #connections }

### `add-inbound` { #add-inbound }

`xvei add-inbound <type> [arguments]`

Adds a connection and applies the settings. XVEI may prompt for missing values.
The **tag** is the connection name used to view it, switch its mode or remove it.

Use `xvei init` to prepare dependencies without the interactive wizard (or adopt
an existing Xray configuration). Pass `--domain` and `--email` with `add-inbound`
for TLS setup in one operation. Missing VLESS TLS fallback dependencies are created
automatically. In **Connections & clients**, select **Xray** or **Proxy and DNS**.

| Type | Default tag | Standard port |
|---|---|---|
| `vless-tls` | `vless_tls` | `443/tcp` |
| `vless-ws` | `vless_ws` | Shared `443/tcp` via `vless-tls` |
| `vless-tcp-reality` | `vless_vision` | Vision, `443/tcp` or `8443/tcp` |
| `vless-xhttp-reality` | `vless_reality` | Suggests `443/tcp`, or `8443/tcp` if in use |
| `vless-xhttp-tls` | `vless_xhttp` | `443/tcp` on its own or via `vless-tls` |
| `trojan-tcp` | `trojan` | Shared `443/tcp` via `vless-tls` |
| `trojan-ws` | `trojan_ws` | Shared `443/tcp` via `vless-tls` |
| `vmess-ws` | `vmess_ws` | Shared `443/tcp` via `vless-tls` |
| `shadowsocks` | `ss` | `5465/tcp` and `5465/udp` |
| `hysteria2` | `hy2` | `443/udp` |
| `naive` | `naive` | `443/tcp` or a free TCP port from `8443` |
| `turnable` | `turnable` | `56000/udp` |
| `vk-turn-vless`, `vk-turn-wireguard` | same as type | free UDP port starting at 56000. [Examples](vk-turn-proxy.md) |
| `vless-xdns` | `xdns` | `53/udp` |
| [`vaydns`](inbounds.md#vaydns) | `vaydns` | `53/udp` |
| [`socks-local`](inbounds.md#authenticated-proxies) | `socks_local` | TCP from `1080`, loopback only |
| [`https-proxy`](inbounds.md#authenticated-proxies) | `https_proxy` | TCP from `8443` |
| [`masque`](inbounds.md#authenticated-proxies) | `masque` | TCP from `8443` |

| Argument | Applies to | Effect and default |
|---|---|---|
| `--tag T` | All types | Sets a unique tag. Defaults to the tag in the table above. |
| `--domain D`, `--email E` | TLS connections and NaïveProxy | Initial domain and certificate email in the same operation. An existing domain is kept; use `set-meta` for an explicit domain change. |
| `--port N` | REALITY, Shadowsocks, Hysteria 2, NaïveProxy, Turnable, vk-turn-proxy, XDNS | Selects the public port. XDNS accepts only `53`. NaïveProxy cannot use `80`, `8080` or `8081`. |
| `--port N` | `socks-local`, `https-proxy`, `masque` | Selects the TCP port. If omitted, XVEI picks a free port. |
| `--dest HOST[:PORT]` | `vless-tcp-reality`, `vless-xhttp-reality` | HTTPS host and name for REALITY. Suggests `www.microsoft.com:443`. |
| `--dest URL` | `turnable` | Public call link or its ID. XVEI prompts if omitted. |
| `--dest URL` | `vk-turn-vless`, `vk-turn-wireguard` | Call link. |
| `--method CIPHER` | `shadowsocks` | Cipher. If omitted, the chooser starts at `2022-blake3-aes-128-gcm`. |
| `--mode xray\|native` | Hysteria 2, NaïveProxy, Turnable | `xray` uses the main Xray routing rules and is the CLI default. `native` connects directly from the VPS. |
| `--up-mbps N`, `--down-mbps N` | `hysteria2` | Server upload and download bandwidth in Mbps. Both default to `0`; XVEI omits the bandwidth section when both values are zero. |
| `--tunnel-domain`, `--nameserver`, `--public-ip`, `--listen` | `vless-xdns`, `vaydns` | [XDNS](#xdns-options) and [DNSTT/VayDNS](inbounds.md#vaydns). |
| `--resolver` | `vless-xdns` | Resolver IPv4. Repeat for multiple addresses. |
| `--dns-mode dnstt\|vaydns`, `--ssh-port N` | `vaydns` | Tunnel mode and local SSH port. Defaults are `dnstt` and `22`. |

The Shadowsocks chooser offers `2022-blake3-aes-128-gcm`, `2022-blake3-aes-256-gcm`,
`2022-blake3-chacha20-poly1305`, `aes-128-gcm`, `aes-256-gcm` and
`chacha20-ietf-poly1305`. Choose a cipher supported by your client.

```bash
xvei add-inbound vless-xhttp-reality --port 8443 --dest www.microsoft.com --tag work
xvei add-inbound shadowsocks --port 5465 --method aes-256-gcm
xvei add-inbound hysteria2 --port 443 --mode native --up-mbps 50 --down-mbps 100
```

For domain, certificate and client setup, see the
[guide for each connection type](inbounds.md).

#### XDNS arguments { #xdns-options }

| Argument | Meaning and default |
|---|---|
| `--tunnel-domain NAME` | Delegated subdomain, such as `t.example.com`. XVEI prompts if omitted. |
| `--nameserver NAME` | Name in the NS record. Defaults to `xdns-ns.example.com` for `t.example.com`. It must be outside the delegated subdomain. |
| `--public-ip IPv4` | Public IPv4 for the nameserver's A record. If omitted, XVEI prompts and suggests the saved IP if known. |
| `--listen IPv4` | Local IPv4 for `53/udp`. Defaults to the public IP. Behind NAT, use the internal address and forward the port to it. |
| `--resolver IPv4` | Resolver in the client profile. Repeat to set your own list. If omitted, the profile uses `77.88.8.8` and `77.88.8.1`. |

```bash
read -r -p 'Public IPv4 of the VPS: ' VPS_IPV4
xvei add-inbound vless-xdns --tunnel-domain t.example.com --public-ip "$VPS_IPV4" \
  --nameserver ns.example.com --listen 192.168.10.3 --resolver 1.1.1.1 --resolver 8.8.8.8
```

This example uses a VPS behind NAT. With a public address on the interface,
you can usually omit `--listen`. [DNS records and client setup](inbounds.md#xdns)

### `inbound-mode` { #inbound-mode }

`xvei inbound-mode <tag> <xray|native>` switches an existing Hysteria 2,
NaïveProxy or Turnable connection. `xray` uses the main Xray service,
and `native` connects directly from the VPS. If Xray rules refer to the
tag, remove those rules before switching to `native`.

```bash
xvei inbound-mode hy2 xray
```

### `remove-inbound` { #remove-inbound }

`xvei remove-inbound <tag>` removes the selected connection. First remove
connections that share its port through fallbacks and routing rules that
refer to its tag.

```bash
xvei remove-inbound ss
```

### `links` { #links }

`xvei client link <tag> <name>` prints one VLESS, VMess or Trojan user's link by exact name.

`xvei links [tag]` prints all profiles or the profiles for one inbound.
For Turnable, it also prints the client launch command and settings for the
selected mode.

```bash
xvei links
xvei links vless_reality
```

### `qr` { #qr }

`xvei qr <tag> [client]` prints the QR code and share link. Select a client by
name or by number starting at 1. If there are multiple profiles and you omit
the client, XVEI prompts you to choose. If `qrencode` is unavailable, you
still get the link.

```bash
xvei qr vless_tls 2
```

### `client-config` { #client-config }

`xvei client-config <tag>` prints JSON for Xray CLI or NaïveProxy.
With multiple profiles, it uses the first compatible one. For Hysteria 2
and Turnable, use `xvei links <tag>`. Treat the JSON as a credential.

```bash
umask 077
xvei client-config vless_reality > client.json
```

### DNSTT / VayDNS

`sudo xvei vaydns profile` shows connection parameters and a `dnst://` link for Throne. After import, set the DNS resolver and credentials for the service behind the tunnel.

To send DNSTT connections into Xray, add a local SOCKS5 inbound in Xray with a username and password. Then choose **Connections & clients → Proxy and DNS → Change DNSTT / VayDNS backend → Xray SOCKS5** and enter its local port (default `10808`). Enter the same credentials in the DNSTT client. CLI equivalent: `sudo xvei vaydns route socks 10808`. To return to SSH, select the SSH backend or run `sudo xvei vaydns route ssh 22`.

### `tunnel` { #tunnel }

Runs AnyTLS, TrustTunnel (HTTP/2), ShadowTLS v3, or TUIC as a standalone service. Requires Linux amd64 or arm64 with systemd 247 or later. Use a DNS name with an A record pointing to the server. XVEI uses its configured domain by default.

AnyTLS, TrustTunnel, and TUIC require a valid certificate and key in `/etc/letsencrypt/live/<domain>/`. ShadowTLS requires your own HTTPS server with TLS 1.3 on TCP 443. If its DNS name differs from the tunnel domain, pass it with `--handshake`.

```bash
sudo xvei tunnel enable anytls --host vpn.example.com
sudo xvei tunnel enable trusttunnel --host vpn.example.com
sudo xvei tunnel enable shadowtls --host vpn.example.com --handshake web.example.com
sudo xvei tunnel enable tuic --host vpn.example.com
sudo xvei firewall open
sudo xvei tunnel list
```

Default ports are 18443/TCP for AnyTLS, 28443/TCP for TrustTunnel, 38443/TCP for ShadowTLS, and 4433/UDP for TUIC. Use `--port` to change the port. If no domain is configured in XVEI, pass `--host` the first time you enable each service.

The first start creates a client named `default`. The TrustTunnel export returns a link to import into its client. For the other protocols, save the output as JSON and run `sing-box run -c client.json`. The local client proxy listens on `127.0.0.1:1080`.

```bash
sudo xvei tunnel config trusttunnel default
sudo xvei tunnel add-client anytls phone
umask 077
sudo xvei tunnel config anytls phone > client.json
sudo xvei tunnel revoke-client anytls phone
sudo xvei tunnel disable anytls
```

To route through a local SOCKS5 service without authentication, pass `--socks-port 10808` to `enable`. Use `0` to restore direct routing. `sudo xvei tunnel config trusttunnel default --parameters` prints TOML.

Stopping preserves client profiles. Run `enable` again to use the saved settings.

## Routing { #routing }

### `add-outbound` { #add-outbound }

`xvei add-outbound <warp|tor|LINK> [...] [--tag T]`

Adds an outbound using the built-in `warp` or `tor` option or a server from
a share link. You can pass multiple items at once. `--tag T` names a
single imported link. The built-in tags are `warp_proxy` and `tor_proxy`.
Without a tag, XVEI picks the first available name such as `vless1` or
`socks1`. Custom tags accept 1 to 32 ASCII letters, digits, underscores
or hyphens.

Supported links include `vless://`, `vmess://`, `trojan://`, `ss://`,
`socks://`, `socks5://`, `socks5h://`, `http://` and `https://`.
VLESS, VMess and Trojan can use TCP, WebSocket, gRPC, XHTTP and HTTPUpgrade.
VLESS also supports XDNS with VLESS Encryption. Import rejects
`hysteria2://`, old Shadowsocks ciphers and plugins, VMess with
`alterId > 0` and TLS links with `allowInsecure=1`.

```bash
xvei add-outbound warp tor
xvei add-outbound 'socks5://user:password@proxy.example.com:1080' --tag office
```

### `remove-outbound` { #remove-outbound }

`xvei remove-outbound <warp|tor|tag>` removes an outbound. First remove
any rules and template settings that use it.

```bash
xvei remove-outbound office
```

### `rule` { #rule }

| Syntax | What it does |
|---|---|
| `xvei rule add <outbound> <matcher> [...]` | Adds rules for the given domains, addresses or networks. XVEI sets up `warp` or `tor` if you name it before adding it. |
| `xvei rule remove <outbound> <matcher> [...]` | Removes those matchers from simple rules for the outbound. |
| `xvei rule list [outbound]` | Lists all numbered rules, or the simple matchers for the named outbound. |
| `xvei rule delete <N>` | Deletes the whole rule identified by its number in `xvei rule list`. Numbering starts at 1 and changes after deletion. |

An **outbound** is `direct` (connect directly), `block` (drop the traffic),
`warp`, `tor`, or a custom outbound tag. A **matcher** can be
`domain:example.com`, `full:example.com`, `keyword:example`,
`regexp:...`, `geosite:youtube`, `geoip:de`, an IP address, or a CIDR range.
A bare name such as `example.com` means `domain:example.com`.

```bash
xvei rule add office domain:example.com geoip:de
xvei rule list office
xvei rule remove office geoip:de
xvei rule list
```

### `template` { #template }

`xvei template <russia|iran|china|popular|none> [--exit OUTBOUND] [--tunnel OUTBOUND | --direct | --keep]`

| Template | How to configure it |
|---|---|
| `russia`, `iran`, `china` | Require an `--exit` for sites in the selected country. Choose `block`, `warp`, `tor`, or another proxy tag. |
| `popular` | Popular sites connect directly. All other traffic requires an `--tunnel` proxy. |
| `none` | Removes the template rules and keeps your custom rules. |

For `russia`, `iran`, `china` and `none`, choose what happens to traffic
that matches no earlier rule. `--tunnel` sends it through a proxy,
`--direct` connects directly, and `--keep` retains the previous default
(the default behavior). For a proxy, enter `warp`, `tor` or a custom proxy
tag. Use one of these flags.

```bash
xvei template russia --exit warp --direct
xvei template popular --tunnel office
xvei template none --keep
```

## Website { #website }

### `site` { #site }

`xvei site [list|auth|blank|404|PRESET|proxy [URL|PRESET]]`

| Argument | What it does |
|---|---|
| `list` or no arguments | Shows the current option and the available choices. |
| `auth` | Shows a login prompt. This is the initial default. |
| `blank`, `404` | Shows an “It works” page or returns 404. |
| `nebula`, `critters`, `game2048`, `snake`, `notes` | Serves a bundled website. |
| `proxy URL` | Serves a website at the given HTTP(S) URL through nginx. |
| `proxy PRESET` | Uses a predefined upstream: `example`, `rfc`, `cern`, `gnu`, `iana`. Omit the argument after `proxy` to enter an address interactively. |

```bash
xvei site game2048
xvei site proxy example
```

## Diagnostics, maintenance and updates { #maintenance }

### `status` and `show-config` { #status }

`xvei status` shows connections, services and the active template. If systemd or an installed Docker daemon is unreachable, the report is partial and the command exits with an error.
`xvei show-config [file]` displays JSON/JSON5 with comments. The file
defaults to `/usr/local/etc/xray/config.json`. Output may contain credentials.

```bash
xvei status
xvei show-config /usr/local/etc/xray/config.json
```

### `firewall` { #firewall }

| Command | What it does |
|---|---|
| `xvei firewall [status]` | Shows local firewall status and the ports that XVEI needs. This is the default action. |
| `xvei firewall open` | Adds allow rules for XVEI ports to active ufw or firewalld. |
| `xvei firewall setup` | Opens the UFW editor or offers initial firewalld setup. |
| `xvei firewall edit` | Previews changes to managed UFW rules and per-port TCP/UDP exclusions. |

XVEI and the SSH panel share exclusions in `/etc/xvei-ufw-policy.json`.
An exclusion suppresses suggestions; it does not block the port. Rules without
the XVEI marker stay read-only. UFW must already be active to edit its rules.
For SSH restrictions, first add a source-specific allow and verify a fresh
SSH connection before removing an older managed allow. The editor requires
separate confirmation for SSH changes.

### `xdns` { #xdns }

`xvei xdns [status|update]`. The default `status` checks the container,
its local response and DNS delegation. `update` updates the container if
a compatible stable Xray release is available.

```bash
xvei xdns status
xvei xdns update
```

### VPN egress

AmneziaWG and WireGuard over WSS use direct egress by default. Change the
route using **VPN → VPN egress** or the CLI. This keeps the server endpoint and
client profiles. The VPN container is replaced, which briefly interrupts connections.

```bash
xvei vpn route amneziawg xray --socks-port 10808
xvei vpn route wireguard-wss warp
xvei vpn route amneziawg tor
xvei vpn route amneziawg direct
```

Proxy routes require a running SOCKS5 listener on the server's loopback interface
without authentication. The defaults are Xray on port 10808, WARP on 1080 and Tor
on 9050. DNS address queries use HTTPS through the selected proxy. Other UDP
requires SOCKS5 UDP support and is blocked on Tor. If the proxy is unavailable,
the VPN cannot send traffic out until the proxy recovers or the route is changed.

### `monitor` { #monitor }

`xvei monitor [run|init]`. The default `run` checks configured services,
ports and resource availability, then sends notifications if configured.
Exit code `1` indicates a failed check. `init` creates
`/etc/xvei/monitor.json` if the file is absent.

```bash
xvei monitor init
xvei monitor run
```

For scheduled checks, add `/usr/local/bin/xvei monitor` to root's crontab.
For alerts and automatic recovery, see the [monitor settings](maintenance.md#monitoring).

### `backup` { #backup }

| Command | What it does |
|---|---|
| `xvei backup [list [page]]` | Lists 10 backups per page. Defaults to page 1. |
| `xvei backup create [note]` | Backs up the current config and state with an optional label. It skips a duplicate of the latest backup. |
| `xvei backup show <backup>` | Shows the Xray config in the backup. |
| `xvei backup diff <backup>` | Compares the current Xray config with the backup. |
| `xvei backup restore <backup> [--yes]` | Restores the config and state, saving the current setup first. `--yes` skips the prompt. |
| `xvei backup delete <backup>` | Deletes the selected backup. |
| `xvei backup keep [N]` | Shows or changes the retention count. The default is 20. `0` turns off automatic backups. |

A `<backup>` is a number from the list (`1` is newest) or its exact ID.

```bash
xvei backup create "before changing routes"
xvei backup list 1
xvei backup diff 1
xvei backup restore 1
```

### `check-updates` and `self-update` { #updates }

`xvei update-proxy warp` updates the XVEI-managed WARP container and preserves
its data. `xvei update-proxy tor` updates the installed Tor package from the
distribution's repositories.

`xvei check-updates` lists available updates. Enter skips installation. For multiple updates, enter `all`, `none`, or
component names from the list separated by spaces or commas. Without a terminal,
the command lists the updates. `xvei self-update` updates XVEI itself when
installed through the bootstrap script. For a Git clone, use `git pull`.

### `geo` and `update-geo` { #geo }

| Command | What it does |
|---|---|
| `xvei geo [status]` | Shows the selected source. |
| `xvei geo set <source>` | Selects `default`, `v2fly`, `runetfreedom`, `loyalsoldier` or `iran`. A custom source downloads the files and validates the current config. `default` restores the regular Xray asset lookup. |
| `xvei update-geo` | Refreshes the files from the selected source. For `default`, it installs XTLS GeoIP Full and GeoSite Expanded. |

```bash
xvei geo set v2fly
xvei geo status
xvei update-geo
```

### `remove` { #remove }

`xvei remove [--all [--packages]] [--yes]`. `xvei uninstall` is an alias.

| Argument | What it does |
|---|---|
| No flags | Removes XVEI and its backups. Configured services keep running. |
| `--all` | Requires a readable XVEI state file. Also removes services and configuration managed by XVEI. If XVEI adopted an existing Xray installation, Xray itself stays. |
| `--packages` | With `--all`, also removes eligible packages installed by XVEI. |
| `--yes`, `-y` | Skips confirmation. This flag is required without a terminal. |

```bash
xvei remove
xvei remove --all
xvei uninstall --all --packages --yes
```

These are alternative uninstall commands. Choose one.
