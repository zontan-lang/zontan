import os
import socket
import sys
import time

HEADER = b"\x16\x03\x03"


def record(kind, body, version=b"\x03\x03"):
    return bytes([kind]) + version + len(body).to_bytes(2, "big") + body


def handshake(kind, body):
    return bytes([kind]) + len(body).to_bytes(3, "big") + body


def server_hello(session_id, suite, extensions):
    body = b"\x03\x03" + os.urandom(32) + bytes([len(session_id)]) + session_id + suite + b"\x00" + len(extensions).to_bytes(2, "big") + extensions
    return handshake(2, body)


def supported_versions_13():
    return b"\x00\x2b\x00\x02\x03\x04"


def key_share(group, share):
    body = group.to_bytes(2, "big") + len(share).to_bytes(2, "big") + share
    return b"\x00\x33" + len(body).to_bytes(2, "big") + body


MODES = [
    ("length 65535 then 10 bytes", lambda s, sid: s.sendall(HEADER + b"\xff\xff" + b"A" * 10)),
    ("length 18433 then 50 bytes", lambda s, sid: s.sendall(HEADER + b"\x48\x01" + b"A" * 50)),
    ("length 18432 then 100 bytes, close", lambda s, sid: s.sendall(HEADER + b"\x48\x00" + b"A" * 100)),
    ("handshake length 0xffffff", lambda s, sid: s.sendall(record(22, b"\x02\xff\xff\xff"))),
    ("zero-length handshake record", lambda s, sid: s.sendall(record(22, b""))),
    ("100 KB random", lambda s, sid: s.sendall(os.urandom(100000))),
    ("fatal alert", lambda s, sid: s.sendall(record(21, b"\x02\x28"))),
    ("alert of length 1", lambda s, sid: s.sendall(record(21, b"\x01"))),
    ("three header bytes then close", lambda s, sid: s.sendall(HEADER)),
    ("ServerHello length 1", lambda s, sid: s.sendall(record(22, b"\x02\x00\x00\x01\x03"))),
    ("ServerHello session id 255", lambda s, sid: s.sendall(record(22, server_hello(b"A" * 255, b"\x13\x01", b"")))),
    ("ServerHello 1.3 with empty key share", lambda s, sid: s.sendall(record(22, server_hello(sid, b"\x13\x01", supported_versions_13() + key_share(29, b""))))),
    ("ServerHello 1.3 with a 100 byte x25519 share", lambda s, sid: s.sendall(record(22, server_hello(sid, b"\x13\x01", supported_versions_13() + key_share(29, b"B" * 100))))),
    ("ServerHello 1.3 x25519 share, then ccs and garbage", lambda s, sid: s.sendall(record(22, server_hello(sid, b"\x13\x01", supported_versions_13() + key_share(29, os.urandom(32)))) + record(20, b"\x01") + record(23, os.urandom(300)))),
    ("ServerHello 1.3 p256 share, then small appdata", lambda s, sid: s.sendall(record(22, server_hello(sid, b"\x13\x02", supported_versions_13() + key_share(23, b"\x04" + os.urandom(64)))) + record(23, os.urandom(3)))),
    ("ServerHello 1.3 then appdata of length 0 and 16", lambda s, sid: s.sendall(record(22, server_hello(sid, b"\x13\x03", supported_versions_13() + key_share(29, os.urandom(32)))) + record(23, b"") + record(23, os.urandom(16)))),
    ("ServerHello 1.2 then garbage", lambda s, sid: s.sendall(record(22, server_hello(sid, b"\xc0\x2b", b"\x00\x17\x00\x00")) + record(22, handshake(11, b"\x00\x00\x10\x00\x00\x20" + b"A" * 5)) + record(22, handshake(14, b"")))),
    ("1000 one-byte warning alerts", lambda s, sid: s.sendall(record(21, b"\x01\x5a") * 1000)),
    ("SSLv2 hello", lambda s, sid: s.sendall(b"\x80\x2e\x04\x00\x02" + os.urandom(40))),
    ("header byte by byte", lambda s, sid: [(s.sendall(bytes([b])), time.sleep(0.02)) for b in HEADER + b"\x00\x30" + os.urandom(20)]),
]


def main():
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(64)
    print(listener.getsockname()[1], flush=True)
    index = 0
    while True:
        connection, _ = listener.accept()
        connection.settimeout(2)
        try:
            hello = connection.recv(8192)
            session_id = hello[43 + 1:43 + 1 + hello[43]] if len(hello) > 44 else b""
            MODES[index % len(MODES)][1](connection, session_id)
        except OSError:
            pass
        finally:
            connection.close()
        index += 1


if len(sys.argv) > 1 and sys.argv[1] == "names":
    for number, (name, _) in enumerate(MODES):
        print(number, name)
else:
    main()
