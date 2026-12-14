"""Offline XDNS checks. Run with PYTHONPATH=pyengine python3 tests/xdns_config.py."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import editor
import links
import state
import xdns
import vaydns


class XDNSConfigTest(unittest.TestCase):
    def setUp(self):
        self.data, self.cfg = state.blank_state(), {}
        editor.add_inbound(self.data, self.cfg, xdns.KIND,
                           tunnel_domain="t.sub.example.org.", public_ip="8.8.4.4",
                           listen="192.168.10.3")
        self.rec = self.data[xdns.KIND]

    def test_server_and_client_export_share_mask_but_not_private_key(self):
        self.assertEqual(self.cfg, {})
        self.assertEqual(state.needs(self.data, self.cfg), ["xdns"])
        self.assertEqual(state.public_ports(self.data, self.cfg), ["53/udp"])
        self.assertEqual(links.inbound_links(self.data, self.cfg, "xdns"), [])
        xdns.set_keys(self.rec, '\n'.join((
            '"decryption": "mlkem768x25519plus.native.600s.fixtureSecret"',
            '"encryption": "mlkem768x25519plus.native.0rtt.fixturePublic"',
            '"decryption": "mlkem768x25519plus.native.600s.otherSecret"',
            '"encryption": "mlkem768x25519plus.native.0rtt.otherPublic"',
        )))
        link = links.inbound_links(self.data, self.cfg, "xdns")[0][1]
        server = xdns.server_config(self.rec)["inbounds"][0]
        client = links.full_config(self.cfg, link)
        out = client["outbounds"][0]
        self.assertEqual(len(client["outbounds"]), 1)
        self.assertEqual(out["settings"]["id"], server["settings"]["clients"][0]["id"])
        server_mask = server["streamSettings"]["finalmask"]["udp"][0]["settings"]
        client_mask = out["streamSettings"]["finalmask"]["udp"][0]["settings"]
        self.assertEqual(server_mask["domains"], client_mask["domains"])
        self.assertEqual(client_mask["resolvers"][0]["addrs"], [
            "udp://77.88.8.8:53", "udp://77.88.8.1:53"])
        self.assertNotIn("fixtureSecret", json.dumps(client))
        self.assertTrue(editor.remove_inbound(self.data, self.cfg, "xdns"))
        self.assertEqual(state.public_ports(self.data, self.cfg), [])

    def test_parent_referral_and_local_answer(self):
        with patch.object(xdns.shutil, "which", return_value="/usr/bin/dig"), \
                patch.object(xdns, "_dig", side_effect=[
                    "8.8.4.4\n", "",
                    "example.org. 100 IN SOA a.example.org. b.example.org. 1 1 1 1 1\n",
                    "a.example.org.\n",
                    "t.sub.example.org. 100 IN NS xdns-ns.sub.example.org.\n",
                    ";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 20\n"
                    ";; flags: qr aa; QUERY: 1, ANSWER: 0, AUTHORITY: 0, ADDITIONAL: 0\n",
                ]) as dig:
            self.assertTrue(xdns.delegation(self.rec)[0])
            self.assertTrue(xdns.listener(self.rec)[0])
            self.assertIn("@a.example.org.", dig.call_args_list[4].args)
            self.assertIn("@192.168.10.3", dig.call_args.args)

    def test_cli_changes_only_external_state(self):
        engine = Path(xdns.__file__).with_name("__main__.py")
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw)
            env = {**os.environ, "XVEI_STATE": str(path / "state.json"),
                   "XVEI_XRAY_CONFIG": str(path / "config.json")}

            def invoke(*args, expected=0):
                result = subprocess.run([sys.executable, str(engine), *args], env=env,
                                        text=True, capture_output=True, check=False)
                self.assertEqual(result.returncode, expected, result.stderr)
                return result.stdout.strip()

            invoke("init")
            invoke("add-inbound", "vless-xdns", "--tunnel-domain", "t.example.org",
                   "--public-ip", "8.8.4.4", "--resolver", "192.168.10.1", expected=3)
            self.assertEqual(invoke("ports"), "53/udp")
            self.assertEqual(state.load(env["XVEI_STATE"])[xdns.KIND]["resolvers"], ["192.168.10.1"])
            invoke("remove-inbound", "xdns", expected=3)
            self.assertEqual(invoke("ports"), "")
            self.assertFalse(list(path.glob("*config*.json")))

    def test_vaydns_and_xdns_share_the_udp_53_reservation(self):
        opts = {"tunnel_domain": "t.example.org", "public_ip": "8.8.4.4", "dns_mode": "dnstt"}
        with patch.object(vaydns, "_listen", return_value="10.130.0.31"), \
                patch.object(vaydns.socket, "socket"), patch.object(vaydns.socket, "create_connection") as connect:
            connect.return_value.__enter__.return_value.makefile.return_value.readline.return_value = b"SSH-2.0-test"
            with self.assertRaises(SystemExit), patch.object(vaydns, "configure") as configure:
                editor.add_inbound(self.data, self.cfg, vaydns.KIND, **opts)
            configure.assert_not_called()
            editor.remove_inbound(self.data, self.cfg, "xdns")
            editor.add_inbound(self.data, self.cfg, vaydns.KIND, **opts)
            unit = vaydns.unit(self.data[vaydns.KIND])
            self.assertIn("-udp 10.130.0.31:53 -dnstt-compat", unit)
            self.assertIn("-upstream 127.0.0.1:22", unit)
            self.assertEqual(state.public_ports(self.data, self.cfg), ["53/udp"])
            with self.assertRaises(SystemExit):
                editor.add_inbound(self.data, self.cfg, xdns.KIND, **opts)
            self.assertEqual(self.cfg, {})
            editor.remove_inbound(self.data, self.cfg, "vaydns")
            self.assertEqual(state.public_ports(self.data, self.cfg), [])


if __name__ == "__main__":
    unittest.main()
