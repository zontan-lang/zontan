#!/bin/sh
set -u
mode=$1
zontan=$2
reference=$3
repo=$4
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
failed=0

witness_forms() {
    cd "$repo/tests/native" || exit 1
    "$zontan" ir --witness witness_forms.zt > "$out/ir" 2> "$out/stderr" || { echo "witness_forms: zontan ir failed: $(head -c 200 "$out/stderr")" >&2; exit 1; }
    "$zontan" ir --witness witness_forms.zt --parallel-always >> "$out/ir" 2> "$out/stderr" || { echo "witness_forms: zontan ir --parallel-always failed: $(head -c 200 "$out/stderr")" >&2; exit 1; }
    awk '/^fn / { name = $3; sub(/\(.*/, "", name); show = name ~ /^(ordered_pair|covered_access|below_with_offset|three_items|known_through_call|doubled|evens|three_mapped|thirds_of_four|squares|map_each|filter_each|range_map)$/ } show' "$out/ir" > "$out/forms"
    cmp -s expected/witness_forms_ir.stdout "$out/forms" || { echo "witness_forms: output differs" >&2; exit 1; }
}

native_aborts() {
    cd "$repo/tests/native" || exit 1
    for source in abort_*.zt; do
        name=${source%.zt}
        "$zontan" run "$source" one "twö" "" "three four" < /dev/null > "$out/stdout" 2> "$out/stderr"
        code=$?
        want=0
        [ -f "expected/$name.exit" ] && want=$(cat "expected/$name.exit")
        [ "$code" = "$want" ] || { echo "$name: exit $code, want $want" >&2; failed=1; }
        if [ -f "expected/$name.stdout" ]; then cmp -s "expected/$name.stdout" "$out/stdout"; else [ ! -s "$out/stdout" ]; fi || { echo "$name: stdout differs" >&2; failed=1; }
        if [ -f "expected/$name.stderr" ]; then cmp -s "expected/$name.stderr" "$out/stderr"; else [ ! -s "$out/stderr" ]; fi || { echo "$name: stderr differs: $(head -c 200 "$out/stderr")" >&2; failed=1; }
    done
}

same_build() {
    label=$1
    shift
    "$zontan" build "$@" -o "$out/mutated" > "$out/build" 2>&1 || { echo "$label: mutated build failed: $(head -c 200 "$out/build")" >&2; failed=1; return; }
    "$reference" build "$@" -o "$out/reference" > "$out/build" 2>&1 || { echo "$label: reference build failed" >&2; failed=1; return; }
    cmp -s "$out/mutated" "$out/reference" || { echo "$label: bytes differ" >&2; failed=1; }
}

self_bytes() {
    cd "$repo/compiler" || exit 1
    same_build "self native" zontan.zt
    same_build "self wasm" zontan.zt --target wasm
    cd "$repo/tests/native" || exit 1
    for source in order_step_forward.zt bytes_set.zt bytes_values.zt; do
        same_build "$source native" "$source"
    done
    for source in abort_*.zt witness_forms.zt; do
        same_build "$source wasm" "$source" --target wasm
    done
}

case $mode in
    forms) witness_forms ;;
    aborts) native_aborts ;;
    bytes) self_bytes ;;
    *) echo "decide_cases: unknown mode $mode" >&2; exit 2 ;;
esac
exit $failed
