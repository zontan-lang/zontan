#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
count=${COUNT:-1000000}
chunk=${CHUNK:-100000}
seed=${SEED:-1}
mutant_count=${MUTANT_COUNT:-20000}
corpus_file="$(go env GOROOT)/src/regexp/testdata/re2-search.txt"
mkdir -p "$HOME/.cache/zontan-native"
work=$(mktemp -d "$HOME/.cache/zontan-native/regex-oracle.XXXXXX")
trap 'rm -rf "$work"' EXIT

(cd "$here" && go build -o "$work/oracle" oracle.go)

mismatches_of() {
    sed -n 's/^summary: [0-9]* cases, \([0-9]*\) mismatches.*/\1/p' "$1"
}

compare() {
    check=$1
    cases=$2
    out=$3
    "$work/oracle" run "$cases" > "$work/go.txt"
    if "$zontan" run "$check" "$work/go.txt" > "$out" 2>&1; then
        :
    fi
    if ! grep -q '^summary:' "$out"; then
        echo "summary: 0 cases, 1 mismatches (the check stopped)" >> "$out"
    fi
}

total=0
"$work/oracle" corpus "$corpus_file" > "$work/corpus.txt"
compare "$here/check.zt" "$work/corpus.txt" "$work/corpus.out"
grep -v '^summary:' "$work/corpus.out" | head -40 || true
echo "corpus re2-search.txt: $(grep '^summary:' "$work/corpus.out")"
total=$((total + $(mismatches_of "$work/corpus.out")))

done_count=0
k=0
while [ "$done_count" -lt "$count" ]; do
    size=$chunk
    if [ $((count - done_count)) -lt "$size" ]; then
        size=$((count - done_count))
    fi
    "$zontan" run "$here/gen.zt" "$size" $((seed + k)) "$work/cases.txt"
    compare "$here/check.zt" "$work/cases.txt" "$work/chunk.out"
    grep -v '^summary:' "$work/chunk.out" | head -40 || true
    echo "generated seed $((seed + k)): $(grep '^summary:' "$work/chunk.out")"
    total=$((total + $(mismatches_of "$work/chunk.out")))
    done_count=$((done_count + size))
    k=$((k + 1))
done
echo "std.regex vs Go regexp: $total mismatches over $count generated cases and the corpus"

"$zontan" run "$here/gen.zt" "$mutant_count" "$seed" "$work/mutant-cases.txt"
cat "$work/corpus.txt" >> "$work/mutant-cases.txt"
sed -e 's/^module check$/module check_mutant/' -e 's/import std.regex /import regex_mutant /' "$here/check.zt" > "$work/check_mutant.zt"

plain_copy() {
    sed -e 's/^module regex$/module regex_mutant/' -e '/^import std.native/d' -e 's/raw_byte_at(/byte_at(/g' \
        -e 's/scan_byte(/scan_byte_plain(/g' -e 's/fail("regex/unreachable("regex/' "$@" "$root/lib/std/regex.zt"
    printf '%s\n' '' 'fn scan_byte_plain(s: Str, byte: Int, start: Int, end: Int) -> Int {' '    let mut at = start' \
        '    while at < end && byte_at(s, at) != byte {' '        at += 1' '    }' '    at' '}'
}

caught=0
mutant() {
    label=$1
    shift
    plain_copy "$@" > "$work/regex_mutant.zt"
    if cmp -s "$work/regex_mutant.zt" "$work/regex_plain.zt"; then
        printf "mutant %s: the edit did not apply\n" "$label"
        return
    fi
    compare "$work/check_mutant.zt" "$work/mutant-cases.txt" "$work/mutant.out"
    found=$(mismatches_of "$work/mutant.out")
    printf "mutant %s: %s mismatches\n" "$label" "$found"
    if [ "$found" -gt 0 ]; then
        caught=$((caught + 1))
    fi
}

plain_copy > "$work/regex_plain.zt"
cp "$work/regex_plain.zt" "$work/regex_mutant.zt"
compare "$work/check_mutant.zt" "$work/mutant-cases.txt" "$work/mutant.out"
plain=$(mismatches_of "$work/mutant.out")
echo "unmutated copy: $plain mismatches"
if [ "$plain" -ne 0 ]; then
    exit 1
fi
mutant "lazy read as greedy" -e 's/^        greedy = false$/        greedy = true/'
mutant "leftmost-longest" -e '/^                    return Some(vm.best)$/{n;n;s/^                break$/                i += 1\
                continue/;}' \
    -e 's/^                if !d.longest {$/                if false {/'
mutant "empty-match rule dropped" -e 's/if end > start || start != previous_end {/if true {/'
mutant '$ under m before \n lost' -e 's/pos == n || byte_at(text, pos) == NEWLINE/pos == n/' \
    -e 's/next < 0 || next == NEWLINE$/next < 0/'
mutant '\b at the end of the text' -e 's/let after = pos < n && is_word_byte/let after = pos >= n || is_word_byte/' \
    -e 's/let after = next >= 0 && is_word_byte/let after = next < 0 || is_word_byte/'
mutant "UTF-8 split at 0x7FF/0x800" -e 's/if width == 1 { 0x7F } else if width == 2 { 0x7FF }/if width == 1 { 0x7F } else if width == 2 { 0x800 }/'

echo "mutants caught: $caught of 6"
if [ "$total" -ne 0 ] || [ "$caught" -ne 6 ]; then
    exit 1
fi
