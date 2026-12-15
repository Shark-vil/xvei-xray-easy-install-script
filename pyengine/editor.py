"""Changes to config.json (and the xvei state). Each returns True when
something changed; the caller then stages the config for lib/apply.sh.

`data` is the xvei state, `cfg` the config.json being changed. Everything
works on whatever is in config.json - inbounds, outbounds and rules added by
hand are listed, linked, used and removed like the ones xvei added.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket

import inbounds as ibmod
import naiveconf
import outbounds as obmod
import proxylinks
import reality
import routing
import sites
import state as st
import util
import vaydns
import vkturn
import vpn
import xrayconf as xc
import xdns


# lib/hysteria2.sh touches this when xvei itself set up Hysteria2
HY2_MARKER = "/var/lib/xvei/managed/hysteria2"


def _used_ports(data: dict, cfg: dict) -> set[int]:
    ports = xc.used_ports(cfg)
    for name in st.SERVICES + vkturn.KINDS:
        rec = st.service(data, cfg, name)
        if rec:
            ports |= {rec[k] for k in ("port", "socks_port", "local_port", "native_port")
                      if isinstance(rec.get(k), int)}
    return ports


def _port_owner(cfg: dict, port: int) -> str:
    return next((x.get("tag") or "?" for x in xc.inbounds(cfg) if xc.port_of(x) == port), "?")


def _ensure_domain(data: dict, domain: str | None = None, email: str | None = None) -> None:
    if domain is not None:
        naiveconf.validate_domain(domain)
        if data.get("domain") and data["domain"] != domain:
            util.die("a different domain is already configured; change it with set-meta first")
    if data.get("domain"):
        return
    dom = domain or util.prompt("Domain from your DNS provider (e.g. vpn.example.org, A record pointing here)")
    naiveconf.validate_domain(dom)
    data["domain"] = dom
    if not data.get("email"):
        data["email"] = email or (f"admin@{dom}" if domain else util.prompt("Your contact email for Let's Encrypt", f"admin@{dom}"))
    data["cert"]["mode"] = "letsencrypt"
    data["cert"]["fullchain"] = f"/etc/letsencrypt/live/{dom}/fullchain.pem"
    data["cert"]["privkey"] = f"/etc/letsencrypt/live/{dom}/privkey.pem"


def _free_socket(cfg: dict, base: str) -> str:
    taken = {str(x.get("listen")) for x in xc.inbounds(cfg)}
    sock, n = base, 2
    while sock in taken:
        sock, n = f"{base}-{n}", n + 1
    return sock


def _is_catch_all(fb: dict) -> bool:
    return not any(k in fb for k in ("path", "alpn", "name"))


# ---- inbounds ---------------------------------------------------------------

def _new_record(data: dict, cfg: dict, itype: str, opts: dict) -> dict:
    """Everything needed to build the new inbound: tag, credentials, ports..."""
    tag = opts.get("tag") or ibmod.default_tag(itype)
    if tag in vpn.MODES and vpn.load(tag):
        util.die(f"tag {tag!r} belongs to a VPN; choose another with --tag")
    if tag in xc.tags(cfg) or tag in data["owned"]["inbounds"]:
        util.die(f"tag {tag!r} is already used in config.json (pick another with --tag)")
    if itype in st.EXTERNAL_INBOUNDS and st.service(data, cfg, itype):
        util.die(f"{itype} is already set up ({data[itype]['tag']}); remove it first")
    if (itype == "hysteria2" and os.path.exists("/etc/hysteria/config.yaml")
            and not os.path.exists(HY2_MARKER)):
        util.die("Hysteria2 is already configured on this server outside xvei "
                 "(/etc/hysteria/config.yaml); xvei will not overwrite it")
    if itype == "masque" and util.have("xray"):
        version = util.run(["xray", "version"], check=False)
        match = re.match(r"Xray (\d+)\.(\d+)\.(\d+)\b", version.stdout)
        if not match or tuple(map(int, match.groups())) < (26, 10, 31):
            util.die("MASQUE over HTTP/2 needs Xray 26.10.31 or newer; update Xray first")
    if itype in st.TLS_TYPES or itype == "naive":
        _ensure_domain(data, opts.get("domain"), opts.get("email"))
    ib: dict = {"type": itype, "tag": tag, "uuid": util.new_uuid(),
                "email": data.get("email") or "user@xvei"}
    used = _used_ports(data, cfg)
    naive = st.service(data, cfg, "naive") or {}

    if itype == "vless-tls":
        if naive.get("port") == 443:
            util.die("port 443/tcp is already used by NaiveProxy")
        if 443 in xc.used_ports(cfg):
            util.die(f"port 443 is already used by {_port_owner(cfg, 443)}")
        ib["port"] = 443
    elif itype in st.FALLBACK_TYPES:
        if not xc.terminator(cfg):
            if naive.get("port") == 443:
                util.die("port 443/tcp is already used by NaiveProxy")
            util.die(f"{itype} rides the fallbacks of a TLS inbound on :443; "
                     "add vless-tls first")
        if itype != "trojan-tcp":
            ib["ws_path"] = util.token(12)
        if itype.startswith("trojan"):
            ib["password"] = util.token(16)
    elif itype in ("vless-tcp-reality", "vless-xhttp-reality"):
        default_port = "443" if 443 not in used else "8443"
        port = util.port("REALITY listen port", default_port, opts.get("port"))
        if port in used:
            util.die(f"port {port} is already used by {_port_owner(cfg, port)}")
        dest_in = opts.get("dest") or util.prompt(
            "Masquerade site (SNI to borrow)", reality.DEFAULT_DESTS[0])
        dest, name = reality.normalize_dest(dest_in)
        if name == (data.get("domain") or "").lower():
            util.die("REALITY target must differ from this server's domain")
        priv, pub = reality.gen_keypair()
        ib.update(port=port, dest=dest, server_names=[name],
                  private_key=priv, public_key=pub,
                  short_ids=[reality.gen_short_id()], email=tag)
        if itype == "vless-xhttp-reality":
            ib["xhttp_path"] = util.token(12)
    elif itype == "vless-xhttp-tls":
        ib["xhttp_path"] = util.token(12)
        if not xc.terminator(cfg):
            if naive.get("port") == 443:
                util.die("port 443/tcp is already used by NaiveProxy")
            if 443 in xc.used_ports(cfg):
                util.die(f"port 443 is used by {_port_owner(cfg, 443)}, which has no "
                         "fallbacks to carry XHTTP")
            ib["standalone"] = True
            ib["port"] = 443
    elif itype == "shadowsocks":
        port = util.port("Shadowsocks port", 5465, opts.get("port"))
        if port == 53 and any(st.service(data, cfg, kind) for kind in st.DNS_INBOUNDS):
            util.die("port 53/udp is already used by a DNS tunnel")
        if port in used:
            util.die(f"port {port} is already used by {_port_owner(cfg, port)}")
        method = opts.get("method") or util.choose(
            "Encryption method",
            [(m, m) for m in ibmod.SS_METHODS], ibmod.SS_METHODS[0])
        if method not in ibmod.SS_METHODS:
            util.die("unsupported Shadowsocks method")
        size = 32 if method in ("2022-blake3-aes-256-gcm", "2022-blake3-chacha20-poly1305") else 16
        ib.update(port=port, method=method, password=util.rand_password(size))
    elif itype == "hysteria2":
        port = util.port("Hysteria2 UDP port", 443, opts.get("port"))
        if port == (st.service(data, cfg, "turnable") or {}).get("port"):
            util.die(f"port {port}/udp is already used by Turnable")
        if port == 53 and any(st.service(data, cfg, kind) for kind in st.DNS_INBOUNDS):
            util.die("port 53/udp is already used by a DNS tunnel")
        socks_port = 10808
        while socks_port in used:
            socks_port += 1
        ib.update(port=port, socks_port=socks_port,
                  password=util.rand_password(16),
                  up_mbps=int(opts.get("up_mbps") or 0),
                  down_mbps=int(opts.get("down_mbps") or 0))
    elif itype == "turnable":
        util.warn("Turnable is UNSTABLE and NOT anonymous: VK relays the traffic "
                  "and sees this server's real IP address; VK can break it at any time.")
        port = util.port("Turnable UDP port", 56000, opts.get("port"))
        if port == 53 and any(st.service(data, cfg, kind) for kind in st.DNS_INBOUNDS):
            util.die("port 53/udp is already used by a DNS tunnel")
        if port in used:
            util.die(f"port {port} already used")
        raw = opts.get("dest") or util.prompt(
            "VK call link or ID (any public https://vk.com/call/join/... link)")
        call_id = raw.strip().rstrip("/").split("/call/join/")[-1].split("?")[0]
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,}", call_id):
            util.die("not a VK call link or ID")
        local_port = 10900
        while local_port in used:
            local_port += 1
        ib.update(port=port, call_id=call_id, local_port=local_port,
                  turnable_uuid=util.new_uuid(), peers=5)
    elif itype in vkturn.KINDS:
        occupied = set(st.public_ports(data, cfg, public_only=False))
        vkturn.configure(ib, occupied, opts.get("port"), opts.get("dest")
                         or util.prompt("VK call link (https://vk.com/call/join/...)"))
    elif itype in st.DNS_INBOUNDS:
        if opts.get("port") not in (None, xdns.PORT):
            util.die("DNS delegation requires UDP port 53")
        for kind in st.DNS_INBOUNDS:
            rec = st.service(data, cfg, kind)
            if rec:
                util.die(f"port 53/udp is already assigned to {kind} ({rec['tag']}); remove that tunnel first")
        if "53/udp" in st.public_ports(data, cfg, public_only=False):
            util.die("port 53/udp is already assigned to another inbound or VPN")
        configure = vaydns.configure if itype == vaydns.KIND else xdns.configure
        configure(ib, data, opts)
    elif itype in ("socks-local", "https-proxy", "masque"):
        socks = itype == "socks-local"
        host, default = ("127.0.0.1", 1080) if socks else ("0.0.0.0", 8443)
        assigned = st.public_ports(data, cfg, public_only=False)
        for port in [opts["port"]] if opts.get("port") is not None else range(default, 65536):
            if not 1 <= port <= 65535 or port in (80, 8080, 8081) or f"{port}/tcp" in assigned:
                reason = "reserved or already configured"
            else:
                try:
                    with socket.socket() as test_socket:
                        test_socket.bind((host, port))
                    break
                except OSError as exc:
                    reason = str(exc)
            if opts.get("port") is not None:
                util.die(f"cannot use {host}:{port}/tcp: {reason}; choose another port")
        else:
            util.die(f"no available TCP port for {itype}")
        ib.update(port=port, password=util.token(24))
        if itype == "masque":
            used_networks = [ipaddress.ip_interface(addr).network for inbound in xc.inbounds(cfg)
                             if inbound.get("protocol") == "masque"
                             for addr in (inbound.get("settings") or {}).get("address", [])]
            free = next((net for net in ipaddress.ip_network("198.18.0.0/15").subnets(new_prefix=24)
                         if all(not net.overlaps(taken) for taken in used_networks)), None)
            if free is None:
                util.die("no free IPv4 tunnel subnet for MASQUE")
            ib["tunnel_address"] = f"{next(free.hosts())}/{free.prefixlen}"
    elif itype == "naive":
        naiveconf.validate_domain(data.get("domain"))
        tcp_ports = xc.used_ports(cfg)
        default_port = 443 if 443 not in tcp_ports else 8443
        while default_port in tcp_ports or f"{default_port}/tcp" in vpn.public_ports():
            default_port += 1
        port = util.port("NaiveProxy HTTPS port", default_port, opts.get("port"))
        if not 1 <= port <= 65535 or port in (80, 8080, 8081):
            util.die("NaiveProxy needs a TCP port in 1–65535 other than 80, 8080 or 8081")
        if port in tcp_ports:
            util.die(f"port {port}/tcp is already used by {_port_owner(cfg, port)}")
        socks_port = 10808
        while socks_port in used or socks_port == port:
            socks_port += 1
        ib.update(port=port, socks_port=socks_port, password=util.token(24))
    else:
        util.die(f"unknown inbound type {itype!r}")
    if ib.get("port") and itype not in vkturn.KINDS:
        protocols = {"udp"} if itype in ("hysteria2", "turnable") else {"tcp"}
        if itype == "shadowsocks":
            protocols.add("udp")
        reserved = vpn.public_ports()
        for protocol in sorted(protocols):
            port = f"{ib['port']}/{protocol}"
            if port in reserved:
                util.die(f"{port} is assigned to {reserved[port]}; move it with xvei vpn port or choose another inbound port")
        if "udp" in protocols and any(ib["port"] == (st.service(data, cfg, k) or {}).get("port")
                                      for k in vkturn.KINDS):
            util.die(f"port {ib['port']}/udp is already used by vk-turn-proxy; choose another port")
    return ib


def add_inbound(data: dict, cfg: dict, itype: str, **opts) -> bool:
    if itype not in st.INBOUND_TYPES:
        util.die(f"unknown inbound type {itype!r}; one of {', '.join(st.INBOUND_TYPES)}")
    mode = opts.get("mode")
    if mode and itype not in st.SERVICES:
        util.die("--mode only applies to Hysteria2, NaiveProxy and Turnable")
    if itype in st.SERVICES:
        mode = mode or "xray"
    if itype in st.FALLBACK_TYPES and not xc.terminator(cfg):
        add_inbound(data, cfg, "vless-tls", domain=opts.get("domain"), email=opts.get("email"))
    ib = _new_record(data, cfg, itype, opts)
    obj = ibmod.build(ib, data) if mode != "native" and itype not in st.DNS_INBOUNDS else None

    if itype in ibmod.SOCKETS and not ib.get("standalone"):
        sock = _free_socket(cfg, ibmod.SOCKETS[itype])
        obj["listen"] = sock
        fbs = xc.terminator(cfg)["settings"]["fallbacks"]
        if itype == "trojan-tcp":
            # Trojan takes over the catch-all and falls back to where it went
            catch = next((f for f in fbs if _is_catch_all(f)), None)
            if catch and str(catch.get("dest", "")).startswith(("@", "/")):
                util.die(f"the catch-all fallback already goes to {catch['dest']}")
            obj["settings"]["fallbacks"] = [{"dest": catch["dest"] if catch else 8080, "xver": 0}]
            if catch:
                catch["dest"] = sock
            else:
                fbs.append({"dest": sock, "xver": 0})
        else:
            path = "/" + (ib.get("ws_path") or ib.get("xhttp_path"))
            fbs.insert(0, {"path": path, "dest": sock, "xver": 0})

    if obj is not None:
        if not xc.inbounds(cfg) and not xc.outbounds(cfg):
            for key, value in xc.skeleton().items():
                cfg.setdefault(key, value)
        cfg.setdefault("inbounds", []).append(obj)
    data["owned"]["inbounds"][ib["tag"]] = itype
    if itype == "hysteria2":
        data["hysteria2"] = {k: ib[k] for k in (
            "tag", "port", "socks_port", "password", "up_mbps", "down_mbps")}
    elif itype == "turnable":
        data["turnable"] = {k: ib.get(k) for k in (
            "tag", "port", "call_id", "local_port", "turnable_uuid", "peers", "uuid")}
    elif itype == "naive":
        data["naive"] = {k: ib[k] for k in ("tag", "port", "socks_port", "password")}
    elif itype in st.DNS_INBOUNDS:
        data[itype] = {**ib, "mode": "native"}
    elif itype in vkturn.KINDS:
        data[itype] = ib
    if itype in st.SERVICES:
        data[itype]["mode"] = mode
        if itype == "turnable" and mode == "native":
            _turnable_native_port(data, cfg, data[itype])
    util.ok(f"added inbound {ib['tag']} ({itype})")
    return True


def choose_service_mode() -> str:
    return util.choose("Route traffic", [
        ("xray", "Through Xray"),
        ("native", "Standalone, direct from this server"),
    ], "xray")


def _turnable_native_port(data: dict, cfg: dict, rec: dict) -> None:
    if not rec.get("native_port"):
        used = _used_ports(data, cfg)
        port = 10950
        while port in used:
            port += 1
        rec["native_port"] = port


def set_inbound_mode(data: dict, cfg: dict, tag: str, mode: str) -> bool:
    for kind in st.SERVICES:
        rec = st.service(data, cfg, kind)
        if rec and rec["tag"] == tag:
            break
    else:
        util.die(f"{tag!r} is not a managed Hysteria2, NaiveProxy or Turnable inbound")
    if mode == rec.get("mode", "xray"):
        return False
    if mode == "native":
        rules = xc.rule_users(cfg, inbound=tag)
        if rules:
            util.die(f"remove Xray rules referencing {tag!r} first: {', '.join(map(str, rules))}")
        old = xc.find_inbound(cfg, tag)
        if kind == "turnable":
            clients = (old.get("settings") or {}).get("clients") or []
            if not clients or not clients[0].get("id"):
                util.die(f"cannot find the original Turnable VLESS client for {tag!r}")
            rec["uuid"] = clients[0]["id"]
            _turnable_native_port(data, cfg, rec)
        cfg["inbounds"].remove(old)
    else:
        if tag in xc.tags(cfg):
            util.die(f"tag {tag!r} is already in use in Xray")
        used = xc.used_ports(cfg)
        field = "local_port" if kind == "turnable" else "socks_port"
        if rec[field] in used:
            util.die(f"backend port {rec[field]} is already in use in Xray")
        if not xc.outbounds(cfg):
            for key, value in xc.skeleton().items():
                cfg.setdefault(key, value)
        cfg.setdefault("inbounds", []).append(ibmod.build({"type": kind, **rec}, data))
    rec["mode"] = mode
    return True


def remove_inbound(data: dict, cfg: dict, tag: str) -> bool:
    for kind in st.EXTERNAL_INBOUNDS:
        rec = st.service(data, cfg, kind)
        if rec and rec["tag"] == tag and rec.get("mode") == "native":
            data[kind] = None
            data["owned"]["inbounds"].pop(tag, None)
            util.ok(f"removed inbound {tag}")
            return True
    ib = xc.find_inbound(cfg, tag)
    if ib is None:
        util.die(f"no inbound tagged {tag!r} in config.json")
    used = xc.rule_users(cfg, inbound=tag)
    if used:
        util.die(f"routing rule(s) {', '.join(map(str, used))} use inbound {tag!r}; "
                 "remove them first")
    own_fbs = (ib.get("settings") or {}).get("fallbacks") or []
    riders = [x.get("tag") or "?" for x in xc.inbounds(cfg) if x is not ib
              and any(str(f.get("dest")) == str(x.get("listen")) for f in own_fbs)]
    if riders:
        util.die(f"remove {', '.join(riders)} first (they ride {tag}'s fallbacks)")
    # fallbacks that hand traffic to it: drop them; a catch-all that Trojan took
    # over goes back to where Trojan itself fell back to
    dests = {str(ib.get("listen") or ""), str(ib.get("port") or "")} - {""}
    own_catch = next((f.get("dest") for f in own_fbs if _is_catch_all(f)), None)
    for x in xc.inbounds(cfg):
        fbs = (x.get("settings") or {}).get("fallbacks")
        if not isinstance(fbs, list):
            continue
        for f in list(fbs):
            if str(f.get("dest")) in dests:
                if _is_catch_all(f) and own_catch is not None:
                    f["dest"] = own_catch
                else:
                    fbs.remove(f)
    cfg["inbounds"] = [x for x in xc.inbounds(cfg) if x is not ib]
    data["owned"]["inbounds"].pop(tag, None)
    for name in st.SERVICES + vkturn.KINDS:
        if (data.get(name) or {}).get("tag") == tag:
            data[name] = None
    util.ok(f"removed inbound {tag}")
    return True


def sync_cert(data: dict, cfg: dict) -> bool:
    """Point xvei's TLS inbounds at the certificate in the state (after it was
    issued, replaced by a self-signed one, or the domain changed)."""
    fc, pk = data["cert"].get("fullchain"), data["cert"].get("privkey")
    if not fc or not pk:
        return False
    changed = False
    for tag in st.owned_present(data, cfg):
        tls = ((xc.find_inbound(cfg, tag).get("streamSettings") or {}).get("tlsSettings"))
        if isinstance(tls, dict) and "certificates" in tls:
            want = [{"certificateFile": fc, "keyFile": pk}]
            if tls["certificates"] != want:
                tls["certificates"] = want
                changed = True
    return changed


def inbound_clients(data: dict, cfg: dict, tag: str) -> list:
    ib = xc.find_inbound(cfg, tag)
    if not ib or ib.get("protocol") not in ("vless", "vmess", "trojan") or st.owned_type(data, tag) in ("turnable", *vkturn.KINDS):
        util.die("client management requires a VLESS, VMess or Trojan inbound")
    settings = ib.setdefault("settings", {})
    return settings.setdefault("users" if "users" in settings else "clients", [])


def change_client(data: dict, cfg: dict, tag: str, name: str, remove: bool = False) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_.@+-]{1,64}", name):
        util.die("client name must contain 1-64 letters, digits or _.@+-")
    clients = inbound_clients(data, cfg, tag)
    matches = [c for c in clients if c.get("email") == name]
    if remove:
        if len(matches) != 1:
            util.die("client name must match exactly one user")
        if any(name in r.get("user", []) for r in cfg.get("routing", {}).get("rules", [])):
            util.die("remove routing rules referencing this user first")
        clients.remove(matches[0])
    else:
        if matches:
            util.die("client already exists")
        ib = xc.find_inbound(cfg, tag)
        client = {"email": name}
        if ib["protocol"] == "trojan":
            client["password"] = util.rand_password(24)
        else:
            client["id"] = util.new_uuid()
            if clients and clients[0].get("flow"):
                client["flow"] = clients[0]["flow"]
            elif not clients and st.owned_type(data, tag) in ("vless-tcp-reality", "vless-tls"):
                client["flow"] = "xtls-rprx-vision"
        clients.append(client)
    return True


# ---- outbounds --------------------------------------------------------------

def set_builtin(data: dict, cfg: dict, name: str, on: bool) -> bool:
    """xvei's own WARP / TOR: an outbound in config.json plus the service."""
    if name not in ("warp", "tor"):
        util.die("must be 'warp' or 'tor'")
    tag = st.builtin_tag(name)
    present = xc.find_outbound(cfg, tag) is not None
    if on:
        if present:
            if data["owned"][name]:
                return False
            util.die(f"config.json already has an outbound {tag!r} (not set up by xvei); "
                     f"use it directly, as {tag}")
        cfg.setdefault("outbounds", []).append(obmod.builtin(name))
        data["owned"][name] = True
        util.ok(f"enabled {name.upper()} (outbound {tag})")
        return True
    if not present:
        was = data["owned"][name]
        data["owned"][name] = False
        return was
    if not data["owned"][name]:
        util.die(f"{tag} was not set up by xvei; to delete it: xvei remove-outbound {tag}")
    return remove_outbound(data, cfg, tag)


