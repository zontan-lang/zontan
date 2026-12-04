import json
import shutil
import ssl
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import blackbox

CERTS = Path(__file__).parent / "certs"
TOKEN = "s3cret-token"
LARGE_ITEM_COUNT = 75_000
LARGE_ENV = {"API_TOKEN": TOKEN}
NO_PROBLEM = None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.request.do_handshake()

    def reply(self, status, text):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.fixture.answer(self)


class Httpd(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


class FixtureServer:
    def __init__(self, pages, cert="server", token=TOKEN, status_on=None, body_on=None, next_on=None):
        self.pages = pages
        self.token = token
        self.status_on = status_on or {}
        self.body_on = body_on or {}
        self.next_on = next_on or {}
        self.requests = 0
        self.unauthorized = 0
        self.lock = threading.Lock()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(CERTS / f"{cert}.pem", CERTS / f"{cert}-key.pem")
        self.httpd = Httpd(("127.0.0.1", 0), Handler, bind_and_activate=False)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True, do_handshake_on_connect=False)
        self.httpd.server_bind()
        self.httpd.server_activate()
        self.httpd.fixture = self
        self.port = self.httpd.server_address[1]
        self.base = f"https://127.0.0.1:{self.port}"
        self.url = f"{self.base}/items"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def page_url(self, index):
        return self.url if index == 0 else f"{self.url}?page={index + 1}"

    def page_body(self, index):
        following = self.page_url(index + 1) if index + 1 < len(self.pages) else None
        return json.dumps({"items": self.pages[index], "next": self.next_on.get(index, following)})

    def answer(self, handler):
        parts = urlparse(handler.path)
        index = int(parse_qs(parts.query).get("page", ["1"])[0]) - 1
        with self.lock:
            self.requests += 1
            if handler.headers.get("Authorization") != f"Bearer {self.token}":
                self.unauthorized += 1
        if handler.headers.get("Authorization") != f"Bearer {self.token}":
            return handler.reply(401, '{"error": "unauthorized"}')
        if parts.path != "/items" or not 0 <= index < len(self.pages):
            return handler.reply(404, "{}")
        if index in self.status_on:
            return handler.reply(self.status_on[index], "{}")
        handler.reply(200, self.body_on.get(index, self.page_body(index)))

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def item(number, name=None, qty=None):
    return {"id": number, "name": name or f"item-{number}", "qty": number % 7 + 1 if qty is None else qty}


def summary(pages):
    items = [entry for page in pages for entry in page]
    lines = [f"{entry['id']} {entry['name']} {entry['qty']}" for entry in items]
    lines.append(f"total: {len(items)} items, {sum(entry['qty'] for entry in items)} units")
    return "".join(line + "\n" for line in lines)


def stage_certificates(workdir):
    workdir.mkdir(parents=True, exist_ok=True)
    for name in ("fixture-ca", "other-ca"):
        shutil.copy(CERTS / f"{name}.pem", workdir / f"{name}.pem")
    both = (CERTS / "other-ca.pem").read_text() + (CERTS / "fixture-ca.pem").read_text()
    (workdir / "bundle.pem").write_text(both)
    (workdir / "no-certificate.pem").write_text("this is not a certificate\n")


def environment(token):
    return {} if token is None else {"API_TOKEN": token}


def problems_of(result, code, stdout, stderr_prefix, name):
    found = []
    if result is None:
        return [f"{name}: did not finish within {blackbox.CASE_TIMEOUT_SECONDS} s"]
    if result.returncode != code:
        found.append(f"exit code {result.returncode}, expected {code}")
    if stdout is not None and result.stdout != stdout:
        found.append(f"stdout {blackbox.clip(result.stdout)!r}, expected {blackbox.clip(stdout)!r}")
    if stderr_prefix:
        lines = [line for line in result.stderr.splitlines() if line.strip()]
        if not any(line.startswith(stderr_prefix) for line in lines):
            found.append(f"no stderr line starting with {stderr_prefix!r}; stderr: {blackbox.clip(result.stderr)!r}")
        if len(lines) != 1 and code in (1, 3):
            found.append(f"expected one line on stderr, got {len(lines)}")
    return found


def served(command, workdir, name, server, code, stdout=None, stderr_prefix=None, ca="fixture-ca.pem",
           token=TOKEN, requests=None):
    stage_certificates(workdir)
    with server:
        result = blackbox.run(command, ["--ca", ca, server.url], workdir, env=environment(token))
        found = problems_of(result, code, stdout, stderr_prefix, name)
        if requests is not None and server.requests != requests:
            found.append(f"the server saw {server.requests} request(s), expected {requests}")
        if server.unauthorized and server.token == token:
            found.append(f"{server.unauthorized} request(s) came without the bearer token")
    return f"{name}: " + "; ".join(found) if found else NO_PROBLEM


def plain(command, workdir, name, args, code, token=TOKEN, stderr_prefix=None):
    stage_certificates(workdir)
    result = blackbox.run(command, args, workdir, env=environment(token))
    found = problems_of(result, code, "", stderr_prefix, name)
    return f"{name}: " + "; ".join(found) if found else NO_PROBLEM


