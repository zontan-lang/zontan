#!/bin/sh
set -u
zontan=${1:?usage: run.sh <zontan>}
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0
PORT_SLACK=8
BAND_KEYS="bfD0 bfE0 bfF0"
ABSENT_KEY=zzzz

limited() {
    perl -e 'alarm shift; exec @ARGV' 60 "$@"
}

fail() {
    echo "FAIL $1"
    failures=$((failures + 1))
}

(cd "$here/../capabilities" && "$zontan" build smc_keys.zt -o "$work/plain") || { echo "FAIL build smc_keys.zt"; exit 1; }
(cd "$here/../capabilities" && "$zontan" build --sandbox --allow-smc=bfD0,bfE0,bfF0,$ABSENT_KEY smc_keys.zt -o "$work/sandboxed") || { echo "FAIL build smc_keys.zt sandboxed"; exit 1; }
(cd "$here" && "$zontan" build smc_stop.zt -o "$work/smc_stop") || { echo "FAIL build smc_stop.zt"; exit 1; }

expected_size() {
    case $1 in
        bfF0) echo 1 ;;
        *) echo 4 ;;
    esac
}

reads() {
    name=$1
    limited "$work/$name" $BAND_KEYS $ABSENT_KEY > "$work/$name.out" 2> "$work/$name.err" || { fail "$name reads: exit $?"; cat "$work/$name.err"; return; }
    if grep -q ': SmcUnavailable$' "$work/$name.out"; then
        echo "SKIP $name reads: no AppleSMC service on this machine"
        return
    fi
    for key in $BAND_KEYS; do
        size=$(expected_size $key)
        if grep -qx "$key: $size bytes" "$work/$name.out"; then
            echo "PASS $name read $key: $size bytes"
        elif grep -qx "$key: NoSuchKey" "$work/$name.out"; then
            echo "SKIP $name read $key: this Mac has no such key"
        else
            fail "$name read $key: $(grep "^$key:" "$work/$name.out")"
        fi
    done
    if grep -qx "$ABSENT_KEY: NoSuchKey" "$work/$name.out"; then
        echo "PASS $name read $ABSENT_KEY: NoSuchKey"
    else
        fail "$name read $ABSENT_KEY: $(grep "^$ABSENT_KEY:" "$work/$name.out")"
    fi
    if [ -s "$work/$name.err" ]; then fail "$name reads wrote to stderr: $(cat "$work/$name.err")"; fi
}

reads plain
reads sandboxed

ports_of() {
    top -l 1 -pid "$1" -stats ports | tail -1 | tr -dc '0-9'
}

sample_when() {
    tries=0
    while [ $tries -lt 400 ]; do
        if grep -qx "sample $1" "$work/stop.err" 2>/dev/null; then
            ports_of "$2"
            return
        fi
        tries=$((tries + 1))
        perl -e 'select undef, undef, undef, 0.05'
    done
    echo none
}

perl -e 'alarm shift; exec @ARGV' 60 "$work/smc_stop" > "$work/stop.out" 2> "$work/stop.err" &
stopper=$!
warm=$(sample_when warm $stopper)
stopped=$(sample_when stopped $stopper)
wait $stopper
code=$?
if grep -q '^skip' "$work/stop.out"; then
    echo "SKIP stop: $(cat "$work/stop.out")"
elif [ $code != 0 ]; then
    fail "stop: exit $code (60 s limit: a stopped read may hang); stdout: $(cat "$work/stop.out")"
elif [ "$warm" = none ] || [ "$stopped" = none ] || [ -z "$warm" ] || [ -z "$stopped" ]; then
    fail "stop: no port sample (warm '$warm', stopped '$stopped')"
elif [ "$stopped" -gt $((warm + PORT_SLACK)) ]; then
    fail "stop: Mach ports grew from $warm to $stopped over 300 stopped reads"
elif ! grep -qx 'read after 350 stops: 4 bytes' "$work/stop.out"; then
    fail "stop: $(cat "$work/stop.out")"
else
    echo "PASS stop: 350 tasks stopped in read_smc_key, Mach ports $warm -> $stopped, a later read answers"
fi

kernel_layer() {
    if ! cc -o "$work/open_probe" "$here/open_probe.c" -framework IOKit 2> "$work/cc.err"; then
        echo "SKIP kernel layer: no C compiler ($(head -1 "$work/cc.err"))"
        return
    fi
    base='(version 1)
(deny default)
(allow process-exec*)
(allow file-read*)
(allow file-map-executable)
(allow mach-lookup)
(allow sysctl-read)
(allow file-write* (literal "/dev/null"))'
    rule='(allow iokit-open-user-client (iokit-user-client-class "AppleSMCClient"))'
    without=$(sandbox-exec -p "$base" "$work/open_probe" 2>&1)
    with=$(sandbox-exec -p "$base
$rule" "$work/open_probe" 2>&1)
    if [ "$without" = no-service ]; then
        echo "SKIP kernel layer: no AppleSMC service on this machine"
    elif [ "$without" != "open 0x0" ] && [ "$with" = "open 0x0" ]; then
        echo "PASS kernel layer: without the rule $without, with it $with"
    else
        fail "kernel layer: without the rule '$without', with it '$with'"
    fi
}

kernel_layer
[ $failures = 0 ]
