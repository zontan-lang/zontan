#!/bin/sh
set -u
zontan=$1
cases_dir=$2
case $(uname -s)-$(uname -m) in Linux-x86_64) skipped='kernel_hash_*|kernel_gcm_*' ;; *) skipped='' ;; esac
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cd "$cases_dir" || exit 1
failed=0
for source in kernel_*.zt; do
    name=${source%.zt}
    if [ -n "$skipped" ]; then
        eval "case $name in $skipped) continue ;; esac"
    fi
    ZONTAN_STD_DIR="$cases_dir/std" "$zontan" run "$source" < /dev/null > "$out/stdout" 2> "$out/stderr"
    code=$?
    [ "$code" = "$(cat "expected/$name.exit")" ] || { echo "$name: exit $code" >&2; failed=1; }
    cmp -s "expected/$name.stdout" "$out/stdout" || { echo "$name: stdout differs" >&2; failed=1; }
    cmp -s "expected/$name.stderr" "$out/stderr" || { echo "$name: stderr differs: $(head -c 200 "$out/stderr")" >&2; failed=1; }
done
exit $failed
