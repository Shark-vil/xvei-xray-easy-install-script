"""Run with PYTHONPATH=pyengine python3 tests/monitor_health.py."""
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import monitor as monitor_module


class MonitorTest(unittest.TestCase):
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
