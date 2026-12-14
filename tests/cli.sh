#!/usr/bin/env bash
# No service operations. Use a PTY for the wizard and a detached session for SSH-style calls.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
export XVEI_STATE="$tmp/state" XVEI_XRAY_CONFIG="$tmp/config.json" NO_COLOR=1 TERM=dumb
export PLAN="$tmp/vpn-plan"
bash xvei.sh help > "$tmp/help"
grep -qx '  xvei tunnel list' "$tmp/help"
bash xvei.sh add-inbound --help > "$tmp/options"
grep -q 'usage: xvei add-inbound' "$tmp/options"
if setsid -w bash xvei.sh edit > "$tmp/out" 2> "$tmp/err"; then exit 1; fi
[[ ! -s "$tmp/out" ]]
wizard='stty cols 43; python3 pyengine wizard --vpn-plan "$PLAN" --server-ip 192.0.2.1'
rc=0
printf '999\n1,2\nvpn.example.org\n\nn\nn\nn\n' |
    timeout 10 script -qec "$wizard" "$tmp/cancel" >/dev/null || rc=$?
[[ $rc = 2 && ! -e "$XVEI_STATE" && ! -e "$PLAN" && ! -e "$tmp/.xvei-config.new.json" ]]
grep -q 'Choose 1 to' "$tmp/cancel"
grep -q 'Connections: vless-tls, vless-ws' "$tmp/cancel"
if grep -q $'\033' "$tmp/cancel"; then exit 1; fi
printf '1\nvpn.example.org\n\nn\nn\ny\n' |
    timeout 10 script -qec "$wizard" "$tmp/accept" >/dev/null
grep -q 'Review setup' "$tmp/accept"
[[ -s "$tmp/.xvei-config.new.json" && -s "$XVEI_STATE" ]]
[[ "$(stat -c %a "$XVEI_STATE")" = 600 ]]

XVEI_ROOT=$PWD
source lib/common.sh
source lib/adopt.sh
source lib/menu.sh
XVEI_MARKERS="$tmp/markers"
if xvei_owns tor; then exit 1; fi
mark_managed tor
xvei_owns tor
systemctl() { if [ "$1" = is-active ]; then echo failed; return 3; fi; }
_svc_line xray xray.service > "$tmp/status"
grep -q 'failed' "$tmp/status"
echo 'CLI checks passed'
