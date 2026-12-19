#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

(cd "$here" && go run oracle.go > "$work/go.txt")
status=0
if [ "${1:-}" = --wasm ]; then
    (cd "$here" && $zontan build check.zt --target wasm -o "$work/check.wasm")
    $zontan run "$work/check.wasm" < "$work/go.txt" > "$work/out.txt" || status=$?
else
    (cd "$here" && $zontan run "$@" check.zt < "$work/go.txt" > "$work/out.txt") || status=$?
fi
grep -v '^w	' "$work/out.txt" || true
grep '^w	' "$work/out.txt" | (cd "$here" && go run oracle.go readback) || status=1
exit $status
