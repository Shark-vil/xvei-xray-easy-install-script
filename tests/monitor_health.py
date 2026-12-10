"""Run with PYTHONPATH=pyengine python3 tests/monitor_health.py."""
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import monitor as monitor_module


class MonitorTest(unittest.TestCase):
    def test_only_routed_proxies_are_checked(self):
        state = monitor_module.st.blank_state()
        state["owned"].update(warp=True, tor=True)
        warp = monitor_module.st.builtin_tag("warp")
        tor = monitor_module.st.builtin_tag("tor")
        tags = ("default", "explicit", "pool-a", "pool-backup", "chain", "dialer",
                "spare", "unused-pool-a", "unused-chain", warp, tor)
        outbounds = {tag: {"tag": tag, "protocol": "socks", "settings": {
            "servers": [{"address": "127.0.0.1", "port": 1080}],
        }} for tag in tags}
        outbounds["explicit"]["proxySettings"] = {"tag": "chain"}
        outbounds["chain"]["streamSettings"] = {"sockopt": {"dialerProxy": "dialer"}}
        outbounds["spare"]["proxySettings"] = {"tag": "unused-chain"}
        cfg = {
            "outbounds": list(outbounds.values()),
            "routing": {
                "rules": [{"outboundTag": "explicit"}, {"balancerTag": "active"}],
                "balancers": [
                    {"tag": "active", "selector": ["pool-a"], "fallbackTag": "pool-backup"},
                    {"tag": "unused", "selector": ["unused-pool-"]},
                ],
            },
        }
        with patch.object(monitor_module, "_run") as run:
            labels = [label for label, _, _ in monitor_module._checks(state, cfg, "https://example.com")]
            self.assertEqual(labels, [f"Proxy {tag} #1" for tag in tags[:6]])
            run.assert_not_called()

        cfg["routing"]["rules"].extend([{"outboundTag": warp}, {"outboundTag": tor}])
        with patch.object(monitor_module, "_run",
                          return_value=subprocess.CompletedProcess([], 0)):
            labels = [label for label, _, _ in monitor_module._checks(state, cfg, "https://example.com")]
            self.assertIn("WARP container", labels)
            self.assertIn("Tor", labels)

    def test_notification_only_then_auto_repair(self):
        check = lambda: (False, "inactive")
        with tempfile.TemporaryDirectory() as runtime, \
                patch.object(monitor_module, "RUNTIME", runtime), \
                patch.object(monitor_module, "_checks",
                             return_value=[("Xray", check, "xray.service")]), \
                patch.object(monitor_module, "_run") as run:
            config = monitor_module.DEFAULTS.copy()
            self.assertEqual(monitor_module._monitor(config), 1)
            run.assert_not_called()
            config["auto_repair"] = True
            self.assertEqual(monitor_module._monitor(config), 1)
            run.assert_called_once_with("systemctl", "restart", "xray.service", timeout=20)

    def test_alerts_are_deduplicated_and_recovery_is_sent(self):
        config = {**monitor_module.DEFAULTS, "telegram_token": "42:fixture",
                  "telegram_chat_id": "123"}
        failure = {"Xray": "inactive"}
        with patch.object(monitor_module, "_run",
                          return_value=subprocess.CompletedProcess([], 0)) as run:
            previous = monitor_module._notify(config, failure, {})
            self.assertEqual(previous, {"Telegram": failure})
            run.reset_mock()
            monitor_module._notify(config, failure, previous)
            run.assert_not_called()
            monitor_module._notify(config, {}, previous)
            args, kwargs = run.call_args
            self.assertIn("RECOVERED Xray", kwargs["input_text"])
            self.assertNotIn("42:fixture", str(args))


if __name__ == "__main__":
    unittest.main()
