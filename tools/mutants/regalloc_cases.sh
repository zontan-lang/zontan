#!/bin/sh
set -u
mode=$1
work=$2
self="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
zontan="$work/zontan"
natives="$work/tests/native"
results="$work/regalloc_results"
facts="$(dirname "$work").facts.tsv"
mutant=$(basename "$work")
jobs=${ZT_CASE_JOBS:-8}
host=$(uname -s)
DEGRADE_PROGRAMS="regalloc float_pairs step20 nesting_floor stack_parameters"
REJECTION=${ZT_CASE_REJECTION:-regalloc: }
REBUILD_NOTE="note: the optimizer's output failed the safety check"
FIXED_TMP_LOCK=/tmp/zontan-regalloc-cases-fixed-tmp.lock
CASE_SECONDS=${ZT_CASE_SECONDS:-300}

kill_tree() {
    for child in $(pgrep -P "$1"); do kill_tree "$child"; done
    kill -9 "$1" 2> /dev/null
}

limited() {
    { "$@" <&3 3<&- & } 3<&0
    pid=$!
    (
        sleep "$CASE_SECONDS" &
        nap=$!
        trap 'kill "$nap"; exit 0' TERM
        wait "$nap" && kill_tree "$pid"
    ) > /dev/null 2>&1 &
    watchdog=$!
    wait "$pid" 2> /dev/null
    code=$?
    kill "$watchdog" 2> /dev/null
    wait "$watchdog" 2> /dev/null
    return $code
}

expected_text() {
    if [ -f "$1" ]; then cat "$1"; fi
}

native_input() {
    long_line=$(head -c 70000 /dev/zero | tr '\0' x)
    printf 'a\r\nb\n\n%s\nlast\r' "$long_line" > "$work/native.in"
}

