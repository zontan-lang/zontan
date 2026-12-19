#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
export ZT_LOCK_ROOT=$root/locks ZT_ORACLE=$root/oracle ZT_OUTSIDE_STAGED=$root/outside ZT_VERIFY_PASSED=$root/passed

fail() { echo "test_bootstrap: FAIL $1"; cat "$root/out"; exit 1; }

mkdir -p "$root/repo/compiler" "$root/repo/lib" "$root/repo/bootstrap" "$root/outside"
cat > "$root/repo/bootstrap/bootstrap.sh" <<'EOF'
mkdir -p "$ZONTAN_BOOTSTRAP_DIR" && cd "$ZONTAN_BOOTSTRAP_DIR"
echo same > stage2
echo "$FAKE_STAGE3" > stage3
chmod +x stage2 stage3
printf '%s\n' "$FAKE_LOG"
exit 1
EOF

verify_failed_bootstrap() {
    rm -rf "$ZT_ORACLE"
    if FAKE_STAGE3=$1 FAKE_LOG=$2 sh "$here/../verify.sh" --mac "$root/repo" > "$root/out" 2>&1; then fail "verify passed a failed bootstrap"; fi
    [ ! -e "$ZT_ORACLE/stage2.key" ] || fail "stage2.key written after a failed bootstrap"
}

verify_failed_bootstrap same 'wasm backend does not support `Bytes`, `Chunks` or the functions that use them yet'
grep -q 'wasm backend does not support' "$root/out" || fail "seed build error hidden"
grep -q 'verify: bootstrap failed (log above)' "$root/out" || fail "seed build failure not reported as a bootstrap failure"

verify_failed_bootstrap other 'stage2 stage3 differ: char 1, line 1'
grep -q 'verify: fixed point lost' "$root/out" || fail "fixed point loss not reported"

echo "test_bootstrap: ok"
