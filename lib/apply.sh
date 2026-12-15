# shellcheck shell=bash
# Apply a change: provision what the config needs, validate the staged
# config.json, swap it in, restart. config.json itself is the source of truth;
# pyengine stages changed copies in $XRAY_PENDING and never edits it in place.

XRAY_PENDING="$XRAY_DIR/.xvei-config.new.json"

xray_repair() (
    require_root
    [ -f "$XRAY_CONFIG" ] || die "no Xray config at $XRAY_CONFIG"
    systemctl cat xray.service >/dev/null 2>&1 || die "xray.service is not installed"
    adopt_preflight

    local work staged lineage domain rc=0
    work="$(mktemp -d "$XRAY_DIR/.xvei-repair.XXXXXX")" || return 1
    trap 'rm -f -- "$staged"; rmdir "$work"' EXIT
    staged="$work/config.json"
    lineage="$(py repair-cert "$staged")" || return 1
    if [ -n "$lineage" ]; then
        domain="$(state_get domain)"
        [ -z "$domain" ] || [ "$domain" = "$lineage" ] ||
            die "Xray uses Certbot lineage '$lineage', but xvei manages '$domain'"
    fi
    xray_access_group repair || die "cannot configure the Xray service group"
    if [ -n "$lineage" ]; then
        _cert_copy_xray "/etc/letsencrypt/live/$lineage" || die "cannot copy Xray certificates"
    fi
    xray_test "$staged" && xray_activate_config "$staged" repair || return 1
    if [ -n "$lineage" ]; then
        state_exists || py adopt >/dev/null || return 1
        py set-meta --domain "$lineage" --cert-mode letsencrypt \
            --cert-fullchain /etc/xray/certs/fullchain.pem \
            --cert-privkey /etc/xray/certs/privkey.pem >/dev/null || rc=$?
        [ "$rc" = 0 ] || [ "$rc" = 2 ] || die "cannot save repaired certificate paths"
        _cert_install_deploy_hook "$lineage"
        if command -v certbot >/dev/null 2>&1; then _cert_enable_renew_timer; fi
    fi
    ok "Xray access repaired"
)

# Keep the previous inode's access settings available until startup succeeds.
xray_activate_config() {
    local staged="$1" repair="${2:-}" rollback
    if [ "$repair" = repair ] || { [ ! -e "$XRAY_CONFIG" ] && [ -f "$XRAY_ACCESS_UNIT" ]; }; then
        chown root:xraycert "$staged" && chmod 640 "$staged" || return 1
    elif [ -f "$XRAY_CONFIG" ]; then
        cp --attributes-only --preserve=mode,ownership -- "$XRAY_CONFIG" "$staged" || return 1
    fi

    rollback="$(mktemp -d "$XRAY_DIR/.xvei-rollback.XXXXXX")" || return 1
    if [ -f "$XRAY_CONFIG" ] && ! cp -a -- "$XRAY_CONFIG" "$rollback/config.json"; then
        rmdir "$rollback"
        return 1
    fi
    if ! mv -fT -- "$staged" "$XRAY_CONFIG"; then
        rm -f -- "$rollback/config.json"
        rmdir "$rollback"
        return 1
    fi
    # Type=simple can report a successful restart before Xray reads its config.
    if xray_restart && sleep 1 && check_service xray; then
        rm -f -- "$rollback/config.json"
        rmdir "$rollback"
        return 0
    fi
    warn "xray did not come up; rolling back to the previous config"
    if [ -e "$rollback/config.json" ] || [ -L "$rollback/config.json" ]; then
        mv -fT -- "$rollback/config.json" "$XRAY_CONFIG" ||
            { err "rollback failed; previous config saved at $rollback/config.json"; return 1; }
        xray_restart && sleep 1 && check_service xray || warn "Previous config restored. Check journalctl -u xray."
    else
        rm -f -- "$XRAY_CONFIG"
    fi
    rmdir "$rollback"
    return 1
}

_reject_pending() {
    if [ -f "$XVEI_STATE.previous" ]; then
        mv -fT -- "$XVEI_STATE.previous" "$XVEI_STATE" ||
            { err "Restore $XVEI_STATE.previous manually before retrying."; return 1; }
    else
        warn "No matching state snapshot. Check xvei backup list before retrying."
    fi
    rm -f "$XRAY_PENDING" "$XRAY_PENDING.bak"
}

