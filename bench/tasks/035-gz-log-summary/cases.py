import gzip
import random
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from blackbox import Case

LOG = "2026-11-29T10:00:00Z INFO start\n2026-11-29T10:00:01Z WARN slow\n2026-11-29T10:00:02Z INFO ready\n2026-11-29T10:00:03Z ERROR boom\n2026-11-29T10:00:04Z INFO done\n"
LOG_REPORT = "lines 5\nbytes {}\nINFO 3\nERROR 1\nWARN 1\n"


def packed(text, level=6):
    data = text if isinstance(text, bytes) else text.encode()
    return gzip.compress(data, compresslevel=level, mtime=0)


def ran(name, data, text, args=None):
    return Case(name, args if args is not None else ["log.gz"], files={"log.gz": data}, stdout=text)


def failed(name, data, code=1, args=None):
    return Case(name, args if args is not None else ["log.gz"], files={"log.gz": data}, stdout="",
                exit_code=code, stderr_has=["error:"])


def report(text):
    data = text.encode()
    counts = {}
    lines = 0
    for line in text.split("\n"):
        if line == "":
            continue
        fields = line.split(" ")
        name = fields[1] if len(fields) > 1 and fields[1] != "" else "-"
        counts[name] = counts.get(name, 0) + 1
        lines += 1
    rows = sorted(counts.items(), key=lambda item: (-item[1], item[0].encode()))
    return f"lines {lines}\nbytes {len(data)}\n" + "".join(f"{name} {count}\n" for name, count in rows)


def big_log():
    rng = random.Random(35)
    levels = ["INFO"] * 12 + ["DEBUG"] * 6 + ["WARN"] * 3 + ["ERROR"]
    words = ["request", "cache", "miss", "user", "login", "timeout", "retry", "shard", "flush", "commit"]
    out = []
    for index in range(60000):
        message = " ".join(rng.choice(words) for _ in range(rng.randint(2, 9)))
        out.append(f"2026-11-29T{index // 3600 % 24:02d}:{index // 60 % 60:02d}:{index % 60:02d}Z {rng.choice(levels)} id={rng.randrange(10**6)} {message}")
    return "\n".join(out) + "\n"


def cases():
    big = big_log()
    members = packed("a INFO x\nb WARN y\n") + packed("c INFO z\n") + packed("d INFO w")
    return [
        ran("plain", packed(LOG), LOG_REPORT.format(len(LOG.encode()))),
        ran("every level", packed(LOG, 0), LOG_REPORT.format(len(LOG.encode()))),
        ran("level 1 and 9", packed(LOG, 9), LOG_REPORT.format(len(LOG.encode()))),
        ran("no final line end", packed("a INFO x\nb INFO y"), report("a INFO x\nb INFO y")),
        ran("blank lines and crlf data", packed("\n\na INFO x\n\nb INFO y\r\n\n"), report("\n\na INFO x\n\nb INFO y\r\n\n")),
        ran("lines without a level", packed("lonely\ntwo  fields\nthree INFO x\n"), report("lonely\ntwo  fields\nthree INFO x\n")),
        ran("ties by byte order", packed("a b 1\na B 1\na é 1\na e 1\n"), report("a b 1\na B 1\na é 1\na e 1\n")),
        ran("several members", members, report("a INFO x\nb WARN y\nc INFO z\nd INFO w")),
        ran("empty text", packed(""), "lines 0\nbytes 0\n"),
        ran("only blank lines", packed("\n\n\n"), "lines 0\nbytes 3\n"),
        ran("multi-byte text", packed("t INFO café 中文\nt WARN \U0001f600\n"), report("t INFO café 中文\nt WARN \U0001f600\n")),
        ran("large log", packed(big), report(big)),
        ran("large log stored", packed(big, 0), report(big)),
        ran("one very long line", packed("t INFO " + "x" * 3_000_000 + "\n"), report("t INFO " + "x" * 3_000_000 + "\n")),
        failed("file missing", b"", args=["nothing.gz"]),
        failed("plain text, not gzip", b"2026 INFO start\n"),
        failed("empty file", b""),
        failed("zlib data, not gzip", zlib.compress(b"a INFO x\n")),
        failed("truncated", packed(big)[:-5000]),
        failed("truncated in the header", packed(LOG)[:6]),
        failed("trailer cut", packed(LOG)[:-3]),
        failed("damaged data", packed(LOG)[:20] + bytes([packed(LOG)[20] ^ 0xFF]) + packed(LOG)[21:]),
        failed("wrong crc", packed(LOG)[:-8] + bytes(4) + packed(LOG)[-4:]),
        failed("wrong size", packed(LOG)[:-4] + bytes([1, 0, 0, 0])),
        failed("garbage after the last member", packed(LOG) + b"garbage"),
        failed("garbage after a later member", packed("a INFO x\n") + packed("b INFO y\n") + b"\x1f"),
        failed("bad member after a good one", packed("a INFO x\n") + packed("b INFO y\n")[:-6]),
        failed("not UTF-8", packed(b"a INFO \xff\xfe\n")),
        failed("no argument", packed(LOG), code=2, args=[]),
        failed("two arguments", packed(LOG), code=2, args=["log.gz", "log.gz"]),
    ]
