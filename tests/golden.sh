#!/bin/sh
set -u
export ZONTAN_SAFE_IR=strict

self="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
root=$(cd "$(dirname "$0")/.." && pwd)
vectors_cache=${ZONTAN_VECTORS_CACHE:-"$HOME/.cache/zontan-native/vectors"}
export ZONTAN_TLS_VECTORS="$vectors_cache"
export ZONTAN_TLS_CERTS="$root/tests/tls/certs"
export ZONTAN_TLS_LIMBO="$vectors_cache/limbo.txt"
zontan=${ZONTAN:-"$root/bin/zontan"}
run_flags=

expected_text() {
    if [ -f "$1" ]; then cat "$1"; fi
}

passed() {
    echo pass > "$status"
}

failed() {
    echo fail > "$status"
}

record() {
    expected=$1
    name=$2
    code=$3
    mkdir -p "$expected"
    rm -f "$expected/$name.stdout" "$expected/$name.stderr" "$expected/$name.exit"
    if [ -s "$work/stdout" ]; then cp "$work/stdout" "$expected/$name.stdout"; fi
    if [ -s "$work/stderr" ]; then cp "$work/stderr" "$expected/$name.stderr"; fi
    if [ "$code" != 0 ]; then echo "$code" > "$expected/$name.exit"; fi
}

same_stream() {
    expected_text "$1" > "$work/want"
    cmp -s "$work/want" "$2"
}

compare() {
    expected=$1
    name=$2
    code=$3
    problems=""
    same_stream "$expected/$name.stdout" "$work/stdout" || problems="$problems stdout"
    same_stream "$expected/$name.stderr" "$work/stderr" || problems="$problems stderr"
    want_code=$(expected_text "$expected/$name.exit")
    if [ "${want_code:-0}" != "$code" ]; then problems="$problems exit($code, want ${want_code:-0})"; fi
    if [ -z "$problems" ]; then
        passed
    else
        failed
        echo "FAIL $expected/../$name.zt:$problems"
        for stream in stdout stderr; do
            case $problems in *" $stream"*) first_differences "$expected/$name.$stream" "$work/$stream" ;; esac
        done
    fi
}

first_differences() {
    expected_text "$1" > "$work/want"
    diff "$work/want" "$2" > "$work/differences"
    head -n 12 "$work/differences" | cut -c1-200 | sed 's/^/  /'
}

settle() {
    if [ "$bless" = 1 ]; then
        record "$@"
    else
        compare "$@"
    fi
}

case_in() {
    dir=$1
    name=$2
    input=$3
    shift 3
    (cd "$dir" && $zontan run $run_flags "$name.zt" "$@" < "$input" > "$work/stdout" 2> "$work/stderr")
    settle "$dir/expected" "$name" $?
    if [ "$bless" = 0 ] && [ "$run_target" != wasm ] && [ "$(cat "$status")" = pass ] && grep -qE '\.(map|filter|sum|sort|sort_by)\(' "$dir/$name.zt"; then
        (cd "$dir" && $zontan run $run_flags --parallel-always "$name.zt" "$@" < "$input" > "$work/stdout" 2> "$work/stderr")
        compare "$dir/expected" "$name" $? || true
        if [ "$(cat "$status")" = fail ]; then echo "  (--parallel-always build)"; fi
    fi
    if [ "$bless" = 0 ] && [ "$run_target" != wasm ] && [ "$(cat "$status")" = pass ] && grep -qE 'sleep_millis\(|[^_]wait\(|accept\(' "$dir/$name.zt"; then
        (cd "$dir" && $zontan run $run_flags --trim-always "$name.zt" "$@" < "$input" > "$work/stdout" 2> "$work/stderr")
        compare "$dir/expected" "$name" $? || true
        if [ "$(cat "$status")" = fail ]; then echo "  (--trim-always build)"; fi
    fi
    if guard_heap_applies; then
        (cd "$dir" && $zontan run $run_flags --guard-heap "$name.zt" "$@" < "$input" > "$work/stdout" 2> "$work/stderr")
        code=$?
        if guard_heap_was_full "$name"; then return; fi
        compare "$dir/expected" "$name" $code || true
        if [ "$(cat "$status")" = fail ]; then echo "  (--guard-heap build)"; fi
    fi
}

native_case() {
    runner=$1
    name=$2
    args_file="$root/tests/native/expected/$name.args"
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
    $runner "$root/tests/native" "$name" "$shared/native.in" "$@"
}

guard_heap_applies() {
    [ "${GOLDEN_GUARD_HEAP:-1}" = 1 ] && [ "$bless" = 0 ] && [ "$run_target" != wasm ] && [ "$(cat "$status")" = pass ]
}

guard_heap_was_full() {
    if grep -qs "guard heap full" "$work/stdout" "$work/stderr"; then
        echo "guard heap full: $1 kept its normal-heap result"
        return 0
    fi
    return 1
}

guard_heap_failures_were_full() {
    failed_tests=$(sed -n 's/^[0-9]* passed, \([0-9]*\) failed$/\1/p' "$work/stdout" | tail -n 1)
    if [ -z "$failed_tests" ]; then
        guard_heap_was_full "$1"
        return
    fi
    [ "$failed_tests" -le "$(grep -c "guard heap full" "$work/stderr")" ] || return 1
    echo "guard heap full: $1 kept its normal-heap result for $failed_tests tests"
}

engine_case_in() {
    dir=$1
    name=$2
    input=$3
    shift 3
    case ${engine_target:-wasm} in
        web) out="$work/$name.js" ;;
        *) out="$work/$name.wasm" ;;
    esac
    if (cd "$dir" && $zontan build "$name.zt" --target "${engine_target:-wasm}" -o "$out" > "$work/build" 2>&1); then
        (cd "$dir" && $zontan run "$work/$name.wasm" "$@" < "$input" > "$work/stdout" 2> "$work/stderr")
        code=$?
    else
        code=$?
        cp "$work/build" "$work/stderr"
        : > "$work/stdout"
    fi
    if [ "$bless" = 1 ]; then
        passed
    else
        compare "$(hosted_expected "$dir" "$name")" "$name" $code
    fi
}

hosted_expected() {
    if [ -e "$1/expected/hosted/$2.exit" ]; then echo "$1/expected/hosted"; else echo "$1/expected"; fi
}

