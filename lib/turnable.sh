# shellcheck shell=bash
# Turnable (github.com/TheAirBlow/Turnable): carries client traffic through the
# TURN relays of VK calls to this server, which forwards it into a local plain
# VLESS inbound of Xray. Unstable (VK can break it at any time) and not
# anonymous (VK sees this server's IP). Config rendered by pyengine/turnconf.py.

TURNABLE_REPO="TheAirBlow/Turnable"
TURNABLE_BIN="/usr/local/bin/turnable"
TURNABLE_DIR="/etc/turnable"
TURNABLE_CONFIG="$TURNABLE_DIR/config.json"
TURNABLE_SERVICE="turnable"
TURNABLE_UNIT="/etc/systemd/system/$TURNABLE_SERVICE.service"
TURNABLE_SOCKS_SERVICE="xvei-turnable-socks"
TURNABLE_SOCKS_UNIT="/etc/systemd/system/$TURNABLE_SOCKS_SERVICE.service"

turnable_locked() (
    local previous_umask
    previous_umask="$(umask)"
    umask 077
    exec 9>>/run/xvei-turnable.lock || return 1
    flock -x 9 || return 1
    umask "$previous_umask"
    "$@"
)

turnable_socks_up() {
    local port="$1" python
    [[ "$port" =~ ^[0-9]+$ ]] || return 1
    python="$(find_python)" || return 1
    install -m 644 "$XVEI_ROOT/pyengine/turnsocks.py" "$TURNABLE_DIR/socks.py" || return 1
    cat > "$TURNABLE_SOCKS_UNIT" <<EOF
[Unit]
Description=Turnable local SOCKS5 backend (managed by xvei)
After=network.target

[Service]
DynamicUser=true
ExecStart=$python $TURNABLE_DIR/socks.py $port
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
EOF
    systemctl daemon-reload && systemctl restart "$TURNABLE_SOCKS_SERVICE"
}

turnable_socks_down() {
    [ -f "$TURNABLE_SOCKS_UNIT" ] || return 0
    systemctl stop "$TURNABLE_SOCKS_SERVICE" || return 1
    rm -f "$TURNABLE_SOCKS_UNIT" "$TURNABLE_DIR/socks.py"
    systemctl daemon-reload
}

turnable_install() (
    local arch asset release version digest tmp
    case "$(uname -m)" in
        x86_64)        arch=amd64 ;;
        aarch64|arm64) arch=arm64 ;;
        *) err "Turnable: unsupported architecture $(uname -m) (amd64 / arm64 only)"; return 1 ;;
    esac
    asset="turnable-linux-$arch"
    release="$(gh_release_asset "$TURNABLE_REPO" "$asset")" \
        || { err "Turnable: could not find a verified latest release"; return 1; }
    read -r version digest <<< "$release"
    if [ -x "$TURNABLE_BIN" ] && [ "$(cat "$TURNABLE_DIR/.version" 2>/dev/null)" = "$version" ]; then
        return 0
    fi
    log "installing Turnable $version ($arch)"
    tmp="$(mktemp "$TURNABLE_BIN.XXXXXX")" || return 1
    trap 'rm -f "$tmp"' EXIT
    gh_download_asset "$TURNABLE_REPO" "$version" "$asset" "$digest" "$tmp" \
        || { err "Turnable download or SHA-256 verification failed"; return 1; }
    mkdir -p "$TURNABLE_DIR" && chmod 755 "$tmp" && mv -fT "$tmp" "$TURNABLE_BIN" \
        && printf '%s\n' "$version" > "$TURNABLE_DIR/.version"
)

# ML-KEM key pair for the server, generated once and kept in the state
turnable_ensure_keys() {
    [ -n "$(py turnable-info pub_key 2>/dev/null)" ] && return 0
    local out priv pub
    out="$("$TURNABLE_BIN" config keygen)" || die "turnable keygen failed"
    priv="$(sed -n 's/^priv_key=//p' <<<"$out")"
    pub="$(sed -n 's/^pub_key=//p' <<<"$out")"
    [ -n "$priv" ] && [ -n "$pub" ] || die "turnable keygen: unexpected output"
    py turnable-keys --priv "$priv" --pub "$pub" || die "could not store Turnable keys"
}

# turnable_apply <rendered-config-file|"">  -- called by apply.sh
turnable_apply() {
    turnable_locked _turnable_apply "$@"
}

_turnable_apply() {
    local newcfg="$1"
    if [ -z "$newcfg" ] || [ ! -s "$newcfg" ]; then
        _turnable_down
        return
    fi
    local grp mode port dependency="" staged python
    grp="$(id -gn nobody 2>/dev/null || echo nogroup)"
    mkdir -p "$TURNABLE_DIR" || return 1
    if [ -f "$TURNABLE_DIR/.vk-call.json" ]; then
        python="$(find_python)" || return 1
        "$python" "$PYENGINE/turnable_control.py" merge-call "$newcfg" || return 1
    fi
    read -r mode port <<< "$(py turnable-info mode native_port)"
    if [ "$mode" = native ]; then
        turnable_socks_up "$port" || return 1
        dependency="Wants=$TURNABLE_SOCKS_SERVICE.service
After=$TURNABLE_SOCKS_SERVICE.service"
    fi
    staged="$(mktemp "$TURNABLE_CONFIG.XXXXXX")" || return 1
    if ! install -m 640 -g "$grp" "$newcfg" "$staged" || ! mv -fT "$staged" "$TURNABLE_CONFIG"; then
        rm -f "$staged"
        return 1
    fi
    cat > "$TURNABLE_UNIT" <<EOF || return 1
[Unit]
Description=Turnable tunnel server (managed by xvei)
After=network-online.target
Wants=network-online.target
$dependency

[Service]
User=nobody
Group=$grp
StateDirectory=turnable
WorkingDirectory=/var/lib/turnable
ExecStart=$TURNABLE_BIN server -c $TURNABLE_CONFIG
Restart=on-failure
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload && mark_managed turnable || return 1
    if [ -f "$TURNABLE_DIR/.vk-stopped" ]; then
        systemctl disable --now "$TURNABLE_SERVICE" || return 1
    else
        systemctl enable "$TURNABLE_SERVICE" >/dev/null 2>&1 || true
        if ! systemctl restart "$TURNABLE_SERVICE" || ! check_service "$TURNABLE_SERVICE"; then
            warn "Turnable failed to start; check: journalctl -u $TURNABLE_SERVICE -n40"
            return 1
        fi
    fi
    if [ "$mode" != native ]; then turnable_socks_down || return 1; fi
    turnable_check_link
}

# the turnable:// link is generated on the fly (pyengine/links.py); make sure
# Turnable can produce it
turnable_check_link() {
    local tag; tag="$(py turnable-info tag)" || return 0
    py link "$tag" >/dev/null 2>&1 || warn "could not generate the Turnable client link"
}

turnable_down() {
    turnable_locked _turnable_down
}

_turnable_down() {
    [ -f "$TURNABLE_UNIT" ] || return 0
    xvei_owns turnable || return 0
    turnable_vk_remove || return 1
    systemctl disable --now "$TURNABLE_SERVICE" 2>/dev/null || true
    turnable_socks_down || return 1
    rm -f "$TURNABLE_UNIT"
    systemctl daemon-reload
    rm -rf "$TURNABLE_DIR" "$TURNABLE_BIN"
    unmark_managed turnable
    ok "Turnable removed"
}
