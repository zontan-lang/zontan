#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
count=${COUNT:-100000}
seed=${SEED:-1}
mkdir -p "$HOME/.cache/zontan-native"
work=$(mktemp -d "$HOME/.cache/zontan-native/flags-oracle.XXXXXX")
trap 'rm -rf "$work"' EXIT

compare() {
    check=$1
    label=$2
    $zontan run "$check" parse "$work/lists.txt" > "$work/zontan.txt"
    mismatches=$(diff "$work/c.txt" "$work/zontan.txt" | grep -c '^<' || true)
    echo "$label: $count lists, $mismatches mismatches"
    if [ "$mismatches" -gt 0 ]; then
        diff "$work/c.txt" "$work/zontan.txt" | head -10
    fi
}

$zontan run "$here/check.zt" gen "$count" "$seed" "$work/lists.txt"
cp "$here/oracle.c" "$work/oracle.c"
docker run --rm -e DEBIAN_FRONTEND=noninteractive -v "$work:/w" debian:stable-slim sh -c \
    "apt-get update -qq && apt-get install -y -qq gcc libc6-dev > /dev/null && gcc -O1 -o /w/oracle /w/oracle.c && /w/oracle /w/lists.txt > /w/c.txt"

compare "$here/check.zt" "std.flags vs glibc getopt_long"
real=$mismatches

sed -e 's/^module flags$/module flags_mutant/' \
    -e '/^import std.native/d' -e 's/fail("std.flags spec: \${reason}")/spec_mistake(reason)/' \
    -e 's/let rest = letters.drop(j).join("")/let rest = ""/' "$root/lib/std/flags.zt" > "$work/flags_mutant.zt"
sed -e 's/^module check$/module check_mutant/' -e 's/import std.flags/import flags_mutant/' "$here/check.zt" > "$work/check_mutant.zt"
compare "$work/check_mutant.zt" "mutant of the cluster rule"
mutant=$mismatches

if [ "$real" -ne 0 ] || [ "$mutant" -eq 0 ]; then
    exit 1
fi
