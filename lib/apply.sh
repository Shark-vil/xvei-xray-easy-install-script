# shellcheck shell=bash
# Apply a change: provision what the config needs, validate the staged
# config.json, swap it in, restart. config.json itself is the source of truth;
# pyengine stages changed copies in $XRAY_PENDING and never edits it in place.

XRAY_PENDING="$XRAY_DIR/.xvei-config.new.json"

apply_all() {
    require_root
    state_exists || die "not installed yet (no $XVEI_STATE); run: xvei install"

    local needs; needs="$(py needs)" || return 1
    [ -n "$needs" ] && log "needs: $needs"
    if [[ " $needs " == *" xray "* ]] || [ -f "$XRAY_PENDING" ]; then
        xray_install || return 1
    fi
    if [[ " $needs " == *" naive "* ]]; then
        naive_install || return 1
    fi

    # 0. an active firewall would silently break certbot (:80) and clients;
    #    offer to open what is missing (additive only, never enables one)
    fw_check

    # 1. provision external resources.
    #    cert_issue may stop nginx/xray for a standalone challenge; nginx_setup
    #    then rewrites the fallback vhost and brings nginx back up.
    if [[ " $needs " == *" cert "* ]]; then
        local strict=""
        [[ " $needs " == *" naive "* ]] && strict=trusted
        cert_issue "$strict" || die "cannot prepare certificates"
        # a self-signed fallback or another domain moves the certificate
        local cert_rc=0
        py sync-cert >/dev/null || cert_rc=$?
        [ "$cert_rc" = 0 ] || [ "$cert_rc" = 2 ] || die "cannot sync certificate paths"
        nginx_setup || return 1
    fi

    if [[ " $needs " == *" warp "* ]]; then warp_up; else warp_down; fi
    if [[ " $needs " == *" tor "*  ]]; then tor_up;  else tor_down;  fi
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
            rm -f "$XRAY_PENDING" "$XRAY_PENDING.bak" "$hnew" "$tnew" "$nnew"
            # the change also updated the xvei state; take that back too
            [ -f "$XVEI_STATE.bak" ] && cp -f "$XVEI_STATE.bak" "$XVEI_STATE"
            return 1
        fi
        # a config xvei did not create is saved once, as it was before xvei
        # first wrote it (comments included - the rewritten one has none)
        if is_adopted && [ -f "$XRAY_CONFIG" ] && [ ! -e "$XRAY_CONFIG.xvei-orig" ]; then
            cp -p "$XRAY_CONFIG" "$XRAY_CONFIG.xvei-orig"
            log "original config saved as $XRAY_CONFIG.xvei-orig"
        fi
        [ -f "$XRAY_CONFIG" ] && cp -f "$XRAY_CONFIG" "$XRAY_CONFIG.bak"
        mv "$XRAY_PENDING" "$XRAY_CONFIG"
        rm -f "$XRAY_PENDING.bak"
        chmod 600 "$XRAY_CONFIG"
        if [ "$(state_get cert.fullchain)" = /etc/xray/certs/fullchain.pem ]; then
            chgrp xraycert "$XRAY_CONFIG" && chmod 640 "$XRAY_CONFIG" \
                || die "cannot grant Xray access to its config"
        fi
        xray_restart
        if ! check_service xray; then
            warn "xray did not come up; rolling back to the previous config"
            [ -f "$XRAY_CONFIG.bak" ] && cp -f "$XRAY_CONFIG.bak" "$XRAY_CONFIG"
            xray_restart
            rm -f "$hnew" "$tnew" "$nnew"
            return 1
        fi
    fi

    # 3. External services run from their own configs
    local service_rc=0
    hy2_apply "$hnew" || service_rc=1
    turnable_apply "$tnew" || service_rc=1
    if [ -s "$nnew" ]; then naive_apply "$nnew" || service_rc=1
    else naive_down || service_rc=1; fi
    rm -f "$hnew" "$tnew" "$nnew"

    # 4. nginx only matters while xvei has a TLS inbound
    case " $needs " in
        *" cert "*) systemctl reload nginx 2>/dev/null || true ;;
        *) nginx_teardown ;;
    esac

    # 5. server IP for the client links (REALITY / no domain)
    py set-meta --server-ip "$(server_ip)" >/dev/null 2>&1 || true

    [ "$service_rc" -eq 0 ] || return 1
    xdns_apply || return 1
    ok "applied. Xray config: $XRAY_CONFIG"
}