def _next_tag(cfg: dict, proto: str) -> str:
    proto = {"shadowsocks": "ss"}.get(proto, proto)
    taken = xc.tags(cfg)
    n = 1
    while f"{proto}{n}" in taken:
        n += 1
    return f"{proto}{n}"


def add_custom_outbound(data: dict, cfg: dict, link: str, tag: str | None = None) -> bool:
    ob, name = proxylinks.parse(link)
    for o in xc.outbounds(cfg):
        if {k: v for k, v in o.items() if k != "tag"} == ob:
            util.warn(f"this outbound is already in config.json as {o.get('tag')!r}")
            return False
    tag = tag or _next_tag(cfg, ob["protocol"])
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", tag):
        util.die("tag may only contain letters, digits, '_' and '-' (max 32)")
    if tag in xc.tags(cfg) or tag in ("warp", "tor"):
        util.die(f"tag {tag!r} is already taken")
    cfg.setdefault("outbounds", []).append({"tag": tag, **ob})
    if name:
        data["outbound_names"][tag] = name
    util.ok(f"added outbound {tag}: {proxylinks.describe(ob)}" + (f" ({name})" if name else ""))
    return True


def remove_outbound(data: dict, cfg: dict, tag: str) -> bool:
    obs = xc.outbounds(cfg)
    if not any(o.get("tag") == tag for o in obs):
        util.die(f"no outbound tagged {tag!r} in config.json")
    used = xc.rule_users(cfg, outbound=tag)
    if used:
        util.die(f"routing rule(s) {', '.join(map(str, used))} send traffic to {tag!r}; "
                 "remove them first")
    if obs[0].get("tag") == tag:
        util.warn(f"{tag} was the first outbound (Xray's default route); "
                  f"now it is {obs[1].get('tag') if len(obs) > 1 else 'none'}")
    cfg["outbounds"] = [o for o in obs if o.get("tag") != tag]
    for name in ("warp", "tor"):
        if tag == st.builtin_tag(name):
            data["owned"][name] = False
    data["outbound_names"].pop(tag, None)
    util.ok(f"removed outbound {tag}")
    return True


