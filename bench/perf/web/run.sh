#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
cache=${ZONTAN_WEB_BENCH_CACHE:-"$HOME/.cache/zontan-native/web-bench"}
chrome=${ZONTAN_CHROME:-"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"}
work=${1:-"$cache/work"}
limit=${ZONTAN_BROWSER_SECONDS:-240}
frameworks="zontan js react elm"

site="$work/site"
rm -rf "$site"
mkdir -p "$site/counter" "$work/results"
export PATH="$cache/node_modules/elm/bin:$PATH"
terser="$cache/node_modules/.bin/terser"

cp "$here/bench.js" "$here/start.js" "$site/"
(cd "$here" && "$zontan" build serve.zt -o "$work/serve")

(cd "$here/zontan" && "$zontan" build table.zt --target web -o "$site/zontan.js")
(cd "$here/zontan" && "$zontan" build counter.zt --target web -o "$site/zontan-counter.html")
(cd "$here/zontan" && "$zontan" build counter.zt --target web -o "$work/zontan-counter.js")
cp "$site/zontan-counter.html" "$site/counter/zontan.html"

cat > "$site/zontan.html" <<PAGE
<!doctype html>
<html><head><meta charset="utf-8"><title>table</title><script src="/bench.js"></script></head><body><div id="app"></div>
<script type="module">import { mount } from "/zontan.js"; mount(document.getElementById("app"));</script></body></html>
PAGE

cp "$here/js/table.js" "$site/js-table.js"
sed -e 's|%HEAD%|<script src="/bench.js"></script>|' -e 's|/table.js|/js-table.js|' "$here/js/shell.html" > "$site/js.html"
{
    printf '<!doctype html><html><head><meta charset="utf-8"><title>counter</title></head><body><button id="inc"></button><script>'
    cat "$here/js/counter.js"
    printf '</script></body></html>\n'
} > "$site/counter/js.html"

cp "$cache/node_modules/react/umd/react.production.min.js" "$site/react.js"
cp "$cache/node_modules/react-dom/umd/react-dom.production.min.js" "$site/react-dom.js"
cp "$here/react/table.js" "$site/react-table.js"
cat > "$site/react.html" <<PAGE
<!doctype html>
<html><head><meta charset="utf-8"><title>table</title><script src="/bench.js"></script><script src="/react.js"></script><script src="/react-dom.js"></script></head><body><div id="app"></div><script src="/react-table.js"></script></body></html>
PAGE
{
    printf '<!doctype html><html><head><meta charset="utf-8"><title>counter</title></head><body><div id="app"></div><script>'
    cat "$site/react.js" "$site/react-dom.js" "$here/react/counter.js"
    printf '</script></body></html>\n'
} > "$site/counter/react.html"

minified() {
    "$terser" "$1" --compress 'pure_funcs=[F2,F3,F4,F5,F6,F7,F8,F9,A2,A3,A4,A5,A6,A7,A8,A9],pure_getters,keep_fargs=false,unsafe_comps,unsafe' | "$terser" --mangle
}
(cd "$here/elm" && elm make Table.elm --optimize --output="$work/elm-table.raw.js" > /dev/null && elm make Counter.elm --optimize --output="$work/elm-counter.raw.js" > /dev/null)
minified "$work/elm-table.raw.js" > "$site/elm-table.js"
minified "$work/elm-counter.raw.js" > "$work/elm-counter.js"
cat > "$site/elm.html" <<PAGE
<!doctype html>
<html><head><meta charset="utf-8"><title>table</title><script src="/bench.js"></script><script src="/elm-table.js"></script></head><body><div id="app"></div><script>Elm.Table.init({ node: document.getElementById("app") });</script></body></html>
PAGE
{
    printf '<!doctype html><html><head><meta charset="utf-8"><title>counter</title></head><body><div id="app"></div><script>'
    cat "$work/elm-counter.js"
    printf '</script><script>Elm.Counter.init({ node: document.getElementById("app") });</script></body></html>\n'
} > "$site/counter/elm.html"

shown='window.shown=undefined;new MutationObserver(function(){var b=document.getElementById("inc");if(window.shown===undefined&&b&&b.textContent.indexOf("Clicked")===0)window.shown=performance.now()}).observe(document,{childList:true,subtree:true,characterData:true});'
mkdir -p "$site/measured"
for framework in $frameworks; do
    SHOWN="$shown" perl -0pe 's/<script/<script>$ENV{SHOWN}<\/script><script/' "$site/counter/$framework.html" > "$site/measured/$framework.html"
done

cat > "$site/start.html" <<PAGE
<!doctype html>
<html><head><meta charset="utf-8"><title>start</title><script src="/start.js"></script></head><body></body></html>
PAGE

run_page() {
    query=$1
    out=$2
    rm -rf "$work/port" "$work/profile"
    "$work/serve" "$site" "$work/port" > "$out" 2> "$work/stderr" &
    server=$!
    waited=0
    while [ ! -s "$work/port" ] && [ $waited -lt 50 ]; do
        sleep 0.1
        waited=$((waited + 1))
    done
    port=$(cat "$work/port")
    "$chrome" --headless --user-data-dir="$work/profile" --no-first-run --no-default-browser-check --disable-gpu \
        --enable-precise-memory-info --js-flags=--expose-gc "http://127.0.0.1:$port/$query" > "$work/chrome.log" 2>&1 &
    browser=$!
    waited=0
    while kill -0 $server 2> /dev/null && [ $waited -lt $((limit * 10)) ]; do
        sleep 0.1
        waited=$((waited + 1))
    done
    if kill -0 $server 2> /dev/null; then
        kill $server $browser 2> /dev/null || true
        echo "run.sh: $query timed out" >&2
        return 1
    fi
    wait $server || { echo "run.sh: $query failed:" >&2; cat "$out" >&2; kill $browser 2> /dev/null || true; return 1; }
    kill $browser 2> /dev/null || true
    wait $browser 2> /dev/null || true
}

for framework in $frameworks; do
    run_page "$framework.html?mode=ops" "$work/results/$framework-ops.json"
    run_page "$framework.html?mode=memory" "$work/results/$framework-memory.json"
done
run_page "start.html?pages=$(echo $frameworks | tr ' ' ',')" "$work/results/start.json"
node "$here/report.js" "$work"
