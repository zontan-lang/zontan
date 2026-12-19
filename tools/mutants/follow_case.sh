#!/bin/sh
set -u
zontan=$1
repo=$2
std_dir=$3
case $zontan in /*) ;; *) zontan="$repo/$zontan" ;; esac
out=$(mktemp)
trap 'rm -f "$out"' EXIT
(cd "$repo/tests/net" && ZONTAN_STD_DIR="$std_dir" "$zontan" run http_follow.zt < /dev/null) > "$out" 2>&1
diff "$out" "$repo/tests/net/expected/http_follow.stdout" > "$out.diff" && { rm -f "$out.diff"; exit 0; }
head -5 "$out.diff" >&2
rm -f "$out.diff"
exit 1