def tunnel_names(data: dict, cfg: dict) -> list[str]:
    """What may carry tunnelled traffic: xvei's WARP / TOR (by name) and every
    proxy outbound in config.json (by tag)."""
    names = [n for n in ("warp", "tor") if st.builtin_free(data, cfg, n)]
    mine = {st.builtin_tag(n) for n in names}
    names += [o["tag"] for o in xc.outbounds(cfg) if o.get("tag") and o["tag"] not in mine
              and o.get("protocol") not in xc.NOT_PROXIES]
    return names


def resolve_target(data: dict, cfg: dict, name: str) -> str:
    """Outbound tag for a target name; sets up xvei's WARP / TOR when named
    and missing, and "direct" / "block" when the config lacks them."""
    if name in ("warp", "tor"):
        tag = st.builtin_tag(name)
        if not xc.find_outbound(cfg, tag):
            set_builtin(data, cfg, name, True)
        return tag
    if name in ("direct", "block"):
        xc.ensure_outbound(cfg, name)
        return name
    if not xc.find_outbound(cfg, name):
        util.die(f"no outbound {name!r} in config.json")
    return name


# ---- routing ----------------------------------------------------------------

def rule_add(data: dict, cfg: dict, target: str, matchers: list[str]) -> bool:
    if not matchers:
        util.die("no matchers given")
    tag = resolve_target(data, cfg, target)
    changed = False
    for m in matchers:
        changed |= routing.add_matcher(cfg, tag, m)
    if changed:
        util.log(f"staged: {', '.join(matchers)} -> {tag}")
    return changed


