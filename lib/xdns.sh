# shellcheck shell=bash
# XDNS runs in its own Xray container and only publishes UDP port 53.

XDNS_REPO="XTLS/Xray-core"
XDNS_IMAGE="ghcr.io/xtls/xray-core"
XDNS_FIX="ded8443fee25bcaf5ae30f49d661199aef625cb8"
XDNS_DIR="/var/lib/xvei/xdns"
XDNS_CONTAINER=xvei-xdns
XDNS_PREVIOUS=xvei-xdns-previous

xdns_release() {
    local tag="${1:-}" python status
    [ -n "$tag" ] || tag="$(_gh_latest_tag "$XDNS_REPO")"
    [[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || return 1
    python="$(find_python)" || return 1
    status="$(curl -fsSL --max-time 15 \
        "https://api.github.com/repos/$XDNS_REPO/compare/$XDNS_FIX...$tag?per_page=1" |
        "$python" -c 'import json, sys; print(json.load(sys.stdin)["status"])')" || return 1
    case "$status" in ahead|identical) printf '%s\n' "$tag" ;; *) return 1 ;; esac
}

_xdns_owned() {
    [ "$(docker container inspect -f '{{index .Config.Labels "org.xvei.service"}}' "$1" 2>/dev/null)" = xdns ]
}

_xdns_restore() {
    docker info >/dev/null 2>&1 || return 1
    if _xdns_owned "$XDNS_CONTAINER"; then
        docker rm -fv "$XDNS_CONTAINER" >/dev/null || return 1
    fi
    if _xdns_owned "$XDNS_PREVIOUS"; then
        docker rename "$XDNS_PREVIOUS" "$XDNS_CONTAINER" &&
            docker start "$XDNS_CONTAINER" >/dev/null
    fi
}

_xdns_ready() {
    local i
    for i in 1 2 3; do
        if [ "$(docker inspect -f '{{.State.Running}}' "$XDNS_CONTAINER" 2>/dev/null)" = true ] &&
            py xdns listener >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    err "XDNS did not respond on UDP port 53 (check docker logs $XDNS_CONTAINER)"
    return 1
}

