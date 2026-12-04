#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
out=$1
work=$(mktemp -d)
vendor=$(go env GOROOT)/src/vendor/golang.org/x/crypto
mkdir -p "$work/internal" "$work/cmd/aead" "$out"
cp -R "$vendor/chacha20" "$vendor/chacha20poly1305" "$work/"
cp -R "$vendor/internal/poly1305" "$vendor/internal/alias" "$work/internal/"
cp "$here/aead.go" "$work/cmd/aead/main.go"
printf 'module golang.org/x/crypto\n\ngo 1.26\n' > "$work/go.mod"
(cd "$work" && go build -o "$out/aead_go" ./cmd/aead)
rm -rf "$work"
"$root/bin/zontan" build "$here/aead.zt" -o "$out/aead_zt"