def rule_remove(data: dict, cfg: dict, target: str, matchers: list[str]) -> bool:
    tag = st.builtin_tag(target) if target in ("warp", "tor") else target
    changed = False
    for m in matchers:
        if routing.remove_matcher(cfg, tag, m):
            changed = True
            util.ok(f"removed {m} from {tag}")
        else:
            util.warn(f"{m} is not sent to {tag} by a plain rule")
    return changed


def rule_delete(cfg: dict, number: int) -> bool:
    rules = xc.rules(cfg)
    if not 1 <= number <= len(rules):
        util.die(f"no rule #{number} (there are {len(rules)})")
    gone = rules.pop(number - 1)
    util.ok(f"deleted rule #{number}: {xc.describe_rule(gone)}")
    return True


def set_template(data: dict, cfg: dict, template: str, *, country_exit: str | None = None,
                 mode: str | None = None, tunnel: str | None = None) -> bool:
    """mode: "keep" (leave the exit rule), "direct" or "tunnel" (via `tunnel`)."""
    if template not in st.TEMPLATES:
        util.die(f"template must be one of {', '.join(st.TEMPLATES)}")
    tunnels = tunnel_names(data, cfg)

    def via(name: str | None, what: str) -> str:
        if name not in tunnels and name not in ("warp", "tor"):
            util.die(f"{what} --tunnel {'|'.join(tunnels) or 'warp|tor'}")
        return resolve_target(data, cfg, name)

    ce_tag = None
    if template in st.COUNTRY_TEMPLATES:
        if country_exit not in ["block", "warp", "tor"] + tunnels:
            util.die(f"country templates need --exit {'|'.join(['block'] + tunnels)} "
                     "(in-country traffic is never sent direct from the server "
                     "-- that would expose its real IP)")
        ce_tag = resolve_target(data, cfg, country_exit)
    if template == "popular":
        exit_tag = via(tunnel, "the 'popular' template sends everything outside the "
                               "popular list through a tunnel; it needs")
        xc.ensure_outbound(cfg, "direct")
    elif mode == "tunnel":
        exit_tag = via(tunnel, "tunnel mode needs")
    elif mode == "direct":
        exit_tag = resolve_target(data, cfg, "direct")
    else:
        exit_tag = "keep"
    changed = routing.apply_template(cfg, template, country_exit=ce_tag, exit=exit_tag)
    if changed:
        now = routing.detect(cfg)
        detail = f"everything else -> {now['exit'] or 'default route (first outbound)'}"
        if now["country_exit"]:
            detail = f"in-country -> {now['country_exit']}, {detail}"
        util.ok(f"template: {template}, {detail}")
    return changed


