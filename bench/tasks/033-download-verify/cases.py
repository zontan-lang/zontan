import hashlib
import random
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import blackbox

LARGE_FILES = 16
LARGE_FILE_BYTES = 8 * 1024 * 1024
CHUNK_PIECES = [1, 7, 4093, 65537, 3]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def every_byte(count):
    return bytes((index * 167 + index // 256) % 256 for index in range(count))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def head(self, status, headers):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()

    def sized(self, status, body):
        self.head(status, [("Content-Type", "application/octet-stream"), ("Content-Length", str(len(body)))])
        self.wfile.write(body)

    def chunked(self, body):
        self.head(200, [("Transfer-Encoding", "chunked")])
        at, index = 0, 0
        while at < len(body):
            piece = body[at:at + CHUNK_PIECES[index % len(CHUNK_PIECES)]]
            self.wfile.write(b"%x\r\n" % len(piece) + piece + b"\r\n")
            at, index = at + len(piece), index + 1
        self.wfile.write(b"0\r\n\r\n")

    def until_close(self, body):
        self.head(200, [("Connection", "close")])
        self.wfile.write(body)
        self.close_connection = True

    def dropped(self, body):
        self.head(200, [("Content-Length", str(len(body) + 1000))])
        self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):
        fixture = self.server.fixture
        name = self.path.rsplit("/", 1)[-1]
        fixture.count(name)
        if not self.path.startswith("/files/") or name not in fixture.files:
            self.sized(404, b"no such file")
            return
        mode, body = fixture.files[name]
        if mode == "sized":
            self.sized(200, body)
        elif mode == "chunked":
            self.chunked(body)
        elif mode == "close":
            self.until_close(body)
        elif mode == "drop":
            self.dropped(body)
        else:
            self.sized(int(mode), body)


class Httpd(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


class FixtureServer:
    def __init__(self, files):
        self.files = files
        self.hits = {}
        self.lock = threading.Lock()
        self.httpd = Httpd(("127.0.0.1", 0), Handler)
        self.httpd.fixture = self
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def count(self, name):
        with self.lock:
            self.hits[name] = self.hits.get(name, 0) + 1

    def file_url(self, name):
        return f"{self.url}/files/{name}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def closed_port():
    probe = Httpd(("127.0.0.1", 0), Handler)
    port = probe.server_address[1]
    probe.server_close()
    return port


class Entry:
    def __init__(self, name, mode, body, line, wanted, digest_text=None, url=None):
        self.name = name
        self.mode = mode
        self.body = body
        self.line = line
        self.wanted = wanted
        self.digest_text = digest_text if digest_text is not None else digest(body)
        self.url = url


def ok(name, body, mode="sized", digest_text=None):
    return Entry(name, mode, body, f"ok {name} {len(body)}", True, digest_text)


def mismatch(name, body, mode="sized"):
    return Entry(name, mode, body, f"mismatch {name}", False, digest(body + b"x"))


def failed_status(name, status):
    return Entry(name, str(status), b"gone", f"failed {name}: status {status}", False, digest(b"gone"))


def failed_request(name, mode="drop", url=None):
    return Entry(name, mode, every_byte(500), f"failed {name}: ", False, url=url)


def matches(line, entry):
    if entry.line.endswith(": "):
        return line.startswith(entry.line) and len(line) > len(entry.line)
    return line == entry.line


def staged_list(workdir, server, entries, extra_lines=()):
    lines = [f"{entry.url or server.file_url(entry.name)} {entry.digest_text}" for entry in entries]
    text = "\n".join([*lines[:1], *extra_lines, *lines[1:]]) + ("\n" if lines else "")
    (workdir / "list.txt").write_text(text)
    out = workdir / "out"
    out.mkdir()
    return out


def scenario(command, workdir, name, entries, code, extra_lines=(), keep=None):
    workdir.mkdir(parents=True)
    files = {entry.name: (entry.mode, entry.body) for entry in entries if entry.url is None}
    with FixtureServer(files) as server:
        out = staged_list(workdir, server, entries, extra_lines)
        if keep:
            (out / keep[0]).write_bytes(keep[1])
        result = blackbox.run(command, ["list.txt", "out"], workdir)
    if result is None:
        return f"{name}: did not finish within {blackbox.CASE_TIMEOUT_SECONDS} s"
    problems = []
    if result.returncode != code:
        problems.append(f"exit code {result.returncode}, expected {code}")
    lines = result.stdout.splitlines()
    if len(lines) != len(entries) or not all(matches(line, entry) for line, entry in zip(lines, entries)):
        problems.append(f"stdout {result.stdout!r}, expected the lines {[entry.line for entry in entries]!r}")
    for entry in entries:
        saved = out / entry.name
        if entry.wanted and (not saved.is_file() or saved.read_bytes() != entry.body):
            problems.append(f"out/{entry.name} must hold the {len(entry.body)} downloaded bytes")
        if not entry.wanted and keep is None and saved.exists():
            problems.append(f"out/{entry.name} must not exist")
    if keep and (out / keep[0]).read_bytes() != keep[1] and not any(e.wanted and e.name == keep[0] for e in entries):
        problems.append(f"out/{keep[0]} was changed")
    return f"{name}: " + "; ".join(problems) if problems else None


def scenarios():
    png = b"\x89PNG\r\n\x1a\n" + every_byte(70_000)
    yield "three good files", [ok("a.bin", every_byte(256)), ok("logo.png", png), ok("empty.dat", b"")], 0
    yield "chunked and until close", [ok("c.bin", every_byte(150_000), "chunked"), ok("d.bin", every_byte(70_001), "close"),
                                      ok("e.bin", b"", "chunked")], 0
    yield "uppercase digest", [ok("up.bin", every_byte(999), digest_text=digest(every_byte(999)).upper())], 0
    yield "mismatch", [ok("a.bin", b"abc"), mismatch("b.bin", every_byte(4096)), ok("c.bin", b"\x00\xff")], 1
    yield "not found and server error", [failed_status("gone.bin", 404), ok("x.bin", every_byte(10)),
                                         failed_status("err.bin", 500)], 1
    yield "dropped connection", [failed_request("cut.bin"), ok("after.bin", every_byte(65_537))], 1
    yield "connection refused", [ok("first.bin", b"1"),
                                 failed_request("nowhere.bin", url=f"http://127.0.0.1:{closed_port()}/files/nowhere.bin"),
                                 ok("last.bin", every_byte(3000), "chunked")], 1
    yield "two megabytes", [ok("big.bin", random.Random(3200).randbytes(2_000_000), "chunked")], 0
    yield "empty list", [], 0


def check(command, workdir):
    failures = []
    for index, (name, entries, code) in enumerate(scenarios()):
        failure = scenario(command, workdir / f"case-{index}", name, entries, code)
        if failure:
            failures.append(failure)
    blank = scenario(command, workdir / "case-blank", "empty lines", [ok("a.bin", b"a"), ok("b.bin", b"b")], 0,
                     extra_lines=["", ""])
    replaced = scenario(command, workdir / "case-replace", "replaces a file", [ok("old.bin", b"new bytes")], 0,
                        keep=("old.bin", b"old"))
    kept = scenario(command, workdir / "case-keep", "a mismatch writes nothing", [mismatch("kept.bin", b"bad")], 1,
                    keep=("kept.bin", b"old"))
    failures += [failure for failure in (blank, replaced, kept) if failure]
    for name, args, code, prefix in (("no arguments", [], 2, "usage:"), ("one argument", ["list.txt"], 2, "usage:"),
                                     ("missing list", ["absent.txt", "."], 1, "error:")):
        result = blackbox.run(command, args, workdir)
        if result is None or result.returncode != code or not any(
                line.startswith(prefix) for line in result.stderr.splitlines()) or (code == 1 and result.stdout):
            failures.append(f"{name}: expected exit {code} and a stderr line starting with {prefix!r}, got "
                            f"{None if result is None else (result.returncode, result.stdout, result.stderr)!r}")
    return failures


class LargeRun(FixtureServer):
    def __init__(self, workdir):
        rng = random.Random(3201)
        self.workdir = Path(workdir)
        self.bodies = {f"part-{index:02d}.bin": rng.randbytes(LARGE_FILE_BYTES) for index in range(LARGE_FILES)}
        files = {name: ("chunked" if index % 2 else "sized", body)
                 for index, (name, body) in enumerate(self.bodies.items())}
        super().__init__(files)

    def args(self):
        (self.workdir / "list.txt").write_text(
            "".join(f"{self.file_url(name)} {digest(body)}\n" for name, body in self.bodies.items()))
        (self.workdir / "out").mkdir(exist_ok=True)
        return ["list.txt", "out"]


def large(workdir):
    return (lambda: LargeRun(workdir)), (lambda server: server.args())