engine_generated() {
    if (cd "$root/compiler" && $zontan run wasm_engine_cases.zt "$1" "$work/$1.wasm" > "$work/build" 2>&1); then
        $zontan run "$work/$1.wasm" < "$shared/empty.in" > "$work/stdout" 2> "$work/trap"
        code=$?
        grep -v -x -e "Aborted" -e "Aborted (core dumped)" "$work/trap" > "$work/stderr"
    else
        code=$?
        cp "$work/build" "$work/stderr"
        : > "$work/stdout"
    fi
    settle "$root/tests/wasm_engine/expected" "$1" $code
}

engine_job() {
    case $1 in
        bench)
            echo "$3" > "$work/bench.in"
            engine_case_in "$root/bench/perf/$2" "$2" "$work/bench.in" ;;
        ir) engine_case_in "$root/tests/ir" "$2" "$shared/empty.in" ;;
        native) native_case engine_case_in "$2" ;;
        case) engine_generated "$2" ;;
        web)
            engine_target=web
            engine_case_in "$root/tests/web" "$2" "$root/tests/web/$2.script" ;;
    esac
}

capabilities_golden() {
    dir=$1
    name=$2
    code=0
    : > "$work/stdout"
    : > "$work/stderr"
    while read -r line; do
        case $line in *"{git}"*) line=$(echo "$line" | sed "s|{git}|$(xcrun -f git)|g") ;; esac
        (cd "$dir" && $zontan $(echo "$line" | sed "s|{work}|$work|g; s|{shell}|$$|g") < "$shared/empty.in" >> "$work/stdout" 2>> "$work/stderr") || { code=$?; break; }
    done < "$dir/$name.cmd"
    for stream in stdout stderr; do
        sed "s|$work|{work}|g; s|denied 127\.0\.0\.1:[0-9]\{5\}:|denied 127.0.0.1:{port}:|" "$work/$stream" > "$work/unplaced" && mv "$work/unplaced" "$work/$stream"
    done
    settle "$dir/expected" "$name" $code
}

web_browser_golden() {
    [ "$bless" = 1 ] && { passed; return; }
    sh "$root/tests/web/browser/browser.sh" "$zontan" "$1" "$work" 2> "$work/problem"
    code=$?
    if [ "$code" = 125 ]; then
        failed
        echo "FAIL tests/web/$1.zt in Chrome:"
        cat "$work/problem"
        return
    fi
    compare "$(hosted_expected "$root/tests/web" "$1")" "$1" $code
    if [ "$(cat "$status")" = fail ]; then echo "  (headless Chrome; harness tests/web/browser/harness.js)"; fi
}

web_page_golden() {
    [ "$bless" = 1 ] && { passed; return; }
    sh "$root/tests/web/browser/page.sh" "$zontan" "$1" "$work" > "$work/stdout" 2> "$work/problem"
    code=$?
    if [ "$code" = 125 ]; then
        failed
        echo "FAIL tests/web/$1.zt as a page in Chrome:"
        cat "$work/problem"
        return
    fi
    : > "$work/stderr"
    compare "$root/tests/web/browser/expected" "$1" $code
}

check_golden() {
    dir=$1
    name=$2
    (cd "$dir/$name" && $zontan check app.zt --json > "$work/stdout" 2> "$work/stderr")
    settle "$dir/expected" "$name" $?
}

also_golden() {
    dir=$1
    name=$2
    (cd "$dir/$name" && $zontan $(cat also.cmd) > "$work/stdout" 2> "$work/stderr")
    settle "$dir/expected" "$name.also" $?
}

wasm_build_golden() {
    dir=$1
    name=$2
    (cd "$dir" && $zontan build "$name.zt" --target wasm -o "$work/$name.wasm" > "$work/stdout" 2> "$work/stderr")
    settle "$dir/expected" "$name" $?
}

test_golden() {
    dir=$1
    name=$2
    mode=$3
    flag=$4
    (cd "$dir" && $zontan test "$name.zt" $flag > "$work/stdout" 2> "$work/stderr")
    settle "$dir/expected" "$name.$mode" $?
}

all_tests_pass() {
    dir=$1
    file=$2
    label=$3
    [ "$bless" = 1 ] && return
    if (cd "$dir" && $zontan test "$file" > "$work/stdout" 2> "$work/stderr"); then
        passed
    else
        failed
        echo "FAIL $label: zontan test did not pass"
        head -n 10 "$work/stderr"
    fi
    guard_heap_applies || return
    if (cd "$dir" && $zontan test --guard-heap "$file" > "$work/stdout" 2> "$work/stderr"); then
        return
    fi
    guard_heap_failures_were_full "$label" && return
    failed
    echo "FAIL $label: zontan test --guard-heap did not pass"
    head -n 10 "$work/stdout" "$work/stderr"
}

module_of() {
    sed -n 's/^module \([a-z_0-9]*\).*/\1/p' "$1" | head -n 1
}

