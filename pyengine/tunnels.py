"""Standalone AnyTLS, TrustTunnel, ShadowTLS v3 and TUIC services."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

import util

KINDS = {
    "anytls": (18443, "tcp"),
    "trusttunnel": (28443, "tcp"),
    "shadowtls": (38443, "tcp"),
    "tuic": (4433, "udp"),
}
ROOT = Path("/var/lib/xvei/tunnels")
BIN_DIR = Path("/usr/local/libexec/xvei-tunnels")
UNITS = Path("/etc/systemd/system")
MANAGED = "# Managed by XVEI tunnels\n"
SS_METHOD = "2022-blake3-aes-128-gcm"
LOCAL_DNS = {"servers": [{"type": "local", "tag": "system"}]}
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}")
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOST = re.compile(rf"{LABEL}(?:\.{LABEL})+")


def load(kind: str) -> dict | None:
    try:
        return json.loads((ROOT / kind / "current" / "profile.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def public_ports() -> dict[str, str]:
    return {f"{profile['port']}/{protocol}": kind for kind, (_, protocol) in KINDS.items()
            for profile in (load(kind),) if profile}


def service(kind: str) -> str:
    return f"xvei-{kind}.service"


def systemctl(*args: str, check=True):
    result = util.run(["systemctl", *args], check=False)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or f"systemctl {args[0]} failed")
    return result


def active(kind: str) -> bool:
    return systemctl("is-active", "--quiet", service(kind), check=False).returncode == 0


def binary(kind: str) -> Path:
    return BIN_DIR / ("trusttunnel_endpoint" if kind == "trusttunnel" else "sing-box")


def certificate(host: str) -> Path:
    return Path("/etc/letsencrypt/live") / host


def dns_name(value: str) -> str:
    value = value.strip().rstrip(".").lower()
    if len(value) > 253 or not HOST.fullmatch(value):
        raise ValueError("use a public DNS name, for example vpn.example.com")
    return value


def new_client(kind: str) -> dict:
    client = {"password": util.rand_password()}
    if kind == "tuic":
        client["uuid"] = util.new_uuid()
    if kind == "shadowtls":
        client["shadowsocks"] = util.rand_password()
    return client


def server_config(kind: str, profile: dict, credentials: Path) -> dict:
    listener = {"type": kind, "listen": "0.0.0.0", "listen_port": profile["port"]}
    users = [{"name": name, "password": client["password"]}
             for name, client in profile["clients"].items()]
    listener["users"] = users
    inbounds = [listener]
    if kind == "shadowtls":
        listener.update(version=3, strict_mode=True, detour="ss-in",
                        handshake={"server": profile["handshake"], "server_port": 443})
        inbounds.append({"type": "shadowsocks", "tag": "ss-in", "method": SS_METHOD,
                         "network": "tcp", "password": profile["shadowsocks"],
                         "users": [{"name": name, "password": client["shadowsocks"]}
                                   for name, client in profile["clients"].items()]})
    else:
        listener["tls"] = {"enabled": True, "certificate_path": str(credentials / "fullchain.pem"),
                           "key_path": str(credentials / "privkey.pem")}
        if kind == "tuic":
            listener["tls"]["alpn"] = ["h3"]
            for user in users:
                user["uuid"] = profile["clients"][user["name"]]["uuid"]
    port = profile.get("socks_port", 0)
    outbound = {"type": "socks", "tag": "socks", "server": "127.0.0.1", "server_port": port} if port else {"type": "direct", "tag": "direct"}
    return {"inbounds": inbounds, "outbounds": [outbound],
            "dns": LOCAL_DNS, "route": {"default_domain_resolver": "system"}}


def client_config(kind: str, profile: dict, name: str) -> dict:
    client = profile["clients"][name]
    outbound = {"type": kind, "tag": kind, "server": profile["host"], "server_port": profile["port"],
                "password": client["password"],
                "tls": {"enabled": True, "server_name": profile.get("handshake", profile["host"])}}
    outbounds = [outbound]
    if kind == "tuic":
        outbound["uuid"] = client["uuid"]
        outbound["tls"]["alpn"] = ["h3"]
    elif kind == "shadowtls":
        outbound["version"] = 3
        outbounds.insert(0, {"type": "shadowsocks", "tag": "ss-out", "detour": kind,
                             "network": "tcp", "method": SS_METHOD,
                             "password": f'{profile["shadowsocks"]}:{client["shadowsocks"]}'})
    return {"inbounds": [{"type": "mixed", "listen": "127.0.0.1", "listen_port": 1080}],
            "outbounds": outbounds, "dns": LOCAL_DNS, "route": {"default_domain_resolver": "system"}}


def render_trust(directory: Path, profile: dict, credentials: Path, cert: Path) -> list[str]:
    path = directory / "vpn.toml"
    clients = "".join(f'[[client]]\nusername = "{name}"\npassword = "{client["password"]}"\n\n'
                      for name, client in profile["clients"].items())
    util.atomic_write(str(directory / "clients.toml"), clients, 0o600)
    util.atomic_write(str(path),
                      f'listen_address = "0.0.0.0:{profile["port"]}"\n'
                      f'credentials_file = "{credentials}/clients.toml"\n\n[listen_protocols.http2]\n', 0o600)
    if profile.get("socks_port"):
        route = f'\n[forward_protocol.socks5]\naddress = "127.0.0.1:{profile["socks_port"]}"\n'
        path.write_text(path.read_text(encoding="utf-8") + route, encoding="utf-8")
    hosts = directory / "hosts.toml"
    util.atomic_write(str(hosts),
                      f'[[main_hosts]]\nhostname = "{profile["host"]}"\n'
                      f'cert_chain_path = "{cert}/fullchain.pem"\nprivate_key_path = "{cert}/privkey.pem"\n', 0o600)
    return [str(path), str(hosts)]


def check_socks(port: int, *, authenticated: bool = False) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("use a SOCKS5 port from 1 to 65535")
    def method(offered: bytes) -> bytes:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as proxy:
                proxy.sendall(b"\x05\x01" + offered)
                with proxy.makefile("rb") as reply:
                    return reply.read(2)
        except OSError as exc:
            raise ValueError(f"cannot negotiate SOCKS5 at 127.0.0.1:{port}; check that the inbound is running: {exc}") from exc
    if authenticated:
        if method(b"\x02") != b"\x05\x02" or method(b"\x00") != b"\x05\xff":
            raise ValueError(f"127.0.0.1:{port} must require SOCKS5 username and password")
    elif method(b"\x00") != b"\x05\x00":
        raise ValueError(f"127.0.0.1:{port} must accept SOCKS5 without authentication")


def check_port(kind: str, port: int, occupied: set[str], *, running: bool = False) -> None:
    protocol = KINDS[kind][1]
    if not 1 <= port <= 65535 or (protocol == "tcp" and port == 80):
        raise ValueError(f"invalid {protocol.upper()} port {port}; choose a port from 1 to 65535 (except TCP 80)")
    if f"{port}/{protocol}" in occupied:
        raise ValueError(f"{port}/{protocol} is assigned to another service; choose a different port")
    if running:
        return
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM if protocol == "udp" else socket.SOCK_STREAM) as listener:
        try:
            listener.bind(("0.0.0.0", port))
        except OSError as exc:
            raise ValueError(f"cannot bind {port}/{protocol}: {exc.strerror}; choose a different port") from exc


def check_tls(kind: str, profile: dict) -> None:
    host = profile["host"]
    if kind == "shadowtls":
        handshake = profile["handshake"]
        if handshake == host and profile["port"] == 443:
            raise ValueError("ShadowTLS needs a different port than its TLS handshake server (TCP 443)")
        try:
            result = subprocess.run(
                ["openssl", "s_client", "-connect", f"{handshake}:443", "-servername", handshake,
                 "-verify_hostname", handshake, "-verify_return_error", "-tls1_3"],
                input=b"", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        except subprocess.TimeoutExpired:
            result = None
        if result is None or result.returncode:
            raise ValueError(f"cannot verify TLS 1.3 at {handshake}:443; check DNS, reachability and its certificate")
        return
    cert = certificate(host)
    chain = str(cert / "fullchain.pem")
    if not (cert / "privkey.pem").is_file() or util.run(
            ["openssl", "verify", "-verify_hostname", host, "-untrusted", chain, chain],
            check=False).returncode:
        raise ValueError(f"a valid certificate is required in {cert}; issue or renew it before enabling {kind}")


def unit_text(kind: str, profile: dict) -> str:
    current = ROOT / kind / "current"
    trust = kind == "trusttunnel"
    files = ("vpn.toml", "hosts.toml", "clients.toml") if trust else ("server.json",)
    credentials = "".join(f"LoadCredential={name}:{current / name}\n" for name in files)
    if kind != "shadowtls":
        cert = certificate(profile["host"])
        credentials += "".join(f"LoadCredential={name}:{cert / name}\n"
                               for name in ("fullchain.pem", "privkey.pem"))
    args = "%d/vpn.toml %d/hosts.toml" if trust else "run -c %d/server.json"
    bind = "" if profile["port"] >= 1024 else (
        "CapabilityBoundingSet=CAP_NET_BIND_SERVICE\nAmbientCapabilities=CAP_NET_BIND_SERVICE\n")
    return (MANAGED + "[Unit]\nDescription=XVEI " + kind + "\n"
            "After=network-online.target\nWants=network-online.target\n\n[Service]\n"
            "DynamicUser=yes\nNoNewPrivileges=yes\nRestart=on-failure\nRestartSec=5\n"
            + bind + credentials + f"ExecStart={binary(kind)} {args}\n\n"
            "[Install]\nWantedBy=multi-user.target\n")


def check_running(kind: str, port: int) -> None:
    protocol = KINDS[kind][1]
    for _ in range(25):
        if not active(kind):
            break
        pid = systemctl("show", "-p", "MainPID", "--value", service(kind)).stdout.strip()
        listeners = util.run(["ss", "-Hlnp" + protocol[0], f"sport = :{port}"])
        if pid != "0" and f"pid={pid}," in listeners.stdout:
            return
        time.sleep(0.2)
    raise RuntimeError(f"{kind} did not listen on {port}/{protocol}; see journalctl -u {service(kind)} -n 40")


def apply(kind: str, profile: dict, *, start: bool) -> None:
    base = ROOT / kind
    base.mkdir(mode=0o700, exist_ok=True)
    current = base / "current"
    previous = current.resolve() if current.is_symlink() else None
    if current.exists() and previous is None:
        raise ValueError(f"{current} is not managed by XVEI")
    unit = UNITS / service(kind)
    old_unit = unit.read_text(encoding="utf-8") if unit.is_file() else None
    if old_unit is not None and not old_unit.startswith(MANAGED):
        raise ValueError(f"{unit} is not managed by XVEI")
    if old_unit is None and systemctl("cat", service(kind), check=False).returncode == 0:
        raise ValueError(f"{service(kind)} is already installed outside XVEI")
    running = active(kind)
    enabled = systemctl("is-enabled", "--quiet", service(kind), check=False).returncode == 0
    generation = Path(tempfile.mkdtemp(prefix="config-", dir=base))
    candidate = base / (generation.name + ".link")
    credential_dir = Path("/run/credentials") / service(kind)
    installed = False
    try:
        util.write_json(str(generation / "profile.json"), profile, 0o600)
        if kind == "trusttunnel":
            render_trust(generation, profile, credential_dir, credential_dir)
        else:
            config = generation / "server.json"
            util.write_json(str(config), server_config(kind, profile, credential_dir), 0o600)
            if kind != "shadowtls":
                # Validate against the same certificate sources systemd will load at runtime.
                check = generation / "check.json"
                util.write_json(str(check), server_config(kind, profile, certificate(profile["host"])), 0o600)
            else:
                check = config
            result = util.run([str(binary(kind)), "check", "-c", str(check)], check=False)
            if result.returncode:
                raise RuntimeError(f"sing-box rejected the {kind} configuration: {result.stderr.strip()}")
            if check != config:
                check.unlink()
        candidate.symlink_to(generation.name)
        candidate.replace(current)
        installed = True
        new_unit = unit_text(kind, profile)
        if new_unit != old_unit:
            util.atomic_write(str(unit), new_unit)
            systemctl("daemon-reload")
        if start or running:
            systemctl("restart", service(kind))
            check_running(kind, profile["port"])
        if start and not enabled:
            systemctl("enable", service(kind))
    except BaseException:
        if installed:
            if previous is None:
                current.unlink()
            else:
                candidate.symlink_to(previous.name)
                candidate.replace(current)
            if start and not enabled:
                systemctl("disable", service(kind), check=False)
            if not running:
                systemctl("stop", service(kind), check=False)
            if old_unit is None:
                if unit.exists():
                    unit.unlink()
            else:
                util.atomic_write(str(unit), old_unit)
            systemctl("daemon-reload")
            if running:
                systemctl("restart", service(kind))
        raise
    finally:
        if candidate.is_symlink():
            candidate.unlink()
        if not current.is_symlink() or current.resolve() != generation:
            shutil.rmtree(generation)
    if previous is not None:
        shutil.rmtree(previous)


def export(kind: str, profile: dict, name: str, *, parameters: bool = False) -> str:
    if kind != "trusttunnel":
        return json.dumps(client_config(kind, profile, name), indent=2)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        args = render_trust(path, profile, path, certificate(profile["host"]))
        return util.run([str(binary(kind)), *args, "-c", name, "-a",
                         f"{profile['host']}:{profile['port']}", "--format", "toml" if parameters else "deeplink"]).stdout.strip()


def renew(lineage: str) -> None:
    units = [service(kind) for kind in ("anytls", "trusttunnel", "tuic")
             for profile in (load(kind),)
             if profile and (not lineage or certificate(profile["host"]) == Path(lineage))]
    if units:
        systemctl("try-restart", *units)


def execute(args, default_host: str, occupied: set[str]) -> None:
    action, kind = args.action, args.kind
    if action == "list":
        summary = []
        for item, (port, protocol) in KINDS.items():
            profile = load(item)
            summary.append({"kind": item, "port": profile["port"] if profile else port,
                            "protocol": protocol, "host": profile["host"] if profile else "",
                            "socksPort": profile.get("socks_port", 0) if profile else 0,
                            "handshake": profile.get("handshake", "") if profile else "",
                            "active": bool(profile and active(item)),
                            "clients": sorted(profile["clients"]) if profile else []})
        print(json.dumps(summary))
        return
    if kind is None and action not in ("remove-all", "renew"):
        raise ValueError(f"choose a tunnel type ({', '.join(KINDS)})")
    if action == "config":
        profile = load(kind)
        if not profile or args.name not in profile["clients"]:
            raise ValueError("unknown client; see xvei tunnel list")
        print(export(kind, profile, args.name, parameters=args.parameters))
        return
    if action in ("remove-all", "renew") and not ROOT.exists():
        return
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    import fcntl

    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "renew":
            renew(os.environ.get("RENEWED_LINEAGE", ""))
            return
        if action == "remove-all":
            for item in KINDS:
                unit = UNITS / service(item)
                if unit.is_file() and unit.read_text(encoding="utf-8").startswith(MANAGED):
                    systemctl("disable", "--now", service(item))
                    unit.unlink()
                if load(item):
                    shutil.rmtree(ROOT / item)
            systemctl("daemon-reload")
            for path in {binary(item) for item in KINDS}:
                if path.is_file():
                    path.unlink()
            return
        profile = load(kind)
        if action == "enable":
            for tool in ("systemctl", "ss", "openssl", "bash", "curl", "tar", "sha256sum"):
                if not util.have(tool):
                    raise ValueError(f"{tool} is required; install it using the server package manager")
            version = systemctl("--version").stdout.split()[1]
            if int(version) < 247:
                raise ValueError("systemd 247 or newer is required for tunnel credentials; update the server OS")
            if args.handshake and kind != "shadowtls":
                raise ValueError("--handshake is only used by ShadowTLS")
            host = dns_name(args.host or (profile or {}).get("host") or default_host or "")
            port = args.port if args.port is not None else (profile or {}).get("port", KINDS[kind][0])
            updated = {"host": host, "port": port, "clients": profile["clients"] if profile else
                       {"default": new_client(kind)}}
            socks_port = args.socks_port if args.socks_port is not None else (profile or {}).get("socks_port", 0)
            if socks_port:
                check_socks(socks_port)
                updated["socks_port"] = socks_port
            if kind == "shadowtls":
                updated["handshake"] = dns_name(args.handshake or (profile or {}).get("handshake") or host)
                updated["shadowsocks"] = profile["shadowsocks"] if profile else util.rand_password()
            same_running_port = profile and profile["port"] == port and active(kind)
            other_ports = {endpoint for endpoint, owner in public_ports().items() if owner != kind}
            check_port(kind, port, occupied | other_ports, running=same_running_port)
            check_tls(kind, updated)
            if not os.access(binary(kind), os.X_OK):
                util.run(["bash", os.environ["XVEI_ROOT"] + "/xvei.sh", "_tunnel-install", kind], capture=False)
            apply(kind, updated, start=True)
            print(f"{kind} listening on {host}:{port}/{KINDS[kind][1]}")
            return
        if not profile:
            raise ValueError(f"{kind} is not configured; run xvei tunnel enable {kind}")
        if action == "disable":
            systemctl("disable", "--now", service(kind))
            return
        name = args.name or ""
        if not NAME.fullmatch(name):
            raise ValueError("client names use 1–32 ASCII letters, digits, hyphens or underscores")
        if action == "add-client":
            if name in profile["clients"]:
                return
            profile["clients"][name] = new_client(kind)
        elif action == "revoke-client":
            if name not in profile["clients"]:
                return
            if len(profile["clients"]) == 1:
                raise ValueError("add another client before revoking the last one, or disable the tunnel")
            del profile["clients"][name]
        apply(kind, profile, start=False)