# ---- camouflage site ---------------------------------------------------------

def set_site(data: dict, cfg: dict, kind: str, proxy_url: str | None = None) -> bool:
    valid = {"auth", "blank", "404", "proxy"} | set(sites.STATIC_PRESETS)
    if kind not in valid:
        util.die(f"site must be one of: {', '.join(sorted(valid))}")
    site = data.setdefault("site", {"type": "auth", "proxy_url": ""})
    before = dict(site)
    site["type"] = kind
    if kind == "proxy":
        raw = proxy_url or util.prompt(
            "Upstream to proxy (preset name or URL)", "example")
        url = sites.resolve_proxy_url(raw)
        if not url or "://" not in url:
            util.die("invalid upstream URL")
        site["proxy_url"] = url
    else:
        site["proxy_url"] = ""
    changed = site != before
    if changed:
        tail = f" -> {site['proxy_url']}" if kind == "proxy" else ""
        util.ok(f"website: {kind}{tail}")
        if "cert" not in st.needs(data, cfg):
            util.warn("xvei has no TLS inbound here - the site only takes effect "
                      "once you add vless-tls / vless-xhttp-tls")
    return changed


# ---- interactive menus (driven from lib/menu.sh) -----------------------

def _item(name: str, detail: str = "", *, dim: bool = True, width: int = 16) -> None:
    """One list line: `    • name      detail`."""
    detail = util.paint(detail, util.DIM) if dim else detail
    print(f"    {util.SYM['bullet']} {util.paint(f'{name:<{width}}', util.BOLD)} {detail}".rstrip())


