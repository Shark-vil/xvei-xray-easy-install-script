# shellcheck shell=bash
GEO_ROOT="$XRAY_DIR/xvei-geodata"
GEO_CURRENT="$GEO_ROOT/current"
GEO_UNIT="/etc/systemd/system/xray.service.d/80-xvei-geodata.conf"

_geo_assets() {
    case "$1" in
        default)     printf '%s\n' 'XTLS/Xray-rules-dat geoip-full.dat' 'XTLS/Xray-rules-dat geosite-expand.dat' ;;
        v2fly)       printf '%s\n' 'v2fly/geoip geoip.dat' 'v2fly/domain-list-community dlc.dat' ;;
        runetfreedom) printf '%s\n' 'runetfreedom/russia-v2ray-rules-dat geoip.dat' 'runetfreedom/russia-v2ray-rules-dat geosite.dat' ;;
        loyalsoldier) printf '%s\n' 'Loyalsoldier/v2ray-rules-dat geoip.dat' 'Loyalsoldier/v2ray-rules-dat geosite.dat' ;;
        iran)        printf '%s\n' 'Chocolate4U/Iran-v2ray-rules geoip.dat' 'Chocolate4U/Iran-v2ray-rules geosite.dat' ;;
        *) return 1 ;;
    esac
}

_geo_source() {
    if [ -f "$GEO_UNIT" ]; then cat "$GEO_CURRENT/source"
    else echo default; fi
}

_geo_default_dir() {
    local env python configured
    configured="$(py asset-override)" || return 1
    if [ -n "$configured" ]; then printf '%s\n' "$configured"; return 0; fi
    python="$(find_python)" || return 1
    env="$(systemctl show xray.service -p Environment --value 2>/dev/null)"
    "$python" -c 'import shlex, sys
values = dict(word.split("=", 1) for word in shlex.split(sys.argv[1]) if "=" in word)
path = values.get("xray.location.asset") or values.get("XRAY_LOCATION_ASSET")
if path and path != sys.argv[2]:
    print(path)
' "$env" "$GEO_CURRENT"
}

_geo_default_file() {
    local dir override
    override="$(_geo_default_dir)"
    for dir in "$override" "$(dirname "$(readlink -f "$(command -v xray)")")" \
            /usr/local/share/xray /usr/share/xray /opt/share/xray; do
        if [ -n "$dir" ] && [ -f "$dir/$1" ]; then
            printf '%s\n' "$dir/$1"
            return 0
        fi
    done
    return 1
}

_geo_check() {
    xray_installed || return 0
    local source assets repo asset target file release version digest status
    source="$(_geo_source)" || return 1
    assets="$(_geo_assets "$source")" || return 1
    target=geoip.dat
    while read -r repo asset; do
        if [ -f "$GEO_UNIT" ]; then file="$GEO_CURRENT/$target"
        else file="$(_geo_default_file "$target")"; fi
        release="$(gh_release_asset "$repo" "$asset" 2>/dev/null)" || release=""
        read -r version digest <<< "$release"
        if [ ! -f "$file" ]; then
            status="not installed"
            [ -z "$digest" ] || _UPD+=(geo)
        elif [ -z "$digest" ]; then status=unknown
        elif printf '%s  %s\n' "$digest" "$file" | sha256sum --check --status; then status="up to date"
        else status="update available"; _UPD+=(geo); fi
        _upd_row "$target" "$source" "$version" "$status"
        target=geosite.dat
    done <<< "$assets"
}

