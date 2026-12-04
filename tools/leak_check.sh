#!/bin/sh
set -u
root=$(cd "$(dirname "$0")/.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
slack_kb=${ZONTAN_LEAK_SLACK_KB:-512}

peak_kb() {
    if [ "$(uname)" = Darwin ]; then
        echo "$1" | /usr/bin/time -l "$work/bin" 2>&1 >/dev/null | awk '/maximum resident/ { print int($1 / 1024) }'
    else
        echo "$1" | /usr/bin/time -f %M "$work/bin" 2>&1 >/dev/null | tail -1
    fi
}

status=0
for fixture in "$root"/tests/leak/*.zt; do
    "$zontan" build "$fixture" -o "$work/bin" || { status=1; continue; }
    small=$(peak_kb 1000)
    large=$(peak_kb 4000)
    if [ "$large" -gt $((small + slack_kb)) ]; then
        echo "LEAK $(basename "$fixture"): peak ${small} KB at 1000 rounds, ${large} KB at 4000"
        status=1
    else
        echo "ok   $(basename "$fixture"): ${small} KB -> ${large} KB"
    fi
done
exit $status
