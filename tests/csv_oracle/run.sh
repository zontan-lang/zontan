#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

(cd "$here" && go run oracle.go > "$work/go.txt")
(cd "$here" && $zontan run check.zt "$work/go.txt" "$work/written.txt")
(cd "$here" && go run oracle.go verify "$work/written.txt")
