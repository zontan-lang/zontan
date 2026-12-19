#!/bin/sh
set -u
zontan=$1
repo=$2
case $zontan in /*) ;; *) zontan="$repo/$zontan" ;; esac
expected="$repo/tests/wasm_engine/expected"
cases="host_span_past host_span_edge host_put_far host_trace_past host_trace_far host_arg_past_count host_open_long host_exec_refused host_import_type host_module_str host_module_str_wrap"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
(cd "$repo/compiler" && "$repo/bin/zontan" build wasm_engine_cases.zt -o "$out/generate") > "$out/build" 2>&1 || { cat "$out/build" >&2; exit 1; }
expected_or() {
    if [ -f "$expected/$1" ]; then cat "$expected/$1"; else printf '%s' "$2"; fi
}
failed=0
for name in $cases; do
    "$out/generate" "$name" "$out/$name.wasm" > /dev/null || { echo "$name: cannot generate" >&2; exit 1; }
    (cd "$out" && ZONTAN_ENGINE="$zontan" "$zontan" run "$name.wasm" < /dev/null > "$out/stdout" 2> "$out/trap")
    code=$?
    grep -v -x -e "Aborted" -e "Aborted (core dumped)" "$out/trap" > "$out/stderr"
    [ "$code" = "$(expected_or "$name.exit" 0)" ] || { echo "$name: exit $code" >&2; failed=1; }
    expected_or "$name.stdout" "" | cmp -s - "$out/stdout" || { echo "$name: stdout differs" >&2; failed=1; }
    expected_or "$name.stderr" "" | cmp -s - "$out/stderr" || { echo "$name: stderr differs: $(head -c 200 "$out/stderr")" >&2; failed=1; }
done
exit $failed
