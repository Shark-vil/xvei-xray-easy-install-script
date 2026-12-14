# shellcheck shell=bash
# Tor as a local SOCKS5 (127.0.0.1:9050).

tor_up() {
    ensure_bin tor
    local unit=tor
    if systemctl cat tor@default.service >/dev/null 2>&1; then unit=tor@default; fi
    if ! systemctl is-active --quiet "$unit"; then
        mark_managed tor || return 1
        systemctl enable --now "$unit" || return 1
    fi
    check_service "$unit" || return 1
    ok "tor running (SOCKS5 127.0.0.1:9050)"
}

tor_update() {
    command -v tor >/dev/null || die "Tor is not installed"
    detect_pkg
    case "$_PKG" in
        apt-get) pkg_update && DEBIAN_FRONTEND=noninteractive apt-get install -y --only-upgrade tor ;;
        dnf|yum) "$_PKG" upgrade -y tor ;;
        zypper) zypper --non-interactive update tor ;;
        pacman) die "Tor updates on Arch Linux require a full system upgrade" ;;
    esac
}

tor_down() {
    command -v tor >/dev/null 2>&1 || return 0
    xvei_owns tor || return 0
    local unit=tor
    if systemctl cat tor@default.service >/dev/null 2>&1; then unit=tor@default; fi
    systemctl is-active --quiet "$unit" || return 0
    systemctl disable --now "$unit" || return 1
    unmark_managed tor
    ok "tor stopped"
}
