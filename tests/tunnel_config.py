"""Smoke-test standalone tunnel profile generation and port reservations."""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pyengine"))
import tunnels

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    tunnels.ROOT = root
    for kind, (port, protocol) in tunnels.KINDS.items():
        name = "phone"
        client = tunnels.new_client(kind)
        profile = {"host": "vpn.example.com", "port": port, "clients": {name: client}}
        if kind == "shadowtls":
            profile.update(handshake="web.example.com", shadowsocks=tunnels.util.rand_password())
        current = root / kind / "current"
        current.mkdir(parents=True)
        (current / "profile.json").write_text(json.dumps(profile), encoding="utf-8")

        assert tunnels.public_ports()[f"{port}/{protocol}"] == kind
        assert "DynamicUser=yes" in tunnels.unit_text(kind, profile)
        if kind == "trusttunnel":
            vpn, hosts = map(Path, tunnels.render_trust(current, profile, current, current))
            assert "[listen_protocols.http2]" in vpn.read_text(encoding="utf-8")
            with tempfile.TemporaryDirectory() as routed:
                routed_dir = Path(routed)
                routed_vpn, _ = tunnels.render_trust(routed_dir, {**profile, "socks_port": 10808}, routed_dir, routed_dir)
                assert '[forward_protocol.socks5]\naddress = "127.0.0.1:10808"' in Path(routed_vpn).read_text(encoding="utf-8")
            assert 'hostname = "vpn.example.com"' in hosts.read_text(encoding="utf-8")
            assert f'password = "{client["password"]}"' in (current / "clients.toml").read_text(encoding="utf-8")
            continue

        assert tunnels.server_config(kind, {**profile, "socks_port": 10808}, current)["outbounds"][0] == {
            "type": "socks", "tag": "socks", "server": "127.0.0.1", "server_port": 10808}
        server = tunnels.server_config(kind, profile, current)["inbounds"]
        outbounds = tunnels.client_config(kind, profile, name)["outbounds"]
        outbound = outbounds[-1]
        assert server[0]["listen_port"] == outbound["server_port"] == port
        assert server[0]["users"][0]["password"] == outbound["password"]
        if kind == "tuic":
            assert server[0]["users"][0]["uuid"] == outbound["uuid"]
            assert server[0]["tls"]["alpn"] == outbound["tls"]["alpn"] == ["h3"]
        if kind == "shadowtls":
            assert server[0]["version"] == outbound["version"] == 3
            assert server[0]["detour"] == server[1]["tag"]
            assert outbounds[0]["detour"] == outbound["tag"]
            assert outbounds[0]["password"].split(":") == [server[1]["password"], server[1]["users"][0]["password"]]
            assert outbound["tls"]["server_name"] == profile["handshake"]

    try:
        tunnels.check_port("tuic", 4433, {"4433/udp"}, running=True)
    except ValueError:
        pass
    else:
        raise AssertionError("a reserved UDP port was accepted")
    tunnels.check_port("tuic", 4433, {"4433/tcp"}, running=True)

print("tunnel configuration tests passed")
