#!/bin/sh
set -u

zontan=$1
name=$2
work=$3
here=$(cd "$(dirname "$0")" && pwd)
cases=$(dirname "$here")
chrome=${ZONTAN_CHROME:-"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"}
limit=${ZONTAN_BROWSER_SECONDS:-30}

if [ ! -x "$chrome" ]; then
    echo "web_browser: Google Chrome not found at $chrome (set ZONTAN_CHROME)" >&2
    exit 125
fi

site="$work/site"
mkdir -p "$site"
cp "$here/harness.html" "$here/harness.js" "$cases/$name.script" "$site/"
(cd "$here" && "$zontan" build serve.zt -o "$work/serve" > "$work/build" 2>&1) || { cat "$work/build" >&2; exit 125; }
(cd "$cases" && "$zontan" build "$name.zt" --target web -o "$site/$name.js" > "$work/build" 2>&1) || { cat "$work/build" >&2; exit 125; }

rm -f "$work/port"
"$work/serve" "$site" "$work/port" > "$work/stdout" 2> "$work/stderr" &
server=$!
waited=0
while [ ! -s "$work/port" ] && [ $waited -lt 50 ]; do
    sleep 0.1
    waited=$((waited + 1))
done
port=$(cat "$work/port" 2> /dev/null)
if [ -z "$port" ]; then
    kill $server 2> /dev/null
    echo "web_browser: the server gave no port" >&2
    exit 125
fi

"$chrome" --headless --user-data-dir="$work/profile" --no-first-run --no-default-browser-check --disable-gpu \
    "http://127.0.0.1:$port/harness.html?case=$name" > "$work/chrome.log" 2>&1 &
browser=$!
waited=0
while kill -0 $server 2> /dev/null && [ $waited -lt $((limit * 10)) ]; do
    sleep 0.1
    waited=$((waited + 1))
done
if kill -0 $server 2> /dev/null; then
    kill $server $browser 2> /dev/null
    wait $browser 2> /dev/null
    echo "web_browser: timed out after $limit s; last Chrome log lines:" >&2
    grep -v updater "$work/chrome.log" 2> /dev/null | tail -n 5 >&2
    exit 125
fi
wait $server
code=$?
kill $browser 2> /dev/null
wait $browser 2> /dev/null
exit $code
