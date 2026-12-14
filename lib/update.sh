# shellcheck shell=bash
# `xvei check-updates`: compare the installed xvei / xray / external services / geo
# data with the latest upstream versions and offer to update what is behind.
#
#   xvei      - installed commit (.commit, or HEAD of a git clone) vs branch head
#   xray      - `xray version` vs the latest XTLS/Xray-core release
#   hysteria2 - `hysteria version` vs the latest apernet/hysteria release
#   geo data  - checksums from the selected source (see geo.sh)

_UPD=()  # components with an update available

# Tag of the latest GitHub release, read from the /releases/latest redirect
# (not the API, so no rate limit).
_gh_latest_tag() {
    curl -fsSLI -o /dev/null -w '%{url_effective}' --max-time 10 \
        "https://github.com/$1/releases/latest" 2>/dev/null \
        | sed -n 's#.*/releases/tag/##p' | sed 's#%2[Ff]#/#g'
}

# _ver_lt A B : true when version A is older than B
_ver_lt() {
    [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -1)" = "$1" ]
}

_upd_row() {  # component installed latest status
    local c="$_c_dim"
    case "$4" in
        "up to date") c="$_c_ok" ;;
        update*|"unknown installed"*) c="$_c_warn" ;;
    esac
    printf '  %s%-12s%s %-12s %-14s %s%s%s\n' "$_c_bold" "$1" "$_c_off" "${2:--}" "${3:--}" \
        "$c" "$4" "$_c_off"
}

# _upd_cmp <component> <installed> <latest>
_upd_cmp() {
    local st
    if [ -z "$2" ] || [ -z "$3" ]; then st="unknown"
    elif _ver_lt "$2" "$3"; then st="update available"; _UPD+=("$1")
    else st="up to date"; fi
    _upd_row "$1" "$2" "$3" "$st"
}

_check_xvei() {
    local cur="" latest st
    latest="$(xvei_remote_sha)"
    if [ -d "$XVEI_ROOT/.git" ]; then
        cur="$(git -C "$XVEI_ROOT" rev-parse HEAD 2>/dev/null)"
        if [ -z "$latest" ] || [ -z "$cur" ]; then st="unknown"
        elif [ "$cur" = "$latest" ] \
            || git -C "$XVEI_ROOT" merge-base --is-ancestor "$latest" HEAD 2>/dev/null; then
            st="up to date"
        else st="update available (git clone: run git pull)"; fi
    else
        [ -f "$XVEI_ROOT/.commit" ] && cur="$(cat "$XVEI_ROOT/.commit")"
        if [ -z "$latest" ]; then st="unknown"
        elif [ -z "$cur" ]; then st="unknown installed commit, update to track it"; _UPD+=(xvei)
        elif [ "$cur" = "$latest" ]; then st="up to date"
        else st="update available"; _UPD+=(xvei); fi
    fi
    _upd_row xvei "${cur:0:7}" "${latest:0:7}" "$st"
}

_check_xray() {
    if ! xray_installed; then _upd_row xray "" "" "not installed"; return; fi
    local cur latest
    cur="$(xray version 2>/dev/null | awk 'NR==1{print $2}')"
    latest="$(_gh_latest_tag XTLS/Xray-core)"
    _upd_cmp xray "${cur#v}" "${latest##*v}"
}

_check_hy2() {
    if ! hy2_installed; then _upd_row hysteria2 "" "" "not installed"; return; fi
    local cur latest
    cur="$(hysteria version 2>/dev/null | awk '/^Version/{print $2}')"
    latest="$(_gh_latest_tag apernet/hysteria)"  # tags look like app/v2.6.1
    _upd_cmp hysteria2 "${cur#v}" "${latest##*v}"
}

_check_turnable() {
    [ -x "$TURNABLE_BIN" ] || return 0
    local cur latest
    cur="$(cat "$TURNABLE_DIR/.version" 2>/dev/null)"
    latest="$(_gh_latest_tag "$TURNABLE_REPO")"
    _upd_cmp turnable "${cur#v}" "${latest#v}"
}

_check_naive() {
    [ -x "$NAIVE_BIN" ] || return 0
    local cur latest
    cur="$(cat "$NAIVE_DIR/.version" 2>/dev/null)"
    latest="$(_gh_latest_tag "$NAIVE_REPO")"
    _upd_cmp naive "${cur#v}" "${latest#v}"
}

