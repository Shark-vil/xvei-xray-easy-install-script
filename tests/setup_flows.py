"""Regression checks for noninteractive setup and menu boundaries."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import backups
import editor
import sites
import state
import util
import vpn


class SetupFlows(unittest.TestCase):
    def test_cli_errors_and_help_do_not_request_apply(self):
        root = Path(__file__).resolve().parents[1]
        for args, code in [(["add-inbound"], 1), (["add-inbound", "--help"], 0),
                           (["add-inbound", "vless-tls"], 1)]:
            with self.subTest(args=args), tempfile.TemporaryDirectory() as d:
                env = dict(os.environ, XVEI_STATE=d + "/state", XVEI_XRAY_CONFIG=d + "/config.json")
                result = subprocess.run([sys.executable, str(root / "pyengine"), *args],
                                        env=env, input="", start_new_session=True, timeout=5,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                if code:
                    self.assertFalse(result.stdout)
                self.assertFalse(list(Path(d).iterdir()))

    def test_backup_permissions_pending_and_bad_restore(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, XVEI_STATE=d + "/state",
                                                           XVEI_XRAY_CONFIG=d + "/config.json"):
            original = state.blank_state()
            state.save(original)
            secret = Path(d, "state.bak")
            target = Path(d, "unrelated")
            target.write_text("unchanged")
            secret.symlink_to(target)
            state.stage(dict(original, domain="vpn.example.org"), {"inbounds": []})
            self.assertEqual(target.read_text(), "unchanged")
            self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
            state.save(dict(state.load(), email="admin@example.org"))
            self.assertEqual(state.load(d + "/state.previous"), original)
            with self.assertRaises(SystemExit):
                state.stage(original, {"inbounds": [1]})
            before = Path(d, "state").read_bytes()
            with patch.object(backups, "load", return_value={"state": "[]", "config": "{}"}), self.assertRaises(SystemExit):
                backups.restore("damaged")
            self.assertEqual(before, Path(d, "state").read_bytes())
            with self.assertRaises(SystemExit):
                state.parse('{"version":999}', "state")

    def test_bad_port_reprompts_and_explicit_bad_port_fails_cleanly(self):
        with patch.object(util, "prompt", side_effect=["vpn.example.org", "0", "65536", "8443"]) as prompt:
            self.assertEqual(util.port("HTTPS port", 443), 8443)
            self.assertEqual(prompt.call_count, 4)
        for value in ("invalid", 0, 65536, -1, True):
            with self.subTest(value=value), self.assertRaises(SystemExit):
                util.port("port", 443, value)

    def test_cli_sets_domain_and_creates_tls_dependency_without_prompts(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, XVEI_STATE=directory + "/state.json", XVEI_XRAY_CONFIG=directory + "/config.json")
            result = subprocess.run([sys.executable, str(root / "pyengine"), "add-inbound", "vless-ws",
                                     "--domain", "vpn.example.org", "--email", "admin@example.org"],
                                    env=env, input="", text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = state.load(env["XVEI_STATE"])
            self.assertEqual(saved["domain"], "vpn.example.org")
            self.assertEqual(saved["email"], "admin@example.org")
            self.assertEqual(set(saved["owned"]["inbounds"].values()), {"vless-tls", "vless-ws"})

    def test_external_services_and_bridges_are_separate_from_xray_menu(self):
        data, cfg = state.blank_state(), {}
        data["domain"] = "vpn.example.org"
        editor.add_inbound(data, cfg, "vless-tls")
        editor.add_inbound(data, cfg, "hysteria2", port=443)
        editor.add_inbound(data, cfg, "naive", port=8443, mode="native")
        with patch.object(vpn, "public_ports", return_value={"51820/udp": "amneziawg"}):
            self.assertEqual([tag for tag, _ in editor._menu_rows(data, cfg, False)], ["vless_tls"])
            self.assertEqual({tag for tag, _ in editor._menu_rows(data, cfg, True)}, {"hy2", "naive"})

    def test_nginx_does_not_compete_with_an_existing_default(self):
        rendered = sites.nginx_vhost({"domain": "vpn.example.org"})
        self.assertNotIn("default_server", rendered)
        self.assertEqual(rendered.count("server_name vpn.example.org;"), 2)
        with self.assertRaises(SystemExit):
            sites.nginx_vhost({"domain": "bad; include /etc/passwd;"})

    def test_vpn_prepares_docker_before_using_it(self):
        options = {"kind": "amneziawg", "port": 51820}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, XVEI_VPN_DIR=directory), \
                patch.object(vpn, "check_port"), patch.object(vpn.subprocess, "run", side_effect=RuntimeError("prepare")) as run, \
                patch.object(vpn, "_require_docker") as require:
            with self.assertRaisesRegex(RuntimeError, "prepare"):
                vpn.enable(options, set())
            self.assertEqual(run.call_args.args[0][-1], "_vpn-prepare")
            require.assert_not_called()

    def test_approved_firewall_open_is_additive_and_never_approves_ssh(self):
        spec = importlib.util.spec_from_file_location("ufw_engine", Path(__file__).resolve().parents[1] / "lib/ufw-engine.py")
        engine = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine)
        with patch.object(engine, "suggestions", return_value=["8443/tcp"]), \
                patch.object(engine, "plan", return_value=([{"ssh": True}], [])):
            with self.assertRaisesRegex(ValueError, "SSH port changes"):
                engine.edit({"active": True}, ["8443/tcp"], "", auto=True, approved=True)


if __name__ == "__main__":
    unittest.main()
