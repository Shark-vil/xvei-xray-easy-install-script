# shellcheck shell=bash
# Resolve a stable GitHub release (optionally by tag) and its published asset SHA-256.
gh_release_asset() {
    local python
    python="$(find_python)" || return 1
    local resource=latest
    if [ -n "${3:-}" ]; then resource="tags/$3"; fi
    curl -fsSL --max-time 15 "https://api.github.com/repos/$1/releases/$resource" |
        "$python" -c '
import json, re, sys
try:
    release = json.load(sys.stdin)
    tag = release["tag_name"]
    asset = next(a for a in release["assets"] if a["name"] == sys.argv[1])
    digest = asset.get("digest") or ""
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", tag) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        sys.exit(1)
    print(tag, digest[7:])
except (ValueError, KeyError, StopIteration, TypeError):
    sys.exit(1)
' "$2"
}

# gh_download_asset <repo> <tag> <asset> <sha256> <destination>
gh_download_asset() {
    curl -fL --max-time 180 -o "$5" --progress-bar "https://github.com/$1/releases/download/$2/$3" &&
        printf '%s  %s\n' "$4" "$5" | sha256sum --check --status
}
