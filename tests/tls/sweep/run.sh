#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
goroot=$(go env GOROOT)
vendor=$goroot/src/vendor/golang.org/x/crypto
field=$goroot/src/crypto/internal/fips140/edwards25519/field
mkdir -p "$work/internal" "$work/field" "$work/cmd/sweep"
cp -R "$vendor/chacha20" "$vendor/chacha20poly1305" "$work/"
cp -R "$vendor/internal/poly1305" "$vendor/internal/alias" "$work/internal/"
cp "$field/fe_generic.go" "$field/fe_amd64_noasm.go" "$here/limbs.go" "$work/field/"
sed -e '/crypto\/internal\/fips140\/check/d' \
    -e 's#"crypto/internal/fips140/subtle"#"crypto/subtle"#' \
    -e 's#"crypto/internal/fips140deps/byteorder"#"encoding/binary"#' \
    -e 's#byteorder\.LEUint64(#binary.LittleEndian.Uint64(#g' \
    -e 's#byteorder\.LEPutUint64(#binary.LittleEndian.PutUint64(#g' \
    "$field/fe.go" > "$work/field/fe.go"
cp "$here/main.go" "$work/cmd/sweep/"
printf 'module golang.org/x/crypto\n\ngo 1.26\n' > "$work/go.mod"
(cd "$work" && go build -tags purego -o sweep ./cmd/sweep)
"$work/sweep" "$@"
