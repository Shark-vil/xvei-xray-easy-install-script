"""Run with PYTHONPATH=pyengine python3 tests/vpn_modes.py."""
import base64
import json
import os
import socket
import tempfile
import unittest
from unittest.mock import patch
import zlib

import state
import vpn


def profile(kind, port=41820):
    result = {"kind": kind, "host": "vpn.example.com", "port": port,
              "private": "server-secret", "public": "server-public", "address": "10.64.1.1/24",
              "peers": {"phone": {"ip": "10.64.1.2", "private": "client-secret",
                                  "public": "client-public", "psk": "client-psk"}}}
    if kind == "amneziawg":
        result["awg"] = vpn._awg_parameters()
    else:
        result["path"] = "test-prefix"
    return result


class StandaloneVPN(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        env = patch.dict(os.environ, XVEI_VPN_DIR=temporary.name)
        env.start()
        self.addCleanup(env.stop)

    def save(self, rec):
        vpn.directory(rec["kind"]).mkdir(exist_ok=True)
        vpn._save(rec)

    def test_share_link_carries_awg_parameters_without_admin_credentials(self):
        rec = profile("amneziawg")
        uri = vpn.link(rec, "phone")
        compressed = base64.urlsafe_b64decode(uri[6:] + "=" * (-len(uri[6:]) % 4))
        data = zlib.decompress(compressed[4:])
        self.assertEqual(len(data), int.from_bytes(compressed[:4], "big"))
        config = json.loads(data)
        self.assertEqual(config["format_version"], 1)
        awg = config["containers"][0]["awg"]
        self.assertTrue(awg["isThirdPartyConfig"])
        native = json.loads(awg["last_config"])
        for key, value in rec["awg"].items():
            self.assertEqual(native[key], value)
            self.assertIn(f"{key} = {value}", native["config"])
            self.assertIn(f"{key} = {value}", vpn.server_config(rec))
        self.assertNotIn(b"server-secret", data)

    def test_ports_are_protocol_specific_and_check_live_listener(self):
        self.save(profile("amneziawg"))
        self.save(profile("wireguard-wss"))
        self.assertEqual(set(state.public_ports(state.blank_state(), {})), {"41820/udp", "41820/tcp"})
        adopted = {"inbounds": [{"protocol": "vless", "port": "41820-41821", "streamSettings": {"method": "mkcp"}}]}
        self.assertEqual(state.public_ports(state.blank_state(), adopted, include_vpn=False, public_only=False),
                         ["41820/udp", "41821/udp"])
        with socket.socket() as listener:
            listener.bind(("0.0.0.0", 0))
            listener.listen()
            port = listener.getsockname()[1]
            with self.assertRaisesRegex(ValueError, "cannot bind"):
                vpn.check_port("wireguard-wss", port, set())
            vpn.check_port("amneziawg", port, {f"{port}/tcp"})
            with self.assertRaisesRegex(ValueError, "already assigned"):
                vpn.check_port("amneziawg", port, {f"{port}/udp"})

    def test_plain_wireguard_exports_native_config_and_maps_its_public_udp_port(self):
        rec = profile("wireguard", 51821)
        config = vpn.client_config(rec, rec["peers"]["phone"])
        self.assertIn("Endpoint = vpn.example.com:51821", config)
        self.assertNotIn("server-secret", config)
        self.assertIn("ListenPort = 51820", vpn.server_config(rec))
        with patch.object(vpn, "_docker") as docker:
            docker.return_value.returncode = 0
            vpn._start(rec, [])
        self.assertIn("0.0.0.0:51821:51820/udp", docker.call_args_list[0].args)

    def test_revoke_updates_live_config_and_removes_saved_peer(self):
        rec = profile("amneziawg")
        self.save(rec)
        running = {"State": {"Running": True}}
        with patch.object(vpn, "_require_docker"), patch.object(vpn, "_container", side_effect=[None, running]), \
                patch.object(vpn, "_docker") as docker:
            vpn.change("amneziawg", "revoke-client", "phone", set())
        self.assertEqual(vpn.load("amneziawg")["peers"], {})
        runtime = vpn.directory("amneziawg") / "runtime"
        self.assertNotIn("client-public", (runtime / "server.conf").read_text())
        self.assertFalse((runtime / "server.conf.bak").exists())
        self.assertFalse((runtime.parent / "profile.json.bak").exists())
        docker.assert_called_once_with("exec", "xvei-amneziawg", "awg", "syncconf", "xvei0", "/vpn/server.conf")

    def test_failed_live_sync_keeps_previous_profile(self):
        rec = profile("amneziawg")
        self.save(rec)
        running = {"State": {"Running": True}}
        with patch.object(vpn, "_require_docker"), patch.object(vpn, "_container", side_effect=[None, running]), \
                patch.object(vpn, "_docker", side_effect=[RuntimeError("sync failed"), None]):
            with self.assertRaisesRegex(RuntimeError, "sync failed"):
                vpn.change("amneziawg", "revoke-client", "phone", set())
        self.assertEqual(vpn.load("amneziawg"), rec)
        self.assertIn("client-public", (vpn.directory("amneziawg") / "runtime/server.conf").read_text())

    def test_interrupted_port_move_restores_saved_container(self):
        rec = profile("wireguard-wss")
        parked = {"Config": {"Labels": {"org.xvei.vpn.port": "41820"}}, "State": {"Running": False}}
        active = {"Config": {"Labels": {"org.xvei.vpn.port": "41920"}}, "State": {"Running": True}}
        with patch.object(vpn, "_container", side_effect=[parked, active, active]), patch.object(vpn, "_docker") as docker:
            vpn._recover_replacement(rec)
        self.assertEqual([call[0] for call in docker.call_args_list], [
            ("rm", "-f", "xvei-wireguard-wss"),
            ("rename", "xvei-wireguard-wss-previous", "xvei-wireguard-wss"),
            ("start", "xvei-wireguard-wss"),
        ])


if __name__ == "__main__":
    unittest.main()
