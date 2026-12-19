#!/bin/sh
set -u
zontan=$1
cases_dir=$2
pattern=$3
target=${4:-native}
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cd "$cases_dir" || exit 1
failed=0
run_case() {
    if [ "$target" = wasm ]; then
        ZONTAN_STD_DIR="$cases_dir/std" "$zontan" build "$1" --target wasm -o "$out/case.wasm" > "$out/build" 2>&1 || return 125
        "$zontan" build "$out/case.wasm" -o "$out/case" > "$out/build" 2>&1 || return 125
        "$out/case" < /dev/null > "$out/stdout" 2> "$out/stderr"
    else
        ZONTAN_STD_DIR="$cases_dir/std" "$zontan" run "$1" < /dev/null > "$out/stdout" 2> "$out/stderr"
    fi
}
for source in $pattern.zt; do
    name=${source%.zt}
    run_case "$source"
    code=$?
    [ "$code" = "$(cat "expected/$name.exit")" ] || { echo "$name ($target): exit $code" >&2; failed=1; }
    cmp -s "expected/$name.stdout" "$out/stdout" || { echo "$name ($target): stdout differs" >&2; failed=1; }
    cmp -s "expected/$name.stderr" "$out/stderr" || { echo "$name ($target): stderr differs: $(head -c 200 "$out/stderr")" >&2; failed=1; }
done
exit $failed
