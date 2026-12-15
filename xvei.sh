#!/usr/bin/env bash
# XVEI.
# Repo: https://github.com/Shark-vil/xvei-xray-easy-install-script

# No `set -e`: this is an interactive tool and many helpers legitimately return
# non-zero (e.g. the python engine returns 2 for "no change").
set -o pipefail

REPO_SLUG="Shark-vil/xvei-xray-easy-install-script"
REPO_BRANCH="master"
INSTALL_DIR="/usr/local/lib/xvei"

# --- resolve our own location -------------------------------------------
_resolve_root() {
    local src="${BASH_SOURCE[0]}"
    while [ -h "$src" ]; do
        local dir; dir="$(cd -P "$(dirname "$src")" && pwd)"
        src="$(readlink "$src")"; [[ $src != /* ]] && src="$dir/$src"
    done
    cd -P "$(dirname "$src")" && pwd
}
XVEI_ROOT="$(_resolve_root)"
export XVEI_ROOT

# --- fetching the tree ---------------------------------------------------
# latest commit of the branch (plain sha from the GitHub API), empty on failure
xvei_remote_sha() {
    curl -fsSL --max-time 10 -H 'Accept: application/vnd.github.sha' \
        "https://api.github.com/repos/$REPO_SLUG/commits/$REPO_BRANCH" 2>/dev/null \
        | grep -E '^[0-9a-f]{40}$'
}

# Download the tree into $INSTALL_DIR and record its commit in .commit, which
# `xvei check-updates` compares against the branch head.
xvei_fetch_tree() (
    local sha stage file
    if [ -e "$INSTALL_DIR/.git" ] || [ -L "$INSTALL_DIR" ]; then
        echo "Refusing to overwrite checkout or symlink: $INSTALL_DIR" >&2
        return 1
    fi
    sha="$(xvei_remote_sha)"
    stage="$(mktemp -d)" || return 1
    trap 'rm -rf -- "$stage"' EXIT
    curl -fsSL --connect-timeout 15 --max-time 180 "https://github.com/$REPO_SLUG/archive/${sha:-refs/heads/$REPO_BRANCH}.tar.gz" \
        | tar -xz -C "$stage" --strip-components=1 || return 1
    [ -s "$stage/lib/common.sh" ] && [ -s "$stage/pyengine/__main__.py" ] || return 1
    for file in "$stage/xvei.sh" "$stage"/lib/*.sh; do bash -n "$file" || return 1; done
    chmod +x "$stage/xvei.sh" && mkdir -p "$INSTALL_DIR" &&
        cp -R "$stage/." "$INSTALL_DIR/" || return 1
    if [ -n "$sha" ]; then echo "$sha" > "$INSTALL_DIR/.commit"; else rm -f "$INSTALL_DIR/.commit"; fi || return 1
    ln -sfnT "$INSTALL_DIR/xvei.sh" /usr/local/bin/xvei
)

# --- bootstrap: fetch the modular tree when run via curl|bash ----------
bootstrap() {
    [ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
    echo "[xvei] fetching $REPO_SLUG@$REPO_BRANCH -> $INSTALL_DIR"
    command -v curl >/dev/null 2>&1 || { echo "curl required" >&2; exit 1; }
    command -v tar  >/dev/null 2>&1 || { echo "tar required"  >&2; exit 1; }
    xvei_fetch_tree || { echo "download failed" >&2; exit 1; }
    exec bash "$INSTALL_DIR/xvei.sh" "$@"
}

if [ ! -f "$XVEI_ROOT/lib/common.sh" ]; then
    bootstrap "$@"
fi

# --- load modules ------------------------------------------------------
# shellcheck source=lib/common.sh
for m in common deps adopt xray nginx certs hysteria2 releases turnable turnable-vk vk-turn naive warp tor firewall geo xdns vaydns vpn tunnels update apply uninstall menu; do
    # shellcheck disable=SC1090
    source "$XVEI_ROOT/lib/$m.sh" || { echo "Cannot load lib/$m.sh. Restore the XVEI installation." >&2; exit 1; }
done

# --- high level flows ------------------------------------------------
wizard_install() (
    require_root
    if ! state_exists && xray_installed; then
        # an Xray that xvei did not set up: take it over as is, change nothing
        adopt_preflight
        if [ -f "$XRAY_CONFIG" ]; then
            adopt_existing
            return
        fi
    fi
    have_tty || die "Setup requires a terminal. Use ssh -t or run xvei init for unattended setup."
    os_check_supported
    # bootstrap already links it; a run from a git clone needs it too
    [ -e /usr/local/bin/xvei ] || ln -sf "$XVEI_ROOT/xvei.sh" /usr/local/bin/xvei
    ensure_core_deps || return 1
    local plan ip rc=0 result=0
    plan="$(mktemp)" || return 1
    trap 'rm -f -- "$plan"' EXIT
    ip="$(py state-get server_ip)" || return 1
    [ -n "$ip" ] || ip="$(server_ip)"
    py wizard --vpn-plan "$plan" --server-ip "$ip" || rc=$?
    case "$rc" in
        0) apply_all || return 1 ;;
        2) return 0 ;;
        4) : ;; # Only standalone VPNs selected.
        *) return "$rc" ;;
    esac
    if [ -s "$plan" ]; then
        py vpn-install-plan "$plan" || result=$?
    fi
    menu_status || result=1
    py show-links || return 1
    echo
    ui_dim "Full client config with routing rules: xvei client-config <tag>"
    ui_dim "Manage everything later: xvei"
    return "$result"
)

self_update() {
    require_root
    if [ "$XVEI_ROOT" != "$INSTALL_DIR" ] || [ -e "$XVEI_ROOT/.git" ]; then
        printf 'Update this checkout as its owner: git -C %q pull --ff-only\n' "$XVEI_ROOT"
        return 0
    fi
    xvei_fetch_tree || die "download failed"
    ok "updated $INSTALL_DIR"
}

_apply_after() {
    require_root
    [ ! -f "$XRAY_PENDING" ] || die "Review xvei show-config $XRAY_PENDING and run xvei apply before another change."
    # run a py mutation (it stages the changed config.json), then apply_all
    # iff something changed.
    # The engine opens /dev/tty itself for any prompts it needs.
    py "$@"
    local rc=$?
    case $rc in
        0) apply_all ;;
        3) xdns_apply ;;
        5) vaydns_apply_change ;;
        2) return 0 ;;
        *) exit "$rc" ;;
    esac
}

print_help() {
    cat <<'EOF'
xvei - manage connections and services

Start here
  New server: xvei install       Existing server: xvei status
  Client links: xvei links       Service checks: xvei monitor
  Automation: xvei init          Command details: xvei add-inbound --help

Setup and management

  xvei                     open the interactive menu (or offer to install)
  xvei install             guided first-time setup
  xvei init                prepare dependencies / adopt existing Xray without prompts
  xvei edit                interactive menu
  xvei apply               regenerate + validate + restart from the current state
  xvei repair              repair Xray config and Let's Encrypt file access

  xvei add-inbound  <type> [--port N] [--dest SNI] [--method M] [--mode xray|native]
                          [--domain D --email E]
       types: vless-tls vless-ws vless-tcp-reality vless-xhttp-reality vless-xhttp-tls vless-xdns
              trojan-tcp trojan-ws vmess-ws shadowsocks hysteria2 naive socks-local https-proxy masque vaydns
              turnable (UNSTABLE, NOT anonymous: VK sees the server IP;
                        --dest takes the VK call link)
              vk-turn-vless vk-turn-wireguard (--dest takes the call link)
  xvei remove-inbound <tag>
  xvei inbound-mode <tag> xray|native
  xvei turnable-vk [init|enable|disable|status]  optional VK community bot
  xvei vk-turn-proxy <profile|start|stop|restart|status> <vless|wireguard>
  xvei vk-turn-proxy call <vless|wireguard> <call-link>
  xvei vk-turn-proxy update
  xvei vk-turn-vk [init|enable|disable|status]  optional community bot
  xvei add-outbound   <warp|tor|LINK ...> [--tag T]
       LINK: vless:// vmess:// trojan:// ss:// socks5:// http:// share link
             (quote it: it contains &)
  xvei remove-outbound <warp|tor|TAG>
  xvei rule add|remove <OUTBOUND|warp|tor> <matcher ...>
                           send domains / IPs to an outbound (or stop)
  xvei rule list [OUTBOUND] all rules, numbered (or one outbound's matchers)
  xvei rule delete <N>     delete rule N
  xvei template <russia|iran|china> --exit <warp|tor|block|TAG> [--tunnel <warp|tor|TAG> | --direct]
  xvei template popular --tunnel <warp|tor|TAG>
  xvei template none [--tunnel <warp|tor|TAG> | --direct | --keep]
       everything else: --tunnel / --direct, or --keep (the default) leaves
       the last catch-all rule (or the first outbound as default) as it is
  xvei site [list | auth | blank | 404 | <preset> | proxy <url|preset>]
       presets: nebula critters game2048 snake notes

  xvei links [tag]         print client share links using installed service endpoints
  xvei client list|add|remove <tag> [name]  manage VLESS / VMess / Trojan users
  xvei client link <tag> <name>  print one user's share link
  xvei qr <tag> [client]   print a QR code for one inbound (client: name or number)
  xvei xdns [status | update]
       add with: xvei add-inbound vless-xdns --tunnel-domain <name> --public-ip <IPv4>
       options: --nameserver <name> --listen <IPv4> --resolver <IPv4> (repeatable)
  xvei vaydns [status | profile]
  xvei vaydns route <ssh|socks> [PORT]
       add with: xvei add-inbound vaydns --tunnel-domain <name> --public-ip <IPv4>
       options: --nameserver <name> --listen <IPv4> --dns-mode <dnstt|vaydns> --ssh-port <port>
  xvei tunnel list
  xvei tunnel enable <anytls|trusttunnel|shadowtls|tuic> [--host HOST] [--port N] [--handshake HOST] [--socks-port N]
  xvei tunnel disable <type>
  xvei tunnel add-client|revoke-client|config <type> <name>
  xvei tunnel config trusttunnel <name> --parameters
  xvei vpn list [<amneziawg|wireguard|wireguard-wss>]
  xvei vpn enable <mode> [--port N] [--host HOST] [--email EMAIL]
  xvei vpn port <mode> N | xvei vpn disable <mode>
  xvei vpn route <mode> <direct|xray|warp|tor> [--socks-port N]
  xvei vpn add-client|revoke-client <mode> <name>
  xvei vpn config|link <mode> <name> | xvei vpn command wireguard-wss
  xvei client-config <tag> [--client NAME]   print the client configuration
  xvei status              services + active template
  xvei show-config [file]  print config.json (JSON5, comments kept) readably
  xvei firewall [status | open | setup | edit]
       status: show the firewall and which needed ports are open
       open:   add allow rules for the ports xvei needs (active ufw/firewalld)
       edit:   preview and edit managed UFW rules and port exclusions
       suggest: list UFW port suggestions without making changes
       setup:  opt-in "deny incoming except SSH + xvei ports" (asks first)
  xvei set-meta [--domain D --email E ...]
  xvei backup [list [PAGE] | create [NOTE] | show N | diff N | restore N | delete N | keep [N]]
                           backups of config.json + xvei state, made before every
                           change: list (10 a page, 1 = newest), view, compare with
                           the current config, roll back; keep N (default 20,
                           0 = automatic backups off)
  xvei check-updates       compare xvei / xray / hysteria2 / turnable / naive / XDNS / geo data with the
                           latest releases and offer to update
  xvei update-geo          refresh geoip/geosite
  xvei update-proxy <warp|tor>  update the WARP container or Tor package
  xvei geo status          show the active geodata source
  xvei geo set <default|v2fly|runetfreedom|loyalsoldier|iran>
  xvei monitor             check configured services and notify on changes
  xvei monitor init        create /etc/xvei/monitor.json
  xvei self-update         re-fetch the script tree
  xvei remove [--all [--packages]] [--yes]
                           uninstall only xvei (Xray keeps running);
                           --all: xvei and everything it set up;
                           always asks for confirmation unless --yes
EOF
}

# --- dispatch --------------------------------------------------------
cmd="${1:-}"; shift || true
# A successful argparse help exit must never trigger apply or a service action.
for arg in "$@"; do
    case "$arg" in
        --) break ;;
        -h|--help)
            case "$cmd" in
                add-inbound|remove-inbound|inbound-mode|client|vpn|tunnel|add-outbound|remove-outbound|rule|template|site|set-meta|client-config)
                    py "$cmd" "$@" ;;
                *) print_help ;;
            esac
            exit $? ;;
    esac
done
case "$cmd" in
    ""|edit|menu)        main_menu ;;
    install)             [ "$#" = 0 ] || die "Usage: xvei install (interactive). See xvei help."
                         wizard_install ;;
    init)                require_root
                         [ "$#" = 0 ] || die "Usage: xvei init"
                         os_check_supported
                         ensure_core_deps || exit 1
                         if ! state_exists && xray_installed && [ -f "$XRAY_CONFIG" ]; then
                             adopt_preflight
                             adopt_existing
                         elif ! state_exists; then py init
                         else py state-get version >/dev/null; fi ;;
    apply)               [ "$#" = 0 ] || die "Usage: xvei apply"
                         apply_all ;;
    repair)              [ "$#" = 0 ] || die "Usage: xvei repair"
                         xray_repair ;;
    add-inbound)         _apply_after add-inbound "$@" ;;
    remove-inbound)      _apply_after remove-inbound "$@" ;;
    inbound-mode)        _apply_after inbound-mode "$@" ;;
    turnable-vk)         turnable_vk_command "$@" ;;
    vk-turn-proxy)       vk_turn_command "$@" ;;
    vk-turn-vk)          vk_turn_vk_command "$@" ;;
    add-outbound)        _apply_after add-outbound "$@" ;;
    remove-outbound)     _apply_after remove-outbound "$@" ;;
    rule)                _apply_after rule "$@" ;;
    template)            _apply_after template "$@" ;;
    site)                if [ "${1:-list}" = "list" ]; then py site list
                         else _apply_after site "$@"; fi ;;
    set-meta)            _apply_after set-meta "$@" ;;
    links)               py show-links ${1:+--tag "$1"} ;;
    client)              require_root
                         if [ "${1:-}" = list ] || [ "${1:-}" = link ]; then py client "$@"
                         else _apply_after client "$@"; fi ;;
    tunnel)              require_root
                         [ "${1:-}" != remove-all ] || die "use xvei remove --all"
                         tunnel_command "$@" ;;
    _tunnel-install)     require_root; tunnel_install "$1" ;;
    vpn)                 require_root
                         [ "${1:-}" != remove-all ] || die "use xvei remove --all"
                         py vpn "$@" ;;
    xdns)                require_root
                         case "${1:-status}" in
                             status) xdns_status ;;
                             update) xdns_apply update ;;
                             *)      die "usage: xvei xdns [status|update]" ;;
                         esac ;;
    vaydns)              require_root
                         case "${1:-status}" in
                             profile) py vaydns profile ;;
                             route) require_root; shift; py vaydns route "$@"; case $? in 5) vaydns_apply_change route ;; *) exit 1 ;; esac ;;
                             status)  vaydns_status ;;
                             *)       die "usage: xvei vaydns [status|profile]" ;;
                         esac ;;
    qr)                  [ -n "${1:-}" ] || die "usage: xvei qr <tag> [client]"
                         qr_link="$(py link "$1" ${2:+--client "$2"} --label)" || exit 1
                         qr_show "${qr_link%%$'\t'*}" "${qr_link#*$'\t'}" ;;
    client-config)       [ -n "${1:-}" ] || die "usage: xvei client-config <tag>"
                         py client-config "$@" ;;
    status)              menu_status ;;
    show-config)         show_config "${1:-}" ;;
    firewall)            case "${1:-status}" in
                             status) fw_status ;;
                             open)   fw_open ;;
                             setup)  fw_setup ;;
                             edit)   require_root; fw_ufw edit ;;
                             suggest) require_root; fw_ufw suggest ;;
                             *)      die "usage: xvei firewall [status|open|setup|edit]" ;;
                         esac ;;
    check-updates)       check_updates ;;
    update-geo)          require_root; xray_update_geo ;;
    update-proxy)        require_root
                         case "${1:-}" in
                             warp) warp_update ;;
                             tor) tor_update ;;
                             *) die "usage: xvei update-proxy <warp|tor>" ;;
                         esac ;;
    geo)                 geo_command "$@" ;;
    monitor)             require_root; py monitor "$@" ;;
    self-update)         [ "$#" = 0 ] || die "Usage: xvei self-update"
                         self_update ;;
    backup)              require_root
                         case "${1:-list}" in
                             list)    py backup-list "${2:-1}" ;;
                             create)  shift; py backup-create "$@" ;;
                             show)    py backup-show "${2:?usage: xvei backup show <N>}" ;;
                             diff)    py backup-diff "${2:?usage: xvei backup diff <N>}" ;;
                             restore) _apply_after backup-restore "${2:?usage: xvei backup restore <N> [--yes]}" ${3:+"$3"} ;;
                             delete)  py backup-delete "${2:?usage: xvei backup delete <N>}" ;;
                             keep)    py backup-keep ${2:+"$2"} ;;
                             *)       die "usage: xvei backup [list|create|show|diff|restore|delete|keep]" ;;
                         esac ;;
    remove|uninstall)    xvei_remove "$@" ;;
    _renew-hook)         require_root; cert_renew_hook_run ;;
    _vpn-certificate)    require_root; vpn_certificate "$1" "$2" ;;
    _vpn-prepare)        require_root; _docker_install && systemctl start docker && check_service docker ;;
    help|-h|--help)      print_help ;;
    *)                   die "Unknown command: $cmd. Run xvei help for available commands." ;;
esac
