#!/usr/bin/env bash
# Deterministic service lifecycle check; all paths and systemd calls are isolated.
set -euo pipefail
cd "$(dirname "$0")/.."
source lib/vaydns.sh

work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
VAYDNS_LOCK="$work/lock"
VAYDNS_UNIT="$work/xvei-vaydns.service"
VAYDNS_DIR="$work/state"
VAYDNS_BIN="$work/bin/vaydns-server"
XVEI_STATE="$work/xvei.json"
require_root() { :; }
ok() { :; }
warn() { :; }
err() { printf '%s\n' "$*" >&2; }
die() { err "$@"; exit 1; }
dig() { :; }
fw_check() { :; }
sleep() { :; }
systemctl() {
    case "$1" in
        --version) echo 'systemd 252' ;;
        cat) test -f "$VAYDNS_UNIT" ;;
        *) return 0 ;;
    esac
}
state_get() { grep -qx new "$XVEI_STATE"; }
py() {
    test "$1" = vaydns
    case "$2" in
        unit) printf '# Managed by XVEI\n[Service]\n' ;;
        listener) test "$responds" = yes ;;
        dns) return 0 ;;
    esac
}
gh_download_asset() {
    test "$1:$2:$3" = net2share/vaydns:v0.2.8:vaydns-server-linux-amd64
    cat > "$5" <<'EOF'
#!/bin/sh
printf private > "$3"
printf public > "$5"
EOF
}
uname() { echo x86_64; }

printf 'new\n' > "$XVEI_STATE"
printf 'old\n' > "$XVEI_STATE.bak"
responds=no
if vaydns_apply_change; then exit 1; fi
test "$(cat "$XVEI_STATE")" = old
test ! -e "$VAYDNS_UNIT"
test ! -e "$VAYDNS_DIR/server.key"

printf 'new\n' > "$XVEI_STATE"
responds=yes
vaydns_apply_change
test "$(cat "$VAYDNS_DIR/server.key")" = private
printf retained > "$VAYDNS_DIR/server.key"
vaydns_apply
test "$(cat "$VAYDNS_DIR/server.key")" = retained
vaydns_apply remove
test ! -e "$VAYDNS_DIR/server.key"
test ! -e "$VAYDNS_UNIT"

printf 'unmanaged\n' > "$VAYDNS_UNIT"
if vaydns_apply; then exit 1; fi
vaydns_apply remove
test "$(cat "$VAYDNS_UNIT")" = unmanaged
echo 'VayDNS service checks passed'
