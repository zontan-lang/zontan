#!/bin/sh
set -u

usage="usage: tests/terminal/run.sh
Builds every tests/terminal/<name>.zt with \$ZONTAN build (default bin/zontan), optimized and --no-opt. Feeds
read_key from pipes (the key table, a sequence cut by a pause, no terminal at all), then runs programs inside a
pseudo-terminal made by the host's script command and checks the settings with stty -a before, during and after
raw mode, on each way out: return (also under --sandbox), exit, abort, Interrupt, Terminate, Hangup; and keys,
Ctrl-C and a resize typed into the terminal."
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
case ${1:-} in
    -h|--help) echo "$usage"; exit 0 ;;
esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0

fail() {
    echo "FAIL tests/terminal: $*"
    failures=$((failures + 1))
}

for variant in opt no-opt; do
    mkdir "$work/$variant"
    for source in "$here"/*.zt; do
        name=$(basename "$source" .zt)
        flag=""
        if [ $variant = no-opt ]; then flag=--no-opt; fi
        if ! (cd "$here" && $zontan build "$name.zt" $flag -o "$work/$variant/$name" > "$work/build.log" 2>&1); then
            echo "FAIL tests/terminal/$name.zt does not build ($variant)"
            cat "$work/build.log"
            exit 1
        fi
    done
    if ! (cd "$here" && $zontan build raw_return.zt --sandbox $flag -o "$work/$variant/raw_return_sandboxed" > "$work/build.log" 2>&1); then
        echo "FAIL tests/terminal/raw_return.zt does not build with --sandbox ($variant)"
        cat "$work/build.log"
        exit 1
    fi
done

if script --version > /dev/null 2>&1; then
    in_terminal() { script -qec "$1" /dev/null; }
    settings_of() { stty -a -F "$1"; }
    resize_columns() { stty -F "$1" cols "$2"; }
else
    in_terminal() { script -q /dev/null sh -c "$1"; }
    settings_of() { stty -a -f "$1"; }
    resize_columns() { stty -f "$1" cols "$2"; }
fi

expect_same() {
    if ! cmp -s "$1" "$2"; then
        fail "$3"
        diff "$1" "$2" | head -n 12 | sed 's/^/  /'
    fi
}

piped_keys() {
    bin=$1
    sh "$here/keys_input.sh" | "$bin/print_keys" > "$work/out" 2>&1
    expect_same "$here/expected/print_keys.stdout" "$work/out" "print_keys over the key table ($bin)"
    printf 'line\n' | "$bin/print_keys" > "$work/out" 2>&1
    printf 'line line\nEndOfInput\n' > "$work/want"
    expect_same "$work/want" "$work/out" "print_keys after a line ($bin)"
    { printf 'l\n\033['; sleep 1; printf 'A\342\202'; printf '\254'; } | "$bin/print_keys" > "$work/out" 2>&1
    printf 'line l\nAlt([)\nChar(A)\nChar(\342\202\254)\nEndOfInput\n' > "$work/want"
    expect_same "$work/want" "$work/out" "print_keys over a sequence cut by a pause ($bin)"
    sleep 1 | "$bin/not_terminal" > "$work/out" 2>&1
    printf 'error: standard input is not a terminal\nno size\nno key in time\n' > "$work/want"
    expect_same "$work/want" "$work/out" "not_terminal ($bin)"
}

start_in_terminal() {
    rm -f "$work/in" "$work/pid" "$work/tty" "$work/code" "$work/before" "$work/after" "$work/screen"
    mkfifo "$work/in"
    cat > "$work/inner.sh" <<INNER
stty cols 80 rows 30
tty > tty
stty -a > before
sh -c 'echo \$\$ > pid; exec perl -e "\\\$SIG{INT} = q(DEFAULT); exec @ARGV or die" "\$0"' "$1"
echo \$? > code
stty -a > after
INNER
    (cd "$work" && cat in | in_terminal "sh inner.sh" > screen 2>&1) &
    terminal=$!
    exec 3> "$work/in"
}

wait_for_raw() {
    tries=0
    while [ $tries -lt 100 ]; do
        if [ -s "$work/pid" ] && [ -s "$work/tty" ] && settings_of "$(cat "$work/tty")" > "$work/during" 2> /dev/null && grep -q -- '-icanon' "$work/during"; then
            return 0
        fi
        tries=$((tries + 1))
        sleep 0.1
    done
    fail "$1 never turned raw mode on"
    return 1
}

finish_terminal() {
    tries=0
    while [ ! -f "$work/code" ] && [ $tries -lt 100 ]; do
        tries=$((tries + 1))
        sleep 0.1
    done
    if [ ! -f "$work/code" ] && [ -s "$work/pid" ]; then
        kill -s KILL "$(cat "$work/pid")" 2> /dev/null
    fi
    exec 3>&-
    wait $terminal
    code=$(cat "$work/code" 2> /dev/null || echo none)
    if [ "$code" != "$2" ]; then
        fail "$1 ended with $code, not $2"
        sed 's/^/  /' "$work/screen" | head -n 12
    fi
    if [ ! -s "$work/after" ]; then
        fail "$1 left no settings after"
    else
        without_size_and_pendin < "$work/before" > "$work/before.kept"
        without_size_and_pendin < "$work/after" > "$work/after.kept"
        expect_same "$work/before.kept" "$work/after.kept" "$1 restores the settings"
    fi
}

without_size_and_pendin() {
    sed -E 's/-*pendin//; s/[0-9]+ (rows|columns)|(rows|columns) [0-9]+//g'
}

check_raw_during() {
    for flag in -ignbrk -brkint -parmrk -istrip -inlcr -igncr -icrnl -ixon -isig -icanon -iexten -echo -echonl cs8 -parenb opost; do
        if ! tr ' ;\t' '\n\n\n' < "$work/during" | grep -qx -- "$flag"; then
            fail "$1 during raw mode: no $flag in stty -a"
        fi
    done
    for count in 'min = 1;' 'time = 0;'; do
        if ! grep -q -- "$count" "$work/during"; then
            fail "$1 during raw mode: no $count in stty -a"
        fi
    done
}

ways_out() {
    bin=$1
    for case in "raw_return 0" "raw_return_sandboxed 0" "raw_exit 3" "raw_abort 1" "raw_off 0"; do
        set -- $case
        start_in_terminal "$bin/$1"
        finish_terminal "$1 ($bin)" "$2"
    done
    for case in "INT 130" "TERM 143" "HUP 129"; do
        set -- $case
        start_in_terminal "$bin/raw_wait"
        if wait_for_raw "raw_wait ($bin)"; then
            check_raw_during "raw_wait ($bin)"
            kill -s "$1" "$(cat "$work/pid")"
        else
            kill "$(cat "$work/pid")" 2> /dev/null
        fi
        finish_terminal "raw_wait killed by $1 ($bin)" "$2"
    done
}

typed_keys() {
    bin=$1
    start_in_terminal "$bin/raw_keys"
    if wait_for_raw "raw_keys ($bin)"; then
        printf 'a\033[A\003' >&3
        sleep 0.5
        resize_columns "$(cat "$work/tty")" 100
        sleep 0.5
        printf 'q' >&3
    fi
    finish_terminal "raw_keys ($bin)" 0
    tr -d '\r' < "$work/screen" > "$work/typed"
    printf 'Char(a)\nUp\nCtrl(c)\nResized 100 30\nChar(q)\n' > "$work/want"
    expect_same "$work/want" "$work/typed" "keys typed into the terminal ($bin)"
}

terminal_tools=yes
for tool in script stty perl; do
    if ! command -v $tool > /dev/null 2>&1; then
        terminal_tools=no
        echo "tests/terminal: no $tool on this host, the pseudo-terminal cases are skipped"
    fi
done
for variant in opt no-opt; do
    piped_keys "$work/$variant"
    if [ $terminal_tools = yes ]; then
        ways_out "$work/$variant"
        typed_keys "$work/$variant"
    fi
done

if [ $failures -gt 0 ]; then
    echo "tests/terminal: $failures failed"
    exit 1
fi
echo "tests/terminal: ok"