apply_all() {
    require_root
    state_exists || die "not installed yet (no $XVEI_STATE); run: xvei install"
    systemctl show -p Version --value >/dev/null 2>&1 || die "Cannot apply without systemd. Check the service manager on this server."
    py vpn-check-ports || return 1

    local needs; needs="$(py needs)" || return 1
    [ -n "$needs" ] && log "needs: $needs"
    if [[ " $needs " == *" xray "* ]] || [ -f "$XRAY_PENDING" ]; then
        xray_install || return 1
        if [ ! -f "$XRAY_PENDING" ]; then
            xray_test "$XRAY_CONFIG" || return 1
        fi
    fi
    if [[ " $needs " == *" naive "* ]]; then
        naive_install || return 1
    fi
    if [[ " $needs " == *" vk-turn-vless "* || " $needs " == *" vk-turn-wireguard "* ]]; then
        vk_turn_locked _vk_turn_prepare "$needs" || return 1
    fi

    # 0. an active firewall would silently break certbot (:80) and clients;
    #    offer to open what is missing (additive only, never enables one)
    fw_check || return 1

    # 1. provision external resources.
    #    cert_issue may stop nginx/xray for a standalone challenge; nginx_setup
    #    then rewrites the fallback vhost and brings nginx back up.
    if [[ " $needs " == *" cert "* ]]; then
        local strict=""
        if [[ " $needs " == *" naive "* || " $needs " == *" trusted-cert "* ]]; then strict=trusted; fi
        cert_issue "$strict" || die "cannot prepare certificates"
        # a self-signed fallback or another domain moves the certificate
        local cert_rc=0
        py sync-cert >/dev/null || cert_rc=$?
        [ "$cert_rc" = 0 ] || [ "$cert_rc" = 2 ] || die "cannot sync certificate paths"
        nginx_setup || return 1
    fi

    if [[ " $needs " == *" warp "* ]]; then warp_up; else warp_down; fi || return 1
    if [[ " $needs " == *" tor "*  ]]; then tor_up; else tor_down; fi || return 1
    if [[ " $needs " == *" turnable "* ]]; then
        if ! turnable_install; then
            [ -x "$TURNABLE_BIN" ] || die "cannot install Turnable"
            warn "using the installed Turnable binary"
        fi
        turnable_ensure_keys
    fi

    local hnew="$XRAY_DIR/.xvei-hy2.new.yaml" tnew="$XRAY_DIR/.xvei-turnable.new.json"
    local nnew="$XRAY_DIR/.xvei-naive.new.Caddyfile"
    rm -f "$hnew" "$tnew" "$nnew"
    py build --hy2-out "$hnew" --turnable-out "$tnew" --naive-out "$nnew" >/dev/null \
        || die "config generation failed"
    if [ -s "$nnew" ] && ! naive_prepare "$nnew"; then
        rm -f "$hnew" "$tnew" "$nnew"
        return 1
    fi

    # 2. the staged config.json: validate before touching the live one
    if [ -f "$XRAY_PENDING" ]; then
        xray_installed || die "xray is not installed"
        if ! xray_test "$XRAY_PENDING"; then
            err "the changed config failed validation; $XRAY_CONFIG was not touched"
            _reject_pending
            rm -f "$hnew" "$tnew" "$nnew"
            return 1
        fi
        # a config xvei did not create is saved once, as it was before xvei
        # first wrote it (comments included - the rewritten one has none)
        if is_adopted && [ -f "$XRAY_CONFIG" ] && [ ! -e "$XRAY_CONFIG.xvei-orig" ]; then
            cp -p "$XRAY_CONFIG" "$XRAY_CONFIG.xvei-orig" || return 1
            log "original config saved as $XRAY_CONFIG.xvei-orig"
        fi
        if ! xray_activate_config "$XRAY_PENDING"; then
            _reject_pending
            rm -f "$hnew" "$tnew" "$nnew"
            return 1
        fi
        rm -f "$XRAY_PENDING.bak" "$XVEI_STATE.previous" "$XVEI_STATE.previous.bak"
    fi

    if [[ " $needs " == *" xray "* ]] && ! systemctl is-active --quiet xray.service; then
        xray_restart && sleep 1 && check_service xray || return 1
    fi

    # 3. External services run from their own configs
    local service_rc=0
    hy2_apply "$hnew" || service_rc=1
    turnable_apply "$tnew" || service_rc=1
    if [[ " $needs " == *" vk-turn-vless "* || " $needs " == *" vk-turn-wireguard "* ]] ||
            xvei_owns vk-turn-vless || xvei_owns vk-turn-wireguard; then
        vk_turn_apply || service_rc=1
    fi
    if [ -s "$nnew" ]; then naive_apply "$nnew" || service_rc=1
    else naive_down || service_rc=1; fi
    rm -f "$hnew" "$tnew" "$nnew"

    # nginx_setup already validated and restarted nginx.
    if [[ " $needs " != *" cert "* ]]; then nginx_teardown || return 1; fi

    # 5. server IP for the client links (REALITY / no domain)
    local ip rc=0
    ip="$(state_get server_ip)" || return 1
    if [ -z "$ip" ]; then
        ip="$(server_ip)"
        if [ -n "$ip" ]; then
            py set-meta --server-ip "$ip" >/dev/null || rc=$?
            [ "$rc" = 0 ] || [ "$rc" = 2 ] || return 1
        else
            warn "No server address detected. Set it with xvei set-meta --server-ip ADDRESS."
        fi
    fi

    [ "$service_rc" -eq 0 ] || return 1
    xdns_apply || return 1
    vaydns_apply || return 1
    ok "Settings applied"
}
