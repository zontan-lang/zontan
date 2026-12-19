import socket
from pathlib import Path

import blackbox

ROOT = "www"
SECRET = b"the secret outside the root\n"
BINARY = bytes(range(256)) * 20
LARGE = b"0123456789abcdef" * 20000

FILES = {
    "index.html": b"<h1>home</h1>\n",
    "style.css": b"body { margin: 0 }\n",
    "app.js": b"console.log(1)\n",
    "data.json": b'{"a": 1}\n',
    "notes.txt": "caf\u00e9\n".encode(),
    "PHOTO.PNG": BINARY,
    "pic.jpeg": BINARY[::-1],
    "pic.jpg": BINARY[:100],
    "logo.svg": b"<svg/>\n",
    "page.HTM": b"<p>htm</p>\n",
    "archive.tar.gz": BINARY[:300],
    "README": b"no extension\n",
    ".htaccess": b"hidden name\n",
    "caf\u00e9 notes.txt": b"accent and space\n",
    "a b.txt": b"space\n",
    "100%.txt": b"percent\n",
    "plus+sign.txt": b"plus\n",
    "q.txt": b"query\n",
    "big.bin": LARGE,
    "docs/index.html": b"<h1>docs</h1>\n",
    "docs/guide.html": b"<h1>guide</h1>\n",
    "deep/x/y.txt": b"deep\n",
    "w\\x.txt": b"backslash\n",
}

TYPES = {
    "index.html": "text/html; charset=utf-8",
    "style.css": "text/css",
    "app.js": "text/javascript",
    "data.json": "application/json",
    "notes.txt": "text/plain; charset=utf-8",
    "PHOTO.PNG": "image/png",
    "pic.jpeg": "image/jpeg",
    "pic.jpg": "image/jpeg",
    "logo.svg": "image/svg+xml",
    "page.HTM": "text/html; charset=utf-8",
    "archive.tar.gz": "application/octet-stream",
    "README": "application/octet-stream",
    ".htaccess": "application/octet-stream",
    "caf\u00e9 notes.txt": "text/plain; charset=utf-8",
    "a b.txt": "text/plain; charset=utf-8",
    "100%.txt": "text/plain; charset=utf-8",
    "plus+sign.txt": "text/plain; charset=utf-8",
    "q.txt": "text/plain; charset=utf-8",
    "big.bin": "application/octet-stream",
    "docs/index.html": "text/html; charset=utf-8",
    "docs/guide.html": "text/html; charset=utf-8",
    "deep/x/y.txt": "text/plain; charset=utf-8",
    "w\\x.txt": "text/plain; charset=utf-8",
}

SERVED = [
    ("/style.css", "style.css"),
    ("/app.js", "app.js"),
    ("/data.json", "data.json"),
    ("/notes.txt", "notes.txt"),
    ("/PHOTO.PNG", "PHOTO.PNG"),
    ("/pic.jpeg", "pic.jpeg"),
    ("/pic.jpg", "pic.jpg"),
    ("/logo.svg", "logo.svg"),
    ("/page.HTM", "page.HTM"),
    ("/archive.tar.gz", "archive.tar.gz"),
    ("/README", "README"),
    ("/.htaccess", ".htaccess"),
    ("/big.bin", "big.bin"),
    ("/", "index.html"),
    ("/index.html", "index.html"),
    ("/?x=1", "index.html"),
    ("/docs", "docs/index.html"),
    ("/docs/", "docs/index.html"),
    ("/docs/guide.html", "docs/guide.html"),
    ("/deep/x/y.txt", "deep/x/y.txt"),
    ("/caf%C3%A9%20notes.txt", "caf\u00e9 notes.txt"),
    ("/caf%c3%a9%20notes.txt", "caf\u00e9 notes.txt"),
    ("/a%20b.txt", "a b.txt"),
    ("/100%25.txt", "100%.txt"),
    ("/plus+sign.txt", "plus+sign.txt"),
    ("/plus%2Bsign.txt", "plus+sign.txt"),
    ("/%73tyle.css", "style.css"),
    ("/style.css?v=2&w=%zz", "style.css"),
    ("/q.txt?a=b", "q.txt"),
    ("/w%5Cx.txt", "w\\x.txt"),
    ("/docs/../style.css", "style.css"),
    ("/docs/%2e%2e/style.css", "style.css"),
    ("/docs%2f..%2fstyle.css", "style.css"),
    ("/./style.css", "style.css"),
    ("/style.css/", "style.css"),
    ("/index.html/..", "index.html"),
    ("//style.css", "style.css"),
    ("/docs/./guide.html", "docs/guide.html"),
    ("/deep//x//y.txt", "deep/x/y.txt"),
    ("/a/../b/../style.css", "style.css"),
    ("/deep%2Fx%2Fy.txt", "deep/x/y.txt"),
]

