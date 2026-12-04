#!/bin/sh
set -eu

usage="usage: tests/tls/same_binaries.sh [old-zontan] [--target linux-arm64|linux-x86-64|macos-arm64]"
root=$(cd "$(dirname "$0")/../.." && pwd)
new="$root/bin/zontan"
old=""
target=""
while [ $# -gt 0 ]; do
    case $1 in
        --target) target=$2; shift 2 ;;
        -h|--help) echo "$usage"; exit 0 ;;
        *) old=$1; shift ;;
    esac
done
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

if [ -z "$old" ]; then
    base=$(git -C "$root" merge-base HEAD main)
    mkdir "$work/base"
    git -C "$root" archive "$base" | tar -x -C "$work/base"
    old="$work/base/bin/zontan"
    echo "old compiler: main merge-base $(git -C "$root" rev-parse --short "$base")"
fi

cat > "$work/hello.zt" <<'EOF'
module hello

import std.io (print)

fn main() -> Result[Unit, Str] uses io {
    print("hello")
    Ok(())
}
EOF

target_args=""
if [ -n "$target" ]; then target_args="--target $target"; fi

same=0
differ=0
net=0
skipped=0
for program in "$work/hello.zt" "$root"/tests/native/*.zt "$root"/bench/perf/*/*.zt; do
    name=$(basename "$program" .zt)
    dir=$(dirname "$program")
    if ! (cd "$dir" && "$old" build "$program" $target_args -o "$work/old-$name") > /dev/null 2>&1; then
        skipped=$((skipped + 1))
        continue
    fi
    (cd "$dir" && "$new" build "$program" $target_args -o "$work/new-$name") > /dev/null 2>&1 || {
        echo "DIFFER $name: the new compiler fails to build it"
        differ=$((differ + 1))
        continue
    }
    if cmp -s "$work/old-$name" "$work/new-$name"; then
        same=$((same + 1))
    elif grep -q '^import std\.net ' "$program"; then
        echo "NET $name: $(wc -c < "$work/old-$name" | tr -d ' ') -> $(wc -c < "$work/new-$name" | tr -d ' ') bytes"
        net=$((net + 1))
    else
        echo "DIFFER $name"
        differ=$((differ + 1))
    fi
done
echo "same $same, differ $differ, std.net programs changed $net, not built by the old compiler $skipped"
[ "$differ" -eq 0 ]
