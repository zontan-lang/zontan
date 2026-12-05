#!/bin/sh
set -u
root=$(cd "$(dirname "$0")/../../../.." && pwd)
zontan=${1:-$root/bin/zontan}
w=$(mktemp -d)
trap 'rm -rf "$w"' EXIT
cp -R "$root/lib/std" "$w/std"
perl -0pi -e 's/^import std\.native \(/import std.native (sys_pread, sys_pwrite, sys_ftruncate, sys_fsync, sys_file_lock, sys_fstat, /m' "$w/std/csv.zt"
cat >> "$w/std/csv.zt" <<'ZT'

const NO_SUCH_FD: Int = 999
const EBADF_RESULT: Int = -9
const EINVAL_RESULT: Int = -22

test "sys_pread passes a slice that fits" {
    assert sys_pread(NO_SUCH_FD, new_str(16), 0, 16, 0) == EBADF_RESULT
    assert sys_pread(NO_SUCH_FD, new_str(16), 4, 12, 100) == EBADF_RESULT
    assert sys_pread(NO_SUCH_FD, new_str(16), 16, 0, 0) == EBADF_RESULT
}

test "sys_pread refuses an inline buffer" {
    assert sys_pread(NO_SUCH_FD, "ab", 0, 2, 0) == EINVAL_RESULT
}

test "sys_pread refuses a negative at, count or offset" {
    assert sys_pread(NO_SUCH_FD, new_str(16), -1, 1, 0) == EINVAL_RESULT
    assert sys_pread(NO_SUCH_FD, new_str(16), 0, -1, 0) == EINVAL_RESULT
    assert sys_pread(NO_SUCH_FD, new_str(16), 0, 1, -1) == EINVAL_RESULT
}

test "sys_pread refuses a slice past the buffer" {
    assert sys_pread(NO_SUCH_FD, new_str(16), 0, 17, 0) == EINVAL_RESULT
    assert sys_pread(NO_SUCH_FD, new_str(16), 5, 12, 0) == EINVAL_RESULT
}

test "sys_pwrite passes a slice that fits, inline data too" {
    assert sys_pwrite(NO_SUCH_FD, new_str(16), 4, 12, 0) == EBADF_RESULT
    assert sys_pwrite(NO_SUCH_FD, "ab", 0, 2, 0) == EBADF_RESULT
}

test "sys_pwrite refuses a negative at, count or offset" {
    assert sys_pwrite(NO_SUCH_FD, new_str(16), -1, 1, 0) == EINVAL_RESULT
    assert sys_pwrite(NO_SUCH_FD, new_str(16), 0, -1, 0) == EINVAL_RESULT
    assert sys_pwrite(NO_SUCH_FD, new_str(16), 0, 1, -1) == EINVAL_RESULT
}

test "sys_pwrite refuses a slice past the data" {
    assert sys_pwrite(NO_SUCH_FD, new_str(16), 0, 17, 0) == EINVAL_RESULT
    assert sys_pwrite(NO_SUCH_FD, new_str(16), 5, 12, 0) == EINVAL_RESULT
    assert sys_pwrite(NO_SUCH_FD, "ab", 0, 3, 0) == EINVAL_RESULT
}

test "sys_ftruncate refuses a negative size" {
    assert sys_ftruncate(NO_SUCH_FD, 0) == EBADF_RESULT
    assert sys_ftruncate(NO_SUCH_FD, -1) == EINVAL_RESULT
}

test "sys_fsync passes any descriptor to the kernel" {
    assert sys_fsync(NO_SUCH_FD) == EBADF_RESULT
}

test "sys_file_lock passes the three kinds" {
    assert sys_file_lock(NO_SUCH_FD, 0, 0, 0) == EBADF_RESULT
    assert sys_file_lock(NO_SUCH_FD, 1, 10, 5) == EBADF_RESULT
    assert sys_file_lock(NO_SUCH_FD, 2, 0, 0) == EBADF_RESULT
}

test "sys_file_lock refuses a kind past unlock" {
    assert sys_file_lock(NO_SUCH_FD, 3, 0, 0) == EINVAL_RESULT
    assert sys_file_lock(NO_SUCH_FD, -1, 0, 0) == EINVAL_RESULT
}

test "sys_file_lock refuses a negative offset or length" {
    assert sys_file_lock(NO_SUCH_FD, 1, -1, 0) == EINVAL_RESULT
    assert sys_file_lock(NO_SUCH_FD, 1, 0, -1) == EINVAL_RESULT
}

test "sys_fstat passes a buffer of 256 bytes" {
    assert sys_fstat(NO_SUCH_FD, new_str(256)) == EBADF_RESULT
}

test "sys_fstat refuses a buffer under 256 bytes" {
    assert sys_fstat(NO_SUCH_FD, new_str(255)) == EINVAL_RESULT
}

test "sys_fstat refuses an inline buffer" {
    assert sys_fstat(NO_SUCH_FD, "ab") == EINVAL_RESULT
}
ZT
ZONTAN_STD_DIR="$w/std" "$zontan" test std.csv </dev/null
