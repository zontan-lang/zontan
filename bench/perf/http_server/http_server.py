import http.client
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODULUS = 1000000007
CLIENTS = 4


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        received = len(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        body = ('{"ok": true, "path": "%s", "received": %d}' % (self.path, received)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def client(port, ident, count, results):
    conn = http.client.HTTPConnection("127.0.0.1", port)
    checksum = 0
    for i in range(count):
        body = '{"id": %d, "client": %d}' % (i, ident)
        conn.request("POST", "/items/%d" % (i % 100), body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        data = response.read()
        kind = len(response.getheader("content-type", ""))
        checksum = (checksum * 31 + response.status + len(data) + kind) % MODULUS
    conn.close()
    results[ident] = checksum


def main():
    n = int(sys.stdin.readline().strip() or "0")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = [0] * CLIENTS
    threads = [threading.Thread(target=client, args=(server.server_address[1], ident, n // CLIENTS, results)) for ident in range(CLIENTS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(sum(results) % MODULUS)


main()
