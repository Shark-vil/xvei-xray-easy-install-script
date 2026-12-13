#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source lib/update.sh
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
