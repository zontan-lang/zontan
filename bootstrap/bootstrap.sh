#!/bin/sh
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
work=${ZONTAN_BOOTSTRAP_DIR:-$HOME/.cache/zontan-native/bootstrap}
native_seed="$root/bootstrap/zontan-macos-arm64"
linux_seeds="linux-arm64 linux-x86-64"

case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) host=macos ;;
    Linux-aarch64 | Linux-x86_64) host=linux ;;
    *) echo "bootstrap: unsupported host $(uname -s)-$(uname -m) (supported: Darwin-arm64, Linux-aarch64, Linux-x86_64)" >&2; exit 1 ;;
esac
target=$host
if [ "${1:-}" = --target ]; then target=$2; fi
case $target in
    macos | linux) ;;
    *) echo "bootstrap: usage: bootstrap.sh [--target macos|linux]" >&2; exit 2 ;;
esac
if [ "$target" = macos ] && [ "$host" != macos ]; then
    echo "bootstrap: --target macos needs a macOS arm64 host" >&2
    exit 2
fi

rm -rf "$work"
mkdir -p "$work"
cp -R "$root/compiler" "$work/compiler"
cd "$work"

on_target() {
    if [ "$target" = "$host" ]; then
        sh -c "$1"
    else
        docker run --rm --platform linux/arm64 -v "$work:/w" -w /w alpine sh -c "$1"
    fi
}

stage() {
    echo "bootstrap: $1"
}

if [ "$host" = macos ]; then
    stage "seed (native macOS) -> stage1 ($target)"
    "$native_seed" build compiler/zontan.zt --target "$target" -o stage1
else
    case "$(uname -s)-$(uname -m)" in
        Linux-aarch64) linux_seed="$root/bootstrap/zontan-linux-arm64" ;;
        Linux-x86_64) linux_seed="$root/bootstrap/zontan-linux-x86-64" ;;
    esac
    stage "seed (native Linux) -> stage1"
    "$linux_seed" build compiler/zontan.zt -o stage1
fi
stage "stage1 -> stage2 -> stage3"
on_target "./stage1 build compiler/zontan.zt -o stage2 && ./stage2 build compiler/zontan.zt -o stage3"
cmp stage2 stage3
stage "stage2 == stage3"
stage "stage2 -> seeds (wasm, linux-arm64, linux-x86-64)"
on_target "./stage2 build compiler/zontan.zt --target wasm -o seed.wasm && ./stage2 build compiler/zontan.zt --target linux-arm64 -o seed-linux-arm64 && ./stage2 build compiler/zontan.zt --target linux-x86-64 -o seed-linux-x86-64"

refresh=true
current=true
for seed in $linux_seeds; do
    refresh="$refresh && cp $work/seed-$seed $root/bootstrap/zontan-$seed"
    cmp -s "seed-$seed" "$root/bootstrap/zontan-$seed" || current=false
done
if [ "$target" = macos ]; then
    refresh="$refresh && cp $work/stage2 $native_seed"
    cmp -s stage2 "$native_seed" || current=false
fi
if [ "$current" = true ]; then
    stage "the committed seeds are current"
else
    stage "the committed seeds are older than compiler/ (they still bootstrap); refresh them with"
    stage "  $refresh"
fi
stage "compiler at $work/stage2"
