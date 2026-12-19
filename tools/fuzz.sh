#!/bin/sh
set -u
export ZONTAN_SAFE_IR=strict

if [ $# -lt 2 ]; then
    echo "usage: tools/fuzz.sh <seed> <count> [kept-failures-dir]" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
seed=$1
count=$2
kept=${3:-$PWD/fuzz-failures}
limit=${ZONTAN_FUZZ_LIMIT:-10}
oracle=${ZONTAN_FUZZ_ORACLE:-}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

limited() {
    if command -v timeout > /dev/null; then
        timeout "$limit" "$@"
    else
        perl -e 'alarm shift; exec @ARGV' "$limit" "$@"
    fi
}

run_case() {
    limited ${3:-$zontan} run $1 "$case.zt" < "$case.in" > "$work/$2.stdout" 2> "$work/$2.stderr"
    echo $? > "$work/$2.exit"
}

timed_out() {
    code=$(cat "$work/$1.exit")
    [ "$code" = 124 ] || [ "$code" = 142 ] || [ "$code" = 137 ] || [ "$code" = 143 ]
}

same_sides() {
    for stream in stdout stderr exit; do
        cmp -s "$work/$1.$stream" "$work/$2.$stream" || return 1
    done
}

same_everywhere() {
    same_sides opt plain || return 1
    [ ! -f "$work/always.exit" ] || same_sides always plain || return 1
    [ ! -f "$work/trim.exit" ] || same_sides trim plain || return 1
    [ ! -f "$work/guard.exit" ] || same_sides guard plain || return 1
    [ -z "$oracle" ] || same_sides opt oracle || return 1
    [ "$wasm_side" = 0 ] || same_sides opt wasm
}

engine_runs_wasm() {
    mkdir -p "$work/probe"
    printf 'module probe\n\nimport std.io (print)\n\nfn main() -> Result[Unit, Str] uses io {\n    print("engine")\n    Ok(())\n}\n' > "$work/probe/probe.zt"
    $zontan build "$work/probe/probe.zt" --target wasm -o "$work/probe/probe.wasm" > /dev/null 2>&1 &&
        [ "$($zontan run "$work/probe/probe.wasm" 2> /dev/null)" = engine ]
}

run_wasm_side() {
    wasm_side=0
    [ "$wasm" = 1 ] || return 0
    if ! $zontan build "$case.zt" --target wasm -o "$work/case.wasm" > "$work/wasm.build" 2>&1; then
        if grep -q "wasm backend does not support" "$work/wasm.build"; then
            tally wasm_unsupported
            return 0
        fi
        cp "$work/wasm.build" "$work/wasm.stderr"
        : > "$work/wasm.stdout"
        echo build > "$work/wasm.exit"
        wasm_side=1
        return 0
    fi
    limited $zontan run "$work/case.wasm" < "$case.in" > "$work/wasm.stdout" 2> "$work/wasm.stderr"
    echo $? > "$work/wasm.exit"
    wasm_side=1
}

run_guard_side() {
    run_case --guard-heap guard
    if grep -q "guard heap full" "$work/guard.stderr"; then
        rm -f "$work/guard.exit"
        tally guard_full
    fi
}

keep() {
    mkdir -p "$kept"
    cp "$case.zt" "$case.in" "$kept/"
    sides="opt plain $([ -f "$work/always.exit" ] && echo always) $([ -f "$work/trim.exit" ] && echo trim) $([ -f "$work/guard.exit" ] && echo guard) ${oracle:+oracle}"
    [ "$wasm_side" = 0 ] || sides="$sides wasm"
    for side in $sides; do
        for stream in stdout stderr exit; do cp "$work/$side.$stream" "$kept/$(basename "$case").$side.$stream"; done
    done
}

tally() {
    echo "$1" >> "$work/tally"
}

verdict_of_case() {
    if ! $zontan check "$case.zt" > "$work/check" 2>&1; then
        tally invalid
        echo "invalid: $case.zt: $(head -1 "$work/check")"
        mkdir -p "$kept" && cp "$case.zt" "$case.in" "$kept/"
        return 0
    fi
    run_case "" opt
    run_case --no-opt plain
    rm -f "$work/always.exit"
    if grep -qE '\.(map|filter|sum|sort|sort_by)\(' "$case.zt"; then run_case --parallel-always always; fi
    rm -f "$work/trim.exit"
    if grep -q 'sleep_millis(' "$case.zt"; then run_case --trim-always trim; fi
    run_guard_side
    if [ -n "$oracle" ]; then
        for stream in stdout stderr exit; do cp "$shared/$(basename "$case").oracle.$stream" "$work/oracle.$stream"; done
    fi
    if grep -q "backend does not support" "$work/opt.stderr" "$work/plain.stderr"; then
        tally unsupported
        echo "unsupported: $(head -1 "$work/opt.stderr" "$work/plain.stderr" | grep support | head -1)"
        return 0
    fi
    run_wasm_side
    if timed_out opt || timed_out plain || { [ -f "$work/always.exit" ] && timed_out always; } || { [ -f "$work/trim.exit" ] && timed_out trim; } || { [ -f "$work/guard.exit" ] && timed_out guard; } || { [ -n "$oracle" ] && timed_out oracle; } || { [ "$wasm_side" = 1 ] && timed_out wasm; }; then
        tally runaway
        return 0
    fi
    tally compared
    [ "$wasm_side" = 0 ] || tally wasm_compared
    if [ "$(cat "$work/plain.exit")" != 0 ]; then tally aborted; fi
    if ! same_everywhere; then
        tally mismatched
        keep
        echo "MISMATCH $(basename "$case") kept in $kept"
    fi
}

if [ -n "${ZONTAN_FUZZ_ONE_CASE:-}" ]; then
    trap - EXIT
    rmdir "$work"
    case=$ZONTAN_FUZZ_ONE_CASE
    shared=$ZONTAN_FUZZ_SHARED
    wasm=$ZONTAN_FUZZ_WASM
    name=$(basename "$case")
    work=$shared/run/$name
    mkdir -p "$work"
    wasm_side=0
    verdict_of_case > "$shared/result/$name.msg"
    exit 0
fi

wasm=${ZONTAN_FUZZ_WASM:-}
if [ -z "$wasm" ]; then
    wasm=0
    if [ "$seed" = 1 ] && engine_runs_wasm; then wasm=1; fi
fi
wasm_mode=""
[ "$wasm" = 0 ] || wasm_mode=wasm
$zontan run "$root/tools/fuzz.zt" "$seed" "$count" "$work" $wasm_mode || exit 2
if [ -n "$oracle" ]; then
    cat > "$work/oracle_one.sh" <<'INNER'
c=$1
n=$(basename "$c")
perl -e 'alarm shift; exec @ARGV' "$limit" "$oracle" run "$c.zt" < "$c.in" > "$work/$n.oracle.stdout" 2> "$work/$n.oracle.stderr"
echo $? > "$work/$n.oracle.exit"
INNER
    export oracle limit work
    ls "$work"/*.zt | sed 's/\.zt$//' | xargs -P "${ZONTAN_FUZZ_JOBS:-4}" -n 1 sh "$work/oracle_one.sh"
fi
mkdir -p "$work/result" "$work/run"
export ZONTAN_FUZZ_SHARED=$work ZONTAN_FUZZ_WASM=$wasm ZONTAN_FUZZ_LIMIT=$limit ZONTAN_FUZZ_ORACLE=$oracle
export ZONTAN=$zontan
ls "$work"/*.zt | sed 's/\.zt$//' | xargs -P "${ZONTAN_FUZZ_JOBS:-4}" -I{} env ZONTAN_FUZZ_ONE_CASE={} sh "$0" "$seed" "$count" "$kept"
cat "$work"/result/*.msg
tally_total() {
    cat "$work"/run/*/tally 2> /dev/null | grep -cx "$1"
}
invalid=$(tally_total invalid)
unsupported=$(tally_total unsupported)
runaway=$(tally_total runaway)
aborted=$(tally_total aborted)
compared=$(tally_total compared)
mismatched=$(tally_total mismatched)
guard_full=$(tally_total guard_full)
wasm_unsupported=$(tally_total wasm_unsupported)
wasm_compared=$(tally_total wasm_compared)

