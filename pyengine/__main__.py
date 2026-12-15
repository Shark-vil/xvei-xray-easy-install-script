"""xvei config engine — `python3 pyengine <subcommand> ...`.

config.json is the source of truth and is read fresh by every subcommand.
Mutating subcommands write the changed config to a staging file (see
xrayconf.pending_path) that lib/apply.sh validates and swaps in.

Exit codes for mutating subcommands:
  0  something changed (caller should apply)
  2  no change
  6  DNSTT backend changed (caller should update its unit)
  1  error
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import backups
import editor
import hy2conf
import turnconf
import vkturn
import json5lite
import links
import naiveconf
import routing
import sites
import state as st
import util
import vaydns
import vpn
import tunnels
import xrayconf as xc
import xdns

HY2_CONFIG_DEFAULT = "/etc/hysteria/config.yaml"

# what the automatic backup before a change is labelled with (set in main)
_REASON = ""


def _load() -> dict:
    return st.load()


def _cfg(*, pending: bool = False) -> dict:
    return xc.load(pending=pending)


def _finish(changed: bool, data: dict, cfg: dict | None = None, *,
            backup: bool = True) -> int:
    """Back up what is on disk now, save the state, stage the changed
    config; 0 if anything changed."""
    if changed:
        if backup:
            backups.create(_REASON)
        if cfg is not None:
            st.stage(data, cfg)
        else:
            st.save(data)
        return 0
    util.log("no change")
    return 2


def cmd_init(_a) -> int:
    p = st.state_path()
    if os.path.exists(p):
        st.load(p)
        util.log(f"state already at {p}")
        return 2
    st.save(st.blank_state())
    util.ok(f"initialized {p}")
    return 0


def _service_state(tag=None, *, applying=False):
    """Use installed endpoints without changing the domain shared by other services."""
    data, cfg = _load(), _cfg(pending=applying)
    previous = st.state_path() + ".previous"
    old = st.load(previous) if applying and os.path.exists(previous) else data
    live = _cfg() if applying else cfg
    for kind, path, render in (
        ("naive", Path("/etc/xvei-naive/Caddyfile"), naiveconf.build),
        ("hysteria2", Path(HY2_CONFIG_DEFAULT), hy2conf.build),
    ):
        rec = st.service(data, cfg, kind)
        if not rec or (tag and tag != rec["tag"]) or not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        if text == render(data, cfg) or (applying and text == render(old, live)):
            continue
        error = f"Cannot reconcile {path}. Back up local edits and restore the generated format."
        if kind == "naive":
            sites = re.findall(r"^:([0-9]{1,5}), +([\w.-]+):\1 +\{$", text, re.M)
            auth = re.findall(r"^ +basic_auth +([\w.@+-]+) +([\w.!@%+=:/-]+)$", text, re.M)
            if len(sites) != 1 or len(auth) != 1:
                util.die(error)
            port, domain = sites[0]
            naiveconf.validate_domain(domain)
            fields = dict(domain=domain, username=auth[0][0], password=auth[0][1])
        else:
            ports = re.findall(r"^listen: +:([0-9]{1,5})$", text, re.M)
            passwords = re.findall(r"^auth:\n  type: password\n  password: ([\w.@+=/-]+)$", text, re.M)
            if len(ports) != 1 or len(passwords) != 1:
                util.die(error)
            port = ports[0]
            fields = dict(password=passwords[0])
        if not 1 <= int(port) <= 65535:
            util.die(error)
        fields["port"] = int(port)
        base = old.get(kind) or {}
        if applying and (base.get("tag") != rec["tag"] or
                         any(base.get(k) != rec.get(k) for k in fields)):
            util.die(error)
        data = {**data, kind: {**rec, **fields}}
        if applying and text != render({**old, kind: {**base, **fields}}, live):
            util.die(error)
        util.warn(f"Using local {kind} settings from {path}. Check the certificate and firewall.")
    return data, cfg


def cmd_build(a) -> int:
    """Render the external service configs for the config being applied."""
    data, cfg = _service_state(applying=True)
    hy2 = hy2conf.build(data, cfg)
    if hy2 is not None:
        util.atomic_write(a.hy2_out, hy2, mode=0o640)
        util.ok(f"wrote {a.hy2_out}")
    tcfg = turnconf.build(data, cfg)
    if tcfg is not None and a.turnable_out:
        util.atomic_write(a.turnable_out, tcfg, mode=0o600)
        util.ok(f"wrote {a.turnable_out}")
    if a.naive_out:
        naive = naiveconf.build(data, cfg)
        if naive is not None:
            util.atomic_write(a.naive_out, naive, mode=0o600)
            util.ok(f"wrote {a.naive_out}")
    return 0


def cmd_vk_turn(a) -> int:
    data, cfg = _load(), _cfg(pending=a.action == "endpoint")
    kind = f"vk-turn-{a.mode}"
    rec = st.service(data, cfg, kind)
    if rec is None:
        if a.action == "endpoint":
            return 0
        util.die(f"set up {kind} with xvei add-inbound first")
    inbound = xc.find_inbound(cfg, rec["tag"])
    if a.action == "endpoint":
        if (inbound.get("listen"), inbound.get("protocol"), inbound.get("port")) != (
                "127.0.0.1", a.mode, rec["local_port"]):
            util.die(f"{kind}: restore the managed Xray listener before applying")
        print(rec["port"], rec["local_port"])
    else:
        call = vkturn.call_id(a.link) if a.action == "call" else vkturn.active_call(kind, rec)
        files = vkturn.files(kind, rec, inbound, data, call)
        if a.action == "call":
            vkturn.update_call(kind, rec, call)
        if a.json:
            print(json.dumps(files))
        else:
            print("\n".join(f"# {name}\n{text.rstrip()}" for name, text in files.items()))
    return 0


def cmd_xdns(a) -> int:
    data = _load()
    rec = st.service(data, {}, xdns.KIND)
    if rec is None:
        util.die("no XDNS inbound configured")
    if a.action == "keys":
        if not rec.get("decryption") or not rec.get("encryption"):
            xdns.set_keys(rec, sys.stdin.read())
            st.save(data)
    elif a.action == "config":
        if not rec.get("decryption"):
            util.die("XDNS encryption keys are missing")
        print(json.dumps(xdns.server_config(rec), indent=2))
    else:
        check = xdns.delegation if a.action == "dns" else xdns.listener
        ok, message = check(rec)
        (util.ok if ok else util.err)(message)
        return int(not ok)
    return 0


def cmd_vaydns(a) -> int:
    data = _load()
    rec = st.service(data, {}, vaydns.KIND)
    if rec is None:
        util.die("no VayDNS / DNSTT tunnel configured")
    if a.action == "route":
        if a.backend is None:
            raise ValueError("choose ssh or socks")
        vaydns.set_backend(rec, a.backend, a.port)
        st.save(data)
        return 5
    if a.action == "unit":
        print(vaydns.unit(rec), end="")
    elif a.action == "profile":
        from urllib.parse import urlencode
        key = vaydns.public_key()
        backend = rec.get("backend", "ssh")
        params = urlencode({"pubkey": key, "record-type": "TXT"})
        print(f"dnst://{rec['domain']}/{rec['dns_mode']}/{backend}?{params}")
        print(f"Mode: {rec['dns_mode']}\nDomain: {rec['domain']}\nPublic key: {key}")
        print(f"Backend: {backend.upper()} at 127.0.0.1:{rec.get('backend_port', rec.get('ssh_port', 22))}")
        if backend == "ssh":
            print("Use your server SSH username and credentials.")
        print(f"DNS: {rec['nameserver']} A {rec['public_ip']} (DNS only); "
              f"{rec['domain']} NS {rec['nameserver']}")
    else:
        ok, message = xdns.delegation(rec) if a.action == "dns" else vaydns.listener(rec)
        (util.ok if ok else util.err)(message)
        return int(not ok)
    return 0


def cmd_sync_cert(_a) -> int:
    """After the certificate was issued / replaced: point xvei's inbounds at it."""
    data, cfg = _load(), _cfg(pending=True)
    if editor.sync_cert(data, cfg):
        xc.save_pending(cfg)
        util.log("certificate paths updated in config.json")
        return 0
    return 2