stage_task() {
    task=$1
    stage="$work/task"
    rm -rf "$stage"
    mkdir "$stage"
    for file in "$task"/reference.zt "$task"/reference-zt/*.zt "$task"/tests.zt; do
        if [ -f "$file" ]; then cp "$file" "$stage/$(module_of "$file").zt"; fi
    done
    if [ -d "$task/fixtures" ]; then cp -R "$task/fixtures" "$stage/fixtures"; fi
    if [ -d "$task/library" ]; then cp -R "$task/library"/. "$stage"; fi
}

extract_programs() {
    awk -v out="$2" '
        /^```/ && !inside { inside = 1; first = 1; file = ""; next }
        /^```$/ && inside { inside = 0; if (file != "") close(file); next }
        inside && first { first = 0; if ($1 == "module") file = out "/" $2 ".zt" }
        inside && file != "" { print > file }
    ' "$1"
}

native_only() {
    grep -qE '^import std\.(net|task|process|crypto|desktop) |read_lines\(\)|read_all\(\)|read_chunks|Bytes|b"' "$1"
}

doc_programs_pass() {
    [ "$bless" = 1 ] && return
    mkdir "$work/doc"
    extract_programs "$root/$1" "$work/doc"
    problems=""
    for file in "$work"/doc/*.zt; do
        [ -f "$file" ] || continue
        name=$(basename "$file")
        if grep -q '^test "' "$file" && ! { [ "$run_target" = wasm ] && native_only "$file"; }; then
            command=test
        else
            command=check
        fi
        session=
        if [ $command = test ] && grep -q '^import std\.desktop ' "$file"; then session=--session; fi
        if ! (cd "$work/doc" && $zontan $command $session "$name" > "$work/stdout" 2> "$work/stderr"); then
            problems="$problems $name"
            head -n 10 "$work/stdout" "$work/stderr"
        fi
    done
    if [ -z "$problems" ]; then
        passed
    else
        failed
        echo "FAIL $1: zontan test or check failed for$problems"
    fi
}

doc_cli_works() {
    [ "$bless" = 1 ] && return
    problems=""
    while read -r name summary; do
        file="$root/lib/doc/$name.md"
        [ "$name" = spec ] && file="$root/SPEC.md"
        $zontan doc "$name" > "$work/stdout" 2> "$work/stderr" && cmp -s "$file" "$work/stdout" || problems="$problems $name"
    done < "$root/lib/doc/topics"
    $zontan doc > "$work/stdout" 2>&1 || problems="$problems (list)"
    $zontan doc nope > "$work/stdout" 2>&1
    [ $? = 2 ] || problems="$problems (unknown topic)"
    $zontan doc parse_json > "$work/stdout" 2>&1 && grep -q '^| `parse_json(text: Str)' "$work/stdout" || problems="$problems (item)"
    $zontan doc std.net --short > "$work/stdout" 2>&1 && [ "$(wc -c < "$work/stdout")" -lt "$(wc -c < "$root/lib/doc/std.net.md")" ] || problems="$problems (short)"
    $zontan doc parse_jsno > "$work/stdout" 2>&1
    [ $? = 2 ] && grep -q 'did you mean `parse_json`' "$work/stdout" || problems="$problems (unknown item)"
    if [ -z "$problems" ]; then
        passed
    else
        failed
        echo "FAIL zontan doc:$problems (regenerate compiler/stdlib.zt with bin/zontan run tools/embed.zt)"
    fi
}

errors_are_reported() {
    [ "$bless" = 1 ] && return
    if (cd "$root/compiler" && $zontan run error_fixtures.zt "$root"/tests/errors/*.zt > "$work/stdout" 2> "$work/stderr"); then
        passed
    else
        failed
        echo "FAIL tests/errors:"
        cat "$work/stderr" "$work/stdout"
    fi
}

constant_time_golden() {
    case $1 in
        ec) $zontan ir std.tls_ec --branches > "$work/input" 2> "$work/stderr" ;;
        x25519) $zontan ir std.tls_x25519 --branches > "$work/input" 2> "$work/stderr" ;;
        x25519_x64) $zontan ir std.tls_x25519 --branches --target linux-x86-64 > "$work/input" 2> "$work/stderr" ;;
        aead) $zontan ir std.tls_cipher --branches > "$work/input" 2> "$work/stderr" ;;
        aead_x64) $zontan ir std.tls_cipher --branches --target linux-x86-64 > "$work/input" 2> "$work/stderr" ;;
        keys) $zontan ir std.tls_keys --branches > "$work/input" 2> "$work/stderr" ;;
        rsa) $zontan ir std.tls_rsa --branches > "$work/input" 2> "$work/stderr" ;;
        rsa_x64) $zontan ir std.tls_rsa --branches --target linux-x86-64 > "$work/input" 2> "$work/stderr" ;;
        *) cp "$root/tests/tls/constant_time_bad.ir" "$work/input" ;;
    esac
    mode=
    case $1 in
        ec) mode=ec ;;
        aead | aead_x64) mode=aead ;;
        keys) mode=keys ;;
        rsa | rsa_x64) mode=rsa ;;
        x25519 | x25519_x64 | bad) mode=x25519 ;;
    esac
    (cd "$root/tests/tls" && $zontan run constant_time.zt $mode < "$work/input" > "$work/stdout" 2> "$work/stderr")
    settle "$root/tests/tls/expected" "constant_time_$1" $?
}

field_takes_golden() {
    (cd "$root/tests/native" && $zontan ir $1.zt --passes 30 > "$work/ir" 2> "$work/stderr")
    code=$?
    awk -v names="$2" '/^fn / { name = $3; sub(/\(.*/, "", name) }
        $1 == "take" && name ~ names { field = $4; sub(/^v[0-9]+/, "", field); sub(/^\[v[0-9]+\]$/, "[]", field); print name, field }' "$work/ir" > "$work/stdout"
    settle "$root/tests/native/expected" $1_takes $code
}

safe_limit_checks_golden() {
    code=0
    for file in safe_limit abort_safe_limit_offset; do
        (cd "$root/tests/native" && $zontan ir $file.zt --branches --target linux-arm64 > "$work/branches" 2>> "$work/stderr") || code=$?
        awk -v file=$file '/^fn / { name = $3; sub(/\(.*/, "", name); names[$2] = name }
            $1 == "branch" && $4 == "out_of_bounds" && names[$2] ~ /^(lcs|pair_sums|move_points|triangle|rises)$/ { count[names[$2]]++ }
            END { for (name in count) print file, name, count[name] }' "$work/branches" | sort >> "$work/stdout"
    done
    settle "$root/tests/native/expected" safe_limit_checks $code
}

