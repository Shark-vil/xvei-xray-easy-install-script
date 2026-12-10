#!/usr/bin/env bash
# Run with bash tests/releases.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
source lib/releases.sh
source lib/turnable.sh
source lib/xdns.sh
find_python() { command -v python3; }
log() { :; }
err() { echo "$*" >&2; }
uname() { echo x86_64; }
test_dir="$(mktemp -d)"
trap 'rm -rf "$test_dir"' EXIT
TURNABLE_BIN="$test_dir/turnable"
TURNABLE_DIR="$test_dir/etc"
printf 'fixture binary\n' > "$test_dir/asset"
release_digest="$(sha256sum "$test_dir/asset" | cut -d' ' -f1)"
release_tag=v1.2.3
curl() {
    if [[ "${*: -1}" == "https://api.github.com/repos/$XDNS_REPO/compare/$XDNS_FIX..."* ]]; then
        printf '{"status":"%s"}' "$compare_status"
    elif [[ "${*: -1}" == https://api.github.com/* ]]; then
        printf '{"tag_name":"%s","assets":[{"name":"turnable-linux-amd64","digest":"sha256:%s"}]}' "$release_tag" "$release_digest"
    else
        [ "${*: -1}" = "https://github.com/TheAirBlow/Turnable/releases/download/$release_tag/turnable-linux-amd64" ] || return 1
        cp "$test_dir/asset" "$5"
    fi
}
turnable_install
test "$(cat "$TURNABLE_DIR/.version")" = "$release_tag"
test -x "$TURNABLE_BIN"
release_tag=v1.2.4
printf 'changed bytes\n' > "$test_dir/asset"
if turnable_install; then exit 1; fi
test "$(cat "$TURNABLE_DIR/.version")" = v1.2.3
test "$(cat "$TURNABLE_BIN")" = "fixture binary"
compare_status=behind
if xdns_release v26.11.9; then exit 1; fi
compare_status=diverged
if xdns_release v99.1.1; then exit 1; fi
compare_status=ahead
test "$(xdns_release v99.1.1)" = v99.1.1
if xdns_release main; then exit 1; fi
echo 'GitHub release verification checks passed'
