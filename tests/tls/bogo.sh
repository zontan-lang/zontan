#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
module=boringssl.googlesource.com/boringssl.git
version=v0.0.0-20250620172916-f51d8b099832
work=${ZONTAN_BOGO_WORK:-$HOME/.cache/zontan-native/bogo}
mkdir -p "$work"
[ -f "$work/go.mod" ] || (cd "$work" && go mod init bogo > /dev/null 2>&1)
runner=$(cd "$work" && GOFLAGS=-modcacherw go mod download -json "$module@$version" | sed -n 's/^.*"Dir": "\(.*\)",$/\1/p')/ssl/test/runner
"$root/bin/zontan" build --test std.tls_client -o "$work/shim-image"
export ZONTAN_BOGO_IMAGE="$work/shim-image"
rm -f "$work/results.json"
(cd "$runner" && go test . -shim-path="$root/tests/tls/bogo_shim.sh" -shim-config="$root/tests/tls/bogo_config.json" \
    -allow-unimplemented -loose-errors -num-workers "${ZONTAN_BOGO_WORKERS:-6}" -json-output="$work/results.json" "$@") \
    > "$work/runner.log" 2>&1 || true
if [ ! -f "$work/results.json" ]; then
    tail -20 "$work/runner.log"
    echo "bogo: the runner wrote no results (log in $work/runner.log)"
    exit 1
fi
python3 -I "$root/tests/tls/bogo_summary.py" "$work/results.json"
