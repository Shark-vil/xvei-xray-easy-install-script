#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source lib/update.sh
(
    source lib/xray.sh
    log() { :; }
    err() { echo "$*" >&2; }
    die() { err "$*"; exit 1; }
    # The upstream installer accepts install without the removed -u option.
    curl() { printf '%s\n' '[[ $# = 1 && $1 = install ]] || exit 2' 'exit "${installer_rc:-0}"'; }
    installed_checks=0
    xray_installed() { ((installed_checks++ > 0)); }
    xray_install
    [[ $installed_checks = 2 ]]

    XRAY_CONFIG=/dev/null
    restarted=0
    xray_restart() { restarted=1; }
    check_service() { [[ $1 = xray && $restarted = 1 ]]; }
    _update_xray
    [[ $restarted = 1 ]]

    export installer_rc=1
    restarted=0
    if _update_xray; then echo 'lost installer failure' >&2; exit 1; fi
    [[ $restarted = 0 ]]
)
_UPD=(warp tor hysteria2)
seen=()
warp_update() { seen+=(warp); }
tor_update() { seen+=(tor); }
_update_hy2() { return 1; }
if _apply_updates; then echo 'lost component failure' >&2; exit 1; fi
test "${seen[*]}" = 'warp tor'
read_value() { echo 'warp,tor'; }
_pick_updates
test "${_UPD[*]}" = 'warp tor'
! grep -q 'Update WARP or Tor' lib/menu.sh
echo 'Unified update checks passed'
