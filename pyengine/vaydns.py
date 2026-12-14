"""VayDNS and DNSTT-compatible tunnels with the existing SSH server as backend."""
from __future__ import annotations

import ipaddress
import json
import re
import socket
from subprocess import CalledProcessError

import util
import xdns

KIND = "vaydns"
SERVICE = "xvei-vaydns.service"
DIRECTORY = "/var/lib/xvei/vaydns"


def _listen(public_ip: str) -> str:
    try:
        rows = json.loads(util.run(["ip", "-j", "-4", "addr", "show", "up", "scope", "global"]).stdout)
    except (OSError, ValueError, CalledProcessError) as exc:
        raise ValueError("could not detect interface IPv4 addresses; pass --listen") from exc
    addresses = {addr["local"] for row in rows for addr in row["addr_info"]}
    if public_ip in addresses:
        return public_ip
    if len(addresses) == 1:
        return addresses.pop()
    raise ValueError("could not select a single interface IPv4; run ip -4 -br addr and pass --listen")


def configure(rec: dict, data: dict, opts: dict) -> None:
    try:
        xdns.configure_delegation(rec, data, opts, _listen, ns_label="ns1")
    except ValueError as exc:
        util.die(str(exc))
    mode = opts.get("dns_mode") or ("dnstt" if opts.get("tunnel_domain") else util.choose("DNS tunnel protocol", [
        ("dnstt", "DNSTT compatible"), ("vaydns", "VayDNS"),
    ], "dnstt"))
    ssh_port = util.port("Local SSH server port", 22, opts.get("ssh_port", 22))
    if mode not in ("dnstt", "vaydns"):
        util.die("select dnstt or vaydns")
    try:
        with socket.create_connection(("127.0.0.1", ssh_port), timeout=2) as backend:
            if not backend.makefile("rb").readline(256).startswith(b"SSH-"):
                raise ValueError("no SSH banner")
    except (OSError, ValueError):
        util.die(f"no SSH server responded at 127.0.0.1:{ssh_port}; check its local listener or use --ssh-port")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
            listener.bind((rec["listen"], xdns.PORT))
    except OSError as exc:
        util.die(f"cannot bind {rec['listen']}:53/udp: {exc}")
    rec.update(dns_mode=mode, ssh_port=ssh_port, mode="native")


def set_backend(rec: dict, mode: str, port: int | None) -> None:
    port = port if port is not None else (10808 if mode == "socks" else 22)
    if not 1 <= port <= 65535:
        raise ValueError("use a backend port from 1 to 65535")
    if mode == "socks":
        from tunnels import check_socks
        check_socks(port, authenticated=True)
    else:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as backend, backend.makefile("rb") as banner:
                if not banner.readline(256).startswith(b"SSH-"):
                    raise ValueError("invalid SSH banner")
        except (OSError, ValueError) as exc:
            raise ValueError(f"no SSH server responded at 127.0.0.1:{port}; check its listener: {exc}") from exc
    rec.update(backend=mode, backend_port=port)


def unit(rec: dict) -> str:
    listen = str(ipaddress.IPv4Address(rec["listen"]))
    domain = xdns._domain(rec["domain"])
    ssh_port = int(rec.get("backend_port", rec.get("ssh_port", 22)))
    if not 1 <= ssh_port <= 65535 or rec["dns_mode"] not in ("dnstt", "vaydns"):
        raise ValueError("invalid VayDNS state")
    compat = " -dnstt-compat" if rec["dns_mode"] == "dnstt" else ""
    return f"""# Managed by XVEI
[Unit]
Description=XVEI VayDNS / DNSTT tunnel
After=network-online.target
Wants=network-online.target

[Service]
DynamicUser=yes
LoadCredential=server.key:{DIRECTORY}/server.key
ExecStart=/usr/local/libexec/xvei-vaydns/vaydns-server -udp {listen}:53{compat} -privkey-file ${{CREDENTIALS_DIRECTORY}}/server.key -domain {domain} -upstream 127.0.0.1:{ssh_port}
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
RestrictAddressFamilies=AF_INET AF_INET6
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
"""


def public_key() -> str:
    with open(f"{DIRECTORY}/server.pub", encoding="ascii") as fh:
        key = fh.read().strip()
    if not re.fullmatch(r"[a-fA-F0-9]{64}", key):
        raise ValueError("invalid VayDNS public key")
    return key


def listener(rec: dict) -> tuple[bool, str]:
    address = rec["listen"] if rec["listen"] != "0.0.0.0" else "127.0.0.1"
    reply = xdns._dig(f"@{address}", "+norecurse", "x." + rec["domain"], "TXT")
    ok = bool(re.search(r";; flags: [^;]*\baa\b", reply))
    return ok, f"{address}:53/udp " + ("responds authoritatively" if ok else "has no VayDNS response")