def _none() -> None:
    print(util.paint("    (none)", util.DIM))


def menu_site(data: dict, cfg: dict) -> bool:
    util.header("Website")
    cur = (data.get("site") or {}).get("type", "auth")
    opts = [
        ("auth", "HTTP Basic auth prompt to nowhere (default)"),
        ("blank", "Bare 'It works' page"),
        ("404", "Plain 404"),
    ]
    for name, title in sites.STATIC_PRESETS.items():
        opts.append((name, f"Static: {title}"))
    opts.append(("proxy", "Reverse-proxy a real site (presets or custom URL)"))
    kind = util.choose(f"Website (current: {cur})", opts + [("back", "Back")], "back")
    if kind == "back":
        return False
    proxy_url = None
    if kind == "proxy":
        pos = [(k, f"{k}  ({v})") for k, v in sites.PROXY_PRESETS.items()]
        pos.append(("custom", "Enter a custom URL"))
        pick = util.choose("Upstream", pos)
        proxy_url = util.prompt("URL") if pick == "custom" else pick
    return set_site(data, cfg, kind, proxy_url)


def _menu_rows(data: dict, cfg: dict, external: bool) -> list[tuple[str, str]]:
    services = {rec["tag"]: (kind, rec) for kind in st.EXTERNAL_INBOUNDS
                for rec in [st.service(data, cfg, kind)] if rec}
    if external:
        return [(tag, f"{kind} :{rec['port']} · route={rec.get('mode', 'xray')}")
                for tag, (kind, rec) in services.items()]
    return [(tag, detail) for tag, detail in st.inbound_rows(data, cfg)
            if tag not in vpn.MODES and tag not in services]


def _list_inbounds(data: dict, cfg: dict, external: bool = False) -> None:
    ibs = _menu_rows(data, cfg, external)
    if not ibs:
        _none()
    for tag, detail in ibs:
        own = st.owned_type(data, tag)
        _item(tag, detail
              + (f"   {util.SYM['sep']} xvei {own}" if own else ""))