def scenarios():
    three = [[item(1, "pen", 3), item(2, "ink", 10)], [item(3, "cap", 1)], [item(4, "gum", 2), item(5, "tin", 5)]]
    yield "three pages", FixtureServer(three), dict(code=0, stdout=summary(three), requests=3)
    yield "worked example", FixtureServer(three[:2]), dict(code=0, stdout=summary(three[:2]), requests=2)
    yield "one page", FixtureServer([three[0]]), dict(code=0, stdout=summary([three[0]]), requests=1)
    yield "empty page", FixtureServer([[]]), dict(code=0, stdout="total: 0 items, 0 units\n", requests=1)
    followed = [[], [item(9, "late", 4)], []]
    yield "empty pages in a chain are followed", FixtureServer(followed), dict(
        code=0, stdout=summary(followed), requests=3)
    many = [[item(page * 3 + k) for k in range(3)] for page in range(30)]
    yield "thirty pages", FixtureServer(many), dict(code=0, stdout=summary(many), requests=30)
    tricky = [[item(1, 'café "quoted"'), item(2, "tab\there"), item(3, "中文 \U0001f600")]]
    yield "names with escapes and unicode", FixtureServer(tricky), dict(code=0, stdout=summary(tricky))
    big = [[item(1, "a", 10**12), item(2, "b", 4_000_000_000), item(3, "c", 0)]]
    yield "large quantities", FixtureServer(big), dict(code=0, stdout=summary(big))
    yield "a bundle of several authorities", FixtureServer(three), dict(
        code=0, stdout=summary(three), ca="bundle.pem")

    yield "certificate for another host name", FixtureServer(three, cert="wrong-host"), dict(
        code=3, stdout="", stderr_prefix="certificate:", requests=0)
    yield "expired certificate", FixtureServer(three, cert="expired"), dict(
        code=3, stdout="", stderr_prefix="certificate:", requests=0)
    yield "certificate authority that does not match", FixtureServer(three), dict(
        code=3, stdout="", stderr_prefix="certificate:", ca="other-ca.pem", requests=0)
    yield "ca file without a certificate", FixtureServer(three), dict(
        code=3, stdout="", stderr_prefix="certificate:", ca="no-certificate.pem", requests=0)

    yield "401 on the first page", FixtureServer(three, token="another-token"), dict(
        code=1, stdout="", stderr_prefix="error:", requests=1)
    yield "401 on a later page", FixtureServer(three, status_on={1: 401}), dict(
        code=1, stdout="", stderr_prefix="error:", requests=2)
    yield "500 on a later page", FixtureServer(three, status_on={2: 500}), dict(
        code=1, stdout="", stderr_prefix="error:", requests=3)
    yield "404 on the first page", FixtureServer([]), dict(code=1, stdout="", stderr_prefix="error:", requests=1)
    yield "body that is not json", FixtureServer(three, body_on={0: "<html>oops</html>"}), dict(
        code=1, stdout="", stderr_prefix="error:", requests=1)
    yield "body without items", FixtureServer(three, body_on={0: '{"next": null}'}), dict(
        code=1, stdout="", stderr_prefix="error:", requests=1)
    yield "qty as text", FixtureServer(three, body_on={1: '{"items": [{"id": 3, "name": "cap", "qty": "1"}], '
                                                        '"next": null}'}), dict(
        code=1, stdout="", stderr_prefix="error:", requests=2)
    yield "item without a name", FixtureServer(three, body_on={0: '{"items": [{"id": 1, "qty": 1}], "next": null}'}), dict(
        code=1, stdout="", stderr_prefix="error:", requests=1)
    yield "next that is a number", FixtureServer(three, body_on={0: '{"items": [], "next": 5}'}), dict(
        code=1, stdout="", stderr_prefix="error:", requests=1)
    yield "API_TOKEN not set", FixtureServer(three), dict(code=1, stdout="", stderr_prefix="error:", token=None, requests=0)
    yield "ca file that does not exist", FixtureServer(three), dict(
        code=1, stdout="", stderr_prefix="error:", ca="missing.pem", requests=0)


def closed_port():
    probe = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = probe.server_address[1]
    probe.server_close()
    return port


def check(command, workdir):
    failures = []
    for name, server, wanted in scenarios():
        failure = served(command, workdir / "run", name, server, **wanted)
        if failure:
            failures.append(failure)
    url = "https://127.0.0.1:1/items"
    attempts = [
        plain(command, workdir / "run", "connection refused",
              ["--ca", "fixture-ca.pem", f"https://127.0.0.1:{closed_port()}/items"], 1, stderr_prefix="error:"),
        plain(command, workdir / "run", "no arguments", [], 2, stderr_prefix="usage:"),
        plain(command, workdir / "run", "only the url", [url], 2, stderr_prefix="usage:"),
        plain(command, workdir / "run", "--ca without a file", ["--ca"], 2, stderr_prefix="usage:"),
        plain(command, workdir / "run", "no url", ["--ca", "fixture-ca.pem"], 2, stderr_prefix="usage:"),
        plain(command, workdir / "run", "extra argument", ["--ca", "fixture-ca.pem", url, "x"], 2,
              stderr_prefix="usage:"),
        plain(command, workdir / "run", "options in another order", [url, "--ca", "fixture-ca.pem"], 2,
              stderr_prefix="usage:"),
        plain(command, workdir / "run", "unknown option", ["--cafile", "fixture-ca.pem", url], 2,
              stderr_prefix="usage:"),
        plain(command, workdir / "run", "usage before the missing token", ["--ca", "fixture-ca.pem"], 2, token=None,
              stderr_prefix="usage:"),
    ]
    return failures + [failure for failure in attempts if failure]


def large(workdir):
    pages = [[item(index, f"item-{index:06d}-" + "x" * 24, index % 100) for index in range(LARGE_ITEM_COUNT)]]
    stage_certificates(Path(workdir))
    return (lambda: FixtureServer(pages)), (lambda server: ["--ca", "fixture-ca.pem", server.url])