keys_differs() {
    mkdir -p "$kept"
    cp "$keys"/keys_* "$kept/" 2> /dev/null
    mismatched=$((mismatched + 1))
    echo "MISMATCH keys seed $seed: $1, inputs and outputs kept in $kept"
}

keys_side() {
    limited "$keys/$1" < "$2" > "$2.$1" 2>&1
    echo "exit $?" >> "$2.$1"
}

keys_pass() {
    keys=$work/keys
    mkdir -p "$keys"
    if ! $zontan run "$root/tools/keys/generate.zt" "$seed" "${ZONTAN_FUZZ_KEYS_CASES:-10}" "$keys" > "$keys/build.log" 2>&1 ||
        ! $zontan build "$root/tools/keys/print_keys.zt" -o "$keys/opt" >> "$keys/build.log" 2>&1 ||
        ! $zontan build "$root/tools/keys/print_keys.zt" --no-opt -o "$keys/plain" >> "$keys/build.log" 2>&1 ||
        ! $zontan build "$root/tools/keys/print_keys.zt" --guard-heap -o "$keys/guard" >> "$keys/build.log" 2>&1; then
        keys_differs "build failed: $(tail -n 1 "$keys/build.log")"
        return
    fi
    keys_sides="plain guard"
    if command -v cc > /dev/null && cc -O2 -o "$keys/oracle" "$root/tools/keys/decode.c" >> "$keys/build.log" 2>&1; then
        keys_sides="$keys_sides oracle"
    fi
    keys_guard_full=0
    for input in "$keys"/keys_*.in; do
        keys_side opt "$input"
        for side in $keys_sides; do
            keys_side $side "$input"
            if [ $side = guard ] && grep -q "guard heap full" "$input.guard"; then
                keys_guard_full=$((keys_guard_full + 1))
            elif ! cmp -s "$input.opt" "$input.$side"; then
                keys_differs "$(basename "$input") opt and $side differ"
                return
            fi
        done
    done
    echo "keys: $(ls "$keys"/keys_*.in | wc -l | tr -d ' ') inputs, opt == $keys_sides ($keys_guard_full guard heap full)"
}

