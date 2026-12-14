"""VLESS over Xray XDNS, served by a separate Xray container."""
from __future__ import annotations

import ipaddress
import json
import re
import shutil
import subprocess
from urllib.parse import quote, urlencode

import state as st
import util

KIND = "vless-xdns"
CONTAINER = "xvei-xdns"
LOCK = "/run/lock/xvei-xdns.lock"
PORT = 53
INNER_PORT = 5353
DEFAULT_RESOLVERS = ("77.88.8.8", "77.88.8.1")
TTI = 200


def _domain(value: str) -> str:
    value = value.strip().rstrip(".").lower()
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if (len(value) > 253 or value.rsplit(".", 1)[-1].isdigit()
            or not re.fullmatch(rf"(?:{label}\.)+{label}", value)):
        util.die("XDNS requires a DNS name (use punycode for international names)")
    return value


def _ip(value: str, *, public: bool = False) -> str:
    try:
        addr = ipaddress.IPv4Address(value)
    except ValueError:
        util.die("XDNS expects an IPv4 address")
    if addr.is_multicast or addr.is_reserved or (public and not addr.is_global):
        util.die("XDNS expects a public unicast IPv4 address" if public else "invalid XDNS bind/resolver address")
    return str(addr)


def configure_delegation(ib: dict, data: dict, opts: dict, detect_listen=None, ns_label: str = "xdns-ns") -> None:
    domain = _domain(opts.get("tunnel_domain") or util.prompt("Delegated subdomain (e.g. dns.example.org)"))
    if domain.count(".") < 2:
        util.die("XDNS needs a delegated subdomain, such as t.example.com")
    if len(domain) > 230:
        util.die("XDNS needs a shorter delegated subdomain to fit payloads in DNS queries")
    parent = domain.split(".", 1)[1]
    default_ns = f"{ns_label}.{parent}"
    ns = _domain(opts.get("nameserver") or (default_ns if opts.get("tunnel_domain") else
                                           util.prompt("Nameserver hostname", default_ns)))
    if ns == domain or ns.endswith("." + domain):
        util.die("Place the XDNS nameserver outside the delegated subdomain")
    public_ip = _ip(opts.get("public_ip") or util.prompt("Public IPv4 for the nameserver A record",
                                                        data.get("server_ip") or None), public=True)
    listen = _ip(opts.get("listen") or (detect_listen(public_ip) if detect_listen else
                public_ip if opts.get("tunnel_domain") else util.prompt("Local IPv4 for UDP port 53", public_ip)))
    if ipaddress.IPv4Address(listen).is_loopback:
        util.die("XDNS needs a bind address reachable by recursive resolvers")
    ib.update(domain=domain, nameserver=ns, public_ip=public_ip, listen=listen, port=PORT)
    util.log(f"DNS records: {ns} A {public_ip} (DNS only); {domain} NS {ns}")


def configure(ib: dict, data: dict, opts: dict) -> None:
    configure_delegation(ib, data, opts)
    resolvers = list(dict.fromkeys(_ip(x) for x in (opts.get("resolver") or DEFAULT_RESOLVERS)))
    if "0.0.0.0" in resolvers:
        util.die("XDNS resolvers need a destination IPv4 address")
    ib["resolvers"] = resolvers


def set_keys(rec: dict, output: str) -> None:
    # vlessenc emits X25519 followed by ML-KEM-768. Use one matching pair.
    pairs = re.findall(r'"decryption"\s*:\s*"([\w.-]+)"\s*\r?\n\s*'
                       r'"encryption"\s*:\s*"([\w.-]+)"', output, re.ASCII)
    if len(pairs) != 2 or not all(v.startswith("mlkem768x25519plus.") for v in pairs[0]):
        util.die("unexpected output from xray vlessenc")
    rec["decryption"], rec["encryption"] = pairs[0]


def mask(rec: dict, *, client: bool = False) -> dict:
    cfg = {"domains": [{"names": [rec["domain"]], "types": [16], "edns0": 1232}]}
    if client:
        cfg["resolvers"] = [{"addrs": [f"udp://{ip}:53" for ip in rec["resolvers"]]}]
    return {"udp": [{"type": "xdns", "settings": cfg}]}


def server_config(rec: dict) -> dict:
    return {
        "log": {"loglevel": "warning", "access": "none"},
        "inbounds": [{
            "tag": rec["tag"], "listen": "0.0.0.0", "port": INNER_PORT, "protocol": "vless",
            "settings": {"clients": [{"id": rec["uuid"], "email": rec["email"]}],
                         "decryption": rec["decryption"]},
            "streamSettings": {"method": "mkcp", "security": "none",
                               "kcpSettings": {"tti": TTI, "mtu": 800}, "finalmask": mask(rec)},
        }],
        "outbounds": [{
            "tag": "direct", "protocol": "freedom",
            "settings": {"firewall": [
                {"action": "block", "ip": [*st.PRIVATE_DESTINATIONS, rec["public_ip"]]},
            ]},
        }],
    }


def share_link(rec: dict) -> str:
    query = urlencode({"type": "kcp", "security": "none", "encryption": rec["encryption"],
                       "tti": TTI, "fm": json.dumps(mask(rec, client=True), separators=(",", ":"))})
    return f"vless://{rec['uuid']}@{rec['resolvers'][0]}:53?{query}#{quote(rec['tag'], safe='')}"


def _dig(*args: str) -> str:
    try:
        ret = subprocess.run(("dig", "+time=2", "+tries=1", *args), capture_output=True,
                             text=True, timeout=4, check=False)
        return ret.stdout if ret.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def delegation(rec: dict) -> tuple[bool, str]:
    if shutil.which("dig") is None:
        return False, "dig is not installed"
    domain, ns, public_ip = rec["domain"], rec["nameserver"], rec["public_ip"]
    if set(_dig("+short", ns, "A").split()) != {public_ip}:
        return False, f"{ns} A should resolve to {public_ip}"
    if _dig("+short", ns, "AAAA").strip():
        return False, f"{ns} has an AAAA record but this XDNS listener uses IPv4"
    parent = domain.split(".", 1)[1]
    soa = _dig("+noall", "+answer", "+authority", parent, "SOA")
    for fields in map(str.split, soa.lower().splitlines()):
        if len(fields) < 5 or fields[3] != "soa":
            continue
        zone = fields[0]
        servers = [line for line in _dig("+short", zone, "NS").splitlines() if line.endswith(".")]
        for server in servers[:2]:
            answer = _dig(f"@{server}", "+norecurse", "+noall", "+answer", "+authority", domain, "NS")
            for record in map(str.split, answer.lower().splitlines()):
                if len(record) == 5 and record[0] == domain + "." and record[3:] == ["ns", ns + "."]:
                    return True, f"{domain} delegated to {ns}"
        break
    return False, f"could not verify {domain} NS {ns} at the parent zone"


def listener(rec: dict) -> tuple[bool, str]:
    if shutil.which("dig") is None:
        return False, "dig is not installed"
    address = rec["listen"] if rec["listen"] != "0.0.0.0" else "127.0.0.1"
    # A name without a payload receives an empty authoritative reply.
    reply = _dig(f"@{address}", "+norecurse", "x." + rec["domain"], "TXT")
    ok = ("status: NOERROR," in reply and
          re.search(r";; flags: [^;]*\baa\b[^;]*;[^\n]*\bANSWER: 0\b", reply) is not None)
    return ok, f"{address}:53/udp " + ("responds authoritatively" if ok else "has no XDNS response")