def cmd_repair_cert(a) -> int:
    """Stage a copy of the live config with legacy Certbot paths migrated."""
    cfg = _cfg()
    lineage = None
    for inbound in xc.inbounds(cfg):
        tls = (inbound.get("streamSettings") or {}).get("tlsSettings") or {}
        for cert in tls.get("certificates") or []:
            chain, key = cert.get("certificateFile"), cert.get("keyFile")
            prefix = "/etc/letsencrypt/live/"
            if not any(isinstance(p, str) and p.startswith(prefix) for p in (chain, key)):
                continue
            match = re.fullmatch(re.escape(prefix) + r"([a-zA-Z0-9][a-zA-Z0-9._-]*)/fullchain\.pem",
                                 chain if isinstance(chain, str) else "")
            if not match or key != f"{prefix}{match[1]}/privkey.pem":
                util.die("repair requires a matching Certbot fullchain.pem and privkey.pem")
            if lineage and lineage != match[1]:
                util.die("repair supports one Let's Encrypt lineage per Xray config")
            lineage = match[1]
            cert["certificateFile"] = "/etc/xray/certs/fullchain.pem"
            cert["keyFile"] = "/etc/xray/certs/privkey.pem"

    with open(a.staged, "w", encoding="utf-8") as fh:
        if lineage:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        else:
            with open(xc.config_path(), encoding="utf-8") as live:
                fh.write(live.read())
    if lineage:
        print(lineage)
    return 0


def cmd_turnable_info(a) -> int:
    """Print requested fields of xvei's Turnable, space separated."""
    data = _load()
    rec = st.service(data, _cfg(pending=True), "turnable")
    if not rec:
        return 1
    print(" ".join(str(rec.get(f, "")) for f in a.fields))
    return 0


def cmd_turnable_keys(a) -> int:
    data = _load()
    if not data.get("turnable"):
        util.die("no turnable inbound")
    data["turnable"]["priv_key"], data["turnable"]["pub_key"] = a.priv, a.pub
    st.save(data)
    return 0


def _print_link(tag: str, name: str, link: str, labelled: bool) -> int:
    sep = f" {util.SYM['sep']} "
    print(f"{tag}{sep + name if name else ''}\t{link}" if labelled else link)
    return 0


def cmd_link(a) -> int:
    """Print one share link of an inbound (for the QR code). An inbound with
    several clients asks which one, unless --client picks it (name or number).
    With --label: "<inbound · client>\\t<link>"."""
    if a.tag in vpn.MODES and vpn.load(a.tag):
        if a.tag == "wireguard-wss":
            util.die("WireGuard over WSS needs a .conf and wstunnel; use: xvei links wireguard-wss")
        if a.tag == "wireguard":
            util.die("WireGuard uses a .conf file; use: xvei vpn config wireguard <client>")
        found = links.inbound_links({}, {}, a.tag)
    else:
        found = links.inbound_links(*_service_state(a.tag), a.tag)
    if found is None:
        util.die(f"no inbound with tag {a.tag!r} (see: xvei links)")
    if not found:
        util.die(f"{a.tag}: no share link")
    pick = a.client
    if pick is None and len(found) > 1:
        pick = util.choose("Which client", [(str(i), name or f"#{i}")
                                            for i, (name, _l) in enumerate(found, 1)]
                           + [("back", "Back")], "back")
        if pick == "back":
            return 2
    if pick is None:
        return _print_link(a.tag, "", found[0][1], a.label)
    for i, (name, link) in enumerate(found, 1):
        if pick in (str(i), name):
            return _print_link(a.tag, name if len(found) > 1 else "", link, a.label)
    util.die(f"{a.tag}: no client {pick!r}")


