#!/bin/sh
set -u

usage="usage: tests/stdout/run.sh
Builds every tests/stdout/<name>.zt with \$ZONTAN build (default bin/zontan), optimized and --no-opt, and runs the
rows of rows.zt against both sets: closed stdout, a closed pipe with SIGPIPE default and ignored, /dev/full (Linux),
a non-blocking pipe, signals during a slow write, a task, exit and abort with stdout closed. On arm64 it also builds
each program that the wasm backend takes for wasm, wraps it in the wasm engine, and runs the rows on that set."
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
case ${1:-} in
    -h|--help) echo "$usage"; exit 0 ;;
esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/opt" "$work/no-opt"
for source in "$here"/*.zt; do
    name=$(basename "$source" .zt)
    for variant in opt no-opt; do
        flag=""
        if [ $variant = no-opt ]; then flag=--no-opt; fi
        if ! (cd "$here" && $zontan build "$name.zt" $flag -o "$work/$variant/$name" > "$work/build.log" 2>&1); then
            echo "FAIL tests/stdout/$name.zt does not build ($variant)"
            cat "$work/build.log"
            exit 1
        fi
    done
done
sets="$work/opt $work/no-opt"
case $(uname -m) in
    arm64 | aarch64)
        mkdir "$work/wasm-engine"
        sets="$sets $work/wasm-engine"
        for source in "$here"/*.zt; do
            name=$(basename "$source" .zt)
            if (cd "$here" && $zontan build "$name.zt" --target wasm -o "$work/$name.wasm" > "$work/build.log" 2>&1); then
                if ! $zontan build "$work/$name.wasm" -o "$work/wasm-engine/$name" > "$work/build.log" 2>&1; then
                    echo "FAIL tests/stdout/$name.zt: the wasm engine does not take it"
                    cat "$work/build.log"
                    exit 1
                fi
            elif ! grep -q "wasm backend does not support" "$work/build.log"; then
                echo "FAIL tests/stdout/$name.zt does not build for wasm"
                cat "$work/build.log"
                exit 1
            fi
        done ;;
esac
(cd "$here" && $zontan run --allow-run --allow-read --allow-write="$work,/dev/full" rows.zt "$work" $sets)
