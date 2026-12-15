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
        2) return 0 ;;
        *) err "Operation failed. Check the message above."; return 1 ;;
    esac
}

# qr_show <title> <link>: a titled QR code with the link under it
qr_show() {
    ui_header "QR $_s_sep $1"
    if [ -t 1 ] && command -v qrencode >/dev/null 2>&1; then
        if [ -z "$_c_info" ]; then
            qrencode -t ASCII "$2"
        elif [ -n "${XVEI_ASCII:-}" ]; then
            qrencode -t ANSI "$2"
        else
            qrencode -t ANSIUTF8 "$2"
        fi
    else
        warn "QR needs qrencode and a terminal. Showing the link only."
    fi
    echo "$2"
}

menu_links() {
    py show-links || return 1
    local picked
    # pick an inbound (and a client) for a QR code until Back
    while picked="$(py qr-pick)" && [ -n "$picked" ]; do
        qr_show "${picked%%$'\t'*}" "${picked#*$'\t'}"
    done
}

# _svc_line <label> <unit>: one service with its state, if it is installed
_svc_line() {
    local status color="$_c_err" icon="$_s_off"
    if status="$(systemctl is-active "$2" 2>/dev/null)" && [ "$status" = active ]; then
        color="$_c_ok"; icon="$_s_on"
    else
        systemctl cat "$2" >/dev/null 2>&1 || return 0
    fi
    seen=1
    printf '  %s%s%s %-14s %s%s%s\n' "$color" "$icon" "$_c_off" "$1" "$color" "${status:-unknown}" "$_c_off"
}

menu_status() {
    py summary || return 1
    ui_header "Services"
    local kind seen=0 rc=0
    if ! systemctl show -p Version --value >/dev/null 2>&1; then
        rc=1
        warn "Service state unavailable. Check systemd on the server."
    else
        for kind in anytls trusttunnel shadowtls tuic; do
            _svc_line "$kind" "xvei-$kind.service"
        done
        _svc_line xray xray.service
        _svc_line hysteria2 "$HY2_SERVICE.service"
        _svc_line turnable "$TURNABLE_SERVICE.service"
        if xvei_owns vk-turn-vless; then _svc_line "vk-turn VLESS" vk-turn-vless.service; fi
        if xvei_owns vk-turn-wireguard; then _svc_line "vk-turn WireGuard" vk-turn-wireguard.service; fi
        _svc_line NaiveProxy "$NAIVE_SERVICE.service"
        _svc_line nginx nginx.service
        if systemctl cat tor@default.service >/dev/null 2>&1; then _svc_line tor tor@default.service
        else _svc_line tor tor.service; fi
        [ "$seen" = 1 ] || ui_dim "  No supported systemd services found."
    fi
    command -v docker >/dev/null 2>&1 || return "$rc"
    if ! docker info >/dev/null 2>&1; then
        warn "Container state unavailable. Check docker info."
        return 1
    fi
    local vpn_kind
    for vpn_kind in amneziawg wireguard wireguard-wss; do
        local vpn_state
        vpn_state="$(docker inspect --format '{{if eq (index .Config.Labels "org.xvei.vpn") "'"$vpn_kind"'"}}{{.State.Status}}{{end}}' "xvei-$vpn_kind" 2>/dev/null)"
        [ -z "$vpn_state" ] || printf '  %-16s %s\n' "$vpn_kind" "$vpn_state"
    done
    if _xdns_owned "$XDNS_CONTAINER"; then
        docker inspect -f '  XDNS {{index .Config.Labels "org.xvei.xray.version"}}: {{.State.Status}}' "$XDNS_CONTAINER"
    fi
    if docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$WARP_CONTAINER"; then
        if docker ps --format '{{.Names}}' | grep -qx "$WARP_CONTAINER"; then
            printf '  %s%s%s %-12s %srunning%s\n' "$_c_ok" "$_s_on" "$_c_off" warp "$_c_ok" "$_c_off"
        else
            printf '  %s%s%s %-12s %sstopped%s\n' "$_c_err" "$_s_off" "$_c_off" warp "$_c_err" "$_c_off"
        fi
    fi
    return "$rc"
}

menu_tunnels() {
    while true; do
        ui_header "Connections and clients"
        ui_opt 1 "Xray" "VLESS, VMess, Trojan, Shadowsocks"
        ui_opt 2 "Proxy and DNS" "Hysteria2, NaiveProxy, Turnable, DNS"
        ui_opt 3 "WireGuard / AmneziaWG" "UDP or WSS"
        ui_opt 4 "Standalone tunnels" "AnyTLS, TrustTunnel, ShadowTLS, TUIC"
        ui_back
        case "$(choose_number 4)" in
            1) py menu inbounds; _menu_apply_if_changed $? ;;
            2) py menu services; _menu_apply_if_changed $? ;;
            3) menu_vpn ;;
            4) menu_standalone_tunnels ;;
            *) return 0 ;;
        esac
    done
}

