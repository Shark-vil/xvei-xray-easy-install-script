# shellcheck shell=bash
NAIVE_REPO="klzgrad/forwardproxy"
NAIVE_ASSET="caddy-forwardproxy-naive.tar.xz"
NAIVE_BIN="/usr/local/bin/xvei-naive-caddy"
NAIVE_DIR="/etc/xvei-naive"
NAIVE_CONFIG="$NAIVE_DIR/Caddyfile"
NAIVE_SERVICE="xvei-naive"
NAIVE_UNIT="/etc/systemd/system/$NAIVE_SERVICE.service"

naive_install() (
    if [ ! -e "$XVEI_MARKERS/naive" ] &&
        { [ -e "$NAIVE_DIR" ] || [ -e "$NAIVE_BIN" ] || systemctl cat "$NAIVE_SERVICE.service" >/dev/null 2>&1; }; then
        err "NaiveProxy: xvei-naive files or service already exist outside this installation"
        return 1
    fi
    [ ! -x "$NAIVE_BIN" ] || [ "${1:-}" = update ] || return 0
    # shortcut: upstream ships only linux/amd64, extend when it offers other builds
    [ "$(uname -m)" = x86_64 ] || { err "NaiveProxy: the upstream server build requires Linux amd64"; return 1; }
    local release version digest tmp
    release="$(gh_release_asset "$NAIVE_REPO" "$NAIVE_ASSET")" \
        || { err "NaiveProxy: could not find a verified latest server release"; return 1; }
    read -r version digest <<< "$release"
    [ ! -x "$NAIVE_BIN" ] || [ "$(cat "$NAIVE_DIR/.version" 2>/dev/null)" != "$version" ] || return 0
    log "installing NaiveProxy server $version"
    if command -v apt-get >/dev/null 2>&1; then
        ensure_bin xz xz-utils
    else
        ensure_bin xz
    fi
    tmp="$(mktemp -d "$NAIVE_BIN.XXXXXX")" || return 1
    trap 'rm -rf "$tmp"' EXIT
    gh_download_asset "$NAIVE_REPO" "$version" "$NAIVE_ASSET" "$digest" "$tmp/caddy.tar.xz" \
        && tar -xJOf "$tmp/caddy.tar.xz" caddy-forwardproxy-naive/caddy > "$tmp/caddy" \
        && chmod 755 "$tmp/caddy" \
        || { err "NaiveProxy server download, SHA-256 verification or extraction failed"; return 1; }
    if [ -f "$NAIVE_CONFIG" ]; then
        "$tmp/caddy" validate --config "$NAIVE_CONFIG" --adapter caddyfile || return 1
    fi
    mark_managed naive && mkdir -p "$NAIVE_DIR" \
        && mv -fT "$tmp/caddy" "$NAIVE_BIN" \
        && printf '%s\n' "$version" > "$NAIVE_DIR/.version"
)

naive_prepare() {
    [ "$(state_get cert.mode)" = letsencrypt ] || {
        err "NaiveProxy needs a trusted TLS certificate. Check DNS and TCP port 80, then rerun xvei apply."
        return 1
    }
    "$NAIVE_BIN" validate --config "$1" --adapter caddyfile
}

naive_apply() {
    local newcfg="$1" previous="$NAIVE_DIR/Caddyfile.previous"
    install -d -m 750 -g xraycert "$NAIVE_DIR" || return 1
    if [ ! -f "$NAIVE_UNIT" ]; then
        cat > "$NAIVE_UNIT" <<EOF
[Unit]
Description=NaiveProxy HTTPS server (managed by xvei)
After=network-online.target xray.service nginx.service
Wants=network-online.target

[Service]
Type=notify
DynamicUser=true
SupplementaryGroups=xraycert
StateDirectory=$NAIVE_SERVICE
Environment=XDG_CONFIG_HOME=/var/lib/$NAIVE_SERVICE XDG_DATA_HOME=/var/lib/$NAIVE_SERVICE
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
ExecStart=$NAIVE_BIN run --config $NAIVE_CONFIG --adapter caddyfile
Restart=on-failure
RestartSec=5
TimeoutStartSec=20

[Install]
WantedBy=multi-user.target
EOF
        if [ "$?" -ne 0 ]; then
            rm -f "$NAIVE_UNIT"
            return 1
        fi
        systemctl daemon-reload || return 1
    fi
    if [ -f "$NAIVE_CONFIG" ]; then
        cp -p "$NAIVE_CONFIG" "$previous" || return 1
    fi
    install -m 640 -g xraycert "$newcfg" "$NAIVE_CONFIG.new" &&
        mv -fT "$NAIVE_CONFIG.new" "$NAIVE_CONFIG" || return 1
    if systemctl restart "$NAIVE_SERVICE" && check_service "$NAIVE_SERVICE"; then
        rm -f "$previous"
        systemctl enable "$NAIVE_SERVICE" >/dev/null
        return
    fi
    if [ -f "$previous" ]; then
        mv -fT "$previous" "$NAIVE_CONFIG" && systemctl restart "$NAIVE_SERVICE"
    else
        systemctl stop "$NAIVE_SERVICE"
        rm -f "$NAIVE_CONFIG"
    fi
    err "NaiveProxy failed to start. Check the HTTPS port and journalctl -u $NAIVE_SERVICE -n40"
    return 1
}

naive_down() {
    [ -e "$XVEI_MARKERS/naive" ] || return 0
    if [ -f "$NAIVE_UNIT" ]; then
        systemctl disable --now "$NAIVE_SERVICE" || return 1
        systemctl clean --what=state "$NAIVE_SERVICE" 2>/dev/null || true
        rm -f "$NAIVE_UNIT"
        systemctl daemon-reload
    fi
    rm -rf "$NAIVE_DIR" "$NAIVE_BIN"
    unmark_managed naive
    ok "NaiveProxy removed"
}
