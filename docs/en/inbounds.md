# Connection types

For AnyTLS, TrustTunnel, ShadowTLS v3, and TUIC, see [`xvei tunnel`](commands.md#tunnel).

XVEI sets up the server on a Linux VPS. Install a [client app](clients.md)
that supports the chosen protocol on your phone or computer. One VPS can
serve several connection types.

[All add-inbound arguments](commands.md#add-inbound)

## Choose a connection { #choose }

| XVEI type | What you need | Default port | Tag |
|---|---|---|---|
| [`vless-tcp-reality`](#vless-tcp-reality) | Public IP | `443/tcp` or `8443/tcp` | `vless_vision` |
| [`vless-xhttp-reality`](#vless-xhttp-reality) | Public IP | `443/tcp` or `8443/tcp` | `vless_reality` |
| [`vless-tls`](#vless-tls) | Domain and certificate | `443/tcp` | `vless_tls` |
| [`vless-xhttp-tls`](#vless-xhttp-tls) | Domain and certificate | `443/tcp` | `vless_xhttp` |
| [`vless-ws`](#vless-ws) | Domain; TLS dependency created automatically | Shared `443/tcp` | `vless_ws` |
| [`trojan-tcp`](#trojan-tcp) | Domain; TLS dependency created automatically | Shared `443/tcp` | `trojan` |
| [`trojan-ws`](#trojan-ws) | Domain; TLS dependency created automatically | Shared `443/tcp` | `trojan_ws` |
| [`vmess-ws`](#vmess-ws) | Domain; TLS dependency created automatically | Shared `443/tcp` | `vmess_ws` |
| [`shadowsocks`](#shadowsocks) | Public IP | `5465/tcp` and `5465/udp` | `ss` |
| [`hysteria2`](#hysteria2) | Public IP, optional domain | `443/udp` | `hy2` |
| [`naive`](#naiveproxy) | Linux amd64, domain and trusted certificate | `443/tcp` or a free TCP port from `8443` | `naive` |
| [`turnable`](turnable.md) | Public call link | `56000/udp` | `turnable` |
| [`vless-xdns`](#xdns) | Public IPv4 and delegated subdomain | `53/udp` | `xdns` |
| [`vaydns`](#vaydns) | Public IPv4, delegated subdomain, local SSH | `53/udp` | `vaydns` |
| [`socks-local`](#authenticated-proxies) | Local access or SSH forwarding | TCP from `1080`, loopback | `socks_local` |
| [`https-proxy`](#authenticated-proxies) | Domain and trusted certificate | TCP from `8443` | `https_proxy` |
| [`masque`](#authenticated-proxies) | Domain, trusted certificate, compatible Xray | TCP from `8443` | `masque` |

For a first connection without a domain, start with **VLESS XHTTP + REALITY**.
If you have a domain and want a [website](site.md) on it, start with **VLESS TLS**.
Use Trojan or VMess if your client requires it.

## Before you start

1. On a new VPS, run the [setup wizard](getting-started.md). Use **Connections & clients** or the commands below as root.
2. For regular TLS connections, create an A record pointing your domain to
   the VPS public IPv4. Allow `80/tcp` for Let's Encrypt issuance and
   renewal. If you use a DNS provider with proxying (such as Cloudflare),
   leave the record in **DNS only** mode for the first setup.
3. Allow the chosen port in the VPS firewall and hosting control panel.
   `443/tcp` and `443/udp` can run side by side. Give two services on the
   same protocol and address different ports. Entries marked “shared” use
   the `vless-tls` port.

When entering a WebSocket profile on the shared port by hand, set ALPN
to `http/1.1`. XVEI includes it in the share link.

The examples use the default tags. If you set a custom `--tag`, use it
with `xvei links`, `xvei qr` and `xvei remove-inbound`. Treat links,
QR codes and client configs as credentials.

## DNSTT / VayDNS { #vaydns }

Requires a local SSH server, Linux x86_64 or arm64, systemd 247+, and free UDP port 53. Use the [A and NS records](#xdns) below.

```bash
xvei add-inbound vaydns --tunnel-domain dns.example.org --nameserver ns1.example.org --public-ip "$VPS_IPV4"
xvei vaydns profile
xvei vaydns status
```

Use the mode and public key from `profile`, select the SSH backend, and enter your SSH credentials. Defaults are DNSTT and local SSH port 22. Set `--dns-mode vaydns`, `--ssh-port`, or `--listen` if needed. [Client options](https://throneproj.github.io/advanced/dns_tunnels/)

## SOCKS5, HTTPS and MASQUE { #authenticated-proxies }

```bash
xvei add-inbound socks-local
xvei links socks_local
xvei add-inbound https-proxy --domain proxy.example.org
xvei links https_proxy
xvei add-inbound masque --domain proxy.example.org
xvei client-config masque > masque.json
```

SOCKS5 listens only on VPS loopback. HTTPS and MASQUE require a domain and trusted certificate. MASQUE uses CONNECT-IP over HTTP/2 and requires Xray 26.10.31 or later. Set `--port` to choose a specific TCP port.

## VLESS

### VLESS TCP + REALITY + Vision { #vless-tcp-reality }

Choose a reachable HTTPS site supporting TLS 1.3 and HTTP/2. Replace
`site.example.org` with that site's DNS name. Clients see the VPS address.
The [REALITY target](https://xtls.github.io/en/config/transports/reality.html)
supplies the SNI. XVEI generates the UUID, X25519 keys and Short ID.

```bash
xvei add-inbound vless-tcp-reality --port 443 --dest site.example.org
xvei client link vless_vision vless_vision
```

The initial user has the inbound tag as its name. Import the link with
`type=tcp`, `security=reality` and `flow=xtls-rprx-vision`.

### VLESS XHTTP + REALITY { #vless-xhttp-reality }

Run this on the VPS. If `443/tcp` is in use, pass `--port 8443` or choose
another free TCP port.

```bash
xvei add-inbound vless-xhttp-reality --port 443 --dest www.microsoft.com
xvei links vless_reality
```

`--dest` sets the HTTPS host for REALITY. XVEI generates the keys, Short ID
and XHTTP path. Import the `vless://` link into a client that supports both
**XHTTP and REALITY**, or scan `xvei qr vless_reality`.

### VLESS TLS (Vision) { #vless-tls }

Set up the domain and ports, then add the connection. If XVEI has no domain
configured, it asks for one and for a Let's Encrypt email address.

```bash
xvei add-inbound vless-tls
xvei links vless_tls
```

Import the `vless://` link into a client that supports Vision. A regular
HTTPS request to the domain opens the [XVEI website](site.md). This inbound
also serves the connections that share `443/tcp`.

### VLESS XHTTP + TLS { #vless-xhttp-tls }

Prepare the domain and certificate as for [VLESS TLS](#vless-tls).
The wizard adds `vless-tls` automatically. From the CLI, XHTTP can listen
on a free `443/tcp` itself or share the existing `vless-tls` port.

```bash
xvei add-inbound vless-xhttp-tls
xvei links vless_xhttp
```

Import the `vless://` link into a client that supports XHTTP. The link
includes the domain and path. If you plan to use a CDN, first check the
direct connection, then verify XHTTP support with your CDN.

### VLESS WebSocket + TLS { #vless-ws }

Xray 26.11.9 reports WebSocket as deprecated. For new connections, check whether your client supports [XHTTP](#vless-xhttp-tls).

XVEI creates [VLESS TLS](#vless-tls) if needed. Add WebSocket on the same
domain and port.

```bash
xvei add-inbound vless-ws
xvei links vless_ws
```

Import the `vless://` link with WebSocket and TLS. For manual setup,
copy the complete WebSocket path from the link.

## Trojan and VMess

XVEI creates [VLESS TLS](#vless-tls) for all three types if needed. The install wizard adds
it automatically. Each option shares its domain, certificate and `443/tcp`.

### Trojan TCP { #trojan-tcp }

```bash
xvei add-inbound trojan-tcp
xvei links trojan
```

Import the `trojan://` link. For manual setup, enable TLS and set ALPN to
`http/1.1`. XVEI includes this value in the link.

### Trojan WebSocket { #trojan-ws }

```bash
xvei add-inbound trojan-ws
xvei links trojan_ws
```

Import the `trojan://` link into a client that supports Trojan over
WebSocket. For manual setup, use the password, domain and path from the
link and enable TLS.

### VMess WebSocket { #vmess-ws }

```bash
xvei add-inbound vmess-ws
xvei links vmess_ws
```

Import the `vmess://` link into a client that supports VMess AEAD,
WebSocket and TLS. Check that the server and client clocks are synchronized.
On the VPS, you can enable synchronization with `timedatectl set-ntp true`.

## Shadowsocks { #shadowsocks }

Choose a port and allow both TCP and UDP on it. This connection works
without a domain or TLS certificate.

```bash
xvei add-inbound shadowsocks --port 5465 --method 2022-blake3-aes-128-gcm
xvei links ss
```

Import the `ss://` link into a client that supports the chosen cipher.
For a client with only classic AEAD support, choose `aes-256-gcm`.
Omit `--method` to see the list of ciphers.

## Hysteria 2 { #hysteria2 }

Allow `443/udp` or choose another UDP port. For a trusted certificate,
configure a domain with an A record pointing to the VPS and allow `80/tcp`.
Without a domain XVEI creates a self-signed certificate. The client link
includes `insecure=1`, which turns off its certificate verification.

```bash
xvei add-inbound hysteria2 --port 443 --mode native
xvei links hy2
```

The example runs Hysteria 2 as a standalone service. Use `--mode xray` to
apply your Xray routing rules. Import the `hysteria2://` link into a compatible
app, or use the [Hysteria 2 client](https://v2.hysteria.network/docs/getting-started/Client/).
Leave `--up-mbps` and `--down-mbps` unset unless you want to configure
bandwidth manually.

For the command line client, create `hysteria-client.yaml` on your device.
Paste the complete link from `xvei links hy2` into `server`:

```yaml
server: "hysteria2://..."
socks5:
  listen: 127.0.0.1:1080
```

Run `hysteria client -c hysteria-client.yaml` and set your app's SOCKS5
proxy to `127.0.0.1:1080`.

## NaïveProxy { #naiveproxy }

`xvei links` reads the NaïveProxy domain, port and credentials and the Hysteria 2 port and password from installed files in the generated format. These overrides leave the shared domain unchanged. Check the certificate and firewall after editing. If `xvei apply` cannot reconcile other edits, back up the file and restore the generated format.

Use a **Linux amd64** VPS, a domain and a trusted certificate. Allow
`80/tcp` and the public NaïveProxy port. If Xray uses `443/tcp`, pick a
free port such as `8443/tcp`.

```bash
xvei add-inbound naive --port 8443 --mode native
xvei links naive
xvei qr naive
```

Import the `naive+https://` link into a compatible client. For the
[official NaïveProxy client](https://github.com/klzgrad/naiveproxy/releases/latest),
save the JSON on the VPS, copy it to your device and run
`naive naive-client.json` there. It opens SOCKS5 on `127.0.0.1:1080`.

```bash
umask 077
xvei client-config naive > naive-client.json
```

A regular HTTPS request to the NaïveProxy address and port shows the
[XVEI website](site.md). Choose `--mode xray` to use Xray routing.
Update Caddy with `xvei check-updates` and read its logs with
`journalctl -u xvei-naive -n 50`.

## Turnable { #turnable }

Allow `56000/udp` on the VPS and prepare a public call link. Install
Turnable on the client device. The remaining steps depend on the routing
mode. [Turnable setup](turnable.md)

## VLESS XDNS { #xdns }

DNS tunneling requires UDP port 53 on the VPS and in the hosting firewall. For `dns.example.org`, add these records in the `example.org` zone:

| Type | Name | Value |
|---|---|---|
| A | `ns1` | VPS public IPv4 (DNS only) |
| NS | `dns` | `ns1.example.org` |

```bash
xvei add-inbound vless-xdns --tunnel-domain dns.example.org --nameserver ns1.example.org --public-ip "$VPS_IPV4"
xvei xdns status
xvei links xdns
```

In these examples, `$VPS_IPV4` is the server's public IPv4. Behind NAT, pass the interface IPv4 with `--listen` and forward UDP 53 to it. XVEI allows one DNS tunnel per server. XDNS requires an official Xray release with [fix ded8443](https://github.com/XTLS/Xray-core/commit/ded8443).

## Routing modes and removal { #service-modes }

For Hysteria 2, NaïveProxy and Turnable, `xray` applies the main Xray
routing rules. With `native`, the service connects directly from the VPS.
If you select only standalone services, XVEI can run without the main
Xray service.

```bash
xvei inbound-mode hy2 xray
xvei inbound-mode hy2 native
xvei remove-inbound hy2
```

In the menu, use **Connections & clients** → **Proxy and DNS** → **Change service routing mode** or
**Remove inbound**. XVEI may ask you to remove related routing rules first.
Before removing `vless-tls`, remove the connections that share its port.