_check_xdns() {
    _xdns_owned "$XDNS_CONTAINER" || return 0
    local cur latest
    cur="$(docker inspect -f '{{index .Config.Labels "org.xvei.xray.version"}}' "$XDNS_CONTAINER")"
    latest="$(xdns_release)"
    _upd_cmp xdns "${cur#v}" "${latest#v}"
}

_update_xray() {
    log "updating xray-core"
    run_installer "$XRAY_INSTALL_URL" @ install || { err "xray update failed"; return 1; }
    if [ -f "$XRAY_CONFIG" ] && ! xray_test "$XRAY_CONFIG"; then
        warn "the new xray rejects the current config; check: xvei apply"
        return 1
    fi
    xray_restart && sleep 1 && check_service xray
}

_update_hy2() {
    log "updating hysteria2"
    run_installer "$HY2_INSTALL_URL" || { err "hysteria2 update failed"; return 1; }
    if systemctl is-enabled --quiet "$HY2_SERVICE" 2>/dev/null; then
        systemctl restart "$HY2_SERVICE" && check_service "$HY2_SERVICE"
    fi
}

_restart_if_running() {
    systemctl is-active --quiet "$1" || return 0
    systemctl try-restart "$1" && check_service "$1"
}

_update_turnable() {
    turnable_install && _restart_if_running "$TURNABLE_SERVICE"
}

_apply_updates() {
    local c rc=0
    for c in "${_UPD[@]}"; do
        case "$c" in
            xray)      _update_xray || rc=1 ;;
            hysteria2) _update_hy2 || rc=1 ;;
            turnable)  turnable_locked _update_turnable || rc=1 ;;
            naive)     naive_install update && _restart_if_running "$NAIVE_SERVICE" || rc=1 ;;
            xdns)      xdns_apply update || rc=1 ;;
            geo)       xray_update_geo || rc=1 ;;
            warp)      warp_update || rc=1 ;;
            tor)       tor_update || rc=1 ;;
        esac
    done
    # xvei last: it replaces the script files this process is running from
    if [[ " ${_UPD[*]} " == *" xvei "* ]]; then
        self_update
        ok "run xvei again to use the new version"
        exit "$rc"
    fi
    return "$rc"
}

check_updates() {
    require_root
    _UPD=()
    ui_header "Updates"
    log "checking..."
    printf '  %s%-12s %-12s %-14s %s%s\n' "$_c_dim" component installed latest status "$_c_off"
    _check_xvei
    _check_xray
    _check_hy2
    _check_turnable
    _check_naive
    _check_xdns
    _geo_check
    # Mutable image tags and distro packages are checked by their updater.
    if command -v docker >/dev/null && xvei_owns warp && docker inspect --type container "$WARP_CONTAINER" >/dev/null 2>&1; then
        _upd_row warp installed upstream "check during update"; _UPD+=(warp)
    fi
    if command -v tor >/dev/null; then
        _upd_row tor installed distro "check during update"; _UPD+=(tor)
    fi
    echo

    mapfile -t _UPD < <(printf '%s\n' "${_UPD[@]}" | awk 'NF && !seen[$0]++')
    if [ "${#_UPD[@]}" -eq 0 ]; then
        log "No automatic updates available. Check unknown versions above."
        return 0
    fi
    if ! have_tty; then
        log "updates available: ${_UPD[*]}"
        return 0
    fi
    if [ "${#_UPD[@]}" -eq 1 ]; then
        confirm "Install update (${_UPD[0]})?" n || return 0
    else
        _pick_updates || return 0
    fi
    _apply_updates
}

# narrow _UPD down to what the user picks: all, none (default), or some names
_pick_updates() {
    local ans c picked requested
    while true; do
        ans="$(read_value "Install which: all, none, or some of: ${_UPD[*]}" none)" || return 1
        case "${ans,,}" in
            all) return 0 ;;
            none|n|no) log "nothing installed"; return 1 ;;
        esac
        picked=()
        read -ra requested <<< "${ans//,/ }"
        for c in "${requested[@]}"; do
            if [[ " ${_UPD[*]} " == *" $c "* ]]; then
                [[ " ${picked[*]} " == *" $c "* ]] || picked+=("$c")
            else
                warn "not in the list: $c"; continue 2
            fi
        done
        [ "${#picked[@]}" -gt 0 ] || continue
        _UPD=("${picked[@]}")
        return 0
    done
}
