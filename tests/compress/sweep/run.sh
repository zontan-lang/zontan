#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp "$here/main.go" "$work/"
printf 'module sweep\n\ngo 1.26\n' > "$work/go.mod"
(cd "$work" && go build -o sweep .)
"$work/sweep" inputs "$work/inputs"
(cd "$here/.." && $zontan run decode.zt pack "$work/inputs" "$work/packed")
"$work/sweep" check "$work/packed"
"$work/sweep" "$work/cases" "$work/go" "$work/about"
(cd "$here/.." && $zontan run decode.zt cases "$work/cases") > "$work/zontan"
cut -f1 "$work/zontan" > "$work/ours"
if cmp -s "$work/go" "$work/ours"; then
    echo "compress sweep: $(wc -l < "$work/go" | tr -d ' ') cases agree with Go"
    exit 0
fi
paste -d '|' "$work/about" "$work/go" "$work/zontan" | awk -F'|' '{ split($3, ours, "\t") } ours[1] != $2 { print "case " NR ": " $1 "\n  Go: " $2 "\n  Zontan: " $3; if (++n == 20) exit }'
echo "compress sweep: $(cut -f1 "$work/zontan" | diff "$work/go" - | grep -c '^>' || true) cases differ from Go (first 20 above)"
exit 1
