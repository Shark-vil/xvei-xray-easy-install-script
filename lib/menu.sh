# shellcheck shell=bash
# Interactive editor. Each section delegates state mutation to the python engine
# and runs apply_all() whenever something changed.

_menu_apply_if_changed() {
    local rc=$1
    case $rc in
        0) apply_all ;;
        3) xdns_apply ;;
        5) vaydns_apply_change ;;
        6) vaydns_apply_change route ;;
        2) log "no changes" ;;
        *) err "operation failed" ;;
    esac
}

# qr_show <title> <link>: a titled QR code with the link under it
qr_show() {
    ui_header "QR $_s_sep $1"
    if command -v qrencode >/dev/null 2>&1; then
        if [ -n "${XVEI_ASCII:-}" ]; then
            qrencode -t ANSI "$2"
        else
            qrencode -t ANSIUTF8 "$2"
        fi
    else
        warn "qrencode is not installed; only the link is shown"
    fi
    echo "$2"
}

menu_links() {
    py show-links
    local picked
    # pick an inbound (and a client) for a QR code until Back
    while picked="$(py qr-pick)" && [ -n "$picked" ]; do
        qr_show "${picked%%$'\t'*}" "${picked#*$'\t'}"
    done
}

# _svc_line <label> <unit>: one service with its state, if it is installed
_svc_line() {
    systemctl cat "$2" >/dev/null 2>&1 || return 0
    if systemctl is-active --quiet "$2"; then
        printf '  %s%s%s %-12s %sactive%s\n' "$_c_ok" "$_s_on" "$_c_off" "$1" "$_c_ok" "$_c_off"
    else
        printf '  %s%s%s %-12s %sinactive%s\n' "$_c_err" "$_s_off" "$_c_off" "$1" "$_c_err" "$_c_off"
    fi
}

menu_status() {
    py summary
    ui_header "Services"
    _svc_line xray xray.service
    _svc_line hysteria2 "$HY2_SERVICE.service"
    _svc_line turnable "$TURNABLE_SERVICE.service"
    _svc_line NaiveProxy "$NAIVE_SERVICE.service"
    _svc_line nginx nginx.service
    if systemctl cat tor@default.service >/dev/null 2>&1; then _svc_line tor tor@default.service
    else _svc_line tor tor.service; fi
    local vpn_kind
    for vpn_kind in amneziawg wireguard wireguard-wss; do
        local vpn_state
        vpn_state="$(docker inspect --format '{{if eq (index .Config.Labels "org.xvei.vpn") "'"$vpn_kind"'"}}{{.State.Status}}{{end}}' "xvei-$vpn_kind" 2>/dev/null)"
        [ -z "$vpn_state" ] || printf '  %-16s %s\n' "$vpn_kind" "$vpn_state"
    done
    if _xdns_owned "$XDNS_CONTAINER"; then
        docker inspect -f '  XDNS {{index .Config.Labels "org.xvei.xray.version"}}: {{.State.Status}}' "$XDNS_CONTAINER"
    fi
    if command -v docker >/dev/null 2>&1 \
        && docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$WARP_CONTAINER"; then
        if docker ps --format '{{.Names}}' | grep -qx "$WARP_CONTAINER"; then
            printf '  %s%s%s %-12s %srunning%s\n' "$_c_ok" "$_s_on" "$_c_off" warp "$_c_ok" "$_c_off"
        else
            printf '  %s%s%s %-12s %sstopped%s\n' "$_c_err" "$_s_off" "$_c_off" warp "$_c_err" "$_c_off"
        fi
    fi
}

