#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
XVEI_ROOT=$PWD
source lib/common.sh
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

    check_service() { return 1; }
    if _update_xray; then exit 1; fi
    export installer_rc=1
    restarted=0
    if _update_xray; then echo 'lost installer failure' >&2; exit 1; fi
    [[ $restarted = 0 ]]
    curl() { echo 'exit 0'; return 22; }
    if _update_xray; then exit 1; fi
    [[ $restarted = 0 ]]
)
_UPD=(warp tor hysteria2)
seen=()
warp_update() { seen+=(warp); }
tor_update() { seen+=(tor); }
_update_hy2() { return 1; }
if _apply_updates; then echo 'lost component failure' >&2; exit 1; fi
test "${seen[*]}" = 'warp tor'
read_value() { echo 'warp,tor,warp'; }
_pick_updates
test "${_UPD[*]}" = 'warp tor'
! grep -q 'Update WARP or Tor' lib/menu.sh
(
    _check_xvei() { _UPD+=(xray); }
    _check_xray() { :; }
    _check_hy2() { :; }
    _check_turnable() { :; }
    _check_naive() { :; }
    _check_xdns() { :; }
    _geo_check() { :; }
    require_root() { :; }
    have_tty() { return 0; }
    confirm() { return 0; }
    xvei_owns() { return 1; }
    WARP_CONTAINER=xvei-test
    _apply_updates() { return 1; }
    if check_updates; then exit 1; fi
)
echo 'Unified update checks passed'