parallel_units_golden() {
    (cd "$root/tests/parallel" && $zontan ir nested_effects.zt --passes 2 --parallel-always > "$work/ir" 2> "$work/stderr")
    code=$?
    awk '/^fn / { name = $3; sub(/\(.*/, "", name) }
        $3 == "parallel" { unit = $5; sub(/\(.*/, "", unit); print name, unit }' "$work/ir" > "$work/stdout"
    settle "$root/tests/parallel/expected" nested_effects_units $code
}

regex_loop_checks_golden() {
    (cd "$root/tests/native" && $zontan ir regex_loop_reads.zt --branches --target linux-arm64 > "$work/branches" 2> "$work/stderr")
    code=$?
    awk '/^fn / { name = $3; sub(/\(.*/, "", name); names[$2] = name }
        $1 == "branch" && $4 == "byte_at_error" { count[names[$2]]++ }
        END { print "forward_end", count["forward_end"] + 0; print "reverse_start", count["reverse_start"] + 0 }' "$work/branches" > "$work/stdout"
    (cd "$root/tests/native" && ZONTAN_REGALLOC_DEGRADE=every $zontan ir regex_loop_reads.zt --branches --target linux-arm64 2>&1 > /dev/null | head -1) >> "$work/stdout"
    settle "$root/tests/native/expected" regex_loop_checks $code
}

const_tables_golden() {
    (cd "$root/tests/native" && $zontan ir const_tables.zt --passes 30 > "$work/ir" 2> "$work/stderr")
    code=$?
    (cd "$root/tests/native" && $zontan ir const_tables.zt --branches --target linux-arm64 > "$work/branches" 2>> "$work/stderr") || code=$?
    awk '/^fn / { name = $3; sub(/\(.*/, "", name) }
        $3 == "const_list" { element = $4; sub(/\[.*/, "", element); print name, "const_list", element }
        $3 ~ /^list\[/ { print name, "list" }' "$work/ir" > "$work/stdout"
    awk '/^fn / { name = $3; sub(/\(.*/, "", name); names[$2] = name }
        $1 == "branch" && $4 == "out_of_bounds" { count[names[$2]]++ }
        END { for (name in count) print name, "out_of_bounds", count[name] }' "$work/branches" | sort >> "$work/stdout"
    settle "$root/tests/native/expected" const_tables_ir $code
}

witness_forms_golden() {
    (cd "$root/tests/native" && $zontan ir --witness witness_forms.zt > "$work/ir" 2> "$work/stderr" && $zontan ir --witness witness_forms.zt --parallel-always >> "$work/ir" 2>> "$work/stderr")
    code=$?
    awk '/^fn / { name = $3; sub(/\(.*/, "", name); show = name ~ /^(ordered_pair|covered_access|below_with_offset|three_items|known_through_call|doubled|evens|three_mapped|thirds_of_four|squares|map_each|filter_each|range_map)$/ } show' "$work/ir" > "$work/stdout"
    settle "$root/tests/native/expected" witness_forms_ir $code
}

generator_imports_golden() {
    found=$(grep -lE '^import (bounds|lengths) ' "$root/compiler/codegen.zt" "$root/compiler/wasm_codegen.zt")
    if [ -z "$found" ]; then
        passed
    else
        failed
        echo "FAIL generator_imports: $found import bounds or lengths; the generators read the witness only"
    fi
}

regalloc_imports_golden() {
    file="$root/compiler/regalloc_check.zt"
    shared_names='(Home|Allocation|Machine|Place|Move|MovePlan|NO_SLOT|arm64_machine)'
    wide=$(grep -E '^import ' "$file" | grep -vE '^import (types|ir|std\.[a-z_.]+) \(' | grep -vE "^import regalloc \($shared_names(, $shared_names)*\)$")
    literal=$(grep -nE '(HomeX|HomeD|PlaceX|PlaceD)\( *[0-9]' "$file")
    if [ -z "$wide$literal" ]; then
        passed
    else
        failed
        echo "FAIL regalloc_imports: the validator reads more than types, ir, std and the record's names of regalloc, or names a register: $wide $literal"
    fi
}

regalloc_user_spec_golden() {
    strict_mutants=$(grep '"kind": "mutant"' "$root/tools/mutants/regalloc.jsonl")
    user_mutants=$(grep '"kind": "mutant"' "$root/tools/mutants/regalloc_user.jsonl")
    if [ "$strict_mutants" = "$user_mutants" ]; then
        passed
    else
        failed
        echo "FAIL regalloc_user_spec: tools/mutants/regalloc_user.jsonl must hold the mutants of regalloc.jsonl, line for line"
    fi
}

arm64_vectors_table_golden() {
    forms="$root/tools/arm64_vectors/forms.txt"
    vectors="$root/compiler/arm64_vectors.zt"
    grep -oE '^(pub )?fn [a-z_0-9]+' "$root/compiler/arm64.zt" | awk '{ print $NF }' | sort -u > "$work/functions"
    { awk '$1 ~ /^(word|emit|fixup|exhaustive)$/ { print $2 }' "$forms"; grep '^helpers:' "$forms" | cut -d: -f2 | tr ' ' '\n' | grep -v '^$'; } | sort -u > "$work/named"
    unnamed=$(comm -23 "$work/functions" "$work/named" | tr '\n' ' ')
    unknown=$(comm -13 "$work/functions" "$work/named" | tr '\n' ' ')
    untested=$(awk '$1 ~ /^(word|emit|fixup|exhaustive)$/ { print $2 " line " NR }' "$forms" | while read -r name; do
        grep -qF "test \"$name\" {" "$vectors" || printf '%s; ' "$name"
    done)
    if ! (cd "$root" && $zontan test tools/arm64_vectors.zt) > "$work/stdout" 2>&1; then
        cat "$work/stdout"
        failed
    elif [ -z "$unnamed$unknown$untested" ]; then
        passed
    else
        failed
        echo "FAIL arm64_vectors_table: functions of arm64.zt without a row or helpers entry in tools/arm64_vectors/forms.txt: $unnamed; names there that arm64.zt lacks: $unknown; rows without a test in compiler/arm64_vectors.zt: $untested"
    fi
}

regalloc_degrade_golden() {
    (export ZONTAN_REGALLOC_DEGRADE=all; native_case case_in "$1")
    if [ "$(cat "$status")" = fail ]; then echo "  (every function in frame slots: ZONTAN_REGALLOC_DEGRADE=all)"; fi
}

constant_time_stop_golden() {
    out="$work/constant_time_stop"
    rm -rf "$out"
    mkdir -p "$out"
    checked=$(grep -o 'lib/std/tls_[a-z0-9_]*\.zt' "$root/tests/tls/constant_time.zt" | sed 's|lib/std/|std.|; s|\.zt$||' | sort -u | tr '\n' ' ')
    listed=$(grep -A1 '^fn constant_time_modules()' "$root/compiler/zontan.zt" | grep -o 'std\.tls_[a-z0-9_]*' | sort -u | tr '\n' ' ')
    seal="$root/tests/native/crypto_constant_time_seal.zt"
    hash="$root/tests/native/crypto_constant_time_hash.zt"
    (
        if [ -n "$listed" ] && [ "$checked" = "$listed" ]; then echo "modules agree: $listed"; else echo "constant_time.zt reads $checked, zontan.zt lists $listed"; fi
        export ZONTAN_SAFE_IR_REBUILD=all
        for mode in user strict; do
            if [ $mode = user ]; then unset ZONTAN_SAFE_IR; else export ZONTAN_SAFE_IR=strict; fi
            $zontan build "$seal" -o "$out/seal_$mode" 2> "$out/stderr"
            echo "$mode seal exit $? $(cat "$out/stderr")"
            if [ -e "$out/seal_$mode" ]; then echo "$mode seal binary written"; fi
            $zontan build "$hash" -o "$out/hash_$mode" && echo "$mode hash $("$out/hash_$mode")"
            $zontan build --no-opt "$seal" -o "$out/plain_$mode" && echo "$mode seal --no-opt $("$out/plain_$mode")"
        done
    ) > "$work/stdout" 2> "$work/stderr"
    settle "$root/tests/native/expected" constant_time_stop $?
}

safe_ir_rebuild_golden() {
    source="$root/tests/native/rebuild_sum.zt"
    page="$root/tests/web/todo.zt"
    out="$work/rebuild"
    rm -rf "$out"
    mkdir -p "$out"
    (
        $zontan build "$source" -o "$out/native" &&
        $zontan build --target wasm "$source" -o "$out/module.wasm" &&
        $zontan build "$out/module.wasm" -o "$out/image" &&
        $zontan build --target web "$page" -o "$out/page.html" &&
        export ZONTAN_SAFE_IR_REBUILD=all &&
        $zontan build "$source" -o "$out/native_rebuilt" &&
        $zontan build --no-opt "$source" -o "$out/native_plain" &&
        $zontan build --target wasm "$source" -o "$out/module_rebuilt.wasm" &&
        $zontan build "$out/module.wasm" -o "$out/image_rebuilt" &&
        $zontan build --target web "$page" -o "$out/page_rebuilt.html" &&
        $zontan build --target web --no-opt "$page" -o "$out/page_plain.html" &&
        echo "native $("$out/native_rebuilt")" &&
        echo "engine $("$out/image_rebuilt")" &&
        for pair in native:native_rebuilt module.wasm:module_rebuilt.wasm image:image_rebuilt page.html:page_rebuilt.html; do
            if cmp -s "$out/${pair%%:*}" "$out/${pair#*:}"; then echo "${pair%%:*} not rebuilt"; else echo "${pair%%:*} rebuilt"; fi
        done &&
        for pair in native_rebuilt:native_plain page_rebuilt.html:page_plain.html; do
            if cmp -s "$out/${pair%%:*}" "$out/${pair#*:}"; then echo "${pair%%:*} is the plain build"; else echo "${pair%%:*} differs from the plain build"; fi
        done
    ) > "$work/stdout" 2> "$work/stderr"
    settle "$root/tests/native/expected" safe_ir_rebuild $?
}

builtin_rows_golden() {
    other=$(grep -E '^import ' "$root/compiler/safe_builtins.zt" | grep -vE '^import (types|ir|std\.[a-z_]+) ')
    if [ -n "$other" ]; then
        failed
        echo "FAIL builtin_rows: compiler/safe_builtins.zt imports $other; the table holds data and reads only types and ir"
        return
    fi
    other=$(grep -E '^import ' "$root/compiler/safe_ir.zt" | grep -vE '^import (types|ir|safe_builtins|std\.[a-z_]+) ')
    if [ -n "$other" ]; then
        failed
        echo "FAIL builtin_rows: compiler/safe_ir.zt imports $other; the checker reads only types, ir and safe_builtins"
        return
    fi
    other=$(grep -E '^import ' "$root/compiler/ir_mutants.zt" | grep -vE '^import (types|ir|safe_builtins|std\.[a-z_]+) ')
    if [ -n "$other" ]; then
        failed
        echo "FAIL builtin_rows: compiler/ir_mutants.zt imports $other; the mutator reads only types, ir and safe_builtins, never what the analyses or the checker think"
        return
    fi
    if (cd "$root" && $zontan run --allow-read tools/builtin_rows.zt && $zontan test tools/builtin_rows.zt) > "$work/stdout" 2>&1; then
        passed
    else
        cat "$work/stdout"
        failed
    fi
}

roots_golden() {
    (export SSL_CERT_FILE="$root/tests/tls/bundle/junk.pem"; all_tests_pass "$shared" std.tls_cert "std.tls_cert with SSL_CERT_FILE=tests/tls/bundle/junk.pem")
}

third_party_golden() {
    if ! git -C "$root" ls-files --error-unmatch tests/golden.sh > /dev/null 2>&1; then
        echo "third_party: $root is not a git checkout; run tools/third_party_check.sh there"
        passed
        return
    fi
    if ! sh "$root/tools/third_party_check.sh" "$root" > "$work/stdout" 2>&1; then
        cat "$work/stdout"
        failed
        return
    fi
    refused=$(planted_library_refusals)
    if [ "$refused" = "docs/notes/unsourced.md port.zt vectors/case.txt " ]; then
        passed
    else
        echo "third_party: a planted library was refused for \"$refused\", expected its vectors file, its port and its unsourced note"
        failed
    fi
}

planted_library_refusals() {
    planted="$work/planted"
    mkdir -p "$planted/docs/notes" "$planted/vectors"
    git -C "$planted" init -q
    cp "$root/LICENSE" "$planted/LICENSE"
    head -1 "$root/LICENSE" > "$planted/README.md"
    head -1 "$root/LICENSE" | sed 's/(c).*/(c) 2009 Another Party/' > "$planted/port.zt"
    printf '# Note\n\n## 3. Speed and resources\n' > "$planted/docs/notes/unsourced.md"
    printf '# Note\n\n## 2. Sources\n' > "$planted/docs/notes/sourced.md"
    echo data > "$planted/vectors/case.txt"
    git -C "$planted" add -A
    sh "$root/tools/third_party_check.sh" "$planted" | sed -n 's/^FAIL third_party: \([^ ]*\) .*/\1/p' | tr '\n' ' '
}

embed_is_current() {
    [ "$bless" = 1 ] && return
    mkdir -p "$work/embed/compiler"
    cp -R "$root/lib" "$root/SPEC.md" "$work/embed/"
    if (cd "$work/embed" && $zontan run "$root/tools/embed.zt") > "$work/stdout" 2>&1 && cmp -s "$root/compiler/stdlib.zt" "$work/embed/compiler/stdlib.zt"; then
        passed
    else
        failed
        echo "FAIL compiler/stdlib.zt is stale (regenerate with bin/zontan run tools/embed.zt)"
        head -n 5 "$work/stdout"
    fi
}

passed_if_quiet_run() {
    if "$@" > "$work/stdout" 2>&1; then
        passed
    else
        cat "$work/stdout"
        failed
    fi
}

fieldgen_tool_checks() {
    (cd "$root" && $zontan run tools/fieldgen.zt --check && $zontan test tools/fieldgen.zt)
}

fieldgen_std_module_tests() {
    (cd "$root" && ZONTAN_STD_DIR="$root/lib/std" $zontan test "std.$1")
}

fieldgen_golden() {
    if [ ! -f "$root/tools/fieldgen.zt" ]; then
        echo "fieldgen: $root has no tools/fieldgen.zt; run tests/golden.sh in the checkout"
        passed
        return
    fi
    if [ $# = 0 ]; then
        passed_if_quiet_run fieldgen_tool_checks
    else
        passed_if_quiet_run fieldgen_std_module_tests "$1"
    fi
}

op_matrix_golden() {
    if [ "${GOLDEN_GUARD_HEAP:-1}" = 0 ]; then
        echo "op_matrix: skipped in the pass without guard-heap reruns, the matrix runs its own legs"
        passed
        return
    fi
    if ZT_JOBS=${GOLDEN_MATRIX_JOBS:-4} sh "$root/tools/matrix/run.sh" "$zontan" "$work/matrix" > "$work/stdout" 2>&1; then
        tail -n 1 "$work/stdout"
        passed
    else
        grep -E "^(MISMATCH|UNREACHED)" "$work/stdout"
        tail -n 1 "$work/stdout"
        failed
    fi
}

stack_room_golden() {
    (cd "$root/tests/stack" && $zontan run big_frame.zt > "$work/probe.zt" 2> "$work/stderr")
    code=$?
    if [ $code = 0 ]; then
        (cd "$work" && $zontan run probe.zt > "$work/stdout" 2> "$work/raw_stderr")
        code=$?
        sed 's/called from \.\.\. [0-9]* more calls/called from ... N more calls/' "$work/raw_stderr" > "$work/stderr"
    fi
    settle "$root/tests/stack/expected" big_frame $code
}

compress_golden() {
    script=$1.sh
    [ "$1" = sweep ] && script=sweep/run.sh
    ZONTAN="$zontan" sh "$root/tests/compress/$script" > "$work/stdout" 2> "$work/stderr"
    settle "$root/tests/compress/expected" "$1" $?
}

verdict_matrix() {
    case $run_target in
        macos-arm64) expected="$root/tests/capabilities/matrix/expected/macos.txt" ;;
        *) expected="$root/tests/capabilities/matrix/expected/$run_target.txt" ;;
    esac
    if ! sh "$root/tests/capabilities/matrix/build.sh" "$zontan" "$work/matrix" > "$work/stdout" 2>&1; then
        cat "$work/stdout"
        failed
        return
    fi
    sh "$work/matrix/run.sh" "$work/matrix" > "$work/verdicts" 2> "$work/stderr"
    if [ "$bless" = 1 ]; then
        cp "$work/verdicts" "$expected"
        passed
    elif cmp -s "$expected" "$work/verdicts" && [ ! -s "$work/stderr" ]; then
        passed
    else
        failed
        echo "FAIL tests/capabilities/matrix: verdicts differ from $expected"
        { diff "$expected" "$work/verdicts" | head -40; head -5 "$work/stderr"; } | sed 's/^/  /'
    fi
}

tls_interop() {
    flag=""
    if [ "$bless" = 1 ]; then flag=--bless; fi
    if ZONTAN="$zontan" sh "$root/tests/tls/run.sh" $flag > "$work/stdout" 2>&1; then
        passed
    else
        failed
        cat "$work/stdout"
    fi
}

stdout_rows() {
    if ZONTAN="$zontan" sh "$root/tests/stdout/run.sh" > "$work/stdout" 2>&1; then
        passed
    else
        failed
        cat "$work/stdout"
    fi
}

fs_rows() {
    if ZONTAN="$zontan" sh "$root/tests/fs/run.sh" > "$work/stdout" 2>&1; then
        passed
    else
        failed
        cat "$work/stdout"
    fi
}

run_kill_rows() {
    if ZONTAN="$zontan" sh "$root/tests/run/run.sh" > "$work/stdout" 2>&1; then
        passed
    else
        failed
        cat "$work/stdout"
    fi
}

terminal_rows() {
    if ZONTAN="$zontan" sh "$root/tests/terminal/run.sh" > "$work/stdout" 2>&1; then
        passed
    else
        failed
        cat "$work/stdout"
    fi
}

run_job() {
    kind=$1
    shift
    case $kind in
        bench)
            echo "$2" > "$work/bench.in"
            case_in "$root/bench/perf/$1" "$1" "$work/bench.in" ;;
        ir) case_in "$root/tests/ir" "$1" "$shared/empty.in" ;;
        native) native_case case_in "$1" ;;
        net) case_in "$root/tests/net" "$1" "$shared/empty.in" ;;
        parallel) case_in "$root/tests/parallel" "$1" "$shared/empty.in" ;;
        web) case_in "$root/tests/web" "$1" "$root/tests/web/$1.script" ;;
        desktop)
            run_flags=--session
            case_in "$root/tests/desktop" "$1" "$root/tests/desktop/$1.script" ;;
        web_browser) web_browser_golden "$1" ;;
        web_page) web_page_golden "$1" ;;
        capabilities) capabilities_golden "$root/tests/capabilities" "$1" ;;
        wasm_build) wasm_build_golden "$root/tests/wasm_build" "$1" ;;
        wasm_engine) engine_job "$@" ;;
        test_human) test_golden "$root/tests/test" "$1" human "" ;;
        test_json) test_golden "$root/tests/test" "$1" json --json ;;
        module) check_golden "$root/tests/modules" "$1" ;;
        module_also) also_golden "$root/tests/modules" "$1" ;;
        doc) doc_programs_pass "$1" ;;
        doc_cli) doc_cli_works ;;
        task)
            stage_task "$root/$1"
            all_tests_pass "$work/task" "$(module_of "$root/$1/tests.zt").zt" "$root/$1" ;;
        compiler) all_tests_pass "$root/compiler" "$1" "$root/compiler/$1" ;;
        std) all_tests_pass "$shared" "std.$1" "std.$1" ;;
        builders_std) (export ZONTAN_STD_DIR="$root/tests/builders/std"; all_tests_pass "$shared" std.builders std.builders) ;;
        builders_syscalls_std) (export ZONTAN_STD_DIR="$root/tests/builders/std"; all_tests_pass "$shared" std.builders_syscalls std.builders_syscalls) ;;
        builders_bytes_std) (export ZONTAN_STD_DIR="$root/tests/builders/std"; all_tests_pass "$shared" std.builders_bytes std.builders_bytes) ;;
        builders_arguments_std) (export ZONTAN_STD_DIR="$root/tests/builders/std"; all_tests_pass "$shared" std.builders_arguments std.builders_arguments) ;;
        builders_kernels_std) (export ZONTAN_STD_DIR="$root/tests/builders/std"; all_tests_pass "$shared" std.builders_kernels std.builders_kernels) ;;
        builders) (export ZONTAN_STD_DIR="$root/tests/builders/std"; case_in "$root/tests/builders" "$1" "$shared/empty.in") ;;
        errors) errors_are_reported ;;
        constant_time) constant_time_golden "$1" ;;
        field_takes) case $1 in
            past_reads) field_takes_golden field_take_past_reads '^(intern|count|relabel|table|grow|index_word|index_unless_seen|emit_beside|add_inst|add_current|add_time)$' ;;
            *) field_takes_golden map_values_in_fields '^(push_|take_lines)' ;;
        esac ;;
        safe_limit_checks) safe_limit_checks_golden ;;
        const_tables) const_tables_golden ;;
        regex_loop_checks) regex_loop_checks_golden ;;
        parallel_units) parallel_units_golden ;;
        witness_forms) witness_forms_golden ;;
        generator_imports) generator_imports_golden ;;
        regalloc_imports) regalloc_imports_golden ;;
        arm64_vectors_table) arm64_vectors_table_golden ;;
        regalloc_user_spec) regalloc_user_spec_golden ;;
        regalloc_degrade) regalloc_degrade_golden "$1" ;;
        roots) roots_golden ;;
        builtin_rows) builtin_rows_golden ;;
        safe_ir_rebuild) safe_ir_rebuild_golden ;;
        constant_time_stop) constant_time_stop_golden ;;
        third_party) third_party_golden ;;
        embed) embed_is_current ;;
        fieldgen) fieldgen_golden "$@" ;;
        op_matrix) op_matrix_golden ;;
        stack_room) stack_room_golden ;;
        compress) compress_golden "$1" ;;
        tls) tls_interop ;;
        stdout) stdout_rows ;;
        run_kill) run_kill_rows ;;
        terminal) terminal_rows ;;
        fs) fs_rows ;;
        matrix) verdict_matrix ;;
    esac
}

