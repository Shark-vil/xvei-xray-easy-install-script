"""Standalone AmneziaWG and WireGuard, with one container per mode."""
from __future__ import annotations

import base64
from contextlib import contextmanager, suppress
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import time
import zlib

import util

WG_PORT = 51820
MODES = {"amneziawg": ("udp", WG_PORT), "wireguard": ("udp", 51821), "wireguard-wss": ("tcp", 8443)}
DNS = ("1.1.1.1", "1.0.0.1")
ROUTES = ("0.0.0.0/0", "::/0")
TUN = "xvei0"
CERTBOT_DIR = Path("/etc/letsencrypt")
SOCKS_PORTS = {"xray": 10808, "warp": 1080, "tor": 9050}
EGRESS_ID = "030e6de5-0ef6-4dcf-a323-3c9c0f7d61d5"


def directory(kind: str) -> Path:
    return Path(os.environ.get("XVEI_VPN_DIR", "/var/lib/xvei/vpn")) / kind


def load(kind: str) -> dict | None:
    try:
        return json.loads((directory(kind) / "profile.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def public_ports() -> dict[str, str]:
    return {f"{profile['port']}/{protocol}": kind for kind, (protocol, _) in MODES.items()
            for profile in [load(kind)] if profile is not None}


def check_port(kind: str, port: int, occupied: set[str]) -> None:
    protocol = MODES[kind][0]
    if not 1 <= port <= 65535 or (protocol == "tcp" and port == 80):
        raise ValueError(f"invalid {protocol.upper()} port {port}; TCP 80 is reserved for certificates")
    if f"{port}/{protocol}" in occupied:
        raise ValueError(f"{port}/{protocol} is already assigned; choose another port")
    sock_type = socket.SOCK_DGRAM if protocol == "udp" else socket.SOCK_STREAM
    with socket.socket(socket.AF_INET, sock_type) as listener:
        try:
            listener.bind(("0.0.0.0", port))
        except OSError as exc:
            raise ValueError(f"cannot bind {port}/{protocol}: {exc.strerror}; choose another port") from exc


def _host(host: str, kind: str) -> str:
    host = host.strip().rstrip(".").lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        name = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(host) <= 253 and re.fullmatch(rf"{name}(?:\.{name})+", host):
            return host
    else:
        if kind != "wireguard-wss" and address.version == 4:
            return str(address)
    raise ValueError("use a DNS hostname or IPv4 for a UDP VPN, and a DNS hostname for WSS")


def plan(kind: str, data: dict, occupied: set[str], *, port: int | None = None,
         host: str | None = None, email: str | None = None) -> dict:
    protocol, default = MODES[kind]
    if port is None:
        for candidate in range(default, default + 20):
            try:
                check_port(kind, candidate, occupied)
                default = candidate
                break
            except ValueError:
                continue
        port = default if host and kind == "wireguard" else util.port(f"{kind} public {protocol.upper()} port", default)
    check_port(kind, port, occupied)
    if not host:
        default_host = data.get("domain") or (data.get("server_ip") if kind != "wireguard-wss" else "")
        host = util.prompt(f"{kind} public {'hostname' if kind == 'wireguard-wss' else 'hostname or IPv4'}",
                           default_host or "")
    host = _host(host, kind)
    return {"kind": kind, "port": port, "host": host,
            "email": email or data.get("email") or f"admin@{host}"}


def _awg_parameters() -> dict[str, str]:
    prefix = str(16 + secrets.randbelow(17))
    return {"Jc": "3", "Jmin": "10", "Jmax": "30",
            **{f"S{i}": prefix for i in range(1, 5)},
            "HeaderProtectionKey": base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
            "ContentPaddingAddition": "10-100", "RekeyAfterTime": "100-120", "RandomTrailers": "on"}


def _params(profile: dict) -> list[str]:
    return [f"{key} = {value}" for key, value in profile.get("awg", {}).items()]


def server_config(profile: dict) -> str:
    lines = ["[Interface]", f"PrivateKey = {profile['private']}", f"ListenPort = {WG_PORT}", *_params(profile)]
    for peer in profile["peers"].values():
        lines += ["", "[Peer]", f"PublicKey = {peer['public']}", f"PresharedKey = {peer['psk']}",
                  f"AllowedIPs = {peer['ip']}/32"]
    return "\n".join(lines) + "\n"


def client_config(profile: dict, peer: dict) -> str:
    endpoint = ("127.0.0.1:51820" if profile["kind"] == "wireguard-wss" else
                f"{profile['host']}:{profile['port']}")
    lines = ["[Interface]", f"PrivateKey = {peer['private']}", f"Address = {peer['ip']}/32",
             f"DNS = {', '.join(DNS)}", "MTU = 1280", *_params(profile), "", "[Peer]",
             f"PublicKey = {profile['public']}", f"PresharedKey = {peer['psk']}",
             f"AllowedIPs = {', '.join(ROUTES)}", f"Endpoint = {endpoint}", "PersistentKeepalive = 25"]
    return "\n".join(lines) + "\n"


def link(profile: dict, name: str) -> str:
    if profile["kind"] == "wireguard-wss":
        return f"wss://{profile['host']}:{profile['port']}"
    peer = profile["peers"][name]
    native = {"config": client_config(profile, peer), "hostName": profile["host"], "port": profile["port"],
              "client_ip": f"{peer['ip']}/32", "client_priv_key": peer["private"], "client_pub_key": peer["public"],
              "server_pub_key": profile["public"], "psk_key": peer["psk"], "allowed_ips": list(ROUTES),
              "mtu": "1280", "persistent_keep_alive": "25", **profile["awg"]}
    container = "amnezia-awg"
    config = {"format_version": 1, "description": f"XVEI AmneziaWG {name}", "hostName": profile["host"],
              "dns1": DNS[0], "dns2": DNS[1], "defaultContainer": container,
              "containers": [{"container": container, "awg": {"isThirdPartyConfig": True,
                              "port": str(profile["port"]), "transport_proto": "udp",
                              "last_config": json.dumps(native, separators=(",", ":"))}}]}
    payload = json.dumps(config, separators=(",", ":")).encode("utf-8")
    # Qt qCompress prefixes zlib data with the big-endian uncompressed length.
    return "vpn://" + base64.urlsafe_b64encode(len(payload).to_bytes(4, "big") + zlib.compress(payload)).decode().rstrip("=")


def wstunnel_command(profile: dict) -> str:
    return ("wstunnel client --tls-verify-certificate "
            f"--http-upgrade-path-prefix {profile['path']} "
            f'-L "udp://127.0.0.1:51820:127.0.0.1:51820?timeout_sec=0" {link(profile, "")}')


def _docker(*args: str, input_text: str | None = None, check: bool = True,
            timeout: int = 30) -> subprocess.CompletedProcess:
    result = subprocess.run(["docker", *args], input=input_text, text=True, capture_output=True, timeout=timeout)
    if check and result.returncode:
        if "port is already allocated" in result.stderr or "address already in use" in result.stderr:
            raise RuntimeError("Docker could not publish the port because it is already in use")
        # Docker diagnostics can include private configuration or command arguments.
        raise RuntimeError(f"docker {args[0]} failed for the VPN (see Docker status or container logs)")
    return result


def container_name(kind: str) -> str:
    return f"xvei-{kind}"


def _container(name: str, kind: str) -> dict | None:
    result = _docker("container", "inspect", name, check=False)
    if result.returncode:
        if "No such" in result.stderr:
            return None
        raise RuntimeError(f"cannot inspect container {name}")
    info = json.loads(result.stdout)[0]
    if (info["Config"].get("Labels") or {}).get("org.xvei.vpn") != kind:
        raise RuntimeError(f"container {name} belongs to another installation")
    return info


def _image(kind: str, proxy: bool = False) -> str:
    return f"{container_name(kind)}{'-proxy' if proxy else ''}:1"


def _build(kind: str, proxy: bool = False) -> None:
    context = Path(__file__).resolve().parents[1] / "assets" / "vpn"
    image = _image(kind, proxy)
    if not _docker("image", "inspect", image, check=False).returncode:
        return
    print(f"Building {image} from {context}", flush=True)
    target = kind + "-proxy" if proxy else kind
    subprocess.run(["docker", "build", "--target", target, "-t", image, str(context)],
                   check=True, timeout=900)


def _ctl(kind: str) -> str:
    return "awg" if kind == "amneziawg" else "wg"


def _keys(kind: str) -> dict:
    result = _docker("run", "--rm", "--network", "none", "--cap-drop", "ALL", "--entrypoint", "/bin/sh",
                     _image(kind), "-ec", 'private=$("$1" genkey); printf "%s\\n" "$private"; '
                     'printf "%s\\n" "$private" | "$1" pubkey; "$1" genpsk', "keys", _ctl(kind))
    private, public, psk = result.stdout.splitlines()
    return {"private": private, "public": public, "psk": psk}


def _add_peer(profile: dict, name: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", name):
        raise ValueError("use a client name of 1–32 letters, digits, hyphens or underscores")
    if name in profile["peers"]:
        raise ValueError(f"client {name!r} already exists")
    taken = {p["ip"] for p in profile["peers"].values()}
    hosts = ipaddress.ip_interface(profile["address"]).network.hosts()
    next(hosts)  # .1 belongs to the server
    address = next((str(ip) for ip in hosts if str(ip) not in taken), None)
    if address is None:
        raise ValueError("VPN subnet is out of client addresses")
    profile["peers"][name] = {"ip": address, **_keys(profile["kind"])}


def _private_write(path: Path, text: str) -> None:
    util.atomic_write(str(path), text, mode=0o600)
    # Do not keep retired client keys or a previous server peer list.
    with suppress(FileNotFoundError):
        path.with_name(path.name + ".bak").unlink()


def _save(profile: dict) -> None:
    _private_write(directory(profile["kind"]) / "profile.json", json.dumps(profile, indent=2) + "\n")


def _render(profile: dict) -> None:
    runtime = directory(profile["kind"]) / "runtime"
    runtime.mkdir(mode=0o700, exist_ok=True)
    _private_write(runtime / "server.conf", server_config(profile))
    if profile["kind"] == "wireguard-wss":
        restrictions = ("restrictions:\n"
                        "  - name: wireguard\n"
                        "    match:\n"
                        f"      - !PathPrefix '^{profile['path']}$'\n"
                        "    allow:\n"
                        "      - !Tunnel\n"
                        "        protocol: [Udp]\n"
                        "        port: [51820]\n"
                        "        cidr: [127.0.0.1/32]\n"
                        "        host: '^$'\n")
        _private_write(runtime / "restrictions.yaml", restrictions)


def route_options(route: str, port: int | None = None) -> dict:
    if route == "direct" and port is None:
        return {"route": route, "socks_port": None, "egress": ""}
    if route not in SOCKS_PORTS or (route != "xray" and port is not None):
        raise ValueError("choose direct, xray [--socks-port N], warp, or tor")
    port = SOCKS_PORTS[route] if port is None else port
    if not 1 <= port <= 65535:
        raise ValueError("SOCKS5 port must be between 1 and 65535")
    return {"route": route, "socks_port": port, "egress": secrets.token_hex(8)}


def _egress_configs(route: str, port: int) -> tuple[dict, dict]:
    # The VLESS hop carries packets to the host via a private Unix socket, where
    # the existing loopback SOCKS5 listener is reachable. No direct outbound.
    client = {
        "log": {"loglevel": "warning"},
        "inbounds": [{"protocol": "tun", "settings": {"name": "xvei-egress", "mtu": 1280}}],
        "outbounds": [{"protocol": "vless", "settings": {"vnext": [
            {"address": "127.0.0.1", "port": 12346, "users": [{"id": EGRESS_ID, "encryption": "none"}]}]}}],
    }
    relay = {
        "log": {"loglevel": "warning"},
        "inbounds": [{"listen": "/egress/relay.sock,0600", "protocol": "vless",
                      "settings": {"decryption": "none", "clients": [{"id": EGRESS_ID}]}}],
        "outbounds": [{"protocol": "socks", "tag": "proxy", "settings": {"servers": [
            {"address": "127.0.0.1", "port": port}]}}],
    }
    relay["dns"] = {"servers": ["https://1.1.1.1/dns-query"]}
    relay["outbounds"].append({"protocol": "dns", "tag": "dns"})
    rules = [{"type": "field", "network": "tcp,udp", "port": "53", "outboundTag": "dns"}]
    if route == "tor":
        relay["outbounds"].append({"protocol": "blackhole", "tag": "block"})
        rules.append({"type": "field", "network": "udp", "outboundTag": "block"})
    relay["routing"] = {"rules": rules}
    return client, relay


def egress_name(kind: str, generation: str) -> str:
    return f"{container_name(kind)}-egress-{generation}"


def _clean_egress(kind: str, keep: str = "") -> None:
    for path in directory(kind).glob("egress-*"):
        generation = path.name[len("egress-"):]
        if generation == keep or not re.fullmatch(r"[a-f0-9]{16}", generation):
            continue
        _remove_container(egress_name(kind, generation), kind)
        for file in ("client.json", "relay.json", "relay.sock", "relay.sock.lock"):
            with suppress(FileNotFoundError):
                (path / file).unlink()
        path.rmdir()


def _start_egress(profile: dict) -> list[str]:
    generation = profile.get("egress")
    if not generation:
        return []
    kind, route, port = profile["kind"], profile["route"], profile["socks_port"]
    path = directory(kind) / f"egress-{generation}"
    name = egress_name(kind, generation)
    relay = _container(name, kind)
    if relay is None:
        path.mkdir(mode=0o700, exist_ok=True)
        for file, config in zip(("client.json", "relay.json"), _egress_configs(route, port)):
            _private_write(path / file, json.dumps(config))
        _docker("run", "-d", "--name", name, "--label", f"org.xvei.vpn={kind}",
                "--restart", "unless-stopped", "--network", "host", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--read-only",
                "--mount", f"type=bind,source={path},target=/egress", "--entrypoint", "/bin/sh",
                _image(kind, True), "-ec", "rm -f /egress/relay.sock; exec xray run -c /egress/relay.json")
    elif not relay["State"]["Running"]:
        _docker("start", name)
    for _ in range(20):
        if not _docker("exec", name, "test", "-S", "/egress/relay.sock", check=False).returncode:
            return ["--mount", f"type=bind,source={path},target=/egress,readonly",
                    "--sysctl", "net.ipv6.conf.all.disable_ipv6=1",
                    "--sysctl", "net.ipv4.conf.all.rp_filter=0",
                    "--sysctl", "net.ipv4.conf.default.rp_filter=0"]
        time.sleep(0.5)
    raise RuntimeError(f"{name} did not start; inspect its Docker logs")


def _start(profile: dict, egress_mounts: list[str]) -> None:
    kind, port = profile["kind"], profile["port"]
    name = container_name(kind)
    protocol, default_port = MODES[kind]
    internal = WG_PORT if protocol == "udp" else default_port
    mounts = ["--mount", f"type=bind,source={directory(kind) / 'runtime'},target=/vpn,readonly"]
    if kind == "wireguard-wss":
        for part in ("live", "archive"):
            relative = f"{part}/{profile['host']}"
            mounts += ["--mount", f"type=bind,source={CERTBOT_DIR / relative},target=/etc/letsencrypt/{relative},readonly"]
    generation = profile.get("egress", "")
    _docker("run", "-d", "--name", name, "--label", f"org.xvei.vpn={kind}", "--init",
            "--label", f"org.xvei.vpn.port={port}",
            "--label", f"org.xvei.vpn.egress={generation}",
            "--restart", "unless-stopped", "--cap-drop", "ALL", "--cap-add", "NET_ADMIN",
            "--security-opt", "no-new-privileges", "--device", "/dev/net/tun",
            "--sysctl", "net.ipv4.ip_forward=1", "--publish", f"0.0.0.0:{port}:{internal}/{protocol}",
            *mounts, *egress_mounts, _image(kind, bool(generation)), kind, profile["address"], profile["host"],
            profile.get("route", "direct"))
    for _ in range(20):
        ready = "test -f /run/xvei-vpn-ready && " + _ctl(kind) + f" show {TUN} >/dev/null"
        if kind == "wireguard-wss":
            ready += " && ss -Hltn 'sport = :8443' | grep -q :8443"
        if not _docker("exec", name, "sh", "-c", ready, check=False).returncode:
            return
        time.sleep(0.5)
    raise RuntimeError(f"{name} did not start; check /dev/net/tun and Docker's network permissions")


def _remove_container(name: str, kind: str) -> None:
    if _container(name, kind) is not None:
        _docker("rm", "-f", name)


def _recover_replacement(profile: dict) -> None:
    kind = profile["kind"]
    name = container_name(kind)
    parked = name + "-previous"
    standby = _container(parked, kind)
    if standby is None:
        return
    def matches(instance):
        labels = instance["Config"]["Labels"]
        return (labels.get("org.xvei.vpn.port") == str(profile["port"])
                and labels.get("org.xvei.vpn.egress", "") == profile.get("egress", ""))

    current = _container(name, kind)
    if current and matches(current):
        _remove_container(parked, kind)
    elif matches(standby):
        _remove_container(name, kind)
        _docker("rename", parked, name)
        if not standby["State"]["Running"]:
            _docker("start", name)
    else:
        raise RuntimeError(f"cannot match the saved VPN profile to either {name} container")


def _replace(profile: dict, previous: dict | None, *, preserve_stopped: bool = False) -> None:
    kind = profile["kind"]
    name = container_name(kind)
    parked = name + "-previous"
    if _container(parked, kind) is not None:
        raise RuntimeError(f"an interrupted replacement left {parked}; inspect it before changing the VPN")
    existing = _container(name, kind)
    if existing is not None and previous is None:
        raise RuntimeError(f"{name} already exists without a saved profile")
    egress_mounts = _start_egress(profile)
    if existing is not None:
        _docker("rename", name, parked)
        try:
            _docker("stop", parked)
        except (Exception, KeyboardInterrupt):
            _docker("rename", parked, name)
            raise
    try:
        _start(profile, egress_mounts)
        if preserve_stopped and existing is not None and not existing["State"]["Running"]:
            _docker("stop", name)
        _save(profile)
    except (Exception, KeyboardInterrupt):
        _remove_container(name, kind)
        if existing is not None:
            _docker("rename", parked, name)
            if existing["State"]["Running"]:
                _docker("start", name)
        raise
    if existing is not None:
        _remove_container(parked, kind)


def _sync(profile: dict, previous: dict) -> None:
    kind = profile["kind"]
    name = container_name(kind)
    instance = _container(name, kind)
    if instance is None:
        raise RuntimeError(f"container {name} is missing; its profile is saved in {directory(kind)}")
    # Sync from the same file that will be read after a restart.
    try:
        _render(profile)
        if instance["State"]["Running"]:
            _docker("exec", name, _ctl(kind), "syncconf", TUN, "/vpn/server.conf")
        _save(profile)
    except (Exception, KeyboardInterrupt):
        _render(previous)
        if instance["State"]["Running"]:
            _docker("exec", name, _ctl(kind), "syncconf", TUN, "/vpn/server.conf")
        raise


@contextmanager
def _lock(kind: str):
    import fcntl

    target = directory(kind)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (target.parent / f"{kind}.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _require_docker() -> None:
    if not util.have("docker") or _docker("info", check=False).returncode:
        raise RuntimeError("these VPN modes need a running local Docker Engine")


def enable(options: dict, occupied: set[str]) -> None:
    kind = options["kind"]
    with _lock(kind):
        if load(kind) is not None:
            raise ValueError(f"{kind} is already enabled; use the port command to move it")
        check_port(kind, options["port"], occupied)
        xvei = Path(__file__).resolve().parents[1] / "xvei.sh"
        subprocess.run(["bash", str(xvei), "_vpn-prepare"], check=True)
        _require_docker()
        if kind == "wireguard-wss":
            subprocess.run(["bash", str(xvei), "_vpn-certificate", options["host"], options["email"]], check=True)
        _build(kind)
        keys = _keys(kind)
        profile = {**options, "private": keys["private"], "public": keys["public"],
                   "address": f"10.{64 + secrets.randbelow(64)}.{secrets.randbelow(256)}.1/24",
                   "peers": {}}
        if kind == "amneziawg":
            profile["awg"] = _awg_parameters()
        else:
            profile["path"] = secrets.token_hex(24)
        _add_peer(profile, "client1")
        directory(kind).mkdir(mode=0o700, exist_ok=True)
        try:
            _render(profile)
            _replace(profile, None)
        except (Exception, KeyboardInterrupt):
            if load(kind) is None and _container(container_name(kind), kind) is None:
                _remove_profile(kind)
            raise
        util.ok(f"{kind} enabled on {options['port']}/{MODES[kind][0]} (client1 created)")


def change(kind: str, action: str, value: str, occupied: set[str]) -> dict:
    with _lock(kind):
        previous = load(kind)
        if previous is None:
            raise ValueError(f"{kind} is not enabled")
        profile = {**previous, "peers": dict(previous["peers"])}
        _require_docker()
        _recover_replacement(previous)
        if action == "port":
            port = int(value)
            if port == previous["port"]:
                return previous
            check_port(kind, port, occupied)
            profile["port"] = port
            _replace(profile, previous)
        else:
            if action == "add-client":
                _add_peer(profile, value)
            elif value in profile["peers"]:
                del profile["peers"][value]
            else:
                raise ValueError(f"no client {value!r} in {kind}")
            _sync(profile, previous)
        return profile


def change_route(kind: str, route: str, port: int | None) -> None:
    options = route_options(route, port)
    with _lock(kind):
        previous = load(kind)
        if previous is None:
            raise ValueError(f"{kind} is not enabled")
        _require_docker()
        _recover_replacement(previous)
        _clean_egress(kind, previous.get("egress", ""))
        if (previous.get("route", "direct"), previous.get("socks_port")) == (route, options["socks_port"]):
            return
        if route != "direct":
            port = options["socks_port"]
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=5) as proxy:
                    proxy.sendall(b"\x05\x01\x00")
                    with proxy.makefile("rb") as response:
                        if response.read(2) != b"\x05\x00":
                            raise OSError("the listener rejected SOCKS5 without authentication")
            except OSError as exc:
                raise ValueError(f"start an unauthenticated {route} SOCKS5 listener on 127.0.0.1:{port} first") from exc
            _build(kind, proxy=True)
        else:
            _build(kind)
        try:
            _replace({**previous, **options}, previous, preserve_stopped=True)
        finally:
            # Keep the relay recorded by whichever profile won the replacement.
            _clean_egress(kind, load(kind).get("egress", ""))


def _remove_profile(kind: str) -> None:
    root = directory(kind)
    for file in ("runtime/server.conf", "runtime/restrictions.yaml", "profile.json"):
        for suffix in ("", ".bak"):
            with suppress(FileNotFoundError):
                (root / (file + suffix)).unlink()
    with suppress(FileNotFoundError):
        (root / "runtime").rmdir()
    root.rmdir()


def disable(kind: str) -> None:
    if not directory(kind).is_dir():
        return
    with _lock(kind):
        _require_docker()
        name = container_name(kind)
        for instance in (name, name + "-previous"):
            _remove_container(instance, kind)
        _clean_egress(kind)
        _remove_profile(kind)