# On failure the previous container retains its image and its own read-only config.
xdns_apply() (
    local action="${1:-apply}" name tag release image tmp hash config listen current key
    require_root
    tag="$(state_get vless-xdns.tag)" || tag=""
    if [ "$action" = update ] && [ -z "$tag" ]; then
        err "no XDNS inbound configured"
        return 1
    fi
    [ -n "$tag" ] || action=remove
    if [ "$action" = remove ] && [ ! -d "$XDNS_DIR" ]; then return 0; fi
    if [ "$action" != remove ]; then
        if [ "$action" = update ] ||
            { ! _xdns_owned "$XDNS_CONTAINER" && ! _xdns_owned "$XDNS_PREVIOUS"; }; then
            release="$(xdns_release)" || {
                err "XDNS needs an official Xray release containing ${XDNS_FIX:0:7}; no compatible release could be verified"
                return 1
            }
        fi
        _docker_install || return 1
    fi
    exec 9>/run/lock/xvei-xdns.lock || return 1
    flock -n 9 || { err "another XDNS operation is running"; return 1; }
    if ! docker info >/dev/null 2>&1; then
        err "cannot reach Docker to manage XDNS"
        return 1
    fi
    for name in "$XDNS_CONTAINER" "$XDNS_PREVIOUS"; do
        if docker container inspect "$name" >/dev/null 2>&1; then
            if ! _xdns_owned "$name"; then
                [ "$action" != remove ] || continue
                err "container $name belongs to another installation"
                return 1
            fi
            if [ "$action" = remove ]; then docker rm -fv "$name" >/dev/null || return 1; fi
        fi
    done
    if [ "$action" = remove ]; then
        find "$XDNS_DIR" -maxdepth 1 -type f \( -name 'config.*.json' -o -name 'render.*' \) -delete &&
            rmdir "$XDNS_DIR"
        return
    fi
    install -d -m 0700 "$XDNS_DIR" || return 1
    if _xdns_owned "$XDNS_PREVIOUS"; then
        # An interrupted operation may have left the previous container parked.
        if _xdns_owned "$XDNS_CONTAINER" && _xdns_ready &&
            docker update --restart unless-stopped "$XDNS_CONTAINER" >/dev/null; then
            docker rm -v "$XDNS_PREVIOUS" >/dev/null || return 1
        else
            _xdns_restore || return 1
        fi
    fi
    if ! command -v dig >/dev/null 2>&1; then
        detect_pkg
        case "$_PKG" in
            apt-get) ensure_bin dig dnsutils ;;
            pacman)  ensure_bin dig bind ;;
            *)       ensure_bin dig bind-utils ;;
        esac
    fi
    current=""
    if _xdns_owned "$XDNS_CONTAINER"; then
        current="$(docker inspect -f '{{index .Config.Labels "org.xvei.xray.version"}}' "$XDNS_CONTAINER")" || return 1
    fi
    if [ "$action" = update ] && [ -n "$current" ] && _ver_lt "${release#v}" "${current#v}"; then
        err "the available XDNS release is older than $current"
        return 1
    fi
    release="${release:-$current}"
    if [ -n "$current" ] && [ "$current" = "$release" ]; then
        image="$(docker inspect -f '{{.Image}}' "$XDNS_CONTAINER")" || return 1
    else
        docker pull "$XDNS_IMAGE:${release#v}" || return 1
        image="$(docker image inspect -f '{{.Id}}' "$XDNS_IMAGE:${release#v}")" || return 1
        [ "$(docker run --rm --network none "$image" version | awk 'NR==1 {print $2}')" = "${release#v}" ] || {
            err "the XDNS container image does not match $release"
            return 1
        }
    fi
    key="$(state_get vless-xdns.encryption)"
    if [ -z "$key" ]; then
        docker run --rm --network none "$image" vlessenc | py xdns keys || return 1
    fi
    tmp="$(mktemp "$XDNS_DIR/render.XXXXXXXX")" || return 1
    trap 'rm -f -- "$tmp"' EXIT
    py xdns config > "$tmp" || return 1
    hash="$(sha256sum "$tmp")" || return 1
    hash="${hash%% *}"
    config="$XDNS_DIR/config.$hash.json"
    listen="$(state_get vless-xdns.listen)" || return 1
    if [ "$current" = "$release" ] && cmp -s "$tmp" "$config" &&
        [ "$(docker inspect -f '{{index .Config.Labels "org.xvei.xdns.config"}}' "$XDNS_CONTAINER")" = "$hash/$listen" ]; then
        docker start "$XDNS_CONTAINER" >/dev/null && _xdns_ready
        return
    fi

    chgrp 65532 "$tmp" && chmod 0640 "$tmp" || return 1
    docker run --rm --network none -v "$tmp:/config.json:ro,z" "$image" \
        run -test -config /config.json || return 1
    cmp -s "$tmp" "$config" || mv "$tmp" "$config" || return 1
    py xdns dns || warn "set the DNS records above and recheck with xvei xdns status"
    if [ -n "$current" ]; then
        docker rename "$XDNS_CONTAINER" "$XDNS_PREVIOUS" || return 1
        if ! docker stop "$XDNS_PREVIOUS" >/dev/null; then _xdns_restore; return 1; fi
    fi
    local sockets
    sockets="$(ss -4 -H -lun)" || { _xdns_restore; return 1; }
    if awk -v ip="$listen" '$4 ~ /:53$/ && ($4 == ip ":53" || $4 == "0.0.0.0:53" ||
            $4 == "*:53" || ip == "0.0.0.0") { busy=1 } END { exit !busy }' <<<"$sockets"; then
        err "UDP port 53 on $listen is occupied"
        _xdns_restore
        return 1
    fi
    if docker run -d --name "$XDNS_CONTAINER" \
        --label org.xvei.service=xdns --label "org.xvei.xray.version=$release" \
        --label "org.xvei.xdns.config=$hash/$listen" \
        --read-only --cap-drop ALL --security-opt no-new-privileges \
        -p "$listen:53:5353/udp" -v "$config:/config.json:ro,z" "$image" \
        run -config /config.json >/dev/null && _xdns_ready &&
        docker update --restart unless-stopped "$XDNS_CONTAINER" >/dev/null; then
        if _xdns_owned "$XDNS_PREVIOUS"; then docker rm -v "$XDNS_PREVIOUS" >/dev/null || return 1; fi
        find "$XDNS_DIR" -maxdepth 1 -type f -name 'config.*.json' ! -path "$config" -delete
        ok "XDNS $release on $listen:53/udp"
    else
        _xdns_restore || err "could not restore the previous XDNS container"
        return 1
    fi
)

xdns_status() {
    local rc=0
    if _xdns_owned "$XDNS_CONTAINER"; then
        docker inspect -f 'XDNS {{index .Config.Labels "org.xvei.xray.version"}}: {{.State.Status}}' "$XDNS_CONTAINER" || rc=1
    else
        err "no XVEI XDNS container"
        rc=1
    fi
    py xdns listener || rc=1
    py xdns dns || rc=1
    return "$rc"
}
