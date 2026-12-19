#!/bin/sh
set -u
zontan=${1:?usage: run.sh <zontan>}
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0
A_CODE=0
B_CODE=11
C_CODE=8
QUIET_MILLIS=1500
LIMIT_MILLIS=10000
LONG_LIMIT_MILLIS=25000
VERDICT_MILLIS=50
SLACK_MILLIS=20
SPLIT_TEXT=xxxxxxxxxxxxxxxxxxx😀zzzzzzzzzzzzzzzzzzzzzzzzz

limited() {
    perl -e 'alarm shift; exec @ARGV' 30 "$@"
}

for program in observer under_test typist shell_cases listener window_cases reach_check window_keys; do
    (cd "$here" && "$zontan" build "$program.zt" -o "$work/$program") || { echo "FAIL build $program.zt"; exit 1; }
done
for program in shell_cases window_cases; do
    (cd "$here" && "$zontan" build --sandbox --allow-desktop $program.zt -o "$work/${program}_sandboxed") || { echo "FAIL build $program.zt sandboxed"; exit 1; }
done
(cd "$here/../web/browser" && "$zontan" build serve.zt -o "$work/serve") || { echo "FAIL build serve.zt"; exit 1; }
(cd "$here/../web" && "$zontan" build script_echo.zt --target web -o "$work/script_echo.html") || { echo "FAIL build script_echo.zt --target web"; exit 1; }
(cd "$here/../desktop" && "$zontan" build main_only.zt -o "$work/main_only") || { echo "FAIL build main_only.zt"; exit 1; }
(cd "$here/../desktop" && "$zontan" build --sandbox --allow-desktop main_only.zt -o "$work/main_only_sandboxed") || { echo "FAIL build main_only.zt sandboxed"; exit 1; }

ready() {
    tries=0
    while [ $tries -lt 100 ]; do
        if grep -q '^ready' "$1" 2>/dev/null; then return 0; fi
        if grep -q '^skip' "$1" 2>/dev/null; then echo "SKIP $2: $(cat "$1")"; return 1; fi
        tries=$((tries + 1))
        perl -e 'select undef, undef, undef, 0.05'
    done
    echo "FAIL $2: no ready line in $1"
    exit 1
}

texts() {
    grep '^down ' "$1" | cut -d' ' -f4- | tr -d '\n'
}

run_case() {
    name=$1
    mode=$2
    gap=$3
    shift 3
    dir="$work/$name"
    mkdir "$dir"
    limited "$work/observer" $QUIET_MILLIS $limit_millis > "$dir/observer.out" 2> "$dir/observer.err" &
    observer=$!
    ready "$dir/observer.err" "$name" || { wait $observer; return 1; }
    limited "$tested" "$mode" $QUIET_MILLIS $limit_millis > "$dir/under_test.out" 2> "$dir/under_test.err" &
    under_test=$!
    ready "$dir/under_test.err" "$name" || { pkill -P $observer; wait $observer $under_test; return 1; }
    limited "$work/typist" "$gap" "$@" > "$dir/typist.out" 2> "$dir/typist.err"
    echo "typist $?" > "$dir/status"
    wait $observer
    echo "observer $?" >> "$dir/status"
    wait $under_test
    echo "under_test $?" >> "$dir/status"
}

verdict() {
    if [ "$2" = "$3" ]; then
        echo "PASS $1"
    else
        echo "FAIL $1: expected [$3], got [$2]"
        failures=$((failures + 1))
    fi
}

repeated() {
    count=$1
    shift
    while [ "$count" -gt 0 ]; do printf '%s' "$*"; count=$((count - 1)); done
}

FRONT_SWITCHES=20
SETTLE_SECONDS=1
STEPPED_SECONDS=120

marked() {
    tries=0
    while ! grep -qx "$2" "$1" 2>/dev/null; do
        tries=$((tries + 1))
        if [ $tries -gt 400 ]; then
            echo "FAIL $3: no line [$2] in $1"
            failures=$((failures + 1))
            return 1
        fi
        perl -e 'select undef, undef, undef, 0.05'
    done
}

