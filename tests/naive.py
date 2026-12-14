"""Run with PYTHONPATH=pyengine python3 tests/naive.py."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

import editor
import links
import naiveconf
import state
import xrayconf


class NaiveTest(unittest.TestCase):
    def test_edited_service_endpoints(self):
        resolve = runpy.run_path(str(Path(__file__).resolve().parents[1] / "pyengine/__main__.py"))["_service_state"]
        data, cfg = state.blank_state(), {}
        data["domain"] = "old.example.org"
        editor.add_inbound(data, cfg, "naive", port=8443, mode="native")
        editor.add_inbound(data, cfg, "hysteria2", port=443, mode="native")
        caddy = naiveconf.build(data, cfg).replace(":8443", ":6543").replace("old.", "new.")
        import hy2conf
        yaml = hy2conf.build(data, cfg).replace("listen: :443", "listen: :9443")
        with patch("state.load", return_value=data), patch("xrayconf.load", return_value=cfg), \
                patch.object(Path, "exists", return_value=True), \
                patch.object(Path, "read_text", side_effect=[caddy, yaml, caddy, yaml, caddy + "# custom"]):
            current, _ = resolve()
            self.assertIn("@new.example.org:6543", links.inbound_links(current, cfg, "naive")[0][1])
            self.assertIn("@old.example.org:9443", links.inbound_links(current, cfg, "hy2")[0][1])
            self.assertEqual(naiveconf.build(*resolve(applying=True)), caddy)
            with self.assertRaises(SystemExit):
                resolve(applying=True)

    def test_coexistence_and_removal(self):
        data, cfg = state.blank_state(), xrayconf.skeleton()
        data["domain"] = "proxy.example.org"
        editor.add_inbound(data, cfg, "vless-tls")
        editor.add_inbound(data, cfg, "hysteria2", port=443)
        with patch("util.prompt", side_effect=lambda _label, default: default):
            editor.add_inbound(data, cfg, "naive")

        naive = data["naive"]
        socks = xrayconf.find_inbound(cfg, "naive")
        self.assertEqual((socks["listen"], socks["protocol"]), ("127.0.0.1", "socks"))
        self.assertFalse(socks["settings"]["udp"])
        self.assertNotEqual(socks["port"], data["hysteria2"]["socks_port"])
        self.assertEqual(naive["port"], 8443)
        self.assertEqual(set(state.public_ports(data, cfg)), {"80/tcp", "443/tcp", "443/udp", "8443/tcp"})
        self.assertIn(f"upstream socks5://127.0.0.1:{socks['port']}", naiveconf.build(data, cfg))
        self.assertEqual(links.inbound_links(data, cfg, "naive"),
                         [("", f"naive+https://xvei:{naive['password']}@proxy.example.org:8443#naive")])

        editor.remove_inbound(data, cfg, "naive")
        self.assertIsNone(naiveconf.build(data, cfg))
        self.assertNotIn("8443/tcp", state.public_ports(data, cfg))

    def test_reject_invalid_or_reserved_ports(self):
        data, cfg = state.blank_state(), xrayconf.skeleton()
        data["domain"] = "proxy.example.org"
        for port in (0, 80, 8080, 8081, 65536):
            with self.subTest(port=port), self.assertRaises(SystemExit):
                editor.add_inbound(data, cfg, "naive", port=port)
        self.assertIsNone(data["naive"])


if __name__ == "__main__":
    unittest.main()
