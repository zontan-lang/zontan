#!/bin/sh
set -u
root=$(cd "$(dirname "$0")/.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
slack_kb=${ZONTAN_BOUND_SLACK_KB:-2048}
fuzz_seed=${ZONTAN_BOUND_FUZZ_SEED:-1}
fuzz_count=${ZONTAN_BOUND_FUZZ_COUNT:-100}
time_limit=${ZONTAN_BOUND_TIME_LIMIT:-60}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

long_line=$(head -c 70000 /dev/zero | tr '\0' x)
printf 'a\r\nb\n\n%s\nlast\r' "$long_line" > "$work/native.in"
: > "$work/empty.in"

limited() {
    if command -v timeout > /dev/null; then
        timeout "$time_limit" "$@"
    else
        perl -e 'alarm shift; exec @ARGV' "$time_limit" "$@"
    fi
}

timed_run() {
    input=$1
    shift
    if [ "$(uname)" = Darwin ]; then
        limited /usr/bin/time -l "$work/bin" "$@" < "$input" > /dev/null 2> "$work/stderr"
    else
        limited /usr/bin/time -f 'peak_kb %M' "$work/bin" "$@" < "$input" > /dev/null 2> "$work/stderr"
    fi
}

peak_kb() {
    if [ "$(uname)" = Darwin ]; then
        awk '/maximum resident/ { print int($1 / 1024) }' "$work/stderr"
    else
        awk '/^peak_kb / { print $2 }' "$work/stderr"
    fi
}

high_mark_kb() {
    sed -n 's/^zontan: charged high mark \([0-9]*\),.*/\1/p' "$work/stderr" | tail -1 | awk '{ print int($1 / 1024) }'
}

tally() {
    echo "$1" >> "$work/tally"
}

measure() {
    label=$1
    source=$2
    input=$3
    shift 3
    if ! ZONTAN_REPORT_CHARGED=1 "$zontan" build --max-memory=64g "$source" -o "$work/bin" > "$work/build" 2>&1; then
        tally build_failed
        echo "build failed  $label: $(head -1 "$work/build")"
        return
    fi
    (cd "$(dirname "$source")" && timed_run "$input" "$@")
    peak=$(peak_kb)
    high=$(high_mark_kb)
    if [ -z "$high" ] || [ -z "$peak" ]; then
        tally no_report
        echo "no report     $label"
        return
    fi
    if [ "$peak" -gt $((high + slack_kb)) ]; then
        tally over
        echo "OVER          $label: peak ${peak} KB, charged high ${high} KB, excess $((peak - high)) KB"
    else
        tally within
    fi
}

native_args() {
    args_file="$root/tests/native/expected/$1.args"
    if [ -f "$args_file" ]; then cat "$args_file"; else printf '%s\n' one "twö" "" "three four"; fi
}

for source in "$root"/tests/native/*.zt; do
    name=$(basename "$source" .zt)
    old_ifs=$IFS
    IFS='
'
    set -f
    set -- $(native_args "$name")
    set +f
    IFS=$old_ifs
    measure "native/$name" "$source" "$work/native.in" "$@"
done

for source in "$root"/tests/parallel/*.zt; do
    measure "parallel/$(basename "$source" .zt)" "$source" "$work/empty.in"
done

if [ "$fuzz_count" -gt 0 ]; then
    mkdir -p "$work/fuzz"
    "$zontan" run "$root/tools/fuzz.zt" "$fuzz_seed" "$fuzz_count" "$work/fuzz" > /dev/null || exit 2
    for source in "$work"/fuzz/*.zt; do
        measure "fuzz/$(basename "$source" .zt)" "$source" "${source%.zt}.in"
    done
fi

count() {
    grep -cx "$1" "$work/tally" 2> /dev/null
}
echo "within $(count within), over $(count over), no report $(count no_report), build failed $(count build_failed) (slack ${slack_kb} KB)"
[ "$(count over)" = 0 ]