start_stepped() {
    dir=$1
    shift
    mkfifo "$dir/steps"
    perl -e 'alarm shift; exec @ARGV' $STEPPED_SECONDS "$@" < "$dir/steps" > "$dir/out" 2> "$dir/err" &
    stepped=$!
    exec 3> "$dir/steps"
}

step() {
    (echo go >&3) 2> /dev/null
}

finish_stepped() {
    exec 3>&-
    wait $stepped
    rm "$dir/steps"
}

front_now() {
    info=$(lsappinfo info -only bundleid,executablepath "$(lsappinfo front)")
    bundle=$(echo "$info" | sed -n 's/^"CFBundleIdentifier"="\(.*\)"$/\1/p')
    if [ -n "$bundle" ]; then echo "$bundle"; else echo "$info" | sed -n 's/^"CFBundleExecutablePath"="\(.*\)"$/\1/p'; fi
}

bring() {
    case $1 in
        /*) open -a "$1" ;;
        *) open -b "$1" ;;
    esac
    tries=0
    while [ "$(front_now)" != "$1" ] && [ $tries -lt 100 ]; do
        tries=$((tries + 1))
        perl -e 'select undef, undef, undef, 0.02'
    done
}

front_case() {
    name=$1
    first=
    other=
    dir="$work/$name"
    mkdir "$dir"
    start_stepped "$dir" "$2" front $QUIET_MILLIS $LONG_LIMIT_MILLIS
    if marked "$dir/err" ready "$name"; then
        first=$(sed -n '/^front /{s///p;q;}' "$dir/err")
        other=com.apple.finder
        if [ "$first" = "$other" ]; then other=com.apple.systempreferences; fi
        bring "$other"
        marked "$dir/err" "front $other" "$name"
        bring "$first"
        if marked "$dir/err" paused "$name"; then
            switches=0
            while [ $switches -lt $FRONT_SWITCHES ]; do
                bring "$other"
                bring "$first"
                switches=$((switches + 2))
            done
            sleep $SETTLE_SECONDS
        fi
    fi
    step
    finish_stepped
    verdict "$name" "$(grep -E '^(front .*|ready|paused)$' "$dir/err" | tr '\n' '|')" "front $first|ready|$(printf 'front %s|' "$other" "$first")paused|$(repeated 16 "front $first|")"
}

menu_case() {
    name=$1
    dir="$work/$name"
    mkdir "$dir"
    limited "$2" menu 0 $LONG_LIMIT_MILLIS > "$dir/out" 2> "$dir/err" &
    program=$!
    marked "$dir/err" ready "$name" && limited osascript -l JavaScript "$here/menu.js" pick "$(basename "$2")" > "$dir/script" 2>&1
    wait $program
    if grep -q '^skip' "$dir/script" 2>/dev/null; then echo "SKIP $name: $(cat "$dir/script")"; return; fi
    verdict "$name script" "$(grep -v '^held ' "$dir/script" | tr '\n' '|')" 'title "ZT"|first "a", "" off, "b" ✓, "cờ"|'
    verdict "$name picks" "$(tr '\n' '|' < "$dir/out")" "picked 2|picked 2|"
    verdict "$name replaced before the second pick" "$(grep -c '^replaced$' "$dir/err")" 1
    echo "NOTE $name: $(grep '^held ' "$dir/script")"
}

short_case() {
    name=$1
    dir="$work/$name"
    mkdir "$dir"
    start_stepped "$dir" "$2" short 0 0
    for shown in title empty separator untitled; do
        marked "$dir/err" "shown $shown" "$name" || break
        limited osascript -l JavaScript "$here/menu.js" read "$(basename "$2")" >> "$dir/script" 2>&1
        step
    done
    finish_stepped
    if grep -q '^skip' "$dir/script" 2>/dev/null; then echo "SKIP $name: $(head -1 "$dir/script")"; return; fi
    verdict "$name" "$(tr '\n' '|' < "$dir/script")" 'title "V" entries no menu|title "" entries no menu|title "V" entries "a", "" off|title "V" entries "a", null|'
}

main_only_case() {
    dir="$work/$1"
    mkdir "$dir"
    limited "$2" > "$dir/out" 2> "$dir/err"
    verdict "$1" "$(cat "$dir/out")" "task: std.desktop is used only from main"
}

leaked_bytes() {
    leaks "$1" 2>/dev/null | sed -n 's/.* leaks for \([0-9]*\) total leaked bytes.*/\1/p'
}

