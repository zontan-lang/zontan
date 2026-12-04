import gzip
import hashlib
import io
import random
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from blackbox import Case

JUNK_DIR = "__MACOSX/"


def is_junk(name):
    return name.endswith(".tmp") or name.split("/")[-1] == ".DS_Store" or name.startswith(JUNK_DIR)


def make_zip(entries, method=zipfile.ZIP_DEFLATED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as archive:
        for name, data in entries:
            if data is None:
                archive.writestr(name if name.endswith("/") else name + "/", b"")
            elif isinstance(data, tuple):
                info = zipfile.ZipInfo(name)
                info.external_attr = 0o120777 << 16
                archive.writestr(info, data[0])
            else:
                archive.writestr(name, data)
    return out.getvalue()


def make_tar(entries, compressed=False):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            if data is None:
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
            elif isinstance(data, tuple):
                info.type = tarfile.SYMTYPE
                info.linkname = data[0]
                archive.addfile(info)
            else:
                info.size = len(data)
                info.mode = 0o644
                archive.addfile(info, io.BytesIO(data))
    raw = out.getvalue()
    return gzip.compress(raw, mtime=0) if compressed else raw


def kept_files(entries):
    found = {}
    for name, data in entries:
        clean = name[2:] if name.startswith("./") else name
        if clean == "" or data is None or isinstance(data, tuple) or clean.endswith("/") or is_junk(clean):
            continue
        found[clean] = data
    return found


def listing(files):
    rows = sorted(files.items(), key=lambda item: item[0].encode())
    return "".join(f"{len(data)} {hashlib.sha256(data).hexdigest()} {name}\n" for name, data in rows)


def read_output(path, kind):
    data = path.read_bytes()
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.testzip() is not None:
                return None
            return [(info.filename, archive.read(info)) for info in archive.infolist() if not info.is_dir()]
    mode = "r:gz" if kind == "tar.gz" else "r:"
    with tarfile.open(fileobj=io.BytesIO(data), mode=mode) as archive:
        return [(member.name, archive.extractfile(member).read()) for member in archive.getmembers() if member.isfile()]


def written(kind, expected, output):
    def check(directory):
        path = directory / output
        if not path.is_file():
            return [f"{output} was not written"]
        try:
            got = read_output(path, kind)
        except Exception as error:
            return [f"{output} is not a readable {kind}: {error}"]
        wanted = sorted(expected.items(), key=lambda item: item[0].encode())
        if got != wanted:
            return [f"{output} holds {[(n, len(d)) for n, d in got]}, expected {[(n, len(d)) for n, d in wanted]}"]
        return []
    return check


def absent(output):
    def check(directory):
        return [f"{output} was written"] if (directory / output).exists() else []
    return check


def kind_of(output):
    return "tar.gz" if output.endswith((".tar.gz", ".tgz")) else output.rsplit(".", 1)[1]


def packed(entries, kind):
    if kind == "zip":
        return make_zip(entries)
    return make_tar(entries, compressed=kind == "tar.gz")


def ran(name, data, entries, input_name="in", output="out.zip"):
    files = kept_files(entries)
    return Case(name, [input_name, output], files={input_name: data}, stdout=listing(files),
                after=written(kind_of(output), files, output))


def failed(name, data, args=None, code=1, output="out.zip"):
    args = args if args is not None else ["in", output]
    return Case(name, args, files={"in": data}, stdout="", exit_code=code, stderr_has=["error:"], after=absent(output))


BASE = [
    ("readme.txt", b"hello\n"),
    ("src/", None),
    ("src/main.c", b"int main(void) { return 0; }\n"),
    ("src/util/", None),
    ("src/util/a.c", b"a" * 5000),
    ("notes.tmp", b"scratch"),
    (".DS_Store", b"\x00\x00\x00\x01Bud1"),
    ("src/.DS_Store", b"junk"),
    ("__MACOSX/", None),
    ("__MACOSX/._readme.txt", b"resource fork"),
    ("link", ("readme.txt",)),
    ("empty.txt", b""),
    ("name with spaces.txt", b"spaces\n"),
]


def big_entries():
    rng = random.Random(41)
    entries = []
    for index in range(1500):
        body = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 200)))
        entries.append((f"d{index % 37}/f{index:04d}.bin", body))
        if index % 10 == 0:
            entries.append((f"d{index % 37}/f{index:04d}.tmp", b"tmp"))
    text = b"the quick brown fox jumps over the lazy dog\n" * 60000
    entries.append(("big/text.log", text))
    return entries


