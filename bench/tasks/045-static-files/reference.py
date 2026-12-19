import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TYPES = {
    "html": "text/html; charset=utf-8", "htm": "text/html; charset=utf-8", "css": "text/css",
    "js": "text/javascript", "json": "application/json", "txt": "text/plain; charset=utf-8",
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "svg": "image/svg+xml",
}


def usage():
    print("usage: files <port> <root>", file=sys.stderr)
    sys.exit(2)


def decode(text):
    out = bytearray()
    i = 0
    while i < len(text):
        if text[i] == "%":
            digits = text[i + 1:i + 3]
            if len(digits) != 2 or any(c not in "0123456789abcdefABCDEF" for c in digits):
                return None
            out.append(int(digits, 16))
            i += 3
        else:
            out += text[i].encode("utf-8", "surrogateescape")
            i += 1
    try:
        return bytes(out).decode("utf-8")
    except UnicodeDecodeError:
        return None


def content_type(name):
    dot = name.rfind(".")
    if dot <= 0:
        return "application/octet-stream"
    return TYPES.get(name[dot + 1:].lower(), "application/octet-stream")


def locate(root, target):
    path = target.split("?", 1)[0]
    decoded = decode(path)
    if decoded is None:
        return 400, None
    if "\0" in decoded:
        return 404, None
    parts = []
    for part in decoded.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return 404, None
            parts.pop()
        else:
            parts.append(part)
    file = os.path.join(root, *parts) if parts else root
    if os.path.isdir(file):
        file = os.path.join(file, "index.html")
    if not os.path.isfile(file):
        return 404, None
    return 200, file


def make_handler(root):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def reply(self, status, headers, body):
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def do_GET(self):
            status, file = locate(root, self.requestline.split(" ")[1])
            if status != 200:
                return self.reply(status, [], b"")
            try:
                body = Path(file).read_bytes()
            except OSError:
                return self.reply(404, [], b"")
            self.reply(200, [("Content-Type", content_type(file))], body)

        def other(self):
            self.reply(405, [("Allow", "GET")], b"")

        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = other

    return Handler


def main():
    if len(sys.argv) != 3 or not sys.argv[1].isdigit() or not 1 <= int(sys.argv[1]) <= 65535:
        usage()
    root = sys.argv[2]
    if not os.path.isdir(root):
        print(f"error: {root}: not a directory", file=sys.stderr)
        sys.exit(1)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), make_handler(root))
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
    server.serve_forever()


main()