def cmd_qr_pick(_a) -> int:
    """Menu "Links / QR codes": pick an inbound, then a client; prints
    "<inbound · client>\\t<link>", or exits 2 on Back."""
    data, cfg = _service_state()
    rows = [(tag, detail) for tag, detail in st.inbound_rows(data, cfg)
            if tag != "wireguard-wss" and links.inbound_links(data, cfg, tag)]
    if not rows:
        util.warn("no inbound has a share link")
        return 2
    w = max(len(t) for t, _ in rows)
    opts = [(t, f"{t:<{w}}  {util.paint(d, util.DIM, stream=sys.stderr)}") for t, d in rows]
    tag = util.choose("QR code for which inbound", opts + [("back", "Back")], "back")
    if tag == "back":
        return 2
    return cmd_link(argparse.Namespace(tag=tag, client=None, label=True))


def cmd_client_config(a) -> int:
    if a.tag in vpn.MODES and vpn.load(a.tag):
        return cmd_vpn(argparse.Namespace(action="config", kind=a.tag, value=a.client))
    data, cfg = _service_state(a.tag)
    if st.owned_type(data, a.tag) == "masque":
        inbound = xc.find_inbound(cfg, a.tag)
        if not inbound or a.client not in (None, "1"):
            util.die(f"{a.tag}: no matching MASQUE client")
        print(json.dumps(links.masque_config(data, inbound), indent=2))
        return 0
    naive = st.service(data, cfg, "naive")
    if naive and naive["tag"] == a.tag:
        if a.client not in (None, "1"):
            util.die(f"{a.tag}: no client {a.client!r}")
        print(json.dumps({"listen": "socks://127.0.0.1:1080",
                          "proxy": naiveconf.proxy_url(data, naive, "https")}, indent=2))
        return 0
    found = links.inbound_links(data, cfg, a.tag)
    if found is None:
        util.die(f"no inbound with tag {a.tag!r} (see: xvei links)")
    usable = [(n, l) for n, l in found if not l.startswith(("hysteria2://", "turnable://",
                                                            "https://t.me/"))]
    if not usable:
        util.die(f"{a.tag}: no Xray client config (use its share link)")
    name, link = usable[0]
    if a.client:
        match = [(n, l) for i, (n, l) in enumerate(usable, 1) if a.client in (str(i), n)]
        if not match:
            util.die(f"{a.tag}: no client {a.client!r}")
        name, link = match[0]
    print(json.dumps(links.full_config(cfg, link), indent=2))
    return 0


def cmd_show_links(a) -> int:
    if a.tag in vpn.MODES and vpn.load(a.tag):
        links.print_links({}, {}, a.tag)
    else:
        links.print_links(*_service_state(a.tag), a.tag)
    return 0


def cmd_state_get(a) -> int:
    cur = _load()
    for part in a.key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return 1
    if isinstance(cur, (dict, list)):
        print(json.dumps(cur))
    elif cur is None:
        print("")
    else:
        print(cur)
    return 0


def cmd_needs(_a) -> int:
    print(" ".join(st.needs(*_service_state(applying=True))))
    return 0


def cmd_asset_override(_a) -> int:
    env = _cfg().get("env") or {}
    print(env.get("xray.location.asset") or env.get("XRAY_LOCATION_ASSET") or "")
    return 0


def cmd_set_meta(a) -> int:
    data = _load()
    before = json.dumps(data, sort_keys=True)
    if a.domain is not None:
        if a.domain or data.get("naive"):
            naiveconf.validate_domain(a.domain)
        data["domain"] = a.domain or None
    if a.email is not None:
        data["email"] = a.email
    if a.server_ip is not None:
        data["server_ip"] = a.server_ip
    if a.cert_mode is not None:
        data["cert"]["mode"] = a.cert_mode
    if a.cert_fullchain is not None:
        data["cert"]["fullchain"] = a.cert_fullchain
    if a.cert_privkey is not None:
        data["cert"]["privkey"] = a.cert_privkey
    # An address refresh alone needs no backup.
    only_ip = all(getattr(a, k) is None for k in (
        "domain", "email", "cert_mode", "cert_fullchain", "cert_privkey"))
    return _finish(json.dumps(data, sort_keys=True) != before, data, backup=not only_ip)


def cmd_add_inbound(a) -> int:
    data, cfg = _load(), _cfg()
    opts = {k: v for k, v in vars(a).items()
            if k in ("port", "dest", "method", "tag", "up_mbps", "down_mbps", "mode", "domain", "email",
                     "tunnel_domain", "nameserver", "listen", "public_ip", "resolver", "dns_mode",
                     "ssh_port") and v is not None}
    external = a.type in st.DNS_INBOUNDS
    if not external and opts.keys() & {"tunnel_domain", "nameserver", "listen", "public_ip", "resolver"}:
        util.die("DNS delegation options only apply to vless-xdns and vaydns")
    if a.type != vaydns.KIND and opts.keys() & {"dns_mode", "ssh_port"}:
        util.die("--dns-mode and --ssh-port only apply to vaydns")
    if a.type == vaydns.KIND and opts.get("resolver"):
        util.die("choose the resolver in the VayDNS / DNSTT client")
    rc = _finish(editor.add_inbound(data, cfg, a.type, **opts), data, None if external else cfg)
    return (5 if a.type == vaydns.KIND else 3) if external and rc == 0 else rc


def cmd_remove_inbound(a) -> int:
    data, cfg = _load(), _cfg()
    kind = st.owned_type(data, a.tag)
    external = kind in st.DNS_INBOUNDS
    rc = _finish(editor.remove_inbound(data, cfg, a.tag), data, None if external else cfg)
    return (5 if kind == vaydns.KIND else 3) if external and rc == 0 else rc


def cmd_inbound_mode(a) -> int:
    data, cfg = _load(), _cfg()
    return _finish(editor.set_inbound_mode(data, cfg, a.tag, a.mode), data, cfg)


def cmd_client(a) -> int:
    data, cfg = _load(), _cfg()
    clients = editor.inbound_clients(data, cfg, a.tag)
    if a.action == "list":
        print(json.dumps([{"name": c.get("email", "")} for c in clients]))
        return 0
    if not a.name:
        util.die("client name is required")
    if a.action == "link":
        matches = [link for name, link in links.inbound_links(data, cfg, a.tag) or [] if name == a.name]
        if len(matches) != 1:
            util.die("expected exactly one link for this client")
        print(matches[0])
        return 0
    return _finish(editor.change_client(data, cfg, a.tag, a.name, a.action == "remove"), data, cfg)


