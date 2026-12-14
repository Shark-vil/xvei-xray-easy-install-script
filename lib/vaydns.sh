# shellcheck shell=bash
VAYDNS_SERVICE=xvei-vaydns.service
VAYDNS_UNIT="/etc/systemd/system/$VAYDNS_SERVICE"
VAYDNS_DIR=/var/lib/xvei/vaydns
VAYDNS_BIN=/usr/local/libexec/xvei-vaydns/vaydns-server
VAYDNS_LOCK=/run/lock/xvei-vaydns.lock

vaydns_owned() {
    [ -f "$VAYDNS_UNIT" ] && [ ! -L "$VAYDNS_UNIT" ] &&
        [ "$(head -n 1 "$VAYDNS_UNIT")" = '# Managed by XVEI' ]
}

vaydns_down() {
    vaydns_owned || return 0
    systemctl disable --now "$VAYDNS_SERVICE" || return 1
    rm -f -- "$VAYDNS_UNIT" && systemctl daemon-reload || return 1
    rm -f -- "$VAYDNS_DIR/server.key" "$VAYDNS_DIR/server.pub" "$VAYDNS_BIN"
    rmdir "$VAYDNS_DIR" "$(dirname -- "$VAYDNS_BIN")" 2>/dev/null || true
}

vaydns_ready() {
    local attempt
    for attempt in 1 2 3; do
        if systemctl is-active --quiet "$VAYDNS_SERVICE" && py vaydns listener; then return 0; fi
        sleep 1
    done
    return 1
}

vaydns_apply() (
    require_root
    exec 8>"$VAYDNS_LOCK" || return 1
    flock -n 8 || die "another VayDNS operation is running"
    if [ "${1:-}" = remove ] || ! state_get vaydns.tag >/dev/null 2>&1; then
        vaydns_down
        return
    fi

    local version arch asset checksum tmp
    version="$(systemctl --version | awk 'NR==1 {print $2}')" || return 1
    [[ "$version" =~ ^[0-9]+$ ]] && [ "$version" -ge 247 ] ||
        die "VayDNS needs systemd 247 or newer for isolated access to its private key"
    if ! vaydns_owned && { [ -e "$VAYDNS_UNIT" ] || [ -L "$VAYDNS_UNIT" ] ||
                          systemctl cat "$VAYDNS_SERVICE" >/dev/null 2>&1; }; then
        die "$VAYDNS_SERVICE is already managed outside XVEI"
    fi
    if ! command -v dig >/dev/null 2>&1; then
        detect_pkg
        case "$_PKG" in
            apt-get) ensure_bin dig dnsutils ;;
            pacman)  ensure_bin dig bind ;;
            *)       ensure_bin dig bind-utils ;;
        esac
    fi
    command -v dig >/dev/null || die "dig is required to verify the DNS listener"
    tmp="$(mktemp -d)" || return 1
    trap 'rm -f -- "$tmp/$VAYDNS_SERVICE" "$tmp/binary" "$tmp/server.key" "$tmp/server.pub" "$tmp/previous"; rmdir "$tmp"' EXIT
    py vaydns unit > "$tmp/$VAYDNS_SERVICE" || return 1

    if vaydns_owned; then
        if ! cmp -s "$tmp/$VAYDNS_SERVICE" "$VAYDNS_UNIT"; then
            [ "${1:-}" = route ] || die "VayDNS settings differ from the installed service"
            cp -- "$VAYDNS_UNIT" "$tmp/previous" || return 1
            if ! { install -m 644 "$tmp/$VAYDNS_SERVICE" "$VAYDNS_UNIT" && systemctl daemon-reload &&
                   systemctl restart "$VAYDNS_SERVICE" && vaydns_ready; }; then
                install -m 644 "$tmp/previous" "$VAYDNS_UNIT" && systemctl daemon-reload &&
                    systemctl restart "$VAYDNS_SERVICE"
                return 1
            fi
        fi
        systemctl start "$VAYDNS_SERVICE" && vaydns_ready || return 1
        [ "${1:-}" = route ] || fw_check || return 1
    else
        case "$(uname -m)" in
            x86_64) arch=amd64; checksum=2db606ab570743950ed5c67af2181199b7c619e5eb793bf6265e9a34729890d3 ;;
            aarch64|arm64) arch=arm64; checksum=8755e68cc7a0b725da78d811f90670c7042375ad5a9abef400bf6fc1c8af959b ;;
            *) die "VayDNS is supported on Linux x86_64 and arm64" ;;
        esac
        asset="vaydns-server-linux-$arch"
        gh_download_asset net2share/vaydns v0.2.8 "$asset" "$checksum" "$tmp/binary" || return 1
        chmod 0755 "$tmp/binary" || return 1
        (umask 077; "$tmp/binary" -gen-key -privkey-file "$tmp/server.key" -pubkey-file "$tmp/server.pub") || return 1
        install -d -m 0755 "$(dirname -- "$VAYDNS_BIN")" &&
            install -d -m 0700 "$VAYDNS_DIR" &&
            install -m 0755 "$tmp/binary" "$VAYDNS_BIN" &&
            install -m 0600 "$tmp/server.key" "$tmp/server.pub" "$VAYDNS_DIR/" &&
            install -m 0644 "$tmp/$VAYDNS_SERVICE" "$VAYDNS_UNIT" || return 1
        if ! { systemctl daemon-reload && systemctl start "$VAYDNS_SERVICE" &&
               vaydns_ready && fw_check && systemctl enable "$VAYDNS_SERVICE"; }; then
            vaydns_down || err "could not roll back $VAYDNS_SERVICE"
            err "VayDNS failed to start; check journalctl -u $VAYDNS_SERVICE"
            return 1
        fi
    fi
    py vaydns dns || warn "check the A and NS records with xvei vaydns status after DNS propagation"
    ok "VayDNS / DNSTT is running"
)

vaydns_apply_change() (
    local snapshot revision
    revision="$(sha256sum "$XVEI_STATE")" || return 1
    snapshot="$(mktemp "$XVEI_STATE.vaydns.XXXXXXXX")" || return 1
    trap 'rm -f -- "$snapshot"' EXIT
    if [ -f "$XVEI_STATE.bak" ]; then
        cp -- "$XVEI_STATE.bak" "$snapshot" || return 1
    fi
    if ! vaydns_apply "${1:-}"; then
        if [ "$(sha256sum "$XVEI_STATE")" = "$revision" ]; then
            if [ -s "$snapshot" ]; then
                mv -fT -- "$snapshot" "$XVEI_STATE" || err "could not restore the previous XVEI state"
            else
                rm -f -- "$XVEI_STATE" || err "could not roll back the new XVEI state"
            fi
        else
            err "XVEI state changed during VayDNS setup; keeping the newer state"
        fi
        return 1
    fi
)

vaydns_status() {
    local rc=0
    py vaydns profile || return 1
    systemctl is-active "$VAYDNS_SERVICE" || rc=1
    py vaydns listener || rc=1
    py vaydns dns || rc=1
    return "$rc"
}
