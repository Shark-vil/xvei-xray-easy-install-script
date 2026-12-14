"""Run with PYTHONPATH=pyengine python3 tests/clients.py."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid
from urllib.parse import parse_qs, unquote, urlsplit

import editor
import inbounds
import links
import proxylinks
import reality
import state


class ClientsTest(unittest.TestCase):
    def test_renamed_xhttp_after_socks_uses_current_tag(self):
        data, cfg = dict(state.blank_state(), server_ip="192.0.2.1"), {}
        editor.add_inbound(data, cfg, "vless-xhttp-reality", port=443, dest="site.example.org")
        ib = cfg["inbounds"][0]
        old = ib["tag"]
        ib["tag"] = "vless-xhttp"
        ib["settings"]["clients"][0]["email"] = "sharkvil"
        cfg["inbounds"] = [{"protocol": "socks", "tag": name} for name in ("local", "socks-in")] + [ib]
        self.assertEqual(editor.inbound_clients(data, cfg, ib["tag"])[0]["email"], "sharkvil")
        self.assertIn("type=xhttp", links.inbound_links(data, cfg, ib["tag"])[0][1])
        with self.assertRaises(SystemExit):
            links.print_links(data, cfg, old)

    def test_client_link_selects_exact_name_even_when_numeric(self):
        data, cfg = dict(state.blank_state(), server_ip="192.0.2.1"), {}
        editor.add_inbound(data, cfg, "vless-tcp-reality", port=443, dest="site.example.org")
        editor.change_client(data, cfg, "vless_vision", "1")
        clients = cfg["inbounds"][0]["settings"]["clients"]
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, XVEI_STATE=tmp + "/state.json", XVEI_XRAY_CONFIG=tmp + "/config.json")
            Path(env["XVEI_STATE"]).write_text(json.dumps(data))
            Path(env["XVEI_XRAY_CONFIG"]).write_text(json.dumps(cfg))
            result = subprocess.check_output([sys.executable, str(Path(__file__).resolve().parents[1] / "pyengine"),
                                              "client", "link", "vless_vision", "1"], env=env, text=True)
            self.assertEqual(len(result.splitlines()), 1)
            self.assertEqual(urlsplit(result.strip()).username, clients[1]["id"])
            self.assertNotIn(clients[0]["id"], result)

    def test_reality_vision_and_xhttp_round_trip(self):
        for network in ("tcp", "xhttp"):
            data = dict(state.blank_state(), domain="internal.example.org", email="admin@internal.example.org",
                        server_ip="192.0.2.1")
            cfg = {}
            editor.add_inbound(data, cfg, f"vless-{network}-reality", port=443, dest="site.example.org")
            ib = cfg["inbounds"][0]
            tag = ib["tag"]
            server = ib["streamSettings"]
            self.assertEqual(server["network"], network)
            self.assertEqual(server["realitySettings"]["target"], "site.example.org:443")
            self.assertEqual("xhttpSettings" in server, network == "xhttp")
            editor.change_client(data, cfg, tag, "second@private.example")
            for name, link in links.inbound_links(data, cfg, tag):
                self.assertNotIn("internal.example.org", unquote(link))
                self.assertNotIn("second@private", unquote(link))
                self.assertNotIn(server["realitySettings"]["privateKey"], link)
                self.assertEqual(urlsplit(link).hostname, data["server_ip"])
                query = parse_qs(urlsplit(link).query)
                self.assertEqual(query["type"], [network])
                self.assertEqual(query.get("flow"), ["xtls-rprx-vision"] if network == "tcp" else None)
                self.assertEqual(query.get("sid"), server["realitySettings"]["shortIds"])
                self.assertEqual(query["sni"], ["site.example.org"])
                self.assertEqual(len(query["pbk"][0]), 43)
                self.assertEqual("path" in query, network == "xhttp")
                user = proxylinks.parse(link)[0]["settings"]["vnext"][0]["users"][0]
                self.assertEqual(user["id"], next(c["id"] for c in ib["settings"]["clients"] if c["email"] == name))
            data["server_ip"] = ""
            self.assertEqual(links.inbound_links(data, cfg, tag), [])

    def test_target_validation(self):
        for invalid in ("https://site.example.org", "site.example.org/path", "example.org:0", "127.0.0.1"):
            with self.assertRaises(SystemExit):
                reality.normalize_dest(invalid)

    def test_ss2022_key_lengths_and_sip002(self):
        for method in inbounds.SS_METHODS:
            data, cfg = dict(state.blank_state(), server_ip="192.0.2.1"), {}
            editor.add_inbound(data, cfg, "shadowsocks", port=5465, method=method)
            password = cfg["inbounds"][0]["settings"]["password"]
            url = links.inbound_links(data, cfg, "ss")[0][1]
            self.assertEqual(proxylinks.parse(url)[0]["settings"]["servers"][0]["password"], password)
            if method.startswith("2022-"):
                self.assertEqual(len(base64.b64decode(password)), 16 if "128" in method else 32)
                self.assertTrue(url.startswith(f"ss://{method}:"))

    def test_create_and_remove_without_changing_other_clients(self):
        for protocol in ("vless", "vmess", "trojan"):
            data = state.blank_state()
            original = {"email": "original", "id": "keep", "flow": "xtls-rprx-vision"}
            cfg = {"inbounds": [{"tag": "test", "protocol": protocol, "settings": {"clients": [original.copy()]}}]}
            editor.change_client(data, cfg, "test", "phone@example.org")
            clients = editor.inbound_clients(data, cfg, "test")
            self.assertEqual(clients[0], original)
            if protocol == "trojan":
                self.assertGreater(len(clients[1]["password"]), 20)
            else:
                uuid.UUID(clients[1]["id"])
                self.assertEqual(clients[1]["flow"], original["flow"])
            for name in ("phone@example.org", "bad name", "bad\nname"):
                with self.assertRaises(SystemExit):
                    editor.change_client(data, cfg, "test", name)
            cfg["routing"] = {"rules": [{"user": ["phone@example.org"]}]}
            with self.assertRaises(SystemExit):
                editor.change_client(data, cfg, "test", "phone@example.org", True)
            cfg["routing"]["rules"] = []
            editor.change_client(data, cfg, "test", "phone@example.org", True)
            self.assertEqual(clients, [original])

    def test_unsupported_protocol_cannot_be_changed(self):
        with self.assertRaises(SystemExit):
            editor.inbound_clients(state.blank_state(), {"inbounds": [{"tag": "ss", "protocol": "shadowsocks"}]}, "ss")


if __name__ == "__main__":
    unittest.main()
