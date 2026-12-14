# shellcheck shell=bash
# Hysteria2 server: installed via the official installer, config rendered by
# the python engine. Egress is direct or routed through Xray.

HY2_INSTALL_URL="https://get.hy2.sh/"

hy2_installed() { command -v hysteria >/dev/null 2>&1; }

hy2_install() {
    if hy2_installed; then
        log "hysteria already installed ($(hysteria version 2>/dev/null | awk '/^Version/{print $2}'))"
        return 0
    fi
    log "installing hysteria2 (official installer)"
    run_installer "$HY2_INSTALL_URL" || die "hysteria2 install failed"
    hy2_installed || die "hysteria binary missing after install"
}

hy2_remove_pkg() {
    hy2_installed || return 0
    xvei_owns hysteria2 || return 0
    systemctl disable --now "$HY2_SERVICE" || die "Cannot stop $HY2_SERVICE"
    log "removing hysteria2"
    run_installer "$HY2_INSTALL_URL" hysteria --remove || die "Hysteria2 removal failed"
    rm -rf "$HY2_DIR" || die "Cannot remove $HY2_DIR"
    unmark_managed hysteria2
}

# Copy the active certificate where the hysteria-server user can read it.
hy2_sync_cert() {
    mkdir -p "$HY2_DIR"
    local mode fc pk group
    group="$(systemctl show -p Group --value "$HY2_SERVICE")" || return 1
    group="${group:-root}"
    mode="$(state_get cert.mode)" || return 1
    fc="$(state_get cert.fullchain)"
    pk="$(state_get cert.privkey)"
    if [ "$mode" = "letsencrypt" ]; then
        install -m 644 "$fc" "$HY2_DIR/cert.crt" || return 1
        install -m 640 -g "$group" "$pk" "$HY2_DIR/cert.key"
    else
        if [ ! -s "$HY2_DIR/self.crt" ] || [ ! -s "$HY2_DIR/self.key" ]; then
            cert_selfsigned || return 1
        fi
        install -m 644 "$HY2_DIR/self.crt" "$HY2_DIR/cert.crt" &&
            install -m 640 -g "$group" "$HY2_DIR/self.key" "$HY2_DIR/cert.key"
    fi
}

# hy2_apply <rendered-config-file|"">  -- called by apply.sh
hy2_apply() {
    local newcfg="$1"
    if [ -z "$newcfg" ] || [ ! -s "$newcfg" ]; then
        # HY2 no longer configured: stop the service if xvei runs it
        if hy2_installed && xvei_owns hysteria2 \
            && systemctl is-enabled --quiet "$HY2_SERVICE" 2>/dev/null; then
            systemctl disable --now "$HY2_SERVICE" || return 1
            ok "hysteria2 stopped (no longer in config)"
        fi
        return 0
    fi
    hy2_install || return 1
    hy2_sync_cert || { err "Cannot prepare Hysteria2 certificates. Check $HY2_DIR and service permissions."; return 1; }
    local group
    group="$(systemctl show -p Group --value "$HY2_SERVICE")" || return 1
    install -m 640 -g "${group:-root}" "$newcfg" "$HY2_CONFIG" || return 1
    mark_managed hysteria2 || return 1
    if ! systemctl enable "$HY2_SERVICE" || ! systemctl restart "$HY2_SERVICE" || ! check_service "$HY2_SERVICE"; then
        warn "hysteria2 failed to start; check: journalctl -u $HY2_SERVICE -n40"
        return 1
    fi
}
