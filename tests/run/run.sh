#!/bin/sh
set -u

usage="usage: tests/run/run.sh
Starts \`\$ZONTAN run\` (default bin/zontan) on a program that never ends, SIGKILLs the zontan process and checks
that the program died with it and, on macOS, that the image file run wrote is there while the program runs and
gone after it."
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
case ${1:-} in
    -h|--help) echo "$usage"; exit 0 ;;
esac
work=$(mktemp -d)
program="$work/sleeper.zt"
trap 'pkill -9 -f "^$program" 2>/dev/null; rm -rf "$work"' EXIT
cp "$here/sleeper.zt" "$program"

fail() {
    echo "FAIL tests/run: $1"
    exit 1
}

program_pid() {
    pgrep -f "^$program" | head -n 1
}

wait_until() {
    tries=0
    while ! eval "$1"; do
        tries=$((tries + 1))
        [ $tries -lt 300 ] || return 1
        sleep 0.1
    done
}

$zontan run "$program" > "$work/out" 2>&1 &
runner=$!
wait_until '[ -n "$(program_pid)" ]' || { cat "$work/out"; fail "the program never started"; }
pid=$(program_pid)
image=""
if [ "$(uname -s)" = Darwin ]; then
    image=$(lsof -a -p "$pid" -d txt -Fn 2>/dev/null | sed -n 's/^n//p' | grep '/zontan-' | head -n 1)
    [ -n "$image" ] || fail "no /tmp/zontan- image among the program's mapped files"
    sleep 0.3
    [ -e "$image" ] || fail "the image $image was removed while its program still runs"
fi
kill -9 "$runner"
wait "$runner" 2> /dev/null
wait_until '! kill -0 "$pid" 2> /dev/null' || fail "the program (pid $pid) outlived the killed zontan run (pid $runner)"
if [ -n "$image" ]; then
    wait_until '[ ! -e "$image" ]' || fail "the image $image outlived the program"
fi
echo "PASS tests/run"
