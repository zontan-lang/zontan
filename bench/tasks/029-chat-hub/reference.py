import socket
import sys
import threading
from collections import deque

OUTBOX_LIMIT = 4096


class Member:
    def __init__(self, conn):
        self.conn = conn
        self.outbox = deque()
        self.ready = threading.Condition()
        self.open = True

    def offer(self, line):
        with self.ready:
            if len(self.outbox) < OUTBOX_LIMIT:
                self.outbox.append(line)
                self.ready.notify()

    def deliver(self):
        while True:
            with self.ready:
                while self.open and not self.outbox:
                    self.ready.wait()
                if not self.open:
                    return
                lines = list(self.outbox)
                self.outbox.clear()
            try:
                self.conn.sendall("".join(line + "\n" for line in lines).encode())
            except OSError:
                return

    def close(self):
        with self.ready:
            self.open = False
            self.ready.notify()


members = set()
members_lock = threading.Lock()


def say(sender, line):
    with members_lock:
        others = [m for m in members if m is not sender]
    for member in others:
        member.offer(line)


def handle(conn):
    member = Member(conn)
    with members_lock:
        members.add(member)
    threading.Thread(target=member.deliver, daemon=True).start()
    pending = b""
    try:
        while True:
            data = conn.recv(65536)
            if not data:
                break
            pending += data
            *lines, pending = pending.split(b"\n")
            for line in lines:
                say(member, line.decode("utf-8", "replace"))
    except OSError:
        pass
    finally:
        with members_lock:
            members.discard(member)
        member.close()
        conn.close()


def usage():
    print("usage: chat <port>", file=sys.stderr)
    sys.exit(2)


def main():
    if len(sys.argv) != 2:
        usage()
    try:
        port = int(sys.argv[1])
    except ValueError:
        usage()
    if not 1 <= port <= 65535:
        usage()
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("127.0.0.1", port))
    except OSError as error:
        print(f"error: cannot listen on port {port}: {error}", file=sys.stderr)
        sys.exit(1)
    listener.listen(512)
    while True:
        conn, _ = listener.accept()
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


main()