footprint_bytes() {
    footprint -f bytes "$1" 2>/dev/null | sed -n 's/.*Footprint: \([0-9]*\) B.*/\1/p'
}

round_trips() {
    dir="$work/rounds"
    mkdir "$dir"
    start_stepped "$dir" "$work/shell_cases" rounds 0 0
    for at in start "set_status 1000" "set_status 11000" "front_app 1000" "front_app 11000"; do
        marked "$dir/err" "at $at" rounds || break
        echo "$at|$(footprint_bytes $stepped)|$(leaked_bytes $stepped)" >> "$dir/memory"
        step
    done
    finish_stepped
    for call in set_status front_app; do
        verdict "rounds $call leaks" "$(grep "^$call 11000|" "$dir/memory" | cut -d'|' -f3)" "$(grep "^$call 1000|" "$dir/memory" | cut -d'|' -f3 | grep . || echo unread)"
    done
    echo "NOTE rounds: $(tr '\n' ' ' < "$dir/out")footprint and leaked bytes $(tr '\n' ' ' < "$dir/memory")"
}

REACH_CASES="main form location click blank clicklan blanklan refresh write prefetchon"
REACH_SECONDS=120
SETTLE_PAUSE=1.5
SANDBOX_STDERR_LINES=100
COSTS_STEPPED_SECONDS=300
lan=$(ifconfig | awk '/inet / && $2 !~ /^127\./ { print $2; exit }')

filled() {
    tries=0
    while [ ! -s "$1" ] && [ $tries -lt 100 ]; do
        tries=$((tries + 1))
        perl -e 'select undef, undef, undef, 0.05'
    done
    [ -s "$1" ]
}

start_listener() {
    "$work/listener" "$1/ports" "$1/listener.log" 600000 2> "$1/listener.err" &
    listener=$!
    filled "$1/ports" || { echo "FAIL listener: no port file"; exit 1; }
    read port udp < "$1/ports"
}

stop_listener() {
    kill $listener 2> /dev/null
    wait $listener 2> /dev/null
}

reach_case() {
    name=$1
    dir="$work/$name"
    mkdir "$dir"
    start_listener "$dir"
    run=$(basename "$2")$$
    (cat "$here/reach.html"; echo zt-page-end) | perl -e 'alarm shift; exec @ARGV' $REACH_SECONDS "$2" reach "$run" "$lan" "$port" "$udp" $REACH_CASES > "$dir/out" 2> "$dir/page.log"
    perl -e "select undef, undef, undef, $SETTLE_PAUSE"
    curl -s -m 2 --noproxy "*" -o /dev/null "http://$lan:$port/$run/control/zt-reach-lan"
    perl -e "select undef, undef, undef, $SETTLE_PAUSE"
    stop_listener
    verdict "$name" "$("$work/reach_check" window "$run" "$lan" "$dir/page.log" "$dir/listener.log")" ok
}

