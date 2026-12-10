# AmneziaWG and WireGuard over WSS

Select either VPN in `xvei install` or in the **VPN** menu. Each runs in a
separate container and sends traffic out through the VPS over IPv4. A local
Docker Engine with BuildKit and access to `/dev/net/tun` are required. The server
images target x86-64 and ARM64 Linux.

```bash
xvei vpn enable amneziawg --host vpn.example.com --port 51820
xvei vpn enable wireguard-wss --host vpn.example.com --port 8443
```

AmneziaWG can use an IPv4 address as its endpoint. WireGuard over WSS needs
a DNS `A` record and a valid Certbot certificate in `/etc/letsencrypt/live/<domain>/`.
XVEI reuses the certificate or obtains one from Let's Encrypt when `80/tcp` is free.
When that port is in use, obtain the certificate via the current web server or DNS.
`wstunnel` picks up renewed certificates from the same directory.

Both modes can run together. The default ports are `51820/udp` and `8443/tcp`.
XVEI checks ports by protocol. To move one VPN and keep its clients, run
`xvei vpn port <mode> <port>` and export updated client profiles. Allow the chosen
ports in your hosting provider's firewall. Docker-published ports may bypass the
host's `ufw` rules.

## Clients and links

Enabling a mode creates `client1`. Replace `amneziawg` with `wireguard-wss` in
the following commands to manage the other mode.

```bash
xvei vpn list amneziawg
xvei vpn add-client amneziawg phone
xvei vpn link amneziawg phone
xvei vpn config amneziawg phone > phone.conf
xvei vpn revoke-client amneziawg phone
```

The `vpn://` link, QR code and `.conf` file contain credentials. Share them
only with the intended device owner. `xvei vpn disable <mode>` stops that VPN
and removes its profiles. `xvei remove --all` removes both modes.

## AmneziaWG 3.1

Import the `vpn://` link or scan the code from `xvei qr amneziawg phone` in an
AmneziaVPN release that supports 3.1. Import `.conf` into a native AmneziaWG app
on Android, iOS, Windows or macOS, or use `awg-quick` on Linux. Routers require
explicit support for AmneziaWG 3.1.
[Native apps](https://docs.amnezia.org/documentation/amnezia-wg/#native-amneziawg-clients)
· [OpenWrt setup](https://docs.amnezia.org/documentation/instructions/openwrt-os-awg/)

## WireGuard WSS

1. Export the profile with `xvei vpn config wireguard-wss <name>`.
2. On the client device, run the command printed by `xvei vpn command wireguard-wss`.
3. Import the profile into WireGuard and start it. For a full tunnel, keep a
   route to the WSS server's public IP via the regular gateway so the WebSocket
   connection stays outside WireGuard.

The `wss://` link is the transport address. The launch command includes the
WSS path. Each client's WireGuard key comes from its own `.conf` and can be
revoked separately. `wstunnel` is available on Linux, Windows and macOS. On
Android it runs in Termux, which can be excluded from WireGuard's tunnel.
For iOS, use AmneziaWG. Router support depends on `wstunnel` availability.
[wstunnel releases](https://github.com/erebe/wstunnel/releases/latest)
· [Client setup and routing](https://community.hetzner.com/tutorials/obfuscating-wireguard-using-wstunnel/)