def cmd_add_outbound(a) -> int:
    data, cfg = _load(), _cfg()
    if a.tag and len(a.items) > 1:
        util.die("--tag can only be used with a single link")
    changed = False
    for item in a.items:
        if item in ("warp", "tor"):
            changed |= editor.set_builtin(data, cfg, item, True)
        else:
            changed |= editor.add_custom_outbound(data, cfg, item, a.tag)
    return _finish(changed, data, cfg)


def cmd_remove_outbound(a) -> int:
    data, cfg = _load(), _cfg()
    if a.name in ("warp", "tor"):
        return _finish(editor.set_builtin(data, cfg, a.name, False), data, cfg)
    return _finish(editor.remove_outbound(data, cfg, a.name), data, cfg)


def cmd_rule(a) -> int:
    data, cfg = _load(), _cfg()
    if a.op == "delete":
        if not (a.target or "").isdigit():
            util.die("usage: rule delete <N>  (N from: rule list)")
        return _finish(editor.rule_delete(cfg, int(a.target)), data, cfg)
    if a.op == "list":
        if a.target:
            tag = st.builtin_tag(a.target) if a.target in ("warp", "tor") else a.target
            for m in routing.matchers_for(cfg, tag):
                print(m)
        else:
            for i, r in enumerate(xc.rules_view(cfg), 1):
                print(f"{i:>2}) {xc.describe_rule(r)}")
        return 0
    if not a.target:
        util.die(f"rule {a.op} needs an outbound (see: xvei rule list)")
    if a.op == "add":
        return _finish(editor.rule_add(data, cfg, a.target, a.match), data, cfg)
    return _finish(editor.rule_remove(data, cfg, a.target, a.match), data, cfg)


def cmd_template(a) -> int:
    data, cfg = _load(), _cfg()
    if a.tunnel and not a.direct:
        mode = "tunnel"
    elif a.direct:
        mode = "direct"
    else:
        mode = "keep"
    changed = editor.set_template(data, cfg, a.template, country_exit=a.exit,
                                  mode=mode, tunnel=a.tunnel)
    return _finish(changed, data, cfg)


def cmd_menu(a) -> int:
    data, cfg = _load(), _cfg()
    fn = {
        "inbounds": editor.menu_inbounds,
        "services": lambda data, cfg: editor.menu_inbounds(data, cfg, external=True),
        "outbounds": editor.menu_outbounds,
        "rules": editor.menu_rules,
        "template": editor.menu_template,
        "site": editor.menu_site,
    }.get(a.section)
    if fn is None:  # backups: restoring stages the config itself
        return 0 if backups.menu(data) else 2
    before = {kind: dict(data[kind]) if isinstance(data.get(kind), dict) else None
              for kind in st.DNS_INBOUNDS}
    changed = fn(data, cfg)
    external = next((kind for kind in before if data.get(kind) != before[kind]), None)
    rc = _finish(changed, data, None if external else cfg)
    if (external == vaydns.KIND and before[external] and data.get(external)
            and any(before[external].get(key) != data[external].get(key)
                    for key in ("backend", "backend_port"))):
        return 6 if rc == 0 else rc
    return (5 if external == vaydns.KIND else 3) if external and rc == 0 else rc


def cmd_site(a) -> int:
    data = _load()
    if a.kind == "list":
        cur = (data.get("site") or {}).get("type", "auth")
        print(f"current: {cur}")
        print("  auth   - basic-auth prompt to nowhere (default)")
        print("  blank  - bare 'It works' page")
        print("  404    - plain 404")
        for n, t in sites.STATIC_PRESETS.items():
            print(f"  {n:<8} - static: {t}")
        print("  proxy <url|preset>  - reverse-proxy an upstream")
        for n, u in sites.PROXY_PRESETS.items():
            print(f"      preset {n}: {u}")
        return 0
    # the site lives in nginx, config.json stays as it is
    return _finish(editor.set_site(data, _cfg(), a.kind, a.url), data)


def cmd_backup_create(a) -> int:
    bid = backups.create("manual" + (f": {' '.join(a.note)}" if a.note else ""), force=True)
    if bid:
        util.ok(f"backup {bid} created in {backups.backup_dir()}")
    return 0


def cmd_backup_list(a) -> int:
    pages = backups.print_page(a.page - 1)
    if pages > 1:
        print(util.paint(f"\n  more: xvei backup list <page 1..{pages}>", util.DIM))
    return 0


def cmd_backup_show(a) -> int:
    backups.pager(backups.show_text(backups.resolve(a.ref)))
    return 0


def cmd_backup_diff(a) -> int:
    backups.pager(backups.diff_text(backups.resolve(a.ref)))
    return 0


def cmd_backup_restore(a) -> int:
    bid = backups.resolve(a.ref)
    if not a.yes and not util.confirm(
            f"Restore config.json and the xvei state from {bid}? "
            "The current ones are backed up first", default_yes=False):
        return 2
    backups.restore(bid)
    return 0


def cmd_backup_delete(a) -> int:
    backups.delete(backups.resolve(a.ref))
    return 0


def cmd_backup_keep(a) -> int:
    if a.n is None:
        print(backups.keep_limit(_load()))
        return 0
    if a.n < 0:
        util.die("the number of backups to keep must be 0 or more")
    backups.set_keep(a.n)
    return 0


def cmd_nginx_conf(_a) -> int:
    print(sites.nginx_vhost(_load()), end="")
    return 0


def cmd_site_assets(_a) -> int:
    """Print the source dir of the active static preset, or empty."""
    kind = (_load().get("site") or {}).get("type", "auth")
    print(sites.preset_dir(kind) if sites.is_static(kind) else "")
    return 0


def cmd_list_inbounds(_a) -> int:
    for ib in xc.inbounds(_cfg()):
        if ib.get("tag"):
            print(f"{ib['tag']}\t{ib.get('protocol', '')}\t{ib.get('port', '')}")
    return 0


