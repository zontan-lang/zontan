import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from blackbox import Case

LARGE_LINES = 2_000_000
LARGE_SEED = 20
LARGE_MIN_BYTES = 90_000_000
CHUNK_LINES = 100_000
ROUTES = [
    "/api/users/{}", "/api/users/{}/orders", "/api/users/{}/orders/{}", "/api/items/{}", "/api/items/{}/price",
    "/health", "/login", "/logout", "/static/app.js", "/static/v2/app.css", "/v2/items", "/search",
    "/api/orders/{}/lines/{}", "/api/teams/{}/members", "/metrics", "/",
]
METHODS = ["GET", "GET", "GET", "POST", "PUT", "DELETE"]
STATUSES = [200] * 12 + [201, 204, 301, 304, 400, 401, 404, 404, 500, 502, 503]


def is_digits(text):
    return text != "" and all(c in "0123456789" for c in text)


def normalize(path):
    return "/".join(":id" if is_digits(part) else part for part in path.split("?")[0].split("/"))


def rank(sorted_values, percent):
    position = -(-percent * len(sorted_values) // 100)
    return sorted_values[position - 1]


def oracle(text, since=None):
    groups = {}
    malformed = 0
    for line in text.split("\n"):
        if line == "":
            continue
        fields = line.split(" ")
        if len(fields) != 5 or not is_digits(fields[3]) or not is_digits(fields[4]) or not 100 <= int(fields[3]) <= 599:
            malformed += 1
            continue
        if since is not None and fields[0] < since:
            continue
        groups.setdefault(normalize(fields[2]), []).append((int(fields[3]), int(fields[4])))
    lines = []
    for path, rows in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        millis = sorted(row[1] for row in rows)
        errors = sum(1 for row in rows if row[0] >= 500)
        lines.append(f"{path} count={len(rows)} errors={errors} p50={rank(millis, 50)} p95={rank(millis, 95)} "
                     f"max={millis[-1]}")
    lines.append(f"total={sum(len(rows) for rows in groups.values())} malformed={malformed}")
    return "\n".join(lines) + "\n"


def timestamp(rng, day=None):
    day = day if day is not None else rng.randint(1, 3)
    return f"2024-03-{day:02d}T{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}Z"


def random_path(rng):
    route = rng.choice(ROUTES)
    path = route.format(*[rng.choice([rng.randint(0, 9), rng.randint(10, 99999), "0042"]) for _ in range(2)])
    if rng.random() < 0.3:
        path += rng.choice(["?x=1", "?a=1&b=22", "?id=5", "?"])
    return path


def random_log(seed, lines, malformed_rate=0.05, blank_rate=0.03):
    rng = random.Random(seed)
    out = []
    for _ in range(lines):
        roll = rng.random()
        if roll < blank_rate:
            out.append("")
        elif roll < blank_rate + malformed_rate:
            out.append(rng.choice([
                f"{timestamp(rng)} GET /a 99 5", f"{timestamp(rng)} GET /a 600 5", f"{timestamp(rng)} GET /a 200 -3",
                f"{timestamp(rng)} GET /a 2x0 5", f"{timestamp(rng)} GET /a 200 1.5", f"{timestamp(rng)} GET /a 200",
                f"{timestamp(rng)} GET /a 200 5 extra", "just words", f"{timestamp(rng)} GET /a +200 5",
                f"{timestamp(rng)} GET /a 200 ", f"{timestamp(rng)} GET /a  200 5",
            ]))
        else:
            out.append(f"{timestamp(rng)} {rng.choice(METHODS)} {random_path(rng)} {rng.choice(STATUSES)} "
                       f"{rng.choice([rng.randint(0, 30), rng.randint(0, 2000)])}")
    return "\n".join(out) + "\n"


def expected_case(name, text, args=None, since=None):
    return Case(name, args=args or [], stdin=text, stdout=oracle(text, since))


def usage_case(name, args, stdin=""):
    return Case(name, args=args, stdin=stdin, stdout="", stderr_has=["usage:"], exit_code=2)


SPEC_EXAMPLE = """2024-03-05T10:00:00Z GET /users/1?x=1 200 12
2024-03-05T10:00:01Z GET /users/2 200 30
2024-03-05T10:00:02Z POST /users/3 500 7

2024-03-05T10:00:03Z GET /health 200 1
broken line
2024-03-05T10:00:04Z GET /users/4 200 20
2024-03-05T10:00:05Z GET /users/5 503 20 extra
"""


def cases():
    found = [
        Case("spec example", stdin=SPEC_EXAMPLE, stdout=(
            "/users/:id count=4 errors=1 p50=12 p95=30 max=30\n"
            "/health count=1 errors=0 p50=1 p95=1 max=1\n"
            "total=5 malformed=2\n")),
        Case("spec example since", args=["--since", "2024-03-05T10:00:02Z"], stdin=SPEC_EXAMPLE, stdout=(
            "/users/:id count=2 errors=1 p50=7 p95=20 max=20\n"
            "/health count=1 errors=0 p50=1 p95=1 max=1\n"
            "total=3 malformed=2\n")),
        Case("empty input", stdout="total=0 malformed=0\n"),
        Case("only blank lines", stdin="\n\n\n", stdout="total=0 malformed=0\n"),
        Case("only malformed", stdin="x\ny z\n", stdout="total=0 malformed=2\n"),
        Case("no trailing newline", stdin="t GET /a 200 5", stdout="/a count=1 errors=0 p50=5 p95=5 max=5\ntotal=1 malformed=0\n"),
        Case("percentile ranks", stdin="".join(f"t GET /p {200} {v}\n" for v in range(1, 21)), stdout=(
            "/p count=20 errors=0 p50=10 p95=19 max=20\ntotal=20 malformed=0\n")),
        Case("percentile ranks odd", stdin="".join(f"t GET /p 200 {v}\n" for v in [50, 10, 40, 20, 30]), stdout=(
            "/p count=5 errors=0 p50=30 p95=50 max=50\ntotal=5 malformed=0\n")),
        Case("percentiles of 100", stdin="".join(f"t GET /p 200 {v}\n" for v in reversed(range(100))), stdout=(
            "/p count=100 errors=0 p50=49 p95=94 max=99\ntotal=100 malformed=0\n")),
        Case("percentiles of 2", stdin="t GET /p 200 9\nt GET /p 200 3\n", stdout=(
            "/p count=2 errors=0 p50=3 p95=9 max=9\ntotal=2 malformed=0\n")),
        Case("status boundaries", stdin="t GET /s 100 1\nt GET /s 499 1\nt GET /s 500 1\nt GET /s 599 1\n"
                                        "t GET /s 99 1\nt GET /s 600 1\n", stdout=(
            "/s count=4 errors=2 p50=1 p95=1 max=1\ntotal=4 malformed=2\n")),
        Case("path normalization", stdin=(
            "t GET /users/42/orders/7?sort=asc 200 1\nt GET /v2/items 200 2\nt GET /a/12ab/9 200 3\n"
            "t GET /123 200 4\nt GET / 200 5\nt GET /a//5 200 6\nt GET /x/0042/ 200 7\nt GET /q?/5 200 8\n"
            f"t GET /big/{'9' * 25} 200 9\nt GET /a/b/ 200 10\n"), stdout=oracle(
            "t GET /users/42/orders/7?sort=asc 200 1\nt GET /v2/items 200 2\nt GET /a/12ab/9 200 3\n"
            "t GET /123 200 4\nt GET / 200 5\nt GET /a//5 200 6\nt GET /x/0042/ 200 7\nt GET /q?/5 200 8\n"
            f"t GET /big/{'9' * 25} 200 9\nt GET /a/b/ 200 10\n")),
        Case("normalized paths literal", stdin="t GET /u/1/o/22?z=3 200 4\nt POST /u/9/o/8 200 6\n", stdout=(
            "/u/:id/o/:id count=2 errors=0 p50=4 p95=6 max=6\ntotal=2 malformed=0\n")),
        Case("method ignored", stdin="t GET /a 200 1\nt POST /a 500 2\nt DELETE /a 200 3\n", stdout=(
            "/a count=3 errors=1 p50=2 p95=3 max=3\ntotal=3 malformed=0\n")),
        Case("tie order by path", stdin="t GET /b 200 1\nt GET /a 200 1\nt GET /c 200 1\nt GET /c 200 1\nt GET /B 200 1\n",
             stdout=("/c count=2 errors=0 p50=1 p95=1 max=1\n/B count=1 errors=0 p50=1 p95=1 max=1\n"
                     "/a count=1 errors=0 p50=1 p95=1 max=1\n/b count=1 errors=0 p50=1 p95=1 max=1\n"
                     "total=5 malformed=0\n")),
        Case("count beats path order", stdin="t GET /z 200 1\nt GET /z 200 1\nt GET /a 200 1\n", stdout=(
            "/z count=2 errors=0 p50=1 p95=1 max=1\n/a count=1 errors=0 p50=1 p95=1 max=1\ntotal=3 malformed=0\n")),
        Case("since is inclusive and string compared", args=["--since", "2024-03-05T10:00:02Z"], stdin=(
            "2024-03-05T10:00:01Z GET /a 200 1\n2024-03-05T10:00:02Z GET /a 200 2\n2024-03-05T10:00:03Z GET /a 200 3\n"
            "2024-03-06T00:00:00Z GET /b 200 4\n"), stdout=(
            "/a count=2 errors=0 p50=2 p95=3 max=3\n/b count=1 errors=0 p50=4 p95=4 max=4\ntotal=3 malformed=0\n")),
        Case("since drops everything", args=["--since", "9999"], stdin="2024-03-05T10:00:01Z GET /a 200 1\nbad\n",
             stdout="total=0 malformed=1\n"),
        Case("since does not hide malformed", args=["--since", "2030-01-01"], stdin=(
            "2024-01-01 GET /a 99 1\n2024-01-01 GET /a 200 1\n2031-01-01 GET /a 200 1 x\n"), stdout="total=0 malformed=2\n"),
        Case("since compares bytes", args=["--since", "b"], stdin="B GET /a 200 1\na GET /a 200 1\nb GET /a 200 2\nc GET /a 200 3\n",
             stdout="/a count=2 errors=0 p50=2 p95=3 max=3\ntotal=2 malformed=0\n"),
        Case("large numbers", stdin=f"t GET /a 200 {10 ** 12}\nt GET /a 200 0\n", stdout=(
            f"/a count=2 errors=0 p50=0 p95={10 ** 12} max={10 ** 12}\ntotal=2 malformed=0\n")),
        usage_case("unknown option", ["--until", "5"], "t GET /a 200 1\n"),
        usage_case("since without value", ["--since"], "t GET /a 200 1\n"),
        usage_case("since twice", ["--since", "a", "--since", "b"]),
        usage_case("positional argument", ["file.log"]),
        usage_case("extra after since", ["--since", "a", "extra"]),
        usage_case("value without option", ["2024-01-01"]),
    ]
    for seed in range(6):
        found.append(expected_case(f"random log {seed}", random_log(seed, 300 + 400 * seed)))
    for seed in range(6, 10):
        text = random_log(seed, 500)
        found.append(expected_case(f"random since {seed}", text, ["--since", f"2024-03-0{seed % 3 + 1}T12:00:00Z"],
                                   f"2024-03-0{seed % 3 + 1}T12:00:00Z"))
    found.append(expected_case("many identical latencies", "t GET /a 200 7\n" * 1000))
    return found


def large_text_chunks(lines):
    rng = random.Random(LARGE_SEED)
    day_times = [f"{h:02d}:{m:02d}:{s:02d}Z" for h in range(24) for m in range(60) for s in range(60)]
    templates = [route.replace("{}", "%d") for route in ROUTES]
    arities = [route.count("{}") for route in ROUTES]
    queries = ["", "", "", "?x=1", "?a=1&b=22"]
    for start in range(0, lines, CHUNK_LINES):
        out = []
        for i in range(start, min(start + CHUNK_LINES, lines)):
            r = rng.randrange(len(templates))
            path = templates[r] % tuple(rng.randrange(1, 100000) for _ in range(arities[r]))
            if rng.random() < 0.001:
                out.append("malformed line %d" % i)
                continue
            latency = int(rng.expovariate(1 / 40)) if rng.random() < 0.9 else rng.randrange(2000)
            status = 500 + rng.randrange(4) if rng.random() < 0.03 else rng.choice([200, 200, 200, 201, 304, 404])
            out.append(f"2024-03-{1 + i // 86400 % 28:02d}T{day_times[i % 86400]} {METHODS[rng.randrange(6)]} "
                       f"{path}{queries[rng.randrange(5)]} {status} {latency}")
        yield "\n".join(out) + "\n"


def large(workdir):
    path = Path(workdir) / "access.log"
    if not path.is_file() or path.stat().st_size < LARGE_MIN_BYTES:
        with path.open("w") as handle:
            for chunk in large_text_chunks(LARGE_LINES):
                handle.write(chunk)
    return [], path
