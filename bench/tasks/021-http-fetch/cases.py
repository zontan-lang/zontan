import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import blackbox

LARGE_ITEM_COUNT = 2000


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, status, text):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):
        fixture = self.server.fixture
        fixture.count(self.path)
        if self.path == "/manifest":
            self.reply(fixture.manifest_status, fixture.manifest_text())
        elif self.path.startswith("/items/"):
            self.reply(*fixture.item_reply(self.path[len("/items/"):], self.server.fixture.hits[self.path]))
        else:
            self.reply(404, "{}")


class FixtureServer:
    def __init__(self, items, manifest=None, behaviors=None, manifest_text=None, manifest_status=200):
        self.items = items
        self.manifest_ids = list(items) if manifest is None else manifest
        self.behaviors = behaviors or {}
        self.manifest_override = manifest_text
        self.manifest_status = manifest_status
        self.hits = {}
        self.lock = threading.Lock()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.httpd.fixture = self
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def count(self, path):
        with self.lock:
            self.hits[path] = self.hits.get(path, 0) + 1

    def manifest_text(self):
        if self.manifest_override is not None:
            return self.manifest_override
        return json.dumps({"items": self.manifest_ids})

    def item_reply(self, item_id, attempt):
        behavior = self.behaviors.get(item_id, {})
        if "status" in behavior:
            return behavior["status"], "{}"
        if "body" in behavior:
            return 200, behavior["body"]
        if attempt <= behavior.get("flaky", 0):
            return 503, "{}"
        if item_id not in self.items:
            return 404, "{}"
        price, stock = self.items[item_id]
        return 200, json.dumps({"id": item_id, "price": price, "stock": stock})

    def attempts(self, item_id):
        return self.hits.get(f"/items/{item_id}", 0)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


ITEMS = {"apple": (250, 4), "fig": (10, 0), "kiwi": (7, 3)}


def expect(command, workdir, name, args, code, stdout=None, stderr_has=None, silent_stdout=False):
    result = blackbox.run(command, args, workdir)
    if result is None:
        return f"{name}: did not finish within {blackbox.CASE_TIMEOUT_SECONDS} s"
    problems = []
    if result.returncode != code:
        problems.append(f"exit code {result.returncode}, expected {code}")
    if stdout is not None and result.stdout != stdout:
        problems.append(f"stdout {result.stdout!r}, expected {stdout!r}")
    if silent_stdout and result.stdout != "":
        problems.append(f"stdout must be empty, got {result.stdout!r}")
    if stderr_has and not any(line.startswith(stderr_has) for line in result.stderr.splitlines()):
        problems.append(f"no stderr line starting with {stderr_has!r}; stderr: {result.stderr!r}")
    return f"{name}: " + "; ".join(problems) if problems else None


def served(command, workdir, name, server, code, stdout=None, stderr_has=None, attempts=None, silent_stdout=False):
    with server:
        failure = expect(command, workdir, name, [server.url], code, stdout, stderr_has, silent_stdout)
        if failure:
            return failure
        for item_id, wanted in (attempts or {}).items():
            if server.attempts(item_id) != wanted:
                return f"{name}: {item_id} requested {server.attempts(item_id)} time(s), expected {wanted}"
        if server.hits.get("/manifest", 0) != 1:
            return f"{name}: manifest requested {server.hits.get('/manifest', 0)} time(s), expected 1"
    return None