def cmd_adopt(a) -> int:
    """Start using xvei on an Xray config it did not create. Nothing in the
    config changes; xvei only notes the domain / certificate it uses."""
    path = st.state_path()
    if os.path.exists(path):
        util.die(f"xvei state already exists ({path})")
    cfg = xc.load()
    data = st.blank_state()
    data["adopted"] = True
    # reuse an existing Let's Encrypt certificate for TLS inbounds added later
    for ib in xc.inbounds(cfg):
        tls = ((ib.get("streamSettings") or {}).get("tlsSettings") or {})
        for c in tls.get("certificates") or []:
            m = re.match(r"/etc/letsencrypt/live/([^/]+)/", str(c.get("certificateFile", "")))
            if m and not data["domain"]:
                data["domain"] = m.group(1)
                data["cert"] = {"mode": "letsencrypt",
                                "fullchain": f"/etc/letsencrypt/live/{m.group(1)}/fullchain.pem",
                                "privkey": f"/etc/letsencrypt/live/{m.group(1)}/privkey.pem"}
    st.save(data)
    util.ok(f"now managing {xc.config_path()} ({len(xc.inbounds(cfg))} inbounds, "
            f"{len(xc.outbounds(cfg))} outbounds, {len(xc.rules_view(cfg))} routing rules)")
    return 0


def cmd_pretty(a) -> int:
    try:
        with open(a.file, encoding="utf-8") as fh:
            text = fh.read()
        print(json5lite.pretty(text, color=a.color), end="")
    except OSError as e:
        util.die(f"cannot read {a.file}: {e}")
    except json5lite.Json5Error as e:
        util.die(f"{a.file}: {e}")
    return 0


def cmd_ports(_a) -> int:
    for p in st.public_ports(*_service_state(applying=True)):
        print(p)
    return 0


def cmd_tunnel_clients(a) -> int:
    profile = tunnels.load(a.kind)
    if profile:
        print(*sorted(profile["clients"]), sep="\n")
    return 0


def cmd_tunnel(a) -> int:
    data = _load() if a.action == "enable" else {}
    occupied = set(vpn.public_ports()) if a.action == "enable" else set()
    if a.action == "enable":
        occupied.update(st.public_ports(data, _cfg(pending=True), include_vpn=False, public_only=False))
    tunnels.execute(a, data.get("domain", ""), occupied)
    return 0


def cmd_vpn_check_ports(_a) -> int:
    reserved = {**vpn.public_ports(), **tunnels.public_ports()}
    if not reserved:
        return 0
    for port in st.public_ports(_load(), _cfg(pending=True), include_vpn=False, public_only=False):
        if port in reserved:
            util.die(f"{port} is assigned to {reserved[port]}; choose another inbound port")
    return 0


def cmd_vpn(a) -> int:
    action, kind, value = a.action, a.kind, a.value
    if action == "remove-all":
        for mode in vpn.MODES:
            vpn.disable(mode)
        return 0
    if action == "list" and kind is None:
        for mode, (protocol, _) in vpn.MODES.items():
            profile = vpn.load(mode)
            detail = (f"{profile['host']}:{profile['port']}/{protocol}, {len(profile['peers'])} client(s)"
                      if profile else "disabled")
            if profile:
                detail += f"; route={profile.get('route', 'direct')}"
                if profile.get("socks_port"):
                    detail += f":{profile['socks_port']}"
            print(f"{mode}  {detail}")
        return 0
    if kind is None:
        util.die(f"choose a VPN mode ({', '.join(vpn.MODES)})")
    if action == "enable":
        data, cfg = _load(), _cfg(pending=True)
        if xc.find_inbound(cfg, kind):
            util.die(f"the tag {kind} already belongs to an Xray inbound")
        if vpn.load(kind):
            util.die(f"{kind} is already enabled; use xvei vpn port {kind} <port>")
        occupied = set(st.public_ports(data, cfg, public_only=False))
        vpn.enable(vpn.plan(kind, data, occupied, port=a.port, host=a.host, email=a.email), occupied)
        links.print_links({}, {}, kind)
    elif action == "disable":
        vpn.disable(kind)
    elif action == "route":
        if not value:
            util.die(f"xvei vpn route {kind} requires direct, xray, warp, or tor")
        vpn.change_route(kind, value, a.socks_port)
        util.ok(f"{kind} route: {value}")
    elif action in ("add-client", "revoke-client", "port"):
        if not value:
            util.die(f"xvei vpn {action} {kind} requires a {'port' if action == 'port' else 'client name'}")
        occupied = set(st.public_ports(_load(), _cfg(pending=True), public_only=False)) if action == "port" else set()
        profile = vpn.change(kind, action, value, occupied)
        if action == "add-client":
            if kind != "wireguard":
                print(vpn.link(profile, value))
            util.log(f"client config: xvei vpn config {kind} {value}")
        elif action == "port":
            util.ok("port saved; export updated client profiles")
        else:
            util.ok(f"client {value} revoked from {kind}")
    else:
        profile = vpn.load(kind)
        if profile is None:
            util.die(f"{kind} is not enabled")
        peers = profile["peers"]
        if action == "list":
            for name, peer in peers.items():
                print(f"{name}  {peer['ip']}")
        elif action == "command":
            if kind != "wireguard-wss":
                util.die("the wstunnel command only applies to wireguard-wss")
            print(vpn.wstunnel_command(profile))
        else:
            if value is None and len(peers) == 1:
                value = next(iter(peers))
            if value not in peers:
                util.die(f"choose a client from xvei vpn list {kind}")
            if action == "link" and kind == "wireguard":
                util.die("WireGuard uses a .conf file; use: xvei vpn config wireguard <client>")
            print(vpn.link(profile, value) if action == "link" else vpn.client_config(profile, peers[value]),
                  end="\n" if action == "link" else "")
    return 0


def cmd_vpn_install_plan(a) -> int:
    if not Path(a.file).stat().st_size:
        return 0
    failed = False
    for options in json.loads(Path(a.file).read_text(encoding="utf-8")):
        try:
            vpn.enable(options, set(st.public_ports(_load(), _cfg(), public_only=False)))
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
            util.err(f"{options['kind']}: {exc}")
            failed = True
    return int(failed)


