# shellcheck shell=bash

tunnel_install() (
    local kind="$1" repo asset bin arch release version digest tmp member
    arch="$(uname -m)" || return 1
    case "$kind" in
        trusttunnel)
            repo="TrustTunnel/TrustTunnel"
            bin=trusttunnel_endpoint
            case "$arch" in x86_64|aarch64) ;; *) die "TrustTunnel requires Linux amd64 or arm64" ;; esac
            version=v1.3.1
            asset="trusttunnel-$version-linux-$arch.tar.gz"
            ;;
        anytls|shadowtls|tuic)
            repo="SagerNet/sing-box"
            bin=sing-box
            case "$arch" in x86_64) arch=amd64 ;; aarch64) arch=arm64 ;; *) die "sing-box requires Linux amd64 or arm64 in XVEI" ;; esac
            version=v1.14.9
            asset="sing-box-${version#v}-linux-$arch.tar.gz"
            ;;
        *) die "unknown tunnel type: $kind" ;;
    esac
    local dir=/usr/local/libexec/xvei-tunnels
    install -d -m 755 "$dir" || return 1
    [ ! -x "$dir/$bin" ] || return 0
    release="$(gh_release_asset "$repo" "$asset" "${version:-}")" \
        || die "could not find a verified release of $bin; check access to github.com and api.github.com"
    read -r version digest <<< "$release"
    tmp="$(mktemp -d "$dir/.install.XXXXXX")" || return 1
    trap 'rm -rf -- "$tmp"' EXIT
    gh_download_asset "$repo" "$version" "$asset" "$digest" "$tmp/release.tar.gz" \
        || die "$bin download or SHA-256 verification failed"
    member="$(tar -tzf "$tmp/release.tar.gz" | grep -E "^[a-zA-Z0-9._-]+/$bin$")" ||
        die "the $bin archive does not contain its executable"
    tar -xzOf "$tmp/release.tar.gz" -- "$member" > "$tmp/$bin" &&
        chmod 755 "$tmp/$bin" &&
        "$tmp/$bin" --help >/dev/null &&
        mv -T "$tmp/$bin" "$dir/$bin" \
        || die "$bin could not be installed; check archive format and server dependencies"
)

tunnel_command() {
    local action="${1:-list}" kind="${2:-}"
    if [ "$#" = 0 ]; then set -- list; fi
    py tunnel "$@" || return 1
    if [ "$action" != enable ]; then return 0; fi
    if [ "$kind" != shadowtls ]; then
        _cert_install_deploy_hook "$(state_get domain)" || return 1
        _cert_enable_renew_timer
    fi
    if [ "${XVEI_OPEN_FIREWALL:-}" = 1 ]; then fw_open; fi
}
