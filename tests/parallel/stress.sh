#!/bin/sh
# Usage: stress.sh build <zontan> <target> <dir>   build every tests/parallel program three ways into <dir>
#        stress.sh run <dir> <runs>                 run the optimized and --parallel-always builds <runs> times each
#                                                   and compare stdout, stderr and exit with the --no-opt build
# The run step needs only sh and the binaries, so it works inside a container of the target.
# STRESS_TIMEOUT (seconds, default 120) limits each run; STRESS_FAST=1 stops at the first difference.
set -u
limit=${STRESS_TIMEOUT:-120}

limited() {
    if command -v timeout > /dev/null; then
        timeout "$limit" "$@"
    else
        perl -e 'alarm shift; exec @ARGV' "$limit" "$@"
    fi
}

build() {
    zontan=$1
    target=$2
    dir=$3
    here=$(cd "$(dirname "$0")" && pwd)
    mkdir -p "$dir"
    cp "$0" "$dir/stress.sh"
    for file in "$here"/*.zt; do
        name=$(basename "$file" .zt)
        (cd "$here" && $zontan build "$name.zt" --target "$target" -o "$dir/$name.opt" &&
            $zontan build "$name.zt" --target "$target" --parallel-always -o "$dir/$name.always" &&
            $zontan build "$name.zt" --target "$target" --no-opt -o "$dir/$name.plain") || exit 1
    done
}

outcome() {
    limited "$@" > "$work/stdout" 2> "$work/stderr" < /dev/null
    echo $? > "$work/exit"
    cat "$work/stdout" "$work/stderr" "$work/exit"
}

thread_count_holds() {
    dir=$1
    one=$(ZONTAN_CPUS=1 limited "$dir/threads.opt" count | tail -n 1)
    four=$(ZONTAN_CPUS=4 limited "$dir/threads.opt" count | tail -n 1)
    case $one in *" threads=1") ;; *) echo "FAIL threads: ZONTAN_CPUS=1 gave '$one'"; return 1 ;; esac
    case $four in *" threads=1") echo "FAIL threads: ZONTAN_CPUS=4 started no worker: '$four'"; return 1 ;; esac
    busy=$( (sleep 2) | ZONTAN_CPUS=2 limited "$dir/threads.opt" busy count | tail -n 1)
    case $busy in *" threads=2") ;; *) echo "FAIL threads: a running task did not make the site decline: '$busy'"; return 1 ;; esac
    inside=$(ZONTAN_CPUS=2 limited "$dir/threads.opt" inside count < /dev/null | tail -n 1)
    case $inside in *" threads=2") ;; *) echo "FAIL threads: a thread in wait still counted as running: '$inside'"; return 1 ;; esac
    after=$(ZONTAN_CPUS=2 limited "$dir/threads.opt" after count < /dev/null | tail -n 1)
    case $after in *" threads=2") ;; *) echo "FAIL threads: an ended task still counted as running: '$after'"; return 1 ;; esac
    return 0
}

darwin_threads() {
    dir=$1
    cpus=$2
    shift 2
    rm -f "$work/hold"
    mkfifo "$work/hold"
    ZONTAN_CPUS=$cpus "$dir/threads.opt" "$@" < "$work/hold" > /dev/null &
    pid=$!
    exec 3> "$work/hold"
    sleep 1
    ps -M -p "$pid" | tail -n +2 | wc -l | tr -d ' '
    exec 3>&-
    wait "$pid"
}

darwin_thread_count_holds() {
    one=$(darwin_threads "$1" 1 hold)
    four=$(darwin_threads "$1" 4 hold)
    [ "$one" = 1 ] || { echo "FAIL threads: ZONTAN_CPUS=1 gave $one threads"; return 1; }
    [ "$four" = 4 ] || { echo "FAIL threads: ZONTAN_CPUS=4 gave $four threads"; return 1; }
    busy=$(darwin_threads "$1" 2 busy)
    [ "$busy" = 2 ] || { echo "FAIL threads: a running task did not make the site decline: $busy threads"; return 1; }
    inside=$(darwin_threads "$1" 2 hold inside)
    [ "$inside" = 2 ] || { echo "FAIL threads: a thread in wait still counted as running: $inside threads"; return 1; }
    after=$(darwin_threads "$1" 2 hold after)
    [ "$after" = 2 ] || { echo "FAIL threads: an ended task still counted as running: $after threads"; return 1; }
    return 0
}

peak_kb() {
    if [ "$(uname -s)" = Darwin ]; then
        /usr/bin/time -l perl -e 'alarm shift; exec @ARGV' "$limit" "$@" > /dev/null 2> "$work/time" || return 1
        awk '/maximum resident/ { print int($1 / 1024) }' "$work/time"
    else
        /usr/bin/time -f %M timeout "$limit" "$@" > /dev/null 2> "$work/time" || return 1
        tail -n 1 "$work/time"
    fi
}

memory_holds() {
    dir=$1
    if [ ! -x /usr/bin/time ]; then
        echo "level_b_rounds memory: not checked, no /usr/bin/time"
        return 0
    fi
    for rounds in 100 1000; do
        if ! ZONTAN_CPUS=4 peak_kb "$dir/level_b_rounds.always" "$rounds" > "$work/peak_$rounds"; then
            echo "FAIL level_b_rounds memory: the $rounds-round run failed or ran past $limit s"
            return 1
        fi
    done
    small=$(cat "$work/peak_100")
    large=$(cat "$work/peak_1000")
    if [ "$large" -gt $((small + ${STRESS_MEMORY_SLACK_KB:-8192})) ]; then
        echo "FAIL level_b_rounds memory: peak ${small} KB at 100 rounds, ${large} KB at 1000"
        return 1
    fi
    echo "level_b_rounds memory: ${small} KB at 100 rounds, ${large} KB at 1000"
    return 0
}

run() {
    dir=$1
    runs=$2
    work=$(mktemp -d)
    failures=0
    for plain in "$dir"/*.plain; do
        name=$(basename "$plain" .plain)
        outcome "$plain" > "$work/want"
        bad=0
        i=0
        while [ "$i" -lt "$runs" ]; do
            for mode in opt always; do
                outcome "$dir/$name.$mode" > "$work/got"
                if ! cmp -s "$work/want" "$work/got"; then
                    bad=$((bad + 1))
                    if [ "$bad" -le 2 ]; then
                        echo "FAIL $name.$mode run $i:"
                        diff "$work/want" "$work/got" | head -n 8
                    fi
                    if [ "${STRESS_FAST:-0}" = 1 ]; then
                        rm -rf "$work"
                        exit 1
                    fi
                fi
            done
            i=$((i + 1))
        done
        echo "$name: $bad of $((2 * runs)) runs differ"
        failures=$((failures + bad))
    done
    if [ -f "$dir/threads.opt" ] && [ "$(uname -s)" = Linux ]; then
        thread_count_holds "$dir" || failures=$((failures + 1))
    fi
    if [ -f "$dir/threads.opt" ] && [ "$(uname -s)" = Darwin ]; then
        darwin_thread_count_holds "$dir" || failures=$((failures + 1))
    fi
    if [ -f "$dir/level_b_rounds.always" ]; then
        memory_holds "$dir" || failures=$((failures + 1))
    fi
    rm -rf "$work"
    [ "$failures" = 0 ]
}

case ${1:-} in
    build) shift; build "$@" ;;
    run) shift; run "$@" ;;
    *) echo "usage: stress.sh build <zontan> <target> <dir> | run <dir> <runs>" >&2; exit 2 ;;
esac