def cmd_summary(_a) -> int:
    data, cfg = _load(), _cfg()
    dim, bold = (lambda s: util.paint(s, util.DIM)), (lambda s: util.paint(s, util.BOLD))

    def kv(key: str, val: str) -> None:
        print(f"  {dim(f'{key:<12}')} {val}")

    def items(title: str, rows: list[tuple[str, str]]) -> None:
        print(util.paint(f"  {title}", util.BOLD, util.YELLOW))
        if not rows:
            print(dim("    (none)"))
        width = max((len(t) for t, _ in rows), default=0)
        for t, d in rows:
            print(f"    {util.SYM['bullet']} {bold(f'{t:<{width}}')}  {dim(d)}")

    util.header("Overview")
    if not os.path.exists(st.state_path()):
        util.warn("No XVEI state. Run xvei install for guided setup.")
    if os.path.exists(xc.pending_path()):
        util.warn(f"Unapplied config. Review with xvei show-config {xc.pending_path()} before xvei apply.")
    kv("Config", xc.config_path() if os.path.isfile(xc.config_path()) else "(no Xray config)")
    kv("Domain", data.get("domain") or dim("(none)"))
    kv("Certificate", data["cert"].get("mode", "none"))
    now = routing.detect(cfg)
    detail = f"everything else {util.SYM['arrow']} {now['exit'] or 'default route'}"
    if now["country_exit"]:
        detail = f"in-country {util.SYM['arrow']} {now['country_exit']}, {detail}"
    kv("Template", f"{now['template']} {util.SYM['sep']} {detail}")
    print()
    sep = f" {util.SYM['sep']} "
    items("Inbounds", [(tag, detail + (f"{sep}xvei {st.owned_type(data, tag)}"
                                      if st.owned_type(data, tag) else ""))
                       for tag, detail in st.inbound_rows(data, cfg)])
    items("Outbounds", [(o.get("tag") or "(no tag)", xc.outbound_detail(o)
                         + (f"{sep}default route" if i == 0 else ""))
                        for i, o in enumerate(xc.outbounds(cfg))])
    print(dim(f"  {len(xc.rules_view(cfg))} routing rules (menu: Routing rules)"))
    return 0


_WIZARD_TYPES = [
    ("vless-tls", "VLESS TLS (Vision, requires a domain)"),
    ("vless-ws", "VLESS WebSocket (legacy transport)"),
    ("vless-tcp-reality", "VLESS TCP + REALITY + Vision"),
    ("vless-xhttp-reality", "VLESS XHTTP + REALITY"),
    ("vless-xhttp-tls", "VLESS XHTTP + TLS cert"),
    (xdns.KIND, "VLESS XDNS (DNS tunnel, UDP :53)"),
    ("trojan-tcp", "Trojan (TCP, shares :443, legacy clients only)"),
    ("trojan-ws", "Trojan WebSocket (legacy clients only)"),
    ("vmess-ws", "VMess WebSocket (legacy clients only)"),
    ("shadowsocks", "Shadowsocks"),
    ("hysteria2", "Hysteria2"),
    ("naive", "NaiveProxy (HTTPS, requires a domain)"),
    ("turnable", "Turnable via VK calls (UNSTABLE, NOT anonymous: VK sees the server IP)"),
    ("amneziawg", "AmneziaWG 3.1 (UDP, standalone Docker VPN)"),
    ("wireguard", "WireGuard (UDP, standalone Docker VPN)"),
    ("wireguard-wss", "WireGuard over WSS (TCP, Docker, domain and wstunnel client)"),
]


def cmd_wizard(a) -> int:
    data, cfg = _load(), _cfg()
    util.header("Install wizard")
    valid = {str(i) for i in range(1, len(_WIZARD_TYPES) + 1)}
    for i, (_, label) in enumerate(_WIZARD_TYPES, 1):
        print(f"  {i:2}) {label}")
    print("   0) Cancel")
    while True:
        raw = util.prompt("Connections by number (e.g. 1 or 1,2)", "1")
        if raw == "0":
            util.log("Cancelled")
            return 2
        numbers = raw.replace(",", " ").split()
        if numbers and set(numbers) <= valid:
            break
        util.warn(f"Choose 1 to {len(_WIZARD_TYPES)}, or 0 to cancel.")
    chosen = [kind for i, (kind, _) in enumerate(_WIZARD_TYPES, 1) if str(i) in numbers]
    selected_vpns = [kind for kind in chosen if kind in vpn.MODES and vpn.load(kind) is None]
    chosen = [kind for kind in chosen if kind not in vpn.MODES]
    rides_443 = set(st.FALLBACK_TYPES) | {"vless-xhttp-tls"}
    if rides_443 & set(chosen) and "vless-tls" not in chosen and not xc.terminator(cfg):
        util.log("vless-tls auto-enabled (required for the chosen fallback inbounds)")
        chosen.insert(0, "vless-tls")
    website = bool((set(st.TLS_TYPES) | {"naive"}) & set(chosen))
    if "hysteria2" in chosen and not data.get("domain") and not website:
        domain = util.prompt("Optional DNS name for Hysteria2 (vpn.example.org, Enter for self-signed)")
        if domain:
            editor._ensure_domain(data, domain)

    for itype in chosen:
        mode = editor.choose_service_mode() if itype in st.SERVICES else None
        editor.add_inbound(data, cfg, itype, mode=mode)

    options = []
    if selected_vpns:
        for kind in selected_vpns:
            if xc.find_inbound(cfg, kind):
                util.die(f"the tag {kind} already belongs to an Xray inbound")
        occupied = set(st.public_ports(data, cfg, public_only=False))
        defaults = {**data, "server_ip": data.get("server_ip") or a.server_ip}
        for kind in selected_vpns:
            plan = vpn.plan(kind, defaults, occupied)
            occupied.add(f"{plan['port']}/{vpn.MODES[kind][0]}")
            options.append(plan)
    if not chosen and not selected_vpns:
        util.log("Selected VPNs already installed")
        return 2

    if website and util.confirm("Customize the website on your domain?", default_yes=False):
        editor.menu_site(data, cfg)

    if chosen and "xray" in st.needs(data, cfg) and util.confirm("Customize routing rules?", default_yes=False):
        editor.menu_template(data, cfg)
    util.header("Review setup")
    print("  Connections: " + ", ".join(chosen + selected_vpns))
    if chosen and "xray" in st.needs(data, cfg):
        print("  Routing template: " + routing.detect(cfg)["template"])
    if data.get("domain"):
        print("  Domain: " + data["domain"])
    ports = set(st.public_ports(data, cfg))
    ports.update(f"{p['port']}/{vpn.MODES[p['kind']][0]}" for p in options)
    if ports:
        print("  Public ports: " + ", ".join(sorted(ports)))
    if not util.confirm("Save settings and apply this setup?"):
        util.log("Cancelled")
        return 2
    if options:
        Path(a.vpn_plan).write_text(json.dumps(options), encoding="utf-8")
    if not chosen:
        if not os.path.exists(st.state_path()):
            st.save(data)
        return 4
    if os.path.exists(st.state_path()):
        backups.create("install")
    if a.server_ip:
        data["server_ip"] = a.server_ip
    st.stage(data, cfg)
    return 0


