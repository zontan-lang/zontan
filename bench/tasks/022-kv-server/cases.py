import json
import socket
import subprocess
from pathlib import Path

import blackbox

LARGE_REQUESTS = 5000
LARGE_KEYS = 100
LONG_KEY = "k" * 64


def failed(label, got, want):
    return f"{label}: got {got!r}, expected {want!r}"


def expect_status(port, method, path, status, body=None, want_body=None):
    try:
        got_status, got_body = blackbox.http(port, method, path, body)
    except OSError as error:
        return f"{method} {path}: request failed: {error}"
    label = f"{method} {path}" + (f" body={body[:30]!r}" if body else "")
    if got_status != status:
        return failed(label + " status", got_status, status)
    if want_body is not None and got_body != want_body:
        return failed(label + " body", got_body[:200], want_body[:200])
    return None


def expect_listing(port, query, keys):
    path = "/kv" + query
    try:
        status, body = blackbox.http(port, "GET", path)
        parsed = json.loads(body)
    except (OSError, ValueError) as error:
        return f"GET {path}: bad response: {error}"
    want = {"count": len(keys), "keys": keys}
    if status != 200 or parsed != want:
        return failed(f"GET {path}", (status, parsed), (200, want))
    return None


def script(port):
    big = "x" * 3000
    steps = [
        ("GET", "/health", 200, None, "ok"),
        ("GET", "/kv/a", 404, None, None),
        ("PUT", "/kv/a", 201, "one", None),
        ("GET", "/kv/a", 200, None, "one"),
        ("PUT", "/kv/a", 200, "two", None),
        ("GET", "/kv/a", 200, None, "two"),
        ("PUT", "/kv/b_2-x", 201, "line1\nline2\n", None),
        ("GET", "/kv/b_2-x", 200, None, "line1\nline2\n"),
        ("PUT", "/kv/uni", 201, "café ✓ \U0001f600", None),
        ("GET", "/kv/uni", 200, None, "café ✓ \U0001f600"),
        ("PUT", "/kv/big", 201, big, None),
        ("GET", "/kv/big", 200, None, big),
        ("PUT", "/kv/" + LONG_KEY, 201, "long", None),
        ("GET", "/kv/" + LONG_KEY, 200, None, "long"),
        ("PUT", "/kv/" + LONG_KEY + "k", 400, "long", None),
        ("GET", "/kv/" + LONG_KEY + "k", 400, None, None),
        ("PUT", "/kv/empty", 400, "", None),
        ("GET", "/kv/empty", 404, None, None),
        ("PUT", "/kv/Upper", 400, "v", None),
        ("GET", "/kv/has.dot", 400, None, None),
        ("DELETE", "/kv/has%20space", 400, None, None),
        ("PUT", "/kv/a/b", 400, "v", None),
        ("GET", "/kv/", 400, None, None),
        ("POST", "/kv/a", 405, "v", None),
        ("PATCH", "/kv/a", 405, "v", None),
        ("POST", "/kv", 405, "v", None),
        ("PUT", "/kv", 405, "v", None),
        ("DELETE", "/kv", 405, None, None),
        ("GET", "/nope", 404, None, None),
        ("GET", "/", 404, None, None),
        ("GET", "/kvx", 404, None, None),
        ("DELETE", "/kv/zzz", 404, None, None),
        ("DELETE", "/kv/a", 204, None, ""),
        ("DELETE", "/kv/a", 404, None, None),
        ("GET", "/kv/a", 404, None, None),
        ("PUT", "/kv/a", 201, "again", None),
    ]
    return [expect_status(port, method, path, status, body, want) for method, path, status, body, want in steps]


def listings(port):
    results = [expect_listing(port, "", sorted(["a", "b_2-x", "uni", "big", LONG_KEY]))]
    results.append(expect_listing(port, "?prefix=b", ["b_2-x", "big"]))
    results.append(expect_listing(port, "?prefix=", sorted(["a", "b_2-x", "uni", "big", LONG_KEY])))
    results.append(expect_listing(port, "?prefix=zzz", []))
    results.append(expect_listing(port, "?other=1&prefix=u", ["uni"]))
    for key in ["a", "big", "uni"]:
        results.append(expect_status(port, "DELETE", f"/kv/{key}", 204))
    results.append(expect_listing(port, "", sorted(["b_2-x", LONG_KEY])))
    return results


def keep_alive(port):
    with socket.create_connection(("127.0.0.1", port), timeout=3) as conn:
        conn.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\n\r\n")
        data = b""
        try:
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            head, _, rest = data.partition(b"\r\n\r\n")
            length = int([line for line in head.lower().split(b"\r\n") if line.startswith(b"content-length:")][0].split(b":")[1])
            while len(rest) < length:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                rest += chunk
        except (socket.timeout, IndexError, ValueError):
            return "a keep-alive client got no complete response with Content-Length within 3 s"
    if not data.startswith(b"HTTP/1.1 200") or rest[:length] != b"ok":
        return f"keep-alive GET /health: got {data[:120]!r}"
    return None


def after_idle_connection(port):
    with socket.create_connection(("127.0.0.1", port), timeout=3):
        return expect_status(port, "GET", "/health", 200, None, "ok")


def startup_failures(command, workdir):
    problems = []
    for args in ([], ["abc"], ["0"], ["70000"], ["-1"], ["8080", "extra"]):
        result = blackbox.run(command, args, workdir, timeout=5)
        if result is None:
            problems.append(f"kv {' '.join(args)}: did not exit")
        elif result.returncode != 2 or "usage:" not in result.stderr:
            problems.append(f"kv {' '.join(args)}: exit {result.returncode}, stderr {result.stderr[:100]!r}; expected exit 2 with `usage:`")
    port = blackbox.free_port()
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", port))
        holder.listen()
        result = blackbox.run(command, [str(port)], workdir, timeout=5)
    if result is None:
        problems.append("kv on a port in use: did not exit")
    elif result.returncode != 1 or "error:" not in result.stderr:
        problems.append(f"kv on a port in use: exit {result.returncode}, stderr {result.stderr[:100]!r}; expected exit 1 with `error:`")
    return problems


def check(command, workdir):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    problems = startup_failures(command, workdir)
    port = blackbox.free_port()
    with blackbox.Server(command, port, workdir) as server:
        not_ready = server.wait_ready()
        if not_ready:
            return problems + [not_ready]
        results = [expect_status(port, "GET", "/health", 200, None, "ok")]
        results += script(port) + listings(port)
        results += [keep_alive(port), after_idle_connection(port)]
        if server.process.poll() is not None:
            results.append(f"the server exited with code {server.process.returncode} while serving requests")
    return problems + [result for result in results if result]


def drive_large(port):
    value = "v" * 1024
    for i in range(LARGE_REQUESTS):
        key = f"key-{(i // 2) % LARGE_KEYS}"
        if i % 2 == 0:
            status, _ = blackbox.http(port, "PUT", f"/kv/{key}", value)
        else:
            status, body = blackbox.http(port, "GET", f"/kv/{key}")
            if status != 200 or body != value:
                raise RuntimeError(f"GET {key}: {status} {len(body)}")
        if status not in (200, 201):
            raise RuntimeError(f"request {i}: status {status}")


def large(workdir):
    return drive_large