window_case() {
    name=$1
    dir="$work/$name"
    mkdir "$dir"
    streamer=
    if [ "$3" = sandboxed ]; then
        log stream --style compact --predicate 'sender == "Sandbox"' > "$dir/sandbox.log" 2>&1 &
        streamer=$!
        filled "$dir/sandbox.log"
        verdict "$name log stream attached" "$(head -1 "$dir/sandbox.log" | cut -c1-9)" Filtering
    fi
    start_stepped "$dir" "$2" window
    (cat "$here/window.html"; echo zt-page-end) >&3
    if marked "$dir/err" "await key" "$name"; then
        limited osascript -l JavaScript "$here/red.js" type $stepped a > "$dir/script" 2>&1
        limited osascript -l JavaScript "$here/drawn.js" $stepped "$work/window_$3.png" > "$dir/drawn" 2>&1
        step
        if marked "$dir/err" "await red" "$name"; then
            limited osascript -l JavaScript "$here/red.js" red $stepped >> "$dir/script" 2>&1
        fi
    fi
    if grep -q '^skip' "$dir/script" 2>/dev/null; then kill $stepped 2> /dev/null; fi
    finish_stepped
    if [ -n "$streamer" ]; then kill $streamer 2> /dev/null; wait $streamer 2> /dev/null; fi
    if grep -q '^skip' "$dir/drawn" 2> /dev/null; then echo "SKIP $name drawn: $(head -1 "$dir/drawn")"; else verdict "$name drawn" "$(head -1 "$dir/drawn")" drawn; fi
    if grep -q '^skip' "$dir/script" 2>/dev/null; then echo "SKIP $name: $(head -1 "$dir/script")"; return; fi
    verdict "$name" "$(grep '^window: ' "$dir/err" | tr '\n' '|')" "$(printf 'window: %s|' 'open Ok' 'first ready' 'echo quotes true' 'echo newline true' 'echo separator true' 'echo emoji true' 'echo nul true' 'echo megabyte true' 'nul to the page length 12' 'mirrored 6/6' 'second open Ok' 'still echoes true' 'closed by the program true' 'open again Ok' 'first ready' 'typed a' 'closed by the red button true')"
    verdict "$name script" "$(tr '\n' '|' < "$dir/script")" "typed|pressed|"
    if [ "$3" = sandboxed ]; then
        others=$(grep -cv '^\(window: .*\|await key\|await red\)$' "$dir/err")
        verdict "$name stderr lines at most $SANDBOX_STDERR_LINES" "$([ "$others" -le $SANDBOX_STDERR_LINES ] && echo yes || echo "no, $others")" yes
        verdict "$name SafariPlatformSupport denials" "$(grep -c SafariPlatformSupport "$dir/sandbox.log")" 0
        echo "NOTE $name: stderr $others lines, sandbox log $(grep -c 'deny' "$dir/sandbox.log") denials"
    fi
}

page_case() {
    dir="$work/$1"
    mkdir "$dir"
    (cat "$work/script_echo.html"; echo zt-page-end) | limited "$2" page > "$dir/out" 2> "$dir/err"
    verdict "$1" "$(grep '^window: ' "$dir/err" | tr '\n' '|')" "$(printf 'window: %s|' 'open Ok' 'first ready' 'echo one' 'echo two words 😀' 'closed by the program true')"
}

rules_case() {
    dir="$work/$1"
    mkdir "$dir" "$dir/home"
    chmod 555 "$dir/home"
    limited env CFFIXED_USER_HOME="$dir/home" "$2" rules > "$dir/out" 2> "$dir/err"
    chmod 755 "$dir/home"
    verdict "$1" "$(grep '^rules ' "$dir/err")" "rules Err the window's load rules did not compile"
}

costs_case() {
    name=$1
    dir="$work/$name"
    mkdir "$dir"
    STEPPED_SECONDS=$COSTS_STEPPED_SECONDS
    start_stepped "$dir" "$2" costs
    for at in "rounds 20" "rounds 200"; do
        marked "$dir/err" "at $at" "$name" || break
        echo "$at|$(footprint_bytes $stepped)|$(leaked_bytes $stepped)" >> "$dir/memory"
        step
    done
    finish_stepped
    STEPPED_SECONDS=120
    verdict "$name rounds" "$(grep '^failed_rounds' "$dir/out" | tr '\n' '|')" "failed_rounds_20 0|failed_rounds_21_to_200 0|"
    verdict "$name opens" "$(grep -cE '^(cold_ms|warm_ms) [0-9]+$|^closed true true$' "$dir/out")" 3
    verdict "$name leaks" "$(grep '^rounds 200|' "$dir/memory" | cut -d'|' -f3)" "$(grep '^rounds 20|' "$dir/memory" | cut -d'|' -f3 | grep . || echo unread)"
    echo "NOTE $name: $(tr '\n' ' ' < "$dir/out")footprint and leaked bytes $(tr '\n' ' ' < "$dir/memory")"
}

