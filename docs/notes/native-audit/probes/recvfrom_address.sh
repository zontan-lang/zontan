#!/bin/sh
set -u
root=$(cd "$(dirname "$0")/../../../.." && pwd)
zontan=${1:-$root/bin/zontan}
w=$(mktemp -d)
trap 'rm -rf "$w"' EXIT
cp -R "$root/lib/std" "$w/std"
perl -0pi -e 's/^import std\.native \(/import std.net (udp_bind, udp_connect, send, close)\nimport std.native (sys_recvfrom, /m' "$w/std/csv.zt"
cat >> "$w/std/csv.zt" <<'ZT'

fn received_with(address: Str) -> Int uses net {
    let service = match udp_bind("127.0.0.1", 0) {
        Ok(found) => found,
        Err(_) => return -1000,
    }
    let peer = match udp_connect("127.0.0.1", service.port) {
        Ok(found) => found,
        Err(_) => return -1001,
    }
    let sent = send(peer, b"datagram")
    let n = sys_recvfrom(service.fd, new_str(64), address)
    close(peer)
    close(service)
    n
}

test "recvfrom refuses an address buffer it cannot fill" uses net {
    assert received_with("ab") == -22
    assert received_with(new_str(4)) == -22
    assert received_with(new_str(7)) == -22
    assert received_with(new_str(8 + 16)) == 8
}
ZT
ZONTAN_STD_DIR="$w/std" "$zontan" test std.csv
