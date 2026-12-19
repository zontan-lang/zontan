#!/bin/sh
set -u
zontan=$1
repo=$2
lib=$3
case_name=$4
case $zontan in /*) ;; *) zontan="$repo/$zontan" ;; esac
cases="$repo/tests/capabilities"
fd_limit_below_tower_depth=256
out=$(mktemp -d)
work=$(mktemp -d)
trap 'rm -rf "$out" "$work"' EXIT
"$zontan" --version > /dev/null || exit 1
mkdir "$out/rt"
cp "$lib/runtime.zt" "$lib/runtime_math.zt" "$out/rt/"
: > "$out/stdout"
: > "$out/stderr"
while read -r line; do
    (ulimit -n "$fd_limit_below_tower_depth" && cd "$cases" && ZONTAN_RUNTIME_DIR="$out/rt" ZONTAN_STD_DIR="$lib/std" "$zontan" $(echo "$line" | sed "s|{work}|$work|g") < /dev/null >> "$out/stdout" 2>> "$out/stderr") || break
done < "$cases/$case_name.cmd"
sed "s|$work|{work}|g" "$out/stdout" | diff - "$cases/expected/$case_name.stdout" > "$out/diff" || { echo "$case_name: stdout differs"; head -5 "$out/diff" "$out/stderr"; exit 1; } >&2
if [ -f "$cases/expected/$case_name.stderr" ]; then
    sed "s|$work|{work}|g" "$out/stderr" | cmp -s - "$cases/expected/$case_name.stderr" || { echo "$case_name: stderr differs" >&2; exit 1; }
elif [ -s "$out/stderr" ]; then
    echo "$case_name: unexpected stderr" >&2
    exit 1
fi
