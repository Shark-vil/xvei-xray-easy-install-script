"""Run with PYTHONPATH=pyengine python3 tests/clients.py."""
import unittest
import uuid

import editor
import state


class ClientsTest(unittest.TestCase):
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