def cases():
    plain = [("a.txt", b"one"), ("b.txt", b"two")]
    out = []
    for kind in ("zip", "tar", "tar.gz"):
        out.append(ran(f"{kind} to zip", packed(BASE, kind), BASE, output="out.zip"))
    for kind in ("zip", "tar", "tar.gz"):
        out.append(ran(f"{kind} to tar", packed(BASE, kind), BASE, output="out.tar"))
    for kind in ("zip", "tar", "tar.gz"):
        out.append(ran(f"{kind} to tar.gz", packed(BASE, kind), BASE, output="out.tar.gz"))
    out.append(ran("to tgz", packed(plain, "zip"), plain, output="out.tgz"))
    out.append(ran("zip stored", make_zip(BASE, zipfile.ZIP_STORED), BASE))
    out.append(ran("format by content: tar named .zip", packed(BASE, "tar"), BASE, input_name="x.zip"))
    out.append(ran("format by content: zip named .tar.gz", packed(BASE, "zip"), BASE, input_name="x.tar.gz", output="out.tar"))
    out.append(ran("format by content: gzip tar named .tar", packed(BASE, "tar.gz"), BASE, input_name="x.tar"))
    dotted = [("./a.txt", b"one"), ("./dir/", None), ("./dir/b.txt", b"two"), ("./", None), ("./c.tmp", b"x")]
    out.append(ran("leading ./ is dropped (tar)", make_tar(dotted), dotted, output="out.tar"))
    out.append(ran("name order is byte order", packed([("b", b"1"), ("B", b"2"), ("a/z", b"3"), ("a.z", b"4"), ("é", b"5"), ("e", b"6")], "tar"),
                   [("b", b"1"), ("B", b"2"), ("a/z", b"3"), ("a.z", b"4"), ("é", b"5"), ("e", b"6")]))
    junk_only = [("a.tmp", b"x"), (".DS_Store", b"y"), ("__MACOSX/x", b"z"), ("d/", None)]
    out.append(ran("only junk and directories", packed(junk_only, "zip"), junk_only))
    out.append(ran("empty zip", make_zip([]), []))
    out.append(ran("empty tar", make_tar([]), [], output="out.tar"))
    close_calls = [("tmp", b"kept"), ("a.tmp.txt", b"kept"), ("x__MACOSX/y", b"kept"), ("DS_Store", b"kept"), ("d.DS_Store", b"kept"),
                   ("__MACOSX", b"kept"), ("d/__MACOSX/y", b"kept"), ("deep/dir/.DS_Store", b"gone"), (".tmp", b"gone")]
    out.append(ran("junk rules at the edges", packed(close_calls, "tar"), close_calls))
    every_byte = bytes(range(256)) * 40
    out.append(ran("binary content", packed([("all.bin", every_byte)], "zip"), [("all.bin", every_byte)]))
    out.append(ran("link and directory are dropped", packed(BASE, "tar"), BASE, output="out.tar.gz"))
    big = big_entries()
    for kind in ("zip", "tar", "tar.gz"):
        out.append(ran(f"large {kind}", packed(big, kind), big, output="out.tar.gz" if kind == "zip" else "out.zip"))

    out.append(failed("input missing", b"", args=["nothing", "out.zip"]))
    out.append(failed("empty file", b""))
    out.append(failed("plain text", b"this is not an archive\n" * 100))
    out.append(failed("gzip of text, not a tar", gzip.compress(b"hello\n" * 500, mtime=0)))
    good_zip = packed(BASE, "zip")
    good_tar = packed(BASE, "tar")
    out.append(failed("truncated zip", good_zip[: len(good_zip) // 2]))
    out.append(failed("zip without its end record", good_zip[:-30]))
    out.append(failed("truncated tar, inside file data", good_tar[: good_tar.index(b"a" * 100) + 100]))
    out.append(failed("truncated tar.gz", packed(BASE, "tar.gz")[:-40], output="out.tar"))
    flipped = bytearray(make_zip([("a.txt", b"hello hello hello")], zipfile.ZIP_STORED))
    flipped[flipped.index(b"hello")] ^= 0x01
    out.append(failed("zip content does not match its checksum", bytes(flipped)))
    flipped_tar = bytearray(good_tar)
    flipped_tar[10] ^= 0x01
    out.append(failed("tar header checksum", bytes(flipped_tar), output="out.tar"))
    for label, name in (("parent component", "../evil.txt"), ("inside a path", "a/../../evil.txt"), ("absolute", "/etc/evil.txt"),
                        ("dot-slash then parent", "./../evil.txt")):
        entries = [("ok.txt", b"fine"), (name, b"bad")]
        out.append(failed(f"unsafe name, {label} (zip)", make_zip(entries)))
        out.append(failed(f"unsafe name, {label} (tar)", make_tar(entries), output="out.tar"))
    out.append(failed("unsafe name on a junk entry", make_zip([("ok.txt", b"fine"), ("../x.tmp", b"bad")])))
    out.append(failed("unsafe name on a directory", make_tar([("ok.txt", b"fine"), ("../d/", None)]), output="out.tar.gz"))
    out.append(failed("output name not an archive", packed(plain, "zip"), output="out.gz", args=["in", "out.gz"]))
    out.append(failed("output name without extension", packed(plain, "zip"), output="out", args=["in", "out"]))
    out.append(failed("no argument", good_zip, code=2, args=[]))
    out.append(failed("one argument", good_zip, code=2, args=["in"]))
    out.append(failed("three arguments", good_zip, code=2, args=["in", "out.zip", "extra"]))
    return out
