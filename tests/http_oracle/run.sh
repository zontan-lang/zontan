#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

if [ "${1:-}" = "--mutant" ]; then
    cp "$root/lib/runtime_math.zt" "$work/"
    sed 's/put_str(incoming.buffer, 0, raw_byte_slice(incoming.buffer, from, incoming.size))/put_str(incoming.buffer, 0, raw_byte_slice(incoming.buffer, from + 1, incoming.size))/' \
        "$root/lib/runtime.zt" > "$work/runtime.zt"
    if cmp -s "$root/lib/runtime.zt" "$work/runtime.zt"; then
        echo "mutant: the compaction line was not found in lib/runtime.zt" >&2
        exit 1
    fi
    ZONTAN_RUNTIME_DIR="$work" "$zontan" build "$here/peer.zt" -o "$work/peer"
    if (cd "$here" && go run oracle.go "$work/peer") > "$work/out.txt" 2>&1; then
        echo "mutant survived: the oracle did not catch a broken chunked-body compaction" >&2
        exit 1
    fi
    grep -c '^mismatch' "$work/out.txt" | sed 's/^/mutant caught: /; s/$/ mismatches/'
    exit 0
fi

"$zontan" build "$here/peer.zt" -o "$work/peer"
(cd "$here" && go run oracle.go "$work/peer")
