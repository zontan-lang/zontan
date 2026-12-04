#!/bin/sh
set -u

usage="usage: tests/tls/run.sh [--bless] [--built <dir>] [name ...]
Starts the Go fixture (ZONTAN_TLS_FIXTURE, else tests/tls/fixture/build.sh for this host), runs every
tests/tls/<name>.zt that has expected/<name>.stdout with FIXTURE_PORT, FIXTURE_SMTP_PORT and FIXTURE_CA set (extra zontan run
flags from <name>.args), masks the ports and dates, and compares stdout. --built runs <dir>/<name>
executables already built with the .args flags instead of \`\$ZONTAN run\`."
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
bless=0
built=""
while [ $# -gt 0 ]; do
    case $1 in
        --bless) bless=1; shift ;;
        --built) built=$(cd "$2" && pwd); shift 2 ;;
        -h|--help) echo "$usage"; exit 0 ;;
        *) break ;;
    esac
done

host_fixture() {
    goos=$(uname -s | tr '[:upper:]' '[:lower:]')
    case $(uname -m) in
        arm64 | aarch64) goarch=arm64 ;;
        x86_64 | amd64) goarch=amd64 ;;
        *) echo "tls: no fixture build for $(uname -m)" >&2; exit 1 ;;
    esac
    sh "$here/fixture/build.sh" "$goos" "$goarch"
}

fixture=${ZONTAN_TLS_FIXTURE:-$(host_fixture)}
work=$(mktemp -d)
"$fixture" "$work/ca.pem" > "$work/port" &
fixture_pid=$!
trap 'kill $fixture_pid 2> /dev/null; wait $fixture_pid 2> /dev/null; rm -rf "$work"' EXIT
waited=0
while [ ! -s "$work/port" ]; do
    if ! kill -0 $fixture_pid 2> /dev/null || [ $waited -ge 300 ]; then
        echo "tls: the fixture $fixture did not start"
        exit 1
    fi
    sleep 0.1
    waited=$((waited + 1))
done
port=$(cut -d' ' -f1 "$work/port")
smtp_port=$(cut -d' ' -f2 "$work/port")

selected() {
    if [ $# -gt 0 ]; then
        echo "$@"
        return
    fi
    for expected in "$here"/expected/*.stdout; do
        name=$(basename "$expected" .stdout)
        if [ -e "$here/$name.zt" ] || [ -e "$built/$name" ]; then echo "$name"; fi
    done
}

run_one() {
    name=$1
    flags=""
    if [ -f "$here/$name.args" ]; then flags=$(cat "$here/$name.args"); fi
    ca_file=""
    if [ "$name" = cert_file ]; then ca_file=$work/ca.pem; fi
    if [ -n "$built" ]; then
        set -- "$built/$name"
    else
        set -- $zontan run $flags "$name.zt"
    fi
    (cd "$here" && env -u SSL_CERT_FILE ${ca_file:+SSL_CERT_FILE=$ca_file} FIXTURE_PORT=$port FIXTURE_SMTP_PORT=$smtp_port FIXTURE_CA="$work/ca.pem" "$@" < /dev/null 2> "$work/stderr") |
        sed "s/:$port/:PORT/g; s/:$smtp_port/:SMTP_PORT/g; s/(now [0-9-]*)/(now DATE)/g" > "$work/stdout"
}

build_order() {
    (cd "$here/roots" && SSL_CERT_FILE=$1 $zontan build order.zt -o "$work/$2" 2>> "$work/stderr")
}

run_order() {
    label=$1
    shift
    echo "== $label"
    (cd "$here/roots" && env -u SSL_CERT_FILE "$@" FIXTURE_PORT=$port FIXTURE_CA="$work/ca.pem" "$work/order_ca" < /dev/null 2>> "$work/stderr")
}

roots_order() {
    : > "$work/stderr"
    : > "$work/empty.pem"
    build_order "$work/ca.pem" order_ca && build_order "$work/ca.pem" order_ca_again && build_order "$work/empty.pem" order_empty || return
    if cmp -s "$work/order_ca" "$work/order_ca_again"; then echo "two builds with one bundle: equal"; else echo "two builds with one bundle: differ"; fi
    run_order "built with the fixture CA, no SSL_CERT_FILE"
    run_order "built with the fixture CA, SSL_CERT_FILE without it" SSL_CERT_FILE="$here/bundle/junk.pem"
    run_order "built with the fixture CA, SSL_CERT_FILE empty" SSL_CERT_FILE="$work/empty.pem"
    rm -f "$work/order_ca" && cp "$work/order_empty" "$work/order_ca"
    run_order "built with an empty bundle, no SSL_CERT_FILE"
}

pass=0
fail=0
if [ -z "$built" ] && [ $# = 0 ]; then
    roots_order | sed "s/:$port/:PORT/g; s|$work|WORK|g" > "$work/stdout"
    expected=$here/roots/order.stdout
    if [ "$bless" = 1 ]; then
        cp "$work/stdout" "$expected"
    elif cmp -s "$expected" "$work/stdout"; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL tests/tls/roots/order.zt: stdout"
        diff "$expected" "$work/stdout" | head -n 20
        head -n 5 "$work/stderr"
    fi
fi
for name in $(selected "$@"); do
    run_one "$name"
    expected=$here/expected/$name.stdout
    if [ "$bless" = 1 ]; then
        cp "$work/stdout" "$expected"
    elif cmp -s "$expected" "$work/stdout"; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL tests/tls/$name.zt: stdout"
        diff "$expected" "$work/stdout" | head -n 20
        head -n 5 "$work/stderr"
    fi
done
if [ "$bless" = 1 ]; then
    echo "tls: blessed"
    exit 0
fi
echo "tls: $pass passed, $fail failed"
[ "$fail" = 0 ] && [ "$pass" != 0 ]
