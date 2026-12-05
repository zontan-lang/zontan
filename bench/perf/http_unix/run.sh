#!/bin/sh
set -e
dir=$1
out=/tmp/http_unix_out
mkdir -p $out
clang++ -O3 -std=c++20 -o $out/cpp $dir/http_unix.cpp -lpthread
rustc -C opt-level=3 --target aarch64-unknown-linux-musl -o $out/rs $dir/http_unix.rs
go build -o $out/go $dir/http_unix.go
cp $dir/zt $out/zt
cd $out
for round in 1 2 3 4 5; do
    for lang in cpp rs go zt; do
        rm -f http_unix.sock
        r=$( { echo 40000 | /usr/bin/time -f "%e %U %S %M" taskset -c 0 ./$lang > check; } 2>&1 | tail -1)
        echo "round $round $lang $(cat check) $r"
    done
done
