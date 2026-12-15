# shellcheck shell=bash
VK_TURN_REPO=cacggghp/vk-turn-proxy
VK_TURN_BIN=/usr/local/bin/xvei-vk-turn-server
VK_TURN_DIR=/var/lib/xvei/vk-turn-proxy
VK_TURN_UNITS=/etc/systemd/system

vk_turn_locked() (
    umask 077
    exec 9>>/run/xvei-vk-turn.lock && flock -x 9 || return 1
    "$@"
)

vk_turn_release() {
    local arch
    case "$(uname -m)" in
        x86_64) arch=amd64 ;;
        aarch64|arm64) arch=arm64 ;;
        *) err "vk-turn-proxy requires Linux amd64 or arm64"; return 1 ;;
    esac
    VK_TURN_ASSET="server-linux-$arch"
    local release
    release="$(gh_release_asset "$VK_TURN_REPO" "$VK_TURN_ASSET" "${1:-}")" || {
        err "Cannot verify the vk-turn-proxy release. Check GitHub access and try again."
        return 1
    }
    read -r VK_TURN_VERSION VK_TURN_DIGEST <<< "$release"
}

_vk_turn_started() {
    sleep 1
    check_service "$1" || { err "Check journalctl -u $1 -n 40"; return 1; }
}

_vk_turn_install() (
    local version="${1:-}" work service rc=0 active=()
    if [ -x "$VK_TURN_BIN" ] && [ -z "$version" ] && [ "${2:-}" != update ]; then return 0; fi
    vk_turn_release "$version" || return 1
    if [ -x "$VK_TURN_BIN" ] && [ "$(cat "$VK_TURN_DIR/version" 2>/dev/null)" = "$VK_TURN_VERSION" ]; then
        ok "vk-turn-proxy $VK_TURN_VERSION is installed"
        return 0
    fi
    install -d -m 700 "$VK_TURN_DIR" || return 1
    work="$(mktemp -d "$VK_TURN_BIN.XXXXXX")" || return 1
    trap 'rm -f -- "$work/new" "$work/previous"; rmdir "$work"' EXIT
    gh_download_asset "$VK_TURN_REPO" "$VK_TURN_VERSION" "$VK_TURN_ASSET" "$VK_TURN_DIGEST" "$work/new" \
        || { err "vk-turn-proxy download or SHA-256 verification failed"; return 1; }
    chmod 755 "$work/new" && "$work/new" -h >/dev/null 2>&1 || return 1
    if [ -e "$VK_TURN_BIN" ]; then cp -p "$VK_TURN_BIN" "$work/previous" || return 1; fi
    for service in vk-turn-vless vk-turn-wireguard; do
        if xvei_owns "$service" && systemctl is-active --quiet "$service.service"; then active+=("$service.service"); fi
    done
    mv -fT "$work/new" "$VK_TURN_BIN" || return 1
    for service in "${active[@]}"; do
        systemctl restart "$service" && _vk_turn_started "$service" || rc=1
    done
    if [ "$rc" = 0 ] && (printf '%s\n' "$VK_TURN_VERSION" > "$VK_TURN_DIR/.version.new" &&
            mv -fT "$VK_TURN_DIR/.version.new" "$VK_TURN_DIR/version"); then
        ok "vk-turn-proxy $VK_TURN_VERSION"
        return 0
    fi
    if [ -f "$work/previous" ]; then
        mv -fT "$work/previous" "$VK_TURN_BIN" || {
            trap - EXIT
            err "Restore the previous vk-turn-proxy binary from $work/previous"
            return 1
        }
        for service in "${active[@]}"; do systemctl restart "$service" && _vk_turn_started "$service" || true; done
    else
        rm -f "$VK_TURN_BIN"
    fi
    return 1
)

_vk_turn_managed() {
    local service="$1"
    if ! xvei_owns "$service" && systemctl cat "$service.service" >/dev/null 2>&1; then
        err "$service.service already exists outside XVEI; resolve the unit conflict"
        return 1
    fi
}

_vk_turn_prepare() {
    local needs="$1" mode
    for mode in vless wireguard; do
        if [[ " $needs " == *" vk-turn-$mode "* ]]; then
            _vk_turn_managed "vk-turn-$mode" && py vk-turn-proxy endpoint "$mode" >/dev/null || return 1
        fi
    done
    if [ ! -x "$VK_TURN_BIN" ]; then _vk_turn_install v1.8.3; fi
}

