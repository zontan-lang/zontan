#!/bin/sh
set -u

usage() {
    cat <<'USAGE'
usage: sh tools/third_party_check.sh [repository]

Fails when
  1. a file under a vectors/ directory is tracked;
  2. a tracked file contains licence text;
  3. tools/upstream_sources.txt has a ported row;
  4. the files tracked under tests/tls/real/ are not exactly the real/ rows of tests/tls/vectors.sha256, with those
     hashes (the one third-party data in the tree, docs/sources.md section 8).

Never scanned for licence text: tools/third_party_check.sh and docs/sources.md, which quote the markers, and LICENSE,
Zontan's own licence.
USAGE
}

if [ "${1:-}" = "--help" ]; then usage; exit 0; fi
root=$(cd "${1:-$(dirname "$0")/..}" && pwd)
failures=0

if ! git -C "$root" ls-files --error-unmatch tools/third_party_check.sh > /dev/null 2>&1; then
    echo "FAIL third_party: $root is not a git checkout, nothing can be checked"
    exit 1
fi

fail() {
    echo "FAIL third_party: $1"
    failures=1
}

for tracked in $(git -C "$root" ls-files | grep -E '(^|/)vectors/'); do
    fail "$tracked is tracked under a vectors/ directory; fetch it into the cache with tools/tls_vectors.py"
done

markers='Permission is hereby granted|Redistribution and use in source and binary forms|Licensed under the Apache License|Mozilla Public License|SPDX-License-Identifier|Copyright'
for tracked in $(git -C "$root" ls-files | grep -vxF -e tools/third_party_check.sh -e docs/sources.md -e LICENSE); do
    [ -f "$root/$tracked" ] || continue
    if grep -qaE "$markers" "$root/$tracked"; then
        fail "$tracked contains licence text"
    fi
done

while IFS='|' read -r name _ _ _ status; do
    name=$(echo "$name" | sed 's/ *$//')
    status=$(echo "$status" | tr -d ' ')
    if [ "$status" = ported ]; then
        fail "tools/upstream_sources.txt has a ported row \"$name\""
    fi
done < "$root/tools/upstream_sources.txt"

sha256_of() {
    if command -v sha256sum > /dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

listed=$(sed -n 's|^\([0-9a-f]*\)  \(real/.*\)$|\1  tests/tls/\2|p' "$root/tests/tls/vectors.sha256" | sort)
committed=$(git -C "$root" ls-files tests/tls/real | while read -r tracked; do
    echo "$(sha256_of "$root/$tracked")  $tracked"
done | sort)
if [ "$listed" != "$committed" ]; then
    fail "tests/tls/real/ does not match the real/ rows of tests/tls/vectors.sha256"
fi

[ "$failures" = 0 ] && echo "third_party ok"
exit $failures
