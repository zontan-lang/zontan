#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
export ZT_LOCK_ROOT=$root/locks ZT_ORACLE=$root/oracle ZT_OUTSIDE_STAGED=$root/outside ZT_VERIFY_PASSED=$root/passed
export ZT_FUZZ_SEEDS=1
. "$here/passed.sh"

fail() { echo "test_passed: FAIL $1"; [ ! -f "$root/out" ] || cat "$root/out"; exit 1; }

mkdir -p "$root/repo/compiler" "$root/outside/library"
echo one > "$root/repo/compiler/a.zt"
echo library > "$root/outside/library/l.zt"

unchanged=$(tree_digest "$root/repo")
[ "$(tree_digest "$root/repo")" = "$unchanged" ] || fail "the digest of an unchanged tree moved"
echo two > "$root/repo/compiler/a.zt"
[ "$(tree_digest "$root/repo")" != "$unchanged" ] || fail "new content kept the digest"
echo one > "$root/repo/compiler/a.zt"
mv "$root/repo/compiler/a.zt" "$root/repo/compiler/b.zt"
[ "$(tree_digest "$root/repo")" != "$unchanged" ] || fail "a renamed file kept the digest"
mv "$root/repo/compiler/b.zt" "$root/repo/compiler/a.zt"
echo more > "$root/repo/compiler/c.zt"
[ "$(tree_digest "$root/repo")" != "$unchanged" ] || fail "an added file kept the digest"
rm "$root/repo/compiler/c.zt"
[ "$(tree_digest "$root/repo")" = "$unchanged" ] || fail "the restored tree did not get its digest back"

verify_runs() {
    if sh "$here/../verify.sh" "$@" "$root/repo" > "$root/out" 2>&1; then return 1; fi
    grep -q 'verify: bootstrap failed' "$root/out" || fail "verify stopped somewhere else than the missing bootstrap"
}
verify_is_skipped() {
    sh "$here/../verify.sh" "$@" "$root/repo" > "$root/out" 2>&1 || return 1
    grep -q '^verify: ok (this tree passed the same verify on .* and was not run again' "$root/out"
}

verify_runs --mac || fail "a tree that never passed was skipped"
[ ! -e "$root/passed" ] || fail "a failed run was remembered as a pass"

remember_pass "$(pass_key "mac copy quick=0 seeds=1 count=200" "$root/repo" "$root/outside")"
verify_is_skipped --mac || fail "a tree that passed was run again"
verify_runs --mac --force || fail "--force did not run a tree that passed"
verify_runs --mac --quick || fail "a full pass was taken for a --quick pass"
verify_runs --host || fail "a --mac pass was taken for a --host pass"
(ZT_FUZZ_SEEDS="1 2"; verify_runs --mac) || fail "a pass with one fuzz seed was taken for a pass with two"

echo changed > "$root/repo/compiler/a.zt"
verify_runs --mac || fail "a changed tree was skipped"
key_at_start=$(pass_key "mac copy quick=1 seeds=1 count=100" "$root/repo" "$root/outside")
echo edited during the run > "$root/repo/compiler/a.zt"
if remember_pass_of_untouched_trees "$key_at_start" "mac copy quick=1 seeds=1 count=100" "$root/repo" "$root/outside"; then fail "an edited tree was reported as remembered"; fi
echo changed > "$root/repo/compiler/a.zt"
verify_runs --mac --quick || fail "a run whose tree was edited on the way was remembered as a pass"
remember_pass_of_untouched_trees "$key_at_start" "mac copy quick=1 seeds=1 count=100" "$root/repo" "$root/outside"
verify_is_skipped --mac --quick || fail "a run whose tree stayed untouched was not remembered"
echo one > "$root/repo/compiler/a.zt"
verify_is_skipped --mac || fail "the tree that passed was run again after its content came back"
echo changed > "$root/outside/library/l.zt"
verify_runs --mac || fail "a changed outside repository was skipped"

echo "test_passed: ok"
