#!/bin/sh
set -u

usage="usage: tests/fs/run.sh
Builds tests/fs/pages.zt with \$ZONTAN (default bin/zontan), optimized and --no-opt, and kills it at every step
of three journaled transactions: after each kill, recovery must leave the last committed generation, and a
second run must finish all three. Then, where the host has them: tests/fs/oracle.c reads and locks the files
Zontan wrote (pread, pwrite, open-file locks), and the sqlite3 program holds its lock bytes against Zontan's."
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
case ${1:-} in
    -h|--help) echo "$usage"; exit 0 ;;
esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0
generations=3

fail() {
    echo "FAIL tests/fs: $*"
    failures=$((failures + 1))
}

built() {
    name=$1
    variant=$2
    flag=""
    if [ "$variant" = no-opt ]; then flag=--no-opt; fi
    if ! (cd "$here" && $zontan build "$name.zt" $flag -o "$work/$variant-$name" > "$work/build.log" 2>&1); then
        echo "FAIL tests/fs/$name.zt does not build ($variant)"
        cat "$work/build.log"
        exit 1
    fi
}

expected_after() {
    stop=$1
    last=$(sed -n 's/^committed //p' "$work/killed.out" | tail -n 1)
    if [ -n "$last" ]; then
        echo "generation $last"
    elif [ "$stop" = 1 ]; then
        echo "generation none"
    else
        echo "generation 0"
    fi
}

kill_points() {
    pages=$1
    variant=$2
    "$pages" "$work/whole-$variant" run $generations 0 > "$work/whole.out" 2>&1
    steps=$(sed -n 's/^done [0-9]* steps //p' "$work/whole.out")
    if [ -z "$steps" ] || [ "$steps" = 0 ]; then
        fail "pages ($variant) did not finish: $(cat "$work/whole.out")"
        return
    fi
    stop=1
    while [ "$stop" -le "$steps" ]; do
        dir="$work/kill-$variant-$stop"
        "$pages" "$dir" run $generations "$stop" > "$work/killed.out" 2>&1
        code=$?
        if [ "$code" != 137 ]; then
            fail "pages ($variant) stopped at step $stop exited $code: $(cat "$work/killed.out")"
        fi
        want=$(expected_after "$stop")
        got=$("$pages" "$dir" check 2>&1)
        if [ "$got" != "$want" ]; then
            fail "pages ($variant) after a kill at step $stop: $got, want $want"
        fi
        "$pages" "$dir" run $generations 0 > "$work/resumed.out" 2>&1
        if ! grep -q "^done $generations " "$work/resumed.out" || [ "$("$pages" "$dir" check 2>&1)" != "generation $generations" ]; then
            fail "pages ($variant) did not finish after a kill at step $stop: $(cat "$work/resumed.out")"
        fi
        stop=$((stop + 1))
    done
    echo "pages ($variant): $steps kill points recovered"
}

for variant in opt no-opt; do
    built pages $variant
    kill_points "$work/$variant-pages" $variant
done

held_within() {
    tries=0
    while [ ! -e "$1.held" ] && [ "$tries" -lt 200 ]; do
        sleep 0.05
        tries=$((tries + 1))
    done
    [ -e "$1.held" ]
}

same_or_fail() {
    if [ "$1" != "$2" ]; then
        fail "$3: got
$1
want
$2"
    fi
}

c_oracle() {
    peer=$1
    if ! cc -O2 -Wall -o "$work/oracle" "$here/oracle.c" 2> "$work/cc.log"; then
        fail "oracle.c does not build: $(cat "$work/cc.log")"
        return
    fi
    oracle="$work/oracle"
    "$oracle" write "$work/c.db"
    "$peer" write "$work/z.db"
    want="bytes 68454c6c6f00000070616765 size 12"
    same_or_fail "$("$peer" read "$work/c.db")" "$want" "read_at of a file C wrote with pwrite"
    same_or_fail "$("$oracle" read "$work/z.db")" "$want" "pread of a file Zontan wrote with write_at"
    for mode in ofd posix; do
        rm -f "$work/c.db.held"
        "$oracle" hold "$work/c.db" exclusive 1073741824 1 2 $mode &
        held_within "$work/c.db" || fail "C did not take its $mode lock"
        same_or_fail "$("$peer" probe "$work/c.db")" "0+0 busy
0+4 taken
1073741824+1 busy
1073741825+1 taken
1073741826+510 taken" "try_lock while C holds byte 1073741824 ($mode)"
        wait
    done
    for kind in shared exclusive; do
        rm -f "$work/z.db.held"
        "$peer" hold "$work/z.db" $kind 1073741826 510 2000 &
        held_within "$work/z.db" || fail "Zontan did not take its $kind lock"
        same_or_fail "$("$oracle" probe "$work/z.db")" "0+0 busy
0+4 taken
1073741824+1 taken
1073741825+1 taken
1073741826+510 busy" "C F_OFD_SETLK while Zontan holds the $kind range"
        wait
    done
    echo "oracle: pread, pwrite and locks agree with C"
}

sqlite_oracle() {
    peer=$1
    db="$work/s.db"
    sqlite3 "$db" "CREATE TABLE t(x); INSERT INTO t VALUES (1);"
    (echo "BEGIN EXCLUSIVE;"; echo "SELECT 'held';"; sleep 2; echo "COMMIT;") | sqlite3 "$db" > "$work/sqlite.out" &
    tries=0
    while ! grep -q held "$work/sqlite.out" 2> /dev/null && [ "$tries" -lt 200 ]; do
        sleep 0.05
        tries=$((tries + 1))
    done
    got=$("$peer" probe "$db")
    case $got in
        *"1073741826+510 busy"*) ;;
        *) fail "try_lock on SQLite's shared bytes while sqlite3 holds EXCLUSIVE: $got" ;;
    esac
    wait
    rm -f "$db.held"
    "$peer" hold "$db" exclusive 1073741826 510 2000 &
    held_within "$db" || fail "Zontan did not take SQLite's shared bytes"
    if sqlite3 "$db" "SELECT count(*) FROM t;" > "$work/sqlite.read" 2>&1; then
        fail "sqlite3 read while Zontan holds its shared bytes exclusive: $(cat "$work/sqlite.read")"
    fi
    wait
    rm -f "$db.held"
    "$peer" hold "$db" shared 1073741826 510 2000 &
    held_within "$db" || fail "Zontan did not take SQLite's shared bytes shared"
    same_or_fail "$(sqlite3 "$db" "SELECT count(*) FROM t;" 2>&1)" "1" "sqlite3 read beside Zontan's shared lock"
    if sqlite3 "$db" "INSERT INTO t VALUES (2);" > "$work/sqlite.write" 2>&1; then
        fail "sqlite3 wrote while Zontan holds a shared lock"
    fi
    wait
    same_or_fail "$(sqlite3 "$db" "INSERT INTO t VALUES (2); SELECT count(*) FROM t;" 2>&1)" "2" "sqlite3 write after Zontan let go"
    echo "oracle: sqlite3 and Zontan exclude each other on SQLite's lock bytes"
}

built peer opt
if command -v cc > /dev/null; then c_oracle "$work/opt-peer"; else echo "oracle: no cc, C oracle skipped"; fi
if command -v sqlite3 > /dev/null; then sqlite_oracle "$work/opt-peer"; else echo "oracle: no sqlite3, SQLite oracle skipped"; fi

if [ "$failures" != 0 ]; then
    exit 1
fi
