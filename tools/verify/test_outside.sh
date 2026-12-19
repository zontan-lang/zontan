#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
export ZONTAN_OUTSIDE_CACHE=$root/cache ZT_OUTSIDE_REPOS=$root/repos

fail() { echo "test_outside: FAIL $1"; cat "$root/out"; exit 1; }

mkdir -p "$root/zontan/bench/shapes/lib-none"
: > "$root/zontan/bench/shapes/lib-none/libs"

git init --quiet "$root/library"
printf 'fn main() {}\n' > "$root/library/good.zt"
printf 'test "t" {}\n' > "$root/library/tested.zt"
git -C "$root/library" add .
git -C "$root/library" -c user.name=t -c user.email=t@t commit --quiet -m init

cat > "$root/stub" <<'STUB'
#!/bin/sh
for argument in "$@"; do
    case $argument in
        *broken*) echo "stub: rejected $argument"; exit 1 ;;
    esac
done
exit 0
STUB
chmod +x "$root/stub"

echo "$root/library HEAD" > "$root/repos"
sh "$here/outside.sh" stage "$root/zontan" "$root/staged" > "$root/out" 2>&1 || fail "stage failed"
[ -f "$root/staged/library/good.zt" ] || fail "file not staged"

sh "$here/outside.sh" run "$root/stub" "$root/staged" > "$root/out" 2>&1 || fail "run failed on good files"
grep -q '^outside: 1 repositories, 2 files, 0 failed steps$' "$root/out" || fail "summary line"

cp "$root/staged/library/good.zt" "$root/staged/library/broken.zt"
if sh "$here/outside.sh" run "$root/stub" "$root/staged" > "$root/out" 2>&1; then fail "run passed a rejected file"; fi
grep -q '^FAIL outside library/broken.zt: check$' "$root/out" || fail "FAIL line"
grep -q 'stub: rejected' "$root/out" || fail "log of failing step hidden"
grep -q '^outside: 1 repositories, 3 files, 2 failed steps$' "$root/out" || fail "summary of failures"

echo "$root/library no-such-revision" > "$root/repos"
if sh "$here/outside.sh" stage "$root/zontan" "$root/staged2" > "$root/out" 2>&1; then fail "stage accepted an unknown revision"; fi
grep -q 'has no revision no-such-revision' "$root/out" || fail "unknown revision message"

mkdir -p "$root/reader"
printf 'test "x" uses io { read_all() }\n' > "$root/reader/a.zt"
printf 'x\n' > "$root/reader/broken.zt"
cat > "$root/readstub" <<'STUB'
#!/bin/sh
cat > /dev/null
case "$*" in *broken*) exit 1 ;; esac
exit 0
STUB
chmod +x "$root/readstub"
mkdir "$root/readerstaged" && cp -R "$root/reader" "$root/readerstaged/reader"
if sh "$here/outside.sh" run "$root/readstub" "$root/readerstaged" > "$root/out" 2>&1; then fail "a step ate the file list"; fi
grep -q 'broken.zt: check' "$root/out" || fail "file after a stdin-reading step not checked"

cat > "$root/killstub" <<'STUB'
#!/bin/sh
case "$*" in *broken*) kill -9 $PPID ;; esac
exit 0
STUB
chmod +x "$root/killstub"
if sh "$here/outside.sh" run "$root/killstub" "$root/readerstaged" > "$root/out" 2>&1; then fail "a file job that died passed"; fi
grep -q '^FAIL outside reader/broken.zt: gave no result$' "$root/out" || fail "dead job not named"

mkdir "$root/meeting" "$root/meetingstaged" "$root/meetingstaged/pair"
printf 'x\n' > "$root/meetingstaged/pair/one.zt"
printf 'x\n' > "$root/meetingstaged/pair/two.zt"
cat > "$root/meetingstub" <<STUB
#!/bin/sh
touch "$root/meeting/\$(basename "\$2")"
for attempt in 1 2 3 4 5 6 7 8 9 10; do
    [ -e "$root/meeting/one.zt" ] && [ -e "$root/meeting/two.zt" ] && exit 0
    sleep 1
done
exit 1
STUB
chmod +x "$root/meetingstub"
OUTSIDE_JOBS=2 sh "$here/outside.sh" run "$root/meetingstub" "$root/meetingstaged" > "$root/out" 2>&1 || fail "two files did not run at the same time"

mkdir "$root/empty"
if sh "$here/outside.sh" run "$root/stub" "$root/empty" > "$root/out" 2>&1; then fail "run passed an empty staged directory"; fi
grep -q 'nothing staged' "$root/out" || fail "empty staged message"

echo "test_outside: ok"