_vk_turn_apply_mode() (
    local mode="$1" service="vk-turn-$1" unit spec port local_port flag="" bind_cap="" work
    unit="$VK_TURN_UNITS/$service.service"
    spec="$(py vk-turn-proxy endpoint "$mode")" || return 1
    if [ -z "$spec" ]; then _vk_turn_remove "$service"; return; fi
    _vk_turn_managed "$service" || return 1
    read -r port local_port <<< "$spec"
    [[ "$port" =~ ^[0-9]+$ && "$local_port" =~ ^[0-9]+$ ]] || return 1
    if [ "$mode" = vless ]; then flag=" -vless"; fi
    if [ "$port" -lt 1024 ]; then bind_cap=CAP_NET_BIND_SERVICE; fi
    work="$(mktemp -d "$VK_TURN_UNITS/.xvei-vk-turn.XXXXXX")" || return 1
    trap 'rm -f -- "$work/new" "$work/previous"; rmdir "$work"' EXIT
    cat > "$work/new" <<EOF || return 1
[Unit]
Description=vk-turn-proxy ($mode)
After=network-online.target xray.service
Wants=network-online.target

[Service]
DynamicUser=yes
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
CapabilityBoundingSet=$bind_cap
AmbientCapabilities=$bind_cap
ExecStart=$VK_TURN_BIN -listen 0.0.0.0:$port -connect 127.0.0.1:$local_port$flag
Restart=on-failure
RestartSec=5
TimeoutStopSec=8s

[Install]
WantedBy=multi-user.target
EOF
    if cmp -s "$work/new" "$unit"; then
        if [ -f "$VK_TURN_DIR/$service.stopped" ]; then
            systemctl disable --now "$service.service"
            return
        fi
        if systemctl is-active --quiet "$service.service"; then return 0; fi
        _vk_turn_start "$service"
        return
    fi
    if [ -f "$unit" ]; then cp -p "$unit" "$work/previous" || return 1; fi
    chmod 644 "$work/new" && mv -fT "$work/new" "$unit" || return 1
    if systemctl daemon-reload && mark_managed "$service"; then
        if { [ -f "$VK_TURN_DIR/$service.stopped" ] && systemctl disable --now "$service.service"; } || {
            [ ! -f "$VK_TURN_DIR/$service.stopped" ] &&
            systemctl enable "$service.service" && systemctl restart "$service.service" &&
                _vk_turn_started "$service.service"
        }; then return 0; fi
    fi
    if [ -f "$work/previous" ]; then
        mv -fT "$work/previous" "$unit" || {
            trap - EXIT
            err "Restore the previous unit from $work/previous"
            return 1
        }
        systemctl daemon-reload
        if [ ! -f "$VK_TURN_DIR/$service.stopped" ]; then systemctl restart "$service.service"; fi
    else
        systemctl disable --now "$service.service" 2>/dev/null || true
        rm -f "$unit"
        unmark_managed "$service"
        systemctl daemon-reload
    fi
    return 1
)

_vk_turn_remove() {
    local service="$1"
    xvei_owns "$service" || return 0
    if [ -f "$VK_TURN_UNITS/$service.service" ]; then
        systemctl disable --now "$service.service" || return 1
        rm -f "$VK_TURN_UNITS/$service.service" && systemctl daemon-reload || return 1
    fi
    rm -f "$VK_TURN_DIR/$service.stopped" "$VK_TURN_DIR/$service.call" "$VK_TURN_DIR/$service.call.bak" \
        && unmark_managed "$service"
}

_vk_turn_apply() {
    local mode rc=0
    for mode in vless wireguard; do _vk_turn_apply_mode "$mode" || rc=1; done
    if [ "$rc" = 0 ] && ! xvei_owns vk-turn-vless && ! xvei_owns vk-turn-wireguard; then
        _vk_turn_down || rc=1
    fi
    return "$rc"
}

vk_turn_apply() {
    vk_turn_locked _vk_turn_apply || return 1
    if ! xvei_owns vk-turn-vless && ! xvei_owns vk-turn-wireguard; then
        vk_turn_vk_command remove
    fi
}

_vk_turn_down() {
    _vk_turn_remove vk-turn-vless && _vk_turn_remove vk-turn-wireguard || return 1
    if [ -f "$VK_TURN_DIR/version" ]; then rm -f "$VK_TURN_BIN" "$VK_TURN_DIR/version"; fi
}

_vk_turn_start() {
    local service="$1"
    if systemctl enable --now "$service.service" && _vk_turn_started "$service.service"; then
        rm -f "$VK_TURN_DIR/$service.stopped"
    else
        if [ -f "$VK_TURN_DIR/$service.stopped" ]; then systemctl disable --now "$service.service"; fi
        return 1
    fi
}

_vk_turn_stop() {
    local service="$1"
    systemctl disable --now "$service.service" && touch "$VK_TURN_DIR/$service.stopped" || return 1
    if systemctl is-failed --quiet "$service.service"; then systemctl reset-failed "$service.service"; fi
}

_vk_turn_service() {
    local service="vk-turn-$2"
    xvei_owns "$service" || die "Set up $service with xvei add-inbound first"
    case "$1" in
        start) _vk_turn_start "$service" ;;
        stop) _vk_turn_stop "$service" ;;
        restart)
            if [ -f "$VK_TURN_DIR/$service.stopped" ]; then _vk_turn_start "$service"
            else systemctl restart "$service.service" && _vk_turn_started "$service.service"; fi ;;
        status) systemctl is-active "$service.service" || [ "$?" = 3 ] ;;
        call|profile) py vk-turn-proxy "$@" ;;
    esac
}

vk_turn_command() {
    require_root
    if [ "$#" = 1 ] && [ "$1" = update ]; then
        [ -x "$VK_TURN_BIN" ] && [ -f "$VK_TURN_DIR/version" ] || die "Set up vk-turn-proxy first"
        vk_turn_locked _vk_turn_install "" update
        return
    fi
    case "${2:-}" in vless|wireguard) ;; *) die "Choose vless or wireguard. See xvei help." ;; esac
    case "$1:$#" in
        profile:2|call:3|start:2|stop:2|restart:2|status:2) vk_turn_locked _vk_turn_service "$@" ;;
        profile:3) [ "$3" = --json ] && vk_turn_locked _vk_turn_service "$@" ;;
        call:4) [ "$4" = --json ] && vk_turn_locked _vk_turn_service "$@" ;;
        *) die "See xvei help for vk-turn-proxy commands" ;;
    esac
}
