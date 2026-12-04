import socket
import sys

MODULUS = 1000000007


def write_request(conn, method, url, headers, body):
    rest = url[len("http://"):]
    slash = rest.find("/")
    host, path = (rest, "/") if slash < 0 else (rest[:slash], rest[slash:])
    lines = ["%s %s HTTP/1.1" % (method, path), "Host: " + host]
    for header in headers:
        name, value = header.split(":", 1)
        lines.append("%s: %s" % (name, value.strip()))
    data = body.encode()
    lines.append("Content-Length: %d" % len(data))
    conn.sendall(("\r\n".join(lines) + "\r\n\r\n").encode() + data)


class Incoming:
    def __init__(self, conn):
        self.conn = conn
        self.buffer = b""

    def receive(self):
        chunk = self.conn.recv(4096)
        self.buffer += chunk
        return len(chunk) > 0

    def line(self, start):
        while True:
            at = self.buffer.find(b"\n", start)
            if at >= 0:
                end = at - 1 if at > start and self.buffer[at - 1] == 13 else at
                return start, end, at + 1
            assert self.receive()

    def received(self, end):
        while len(self.buffer) < end:
            assert self.receive()


def read_response(conn):
    incoming = Incoming(conn)
    start, _, following = incoming.line(0)
    status = int(incoming.buffer[start + 9:start + 12])
    headers = {}
    while True:
        s, e, following = incoming.line(following)
        if e == s:
            break
        name, value = incoming.buffer[s:e].decode().split(":", 1)
        key = name.lower()
        value = value.strip()
        headers[key] = headers[key] + ", " + value if key in headers else value
    if headers.get("transfer-encoding", "").lower().endswith("chunked"):
        pieces = []
        while True:
            s, e, n = incoming.line(following)
            size = int(incoming.buffer[s:e].split(b";")[0].strip(), 16)
            if size == 0:
                trailer = incoming.line(n)
                while trailer[1] > trailer[0]:
                    trailer = incoming.line(trailer[2])
                break
            incoming.received(n + size)
            pieces.append(incoming.buffer[n:n + size])
            following = incoming.line(n + size)[2]
        body = b"".join(pieces)
    else:
        length = int(headers["content-length"])
        incoming.received(following + length)
        body = incoming.buffer[following:following + length]
    return status, headers, body


def next_request(server):
    text = server.recv(65536)
    while b"\r\n\r\n" not in text:
        text += server.recv(65536)
    end = text.index(b"\r\n\r\n") + 4
    length = 0
    for line in text[:end].decode().split("\r\n"):
        if line.lower().startswith("content-length:"):
            length = int(line.split(":")[1].strip())
    while len(text) < end + length:
        text += server.recv(65536)
    words = text.split(b"\r\n")[0].decode().split(" ")
    return words[0], words[1], text[end:end + length]


def reply(method, path, body, i):
    text = '{"ok": true, "method": "%s", "path": "%s", "received": %d}' % (method, path, len(body))
    if i % 3 == 0:
        half = len(text) // 2
        first, second = text[:half], text[half:]
        return ("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
                "%x\r\n%s\r\n%x\r\n%s\r\n0\r\n\r\n" % (len(first), first, len(second), second))
    return "HTTP/1.1 201 Created\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (len(text), text)


def run(n):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    url = "http://127.0.0.1:%d/items" % port
    client = socket.create_connection(("127.0.0.1", port))
    client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    server, _ = listener.accept()
    server.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    checksum = 0
    for i in range(n):
        body = '{"id": %d, "name": "item %d", "tags": ["a", "b"]}' % (i, i)
        write_request(client, "POST", "%s/%d" % (url, i % 100), ["Content-Type: application/json", "Accept: application/json"], body)
        method, path, received = next_request(server)
        server.sendall(reply(method, path, received, i).encode())
        status, headers, response_body = read_response(client)
        kind = len(headers.get("content-type", ""))
        checksum = (checksum * 31 + status + len(response_body) + kind) % MODULUS
    return checksum


print(run(int(sys.stdin.readline().strip() or 0)))
