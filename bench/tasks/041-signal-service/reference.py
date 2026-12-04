import re
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAME = re.compile(r"[a-z0-9_-]{1,32}")
COUNT = re.compile(r"[1-9][0-9]*")


class Invalid(Exception):
    pass


def usage():
    print("usage: tally <port> <config> <state>", file=sys.stderr)
    sys.exit(2)


def parse_port(text):
    if not text.isdigit() or not 1 <= int(text) <= 65535:
        usage()
    return int(text)


def load_config(path):
    try:
        with open(path, encoding="utf-8") as file:
            lines = file.read().split("\n")
    except (OSError, UnicodeDecodeError) as error:
        raise Invalid(f"{path}: {error}")
    names = set()
    for line in lines:
        name = line.strip(" \t\r")
        if name == "":
            continue
        if not NAME.fullmatch(name):
            raise Invalid(f"{path}: not a name: {name!r}")
        names.add(name)
    return names


def load_state(path):
    try:
        with open(path, encoding="utf-8") as file:
            lines = file.read().split("\n")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as error:
        raise Invalid(f"{path}: {error}")
    counts = {}
    for line in lines:
        if line == "":
            continue
        parts = line.split(" ")
        if len(parts) != 2 or not NAME.fullmatch(parts[0]) or not COUNT.fullmatch(parts[1]) or parts[0] in counts:
            raise Invalid(f"{path}: bad line: {line!r}")
        counts[parts[0]] = int(parts[1])
    return counts


class Tally:
    def __init__(self, allowed, counts):
        self.lock = threading.Lock()
        self.allowed = allowed
        self.counts = counts

    def hit(self, name):
        with self.lock:
            if name not in self.allowed:
                return None
            self.counts[name] = self.counts.get(name, 0) + 1
            return self.counts[name]

    def count(self, name):
        with self.lock:
            return self.counts.get(name, 0)

    def allow(self, names):
        with self.lock:
            self.allowed = names

    def state_text(self):
        with self.lock:
            return "".join(f"{name} {count}\n" for name, count in sorted(self.counts.items()) if count >= 1)


def handler_for(tally):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body):
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
            self.close_connection = True

        def route(self, prefix, act):
            if not self.path.startswith(prefix):
                return self.reply(404, "not found")
            name = self.path[len(prefix):]
            if not NAME.fullmatch(name):
                return self.reply(400, "bad name")
            act(name)

        def hit(self, name):
            count = tally.hit(name)
            if count is None:
                return self.reply(403, "not allowed")
            self.reply(200, str(count))

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            self.route("/hit/", self.hit)

        def do_GET(self):
            self.route("/count/", lambda name: self.reply(200, str(tally.count(name))))

        def log_message(self, *args):
            pass

    return Handler


def main():
    pending = set()
    for signo in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(signo, lambda number, _: pending.add(number))
    if len(sys.argv) != 4:
        usage()
    port = parse_port(sys.argv[1])
    config, state = sys.argv[2], sys.argv[3]
    try:
        tally = Tally(load_config(config), load_state(state))
        server = ThreadingHTTPServer(("127.0.0.1", port), handler_for(tally))
    except (Invalid, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while not pending & {signal.SIGTERM, signal.SIGINT}:
        if signal.SIGHUP in pending:
            pending.discard(signal.SIGHUP)
            try:
                tally.allow(load_config(config))
            except Invalid as error:
                print(f"reload failed, keeping the old names: {error}", file=sys.stderr, flush=True)
        time.sleep(0.05)
    server.shutdown()
    try:
        with open(state, "w", encoding="utf-8") as file:
            file.write(tally.state_text())
    except OSError as error:
        print(f"error: {state}: {error}", file=sys.stderr)
        sys.exit(1)


main()
