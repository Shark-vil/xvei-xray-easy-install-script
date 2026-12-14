# shellcheck shell=bash
# Cloudflare WARP as a local SOCKS5 (127.0.0.1:1080) via a docker container.

WARP_CONTAINER="warp-xray"
WARP_DATA="/var/lib/xvei/warp"
WARP_IMAGE="caomingjun/warp:latest"

_docker_install() {
    command -v docker >/dev/null 2>&1 && return 0
    log "installing docker"
    curl -fsSL https://get.docker.com | sh || die "docker install failed"
    record_pkg docker
    systemctl enable --now docker
}

warp_up() (
    exec 9>/run/xvei-warp.lock && flock 9 || return 1
    _docker_install || return 1
    if docker ps -a --format '{{.Names}}' | grep -qx "$WARP_CONTAINER"; then
        xvei_owns warp || die "$WARP_CONTAINER already exists outside XVEI. Check docker inspect $WARP_CONTAINER."
        docker start "$WARP_CONTAINER" && _warp_wait || return 1
        return 0
    fi
    mkdir -p "$WARP_DATA"
    log "starting WARP container (SOCKS5 127.0.0.1:1080)"
    _warp_create && mark_managed warp && docker start "$WARP_CONTAINER" && _warp_wait
)

_warp_create() {
    docker create \
        --name "$WARP_CONTAINER" \
        --restart always \
        -p 127.0.0.1:1080:1080 \
        -e WARP_SLEEP=2 \
        --cap-add NET_ADMIN \
        --sysctl net.ipv6.conf.all.disable_ipv6=0 \
        --sysctl net.ipv4.conf.all.src_valid_mark=1 \
        -v "$WARP_DATA:/var/lib/cloudflare-warp" \
        "$WARP_IMAGE"
}

warp_update() (
    exec 9>/run/xvei-warp.lock && flock 9 || return 1
    local old="$WARP_CONTAINER-previous" image running
    xvei_owns warp || die "$WARP_CONTAINER is not managed by XVEI"
    case "$(docker inspect -f '{{.Config.Image}}' "$WARP_CONTAINER")" in
        caomingjun/warp|"$WARP_IMAGE") ;;
        *) die "unexpected WARP image; update this custom installation manually" ;;
    esac
    docker inspect "$old" >/dev/null 2>&1 && die "inspect $old before retrying an interrupted WARP update"
    image="$(docker inspect -f '{{.Image}}' "$WARP_CONTAINER")" || return 1
    running="$(docker inspect -f '{{.State.Running}}' "$WARP_CONTAINER")" || return 1
    docker pull "$WARP_IMAGE" || return 1
    if [ "$image" = "$(docker image inspect -f '{{.Id}}' "$WARP_IMAGE")" ]; then
        ok "WARP image is up to date"
        return 0
    fi
    docker rename "$WARP_CONTAINER" "$old" || return 1
    if { [ "$running" = false ] || docker stop "$old"; } &&
        _warp_create && { [ "$running" = false ] || { docker start "$WARP_CONTAINER" && _warp_wait; }; }; then
        docker rm "$old" || return 1
        ok "WARP updated"
    else
        if docker inspect "$WARP_CONTAINER" >/dev/null 2>&1; then
            docker rm -f "$WARP_CONTAINER" || return 1
        fi
        docker rename "$old" "$WARP_CONTAINER" || return 1
        [ "$running" = false ] || docker start "$WARP_CONTAINER" || return 1
        err "WARP update failed; restored the previous container"
        return 1
    fi
)

_warp_wait() {
    local attempt
    for ((attempt=0; attempt<30; attempt++)); do
        case "$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$WARP_CONTAINER")" in
            healthy) return 0 ;;
            running) [ "$attempt" -ge 3 ] && return 0 ;;
            starting|unhealthy|restarting) ;;
            *) return 1 ;;
        esac
        sleep 2
    done
    return 1
}

warp_down() (
    exec 9>/run/xvei-warp.lock && flock 9 || return 1
    command -v docker >/dev/null 2>&1 || return 0
    xvei_owns warp || return 0
    docker ps -a --format '{{.Names}}' | grep -qx "$WARP_CONTAINER" || return 0
    docker rm -f "$WARP_CONTAINER" >/dev/null || return 1
    rm -rf "$WARP_DATA" || return 1
    unmark_managed warp
    ok "WARP container removed"
)