keys_pass

fileat_differs() {
    mkdir -p "$kept"
    cp "$fileat"/fileat_* "$kept/" 2> /dev/null
    mismatched=$((mismatched + 1))
    echo "MISMATCH fileat seed $seed: $1, operations and outputs kept in $kept"
}

fileat_side() {
    limited "$fileat/$1" "$2" "$2.$1.data" > "$2.$1" 2>&1
    echo "exit $?" >> "$2.$1"
    rm -f "$2.$1.data"
}

fileat_pass() {
    fileat=$work/fileat
    mkdir -p "$fileat"
    if ! $zontan run "$root/tools/fileat/generate.zt" "$seed" "${ZONTAN_FUZZ_FILEAT_CASES:-10}" "$fileat" > "$fileat/build.log" 2>&1 ||
        ! $zontan build "$root/tools/fileat/replay.zt" -o "$fileat/opt" >> "$fileat/build.log" 2>&1 ||
        ! $zontan build "$root/tools/fileat/replay.zt" --no-opt -o "$fileat/plain" >> "$fileat/build.log" 2>&1 ||
        ! $zontan build "$root/tools/fileat/replay.zt" --guard-heap -o "$fileat/guard" >> "$fileat/build.log" 2>&1; then
        fileat_differs "build failed: $(tail -n 1 "$fileat/build.log")"
        return
    fi
    fileat_sides="plain guard"
    if command -v cc > /dev/null && cc -O2 -o "$fileat/oracle" "$root/tools/fileat/replay.c" >> "$fileat/build.log" 2>&1; then
        fileat_sides="$fileat_sides oracle"
    fi
    fileat_guard_full=0
    for ops in "$fileat"/fileat_*.ops; do
        fileat_side opt "$ops"
        if [ "$(tail -n 1 "$ops.opt")" != "exit 0" ]; then
            fileat_differs "$(basename "$ops") failed: $(tail -n 2 "$ops.opt" | head -n 1)"
            return
        fi
        for side in $fileat_sides; do
            fileat_side $side "$ops"
            if [ $side = guard ] && grep -q "guard heap full" "$ops.guard"; then
                fileat_guard_full=$((fileat_guard_full + 1))
            elif ! cmp -s "$ops.opt" "$ops.$side"; then
                fileat_differs "$(basename "$ops") opt and $side differ"
                return
            fi
        done
    done
    echo "fileat: $(ls "$fileat"/fileat_*.ops | wc -l | tr -d ' ') operation files, opt == model == $fileat_sides ($fileat_guard_full guard heap full)"
}

fileat_pass
tls_side() {
    side=$1
    shift
    limited "$@" > "$work/tls.$side.raw" 2>&1
    echo "exit $?" > "$work/tls.$side"
    grep -E "^tls fuzz |^[0-9]+ passed, [0-9]+ failed" "$work/tls.$side.raw" >> "$work/tls.$side"
}

tls_differs() {
    mkdir -p "$kept"
    for side in opt plain ${oracle:+oracle}; do cp "$work/tls.$side.raw" "$kept/tls.$module.$seed.$side.out"; done
    mismatched=$((mismatched + 1))
    echo "MISMATCH $module seed $seed: $1, outputs kept in $kept"
}

export ZONTAN_TLS_FUZZ="$seed,${ZONTAN_FUZZ_TLS_CASES:-50}"
limit=${ZONTAN_FUZZ_TLS_LIMIT:-300}
for module in std.tls_cipher std.tls_x25519 std.tls_rsa; do
    if $zontan build $module --test -o "$work/tls_opt" > "$work/tls.build" 2>&1 &&
        $zontan build $module --test --no-opt -o "$work/tls_plain" >> "$work/tls.build" 2>&1; then
        tls_side opt "$work/tls_opt" $module
        tls_side plain "$work/tls_plain" $module
        [ -z "$oracle" ] || tls_side oracle "$oracle" test $module
        if [ "$(head -n 1 "$work/tls.opt")" != "exit 0" ]; then
            tls_differs "$module failed"
        elif ! cmp -s "$work/tls.opt" "$work/tls.plain" || { [ -n "$oracle" ] && ! cmp -s "$work/tls.opt" "$work/tls.oracle"; }; then
            tls_differs "outputs differ"
        else
            echo "tls: $(grep "^tls fuzz" "$work/tls.opt")"
        fi
    else
        tls_differs "build failed: $(tail -n 1 "$work/tls.build")"
    fi
done
notes=""
[ "$guard_full" = 0 ] || notes=", $guard_full guard heap full (normal heap only)"
[ "$wasm" = 0 ] || notes="$notes, wasm engine $wasm_compared compared ($wasm_unsupported unsupported)"
echo "fuzz seed $seed: $count generated, $invalid invalid, $unsupported unsupported, $compared compared ($aborted aborted, $runaway runaway), $mismatched mismatched$notes"
[ $((invalid + mismatched)) = 0 ] && [ $((compared * 2)) -ge $((count - unsupported)) ]
