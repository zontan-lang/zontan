#!/bin/sh
set -e
dir=$1
out=/tmp/child_lines_out
mkdir -p $out
clang -O3 -o $out/c $dir/child_lines.c
rustc -C opt-level=3 --target aarch64-unknown-linux-musl -o $out/rs $dir/child_lines.rs
go build -o $out/go $dir/child_lines.go
cp $dir/zt $out/zt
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
    echo "output: $(taskset -c 0 $out/$lang lines 1000)"
    echo "lines 10M (wall user sys maxrssKB): $(timeit $out/$lang lines 10000000)"
    echo "lines 40M (wall user sys maxrssKB): $(timeit $out/$lang lines 40000000)"
    echo "owned output: $(taskset -c 0 $out/$lang owned 1000)"
    echo "owned 10M (wall user sys maxrssKB): $(timeit $out/$lang owned 10000000)"
    echo "owned 40M (wall user sys maxrssKB): $(timeit $out/$lang owned 40000000)"
    echo "first x2000 (wall user sys maxrssKB): $(timeit $out/$lang first 2000)"
    taskset -c 0 $out/$lang hold > /dev/null &
    pid=$!
    sleep 1
    base=$(ls /proc/$pid/fd | wc -l)
    echo "hold: fds $base (stdin/out/err included), threads $(grep Threads /proc/$pid/status | awk '{print $2}'), child fds-of-sleep: $(for c in $(cat /proc/$pid/task/*/children); do ls /proc/$c/fd | wc -l; done | tr '\n' ' ')"
    wait $pid
done
