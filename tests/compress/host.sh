#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cat "$root"/compiler/*.zt > "$work/compiler.txt"
head -c 1500000 "$work/compiler.txt" > "$work/source.txt"
for level in 1 2 3 4 5 6 7 8 9; do
    gzip -$level -c "$work/source.txt" > "$work/level$level.gz"
done
cp "$work/source.txt" "$work/named.txt"
gzip -9 "$work/named.txt"
cat "$work/source.txt" "$work/source.txt" > "$work/twice.txt"
cat "$work/level1.gz" "$work/level9.gz" > "$work/members.gz"
cd "$here"
$zontan run decode.zt files "$work/source.txt" "$work"/level?.gz "$work/named.txt.gz" | sed "s#$work/##"
$zontan run decode.zt files "$work/twice.txt" "$work/members.gz" | sed "s#$work/##"
mkdir "$work/ours"
$zontan run decode.zt encode "$work/source.txt" "$work/ours"
for file in "$work"/ours/*.gz; do
    if gzip -d -c "$file" | cmp -s - "$work/source.txt"; then
        echo "host gunzip ok ${file##*/}"
    else
        echo "host gunzip FAIL ${file##*/}"
    fi
done
