"""xvei-state.json: what xvei knows that config.json cannot hold.

config.json is the source of truth for everything Xray runs (see
xrayconf.py). This file only keeps the domain, e-mail, server IP and
certificate, the camouflage site, which inbounds and services xvei created
itself (so it never tears down someone else's nginx, WARP or Hysteria2), and
the parameters of Hysteria2, Turnable, NaiveProxy and XDNS, which have their own configs.
"""
from __future__ import annotations

import json
import os
import re

import util
import vpn
import tunnels
import vkturn
import xrayconf as xc

STATE_VERSION = 4
DEFAULT_STATE_PATH = "/usr/local/etc/xray/xvei-state.json"

INBOUND_TYPES = (
    "vless-tls",
    "vless-ws",
    "vless-tcp-reality",
    "vless-xhttp-reality",
    "vless-xhttp-tls",
    "vless-xdns",
    "vaydns",
    "socks-local",
    "https-proxy",
    "masque",
    "trojan-tcp",
    "trojan-ws",
    "vmess-ws",
    "shadowsocks",
    "hysteria2",
    "turnable",
    "naive",
) + vkturn.KINDS
SERVICES = ("hysteria2", "turnable", "naive")
DNS_INBOUNDS = ("vless-xdns", "vaydns")
EXTERNAL_INBOUNDS = SERVICES + DNS_INBOUNDS + vkturn.KINDS
SERVICE_MODES = ("xray", "native")
PRIVATE_DESTINATIONS = (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "224.0.0.0/4", "240.0.0.0/4", "::/128", "::1/128",
    "fc00::/7", "fe80::/10", "ff00::/8",
)

# inbounds that live behind the :443 TLS inbound's fallbacks (no port of their own)
FALLBACK_TYPES = ("vless-ws", "trojan-tcp", "trojan-ws", "vmess-ws")
# inbounds that need the domain's TLS certificate
TRUSTED_TLS_TYPES = ("https-proxy", "masque", vkturn.KINDS[0])
TLS_TYPES = ("vless-tls", "vless-xhttp-tls") + TRUSTED_TLS_TYPES + FALLBACK_TYPES

COUNTRY_TEMPLATES = ("russia", "iran", "china")
TEMPLATES = COUNTRY_TEMPLATES + ("popular", "none")

WARP_TAG = "warp_proxy"
TOR_TAG = "tor_proxy"


def state_path() -> str:
    return os.environ.get("XVEI_STATE", DEFAULT_STATE_PATH)


def blank_state() -> dict:
    return {
        "version": STATE_VERSION,
        "domain": None,
        "email": "",
        "server_ip": "",
        "cert": {"mode": "none", "fullchain": "", "privkey": ""},
        "site": {"type": "auth", "proxy_url": ""},
        # xvei did not install Xray (it was there already): `remove --all`
        # keeps it, and the first write saves the original config
        "adopted": False,
        # what xvei created: {inbound tag: type}, and whether it runs WARP / TOR
        "owned": {"inbounds": {}, "warp": False, "tor": False},
        # {"tag", "port", "socks_port", "password", "up_mbps", "down_mbps"}
        "hysteria2": None,
        # {"tag", "port", "call_id", "local_port", "turnable_uuid", "peers",
        #  "priv_key", "pub_key"}
        "turnable": None,
        # {"tag", "port", "socks_port", "password"}
        "naive": None,
        "vless-xdns": None,
        # display names from the share links outbounds were added from
        "outbound_names": {},
        # how many backups of config.json + state to keep (0: automatic off)
        "backups_keep": 20,
    }


def load(path: str | None = None) -> dict:
    path = path or state_path()
    if not os.path.exists(path):
        return blank_state()
    with open(path, "r", encoding="utf-8") as fh:
        return parse(fh.read(), path)


def parse(text: str, path: str) -> dict:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        util.die(f"{path}: {e}. Restore a valid state file before retrying.")
    if not isinstance(data, dict) or type(data.get("version", 0)) is not int:
        util.die(f"{path}: invalid state. Restore a valid state file.")
    if data.get("version", 0) > STATE_VERSION:
        util.die(f"{path}: newer state version. Update XVEI first.")
    if "adopted" in data and not isinstance(data["adopted"], bool):
        util.die(f"{path}: invalid ownership flag. Restore a valid state file.")
    if data.get("version") == STATE_VERSION:
        for key in ("owned", "site", "cert"):
            if not isinstance(data.get(key, {}), dict):
                util.die(f"{path}: invalid {key} settings. Restore a valid state file.")
        if not isinstance(data.get("owned", {}).get("inbounds", {}), dict):
            util.die(f"{path}: invalid inbound ownership. Restore a valid state file.")
    return _migrate(data)


