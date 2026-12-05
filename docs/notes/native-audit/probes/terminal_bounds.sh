#!/bin/sh
set -u
root=$(cd "$(dirname "$0")/../../../.." && pwd)
zontan=${1:-$root/bin/zontan}
w=$(mktemp -d)
trap 'rm -rf "$w"' EXIT
cp -R "$root/lib/std" "$w/std"
perl -0pi -e 's/^import std\.native \(/import std.io (raw_mode)\nimport std.native (sys_terminal, terminal_keep, /m' "$w/std/csv.zt"
cat >> "$w/std/csv.zt" <<'ZT'

const NO_SUCH_FD: Int = 999
const EBADF_RESULT: Int = -9
const EINVAL_RESULT: Int = -22

test "sys_terminal passes a request it knows with a buffer that fits" {
    assert sys_terminal(NO_SUCH_FD, 0, new_str(80)) == EBADF_RESULT
    assert sys_terminal(NO_SUCH_FD, 1, new_str(80)) == EBADF_RESULT
    assert sys_terminal(NO_SUCH_FD, 2, new_str(8)) == EBADF_RESULT
}

test "sys_terminal refuses a request past window size" {
    assert sys_terminal(NO_SUCH_FD, 3, new_str(80)) == EINVAL_RESULT
    assert sys_terminal(NO_SUCH_FD, -1, new_str(80)) == EINVAL_RESULT
}

test "sys_terminal refuses settings buffers under 80 bytes" {
    assert sys_terminal(NO_SUCH_FD, 0, new_str(79)) == EINVAL_RESULT
    assert sys_terminal(NO_SUCH_FD, 1, new_str(79)) == EINVAL_RESULT
}

test "sys_terminal refuses a window buffer under 8 bytes" {
    assert sys_terminal(NO_SUCH_FD, 2, new_str(7)) == EINVAL_RESULT
}

test "sys_terminal refuses an inline buffer" {
    assert sys_terminal(NO_SUCH_FD, 2, "ab") == EINVAL_RESULT
}

test "terminal_keep refuses settings under 80 bytes and keeps 80" uses io {
    let refused = raw_mode(false)
    assert terminal_keep(new_str(79)) == EINVAL_RESULT
    assert terminal_keep("ab") == EINVAL_RESULT
    assert terminal_keep(new_str(80)) == 1
}
ZT
ZONTAN_STD_DIR="$w/std" "$zontan" test std.csv </dev/null