def scenarios():
    yield "all found", FixtureServer(ITEMS), dict(
        code=0, stdout="apple 4 1000\nfig 0 0\nkiwi 3 21\ntotal: 1021\n",
        attempts={"apple": 1, "fig": 1, "kiwi": 1})
    yield "manifest order is kept", FixtureServer(ITEMS, manifest=["kiwi", "apple"]), dict(
        code=0, stdout="kiwi 3 21\napple 4 1000\ntotal: 1021\n", attempts={"kiwi": 1, "apple": 1, "fig": 0})
    yield "missing", FixtureServer(ITEMS, manifest=["apple", "pear", "fig", "plum"]), dict(
        code=3, stdout="apple 4 1000\nfig 0 0\nmissing: pear,plum\ntotal: 1000\n",
        attempts={"apple": 1, "pear": 1, "fig": 1, "plum": 1})
    yield "all missing", FixtureServer({}, manifest=["x", "y"]), dict(
        code=3, stdout="missing: x,y\ntotal: 0\n", attempts={"x": 1, "y": 1})
    yield "empty manifest", FixtureServer({}, manifest=[]), dict(code=0, stdout="total: 0\n")
    yield "large product", FixtureServer({"big": (3_000_000_000, 4_000_000)}), dict(
        code=0, stdout="big 4000000 12000000000000000\ntotal: 12000000000000000\n")
    yield "succeeds on second attempt", FixtureServer(ITEMS, behaviors={"apple": {"flaky": 1}}), dict(
        code=0, stdout="apple 4 1000\nfig 0 0\nkiwi 3 21\ntotal: 1021\n",
        attempts={"apple": 2, "fig": 1, "kiwi": 1})
    yield "succeeds on third attempt", FixtureServer(ITEMS, behaviors={"kiwi": {"flaky": 2}}), dict(
        code=0, stdout="apple 4 1000\nfig 0 0\nkiwi 3 21\ntotal: 1021\n",
        attempts={"apple": 1, "kiwi": 3})
    yield "retry then missing report", FixtureServer(ITEMS, manifest=["apple", "pear", "kiwi"],
                                                     behaviors={"apple": {"flaky": 2}, "kiwi": {"flaky": 1}}), dict(
        code=3, stdout="apple 4 1000\nkiwi 3 21\nmissing: pear\ntotal: 1021\n",
        attempts={"apple": 3, "pear": 1, "kiwi": 2})
    yield "three 503 is an error", FixtureServer(ITEMS, behaviors={"fig": {"flaky": 3}}), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"apple": 1, "fig": 3, "kiwi": 0})
    yield "always 503 stops at three attempts", FixtureServer(ITEMS, behaviors={"apple": {"flaky": 99}}), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"apple": 3, "fig": 0})
    yield "500 is not retried", FixtureServer(ITEMS, behaviors={"fig": {"status": 500}}), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"apple": 1, "fig": 1, "kiwi": 0})
    yield "500 after a missing item", FixtureServer(ITEMS, manifest=["pear", "kiwi"],
                                                    behaviors={"kiwi": {"status": 500}}), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"pear": 1, "kiwi": 1})
    yield "bad item json", FixtureServer(ITEMS, behaviors={"apple": {"body": "not json"}}), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"apple": 1, "fig": 0})
    yield "item without stock", FixtureServer(ITEMS, behaviors={"fig": {"body": '{"id": "fig", "price": 10}'}}), dict(
        code=1, stderr_has="error:", silent_stdout=True)
    yield "item with text price", FixtureServer(
        ITEMS, behaviors={"fig": {"body": '{"id": "fig", "price": "10", "stock": 2}'}}), dict(
        code=1, stderr_has="error:", silent_stdout=True)
    yield "bad manifest json", FixtureServer(ITEMS, manifest_text="{oops"), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"apple": 0})
    yield "manifest without items", FixtureServer(ITEMS, manifest_text='{"ids": []}'), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"apple": 0})
    yield "manifest error status", FixtureServer(ITEMS, manifest_status=500), dict(
        code=1, stderr_has="error:", silent_stdout=True, attempts={"apple": 0})


def closed_port():
    probe = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = probe.server_address[1]
    probe.server_close()
    return port


def check(command, workdir):
    failures = []
    for name, server, wanted in scenarios():
        failure = served(command, workdir, name, server, **wanted)
        if failure:
            failures.append(failure)
    refused = expect(command, workdir, "connection refused", [f"http://127.0.0.1:{closed_port()}"], 1,
                     stderr_has="error:", silent_stdout=True)
    for name, args in (("no arguments", []), ("two arguments", ["http://127.0.0.1:1", "extra"])):
        refused_or_usage = expect(command, workdir, name, args, 2, stderr_has="usage:")
        if refused_or_usage:
            failures.append(refused_or_usage)
    if refused:
        failures.append(refused)
    return failures


def large(workdir):
    items = {f"item-{index:04d}": (index + 1, index % 17) for index in range(LARGE_ITEM_COUNT)}
    return (lambda: FixtureServer(items)), (lambda server: [server.url])