_INBOUND_CHOICES = [
    ("vless-tls", "VLESS TLS (Vision, :443)"),
    ("vless-ws", "VLESS WebSocket (fallback on :443)"),
    ("vless-tcp-reality", "VLESS TCP + REALITY + Vision (no domain)"),
    ("vless-xhttp-reality", "VLESS XHTTP + REALITY (site masquerade, no domain)"),
    ("vless-xhttp-tls", "VLESS XHTTP + TLS certificate"),
    (xdns.KIND, "VLESS XDNS (DNS tunnel, UDP :53)"),
    (vaydns.KIND, "DNSTT / VayDNS (DNS tunnel to SSH, UDP :53)"),
    ("trojan-tcp", "Trojan (TCP, shares :443 via fallback, legacy)"),
    ("trojan-ws", "Trojan WebSocket (fallback on :443, legacy)"),
    ("vmess-ws", "VMess WebSocket (fallback on :443, legacy)"),
    ("shadowsocks", "Shadowsocks"),
    ("socks-local", "SOCKS5 (local, password protected)"),
    ("https-proxy", "HTTPS proxy (HTTP over TLS, requires a domain)"),
    ("masque", "MASQUE CONNECT-IP (HTTP/2 over TCP, requires a domain)"),
    ("hysteria2", "Hysteria2"),
    ("naive", "NaiveProxy (HTTPS, requires a domain)"),
    ("turnable", "Turnable via VK calls (UNSTABLE, NOT anonymous: VK sees the server IP)"),
    (vkturn.KINDS[0], "vk-turn-proxy (VLESS)"),
    (vkturn.KINDS[1], "vk-turn-proxy (WireGuard)"),
]


def menu_inbounds(data: dict, cfg: dict, external: bool = False) -> bool:
    while True:
        util.header("External services" if external else "Xray inbounds")
        _list_inbounds(data, cfg, external)
        print()
        act = util.choose("Action", [
            ("add", "Add service" if external else "Add inbound"),
        ] + ([("mode", "Change service routing mode")] if external else []) + (
            [("dns-route", "Change DNSTT / VayDNS backend")]
             if external and st.service(data, cfg, vaydns.KIND) else []) + [
            ("del", "Remove service" if external else "Remove inbound"),
            ("back", "Back"),
        ], "back")
        if act == "back":
            return False
        if act == "add":
            choices = [(kind, label) for kind, label in _INBOUND_CHOICES
                       if (kind in st.EXTERNAL_INBOUNDS) == external]
            itype = util.choose("Type", choices + [("back", "Back")], "back")
            mode = choose_service_mode() if itype in st.SERVICES else None
            if itype != "back" and add_inbound(data, cfg, itype, mode=mode):
                return True
        elif act == "mode":
            opts = [(rec["tag"], rec["tag"]) for kind in st.SERVICES
                    for rec in [st.service(data, cfg, kind)] if rec]
            tag = util.choose("Change mode for", opts + [("back", "Back")], "back")
            if tag != "back" and set_inbound_mode(data, cfg, tag, choose_service_mode()):
                return True
        elif act == "dns-route":
            rec = st.service(data, cfg, vaydns.KIND)
            backend = util.choose("DNSTT / VayDNS backend", [
                ("ssh", "SSH"), ("socks", "Xray SOCKS5"), ("back", "Back"),
            ], rec.get("backend", "ssh"))
            if backend == "back":
                continue
            default_port = 10808 if backend == "socks" else 22
            port = util.port("Local backend port", default_port,
                             rec.get("backend_port") if rec.get("backend") == backend else None)
            vaydns.set_backend(rec, backend, port)
            return True
        elif act == "del":
            opts = [(tag, tag) for tag, _ in _menu_rows(data, cfg, external) if tag != "(no tag)"]
            if not opts:
                continue
            tag = util.choose("Remove which", opts + [("back", "Back")], "back")
            if tag == "back":
                continue
            if not st.owned_type(data, tag) and not util.confirm(
                    f"{tag} was not added by xvei. Remove it from config.json? "
                    "Its clients stop working", default_yes=False):
                continue
            if remove_inbound(data, cfg, tag):
                return True


def _outbound_label(data: dict, o: dict) -> str:
    tag = o.get("tag") or "(no tag)"
    detail = xc.outbound_detail(o)
    name = data["outbound_names"].get(tag)
    for n in ("warp", "tor"):
        if tag == st.builtin_tag(n) and data["owned"][n]:
            name = f"xvei {n.upper()}"
    return f"{tag} ({detail})" + (f" {name}" if name else "")


def menu_outbounds(data: dict, cfg: dict) -> bool:
    while True:
        util.header("Outbounds")
        obs = xc.outbounds(cfg)
        if not obs:
            _none()
        for i, o in enumerate(obs):
            name = data["outbound_names"].get(o.get("tag"))
            extra = []
            if i == 0:
                extra.append(f"{util.SYM['back']} default route")
            for n in ("warp", "tor"):
                if o.get("tag") == st.builtin_tag(n) and data["owned"][n]:
                    extra.append(f"xvei {n.upper()}")
            if name:
                extra.append(name)
            _item(o.get("tag") or "(no tag)", xc.outbound_detail(o)
                  + (f"   {util.SYM['sep']} " + f" {util.SYM['sep']} ".join(extra) if extra else ""))
        print()
        acts = []
        for n in ("warp", "tor"):
            if st.builtin_free(data, cfg, n):
                on = st.builtin_on(data, cfg, n)
                acts.append((n, f"{'Disable' if on else 'Enable'} {n.upper()}"))
        acts.append(("add", "Add from share link (vless / vmess / trojan / ss / socks5 / http)"))
        if obs:
            acts.append(("del", "Remove an outbound"))
        acts.append(("back", "Back"))
        act = util.choose("Action", acts, "back")
        if act == "back":
            return False
        if act == "add":
            link = util.prompt("Share link")
            if not link:
                continue
            ob, _name = proxylinks.parse(link)
            tag = util.prompt("Tag (used in rules and templates)", _next_tag(cfg, ob["protocol"]))
            if add_custom_outbound(data, cfg, link, tag):
                return True
            continue
        if act == "del":
            tag = util.choose("Remove which", [(o["tag"], _outbound_label(data, o))
                                               for o in obs if o.get("tag")]
                              + [("back", "Back")], "back")
            if tag != "back" and remove_outbound(data, cfg, tag):
                return True
            continue
        if set_builtin(data, cfg, act, not st.builtin_on(data, cfg, act)):
            return True


