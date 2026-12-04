#!/bin/sh
set -eu
if [ $# -ne 2 ]; then
    echo "usage: build.sh <goos> <goarch>   (prints the fixture binary path)" >&2
    exit 2
fi
goos=$1
goarch=$2
here=$(cd "$(dirname "$0")" && pwd)
hash=$( (go version; cat "$here/server.go") | shasum -a 256 | cut -c1-16)
dir=${ZONTAN_CACHE:-$HOME/.cache/zontan-native}/tls-fixture/$hash
binary=$dir/server-$goos-$goarch
if [ ! -x "$binary" ]; then
    mkdir -p "$dir"
    CGO_ENABLED=0 GOOS=$goos GOARCH=$goarch go build -trimpath -o "$binary" "$here/server.go"
fi
echo "$binary"
