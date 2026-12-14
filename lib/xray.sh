# shellcheck shell=bash
# Xray-core install / removal / validation / geo data.

XRAY_INSTALL_URL="https://github.com/XTLS/Xray-install/raw/main/install-release.sh"
XRAY_ACCESS_UNIT=/etc/systemd/system/xray.service.d/20-xvei-certificates.conf

xray_access_group() {
    groupadd -f xraycert || return 1
    systemctl cat xray.service >/dev/null 2>&1 || return 0
    if [ ! -f "$XRAY_ACCESS_UNIT" ]; then
        mkdir -p "$(dirname "$XRAY_ACCESS_UNIT")" &&
        printf '[Service]\nSupplementaryGroups=xraycert\n' > "$XRAY_ACCESS_UNIT" &&
            systemctl daemon-reload
    elif [ "${1:-}" = repair ]; then
        systemctl daemon-reload
    fi
}

xray_installed() { command -v xray >/dev/null 2>&1; }

xray_install() {
    if xray_installed; then
        log "xray already installed ($(xray version 2>/dev/null | head -1))"
        return 0
    fi
    log "installing xray-core via XTLS/Xray-install"
    run_installer "$XRAY_INSTALL_URL" @ install || die "xray install failed"
    xray_installed || die "xray install failed"
}

xray_remove_pkg() {
    xray_installed || return 0
    log "removing xray-core"
    run_installer "$XRAY_INSTALL_URL" @ remove --purge || die "Xray removal failed"
}

# xray_test <config-file>   (file must end in .json - xray infers format from it)
xray_test() {
    local out asset_dir="${XRAY_LOCATION_ASSET:-}"
    if [ -z "${XRAY_LOCATION_ASSET+x}" ]; then
        if [ -f "$GEO_UNIT" ]; then asset_dir="$GEO_CURRENT"
        else asset_dir="$(_geo_default_dir)"; fi
    fi
    [ -n "$asset_dir" ] || asset_dir="$(dirname "$(readlink -f "$(command -v xray)")")"
    out="$(XRAY_LOCATION_ASSET="$asset_dir" xray run -test -config "$1" 2>&1)" && return 0
    if [[ "$out" == *"unknown command"* || "$out" == *"unknown subcommand"* ]]; then
        out="$(XRAY_LOCATION_ASSET="$asset_dir" xray -test -config "$1" 2>&1)" && return 0
    fi
    echo "$out" >&2
    return 1
}

# show_config [file]: the config (JSON5: comments, trailing commas) re-indented
# and coloured for reading; the file itself is not touched.
show_config() {
    local f="${1:-$XRAY_CONFIG}" color=""
    [ -z "$_c_info" ] || color=--color
    [ -f "$f" ] || { err "no such file: $f"; return 1; }
    if [ -t 1 ] && command -v less >/dev/null 2>&1; then
        local keys="q - back, Up/Down/Space/PgUp/PgDn - scroll, /text - search, n - next match, g/G - top/bottom"
        log "viewing $f"
        log "keys: $keys"
        # the same hint stays in less's status line while the file is shown
        py pretty "$f" $color | less -RFX -Ps"$keys"
    elif [ -t 1 ]; then
        py pretty "$f" $color
    else
        py pretty "$f"
    fi
}

xray_restart() {
    systemctl restart xray.service || return 1
    systemctl enable xray.service >/dev/null 2>&1 || true
}
