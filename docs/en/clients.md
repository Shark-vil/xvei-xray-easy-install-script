# Clients

Manage individual VLESS, VMess and Trojan users with `xvei client list <tag>`,
`xvei client add <tag> <name>` and `xvei client remove <tag> <name>`.
Adding a user generates a separate UUID or password and applies the configuration.
Remove routing rules referencing a user before revoking that user. Export links
with `xvei links <tag>`. These commands leave the single external-service
credentials unchanged; VPN uses `xvei vpn add-client` and `xvei vpn revoke-client`.

For standalone AmneziaWG 3.1 and WireGuard over WSS, see [VPN client setup](vpn.md).

Install the client on your phone or computer. Match the app to the
[connection configured on your server](inbounds.md).

| Connection | What to install | What to import |
|---|---|---|
| VLESS, Trojan, VMess or Shadowsocks | [v2rayNG for Android](https://github.com/2dust/v2rayNG/releases/latest) or [Throne](https://throneproj.github.io/get_started/). Check transport (XHTTP, WebSocket, Vision) and cipher support | Share link or QR code |
| Hysteria 2 | An app that supports Hysteria 2 or the [Hysteria 2 client](https://v2.hysteria.network/docs/getting-started/Client/) | `hysteria2://` or CLI settings |
| NaïveProxy | A compatible app or the [NaïveProxy client](https://github.com/klzgrad/naiveproxy/releases/latest) | `naive+https://` or [JSON](inbounds.md#naiveproxy) |
| Turnable | The [Turnable client](https://github.com/TheAirBlow/Turnable/releases/latest), plus an app with SOCKS5 or VLESS as required by the mode | [Launch command and settings for your mode](turnable.md) |
| XDNS | [Throne](https://throneproj.github.io/advanced/dns_tunnels/#xdns) or a compatible Xray CLI | `vless://` with XDNS or [JSON](inbounds.md#xdns) |

Download clients from their official pages. Treat share links, QR codes
and JSON files as server credentials.

## Import a profile

1. On the VPS, get the share link with `xvei links <tag>` or the QR code
   with `xvei qr <tag>`. If an inbound has several users, pass the user
   name or number as the second argument to `xvei qr`.
2. On the client, import from the clipboard or scan the QR code. If your app
   needs a file, run `xvei client-config <tag>` on the VPS. For Hysteria 2
   and Turnable, follow the separate instructions in the table.
3. Select the profile and start the connection. If the client runs a local
   proxy, set that address in your browser or other app.

In the XVEI menu, use **Links and QR codes**.

## Direct access to local sites

Your client device can open selected sites directly, such as banks or
government services. For regular Xray profiles, `xvei client-config`
includes client routing for the selected template. If you import only a
share link, add the rules in the app. An example for Russia:

- IP: `geoip:private`, `geoip:ru`
- Domains: `geosite:private`, `geosite:category-ru`, `geosite:category-gov-ru`

Available lists depend on the client's geodata. In an exported XDNS
profile, all traffic sent to its local proxies goes through XDNS.
