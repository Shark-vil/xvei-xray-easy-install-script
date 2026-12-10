import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pyengine"))

import vpn


class VpnRoutes(unittest.TestCase):
    def test_socks_routes_have_no_direct_outbound(self):
        for route, port in vpn.SOCKS_PORTS.items():
            opts = vpn.route_options(route)
            self.assertEqual(opts["socks_port"], port)
            client, relay = vpn._egress_configs(route, port)
            self.assertEqual([o["protocol"] for o in client["outbounds"]], ["vless"])
            self.assertEqual(relay["outbounds"][0]["settings"]["servers"][0]["port"], port)
            self.assertNotIn("freedom", [o["protocol"] for o in relay["outbounds"]])
        self.assertEqual(vpn.route_options("direct")["egress"], "")
        self.assertEqual(vpn.route_options("xray", 9000)["socks_port"], 9000)
        with self.assertRaises(ValueError):
            vpn.route_options("warp", 9000)

    def test_interrupted_route_change_recovers_saved_container_with_same_port(self):
        kind = "amneziawg"

        def container(generation):
            labels = {"org.xvei.vpn.port": "51820", "org.xvei.vpn.egress": generation}
            return {"Config": {"Labels": labels}, "State": {"Running": False}}

        with patch.object(vpn, "_container", side_effect=[container("old"), container("new")]), \
                patch.object(vpn, "_remove_container") as remove, patch.object(vpn, "_docker") as docker:
            vpn._recover_replacement({"kind": kind, "port": 51820, "egress": "old"})
        remove.assert_called_once_with("xvei-amneziawg", kind)
        self.assertEqual(docker.call_args_list[0].args, ("rename", "xvei-amneziawg-previous", "xvei-amneziawg"))


if __name__ == "__main__":
    unittest.main()
