import gzip
import hashlib
import io
import sys
import tarfile
import zipfile


def fail(message, code=1):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(code)


def clean(name):
    return name[2:] if name.startswith("./") else name


def check_name(name):
    if name.startswith("/") or ".." in name.split("/"):
        fail(f"unsafe entry name {name!r}")


def read_zip(data):
    entries = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.testzip() is not None:
            fail("a zip entry does not match its checksum")
        for info in archive.infolist():
            kind = "dir" if info.is_dir() else "link" if (info.external_attr >> 28) == 0o12 else "file"
            entries.append((info.filename, kind, archive.read(info) if kind == "file" else b""))
    return entries


def read_tar(data):
    entries = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive.getmembers():
            kind = "dir" if member.isdir() else "file" if member.isfile() else "link"
            entries.append((member.name, kind, archive.extractfile(member).read() if kind == "file" else b""))
    return entries


def read_archive(data):
    if data[:2] == b"\x1f\x8b":
        return read_tar(gzip.decompress(data))
    if zipfile.is_zipfile(io.BytesIO(data)):
        return read_zip(data)
    return read_tar(data)


def junk(name):
    return name.endswith(".tmp") or name.split("/")[-1] == ".DS_Store" or name.startswith("__MACOSX/")


def write_archive(output, files):
    if output.endswith(".zip"):
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in files:
                archive.writestr(name, data)
        return
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))
    with open(output, "wb") as handle:
        handle.write(gzip.compress(raw.getvalue(), mtime=0) if output.endswith((".tar.gz", ".tgz")) else raw.getvalue())


def main():
    if len(sys.argv) != 3:
        fail("usage: repack <input> <output>", 2)
    source, output = sys.argv[1], sys.argv[2]
    if not output.endswith((".zip", ".tar", ".tar.gz", ".tgz")):
        fail(f"{output}: the name must end in .zip, .tar, .tar.gz or .tgz")
    try:
        with open(source, "rb") as handle:
            data = handle.read()
    except OSError as error:
        fail(f"cannot read {source}: {error}")
    try:
        entries = read_archive(data)
    except SystemExit:
        raise
    except Exception as error:
        fail(f"{source}: not a usable archive: {error}")
    kept = {}
    for name, kind, content in entries:
        name = clean(name)
        if name == "":
            continue
        check_name(name)
        if kind == "file" and not name.endswith("/") and not junk(name):
            kept[name] = content
    files = sorted(kept.items(), key=lambda item: item[0].encode())
    write_archive(output, files)
    for name, content in files:
        print(f"{len(content)} {hashlib.sha256(content).hexdigest()} {name}")


main()
