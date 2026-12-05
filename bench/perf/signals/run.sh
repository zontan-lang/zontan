#!/bin/sh
set -e
dir=$1
out=/tmp/signals_out
mkdir -p $out
clang -O3 -o $out/driver $dir/driver.c
clang -O3 -o $out/c $dir/signals.c
rustc -C opt-level=3 --target aarch64-unknown-linux-musl -o $out/rs $dir/signals.rs
go build -o $out/go $dir/signals.go
cp $dir/zt $out/zt
for round in 1 2 3; do
    for lang in c rs go zt; do
        echo "round $round $lang $(taskset -c 0 $out/driver $out/$lang)"
    done
done