chrome_control() {
    name=chrome_control
    chrome=${ZONTAN_CHROME:-"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"}
    if [ ! -x "$chrome" ]; then echo "SKIP $name: no Chrome at $chrome (set ZONTAN_CHROME)"; return; fi
    dir="$work/$name"
    mkdir -p "$dir/site"
    start_listener "$dir"
    run=chrome$$
    printf '<script>window.ZT={run:"%s",kase:"main",lan:"%s",port:%s,udp:%s,control:true}</script>' "$run" "$lan" "$port" "$udp" > "$dir/site/control.html"
    cat "$here/reach.html" >> "$dir/site/control.html"
    "$work/serve" "$dir/site" "$dir/serve_port" > "$dir/page.log" 2> "$dir/serve.err" &
    server=$!
    filled "$dir/serve_port" || { echo "FAIL $name: no serve port"; failures=$((failures + 1)); kill $server; stop_listener; return; }
    "$chrome" --headless --user-data-dir="$dir/profile" --no-first-run --no-default-browser-check --disable-gpu \
        "http://127.0.0.1:$(cat "$dir/serve_port")/control.html" > "$dir/chrome.log" 2>&1 &
    browser=$!
    tries=0
    while kill -0 $server 2> /dev/null && [ $tries -lt 300 ]; do
        tries=$((tries + 1))
        perl -e 'select undef, undef, undef, 0.1'
    done
    perl -e "select undef, undef, undef, $SETTLE_PAUSE"
    kill $server $browser 2> /dev/null
    wait $server $browser 2> /dev/null
    stop_listener
    verdict "$name" "$("$work/reach_check" chrome "$run" "$lan" "$dir/page.log" "$dir/listener.log")" ok
}

if [ "$(launchctl managername 2>/dev/null)" = Aqua ]; then
    for build in plain sandboxed; do
        suffix=$(if [ $build = sandboxed ]; then echo _sandboxed; fi)
        main_only_case "main_only $build" "$work/main_only$suffix"
        front_case "front $build" "$work/shell_cases$suffix"
        menu_case "menu $build" "$work/shell_cases$suffix"
        short_case "short $build" "$work/shell_cases$suffix"
        window_case "window $build" "$work/window_cases$suffix" $build
        page_case "page $build" "$work/window_cases$suffix"
        rules_case "rules $build" "$work/window_cases$suffix"
        if [ -n "$lan" ]; then reach_case "reach $build" "$work/window_cases$suffix"; else echo "SKIP reach $build: no LAN address"; fi
        costs_case "costs $build" "$work/window_cases$suffix"
    done
    round_trips
    echo "NOTE sizes: $(for program in window_cases window_cases_sandboxed shell_cases shell_cases_sandboxed under_test; do printf '%s %s ' $program "$(stat -f %z "$work/$program")"; done)"
    echo "NOTE sandboxed stderr: $(cat "$work"/*sandboxed/err | grep -cv '^\(ready\|paused\|replaced\|shown .*\|front .*\)$')"
else
    echo "SKIP shell cases: no GUI session ($(launchctl managername 2>/dev/null))"
fi

if [ -n "$lan" ]; then chrome_control; else echo "SKIP chrome_control: no LAN address"; fi

tested="$work/under_test"
limit_millis=$LIMIT_MILLIS
if run_case loopback loopback 100 $A_CODE $B_CODE $A_CODE; then
    verdict "loopback observer" "$(texts "$work/loopback/observer.out")" "ạbạ"
    verdict "loopback under_test" "$(cut -d' ' -f2- "$work/loopback/under_test.out" | tr -d '\n')" "aba"
fi

if run_case order order 100 $A_CODE; then
    verdict "order" "$(texts "$work/order/observer.out")" "xy"
