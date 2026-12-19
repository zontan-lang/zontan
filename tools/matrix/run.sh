#!/bin/sh
set -u
export ZONTAN_SAFE_IR=strict

if [ $# -lt 2 ]; then
    echo "usage: tools/matrix/run.sh <zontan> <dir> [<case>]" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/../.." && pwd)
zontan=$1
dir=$2
limit=${ZT_MATRIX_LIMIT:-20}
x64=${ZT_MATRIX_X64:-}
export ZONTAN=$zontan

limited() {
    if command -v timeout > /dev/null; then
        timeout "$limit" "$@"
    else
        perl -e 'alarm shift; exec @ARGV' "$limit" "$@"
    fi
}

tally() {
    echo "$1" >> "$work/tally"
}

finish_leg() {
    code=$1
    leg=$2
    cat "$work/$leg.stdout" > "$work/$leg.seen"
    echo "exit $code" >> "$work/$leg.seen"
}

run_leg() {
    leg=$1
    shift
    limited "$@" < "$case.in" > "$work/$leg.stdout" 2> "$work/$leg.stderr"
    finish_leg $? $leg
}

wasm_leg() {
    if ! limited $zontan build "$case.zt" --target wasm -o "$work/case.wasm" > "$work/wasm.build" 2>&1; then
        if grep -q "wasm backend does not support" "$work/wasm.build"; then
            tally "skip wasm: $(grep -o "wasm backend does not support.*" "$work/wasm.build" | head -1)"
            return 1
        fi
        cp "$work/wasm.build" "$work/wasm.stderr"
        : > "$work/wasm.stdout"
        finish_leg build wasm
        return 0
    fi
    run_leg wasm $zontan run "$work/case.wasm"
}

legs_of_case() {
    run_leg opt $zontan run "$case.zt"
    run_leg plain $zontan run --no-opt "$case.zt"
    run_leg guard $zontan run --guard-heap "$case.zt"
    legs="opt plain guard"
    if grep -q "guard heap full" "$work/guard.stderr"; then
        tally "skip guard: guard heap full"
        legs="opt plain"
    fi
    if [ "${ZT_MATRIX_WASM:-1}" = 0 ]; then
        tally "skip wasm: the wasm engine does not run on this host"
    elif [ "$(cat "$case.wasm")" = yes ]; then
        if wasm_leg; then legs="$legs wasm"; fi
    else
        tally "skip wasm: not in the wasm subset (generator)"
    fi
    if [ -n "$x64" ]; then
        run_leg x64 $x64 run "$case.zt"
        legs="$legs x64"
    fi
}

compare_legs() {
    bad=""
    for leg in $legs; do
        tally compared
        if ! cmp -s "$work/$leg.seen" "$case.expected"; then
            bad="$bad $leg:output"
        elif [ $leg != opt ] && ! cmp -s "$work/$leg.stderr" "$work/opt.stderr"; then
            bad="$bad $leg:stderr"
        fi
    done
    [ -z "$bad" ] && return 0
    tally mismatched
    mkdir -p "$dir/failed/$name"
    cp "$case".* "$dir/failed/$name/"
    for leg in $legs; do cp "$work/$leg".* "$dir/failed/$name/"; done
    echo "MISMATCH $name:$bad (kept in $dir/failed/$name)"
}

reach_count() {
    $zontan ir "$1" --passes 30 2> /dev/null | sed -E "s/^ *(v[0-9]+(, v[0-9]+)* = )?//" | grep -cE "^($(cat "$2"))"
}

measure_reach() {
    base=$(cat "$case.base")
    mine=$(reach_count "$case.zt" "$case.reach")
    theirs=$(reach_count "$dir/$base.zt" "$case.reach")
    if [ "$mine" -gt "$theirs" ]; then
        tally reached
        echo "$name" > "$work/reached"
    else
        tally unreached
        echo "UNREACHED $name: $mine matches of /$(cat "$case.reach")/, baseline $theirs"
    fi
}

one_case() {
    name=$1
    case=$dir/$name
    work=$dir/run/$name
    rm -rf "$work"
    mkdir -p "$work"
    legs_of_case
    compare_legs
    measure_reach
}

if [ $# -ge 3 ]; then
    one_case "$3" > "$dir/run/$3.msg" 2>&1
    exit 0
fi

start=$(date +%s)
if ! mkdir "$dir"; then
    echo "run.sh: $dir must not exist yet" >&2
    exit 2
fi
mkdir "$dir/run"
$zontan run "$root/tools/matrix/generate.zt" "$dir" || exit 2
engine_runs_wasm() {
    $zontan build "$dir/baseline__plain.zt" --target wasm -o "$dir/run/probe.wasm" > /dev/null 2>&1 &&
        $zontan run "$dir/run/probe.wasm" < "$dir/baseline__plain.in" > /dev/null 2>&1
}
ZT_MATRIX_WASM=1
engine_runs_wasm || ZT_MATRIX_WASM=0
export ZT_MATRIX_LIMIT=$limit ZT_MATRIX_X64=$x64 ZT_MATRIX_WASM
ls "$dir" | sed -n 's/\.zt$//p' | grep -v '^baseline__' |
    xargs -P "${ZT_JOBS:-4}" -n 1 sh "$0" "$zontan" "$dir"
cat "$dir"/run/*.msg
total() {
    cat "$dir"/run/*/tally 2> /dev/null | grep -cx "$1"
}
cases=$(ls "$dir"/run/*.msg | wc -l | tr -d ' ')
mismatched=$(total mismatched)
unreached=$(total unreached)
ops=$(cat "$dir"/run/*/reached 2> /dev/null | sed 's/__.*//' | sort -u | wc -l | tr -d ' ')
echo "skips:"
cat "$dir"/run/*/tally 2> /dev/null | grep '^skip ' | sort | uniq -c
echo "op matrix: $cases cases, $(total compared) legs compared, $mismatched mismatched, $(total reached) reached ($ops ops), $unreached unreached, $(( $(date +%s) - start )) s"
[ "$mismatched" = 0 ] && [ "$unreached" = 0 ]
