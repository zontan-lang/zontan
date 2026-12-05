#!/bin/sh
set -e
dir=$1
out=/tmp/file_offsets_out
data=$out/data.bin
mkdir -p $out
clang -O3 -o $out/c $dir/file_offsets.c
rustc -C opt-level=3 --target aarch64-unknown-linux-musl -o $out/rs $dir/file_offsets.rs
go build -o $out/go $dir/file_offsets.go
cp $dir/zt $out/zt
head -c 1073741824 /dev/urandom > $data
cat $data > /dev/null
timeit() {
    best=""
    for i in 1 2 3; do
        r=$( { /usr/bin/time -f "%e %U %S %M" taskset -c 0 "$@" >/dev/null; } 2>&1 | tail -1)
        best="$best
$r"
    done
    echo "$best" | sed '/^$/d' | sort -n | head -1
}
for lang in c rs go zt; do
    echo "== $lang"
    echo "check: $(taskset -c 0 $out/$lang read $data 1000) $(taskset -c 0 $out/$lang lock $data 10)"
    echo "read 100k (wall user sys maxrssKB): $(timeit $out/$lang read $data 100000)"
    echo "read 1M (wall user sys maxrssKB): $(timeit $out/$lang read $data 1000000)"
    echo "write 1M (wall user sys maxrssKB): $(timeit $out/$lang write $data 1000000)"
    echo "lock 1M (wall user sys maxrssKB): $(timeit $out/$lang lock $data 1000000)"
    echo "sync 2000 (wall user sys maxrssKB): $(timeit $out/$lang sync $data 2000)"
done
