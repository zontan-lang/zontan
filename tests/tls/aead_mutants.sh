#!/bin/sh
set -u
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan="$root/bin/zontan"
w=$(mktemp -d)
trap 'rm -rf "$w"' EXIT

if [ -z "${ZONTAN_TLS_VECTORS:-}" ]; then
    echo "aead_mutants: set ZONTAN_TLS_VECTORS to the vector cache" >&2
    exit 2
fi

mutated() {
    rm -rf "$w/std"
    cp -R "$root/lib/std" "$w/std"
    file=$1
    shift
    while [ $# -ge 2 ]; do
        cp "$w/std/$file" "$w/before"
        FROM=$1 TO=$2 perl -pi -e 's/\Q$ENV{FROM}\E/$ENV{TO}/' "$w/std/$file"
        if cmp -s "$w/before" "$w/std/$file"; then
            echo "mutant: \`$1\` was not found in lib/std/$file" >&2
            exit 1
        fi
        shift 2
    done
}

survived=0
try_mutant() {
    name=$1
    shift
    mutated "$@"
    caught=""
    for module in std.crypto std.tls_cipher; do
        if ! ZONTAN_STD_DIR="$w/std" "$zontan" test $module > "$w/$name.$module.txt" 2>&1; then
            caught="${caught:+$caught, }$module"
        fi
    done
    if [ -z "$caught" ]; then
        echo "mutant $name survived" >&2
        survived=1
    else
        echo "mutant $name caught by $caught"
    fi
}

try_mutant aes-constant-nonce crypto.zt \
    'aes_gcm_seal_framed("aes_gcm_seal", key, random_bytes(NONCE_SIZE)' 'aes_gcm_seal_framed("aes_gcm_seal", key, b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"'
try_mutant chacha-constant-nonce crypto.zt \
    'chacha20_poly1305_seal_framed("chacha20_poly1305_seal", key, random_bytes(NONCE_SIZE)' 'chacha20_poly1305_seal_framed("chacha20_poly1305_seal", key, b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"'
try_mutant aes-unchecked-tag tls_cipher.zt \
    'if !equal_constant_time(tag, data.slice(at + text_len, at + text_len + TAG_SIZE)) {' 'if false {' \
    'if !equal_constant_time(s.tag, data.slice(at + text_len, at + text_len + TAG_SIZE)) {' 'if false {'
try_mutant chacha-unchecked-tag tls_cipher.zt \
    'if !equal_constant_time(tag, data.slice(at + text_len, at + len)) {' 'if false {'
try_mutant aes-aad-untagged tls_cipher.zt \
    'plaintext.len(), aad, out, NONCE_SIZE)' 'plaintext.len(), b"", out, NONCE_SIZE)' \
    'aes_gcm_open_with(supports_aes_gcm(), key, sealed, sealed, NONCE_SIZE, sealed.len() - NONCE_SIZE, aad)' 'aes_gcm_open_with(supports_aes_gcm(), key, sealed, sealed, NONCE_SIZE, sealed.len() - NONCE_SIZE, b"")'
try_mutant chacha-aad-untagged tls_cipher.zt \
    'seal_into(out, NONCE_SIZE, key, nonce, plaintext, aad)' 'seal_into(out, NONCE_SIZE, key, nonce, plaintext, b"")' \
    'open_range(key, sealed, sealed, NONCE_SIZE, sealed.len() - NONCE_SIZE, aad)' 'open_range(key, sealed, sealed, NONCE_SIZE, sealed.len() - NONCE_SIZE, b"")'
try_mutant nonce-missing tls_cipher.zt \
    'put_range(out, 0, nonce, 0, NONCE_SIZE)' 'put_range(out, 0, to_bytes(zeroed_str(NONCE_SIZE)), 0, NONCE_SIZE)'
exit $survived
