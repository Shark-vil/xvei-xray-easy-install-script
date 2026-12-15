"""Server settings and client exports for vk-turn-proxy."""
from __future__ import annotations

import base64
import json
import re
import shlex
import socket
from pathlib import Path

import rawlinks
import reality
import util

MODES = ("vless", "wireguard")
KINDS = tuple(f"vk-turn-{mode}" for mode in MODES)
DIRECTORY = Path("/var/lib/xvei/vk-turn-proxy")
CALL = re.compile(r"https://(?:vk\.com|vk\.ru)/call/join/([A-Za-z0-9_-]{4,256})/?(?:\?[^\s#]*)?(?:#[^\s]*)?")


def call_id(value: str) -> str:
    match = CALL.fullmatch(value.strip()) if value else None
    if not match:
        raise ValueError("enter a VK call link such as https://vk.com/call/join/example")
    return match[1]


def free_port(host: str, transport: str, start: int, occupied: set[str], requested=None) -> int:
    ports = (util.port("Port", start, requested),) if requested is not None else range(start, 65536)
    for port in ports:
        if f"{port}/{transport}" not in occupied:
            sock_type = socket.SOCK_DGRAM if transport == "udp" else socket.SOCK_STREAM
            with socket.socket(socket.AF_INET, sock_type) as listener:
                try:
                    listener.bind((host, port))
                    return port
                except OSError:
                    pass
        if requested is not None:
            raise ValueError(f"{host}:{port}/{transport} is unavailable; choose another port")
    raise ValueError(f"no free {transport.upper()} port on {host}; free a port and retry")


def keypair() -> tuple[str, str]:
    private, public = reality.gen_keypair()
    return tuple(base64.b64encode(base64.urlsafe_b64decode(key + "=")).decode()
                 for key in (private, public))


def configure(rec: dict, occupied: set[str], port, call: str) -> None:
    rec["call_id"] = call_id(call)
    rec["port"] = free_port("0.0.0.0", "udp", 56000, occupied, port)
    occupied.add(f"{rec['port']}/udp")
    transport = "tcp" if rec["type"] == KINDS[0] else "udp"
    backend_ports = {f"{entry.split('/')[0]}/{transport}" for entry in occupied}
    rec["local_port"] = free_port("127.0.0.1", transport, 10910, backend_ports)
    if rec["type"] == KINDS[1]:
        rec["private_key"], rec["public_key"] = keypair()
        rec["peer_private"], rec["peer_public"] = keypair()


def wireguard_inbound(rec: dict, _data: dict) -> dict:
    return {
        "tag": rec["tag"], "listen": "127.0.0.1", "port": rec["local_port"], "protocol": "wireguard",
        "settings": {"secretKey": rec["private_key"], "mtu": 1280,
                     "peers": [{"publicKey": rec["peer_public"], "allowedIPs": ["10.77.0.2/32"]}]},
    }


def active_call(kind: str, rec: dict) -> str:
    path = DIRECTORY / f"{kind}.call"
    if path.is_file():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("uuid") == rec["uuid"]:
            return saved["call_id"]
    return rec["call_id"]


def update_call(kind: str, rec: dict, call: str) -> None:
    DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
    util.write_json(str(DIRECTORY / f"{kind}.call"),
                    {"uuid": rec["uuid"], "call_id": call}, mode=0o600)


def files(kind: str, rec: dict, inbound: dict, data: dict, call: str) -> dict[str, str]:
    vless = kind == KINDS[0]
    local_port, socks_port = (9000, 10808) if vless else (9001, 10809)
    host = rawlinks.host_for(data, by_ip=True)
    if host == "SERVER_IP":
        raise ValueError("set the public server address with xvei set-meta --server-ip ADDRESS")
    peer = f"[{host}]:{rec['port']}" if ":" in host else f"{host}:{rec['port']}"
    endpoint = f"127.0.0.1:{local_port}"
    args = ["-listen", endpoint, "-peer", peer, "-vk-link", f"https://vk.com/call/join/{call}"]
    if vless:
        args.append("-vless")
        if (inbound.get("streamSettings") or {}).get("security") != "tls":
            raise ValueError("restore TLS on the managed VLESS inbound before exporting the profile")
        clients = inbound.get("settings", {}).get("clients", [])
        if not any(client.get("id") == rec["uuid"] for client in clients):
            raise ValueError("VLESS profile UUID is missing from the installed Xray inbound")
        outbound = {"protocol": "vless", "settings": {"vnext": [{
            "address": "127.0.0.1", "port": local_port,
            "users": [{"id": rec["uuid"], "encryption": "none"}],
        }]}, "streamSettings": {"network": "tcp", "security": "tls",
                                "tlsSettings": {"serverName": data["domain"]}}}
    else:
        outbound = {"protocol": "wireguard", "settings": {
            "secretKey": rec["peer_private"], "address": ["10.77.0.2/32"], "mtu": 1280,
            "domainStrategy": "ForceIPv4", "noKernelTun": True,
            "peers": [{"endpoint": endpoint, "publicKey": rec["public_key"]}],
        }}
    config = {"inbounds": [{"listen": "127.0.0.1", "port": socks_port,
                            "protocol": "socks", "settings": {"udp": True}}],
              "outbounds": [outbound]}
    result = {"command.txt": "./client " + " ".join(map(shlex.quote, args)) + "\n",
              "config.json": json.dumps(config, indent=2) + "\n"}
    if not vless:
        result["wireguard.conf"] = (
            f"[Interface]\nPrivateKey = {rec['peer_private']}\nAddress = 10.77.0.2/32\nMTU = 1280\n"
            f"\n[Peer]\nPublicKey = {rec['public_key']}\nEndpoint = {endpoint}\n"
            "AllowedIPs = 0.0.0.0/0\nPersistentKeepalive = 25\n"
        )
    return result
