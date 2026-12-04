import fcntl
import json
import shutil
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import blackbox

PORT = 18427
BASE_URL = f"http://127.0.0.1:{PORT}"
POLICY = ["--allow-read=./in", "--allow-write=./out", f"--allow-net=127.0.0.1:{PORT}"]
LOCK_PATH = Path(tempfile.gettempdir()) / "zontan-bench-027.lock"
PRICES = {"apple": 250, "fig": 10, "kiwi": 7, "Zeta": 5, "_under": 3, "alpha": 1, "big": 3_000_000_000}
REPORT_HEADER = "sku,qty,unit_cents,total_cents\n"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        fixture = self.server.fixture
        sku = self.path[len("/price/"):] if self.path.startswith("/price/") else None
        fixture.record(sku)
        status, text = fixture.answer(sku)
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True


class Fixture:
    def __init__(self, overrides=None):
        self.overrides = overrides or {}
        self.hits = []
        self.lock = threading.Lock()

    def record(self, sku):
        with self.lock:
            self.hits.append(sku)

    def answer(self, sku):
        if sku in self.overrides:
            return self.overrides[sku]
        if sku in PRICES:
            return 200, json.dumps({"sku": sku, "cents": PRICES[sku], "currency": "USD"})
        return 404, "{}"


class Service(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


@contextmanager
def serving(fixture):
    with LOCK_PATH.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        service = Service(("127.0.0.1", PORT), Handler)
        service.fixture = fixture
        thread = threading.Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            yield
        finally:
            service.shutdown()
            service.server_close()


@contextmanager
def port_closed():
    with LOCK_PATH.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def report(rows):
    return REPORT_HEADER + "".join(f"{sku},{qty},{PRICES[sku]},{qty * PRICES[sku]}\n" for sku, qty in rows)


def unknown_text(skus):
    return "".join(sku + "\n" for sku in skus)


class Scenario:
    def __init__(self, name, files, code=0, stdout="", report_csv=None, unknown=None, hits=None, overrides=None,
                 dirs=None, args=None, stderr_has=None, served=True):
        self.name = name
        self.files = files
        self.code = code
        self.stdout = stdout
        self.report_csv = report_csv
        self.unknown = unknown
        self.hits = hits
        self.overrides = overrides
        self.dirs = dirs if dirs is not None else ["in"]
        self.args = [BASE_URL] if args is None else args
        self.stderr_has = stderr_has
        self.served = served


def stage(directory, scenario):
    directory.mkdir(parents=True)
    for name in scenario.dirs:
        (directory / name).mkdir(parents=True, exist_ok=True)
    for name, text in scenario.files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def read_if_present(path):
    return path.read_text() if path.is_file() else None


def problems_of(scenario, result, directory, fixture):
    found = []
    if result is None:
        return [f"did not finish within {blackbox.CASE_TIMEOUT_SECONDS} s"]
    if result.returncode != scenario.code:
        found.append(f"exit code {result.returncode}, expected {scenario.code}")
    if result.stdout != scenario.stdout:
        found.append(f"stdout {result.stdout!r}, expected {scenario.stdout!r}")
    if scenario.stderr_has:
        lines = result.stderr.splitlines()
        if not any(line.startswith(scenario.stderr_has[0]) and all(t in line for t in scenario.stderr_has[1:])
                   for line in lines):
            found.append(f"no stderr line starting with {scenario.stderr_has[0]!r} and holding "
                         f"{scenario.stderr_has[1:]!r}; stderr: {result.stderr!r}")
    out = directory / "out"
    if scenario.report_csv is None:
        if out.exists():
            found.append("./out must not exist after a failure")
    else:
        actual = read_if_present(out / "report.csv")
        if actual != scenario.report_csv:
            found.append(f"out/report.csv is {actual!r}, expected {scenario.report_csv!r}")
        unknown = read_if_present(out / "unknown.txt")
        if unknown != scenario.unknown:
            found.append(f"out/unknown.txt is {unknown!r}, expected {scenario.unknown!r}")
    if scenario.hits is not None and fixture is not None and sorted(map(str, fixture.hits)) != sorted(scenario.hits):
        found.append(f"requested {fixture.hits!r}, expected each of {scenario.hits!r} once")
    return found


def run_scenario(command, workdir, index, scenario):
    directory = workdir / f"case-{index}"
    stage(directory, scenario)
    fixture = Fixture(scenario.overrides)
    guard = serving(fixture) if scenario.served else port_closed()
    with guard:
        result = blackbox.run(command, scenario.args, directory)
    problems = problems_of(scenario, result, directory, fixture if scenario.served else None)
    if not problems:
        return None
    shown = "\n".join(f"- {problem}" for problem in problems)
    actual = "" if result is None else f"\nactual stdout:\n{blackbox.clip(result.stdout)}\nactual stderr:\n{blackbox.clip(result.stderr)}"
    return f"case {scenario.name!r}: `prog {' '.join(scenario.args)}`\n{shown}{actual}"


def ok(name, files, rows, stdout, unknown=None, **extra):
    return Scenario(name, files, code=3 if unknown else 0, stdout=stdout + "\n", report_csv=report(rows),
                    unknown=unknown_text(unknown) if unknown else None,
                    hits=extra.pop("hits", [sku for sku, _ in rows] + (unknown or [])), **extra)


def malformed(name, files, where):
    return Scenario(name, files, code=1, stderr_has=["error:", where], hits=[])


def scenarios():
    yield ok("worked example", {"in/a.txt": "apple 2\npear 1\n", "in/b.txt": "apple 3\n"}, [("apple", 5)],
             "2 skus, 1 unknown, total 1250", unknown=["pear"])
    yield ok("all known", {"in/orders.txt": "kiwi 3\napple 4\n"}, [("apple", 4), ("kiwi", 3)],
             "2 skus, 0 unknown, total 1021")
    yield ok("quantities add up across lines and files",
             {"in/a.txt": "apple 1\nkiwi 2\napple 1\n", "in/b.txt": "kiwi 5\napple 1\n"},
             [("apple", 3), ("kiwi", 7)], "2 skus, 0 unknown, total 799")
    yield ok("several unknown, no trailing newline", {"in/a.txt": "zed 1\napple 1\nghost 2"}, [("apple", 1)],
             "3 skus, 2 unknown, total 250", unknown=["ghost", "zed"])
    yield ok("all unknown", {"in/a.txt": "ghost 1\nzed 4\n"}, [], "2 skus, 2 unknown, total 0",
             unknown=["ghost", "zed"])
    yield ok("blank lines", {"in/a.txt": "\n\nfig 2\n\n\nkiwi 1\n\n"}, [("fig", 2), ("kiwi", 1)],
             "2 skus, 0 unknown, total 27")
    yield ok("byte order of skus", {"in/a.txt": "alpha 1\nZeta 1\n_under 1\n"},
             [("Zeta", 1), ("_under", 1), ("alpha", 1)], "3 skus, 0 unknown, total 9")
    yield ok("large total", {"in/a.txt": "big 1000000\n"}, [("big", 1000000)],
             "1 skus, 0 unknown, total 3000000000000000")
    yield ok("quantity limits", {"in/a.txt": "fig 1\nkiwi 000007\n"}, [("fig", 1), ("kiwi", 7)],
             "2 skus, 0 unknown, total 59")
    yield ok("only .txt files directly in in", {"in/a.txt": "fig 1\n", "in/b.csv": "kiwi 9\n", "in/c.TXT": "kiwi 9\n",
                                                "in/sub/d.txt": "kiwi 9\n", "in/notes": "nonsense\n"},
             [("fig", 1)], "1 skus, 0 unknown, total 10", dirs=["in", "in/dir.txt"])
    yield ok("no orders files", {"in/readme.md": "x"}, [], "0 skus, 0 unknown, total 0", hits=[])
    yield ok("empty orders file", {"in/a.txt": ""}, [], "0 skus, 0 unknown, total 0", hits=[])
    yield ok("existing out is reused", {"in/a.txt": "fig 2\n", "out/report.csv": "old\n", "out/other.txt": "keep\n"},
             [("fig", 2)], "1 skus, 0 unknown, total 20", dirs=["in", "out"])

    yield malformed("one field", {"in/a.txt": "apple 1\nlonely\n"}, "a.txt:2")
    yield malformed("zero quantity", {"in/a.txt": "apple 0\n"}, "a.txt:1")
    yield malformed("quantity over the limit", {"in/a.txt": "fig 1\nfig 1000001\n"}, "a.txt:2")
    yield malformed("text quantity", {"in/a.txt": "apple x\n"}, "a.txt:1")
    yield malformed("negative quantity", {"in/a.txt": "apple -1\n"}, "a.txt:1")
    yield malformed("three fields", {"in/a.txt": "apple 1 2\n"}, "a.txt:1")
    yield malformed("two spaces", {"in/a.txt": "apple  1\n"}, "a.txt:1")
    yield malformed("leading space", {"in/a.txt": " apple 1\n"}, "a.txt:1")
    yield malformed("trailing space", {"in/a.txt": "apple 1 \n"}, "a.txt:1")
    yield malformed("sku with a slash", {"in/a.txt": "app/le 1\n"}, "a.txt:1")
    yield malformed("whitespace-only line", {"in/a.txt": "fig 1\n \n"}, "a.txt:2")
    yield malformed("second file is bad before any request", {"in/a.txt": "apple 1\n", "in/b.txt": "kiwi 1\noops\n"},
                    "b.txt:2")

    yield Scenario("server error", {"in/a.txt": "apple 1\nfig 1\nkiwi 1\n"}, code=1, stderr_has=["error:"],
                   overrides={"fig": (500, "{}")})
    yield Scenario("unavailable is not retried", {"in/a.txt": "apple 1\n"}, code=1, stderr_has=["error:"],
                   overrides={"apple": (503, "{}")}, hits=["apple"])
    yield Scenario("bad json", {"in/a.txt": "apple 1\n"}, code=1, stderr_has=["error:"],
                   overrides={"apple": (200, "not json")}, hits=["apple"])
    yield Scenario("missing cents", {"in/a.txt": "apple 1\n"}, code=1, stderr_has=["error:"],
                   overrides={"apple": (200, '{"price": 250}')}, hits=["apple"])
    yield Scenario("text cents", {"in/a.txt": "apple 1\n"}, code=1, stderr_has=["error:"],
                   overrides={"apple": (200, '{"cents": "250"}')}, hits=["apple"])
    yield Scenario("failure after an unknown sku writes nothing", {"in/a.txt": "ghost 1\nkiwi 1\n"}, code=1,
                   stderr_has=["error:"], overrides={"kiwi": (500, "{}")})
    yield Scenario("connection refused", {"in/a.txt": "apple 1\n"}, code=1, stderr_has=["error:"], served=False)
    yield Scenario("missing in", {}, code=1, stderr_has=["error:"], dirs=[], hits=[])
    yield Scenario("in is a file", {"in": "x"}, code=1, stderr_has=["error:"], dirs=[], hits=[])

    yield Scenario("no arguments", {"in/a.txt": "apple 1\n"}, code=2, stderr_has=["usage:"], args=[], hits=[])
    yield Scenario("two arguments", {"in/a.txt": "apple 1\n"}, code=2, stderr_has=["usage:"],
                   args=[BASE_URL, "x"], hits=[])
    yield Scenario("usage before reading", {}, code=2, stderr_has=["usage:"], args=[], dirs=[], hits=[])


def check(command, workdir):
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)
    failures = []
    for index, scenario in enumerate(scenarios()):
        failure = run_scenario(command, workdir, index, scenario)
        if failure:
            failures.append(failure)
    return failures
