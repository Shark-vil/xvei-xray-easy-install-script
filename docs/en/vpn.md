# AmneziaWG, WireGuard and WireGuard over WSS

Requires Docker with BuildKit, `/dev/net/tun`, and Linux x86_64 or arm64. Modes can run together. Allow their ports in the hosting firewall. Host `ufw` rules may not apply to Docker-published ports.

```bash
xvei vpn enable amneziawg --host vpn.example.org --port 51820
xvei vpn enable wireguard --host vpn.example.org --port 51821
xvei vpn enable wireguard-wss --host vpn.example.org --port 8443
```

| Mode | Port | Client requirements |
|---|---|---|
| AmneziaWG | `51820/udp` | AmneziaWG 3.1 and a `.conf` or the link from `xvei vpn link amneziawg client1` |
| WireGuard | `51821/udp` | WireGuard and a `.conf` |
| WireGuard over WSS | `8443/tcp` | WireGuard, a `.conf`, and the command from `xvei vpn command wireguard-wss` |

## WireGuard WSS

WSS requires a domain with an A record pointing to the VPS and a trusted certificate. Allow `80/tcp` for certificate issuance through XVEI. For a full tunnel, keep the route to the WSS server's public IP on the regular gateway.

## Client configuration

```bash
xvei vpn config wireguard client1 > client1.conf
xvei vpn add-client wireguard phone
xvei vpn revoke-client wireguard phone
```

Enabling a mode creates `client1`. Treat configs and links as credentials. `xvei vpn disable <mode>` removes that mode's profiles.
