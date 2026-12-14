# shellcheck shell=bash

vpn_certificate() (
    local domain="$1" email="$2" cert="/etc/letsencrypt/live/$1/fullchain.pem" nginx_stopped=0
    trap '[ "$nginx_stopped" = 0 ] || systemctl start nginx' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    [[ "$domain" =~ ^[a-z0-9][a-z0-9.-]*\.[a-z0-9]+$ && "$domain" != *..* ]] || die "invalid WSS hostname"
    if [ ! -s "$cert" ] || [ ! -s "${cert%/*}/privkey.pem" ]; then
        if ! command -v certbot >/dev/null 2>&1; then
            ensure_epel
            pkg_update || return 1
            ensure_bin certbot
        fi
        if [ "${XVEI_OPEN_FIREWALL:-}" = 1 ]; then
            local be; be="$(fw_backend)"
            case "$be" in
                ufw) fw_ufw open-approved 80/tcp || return 1 ;;
                firewalld) _fw_allow "$be" 80/tcp || return 1 ;;
            esac
        fi
        local issued=0
        if ss -Hltnp 'sport = :80' | grep -q nginx; then
            systemctl stop nginx || return 1
            nginx_stopped=1
        fi
        if [ -n "$(ss -Hltn 'sport = :80')" ]; then
            err "TCP 80 is occupied by another service; cannot perform the certificate challenge"
            return 1
        fi
        certbot certonly --standalone --non-interactive --agree-tos --email "$email" \
            --cert-name "$domain" -d "$domain" && issued=1
        [ "$nginx_stopped" = 0 ] || systemctl start nginx || return 1
        nginx_stopped=0
        [ "$issued" = 1 ] || return 1
        _cert_install_deploy_hook "$domain"
    fi
    openssl verify -verify_hostname "$domain" -untrusted "$cert" "$cert" >/dev/null ||
        die "WireGuard over WSS needs a valid publicly trusted certificate for $domain"
    if command -v certbot >/dev/null 2>&1; then _cert_enable_renew_timer; fi
)

menu_vpn() {
    local kind action value
    py vpn list
    ui_opt 1 "AmneziaWG 3.1"
    ui_opt 2 "WireGuard over WSS"
    ui_opt 3 "WireGuard (UDP)"
    ui_back
    case "$(choose_number 3)" in
        1) kind=amneziawg ;;
        2) kind=wireguard-wss ;;
        3) kind=wireguard ;;
        *) return 0 ;;
    esac
    ui_header "$kind"
    ui_opt 1 "Enable"
    ui_opt 2 "Change public port"
    ui_opt 3 "Add client"
    ui_opt 4 "Revoke client"
    ui_opt 5 "List clients"
    ui_opt 6 "Show links"
    ui_opt 7 "Disable" "stop this VPN and remove its clients"
    ui_opt 8 "VPN egress" "direct / Xray SOCKS5 / WARP / Tor"
    ui_back
    action="$(choose_number 8)"
    case "$action" in
        1) py vpn enable "$kind" ;;
        2) value="$(read_value 'New public port (1-65535, e.g. 51820)')"; [ -z "$value" ] || py vpn port "$kind" "$value" ;;
        3|4) value="$(read_value 'Client name (e.g. phone, Enter cancels)')"
            [ -n "$value" ] || return 0
            if [ "$action" = 3 ]; then py vpn add-client "$kind" "$value"
            else confirm "Revoke access for $value on $kind?" n && py vpn revoke-client "$kind" "$value"; fi ;;
        5) py vpn list "$kind" ;;
        6) py show-links --tag "$kind" ;;
        7) confirm "Disable $kind and revoke all its clients?" n && py vpn disable "$kind" ;;
        8) value="$(read_value 'Egress (direct/xray/warp/tor)')"
            [ -n "$value" ] || return 0
            if [ "$value" = xray ]; then
                local socks_port; socks_port="$(read_value 'Local Xray SOCKS5 port' 10808)" || return 1
                py vpn route "$kind" xray --socks-port "$socks_port"
            else
                py vpn route "$kind" "$value"
            fi ;;
    esac
}