# Store both files before changing the service's asset directory.
_geo_install() (
    local source="$1" assets stage repo asset release version digest target=geoip.dat
    local old="" had_unit=0 keep=0 configured previous_repo="" previous_version="" unit_tmp=""
    assets="$(_geo_assets "$source")" || { err "unknown geodata source: $source"; return 1; }
    xray_installed && [ -f "$XRAY_CONFIG" ] || { err "Xray is not configured"; return 1; }
    configured="$(py asset-override)" || return 1
    if [ -n "$configured" ]; then
        err "config.json defines its own Xray asset directory. Remove that override before changing the geodata source."
        return 1
    fi
    install -d -m 755 "$GEO_ROOT" "${GEO_UNIT%/*}" || return 1
    exec 9>"$GEO_ROOT/.lock"
    flock -n 9 || { err "another geodata change is in progress"; return 1; }
    stage="$(mktemp -d "$GEO_ROOT/bundle.XXXXXX")" || return 1
    trap '[ -z "$unit_tmp" ] || rm -f "$unit_tmp"; [ "$keep" = 1 ] || rm -rf "$stage"' EXIT
    chmod 755 "$stage" || return 1
    while read -r repo asset; do
        log "checking geodata release: $repo/$asset"
        release="$(gh_release_asset "$repo" "$asset")" || { err "no verified release for $repo/$asset"; return 1; }
        read -r version digest <<< "$release"
        if [ "$repo" = "$previous_repo" ] && [ "$version" != "$previous_version" ]; then
            err "geodata release changed while downloading; retry the update"
            return 1
        fi
        previous_repo="$repo"
        previous_version="$version"
        log "downloading $target ($repo/$asset, $version; timeout 180s)"
        gh_download_asset "$repo" "$version" "$asset" "$digest" "$stage/$target" \
            || { err "download or SHA-256 verification failed: $repo/$asset"; return 1; }
        chmod 644 "$stage/$target" || return 1
        target=geosite.dat
    done <<< "$assets"
    printf '%s\n' "$source" > "$stage/source" || return 1
    log "validating Xray config with the new geodata"
    XRAY_LOCATION_ASSET="$stage" xray_test "$XRAY_CONFIG" || return 1

    if [ -f "$GEO_UNIT" ]; then
        had_unit=1
        old="$(readlink "$GEO_CURRENT")" || return 1
    else
        unit_tmp="$(mktemp "$GEO_UNIT.XXXXXX")" || return 1
        printf '[Service]\nEnvironment="XRAY_LOCATION_ASSET=%s"\n' "$GEO_CURRENT" > "$unit_tmp" \
            && chmod 644 "$unit_tmp" || return 1
    fi
    ln -s "$stage" "$stage/activate" && mv -Tf "$stage/activate" "$GEO_CURRENT" || return 1
    if { [ "$had_unit" = 1 ] || mv -T "$unit_tmp" "$GEO_UNIT"; } \
            && systemctl daemon-reload && systemctl restart xray.service && check_service xray; then
        keep=1
        _geo_prune "$old"
        ok "GeoIP and GeoSite updated ($source)"
        return 0
    fi
    if [ "$had_unit" = 1 ]; then
        ln -s "$old" "$stage/rollback" && mv -Tf "$stage/rollback" "$GEO_CURRENT"
    else
        rm -f "$GEO_UNIT" "$GEO_CURRENT"
    fi
    systemctl daemon-reload && systemctl restart xray.service
    return 1
)

_geo_prune() {
    case "$1" in
        "$GEO_ROOT"/bundle.*) rm -f "$1"/{geoip.dat,geosite.dat,source}; rmdir "$1" 2>/dev/null || true ;;
    esac
}

_geo_reset() (
    [ -f "$GEO_UNIT" ] || return 0
    exec 9>"$GEO_ROOT/.lock"
    flock -n 9 || { err "another geodata change is in progress"; return 1; }
    local override old
    old="$(readlink "$GEO_CURRENT")" || return 1
    mv "$GEO_UNIT" "$GEO_UNIT.previous" || return 1
    if systemctl daemon-reload && xray_test "$XRAY_CONFIG" \
            && systemctl restart xray.service && check_service xray; then
        rm -f "$GEO_UNIT.previous" "$GEO_CURRENT"
        _geo_prune "$old"
        ok "using Xray's system geodata"
    else
        mv "$GEO_UNIT.previous" "$GEO_UNIT"
        systemctl daemon-reload && systemctl restart xray.service
        return 1
    fi
)

geo_teardown() {
    [ -f "$GEO_UNIT" ] || return 0
    rm -f "$GEO_UNIT"
    _geo_prune "$(readlink "$GEO_CURRENT")"
    rm -f "$GEO_CURRENT" "$GEO_ROOT/.lock"
    rmdir "$GEO_ROOT" 2>/dev/null || true
    systemctl daemon-reload
}

xray_update_geo() {
    local source
    source="$(_geo_source)" && _geo_install "$source"
}

geo_command() {
    local source
    case "${1:-status}" in
        status) source="$(_geo_source)" && printf 'GeoIP / GeoSite source: %s\n' "$source" ;;
        set) require_root
             if [ "${2:-}" = default ]; then _geo_reset; else _geo_install "${2:-}"; fi ;;
        *) die "usage: xvei geo [status|set default|v2fly|runetfreedom|loyalsoldier|iran]" ;;
    esac
}
