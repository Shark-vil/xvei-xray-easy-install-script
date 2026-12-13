#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sed "s|/etc/|$tmp/etc/|g" lib/vpn.sh > "$tmp/vpn.sh"
source "$tmp/vpn.sh"
err() { echo "$*" >&2; }
die() { err "$*"; exit 1; }
ensure_epel() { :; }
pkg_update() { :; }
ensure_bin() { :; }
_cert_install_deploy_hook() { echo hook >> "$tmp/actions"; }
_cert_enable_renew_timer() { :; }
systemctl() {
    echo "$*" >> "$tmp/actions"
    case "$1" in stop) touch "$tmp/stopped" ;; start) rm -f "$tmp/stopped" ;; esac
}
ss() {
    [ ! -e "$tmp/stopped" ] || return 0
    echo nginx
}
certbot() {
    [ "$issuance" = ok ] || return 1
    mkdir -p "$tmp/etc/letsencrypt/live/vpn.example.org"
    echo cert > "$tmp/etc/letsencrypt/live/vpn.example.org/fullchain.pem"
    echo key > "$tmp/etc/letsencrypt/live/vpn.example.org/privkey.pem"
}
openssl() { :; }
for issuance in fail ok; do
    : > "$tmp/actions"
    if vpn_certificate vpn.example.org admin@example.org; then
        [ "$issuance" = ok ]
        grep -q '^hook$' "$tmp/actions"
    else
        [ "$issuance" = fail ]
    fi
    grep -q '^stop nginx$' "$tmp/actions"
    grep -q '^start nginx$' "$tmp/actions"
    [ ! -e "$tmp/stopped" ]
done
echo 'VPN certificate issue and recovery checks passed'
