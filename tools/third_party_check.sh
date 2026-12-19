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
     hashes (the one third-party data in the tree, docs/sources.md section 8);
  5. a note docs/notes/<name>.md has no Sources heading (docs/sources.md section 4.1).

A repository without tools/third_party_check.sh is a library: rules 1, 2 and 5 are checked there, 3 and 4 are Zontan's.
The repository must be the top of its own git checkout.

Never scanned for licence text: in Zontan's tree tools/third_party_check.sh and docs/sources.md, which quote the
markers; in any repository a LICENSE equal byte for byte to Zontan's own, and a line equal to the first Copyright
line of Zontan's LICENSE. Any other LICENSE is another party's text and fails rule 2.
USAGE
}

if [ "${1:-}" = "--help" ]; then usage; exit 0; fi
zontan_licence="$(cd "$(dirname "$0")/.." && pwd -P)/LICENSE"
root=$(cd "${1:-$(dirname "$0")/..}" && pwd -P)
failures=0

if [ "$(git -C "$root" rev-parse --show-toplevel 2> /dev/null)" != "$root" ]; then
    echo "FAIL third_party: $root is not the top of a git checkout, nothing can be checked"
    exit 1
fi
is_zontan_tree() {
    git -C "$root" ls-files --error-unmatch tools/third_party_check.sh > /dev/null 2>&1
}
quotes_the_markers() {
    is_zontan_tree && { [ "$1" = tools/third_party_check.sh ] || [ "$1" = docs/sources.md ]; }
}
is_zontans_licence() {
    [ "$1" = LICENSE ] && cmp -s "$root/LICENSE" "$zontan_licence"
}

fail() {
    echo "FAIL third_party: $1"
    failures=1
}

tracked_files=$(mktemp)
trap 'rm -f "$tracked_files"' EXIT
git -C "$root" -c core.quotePath=false ls-files > "$tracked_files"

own_copyright_line=$(grep -m1 '^Copyright' "$zontan_licence" 2> /dev/null)
markers='Permission is hereby granted|Redistribution and use in source and binary forms|Licensed under the Apache License|Mozilla Public License|SPDX-License-Identifier|Copyright'
while IFS= read -r tracked; do
    case $tracked in
        vectors/*|*/vectors/*) fail "$tracked is tracked under a vectors/ directory; fetch it into a cache at test time (docs/sources.md section 8)" ;;
    esac
    [ -f "$root/$tracked" ] || continue
    if ! quotes_the_markers "$tracked" && ! is_zontans_licence "$tracked"; then
        if grep -avxF -e "$own_copyright_line" "$root/$tracked" | grep -qaE "$markers"; then
            fail "$tracked contains licence text"
        fi
    fi
    case $tracked in
        docs/notes/*/*) ;;
        docs/notes/*.md)
            if ! grep -qE '^#+ ([0-9.]+ )?Sources( |:|$)' "$root/$tracked"; then
                fail "$tracked has no Sources heading: what was read, what was not opened (docs/sources.md section 4.1)"
            fi ;;
    esac
done < "$tracked_files"

if ! is_zontan_tree; then
    [ "$failures" = 0 ] && echo "third_party ok (library rules)"
    exit $failures
fi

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
