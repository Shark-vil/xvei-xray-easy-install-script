"""Run with PYTHONPATH=pyengine python3 tests/service_modes.py."""
import json
import unittest

import editor
import hy2conf
import links
import naiveconf
import state
import turnconf
import xrayconf


class ServiceModesTest(unittest.TestCase):
    def test_native_install_then_switch_to_xray_and_back(self):
        data, cfg = state.blank_state(), {}
        data["domain"] = "proxy.example.org"
        editor.add_inbound(data, cfg, "hysteria2", port=443, mode="native")
        editor.add_inbound(data, cfg, "naive", port=443, mode="native")
        editor.add_inbound(data, cfg, "turnable", port=56000, dest="fixture123", mode="native")
        data["turnable"].update(priv_key="fixture", pub_key="fixture")
        self.assertNotIn("xray", state.needs(data, cfg))
        self.assertFalse(xrayconf.inbounds(cfg))
        self.assertEqual(set(state.public_ports(data, cfg)), {"80/tcp", "443/tcp", "443/udp", "56000/udp"})
        self.assertTrue(links.inbound_links(data, cfg, "naive"))
        self.assertTrue(links.inbound_links(data, cfg, "hy2"))
        self.assertNotIn("outbounds:", hy2conf.build(data, cfg))
        self.assertNotIn("upstream socks5:", naiveconf.build(data, cfg))
        route = json.loads(turnconf.build(data, cfg))["providers"]["xvei"]["routes"][0]
        self.assertEqual(route["port"], data["turnable"]["native_port"])

        for kind in state.SERVICES:
            rec = data[kind]
            old = rec.copy()
            self.assertTrue(editor.set_inbound_mode(data, cfg, rec["tag"], "xray"))
            self.assertIn("xray", state.needs(data, cfg))
            self.assertTrue(editor.set_inbound_mode(data, cfg, rec["tag"], "native"))
            self.assertEqual(rec, old)
            self.assertTrue(editor.remove_inbound(data, cfg, rec["tag"]))
        self.assertEqual(state.public_ports(data, cfg), [])

    def test_old_turnable_keeps_vless_id_on_mode_change(self):
        data, cfg = state.blank_state(), xrayconf.skeleton()
        editor.add_inbound(data, cfg, "turnable", port=56000, dest="fixture123")
        rec = data["turnable"]
        rec.pop("mode")
        rec.pop("uuid")
        uuid = xrayconf.find_inbound(cfg, "turnable")["settings"]["clients"][0]["id"]
        editor.set_inbound_mode(data, cfg, "turnable", "native")
        editor.set_inbound_mode(data, cfg, "turnable", "xray")
        self.assertEqual(xrayconf.find_inbound(cfg, "turnable")["settings"]["clients"][0]["id"], uuid)


if __name__ == "__main__":
    unittest.main()