fi

if run_case no_lock silent 200 $A_CODE $B_CODE $C_CODE; then
    verdict "no_lock texts" "$(texts "$work/no_lock/observer.out")" "abc"
    late=$(awk -v bound=$(((VERDICT_MILLIS + SLACK_MILLIS) * 1000000)) '
        FILENAME ~ /typist/ { posted[++p] = $2; next }
        $1 == "down" { got[++g] = $2 }
        END {
            if (p != g) { print "counts " p " posted, " g " seen"; exit }
            for (i = 1; i <= p; i++) { d = got[i] - posted[i]; if (d > worst) worst = d }
            if (worst > bound) print "slowest " worst / 1000000 " ms"; else print "ok"
        }' "$work/no_lock/typist.out" "$work/no_lock/observer.out")
    verdict "no_lock time" "$late" "ok"
fi

if run_case split split 100 $A_CODE; then
    verdict "split" "$(texts "$work/split/observer.out")" "$SPLIT_TEXT"
fi

limit_millis=$LONG_LIMIT_MILLIS
DURING_KEYS=500
if run_case during_key during_key 10 $(repeated $DURING_KEYS "$A_CODE "); then
    verdict "during_key texts" "$(texts "$work/during_key/observer.out")" "$(repeated $DURING_KEYS ạ)"
    verdict "during_key answers" "$(awk -v bound=$VERDICT_MILLIS '{ print ($2 == n && $4 == 0 && $6 == 0 && $10 < bound) ? "ok" : $0 }' n=$DURING_KEYS "$work/during_key/under_test.out")" "ok"
    echo "NOTE during_key: $(cat "$work/during_key/under_test.out")"
fi

LATE_KEYS=60
if run_case late_request late_request 200 $(repeated $LATE_KEYS "$A_CODE "); then
    late_out="$work/late_request/under_test.out"
    verdict "late_request texts" "$(texts "$work/late_request/observer.out")" "$(grep '^expect ' "$late_out" | cut -d' ' -f2-)"
    verdict "late_request keys" "$(grep -c '^slow ' "$late_out") $(grep -c '^fast ' "$late_out")" "6 54"
    verdict "late_request answers" "$(grep -E '^fast false|^slow 80 true|unnamed$' "$late_out")" ""
    echo "NOTE late_request: $(grep '^slow ' "$late_out" | cut -d' ' -f2-3 | tr '\n' ' ')"
fi

tested="$work/window_keys"
PAGE_KEYS=200
PAGE_KEY_MILLIS=50
if run_case page_during_key page_during_key 10 $(repeated $PAGE_KEYS "$A_CODE "); then
    verdict "page_during_key texts" "$(texts "$work/page_during_key/observer.out")" "$(repeated $PAGE_KEYS ạ)"
    verdict "page_during_key answers" "$(awk -v bound=$PAGE_KEY_MILLIS '{ print ($2 == n && $4 == 0 && $6 == n && $8 < bound) ? "ok" : $0 }' n=$PAGE_KEYS "$work/page_during_key/under_test.out")" "ok"
    echo "NOTE page_during_key: $(cat "$work/page_during_key/under_test.out")"
fi

if run_case open_during_key open_during_key 1000 $A_CODE $A_CODE; then
    verdict "open_during_key texts" "$(texts "$work/open_during_key/observer.out" | grep -cE '^(ạ|a)ạ$')" 1
    verdict "open_during_key keys" "$(grep '^keys ' "$work/open_during_key/under_test.out")" "keys 2"
    echo "NOTE open_during_key: $(grep -v '^keys ' "$work/open_during_key/under_test.out" | tr '\n' ' ')"
fi

if [ $failures -gt 0 ]; then
    for log in "$work"/*/*; do echo "== $log"; cat "$log"; done
    if ls "$work"/window_*.png > /dev/null 2>&1; then
        kept=$(mktemp -d)
        cp "$work"/window_*.png "$kept"
        echo "== window captures kept in $kept"
    fi
    exit 1
fi
