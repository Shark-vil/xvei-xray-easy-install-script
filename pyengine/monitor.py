"""Health checks and notifications for manual runs and root's cron."""
from __future__ import annotations

import fcntl
import json
import os
import re
import socket
import subprocess
from functools import partial
from html import escape
from urllib.parse import quote, urlsplit

import state as st
import util
import vpn
import xrayconf as xc
import xdns
import vaydns

CONFIG = "/etc/xvei/monitor.json"
RUNTIME = "/var/lib/xvei/monitor"
DEFAULTS = {
    "auto_repair": False,
    "probe_url": "https://example.com/",
    "discord_webhook": "",
    "telegram_token": "",
    "telegram_chat_id": "",
}


def _run(*args, input_text=None, timeout=12):
    try:
        return subprocess.run(args, input=input_text, text=True, capture_output=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(args, 127, "")


def _curl(*options, url, proxy=None):
    # Keep proxy credentials and webhook URLs out of the process command line.
    config = "url = " + json.dumps(url, ensure_ascii=False) + "\n"
    if proxy:
        config += "proxy = " + json.dumps(proxy, ensure_ascii=False) + '\nnoproxy = ""\n'
    else:
        config += 'noproxy = "*"\n'
    return _run("curl", "-q", "--config", "-", "--silent", "--connect-timeout", "4",
                "--max-time", "8", *options, input_text=config)


def _http(url, expected, proxy=None, options=()):
    args = ("--output", "/dev/null", "--write-out", "%{http_code}", *options)
    res = _curl(*args, url=url, proxy=proxy)
    if res.returncode:
        res = _curl(*args, url=url, proxy=proxy)
    if res.returncode:
        reason = {5: "proxy DNS", 6: "DNS", 7: "connection refused or unreachable",
                  28: "timeout", 35: "TLS handshake", 60: "certificate rejected",
                  97: "proxy handshake or authentication"}.get(res.returncode, "request failed")
        return False, f"{reason} (curl {res.returncode})"
    return res.stdout in expected, f"HTTP {res.stdout}"


def _unit(name):
    res = _run("systemctl", "is-active", name)
    return res.returncode == 0, res.stdout.strip() or "status unavailable"


def _listener(port, proto):
    res = _run("ss", "-H", "-ltn" if proto == "tcp" else "-lun")
    if res.returncode:
        return False, f"could not inspect {proto.upper()} listeners"
    seen = any(len(row) > 3 and row[3].rsplit(":", 1)[-1] == str(port)
               for row in map(str.split, res.stdout.splitlines()))
    return seen, f"{port}/{proto} " + ("listening" if seen else "has no listener")


def _certificate(path):
    if _run("openssl", "x509", "-in", path, "-noout", "-checkend", "0").returncode:
        return False, "expired or unreadable certificate"
    if _run("openssl", "x509", "-in", path, "-noout", "-checkend", "604800").returncode:
        return False, "certificate expires within 7 days"
    return True, "valid for more than 7 days"


def _warp():
    res = _run("docker", "inspect", "--format", "{{.State.Status}}", "warp-xray")
    status = res.stdout.strip() or "container unavailable"
    return res.returncode == 0 and status == "running", status


def _vpn_container(kind, name):
    fmt = '{{index .Config.Labels "org.xvei.vpn"}} {{.State.Status}}'
    res = _run("docker", "inspect", "-f", fmt, name)
    owner, _, status = (res.stdout or "").strip().partition(" ")
    if res.returncode or owner != kind or not status:
        return False, "managed container unavailable"
    return status == "running", status


def _xdns_container(listen):
    fmt = '{{index .Config.Labels "org.xvei.service"}} {{.State.Status}}'
    res = _run("docker", "inspect", "-f", fmt, xdns.CONTAINER)
    owner, _, status = (res.stdout or "").strip().partition(" ")
    if res.returncode or owner != "xdns" or not status:
        return False, "managed container unavailable"
    if status != "running":
        return False, status
    binding = _run("docker", "port", xdns.CONTAINER, f"{xdns.INNER_PORT}/udp")
    if binding.returncode or binding.stdout.splitlines() != [f"{listen}:53"]:
        return False, f"UDP 53 is not published on {listen}"
    return True, f"running on {listen}:53/udp"


def _restart_xdns():
    try:
        with open(xdns.LOCK, "a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            label = '{{index .Config.Labels "org.xvei.service"}}'
            res = _run("docker", "inspect", "-f", label, xdns.CONTAINER)
            if res.returncode == 0 and res.stdout.strip() == "xdns":
                _run("docker", "restart", xdns.CONTAINER, timeout=20)
    except OSError:
        pass


def _proxy_address(outbound, server):
    scheme = "socks5h" if outbound["protocol"] == "socks" else "http"
    if scheme == "http" and (outbound.get("streamSettings") or {}).get("security") == "tls":
        scheme = "https"
    users = server.get("users") or []
    auth = ""
    if users:
        user = quote(users[0].get("user", ""), safe="")
        password = quote(users[0].get("pass", ""), safe="")
        auth = f"{user}:{password}@"
    address = server["address"]
    if ":" in address and not address.startswith("["):
        address = f"[{address}]"
    return f"{scheme}://{auth}{address}:{server['port']}"


def _routed_outbounds(cfg):
    outbounds = xc.outbounds(cfg)
    routing = cfg.get("routing") or {}
    if routing.get("script"):
        # A Lua routing script can select outbound tags at runtime.
        return outbounds

    rules = xc.rules_view(cfg)
    tags = {rule["outboundTag"] for rule in rules if rule.get("outboundTag")}
    balancers = {rule["balancerTag"] for rule in rules
                 if not rule.get("outboundTag") and rule.get("balancerTag")}
    for balancer in routing.get("balancers") or []:
        if balancer.get("tag") not in balancers:
            continue
        if balancer.get("fallbackTag"):
            tags.add(balancer["fallbackTag"])
        prefixes = tuple(balancer.get("selector") or [])
        tags.update(out["tag"] for out in outbounds
                    if out.get("tag") and out["tag"].startswith(prefixes))

    by_tag = {out["tag"]: idx for idx, out in enumerate(outbounds) if out.get("tag")}
    pending = ([0] if outbounds else []) + [by_tag[tag] for tag in tags if tag in by_tag]
    routed = set()
    while pending:
        idx = pending.pop()
        if idx in routed:
            continue
        routed.add(idx)
        out = outbounds[idx]
        sockopt = (out.get("streamSettings") or {}).get("sockopt") or {}
        for tag in ((out.get("proxySettings") or {}).get("tag"), sockopt.get("dialerProxy")):
            if tag in by_tag:
                pending.append(by_tag[tag])
    return [out for idx, out in enumerate(outbounds) if idx in routed]


def _checks(data, cfg, probe_url):
    needs = st.needs(data, cfg)
    routed = _routed_outbounds(cfg)
    routed_tags = {out.get("tag") for out in routed}
    units = {}
    if "xray" in needs:
        units["Xray"] = "xray.service"
    if "naive" in needs or any(t in st.TLS_TYPES for t in st.owned_present(data, cfg).values()):
        units["nginx"] = "nginx.service"
    if "tor" in needs and st.builtin_tag("tor") in routed_tags:
        units["Tor"] = next((name for name in ("tor@default.service", "tor.service")
                             if _run("systemctl", "cat", name).returncode == 0), "tor.service")
    services = {"hysteria2": ("Hysteria2", "hysteria-server.service", "udp"),
                "naive": ("NaiveProxy", "xvei-naive.service", "tcp"),
                "turnable": ("Turnable", "turnable.service", "udp")}
    certificates = {}
    ports = {}
    for kind, (label, unit, proto) in services.items():
        rec = st.service(data, cfg, kind)
        if not rec:
            continue
        units[label] = unit
        ports[(rec["port"], proto)] = unit
        if kind == "turnable":
            native = rec.get("mode") == "native"
            backend = "xvei-turnable-socks.service" if native else "xray.service"
            if native:
                units["Turnable SOCKS5"] = backend
            ports[(rec["native_port"] if native else rec["local_port"], "tcp")] = backend
        if kind == "hysteria2":
            certificates["/etc/hysteria/cert.crt"] = "Hysteria2 certificate"
        elif kind == "naive":
            certificates["/etc/xray/certs/fullchain.pem"] = "NaiveProxy certificate"
    for ib in xc.inbounds(cfg):
        port = xc.port_of(ib)
        if port and (xc.is_public(ib) or st.owned_type(data, ib.get("tag", ""))):
            ports[(port, "tcp")] = "xray.service"
        tls = (ib.get("streamSettings") or {}).get("tlsSettings") or {}
        for cert in tls.get("certificates") or []:
            if cert.get("certificateFile"):
                certificates.setdefault(cert["certificateFile"], f"Certificate {ib.get('tag', port)}")
    for label, unit in units.items():
        yield label, partial(_unit, unit), None if label == "Xray" and data.get("adopted") else unit
    for (port, proto), unit in ports.items():
        repair = None if unit == "xray.service" and data.get("adopted") else unit
        yield f"Listener {port}/{proto}", partial(_listener, port, proto), repair
    if "warp" in needs and st.builtin_tag("warp") in routed_tags:
        yield "WARP container", _warp, "warp-xray"
    dns = st.service(data, cfg, xdns.KIND)
    if dns:
        yield "XDNS container", partial(_xdns_container, dns["listen"]), xdns.CONTAINER
        yield "XDNS listener", partial(xdns.listener, dns), None
        yield "XDNS delegation", partial(xdns.delegation, dns), None
    dns = st.service(data, cfg, vaydns.KIND)
    if dns:
        yield "VayDNS / DNSTT listener", partial(vaydns.listener, dns), None
        yield "VayDNS / DNSTT delegation", partial(xdns.delegation, dns), None
    good = {str(code) for code in range(200, 400)}
    for kind in vpn.MODES:
        profile = vpn.load(kind)
        if not profile:
            continue
        yield f"{kind} container", partial(_vpn_container, kind, vpn.container_name(kind)), None
        if profile.get("egress"):
            name = vpn.egress_name(kind, profile["egress"])
            yield f"{kind} egress", partial(_vpn_container, kind, name), None
            proxy = f"socks5h://127.0.0.1:{profile['socks_port']}"
            yield f"{kind} SOCKS5 path", partial(_http, probe_url, good, proxy), None
    for out in routed:
        if out.get("protocol") not in ("socks", "http"):
            continue
        for idx, server in enumerate((out.get("settings") or {}).get("servers") or [], 1):
            label = f"Proxy {out.get('tag', 'untagged')} #{idx}"
            if server.get("address") and server.get("port"):
                yield label, partial(_http, probe_url, good, _proxy_address(out, server)), None
    for kind in ("hysteria2", "naive", "turnable"):
        rec = st.service(data, cfg, kind)
        if not rec:
            continue
        native = rec.get("mode") == "native"
        port = rec.get("native_port") if kind == "turnable" and native else rec.get("socks_port")
        if port and (not native or kind == "turnable"):
            yield (f"{kind} SOCKS5 path", partial(_http, probe_url, good, f"socks5h://127.0.0.1:{port}"), None)
    for path, label in certificates.items():
        yield label, partial(_certificate, path), None
    site = data.get("site", {}).get("type")
    expected = {"auth": {"401"}, "404": {"404"}, "proxy": good}.get(site, {"200"})
    if "nginx" in units:
        yield "Website backend", partial(_http, "http://127.0.0.1:8080/", expected), None
    domain = data.get("domain")
    naive = st.service(data, cfg, "naive")
    web_ports = {naive["port"]} if naive else set()
    if xc.terminator(cfg):
        web_ports.add(443)
    if domain and "nginx" in units:
        for port in sorted(web_ports):
            opts = ("--connect-to", f"{domain}:{port}:127.0.0.1:{port}")
            cert = data.get("cert", {})
            if port == 443 and cert.get("mode") == "selfsigned" and cert.get("fullchain"):
                opts += ("--cacert", cert["fullchain"])
            yield f"HTTPS website :{port}", partial(_http, f"https://{domain}:{port}/",
                                                   expected, options=opts), None


def _settings():
    if not os.path.exists(CONFIG):
        return DEFAULTS.copy()
    if os.stat(CONFIG).st_mode & 0o077:
        util.die(f"{CONFIG} must be accessible only to root (chmod 600)")
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            settings = {**DEFAULTS, **json.load(fh)}
        if type(settings["auto_repair"]) is not bool:
            raise ValueError
        if any(not isinstance(settings[k], str) for k in DEFAULTS if k != "auto_repair"):
            raise ValueError
        if bool(settings["telegram_token"]) != bool(settings["telegram_chat_id"]):
            util.die(f"{CONFIG} requires both telegram_token and telegram_chat_id")
        probe = urlsplit(settings["probe_url"])
        if probe.scheme != "https" or not probe.hostname or probe.username is not None:
            raise ValueError
        webhook = settings["discord_webhook"]
        if webhook:
            url = urlsplit(webhook)
            if (url.scheme != "https" or url.netloc != "discord.com"
                    or not re.fullmatch(r"/api/(?:v\d+/)?webhooks/\d+/[\w.-]+", url.path)):
                raise ValueError
        return settings
    except (OSError, TypeError, ValueError):
        util.die(f"invalid monitoring configuration: {CONFIG}")


def _notify(settings, current, previous):
    delivered = {}
    telegram = settings["telegram_token"]
    chat_id = settings["telegram_chat_id"]
    channels = {
        "Discord": settings["discord_webhook"],
        "Telegram": f"https://api.telegram.org/bot{quote(telegram, safe=':')}/sendMessage"
                    if telegram and chat_id else "",
    }
    for name, url in channels.items():
        if not url:
            continue
        before = previous.get(name, {})
        delivered[name] = before
        if before == current:
            continue
        lines = [f"FAIL {key} — {detail}" for key, detail in sorted(current.items())]
        lines += [f"RECOVERED {key}" for key in sorted(before.keys() - current.keys())]
        title = f"xvei · {socket.gethostname()}"
        if name == "Discord":
            payload = {"embeds": [{"title": title, "description": "\n".join(lines)[:4000]}],
                       "allowed_mentions": {"parse": []}}
        else:
            body = "\n".join(lines)
            text = f"<b>{escape(title[:250])}</b>\n{escape(body[:3750])}"
            payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        # url and payload travel through stdin, including the bot token.
        config = "url = " + json.dumps(url) + "\n"
        config += "data-binary = " + json.dumps(json.dumps(payload)) + "\n"
        res = _run("curl", "-q", "--config", "-", "--noproxy", "*", "--silent", "--fail",
                   "--connect-timeout", "4", "--max-time", "8",
                   "--header", "Content-Type: application/json", input_text=config)
        if res.returncode:
            util.err(f"{name} notification failed (curl {res.returncode})")
        else:
            delivered[name] = current
    return delivered


def run(action):
    if action == "init":
        if os.path.exists(CONFIG):
            util.die(f"already exists: {CONFIG}")
        os.makedirs(os.path.dirname(CONFIG), mode=0o700, exist_ok=True)
        util.write_json(CONFIG, DEFAULTS, mode=0o600)
        util.ok(f"created {CONFIG}")
        return 0
    if not os.path.exists(st.state_path()) and not any(vpn.load(kind) for kind in vpn.MODES):
        util.die("xvei is not installed")
    settings = _settings()
    os.makedirs(RUNTIME, mode=0o700, exist_ok=True)
    with open(os.path.join(RUNTIME, "lock"), "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            util.log("monitor already running")
            return 0
        return _monitor(settings)


def _monitor(settings):
    util.header("Service monitor")
    checks = list(_checks(st.load(), xc.load(), settings["probe_url"]))
    results = [(label, check, repair, check()) for label, check, repair in checks]
    repaired = set()
    if settings["auto_repair"]:
        for _, _, repair, (ok, detail) in results:
            if not ok and repair and repair not in repaired and not detail.startswith("could not inspect"):
                repaired.add(repair)
                util.log(f"attempting to restart {repair}")
                if repair == "warp-xray":
                    _run("docker", "restart", repair, timeout=20)
                elif repair == xdns.CONTAINER:
                    _restart_xdns()
                else:
                    _run("systemctl", "restart", repair, timeout=20)
    current = {}
    for label, check, _, result in results:
        ok, detail = check() if repaired and not result[0] else result
        if ok:
            util.ok(f"{label:<24} {detail}")
        else:
            util.err(f"{label:<24} {detail}")
            current[label] = detail
    path = os.path.join(RUNTIME, "alerts.json")
    previous = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            previous = json.load(fh)
    notified = _notify(settings, current, previous)
    if notified != previous:
        util.write_json(path, notified, mode=0o600)
    if not checks:
        util.log("no services configured")
    return int(bool(current))
