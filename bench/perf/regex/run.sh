#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
work=${WORK:-$HOME/.cache/zontan-native/regex-bench}
runs=${RUNS:-3}
langs=${LANGS:-"zt go cpp rs"}
rows=${*:-"filter_prefix filter_inner filter_classes filter_alternation filter_case words captures replace split validate linear10 linear20 linear40"}
mkdir -p "$work/bin" "$work/corpus"

ZONTAN_CPUS=1
export ZONTAN_CPUS

"$root/bin/zontan" build "$here/gen.zt" -o "$work/bin/gen"
[ "$work/corpus/emails.txt" -nt "$here/gen.zt" ] || "$work/bin/gen" "$work/corpus"
for lang in $langs; do
    case $lang in
        zt) "$root/bin/zontan" build "$here/rows.zt" -o "$work/bin/zt" ;;
        go) (cd "$here" && go build -o "$work/bin/go" rows.go) ;;
        cpp) clang++ -std=c++17 -O2 -o "$work/bin/cpp" "$here/rows.cpp" ;;
        rs) cargo build --quiet --release --manifest-path "$here/rust/Cargo.toml" --target-dir "$work/rust-target" &&
            cp "$work/rust-target/release/regex_bench" "$work/bin/rs" ;;
    esac
done

measure() {
    if [ "$(uname -s)" = Darwin ]; then
        /usr/bin/time -l "$@" 2> "$work/time" > "$work/out"
        awk '/real/ { t = $1 } /maximum resident/ { m = $1 / 1048576 } END { printf "%.2f %.0f\n", t, m }' "$work/time"
    else
        /usr/bin/time -f "%e %M" "$@" 2> "$work/time" > "$work/out"
        awk 'END { printf "%.2f %.0f\n", $1, $2 / 1024 }' "$work/time"
    fi
}

printf "%-20s" row
for lang in $langs; do printf " %16s" "$lang s/MB"; done
printf "  result\n"
for row in $rows; do
    printf "%-20s" "$row"
    expected=""
    for lang in $langs; do
        if [ "$lang" = cpp ] && case $row in linear*) true ;; *) false ;; esac; then
            printf " %16s" "skip"
            continue
        fi
        best=""
        for i in $(seq "$runs"); do
            got=$(measure "$work/bin/$lang" "$row" "$work/corpus")
            if [ -z "$best" ] || awk -v a="${got% *}" -v b="${best% *}" 'BEGIN { exit !(a < b) }'; then best=$got; fi
        done
        result=$(cat "$work/out")
        printf " %16s" "$(echo "$best" | tr ' ' /)"
        if [ -z "$expected" ]; then expected=$result; elif [ "$result" != "$expected" ]; then printf " [%s DIFFERS: %s]" "$lang" "$result"; fi
    done
    printf "  %s\n" "${expected#* }"
done
