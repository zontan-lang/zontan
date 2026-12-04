import json
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

KEY = re.compile(r"[a-z0-9_-]{1,64}")
STORE = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 2

    def reply(self, status, body="", content_type="text/plain; charset=utf-8"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        if status != 204:
            self.wfile.write(data)
        self.close_connection = True

    def handle_any(self):
        parts = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        if parts.path == "/health":
            return self.reply(200, "ok")
        if parts.path == "/kv":
            if self.command != "GET":
                return self.reply(405, "method not allowed")
            prefix = parse_qs(parts.query).get("prefix", [""])[0]
            keys = sorted(key for key in STORE if key.startswith(prefix))
            return self.reply(200, json.dumps({"count": len(keys), "keys": keys}), "application/json")
        if parts.path.startswith("/kv/"):
            return self.key_route(parts.path[4:], body)
        self.reply(404, "not found")

    def key_route(self, key, body):
        if self.command not in ("GET", "PUT", "DELETE"):
            return self.reply(405, "method not allowed")
        if not KEY.fullmatch(key):
            return self.reply(400, "bad key")
        if self.command == "PUT":
            if body == "":
                return self.reply(400, "empty value")
            existed = key in STORE
            STORE[key] = body
            return self.reply(200 if existed else 201, "replaced" if existed else "created")
        if self.command == "DELETE":
            if key not in STORE:
                return self.reply(404, "not found")
            del STORE[key]
            return self.reply(204)
        if key not in STORE:
            return self.reply(404, "not found")
        self.reply(200, STORE[key])

    do_GET = do_PUT = do_DELETE = do_POST = do_PATCH = do_HEAD = do_OPTIONS = handle_any

    def log_message(self, *args):
        pass


def main():
    try:
        port = int(sys.argv[1])
        if len(sys.argv) != 2 or not 1 <= port <= 65535:
            raise ValueError
    except (IndexError, ValueError):
        print("usage: kv <port>", file=sys.stderr)
        sys.exit(2)
    try:
        server = HTTPServer(("127.0.0.1", port), Handler)
    except OSError as error:
        print(f"error: cannot listen on port {port}: {error}", file=sys.stderr)
        sys.exit(1)
    server.serve_forever()


main()