def save(data: dict, path: str | None = None) -> None:
    path = path or state_path()
    data["version"] = STATE_VERSION
    util.write_json(path, data, mode=0o600)


def stage(data: dict, cfg: dict | str) -> None:
    """Keep the original state across certificate updates until activation."""
    pending = xc.pending_path()
    if os.path.exists(pending):
        util.die(f"Unapplied config: {pending}. Review with xvei show-config {pending}, then run xvei apply.")
    path = state_path()
    previous = load()
    if isinstance(cfg, str):
        util.atomic_write(pending, cfg, mode=0o600)
    else:
        xc.save_pending(cfg)
    try:
        if os.path.exists(pending):
            util.write_json(path + ".previous", previous, mode=0o600)
        save(data)
    except BaseException:
        if os.path.exists(pending):
            os.unlink(pending)
        raise


def _from_v3(old: dict) -> dict:
    """Up to v3 the state described the whole Xray config and config.json was
    generated from it. That config is already on disk; keep what it cannot
    hold."""
    new = blank_state()
    for key in ("domain", "email", "server_ip", "cert", "site", "adopted"):
        if key in old:
            new[key] = old[key]
    ibs = [ib for ib in old.get("inbounds") or [] if ib.get("tag") and ib.get("type")]
    new["owned"]["inbounds"] = {ib["tag"]: ib["type"] for ib in ibs}
    r, outs = old.get("routing") or {}, old.get("outbounds") or {}
    for name in ("warp", "tor"):
        new["owned"][name] = bool(outs.get(name) or name in (r.get("tunnel"),
                                                              r.get("country_exit")))
    for ib in ibs:
        if ib["type"] == "hysteria2":
            new["hysteria2"] = {k: ib.get(k) for k in (
                "tag", "port", "socks_port", "password", "up_mbps", "down_mbps")}
        elif ib["type"] == "turnable":
            new["turnable"] = {k: ib.get(k) for k in (
                "tag", "port", "call_id", "local_port", "turnable_uuid", "peers",
                "priv_key", "pub_key")}
    new["outbound_names"] = {c["tag"]: c["name"] for c in old.get("custom_outbounds") or []
                             if c.get("tag") and c.get("name")}
    return new


def _migrate(data: dict) -> dict:
    if data.get("version", 0) < 4:
        data = _from_v3(data)
    base = blank_state()
    for key, val in base.items():
        data.setdefault(key, val)
    for key, val in base["owned"].items():
        data["owned"].setdefault(key, val)
    data["site"].setdefault("type", "auth")
    data["site"].setdefault("proxy_url", "")
    return data


# ---- what xvei owns ---------------------------------------------------------

def owned_type(data: dict, tag: str) -> str | None:
    return data["owned"]["inbounds"].get(tag)


def owned_present(data: dict, cfg: dict) -> dict[str, str]:
    """xvei's inbounds that are still in config.json: {tag: type}."""
    return {t: ty for t, ty in data["owned"]["inbounds"].items() if xc.find_inbound(cfg, t)}


def service(data: dict, cfg: dict, name: str) -> dict | None:
    """Active standalone service, or one with a corresponding Xray inbound."""
    rec = data.get(name)
    return rec if rec and (rec.get("mode") == "native" or
                           xc.find_inbound(cfg, rec.get("tag", ""))) else None


def inbound_rows(data: dict, cfg: dict) -> list[tuple[str, str]]:
    rows = [(ib.get("tag") or "(no tag)", xc.inbound_detail(ib)) for ib in xc.inbounds(cfg)]
    for kind in EXTERNAL_INBOUNDS:
        rec = service(data, cfg, kind)
        if rec and rec.get("mode") == "native":
            rows.append((rec["tag"], f"{kind} native :{rec['port']}"))
    rows.extend((kind, f"standalone VPN :{port}") for port, kind in vpn.public_ports().items())
    return rows


def builtin_tag(name: str) -> str:
    return WARP_TAG if name == "warp" else TOR_TAG


def builtin_on(data: dict, cfg: dict, name: str) -> bool:
    """xvei's own WARP / TOR: on while its outbound is in config.json."""
    return bool(data["owned"].get(name)) and xc.find_outbound(cfg, builtin_tag(name)) is not None