class XveiParser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(allow_abbrev=False, **kwargs)


def build_parser() -> argparse.ArgumentParser:
    p = XveiParser(prog="xvei")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)

    b = sub.add_parser("build")
    b.add_argument("--hy2-out", default=HY2_CONFIG_DEFAULT)
    b.add_argument("--turnable-out", default=None)
    b.add_argument("--naive-out", default=None)
    b.set_defaults(fn=cmd_build)

    vt = sub.add_parser("vk-turn-proxy")
    vt.add_argument("action", choices=("profile", "call", "endpoint"))
    vt.add_argument("mode", choices=vkturn.MODES)
    vt.add_argument("link", nargs="?")
    vt.add_argument("--json", action="store_true")
    vt.set_defaults(fn=cmd_vk_turn)

    sub.add_parser("sync-cert").set_defaults(fn=cmd_sync_cert)
    repair = sub.add_parser("repair-cert")
    repair.add_argument("staged")
    repair.set_defaults(fn=cmd_repair_cert)

    def run_monitor(a):
        import monitor
        return monitor.run(a.action)

    mon = sub.add_parser("monitor")
    mon.add_argument("action", choices=("run", "init"), nargs="?", default="run")
    mon.set_defaults(fn=run_monitor)

    lk = sub.add_parser("link")
    lk.add_argument("tag")
    lk.add_argument("--client", default=None)
    lk.add_argument("--label", action="store_true")
    lk.set_defaults(fn=cmd_link)

    sub.add_parser("qr-pick").set_defaults(fn=cmd_qr_pick)

    cc = sub.add_parser("client-config")
    cc.add_argument("tag")
    cc.add_argument("client", nargs="?", default=None)
    cc.set_defaults(fn=cmd_client_config)

    sl = sub.add_parser("show-links")
    sl.add_argument("--tag", default=None)
    sl.set_defaults(fn=cmd_show_links)

    sg = sub.add_parser("state-get")
    sg.add_argument("key")
    sg.set_defaults(fn=cmd_state_get)

    sub.add_parser("needs").set_defaults(fn=cmd_needs)
    sub.add_parser("asset-override").set_defaults(fn=cmd_asset_override)
    sub.add_parser("list-inbounds").set_defaults(fn=cmd_list_inbounds)
    sub.add_parser("summary").set_defaults(fn=cmd_summary)
    sub.add_parser("ports").set_defaults(fn=cmd_ports)

    ti = sub.add_parser("turnable-info")
    ti.add_argument("fields", nargs="+")
    ti.set_defaults(fn=cmd_turnable_info)

    tk = sub.add_parser("turnable-keys")
    tk.add_argument("--priv", required=True)
    tk.add_argument("--pub", required=True)
    tk.set_defaults(fn=cmd_turnable_keys)

    ad = sub.add_parser("adopt")
    ad.set_defaults(fn=cmd_adopt)

    pp = sub.add_parser("pretty")
    pp.add_argument("file", nargs="?", default=xc.XRAY_CONFIG_DEFAULT)
    pp.add_argument("--color", action="store_true")
    pp.set_defaults(fn=cmd_pretty)
    wizard = sub.add_parser("wizard")
    wizard.add_argument("--vpn-plan", required=True)
    wizard.add_argument("--server-ip", default="")
    wizard.set_defaults(fn=cmd_wizard)
    vp = sub.add_parser("vpn")
    vp.add_argument("action", nargs="?", default="list", choices=("list", "enable", "disable", "port",
                    "add-client", "revoke-client", "config", "link", "command", "route", "remove-all"))
    vp.add_argument("kind", nargs="?", choices=tuple(vpn.MODES))
    vp.add_argument("value", nargs="?")
    vp.add_argument("--port", type=int)
    vp.add_argument("--host")
    vp.add_argument("--email")
    vp.add_argument("--socks-port", type=int)
    vp.set_defaults(fn=cmd_vpn)
    vp_plan = sub.add_parser("vpn-install-plan")
    vp_plan.add_argument("file")
    vp_plan.set_defaults(fn=cmd_vpn_install_plan)
    sub.add_parser("vpn-check-ports").set_defaults(fn=cmd_vpn_check_ports)

    clients = sub.add_parser("tunnel-clients")
    clients.add_argument("kind", choices=tunnels.KINDS)
    clients.set_defaults(fn=cmd_tunnel_clients)
    tunnel = sub.add_parser("tunnel")
    actions = tunnel.add_subparsers(dest="action", required=True)
    for action in ("list", "remove-all", "renew"):
        actions.add_parser(action).set_defaults(kind=None)
    for action in ("enable", "disable", "add-client", "revoke-client", "config"):
        operation = actions.add_parser(action)
        operation.add_argument("kind", choices=tunnels.KINDS)
        if action == "enable":
            operation.add_argument("--host")
            operation.add_argument("--port", type=int)
            operation.add_argument("--handshake")
            operation.add_argument("--socks-port", type=int)
        if action in ("add-client", "revoke-client", "config"):
            operation.add_argument("name")
        if action == "config":
            operation.add_argument("--parameters", action="store_true")
    tunnel.set_defaults(fn=cmd_tunnel)

    sm = sub.add_parser("set-meta")
    for opt in ("domain", "email", "server-ip", "cert-mode", "cert-fullchain", "cert-privkey"):
        sm.add_argument("--" + opt, dest=opt.replace("-", "_"), default=None)
    sm.set_defaults(fn=cmd_set_meta)

    ai = sub.add_parser("add-inbound")
    ai.add_argument("type", choices=st.INBOUND_TYPES)
    ai.add_argument("--port", type=int)
    ai.add_argument("--dest")
    ai.add_argument("--method")
    ai.add_argument("--mode", choices=st.SERVICE_MODES)
    ai.add_argument("--tag")
    ai.add_argument("--domain")
    ai.add_argument("--email")
    ai.add_argument("--up-mbps", dest="up_mbps", type=int)
    ai.add_argument("--down-mbps", dest="down_mbps", type=int)
    ai.add_argument("--tunnel-domain")
    ai.add_argument("--nameserver")
    ai.add_argument("--listen")
    ai.add_argument("--public-ip")
    ai.add_argument("--resolver", action="append")
    ai.add_argument("--dns-mode", choices=("dnstt", "vaydns"))
    ai.add_argument("--ssh-port", type=int)
    ai.set_defaults(fn=cmd_add_inbound)

    xd = sub.add_parser("xdns")
    xd.add_argument("action", choices=("keys", "config", "dns", "listener"))
    xd.set_defaults(fn=cmd_xdns)
    vd = sub.add_parser("vaydns")
    vd.add_argument("action", choices=("unit", "profile", "dns", "listener", "route"))
    vd.add_argument("backend", nargs="?", choices=("ssh", "socks"))
    vd.add_argument("port", nargs="?", type=int)
    vd.set_defaults(fn=cmd_vaydns)

    ri = sub.add_parser("remove-inbound")
    ri.add_argument("tag")
    ri.set_defaults(fn=cmd_remove_inbound)

    im = sub.add_parser("inbound-mode")
    im.add_argument("tag")
    im.add_argument("mode", choices=st.SERVICE_MODES)
    im.set_defaults(fn=cmd_inbound_mode)

    cl = sub.add_parser("client")
    cl.add_argument("action", choices=("list", "link", "add", "remove"))
    cl.add_argument("tag")
    cl.add_argument("name", nargs="?")
    cl.set_defaults(fn=cmd_client)

    ao = sub.add_parser("add-outbound")
    ao.add_argument("items", nargs="+", metavar="warp|tor|LINK",
                    help="warp, tor, or share links (vless vmess trojan ss socks5 http)")
    ao.add_argument("--tag", default=None, help="tag for a single added link")
    ao.set_defaults(fn=cmd_add_outbound)

    ro = sub.add_parser("remove-outbound")
    ro.add_argument("name", metavar="warp|tor|TAG")
    ro.set_defaults(fn=cmd_remove_outbound)

    ru = sub.add_parser("rule")
    ru.add_argument("op", choices=["add", "remove", "list", "delete"])
    ru.add_argument("target", nargs="?", metavar="OUTBOUND|warp|tor|N")
    ru.add_argument("match", nargs="*")
    ru.set_defaults(fn=cmd_rule)

    tp = sub.add_parser("template")
    tp.add_argument("template", choices=list(st.TEMPLATES))
    tp.add_argument("--exit", default=None, metavar="warp|tor|block|TAG",
                    help="exit for in-country traffic (russia|iran|china templates only, "
                         "required -- never direct)")
    tp.add_argument("--tunnel", default=None, metavar="warp|tor|TAG",
                    help="send everything else through this tunnel; required for 'popular'")
    tp.add_argument("--direct", action="store_true",
                    help="send everything else direct")
    tp.add_argument("--keep", action="store_true",
                    help="leave the rule for everything else as it is (the default)")
    tp.set_defaults(fn=cmd_template)

    mn = sub.add_parser("menu")
    mn.add_argument("section",
                    choices=["inbounds", "services", "outbounds", "rules", "template", "site", "backups"])
    mn.set_defaults(fn=cmd_menu)

    stp = sub.add_parser("site")
    stp.add_argument("kind", nargs="?", default="list",
                     help="auth|blank|404|proxy|<preset>|list")
    stp.add_argument("url", nargs="?", default=None, help="upstream for 'proxy'")
    stp.set_defaults(fn=cmd_site)

    bc = sub.add_parser("backup-create")
    bc.add_argument("note", nargs="*")
    bc.set_defaults(fn=cmd_backup_create)
    bl = sub.add_parser("backup-list")
    bl.add_argument("page", nargs="?", type=int, default=1)
    bl.set_defaults(fn=cmd_backup_list)
    for name, fn in (("backup-show", cmd_backup_show), ("backup-diff", cmd_backup_diff),
                     ("backup-delete", cmd_backup_delete)):
        x = sub.add_parser(name)
        x.add_argument("ref", help="number in the list (1 = newest) or backup id")
        x.set_defaults(fn=fn)
    br = sub.add_parser("backup-restore")
    br.add_argument("ref")
    br.add_argument("--yes", action="store_true")
    br.set_defaults(fn=cmd_backup_restore)
    bk = sub.add_parser("backup-keep")
    bk.add_argument("n", nargs="?", type=int, default=None)
    bk.set_defaults(fn=cmd_backup_keep)

    sub.add_parser("nginx-conf").set_defaults(fn=cmd_nginx_conf)
    sub.add_parser("site-assets").set_defaults(fn=cmd_site_assets)

    return p


def main(argv: list[str]) -> int:
    global _REASON
    # share links carry credentials: keep them out of backup labels
    _REASON = " ".join(a for a in argv if "://" not in a)[:80]
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:
        # argparse uses 2 for invalid arguments. XVEI reserves 2 for no change.
        return 1 if e.code else 0
    try:
        return args.fn(args)
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else 1
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as e:
        util.err(str(e))
        return 1
    except KeyboardInterrupt:
        util.err("interrupted")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