NOT_FOUND = [
    "/missing.html", "/docs/missing", "/empty", "/empty/", "/style.css/x",
    "/../secret.txt", "/%2e%2e/secret.txt", "/%2E%2E/secret.txt", "/%2e./secret.txt", "/.%2e/secret.txt",
    "/a/%2e%2e/%2e%2e/secret.txt", "/docs/../../secret.txt", "/%2e%2e%2fsecret.txt", "/..%2fsecret.txt",
    "/docs/..%2f..%2fsecret.txt", "/../www/style.css", "/%2e%2e/www/style.css", "/%2e%2e", "/..",
    "/%00", "/a%00.txt", "/style.css%00.png", "/%00/../style.css", "/docs/../..", "/./../secret.txt",
    "/deep/../../secret.txt", "/ok/../../secret.txt", "/..%5csecret.txt", "/w", "/w%5C",
]

BAD_REQUEST = ["/%", "/%4", "/%zz", "/%4g", "/style.css%", "/%ff", "/%C3", "/%C3%28", "/a%E2%82", "/%c0%af"]

OTHER_METHODS = ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"]


def request(port, method, path):
    connection = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        connection.sendall(f"{method} {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode())
        data = b""
        while chunk := connection.recv(65536):
            data += chunk
    finally:
        connection.close()
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ", 2)
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    return int(parts[1]), headers, body


def get(port, method, path):
    try:
        return request(port, method, path), None
    except (OSError, ValueError, IndexError) as error:
        return None, f"{method} {path}: request failed: {error!r}"


def problem_served(port, path, name):
    got, failure = get(port, "GET", path)
    if failure:
        return failure
    status, headers, body = got
    if status != 200:
        return f"GET {path}: status {status}, expected 200"
    if body != FILES[name]:
        return f"GET {path}: body of {len(body)} bytes differs from {name} ({len(FILES[name])} bytes)"
    if headers.get("content-length") != str(len(FILES[name])):
        return f"GET {path}: Content-Length {headers.get('content-length')!r}, expected {len(FILES[name])}"
    if headers.get("content-type") != TYPES[name]:
        return f"GET {path}: Content-Type {headers.get('content-type')!r}, expected {TYPES[name]!r}"
    return None


def problem_status(port, method, path, status, header=None):
    got, failure = get(port, method, path)
    if failure:
        return failure
    code, headers, body = got
    if code != status:
        return f"{method} {path}: status {code}, expected {status}"
    if SECRET in body:
        return f"{method} {path}: the body holds the file outside the root"
    if header and headers.get(header[0].lower()) != header[1]:
        return f"{method} {path}: header {header[0]} is {headers.get(header[0].lower())!r}, expected {header[1]!r}"
    return None


def build(directory):
    root = directory / ROOT
    for name, data in FILES.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (root / "empty").mkdir()
    (directory / "secret.txt").write_bytes(SECRET)


def serving(command, directory):
    directory.mkdir(parents=True)
    build(directory)
    port = blackbox.free_port()
    with blackbox.Server(command, port, directory, (ROOT,)) as server:
        not_ready = server.wait_ready()
        if not_ready:
            return [not_ready]
        problems = [problem_served(port, path, name) for path, name in SERVED]
        problems += [problem_status(port, "GET", path, 404) for path in NOT_FOUND]
        problems += [problem_status(port, "GET", path, 400) for path in BAD_REQUEST]
        problems += [problem_status(port, method, "/style.css", 405, ("Allow", "GET")) for method in OTHER_METHODS]
        problems.append(problem_status(port, "POST", "/missing", 405, ("Allow", "GET")))
        problems.append(problem_served(port, "/style.css", "style.css"))
        return [problem for problem in problems if problem]


def startup_case(command, directory, args, code, marker):
    directory.mkdir(parents=True)
    build(directory)
    (directory / "plain-file").write_text("x")
    result = blackbox.run(command, args, directory, timeout=5)
    shown = f"files {' '.join(args)}"
    if result is None:
        return f"{shown}: did not exit"
    if result.returncode != code or marker not in result.stderr:
        return f"{shown}: exit {result.returncode}, stderr {result.stderr[:100]!r}; expected exit {code} with `{marker}`"
    return None


def startup_failures(command, workdir):
    port = str(blackbox.free_port())
    usages = [[], [port], ["abc", ROOT], ["0", ROOT], ["70000", ROOT], ["-1", ROOT], [port, ROOT, "extra"]]
    errors = [[port, "missing"], [port, "plain-file"], [port, "secret.txt"]]
    problems = [startup_case(command, workdir / f"usage-{i}", args, 2, "usage:") for i, args in enumerate(usages)]
    problems += [startup_case(command, workdir / f"error-{i}", args, 1, "error:") for i, args in enumerate(errors)]
    busy = blackbox.free_port()
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", busy))
        holder.listen()
        problems.append(startup_case(command, workdir / "port-in-use", [str(busy), ROOT], 1, "error:"))
    return [problem for problem in problems if problem]


def check(command, workdir):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    return startup_failures(command, workdir) + serving(command, workdir / "main")