if [ "${1:-}" = "--job" ]; then
    set -- $2
    shared=$GOLDEN_SHARED
    bless=$GOLDEN_BLESS
    run_target=$GOLDEN_TARGET
    work="$shared/job.$1"
    status="$shared/status.$1"
    mkdir "$work"
    shift
    run_job "$@" > "$work.out" 2>&1
    rm -rf "$work"
    exit 0
fi

bless=0
if [ "${1:-}" = "--bless" ]; then
    bless=1
fi
shared=$(mktemp -d)
trap 'rm -rf "$shared"' EXIT
long_line=$(head -c 70000 /dev/zero | tr '\0' x)
printf 'a\r\nb\n\n%s\nlast\r' "$long_line" > "$shared/native.in"
: > "$shared/empty.in"

names() {
    for file in "$@"; do basename "$file" .zt; done
}

printf 'module probe\n\nimport std.io (print)\nimport std.env (target)\n\nfn main() -> Result[Unit, Str] uses io {\n    print(target())\n    Ok(())\n}\n' > "$shared/probe.zt"
run_target=$(cd "$shared" && $zontan run probe.zt 2> /dev/null)
[ -n "$run_target" ] || { echo "FAIL golden: $zontan could not report its target"; exit 1; }

sha256_of() {
    if command -v sha256sum > /dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

vectors_are_current() {
    current=0
    while read -r expected name; do
        if [ "$(sha256_of "$vectors_cache/$name" 2> /dev/null)" != "$expected" ]; then
            echo "FAIL vectors: $name missing or stale; run: python3 tools/tls_vectors.py && python3 tools/tls_vectors.py --limbo"
            current=1
        fi
    done < "$root/tests/tls/vectors.sha256"
    return $current
}

vectors_are_current || exit 1

engine_skipped() {
    case $1 in
        stream_* | bytes_files | file_* | crypto_* | linux_*) return 0 ;;
    esac
    return 1
}

