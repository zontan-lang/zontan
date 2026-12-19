#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

(cd "$here" && go run oracle.go > "$work/go.txt")
if [ "${1:-}" = --wasm ]; then
    (cd "$here" && $zontan build check.zt --target wasm -o "$work/check.wasm")
    $zontan run "$work/check.wasm" < "$work/go.txt"
else
    (cd "$here" && $zontan run "$@" check.zt < "$work/go.txt")
fi
