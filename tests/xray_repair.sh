#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT

XRAY_DIR="$tmp"
XRAY_CONFIG="$tmp/config.json"
export XVEI_XRAY_CONFIG="$XRAY_CONFIG" PYTHONDONTWRITEBYTECODE=1
source lib/apply.sh

cat > "$XRAY_CONFIG" <<'EOF'
{
  // Keep the rest of the TLS settings on migration.
  "inbounds": [{"streamSettings": {"tlsSettings": {"certificates": [{
    "certificateFile": "/etc/letsencrypt/live/example.org/fullchain.pem",
    "keyFile": "/etc/letsencrypt/live/example.org/privkey.pem",
    "oneTimeLoading": true
  }]}}}]
}
EOF
lineage="$(python3 pyengine repair-cert "$XRAY_PENDING")"
[[ "$lineage" = example.org ]]
grep -q /etc/xray/certs/fullchain.pem "$XRAY_PENDING"
grep -q /etc/xray/certs/privkey.pem "$XRAY_PENDING"
grep -q '"oneTimeLoading": true' "$XRAY_PENDING"

chmod 640 "$XRAY_CONFIG"
chmod 600 "$XRAY_PENDING"
original_access="$(stat -c '%u:%g:%a' "$XRAY_CONFIG")"
cp "$XRAY_CONFIG" "$tmp/original.json"
sleep() { :; }
warn() { :; }
check_service() { :; }
xray_restart() {
    [[ "$(stat -c '%u:%g:%a' "$XRAY_CONFIG")" = "$original_access" ]]
}
xray_activate_config "$XRAY_PENDING"
grep -q /etc/xray/certs/fullchain.pem "$XRAY_CONFIG"

mv "$tmp/original.json" "$XRAY_PENDING"
cp "$XRAY_CONFIG" "$tmp/expected.json"
xray_restart() { return 1; }
check_service() { echo "unexpected service check" >&2; exit 1; }
if xray_activate_config "$XRAY_PENDING"; then exit 1; fi
cmp "$XRAY_CONFIG" "$tmp/expected.json"
[[ "$(stat -c '%u:%g:%a' "$XRAY_CONFIG")" = "$original_access" ]]
export XVEI_STATE="$tmp/state"
python3 pyengine init
cp "$XVEI_STATE" "$tmp/before"
python3 pyengine add-inbound vless-tls --domain vpn.example.org --email admin@example.org
python3 pyengine set-meta --email updated@example.org
_reject_pending
cmp "$XVEI_STATE" "$tmp/before"
[[ ! -e "$XRAY_PENDING" ]]
echo 'Xray repair and config rollback checks passed'
