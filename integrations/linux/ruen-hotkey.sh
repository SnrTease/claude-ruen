#!/bin/sh
# Translate the current (primary) selection and put the result on the clipboard.
# Bind this script to a key in your desktop environment; see README.md.
set -u

RUEN="${RUEN:-ruen}" # set a full path here if ruen is not on the desktop session's PATH

notify() {
    if command -v notify-send >/dev/null 2>&1; then
        notify-send "ruen" "$1"
    else
        printf 'ruen: %s\n' "$1" >&2
    fi
}

tmp=$(mktemp -d) || exit 1
trap 'rm -rf "$tmp"' EXIT

if [ -n "${WAYLAND_DISPLAY:-}" ] && command -v wl-paste >/dev/null 2>&1; then
    wl-paste --primary --no-newline >"$tmp/in" 2>/dev/null
else
    xclip -selection primary -out >"$tmp/in" 2>/dev/null
fi

if ! grep -q '[^[:space:]]' "$tmp/in"; then
    notify "Select text first"
    exit 0
fi

if "$RUEN" --in-file "$tmp/in" --out-file "$tmp/out" --copy 2>"$tmp/err"; then
    notify "Prompt is on the clipboard"
else
    notify "$(tail -n 1 "$tmp/err" | cut -c 1-200)"
    exit 1
fi
