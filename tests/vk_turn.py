import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import editor
import state
import turnable_control
import turnable_vk
import vkturn


class VkTurnTests(unittest.TestCase):
    def test_profiles_coexist_and_link_updates_preserve_credentials(self):
        data, cfg = state.blank_state(), {}
        data["domain"] = "vpn.example.org"
        link = "https://vk.com/call/join/test-call"
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserved:
            reserved.bind(("0.0.0.0", 0))
            with self.assertRaisesRegex(ValueError, "unavailable"):
                editor.add_inbound(data, cfg, vkturn.KINDS[0], dest=link, port=reserved.getsockname()[1])
        editor.add_inbound(data, cfg, "turnable", port=56000, dest="fixture123")
        for kind in vkturn.KINDS:
            editor.add_inbound(data, cfg, kind, dest=link)
        recs = [data[kind] for kind in vkturn.KINDS]
        self.assertEqual(len({56000, *(rec["port"] for rec in recs)}), 3)
        self.assertCountEqual([port for port in state.public_ports(data, cfg) if port.endswith("/udp")],
                              ["56000/udp", *(f'{rec["port"]}/udp' for rec in recs)])

        with tempfile.TemporaryDirectory() as work, patch.object(vkturn, "DIRECTORY", Path(work)):
            for kind, protocol, rec, inbound in zip(vkturn.KINDS, vkturn.MODES, recs, cfg["inbounds"][1:]):
                command = f"{protocol} call:new-call"
                with patch.object(turnable_control.subprocess, "run") as runner:
                    old = vkturn.files(kind, rec, inbound, data, vkturn.active_call(kind, rec))
                    vkturn.update_call(kind, rec, "new-call")
                    exported = vkturn.files(kind, rec, inbound, data, vkturn.active_call(kind, rec))
                    runner.return_value.stdout = json.dumps(exported).encode()
                    result = turnable_control.vk_turn_manage("/xvei.sh", command)
                    self.assertEqual(result["files"]["config.json"], old["config.json"])
                    self.assertIn("new-call", result["files"]["command.txt"])
                    runner.assert_called_once()
                    self.assertEqual(runner.call_args.args[0][-5:],
                                     ["vk-turn-proxy", "call", protocol,
                                      "https://vk.com/call/join/new-call", "--json"])
                    self.assertEqual(json.loads(old["config.json"])["outbounds"][0]["protocol"], protocol)
        editor.remove_inbound(data, cfg, vkturn.KINDS[0])
        self.assertIsNone(data[vkturn.KINDS[0]])
        self.assertTrue(state.service(data, cfg, vkturn.KINDS[1]))
        self.assertTrue(state.service(data, cfg, "turnable"))

    def test_bot_scopes_commands_and_validates_links(self):
        event = {"type": "message_new", "group_id": 7, "object": {"message": {
            "from_id": 8, "peer_id": 8, "id": 9, "text": "wireguard https://vk.ru/call/join/abcd"}}}
        with patch.object(turnable_vk, "VK_TURN", True):
            self.assertEqual(turnable_vk.incoming(event, 7, 8)[2], "wireguard call:abcd")
            self.assertIsNone(turnable_vk.incoming(event, 7, 9))
        with self.assertRaises(ValueError):
            vkturn.call_id("https://vk.com.example.org/call/join/abcd")


if __name__ == "__main__":
    unittest.main()
