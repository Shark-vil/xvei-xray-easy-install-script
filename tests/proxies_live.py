"""Run with PYTHONPATH=pyengine XRAY=/path/to/xray python3 tests/proxies_live.py."""
import contextlib
import hashlib
import http.server
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import threading

import editor
import links
import state


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"xvei-test")


def main():
    binary = os.environ.get("XRAY", "xray")
    domain = "test.example.org"
    with tempfile.TemporaryDirectory() as work, contextlib.ExitStack() as stack:
        root = Path(work)
        cert, key = root / "tls.crt", root / "tls.key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", f"/CN={domain}", "-addext", f"subjectAltName=DNS:{domain}",
                        "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
        data, cfg = state.blank_state(), {}
        data.update(domain=domain, cert={"fullchain": str(cert), "privkey": str(key)})
        for kind in ("socks-local", "https-proxy", "masque"):
            editor.add_inbound(data, cfg, kind, port=free_port())
        socks, https, masque = cfg["inbounds"]
        client = links.masque_config(data, masque)
        client["inbounds"][0]["port"] = free_port()
        outbound = client["outbounds"][0]
        outbound["settings"]["address"] = "127.0.0.1"
        outbound["streamSettings"]["tlsSettings"]["pinnedPeerCertSha256"] = hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("1.1.1.1", 53))
            address = route.getsockname()[0]
        server = stack.enter_context(http.server.HTTPServer((address, 0), Handler))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        target = f"http://{address}:{server.server_port}/"
        # MASQUE blocks private destinations in Xray by default, including this local fixture.
        local_fixture = {"action": "allow", "network": "tcp", "ip": [address], "port": server.server_port}
        direct = {"protocol": "freedom", "settings": {"finalRules": [local_fixture]}}
        logs = []
        for name, config in [("server", {"inbounds": cfg["inbounds"], "outbounds": [direct]}),
                             ("client", client)]:
            path = root / f"{name}.json"
            path.write_text(json.dumps(config))
            subprocess.run([binary, "run", "-test", "-c", str(path)], check=True)
            log = stack.enter_context((root / f"{name}.log").open("w+"))
            process = subprocess.Popen([binary, "run", "-c", str(path)], stdout=log, stderr=log)
            stack.callback(process.wait, 5)
            stack.callback(process.terminate)
            logs.append(log)

        for inbound, proxy in [(socks, f"socks5h://127.0.0.1:{socks['port']}"),
                               (https, f"https://{domain}:{https['port']}"),
                               (masque, f"socks5h://127.0.0.1:{client['inbounds'][0]['port']}")]:
            args = ["curl", "-fsS", "--max-time", "8", "--retry", "2", "--retry-connrefused", "--noproxy", "",
                    "--proxy", proxy, "--proxy-cacert", str(cert)]
            if inbound is not masque:
                args += ["--proxytunnel", "--resolve", f"{domain}:{https['port']}:127.0.0.1"]
                assert subprocess.run([*args, target], capture_output=True).returncode
                account = inbound["settings"]["accounts"][0]
                args += ["--proxy-user", f"{account['user']}:{account['pass']}"]
            output = subprocess.run([*args, target], capture_output=True)
            if output.returncode or output.stdout != b"xvei-test":
                for log in logs:
                    log.seek(0)
                    print(log.read())
                raise AssertionError(output.stderr.decode())
            print(f"{inbound['protocol']}: data path OK")


if __name__ == "__main__":
    main()