menu_standalone_tunnels() {
    local kind
    while true; do
        ui_header "Standalone tunnels"
        ui_opt 1 AnyTLS
        ui_opt 2 TrustTunnel
        ui_opt 3 "ShadowTLS v3"
        ui_opt 4 TUIC
        ui_back
        case "$(choose_number 4)" in
            1) kind=anytls ;;
            2) kind=trusttunnel ;;
            3) kind=shadowtls ;;
            4) kind=tuic ;;
            *) return 0 ;;
        esac
        menu_tunnel_actions "$kind"
    done
}

menu_tunnel_actions() {
    local kind="$1" client action names i last=1
    local -a clients=()
    ui_header "$kind"
    names="$(py tunnel-clients "$kind")" || return 1
    if [ -n "$names" ]; then
        mapfile -t clients <<< "$names"
        ui_dim "  Clients: ${#clients[@]}"
    fi
    ui_opt 1 "Enable" "use the saved settings or the XVEI domain"
    if [ "${#clients[@]}" -gt 0 ]; then
        last=5
        ui_opt 2 "Stop"
        ui_opt 3 "Client profile"
        ui_opt 4 "Add client"
        ui_opt 5 "Revoke client"
    fi
    ui_back
    case "$(choose_number "$last")" in
        1) tunnel_command enable "$kind"; return ;;
        2) confirm "Stop $kind for all clients?" n && tunnel_command disable "$kind"; return ;;
        3) action=config ;;
        4) action=add-client ;;
        5) action=revoke-client ;;
        *) return ;;
    esac
    if [ "$action" = add-client ]; then
        client="$(read_value 'New name (e.g. phone, Enter cancels)')" || return 1
        [ -n "$client" ] || return 0
    elif [ "${#clients[@]}" = 1 ]; then
        client="${clients[0]}"
    else
        for i in "${!clients[@]}"; do ui_opt "$((i + 1))" "${clients[i]}"; done
        ui_back
        i="$(choose_number "${#clients[@]}")" || return 1
        [ "$i" != 0 ] || return 0
        client="${clients[i-1]}"
    fi
    if [ "$action" = revoke-client ]; then
        confirm "Revoke access for $client on $kind?" n || return 0
    fi
    tunnel_command "$action" "$kind" "$client"
}

menu_geo() {
    local sources=(default v2fly runetfreedom loyalsoldier iran) i
    ui_header "Geodata"
    geo_command status || return 1
    for i in "${!sources[@]}"; do ui_opt "$((i + 1))" "${sources[i]}"; done
    ui_back
    i="$(choose_number "${#sources[@]}")" || return 1
    [ "$i" = 0 ] || geo_command set "${sources[i-1]}"
}

main_menu() {
    require_root
    have_tty || die "Menu requires a terminal. Use ssh -t or run xvei help."
    if ! state_exists; then
        if xray_installed && [ -f "$XRAY_CONFIG" ]; then
            confirm "An existing Xray setup was found. Adopt it? (nothing is changed)" \
                && { wizard_install; return; }
        else
            confirm "xvei is not installed here. Run the installer now?" && { wizard_install; return; }
        fi
        return 0
    fi
    local c domain
    while true; do
        domain="$(py state-get domain)" || return 1
        ui_header "XVEI${domain:+ $_s_sep $domain}"
        if [ -f "$XRAY_PENDING" ]; then
            warn "Unapplied config. Check xvei show-config $XRAY_PENDING before xvei apply."
        fi
        ui_group "Configure"
        ui_opt 1 "Connections & clients" "add or manage tunnels"
        ui_opt 2 "Outbounds" "WARP, Tor or a proxy link"
        ui_opt 3 "Routing rules"
        ui_opt 4 "Routing template"
        ui_opt 5 "Website" "authentication, preset or mirror"
        ui_group "Inspect"
        ui_opt 6 "Command reference"
        ui_opt 7 "Links and QR codes"
        ui_opt 8 "Service status" "connections and running services"
        ui_opt 9 "View Xray config" "contains credentials"
        ui_group "Maintenance"
        ui_opt 10 "Firewall" "review or open ports"
        ui_opt 11 "Check for updates"
        ui_opt 12 "Backups" "create, compare or restore"
        ui_opt 13 "Geodata source"
        ui_opt 14 "Health checks" "monitor connectivity"
        ui_opt 15 "Uninstall XVEI"
        ui_back Exit
        c="$(choose_number 15)" || return 1
        case "$c" in
            1) menu_tunnels ;;
            2) py menu outbounds; _menu_apply_if_changed $? ;;
            3) py menu rules;     _menu_apply_if_changed $? ;;
            4) py menu template;  _menu_apply_if_changed $? ;;
            5) py menu site;      _menu_apply_if_changed $? ;;
            6) if command -v less >/dev/null && [ -t 1 ]; then print_help | less -FX; else print_help; fi ;;
            7) menu_links ;;
            8) menu_status ;;
            9) show_config ;;
            10) menu_firewall ;;
            11) check_updates ;;
            12) py menu backups;  _menu_apply_if_changed $? ;;
            13) menu_geo ;;
            14) py monitor ;;
            15) xvei_remove && exit 0 ;;
            0|"") return 0 ;;
        esac
    done
}