menu_tunnels() {
    ui_header "Tunnels"
    ui_opt 1 "Xray connections" "VLESS / VMess / Trojan / Shadowsocks"
    ui_opt 2 "Proxy and DNS connections" "Hysteria2 / NaiveProxy / Turnable / XDNS / DNSTT"
    ui_opt 3 "WireGuard connections" "AmneziaWG / WireGuard / WireGuard over WSS"
    ui_opt 4 "Standalone connections" "AnyTLS / TrustTunnel / ShadowTLS v3 / TUIC"
    ui_back
    case "$(read_value Choose 0)" in
        1) py menu inbounds; _menu_apply_if_changed $? ;;
        2) py menu services; _menu_apply_if_changed $? ;;
        3) menu_vpn ;;
        4) menu_standalone_tunnels ;;
    esac
}

menu_standalone_tunnels() {
    local kind client
    read -r kind <<< "$(read_value 'Protocol (anytls / trusttunnel / shadowtls / tuic)')"
    case "$kind" in anytls|trusttunnel|shadowtls|tuic) ;; *) return ;; esac
    ui_opt 1 "Enable" "use the saved settings or the XVEI domain"
    ui_opt 2 "Stop"
    ui_opt 3 "Client profile"
    ui_opt 4 "Add client"
    ui_opt 5 "Revoke client"
    ui_back
    local action
    case "$(read_value Choose 0)" in
        1) tunnel_command enable "$kind"; return ;;
        2) tunnel_command disable "$kind"; return ;;
        3) action=config ;;
        4) action=add-client ;;
        5) action=revoke-client ;;
        *) return ;;
    esac
    client="$(read_value 'Client name' default)"
    tunnel_command "$action" "$kind" "$client"
}

main_menu() {
    require_root
    if ! state_exists; then
        if xray_installed && [ -f "$XRAY_CONFIG" ]; then
            confirm "An existing Xray setup was found. Adopt it? (nothing is changed)" \
                && { wizard_install; return; }
        else
            confirm "xvei is not installed here. Run the installer now?" && { wizard_install; return; }
        fi
        return 0
    fi
    # a change staged by a run that never got to apply it is stale
    rm -f "$XRAY_PENDING" "$XRAY_PENDING.bak"
    while true; do
        local domain; domain="$(state_get domain)"
        ui_header "XVEI${domain:+ $_s_sep $domain}"
        ui_group "Configure"
        ui_opt 1 "Tunnels" "add / manage connections and clients"
        ui_opt 2 "Outbounds" "WARP / TOR / share links"
        ui_opt 3 "Routing rules" "block / direct / tunnels"
        ui_opt 4 "Routing template" "country / popular, exit mode"
        ui_opt 5 "Website" "auth / static preset / mirror"
        ui_group "View"
        ui_opt 7 "Links / QR codes"
        ui_opt 8 "Status" "summary and services"
        ui_opt 9 "config.json"
        ui_group "Maintenance"
        ui_opt 10 "Firewall" "open ports / lockdown (optional)"
        ui_opt 11 "Updates" "xvei / xray / services / WARP / Tor / geo data"
        ui_opt 12 "Backups" "view / compare / roll back / back up now"
        ui_opt 13 "Geodata" "default / v2fly / RunetFreedom / Loyalsoldier / Iran"
        ui_opt 14 "Monitor" "service and connectivity checks"
        ui_opt 15 "Uninstall xvei"
        ui_back Exit
        local c; c="$(read_value "Choose" 0)"
        case "$c" in
            1) menu_tunnels ;;
            2) py menu outbounds; _menu_apply_if_changed $? ;;
            3) py menu rules;     _menu_apply_if_changed $? ;;
            4) py menu template;  _menu_apply_if_changed $? ;;
            5) py menu site;      _menu_apply_if_changed $? ;;
            7) menu_links ;;
            8) menu_status ;;
            9) show_config ;;
            10) menu_firewall ;;
            11) check_updates ;;
            12) py menu backups;  _menu_apply_if_changed $? ;;
            13) geo_command status
                local source; source="$(read_value "Source (default/v2fly/runetfreedom/loyalsoldier/iran)")"
                [ -z "$source" ] || geo_command set "$source" ;;
            14) py monitor ;;
            15) xvei_remove && exit 0 ;;
            0|"") return 0 ;;
            *) warn "unknown choice" ;;
        esac
    done
}
