# Inbounds

An inbound is a way for clients to connect to the server. You can run several
at once.

## Which one to choose

| type | domain | status | in short |
|---|---|---|---|
| `vless-xhttp-reality` | no | ✅ recommended | uses a big site's name (`www.microsoft.com` by default); traffic looks like ordinary web requests |
| `vless-tls` | yes | ✅ recommended | VLESS with Vision on port 443; a browser sees your [website](site.md) |
| `vless-xhttp-tls` | yes | ✅ recommended | like `vless-tls`, web-request-shaped traffic; works through a CDN |
| `vless-ws` | yes | 🟡 situational | WebSocket; for CDNs that only pass WebSocket |
| `hysteria2` | optional | 🟡 situational | fast on poor connections; some networks slow down or block UDP |
| `naive` | yes | 🟡 situational | [NaïveProxy](#naiveproxy) over HTTPS and HTTP/2 |
| `vless-xdns` | delegated subdomain | ⚠️ experimental | [DNS tunnel](#xdns) using a dedicated Xray instance |
| `trojan-tcp`, `trojan-ws` | yes | 🟠 legacy | deprecated in Xray; only for clients without VLESS |
| `vmess-ws` | yes | 🟠 legacy | deprecated in Xray; the server clock must be accurate (±120 s) |
| `shadowsocks` | no | 🔴 basic | simple and light; fewer features |
| `turnable` | no | ⚠️ experimental | through a third-party service; unstable and **shows the server IP to that service** — [read first](turnable.md) |

A good setup: `vless-xhttp-reality` plus `vless-tls`, with `hysteria2` as a fast
extra where UDP works. The status is as of 2026 and differs between countries
and providers.

## How they share port 443

`vless-tls` holds TCP port 443. `vless-ws`, `vless-xhttp-tls`, `trojan-*` and
`vmess-ws` work behind it, so they need it first (the wizard adds it
automatically). Each gets a random secret path; anything else that reaches the
port, such as a browser, gets the website.
[How it works](architecture.md#one-port-443-for-many-inbounds)

`hysteria2`, `turnable` and `naive` run as separate services. Xray routing
rules apply when their routing mode is set to `xray`.

## Add or remove

```bash
xvei add-inbound vless-xhttp-reality --dest www.samsung.com
xvei add-inbound shadowsocks --port 5465
xvei remove-inbound ss
```

Or in the menu: `xvei` → `1) Inbounds`.

## NaïveProxy { #naiveproxy }

Use a Linux amd64 server, a domain pointing to it, and an open `80/tcp` for
Let's Encrypt issuance and renewal. Select **NaiveProxy** in the install
wizard or the **Inbounds** menu. The installer asks for a domain if needed and
suggests `443/tcp`, or a port starting at `8443/tcp` if Xray already uses
`443/tcp`. You can also set a port manually.

```bash
xvei add-inbound naive --port 8443
xvei links naive
xvei qr naive
xvei client-config naive
```

Import the `naive+https://` share link into a compatible app. The last command
prints JSON for the [official NaïveProxy client](https://github.com/klzgrad/naiveproxy/releases/latest), which opens a SOCKS5 proxy on `127.0.0.1:1080`.
Browser requests to the NaïveProxy address show the [xvei site](site.md).
Update the Caddy server via `xvei check-updates`. View its logs with
`journalctl -u xvei-naive -n 50`.

## VLESS XDNS { #xdns }

XDNS carries traffic through a recursive DNS resolver. It requires a public
IPv4, inbound UDP port 53 and a delegated subdomain. For example, add
`xdns-ns.example.com A <server IPv4>` and
`t.example.com NS xdns-ns.example.com` at the parent DNS provider. In
Cloudflare, set the A record to **DNS only**.

```bash
xvei add-inbound vless-xdns --tunnel-domain t.example.com --public-ip <IPv4>
xvei xdns status
xvei links xdns
xvei qr xdns
xvei client-config xdns > xdns-client.json
```

The install wizard and **Inbounds** menu also offer XDNS. The client profile
defaults to Yandex DNS at `77.88.8.8` and `77.88.8.1`. Repeat
`--resolver <IPv4>` to set your own list. Use `--nameserver` if your NS
record names another host. Behind NAT, select the local address with
`--listen <IPv4>` and forward UDP port 53 to it.

XVEI runs the `xvei-xdns` container with its own Xray and direct egress.
Startup requires an official stable release containing
[ded8443](https://github.com/XTLS/Xray-core/commit/ded8443). If XVEI
cannot confirm compatibility, it saves the settings. Run `xvei apply`
when a compatible release is available. Update with `xvei xdns update`
or `xvei check-updates`. View logs with `docker logs xvei-xdns`.
Docker publishes the port through its own firewall rules, so also check
inbound UDP 53 in your hosting provider's firewall.

Import the share link into [Throne](https://throneproj.github.io/advanced/dns_tunnels/#xdns),
or use the JSON with a compatible Xray client. Treat both as credentials.
`xvei xdns status` checks the container, local XDNS response and DNS
delegation. Verify end-to-end access through the resolver from your
client network. Speed and availability depend on that resolver.

## Standalone mode

Hysteria 2, NaïveProxy and Turnable support routing through Xray or running
standalone. Select the mode in the wizard or the **Inbounds** menu. A new
installation can omit Xray when every selected service runs standalone.

```bash
xvei add-inbound hysteria2 --mode native
xvei inbound-mode hy2 xray
```

Standalone Hysteria 2 and NaïveProxy connect directly from the server.
For standalone Turnable, `xvei links turnable` shows the client command and
its local SOCKS5 address. The Turnable SOCKS5 backend supports TCP CONNECT.
Xray routing rules apply to services in `xray` mode.