engine_jobs() {
    echo "wasm_engine bench nbody 1000"
    echo "wasm_engine bench fannkuch 7"
    echo "wasm_engine bench spectral_norm 100"
    for name in $(names "$root"/tests/ir/*.zt); do echo "wasm_engine ir $name"; done
    for name in $(names "$root"/tests/web/*.zt); do echo "wasm_engine web $name"; done
    for name in values div_zero div_overflow rem_zero trunc_nan trunc_big unreachable deep_frame host_span_past host_span_edge host_put_far host_trace_past host_trace_far host_arg_past_count host_open_long host_exec_refused host_import_type host_module_str host_module_str_wrap; do echo "wasm_engine case $name"; done
    for name in $(names "$root"/tests/native/*.zt); do
        engine_skipped "$name" || echo "wasm_engine native $name"
    done
}

jobs() {
    echo "bench nbody 1000"
    echo "bench fannkuch 7"
    echo "bench spectral_norm 100"
    for name in $(names "$root"/tests/ir/*.zt); do echo "ir $name"; done
    echo "builders_std"
    [ "$run_target" = wasm ] || echo "builders_syscalls_std"
    [ "$run_target" = wasm ] || echo "builders_bytes_std"
    [ "$run_target" = wasm ] || echo "builders_arguments_std"
    [ "$run_target" = wasm ] || echo "builders_kernels_std"
    for name in $(names "$root"/tests/builders/*.zt); do
        case $run_target:$name in
            wasm:task_* | wasm:bytes_* | wasm:kernel_*) ;;
            linux-x86-64:kernel_hash_* | linux-x86-64:kernel_gcm_*) ;;
            *) echo "builders $name" ;;
        esac
    done
    for name in $(names "$root"/tests/native/*.zt); do
        case $run_target:$name in
            wasm:stream_* | wasm:bytes_* | wasm:file_* | wasm:crypto* | wasm:linux_* | macos-*:linux_*) ;;
            *) echo "native $name" ;;
        esac
    done
    case $run_target in
        linux-* | macos-*)
            for name in $(names "$root"/tests/net/*.zt); do echo "net $name"; done
            for name in $(names "$root"/tests/parallel/*.zt); do echo "parallel $name"; done
            for name in $(names "$root"/tests/web/*.zt); do echo "web $name"; done
            for name in $(names "$root"/tests/desktop/*.zt); do echo "desktop $name"; done
            if [ "${ZONTAN_WEB_BROWSER:-}" = 1 ]; then
                for name in $(names "$root"/tests/web/*.zt); do echo "web_browser $name"; done
                echo "web_page counter"
            fi
            for file in "$root"/tests/capabilities/*.cmd; do
                name=$(basename "$file" .cmd)
                case $run_target:$name in
                    linux-*:kernel_mac_*) ;;
                    macos-*:kernel_linux_*) ;;
                    *) echo "capabilities $name" ;;
                esac
            done
            echo "stack_room"
            echo "stdout"
            echo "run_kill"
            echo "terminal"
            echo "fs"
            echo "compress host"
            if command -v go > /dev/null; then echo "compress sweep"; fi
            if [ -n "${ZONTAN_TLS_FIXTURE:-}" ]; then echo "tls"; fi ;;
    esac
    case $run_target in macos-arm64 | linux-arm64) echo "matrix"; engine_jobs ;; esac
    for name in $(names "$root"/tests/wasm_build/*.zt); do echo "wasm_build $name"; done
    for name in $(names "$root"/tests/test/*.zt); do
        case $run_target:$name in
            wasm:bytes_* | wasm:crypto*) ;;
            *) echo "test_human $name"; echo "test_json $name" ;;
        esac
    done
    for dir in "$root"/tests/modules/*/; do
        [ "$(basename "$dir")" = expected ] || echo "module $(basename "$dir")"
        if [ -f "$dir/also.cmd" ]; then echo "module_also $(basename "$dir")"; fi
    done
    echo "doc SPEC.md"
    for file in "$root"/lib/doc/*.md; do echo "doc lib/doc/$(basename "$file")"; done
    echo "doc_cli"
    for task in "$root"/bench/tasks/*; do
        [ -f "$task/tests.zt" ] && echo "task bench/tasks/$(basename "$task")"
    done
    for file in $(grep -l '^test ' "$root"/compiler/*.zt); do echo "compiler $(basename "$file")"; done
    for name in $(sed -n '/^fn std_body_names/,/^}/p' "$root/tools/embed.zt" | grep -o '"[a-z_0-9]*"' | tr -d '"'); do
        case $run_target:$name in
            wasm:crypto | wasm:compress | wasm:archive | wasm:tls | wasm:tls_*) ;;
            *) echo "std $name" ;;
        esac
    done
    case $run_target in
        wasm) ;;
        *) echo "constant_time ec"; echo "constant_time x25519"; echo "constant_time x25519_x64"; echo "constant_time aead"; echo "constant_time aead_x64"; echo "constant_time rsa"; echo "constant_time rsa_x64"; echo "constant_time keys"; echo "constant_time bad"; echo "field_takes past_reads"; echo "field_takes map_values"; echo "safe_limit_checks"; echo "const_tables"; echo "regex_loop_checks"; echo "parallel_units"; echo "witness_forms"; echo "generator_imports"; echo "regalloc_imports"; echo "arm64_vectors_table"; echo "regalloc_user_spec"; for name in regalloc float_pairs step20 nesting_floor stack_parameters; do echo "regalloc_degrade $name"; done; echo "roots"; echo "builtin_rows"; echo "safe_ir_rebuild"; echo "constant_time_stop"; echo "fieldgen"; for name in tls_ec_curves tls_f25519 tls_x25519 tls_ec tls_rsa; do echo "fieldgen $name"; done; echo "op_matrix"; echo "embed" ;;
    esac
    echo "errors"
    echo "third_party"
}

longest_jobs='compiler zontan.zt|op_matrix|compiler safe_ir.zt|native nesting_floor|fieldgen tls_ec|stack_room|tls|regalloc_degrade nesting_floor|std tls_ec|roots'

slowest_first() {
    awk -v longest="$longest_jobs" '
        BEGIN { count = split(longest, names, "|"); for (i = 1; i <= count; i++) rank[names[i]] = i }
        {
            job = substr($0, length($1) + 2)
            tier = job in rank ? rank[job] : $2 ~ /^(compiler|errors|matrix)$/ ? count + 1 : count + 2
            print tier, $0
        }' "$1" | sort -s -k1,1n | cut -d' ' -f2-
}

jobs | awk '{ printf "%04d %s\n", NR, $0 }' > "$shared/jobs"
slowest_first "$shared/jobs" |
    GOLDEN_SHARED=$shared GOLDEN_BLESS=$bless GOLDEN_TARGET=$run_target xargs -P "${GOLDEN_JOBS:-4}" -I {} sh "$self" --job {}
cat "$shared"/job.*.out 2> /dev/null
case $run_target in
    linux-* | macos-*) [ -n "${ZONTAN_TLS_FIXTURE:-}" ] || echo "golden: tls interop skipped (set ZONTAN_TLS_FIXTURE to the tests/tls/fixture binary)" ;;
esac
pass_count=$(cat "$shared"/status.* 2> /dev/null | grep -c pass)
fail_count=$(cat "$shared"/status.* 2> /dev/null | grep -c fail)
job_count=$(wc -l < "$shared/jobs" | tr -d ' ')
silent_count=$((job_count - pass_count - fail_count))

if [ "$bless" = 1 ]; then
    echo "golden: blessed with $zontan"
elif [ "$silent_count" != 0 ]; then
    echo "golden: $pass_count passed, $fail_count failed, $silent_count of $job_count jobs gave no result"
    false
else
    echo "golden: $pass_count passed, $fail_count failed"
    [ "$fail_count" = 0 ]
fi