def _target_options(data: dict, cfg: dict) -> list[tuple[str, str]]:
    opts = [(o["tag"], _outbound_label(data, o)) for o in xc.outbounds(cfg) if o.get("tag")]
    for n in ("warp", "tor"):
        if not xc.find_outbound(cfg, st.builtin_tag(n)):
            opts.append((n, f"{n.upper()} (xvei sets it up)"))
    return opts


def print_rules(cfg: dict) -> None:
    rules = xc.rules_view(cfg)
    if not rules:
        _none()
    arrow = util.paint(util.SYM["arrow"], util.CYAN)
    marks = routing.template_marks(rules)
    for i, r in enumerate(rules, 1):
        what, target = xc.rule_parts(r)
        note = ""
        if i - 1 in marks:
            note = f"template {marks[i - 1]}"
        elif i == len(rules) and routing.is_exit(r):
            note = "everything else"
        print(f"    {util.paint(f'{i:>2})', util.CYAN)} {what}  {arrow} "
              f"{util.paint(target, util.BOLD)}" + (util.paint(f"   ({note})", util.DIM) if note else ""))


def menu_rules(data: dict, cfg: dict) -> bool:
    while True:
        util.header("Routing rules")
        print(util.paint("  Checked top to bottom, the first matching rule wins. With no "
                         "match: the first outbound.", util.DIM))
        print_rules(cfg)
        print()
        acts = [("add", "Send domains / IPs to an outbound"),
                ("remove", "Stop sending a domain / IP to an outbound"),
                ("delete", "Delete a rule"),
                ("back", "Back")]
        act = util.choose("Action", acts, "back")
        if act == "back":
            return False
        if act == "delete":
            raw = util.prompt("Rule number (empty = back)")
            if raw.isdigit() and rule_delete(cfg, int(raw)):
                return True
            continue
        if act == "add":
            target = util.choose("Outbound", _target_options(data, cfg) + [("back", "Back")], "back")
            if target == "back":
                continue
            val = util.prompt("Matcher (e.g. geosite:openai, domain:example.com, geoip:de, 1.2.3.0/24)")
            if val and rule_add(data, cfg, target, [val]):
                return True
            continue
        pool = [(o["tag"], o["tag"]) for o in xc.outbounds(cfg)
                if o.get("tag") and routing.matchers_for(cfg, o["tag"])]
        if not pool:
            util.warn("no plain domain / IP rules to take matchers from")
            continue
        target = util.choose("Outbound", pool + [("back", "Back")], "back")
        if target == "back":
            continue
        val = util.choose("Matcher", [(m, m) for m in routing.matchers_for(cfg, target)]
                          + [("back", "Back")], "back")
        if val != "back" and rule_remove(data, cfg, target, [val]):
            return True


def _tunnel_options(data: dict, cfg: dict) -> list[tuple[str, str]]:
    names = {"warp": "WARP (Cloudflare)", "tor": "TOR"}
    opts = []
    for n in tunnel_names(data, cfg):
        o = xc.find_outbound(cfg, n)
        opts.append((n, names.get(n) or (_outbound_label(data, o) if o else n)))
    return opts


def menu_template(data: dict, cfg: dict) -> bool:
    util.header("Routing template")
    now = routing.detect(cfg)
    print(util.paint(f"  Now: {now['template']}"
                     + (f", in-country -> {now['country_exit']}" if now["country_exit"] else "")
                     + f", everything else -> {now['exit'] or 'default route (first outbound)'}",
                     util.DIM))
    template = util.choose("Template", [
        ("russia", "Russia (geoip:ru + category-ru -> tunnel/block, never direct)"),
        ("iran", "Iran (geoip:ir + category-ir -> tunnel/block, never direct)"),
        ("china", "China (geoip:cn + geosite:cn -> tunnel/block, never direct)"),
        ("popular", "Popular direct (YouTube/Instagram/... direct, rest via a tunnel)"),
        ("none", "None"),
        ("back", "Back"),
    ], "back")
    if template == "back":
        return False
    tunnels = _tunnel_options(data, cfg)
    default_tunnel = now["exit"] if now["exit"] in dict(tunnels) else (tunnels[0][0] if tunnels else "")

    if template == "popular":
        tunnel = util.choose("Tunnel for everything outside the popular list", tunnels,
                             default_tunnel)
        return set_template(data, cfg, template, tunnel=tunnel)

    country_exit = None
    if template in st.COUNTRY_TEMPLATES:
        cur = now["country_exit"] if now["country_exit"] in dict(tunnels) else "block"
        country_exit = util.choose("In-country traffic exits via",
                                   tunnels + [("block", "Block outright")], cur)
    mode = util.choose("Everything else", [
        ("keep", f"Keep as is (now: {now['exit'] or 'default route'})"),
        ("direct", "Direct"),
        ("tunnel", "Through a tunnel (WARP / TOR / an outbound)"),
    ], "keep")
    tunnel = None
    if mode == "tunnel":
        tunnel = util.choose("Tunnel", tunnels, default_tunnel)
    return set_template(data, cfg, template, country_exit=country_exit, mode=mode, tunnel=tunnel)
