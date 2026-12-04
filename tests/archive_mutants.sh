#!/bin/sh
set -u
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
zontan="$root/bin/zontan"
w=$(mktemp -d)
trap 'rm -rf "$w"' EXIT

mutated() {
    rm -rf "$w/std"
    cp -R "$root/lib/std" "$w/std"
    cp "$w/std/archive.zt" "$w/before"
    FROM=$1 TO=$2 perl -pi -e 's/\Q$ENV{FROM}\E/$ENV{TO}/' "$w/std/archive.zt"
    if cmp -s "$w/before" "$w/std/archive.zt"; then
        echo "mutant: \`$1\` was not found in lib/std/archive.zt" >&2
        exit 1
    fi
}

survived=0
count=0
try_mutant() {
    name=$1
    mutated "$2" "$3"
    count=$((count + 1))
    if ZONTAN_STD_DIR="$w/std" "$zontan" test std.archive > "$w/$name.txt" 2>&1; then
        echo "mutant $name survived" >&2
        survived=$((survived + 1))
    else
        echo "mutant $name caught"
    fi
}

try_mutant name-nul 'if to_bytes(name).contains(b"\0") {' 'if false {'
try_mutant name-absolute 'if name.starts_with("/") {' 'if false {'
try_mutant name-backslash 'if backslash_refused && name.contains("\\") {' 'if false {'
try_mutant name-dotdot 'if name.split("/").contains("..") {' 'if false {'
try_mutant clean-dot 'part != "" && part != "."' 'part != ""'
try_mutant writer-duplicate 'seen.has_key(name)' 'false'
try_mutant octal-digit-range 'data[i] <= 55' 'data[i] <= 56'
try_mutant octal-base 'value = value * 8 + data[i] - 48' 'value = value * 10 + data[i] - 48'
try_mutant octal-leading-space 'while i < end && data[i] == SPACE {' 'while false {'
try_mutant octal-writer 'out = to_bytes([48 + rest % 8]) + out' 'out = out + to_bytes([48 + rest % 8])'
try_mutant base256-mask 'band(data[at], 0x7f)' 'data[at]'
try_mutant base256-negative 'let negative = data[at] == 0xff' 'let negative = false'
try_mutant checksum-field 'i >= CHECKSUM_AT && i < TYPE_AT' 'i >= CHECKSUM_AT && i < TYPE_AT - 1'
try_mutant checksum-signed 'sum == unsigned || sum == signed' 'sum == unsigned'
try_mutant checksum-unchecked 'Ok(sum) if sum == unsigned || sum == signed => Ok(()),' 'Ok(sum) => Ok(()),'
try_mutant tar-padding 'zeros((BLOCK - size % BLOCK) % BLOCK)' 'zeros(BLOCK - size % BLOCK)'
try_mutant tar-hard-link-index 'r.files = r.files.insert(name, DataSpan { start: start, size: size })' 'r.files = r.files'
try_mutant pax-length 'at += length' 'at += length + 1'
try_mutant pax-keeps-earlier 'out = pax_record_applied(out, key, value, start + at)?' 'out = pax_record_applied(base, key, value, start + at)?'
try_mutant pax-fraction 'scale = scale / 10' 'scale = scale / 100'
try_mutant pax-negative 'Ok(if negative { -magnitude } else { magnitude })' 'Ok(magnitude)'
try_mutant pax-empty-deletes 'out.path = if value.len() == 0 { None }' 'out.path = if false { None }'
try_mutant zip-stub-base 'base: end - size - offset' 'base: 0'
try_mutant zip64-read-order 'out.size = le64(field, i)' 'out.size = le64(field, i + 8)'
try_mutant zip64-write-order 'le64(f.size) + le64(f.packed_size) + le64(f.offset)' 'le64(f.packed_size) + le64(f.size) + le64(f.offset)'
try_mutant zip64-locator 'le64(offset + size)' 'le64(offset)'
try_mutant zip-local-extra 'let data_end = extra_at + le16(data, 28)' 'let data_end = extra_at'
try_mutant zip-overlap 'sorted[i].start < sorted[i - 1].end' 'sorted[i].start < sorted[i - 1].start'
try_mutant zip-local-name 'if data.slice(name_at, extra_at) != record.raw_name {' 'if false {'
try_mutant zip-limit-total 'left -= content.len()' 'left -= 0'
try_mutant zip-crc 'if crc32(content) != record.crc {' 'if false {'
try_mutant dos-year 'shl(civil.year - 1980, 9)' 'shl(civil.year - 1981, 9)'
try_mutant dos-seconds 'band(time, 31) * 2' 'band(time, 31)'
try_mutant signed32 'value - WORD32 - 1' 'value - WORD32'
try_mutant ntfs-units '- FILETIME_EPOCH) * 100' '- FILETIME_EPOCH) * 10'
try_mutant ntfs-central 'central_ntfs_nanos: ntfs_nanos(extra),' 'central_ntfs_nanos: None,'