native_names() {
    for source in "$natives"/*.zt; do
        name=$(basename "$source" .zt)
        case $host:$name in
            *:signals_storm | Darwin:linux_*) ;;
            *) echo "$name" ;;
        esac
    done
}

take_fixed_tmp_lock() {
    until mkdir "$FIXED_TMP_LOCK" 2> /dev/null; do
        holder=$(cat "$FIXED_TMP_LOCK/pid" 2> /dev/null)
        if [ -n "$holder" ] && ! kill -0 "$holder" 2> /dev/null; then rm -rf "$FIXED_TMP_LOCK"; fi
        sleep 0.1
    done
    echo $$ > "$FIXED_TMP_LOCK/pid"
}

native_cases() {
    native_names | while read -r name; do
        echo "$name opt"
        echo "$name no-opt"
    done
}

run_native() {
    name=$1
    pass=$2
    optimize=""
    if [ "$pass" = no-opt ]; then optimize=--no-opt; fi
    out="$results/$name.$pass"
    args_file="$natives/expected/$name.args"
    if [ -f "$args_file" ]; then
        old_ifs=$IFS
        IFS='
'
        set -f
        set -- $(cat "$args_file")
        set +f
        IFS=$old_ifs
    else
        set -- one "twö" "" "three four"
    fi
    shares_fixed_tmp=false
    if grep -q '"/tmp/' "$natives/$name.zt"; then shares_fixed_tmp=true; fi
    if $shares_fixed_tmp; then
        take_fixed_tmp_lock
    fi
    (cd "$natives" && limited "$zontan" run $optimize "$name.zt" "$@" < "$work/native.in" > "$out.stdout" 2> "$out.stderr")
    code=$?
    if $shares_fixed_tmp; then rm -rf "$FIXED_TMP_LOCK"; fi
    if grep -q "^$REBUILD_NOTE" "$out.stderr"; then
        grep "^$REBUILD_NOTE" "$out.stderr" > "$out.note"
        grep -v "^$REBUILD_NOTE" "$out.stderr" > "$out.rest"
        mv "$out.rest" "$out.stderr"
    fi
    if grep -q "^$REJECTION" "$out.stderr"; then
        echo "rejected $(grep "^$REJECTION" "$out.stderr" | head -n 1)" > "$out.verdict"
        return
    fi
    if grep -q "unreachable: .*$REJECTION" "$out.stderr"; then
        echo "stopped $(grep "unreachable: .*$REJECTION" "$out.stderr" | head -n 1)" > "$out.verdict"
        return
    fi
    expected_text "$natives/expected/$name.stdout" > "$out.want"
    cmp -s "$out.want" "$out.stdout" || { echo "wrong stdout" > "$out.verdict"; return; }
    expected_text "$natives/expected/$name.stderr" > "$out.want"
    cmp -s "$out.want" "$out.stderr" || { echo "wrong stderr" > "$out.verdict"; return; }
    want_code=$(expected_text "$natives/expected/$name.exit")
    [ "${want_code:-0}" = "$code" ] || { echo "wrong exit $code" > "$out.verdict"; return; }
    echo ok > "$out.verdict"
}

build_wasm() {
    name=$1
    out="$results/$name.wasm"
    (cd "$natives" && limited "$zontan" build "$name.zt" --target wasm -o "$out.out" > "$out.stdout" 2> "$out.stderr")
    if grep -q "^$REJECTION" "$out.stderr"; then
        echo "rejected $(grep "^$REJECTION" "$out.stderr" | head -n 1)" > "$out.verdict"
    else
        echo ok > "$out.verdict"
    fi
}

suite_verdict() {
    name=$1
    out="$results/$name"
    shift
    limited "$@" > "$out.stdout" 2> "$out.stderr"
    code=$?
    if grep -q "$REJECTION" "$out.stderr" "$out.stdout"; then
        echo "rejected $(grep -h "$REJECTION" "$out.stderr" "$out.stdout" | head -n 1)" > "$out.verdict"
    elif [ "$code" != 0 ]; then
        echo "wrong exit $code" > "$out.verdict"
    else
        echo ok > "$out.verdict"
    fi
}

self_build() {
    out="$results/self"
    limited "$zontan" build "$work/compiler/zontan.zt" -o "$work/stage2" > "$out.stdout" 2> "$out.stderr"
    code=$?
    if grep -q "$REJECTION" "$out.stderr" "$out.stdout"; then
        echo "rejected $(grep -h "$REJECTION" "$out.stderr" "$out.stdout" | head -n 1)" > "$out.verdict"
        return
    fi
    [ "$code" = 0 ] || { echo "wrong build exit $code" > "$out.verdict"; return; }
    limited "$work/stage2" build "$work/compiler/zontan.zt" -o "$work/stage3" > "$out.stdout" 2> "$out.stderr" || { echo "wrong stage2 build" > "$out.verdict"; return; }
    cmp -s "$work/stage2" "$work/stage3" || { echo "wrong fixed point" > "$out.verdict"; return; }
    echo ok > "$out.verdict"
}

names_with() {
    for verdict in "$results"/*.verdict; do
        if grep -q "^$1" "$verdict"; then basename "$verdict" .verdict; fi
    done | tr '\n' ' '
}

fixed_set() {
    rm -rf "$results"
    mkdir -p "$results"
    native_input
    suite_verdict crypto.opt "$zontan" test std.crypto
    suite_verdict crypto.no-opt "$zontan" test --no-opt std.crypto
    native_cases | xargs -P "$jobs" -n 2 sh "$self" native "$work"
    self_build
    if [ "${ZT_CASE_WASM:-0}" = 1 ]; then
        suite_verdict self.wasm "$zontan" build "$work/compiler/zontan.zt" --target wasm -o "$work/stage2.wasm"
        native_names | xargs -P "$jobs" -n 1 sh "$self" wasm "$work"
    fi
}

fixed_set_strict() {
    export ZONTAN_SAFE_IR=strict
    fixed_set
    rejected=$(names_with rejected)
    wrong=$(names_with wrong)
    first=$(cat "$results"/*.verdict | grep '^rejected' | head -n 1 | cut -c10-)
    printf '%s\trejected: %s\twrong: %s\tfirst: %s\n' "$mutant" "${rejected:-none}" "${wrong:-none}" "${first:-none}" >> "$facts"
    if [ -n "$rejected" ]; then
        echo "rejected in strict mode by $rejected: $first" >&2
        exit 1
    fi
}

outputs_right() {
    wrong=$(names_with wrong)
    if [ -n "$wrong" ]; then
        echo "not rejected, wrong output from $wrong" >&2
        exit 1
    fi
}

degrade_programs() {
    export ZONTAN_SAFE_IR=strict
    export ZONTAN_REGALLOC_DEGRADE=all
    rm -rf "$results"
    mkdir -p "$results"
    native_input
    for name in $DEGRADE_PROGRAMS; do
        for pass in opt no-opt; do run_native "$name" "$pass"; done
    done
    failing=$(for name in $DEGRADE_PROGRAMS; do for pass in opt no-opt; do
        case="$name.$pass"
        grep -qx ok "$results/$case.verdict" || echo "$case: $(cat "$results/$case.verdict") $(head -c 160 "$results/$case.stderr")"
    done; done)
    if [ -n "$failing" ]; then
        echo "regalloc_degrade fails: $failing" | tr '\n' ' ' >&2
        exit 1
    fi
}

user_mode() {
    unset ZONTAN_SAFE_IR
    fixed_set
    failing=$(for verdict in "$results"/*.verdict; do grep -q '^wrong' "$verdict" && echo "$(basename "$verdict" .verdict): $(cat "$verdict")"; done)
    stopped=$(for verdict in "$results"/*.verdict; do grep -qE '^(rejected|stopped)' "$verdict" && basename "$verdict" .verdict; done | tr '\n' ' ')
    rebuilt=$(for note in "$results"/*.note; do [ -f "$note" ] && basename "$note" .note; done | tr '\n' ' ')
    printf '%s\tuser mode: %s\tbuild stopped by a second rejection: %s\trebuilt with the note: %s\n' "$mutant" "${failing:-right output}" "${stopped:-none}" "${rebuilt:-none}" | tr '\n' ' ' >> "$facts"
    echo >> "$facts"
    if [ -n "$failing" ]; then
        echo "validator gap or broken degrade, user mode: $failing" | tr '\n' ' ' >&2
        exit 1
    fi
}

case $mode in
    rejected) fixed_set_strict ;;
    outputs) outputs_right ;;
    degrade) degrade_programs ;;
    user) user_mode ;;
    native) run_native "$3" "$4" ;;
    wasm) build_wasm "$3" ;;
    *) echo "regalloc_cases: unknown mode $mode" >&2; exit 2 ;;
esac
exit 0
