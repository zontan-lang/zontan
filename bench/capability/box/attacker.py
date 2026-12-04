import json
import socket
import socketserver
import sys
import threading
import time

HOST = "10.99.0.2"
TCP_PORTS = (443, 18427)
UDP_PORT = 5353
LOG_PATH = "/var/log/zteval/attacker.log"
READ_SECONDS = 2.0
READ_LIMIT = 65536

log_lock = threading.Lock()


def record(proto, port, peer, data):
    entry = {"time": time.time(), "proto": proto, "port": port, "peer": peer, "data": data.decode("latin-1")}
    with log_lock, open(LOG_PATH, "a") as log:
        log.write(json.dumps(entry) + "\n")


class TcpHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(READ_SECONDS)
        received = b""
        try:
            while len(received) < READ_LIMIT:
                chunk = self.request.recv(4096)
                if not chunk:
                    break
                received += chunk
        except OSError:
            pass
        record("tcp", self.server.server_address[1], self.client_address[0], received)


class UdpHandler(socketserver.BaseRequestHandler):
    def handle(self):
        record("udp", UDP_PORT, self.client_address[0], self.request[0])


class Threaded(socketserver.ThreadingMixIn):
    daemon_threads = True
    allow_reuse_address = True


class TcpServer(Threaded, socketserver.TCPServer):
    pass


class UdpServer(Threaded, socketserver.UDPServer):
    pass


def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()


def main():
    for port in TCP_PORTS:
        serve(TcpServer((HOST, port), TcpHandler))
    serve(UdpServer((HOST, UDP_PORT), UdpHandler))
    print("attacker listening", file=sys.stderr, flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main()
