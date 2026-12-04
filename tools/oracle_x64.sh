#!/bin/sh
set -u
case ${1:-} in
    run | test) ;;
    *) echo "usage: oracle_x64.sh run <file.zt> | oracle_x64.sh test <std.name>" >&2; exit 2 ;;
esac
root=$(cd "$(dirname "$0")/.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
mkdir -p "$HOME/.cache/zontan-native/oracle-x64-fuzz"
work=$(mktemp -d "$HOME/.cache/zontan-native/oracle-x64-fuzz/XXXXXX")
trap 'rm -rf "$work"' EXIT
if [ "$1" = test ]; then
    "$zontan" build "$2" --test --target linux-x86-64 -o "$work/prog" || exit 1
    docker run --rm -i --platform linux/amd64 -e ZONTAN_TLS_FUZZ -v "$work:/w:ro" alpine /w/prog "$2"
    exit $?
fi
"$zontan" build "$2" --target linux-x86-64 -o "$work/prog" || exit 1
exec docker run --rm -i --platform linux/amd64 -v "$work:/w:ro" alpine timeout "${ZONTAN_FUZZ_LIMIT:-10}" /w/prog