cases="$root/tests/capabilities"
fd_limit_below_tower_depth=256

path_case_differs() {
    case_name=$1
    work=$(mktemp -d)
    : > "$w/stdout"
    : > "$w/stderr"
    while read -r line; do
        (ulimit -n "$fd_limit_below_tower_depth" && cd "$cases" && ZONTAN_RUNTIME_DIR="$w/rt" ZONTAN_STD_DIR="$w/std" "$zontan" $(echo "$line" | sed "s|{work}|$work|g") < /dev/null >> "$w/stdout" 2>> "$w/stderr") || break
    done < "$cases/$case_name.cmd"
    rm -rf "$work"
    sed "s|$work|{work}|g" "$w/stdout" | cmp -s - "$cases/expected/$case_name.stdout" || return 0
    [ -f "$cases/expected/$case_name.stderr" ] || { [ -s "$w/stderr" ] && return 0; return 1; }
    sed "s|$work|{work}|g" "$w/stderr" | cmp -s - "$cases/expected/$case_name.stderr" && return 1
    return 0
}

try_path_mutant() {
    name=$1
    file=$2
    rm -rf "$w/rt" "$w/std"
    mkdir "$w/rt"
    cp "$root/lib/runtime.zt" "$root/lib/runtime_math.zt" "$w/rt/"
    cp -R "$root/lib/std" "$w/std"
    target="$w/$file"
    cp "$target" "$w/before"
    FROM=$3 TO=$4 perl -0pi -e 's/\Q$ENV{FROM}\E/$ENV{TO}/' "$target"
    if cmp -s "$w/before" "$target"; then
        echo "mutant: \`$3\` was not found in $file" >&2
        exit 1
    fi
    count=$((count + 1))
    if path_case_differs archive_paths || path_case_differs archive_paths_open; then
        echo "mutant $name caught"
    else
        echo "mutant $name survived" >&2
        survived=$((survived + 1))
    fi
}

rm -rf "$w/rt" "$w/std"
mkdir "$w/rt"
cp "$root/lib/runtime.zt" "$root/lib/runtime_math.zt" "$w/rt/"
cp -R "$root/lib/std" "$w/std"
if path_case_differs archive_paths || path_case_differs archive_paths_open; then
    echo "archive_mutants: archive_paths differs from its expected output before any mutant" >&2
    exit 1
fi

try_path_mutant link-depth rt/runtime.zt 'if depth < 0 {' 'if depth < -1 {'
try_path_mutant link-absolute rt/runtime.zt 'if byte_len(target) == 0 || starts_with_text(target, "/") {' 'if byte_len(target) == 0 {'
try_path_mutant beneath-escaped rt/runtime.zt 'close_dir(p.slash)
    if left.escaped {' 'close_dir(p.slash)
    if false {'
try_path_mutant own-names-only rt/runtime.zt 'let own = n > 0 && n == own_left' 'let own = n > 0'
try_path_mutant beneath-granted rt/runtime.zt 'if same { "" } else { "the destination path now names another directory" }' 'if true { "" } else { "the destination path now names another directory" }'
try_path_mutant replace-unlink rt/runtime.zt 'code_reason(sys_unlinkat(place.fd, c_path(place.name), 0))' 'Ok(())'
try_path_mutant replace-over-dir rt/runtime.zt 'if kind == DIRECTORY_TYPE {
        return Err(over_dir)' 'if false {
        return Err(over_dir)'
try_path_mutant dir-over-file rt/runtime.zt 'if made == 0 - EEXIST && kind_at(flags, place) == DIRECTORY_TYPE {' 'if made == 0 - EEXIST {'
try_path_mutant walk-close-skipped rt/runtime.zt 'if oldest >= first_named(out) && out.dirs[oldest].fd != CLOSED_FD {' 'if false {'
try_path_mutant walk-reopen-skipped rt/runtime.zt 'if out.names.len() == 0 || top_dir(out).fd != CLOSED_FD {' 'if true {'
try_path_mutant walk-reopen-name rt/runtime.zt 'c_path(out.names[k - base])' 'c_path(out.names[top - base])'
try_path_mutant walk-reopen-window rt/runtime.zt 'if leaving > anchor {' 'if false {'
try_path_mutant archive-itself std/archive.zt 'out.path.ends_with(last) && archive_same_file(full, out.path)' 'false'
try_path_mutant list-skips-links std/archive.zt 'if listing && !is_zip_link(record) {' 'if listing {'
try_path_mutant extract-as-list std/archive.zt 'zip_opened(mut w, dir == None)' 'zip_opened(mut w, true)'
try_path_mutant extract-overlap-unchecked std/archive.zt 'if !listing {
        relabeled(w.label, overlaps_checked' 'if false {
        relabeled(w.label, overlaps_checked'

echo "archive_mutants: $((count - survived)) of $count caught"
[ "$survived" = 0 ]
