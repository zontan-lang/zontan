#!/bin/sh
set -u

zontan=$1
name=$2
work=$3
here=$(cd "$(dirname "$0")" && pwd)
cases=$(dirname "$here")
chrome=${ZONTAN_CHROME:-"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"}

if [ ! -x "$chrome" ]; then
    echo "web_page: Google Chrome not found at $chrome (set ZONTAN_CHROME)" >&2
    exit 125
fi

(cd "$cases" && "$zontan" build "$name.zt" --target web -o "$work/$name.html" > "$work/build" 2>&1) || { cat "$work/build" >&2; exit 125; }

"$chrome" --headless --user-data-dir="$work/profile" --no-first-run --no-default-browser-check --disable-gpu \
    --allow-file-access-from-files --virtual-time-budget=2000 --dump-dom "file://$work/$name.html" \
    > "$work/dom" 2> "$work/chrome.log" || { tail -n 5 "$work/chrome.log" >&2; exit 125; }

tr -d '\n' < "$work/dom" | grep -o -e '<title>[^<]*</title>' -e '<body>.*</body>'
