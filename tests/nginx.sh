#!/usr/bin/env bash
# Isolated service stubs: rendering failure, invalid config, restart failure and success.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/etc/nginx/sites-enabled"
sed "s|/etc/|$tmp/etc/|g" lib/nginx.sh > "$tmp/nginx.sh"
source "$tmp/nginx.sh"
NGINX_SITE_ENABLED="$tmp/etc/nginx/sites-enabled/default"
fixture_site="$tmp/etc/nginx/sites-enabled/xvei.conf"
_nginx_site_path() { echo "$fixture_site"; }
ensure_bin() { :; }
log() { :; }
err() { echo "$*" >&2; }
is_adopted() { [ "$adopted" = yes ]; }
_nginx_deploy_site() { :; }
_nginx_selinux() { :; }
check_service() { :; }
py() { [ "$render" = ok ] || return 1; echo new; }
nginx() { [ "$validation" = ok ]; }
systemctl() { [ "$1" != restart ] || [ "$restart" = ok ]; }

for failure in render validation restart success; do
    render=ok validation=ok restart=ok adopted=no
    echo previous > "$fixture_site"
    echo default > "$NGINX_SITE_ENABLED"
    case "$failure" in render) render=fail ;; validation) validation=fail ;; restart) restart=fail ;; esac
    if nginx_setup; then
        [ "$failure" = success ]
        [ "$(cat "$fixture_site")" = new ]
        [ ! -e "$NGINX_SITE_ENABLED" ]
    else
        [ "$failure" != success ]
        [ "$(cat "$fixture_site")" = previous ]
        [ "$(cat "$NGINX_SITE_ENABLED")" = default ]
    fi
done
adopted=yes
echo adopted-default > "$NGINX_SITE_ENABLED"
nginx_setup
[ "$(cat "$NGINX_SITE_ENABLED")" = adopted-default ]
echo 'nginx transaction checks passed'