def builtin_free(data: dict, cfg: dict, name: str) -> bool:
    """May xvei offer its own WARP / TOR? Not when the config already has an
    outbound with that tag that xvei did not add (its own WARP / TOR)."""
    return bool(data["owned"].get(name)) or xc.find_outbound(cfg, builtin_tag(name)) is None


# ---- what has to run --------------------------------------------------------

def needs(data: dict, cfg: dict) -> list[str]:
    """External resources lib/apply.sh has to provision for this config."""
    out: list[str] = []
    if xc.inbounds(cfg) or data.get("adopted"):
        out.append("xray")
    # an xvei inbound that terminates TLS itself; one that only rides the
    # fallbacks of someone else's TLS inbound uses that one's cert and site
    if any(((xc.find_inbound(cfg, t).get("streamSettings") or {}).get("security") == "tls")
           for t in owned_present(data, cfg)):
        out.append("cert")
    if any(kind in TRUSTED_TLS_TYPES for kind in owned_present(data, cfg).values()):
        out.append("trusted-cert")
    if service(data, cfg, "turnable"):
        out.append("turnable")
    if service(data, cfg, "naive"):
        out.extend(("naive", "cert"))
    if service(data, cfg, "hysteria2"):
        out.append("hysteria2")
        if data["domain"]:
            out.append("cert")
    if service(data, cfg, "vless-xdns"):
        out.append("xdns")
    out.extend(kind for kind in vkturn.KINDS if service(data, cfg, kind))
    for name in ("warp", "tor"):
        if builtin_on(data, cfg, name):
            out.append(name)
    seen: set[str] = set()
    return [x for x in out if not (x in seen or seen.add(x))]


def public_ports(data: dict, cfg: dict, *, include_vpn: bool = True,
                 public_only: bool = True) -> list[str]:
    """Ports clients (and Let's Encrypt) must reach, as 'PORT/proto'."""
    out: list[str] = []
    if "cert" in needs(data, cfg):
        out.append("80/tcp")  # http-01 challenge for issue + renewal
    for ib in xc.inbounds(cfg):
        if public_only and xc.is_loopback(ib.get("listen")):
            continue
        if str(ib.get("listen") or "").startswith(("@", "/")):
            continue
        settings = ib.get("settings") or {}
        stream = ib.get("streamSettings") or {}
        transport = stream.get("method") or stream.get("network")
        protocol = ib.get("protocol")
        if transport == "masque" or protocol == "masque":
            alpn = (stream.get("tlsSettings") or {}).get("alpn") or []
            networks = (("tcp", "udp") if "h3" in alpn else ("tcp",)) if "h2" in alpn else ("udp",)
        elif transport in ("kcp", "mkcp", "quic", "hysteria") or protocol in ("wireguard", "hysteria"):
            networks = ("udp",)
        elif protocol in ("tunnel", "dokodemo-door", "shadowsocks"):
            networks = (settings.get("allowedNetwork") or settings.get("network") or
                        ("tcp,udp" if protocol == "shadowsocks" else "tcp"))
            if isinstance(networks, str):
                networks = networks.replace(" ", "").split(",")
        else:
            networks = ("tcp", "udp") if protocol == "socks" and settings.get("udp") else ("tcp",)
        # Adopted Xray configurations can reserve ranges as well as a single port.
        ports = str(ib.get("port") or "")
        if ports.startswith("env:"):
            ports = os.environ.get(ports[4:], "")
        for item in ports.split(","):
            match = re.fullmatch(r"\s*([0-9]{1,5})(?:\s*-\s*([0-9]{1,5}))?\s*", item)
            if match:
                first, last = int(match[1]), int(match[2] or match[1])
                if 1 <= first <= last <= 65535:
                    out.extend(f"{port}/{net}" for port in range(first, last + 1)
                               for net in networks if net in ("tcp", "udp"))
    for name in EXTERNAL_INBOUNDS:
        rec = service(data, cfg, name)
        if rec and rec.get("port") and (not public_only or not xc.is_loopback(rec.get("listen"))):
            protocol = "tcp" if name == "naive" else "udp"
            out.append(f"{rec['port']}/{protocol}")
    if include_vpn:
        out.extend(vpn.public_ports())
        out.extend(tunnels.public_ports())
    seen: set[str] = set()
    return [x for x in out if not (x in seen or seen.add(x))]
