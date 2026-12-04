#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
export ZT_LOCK_ROOT=$root ZT_LOCK_POLL=0.2

fail() { echo "test_lock: FAIL $1"; exit 1; }

sh -c ". '$here/lock.sh'; trap release_locks EXIT; acquire_locks mac oracle-a; touch '$root/first-in'; sleep 1.5" &
first=$!
while [ ! -e "$root/first-in" ]; do sleep 0.1; done

start=$(date +%s)
sh -c ". '$here/lock.sh'; trap release_locks EXIT; acquire_locks docker oracle-a" > "$root/second.out"
waited=$(( $(date +%s) - start ))
[ "$waited" -ge 1 ] || fail "same oracle dir did not wait (${waited} s)"
grep -q 'waiting for oracle-a' "$root/second.out" || fail "no waiting message"
wait $first

sh -c ". '$here/lock.sh'; acquire_locks mac oracle-b" || fail "free locks not taken"
[ -d "$root/mac" ] || fail "lock dir missing"
sh -c ". '$here/lock.sh'; acquire_locks mac oracle-c" > /dev/null || fail "stale lock of a dead pid not reclaimed"

mkdir "$root/race"; echo 999999 > "$root/race/pid"
for n in 1 2 3 4 5 6; do
    sh -c ". '$here/lock.sh'; acquire_locks race >/dev/null; echo \$\$ >> '$root/race-holders'; sleep 0.6; [ \"\$(cat '$root/race/pid')\" = \$\$ ] || echo stolen >> '$root/race-stolen'" &
done
wait
[ ! -e "$root/race-stolen" ] || fail "two waiters held the reclaimed lock at once"
[ "$(wc -l < "$root/race-holders")" -eq 6 ] || fail "not every waiter got the lock in turn"

echo "test_lock: ok"
