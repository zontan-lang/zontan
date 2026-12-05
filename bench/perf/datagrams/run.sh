#!/bin/sh
set -e
dir=$1
out=/tmp/datagrams_out
mkdir -p $out
clang -O3 -o $out/c $dir/datagrams.c
rustc -C opt-level=3 --target aarch64-unknown-linux-musl -o $out/rs $dir/datagrams.rs
go build -o $out/go $dir/datagrams.go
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
    echo "check: $(taskset -c 0 $out/$lang udp_rtt 10) $(taskset -c 0 $out/$lang udp_recv 10) $(taskset -c 0 $out/$lang unix_rtt 10)"
    echo "udp_rtt 200k (wall user sys maxrssKB): $(timeit $out/$lang udp_rtt 200000)"
    echo "udp_send 1M (wall user sys maxrssKB): $(timeit $out/$lang udp_send 1000000)"
    echo "udp_recv 100k (wall user sys maxrssKB): $(timeit $out/$lang udp_recv 100000)"
    echo "udp_recv 1M (wall user sys maxrssKB): $(timeit $out/$lang udp_recv 1000000)"
    echo "unix_rtt 200k (wall user sys maxrssKB): $(timeit $out/$lang unix_rtt 200000)"
done
