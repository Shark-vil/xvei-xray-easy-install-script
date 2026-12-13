# Installation pipeline review

Reviewed on 13 December 2026. This records implementation checks, not extra
installation steps. Select a protocol, enter its settings and confirm setup
in the menu or SSH panel.

| Module | Upstream pipeline and XVEI implementation | Validation / limit |
|---|---|---|
| Xray: VLESS, Trojan, VMess, Shadowsocks | [XTLS installer](https://github.com/XTLS/Xray-install) → config → `xray -test` → systemd | Missing shared TLS fallback dependencies are created automatically; REALITY keys are generated locally. |
| Hysteria 2 | [Official installer](https://hysteria.network/docs/getting-started/Server-Installation-Script/) → YAML → certificate → systemd | Separate process; local SOCKS5 for Xray routing or direct native egress. |
| NaïveProxy | [Server setup](https://github.com/klzgrad/naiveproxy#server-setup) → SHA-256-verified Caddy server release → Caddyfile → trusted certificate → systemd | Real Caddy `v2.11.7-naive2` validated both routing modes. Domain/email are part of the setup form. Upstream server archive requires Linux amd64. |
| Website / certificates | [nginx listen](https://nginx.org/en/docs/http/ngx_http_core_module.html#listen), Certbot standalone → loopback nginx → Xray/Caddy | Real nginx validated coexistence with existing default vhosts. Failed validation or restart restores the previous vhost. |
| Turnable | [Server setup](https://github.com/TheAirBlow/Turnable/blob/main/docs/server/SETUP.md) → verified release → provider/route JSON → systemd → client link | Requires a public call ID. Config generation tested; no live VK call made. |
| XDNS | [Xray FinalMask](https://xtls.github.io/en/config/transports/finalmask.html) → separate version-checked Xray container → UDP 53 → DNS checks | A/NS delegation requires access to the DNS provider, which XVEI does not have. |
| AmneziaWG | [AmneziaWG-Go](https://docs.amnezia.org/documentation/instructions/install-amneziawg-go/) → Docker → pinned awg-go/tools → config/NAT → container → client profile | Docker is prepared automatically. Profiles and routing are tested; no external VPN client connected. |
| WireGuard over WSS | [wstunnel](https://github.com/erebe/wstunnel) → Docker → WireGuard/wstunnel → certificate → container → client config/command | Certificate issuance frees nginx's port 80 temporarily and restores nginx on failure. The client also needs wstunnel. |
| WARP | [warp-docker](https://github.com/cmj2002/warp-docker) → Docker image → loopback SOCKS5 → Xray outbound | Container privileges, sysctls and volume follow the image's setup. No live WARP deployment performed in this review. |
| Tor | [Tor installation](https://support.torproject.org/little-t-tor/getting-started/installing/) → package → systemd → loopback SOCKS5 → Xray outbound | XVEI uses OS repositories. Upstream recommends its own repository and warns against Ubuntu universe; automatic Tor repository setup remains unimplemented. |

The panel passes `--domain` and `--email` with `add-inbound`. Its firewall
checkbox authorizes additive allow rules in an active firewall through
`XVEI_OPEN_FIREWALL=1`, respecting port exclusions. SSH changes still require
separate confirmation. Hosting firewalls and DNS zones are external systems.

Validation covers Python tests, nginx rollback and VPN certificate shell tests,
real nginx/Caddy config validation, panel tests and an Electron UI check using
a simulated SSH profile. Real Let's Encrypt issuance and VPN client traffic
were not tested.
